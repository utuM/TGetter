"""The chat list and the chat photos (downloaded one by one in the background, kept in memory)."""

import asyncio

from telethon.errors import FloodWaitError

from tgetter.engine import get_dialog_kind
from tgetter.webapp.common import has_photo, PHOTO_PAUSE, photo_url


class ChatsMixin:
    """The chat list and its photos. Mixed into Controller."""

    def refresh_chats(self):
        if not self.client or self.chats_loading:
            return {'ok': False}
        with self.lock:
            self.chats_loading = True
            self.chats_rev += 1
            self.no_media.clear()       # read anew: chats may have new media now

        async def a_dialogs():
            result = []
            self.chats_found = 0
            async for d in self.client.iter_dialogs():
                self.chats_found += 1
                result.append({'id': d.id, 'name': d.name or str(d.id), 'kind': get_dialog_kind(d),
                               'entity': d.entity})
            return result

        def done(result):
            with self.lock:
                self.dialogs = result
                self.chats_loading = False
                self.chats_rev += 1
            self.log(f'Found {len(result)} chats.')
            self._queue_photos(result)

        def fail(exc):
            with self.lock:
                self.chats_loading = False
                self.chats_rev += 1
            self.log(f'Chat scan failed: {exc!r}')
            self.toast(f'Could not read the chat list: {exc}', 'error')
        self.submit(a_dialogs(), on_ok=done, on_err=fail)
        return {'ok': True}

    # ---- chat photos ----
    def _forget_photos(self):
        with self.lock:
            self.photos.clear()
            self._photo_events.clear()
            self._photo_queue.clear()
            self._photo_entities.clear()
            self.photos_rev += 1
            self.account_photo = ''

    def _queue_photos(self, dialogs):
        """Queues the photos of the listed chats (in list order: the most recent chats first)."""
        with self.lock:
            for d in dialogs:
                cid = d['id']
                if cid in self.photos or cid in self._photo_entities:
                    continue
                if has_photo(d['entity']):
                    self._photo_entities[cid] = d['entity']
                    self._photo_queue.append(cid)
                else:
                    self.photos[cid] = ''
            start = self._photo_queue and (self._photo_worker is None or self._photo_worker.done())
            if start:
                self._photo_worker = asyncio.run_coroutine_threadsafe(self._a_photos(self.client), self.loop)

    def photo_priority(self, ids):
        """The page shows these chats now: their photos are loaded first."""
        with self.lock:
            wanted = [int(i) for i in (ids or []) if int(i) in self._photo_entities and int(i) not in self.photos]
            for cid in reversed(wanted):
                try:
                    self._photo_queue.remove(cid)
                except ValueError:
                    pass
                self._photo_queue.appendleft(cid)
        return {'ok': True}

    async def _a_photos(self, client):
        while True:
            with self.lock:
                if self.client is not client or not self._photo_queue:
                    return              # the session changed or everything is loaded
                cid = self._photo_queue.popleft()
                entity = self._photo_entities.get(cid)
            if entity is None:
                continue
            try:
                data = await client.download_profile_photo(entity, file=bytes, download_big=False)
            except FloodWaitError as e:
                with self.lock:
                    self._photo_queue.appendleft(cid)
                await asyncio.sleep(e.seconds + 1)
                continue
            except Exception:
                data = None
            with self.lock:
                if self.client is not client:
                    return
                self.photos_rev += 1
                self.photos[cid] = photo_url(data)
                self._photo_entities.pop(cid, None)
                self._photo_events.append((self.photos_rev, cid))
            await asyncio.sleep(PHOTO_PAUSE)

    def _activity(self):
        """What the app is busy with in the background, for the page's activity line (or None).
        Called with the lock held."""
        if self.conn == 'connecting':
            return {'text': self.conn_stage or 'Connecting…', 'strong': True}
        if self.chats_loading:
            n = self.chats_found
            return {'text': f'Loading your chats… {n:,} found' if n else 'Loading your chats…', 'strong': True}
        if self._photo_queue:
            total = len(self._photo_queue) + sum(1 for v in self.photos.values() if v)
            done = total - len(self._photo_queue)
            return {'text': f'Loading chat photos… {done:,} of {total:,}', 'strong': False}
        return None

    def photos_since(self, rev):
        """Photos that arrived after the page's revision: {'rev', 'photos': {id: url}}."""
        rev = int(rev or 0)
        with self.lock:
            fresh = {}
            for r, cid in reversed(self._photo_events):
                if r <= rev:
                    break
                fresh[cid] = self.photos.get(cid, '')
            return {'rev': self.photos_rev, 'photos': fresh}

    def chats(self):
        with self.lock:
            return {'rev': self.chats_rev, 'loading': self.chats_loading,
                    'chats': [{'id': d['id'], 'name': d['name'], 'kind': d['kind']} for d in self.dialogs]}
