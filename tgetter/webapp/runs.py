"""Scans and downloads: preparing a run, the scan cache, "Choose files…", stopping and cancelling."""

import asyncio
import os
import time

from tgetter.engine import make_safe_name
from tgetter.text import fmt_bytes
from tgetter.webapp.common import CANCEL_LOCK_SECONDS, kinds_key, kinds_text, Problem, SCAN_CACHE_MINUTES


class RunsMixin:
    """Scans and downloads. Mixed into Controller."""

    def _prepare(self, chat_ids, values):
        if self.is_downloading():
            raise Problem('A download is already running.')
        if self.conn != 'connected':
            raise Problem('Open a session first.')
        opts = self.save_options(values or {})
        wanted = {int(i) for i in (chat_ids or [])}
        chats = [d for d in self.dialogs if d['id'] in wanted]
        if not chats:
            raise Problem('Select at least one chat.')
        if not opts['kinds']:
            raise Problem('Select at least one media type.')
        empty = self._known_empty([d['id'] for d in chats], opts['kinds'])
        if empty and len(empty) == len(chats):
            names = ', '.join(f'«{d["name"]}»' for d in chats[:3]) + (' …' if len(chats) > 3 else '')
            raise Problem(f'No {kinds_text(opts["kinds"])} were found in {names}. Choose other media types, '
                          'or read the chat list again ("Rescan chats") to check anew.')
        if not opts['out_dir']:
            raise Problem('Choose a download folder.')
        try:
            os.makedirs(opts['out_dir'], exist_ok=True)
        except OSError as e:
            raise Problem(f'Cannot create the folder: {e}')
        self._save_current_session()
        self.selected = wanted
        per_chat = opts['subfolder_per_chat'] or len(chats) > 1
        targets = [(d['entity'], d['name'],
                    os.path.join(opts['out_dir'], make_safe_name(d['name'])) if per_chat else opts['out_dir'])
                   for d in chats]
        names = [d['name'] for d in chats]
        title = ' + '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')
        return opts, targets, title

    def _known_empty(self, chat_ids, kinds):
        key, now = kinds_key(kinds), time.monotonic()
        with self.lock:
            return [cid for cid in chat_ids
                    if now - self.no_media.get(cid, {}).get(key, -1e9) < SCAN_CACHE_MINUTES * 60]

    def no_media_state(self):
        """{chat id: [kinds keys]} that a scan found empty, for the page."""
        now = time.monotonic()
        with self.lock:
            out = {}
            for cid, keys in self.no_media.items():
                fresh = [k for k, t in keys.items() if now - t < SCAN_CACHE_MINUTES * 60]
                if fresh:
                    out[cid] = fresh
            return out

    def _scan_key(self, opts, targets):
        return (tuple(sorted(self.selected)), tuple(sorted(opts['kinds'])), opts['naming'],
                tuple(os.path.normcase(os.path.abspath(t[2])) for t in targets))

    def _remembered(self, key):
        cache = self.scan_cache
        if cache and cache['key'] == key and time.monotonic() - cache['time'] < SCAN_CACHE_MINUTES * 60:
            return cache
        return None

    @staticmethod
    def _refresh_on_disk(cache):
        for i, it in enumerate(cache['items']):
            now = os.path.exists(it.path)
            if now and not it.exists and cache['checked'] is not None:
                cache['checked'].discard(i)
            it.exists = now

    def _begin(self, coro, kind, title, on_ok):
        self.stop_event.clear()
        with self.lock:
            self.run_id += 1
            self.run_kind = kind
            self.run_title = title
            self.stop_pressed_at = None
            self.speed_samples.clear()
        self.download_future = self.submit(coro, on_ok=on_ok, on_err=self._on_run_error)

    def start_download(self, chat_ids, values):
        opts, targets, title = self._prepare(chat_ids, values)
        cache = self._remembered(self._scan_key(opts, targets))
        if cache:
            self._refresh_on_disk(cache)
            self.log(f'Using the file list from the scan at {cache["stamp"]} ({len(cache["items"])} files).')
            self._begin(self.a_run(None, opts, items=list(cache['items']), apply_policy=True),
                        'download', title, self._on_run_finished)
        else:
            self._begin(self.a_run(targets, opts), 'download', title, self._on_run_finished)
        return {'ok': True}

    def choose_files(self, chat_ids, values, rescan=False):
        """Scans for the file list (or reuses the remembered one). The page opens the list when
        poll() reports a new picker token."""
        opts, targets, title = self._prepare(chat_ids, values)
        key = self._scan_key(opts, targets)
        cache = None if rescan else self._remembered(key)
        if cache:
            self._show_picker(opts, cache)
            return {'ok': True, 'ready': True}
        self._begin(self.a_scan_for_picker(targets, opts), 'picker', title,
                    lambda items: self._on_picker_scan(items, opts, key, title))
        return {'ok': True, 'ready': False}

    def _on_picker_scan(self, items, opts, key, title):
        stopped = self.stop_event.is_set()
        cache = {'key': key, 'items': items, 'checked': None, 'time': time.monotonic(),
                 'stamp': time.strftime('%H:%M'), 'title': title}
        with self.lock:
            self.scan_cache = None if stopped else cache   # a stopped scan is not a complete list
        on_disk = sum(1 for it in items if it.exists)
        self.log(f'Scan {"stopped" if stopped else "finished"}: {len(items)} files found, {on_disk} already on disk.')
        if not stopped:
            key, now = kinds_key(opts['kinds']), time.monotonic()
            with self.lock:
                for d in self.dialogs:
                    if d['id'] in self.selected and not any(it.entity is d['entity'] for it in items):
                        self.no_media.setdefault(d['id'], {})[key] = now
        if not items:
            if stopped:
                self.toast('Scan stopped; no files were found before that.')
            else:
                self.toast(f'No {kinds_text(opts["kinds"])} were found in {title}.')
            return
        self._show_picker(opts, cache)

    def _show_picker(self, opts, cache):
        self._refresh_on_disk(cache)
        with self.lock:
            self.picker = {'cache': cache, 'opts': opts}
            self.picker_token += 1

    def picker_items(self):
        with self.lock:
            pk = self.picker
        if not pk:
            return None
        cache = pk['cache']
        preselect = pk['opts']['existing'] == 'overwrite'
        if cache['checked'] is None:
            cache['checked'] = {i for i, it in enumerate(cache['items']) if preselect or not it.exists}
        return {
            'title': cache.get('title', ''), 'stamp': cache['stamp'],
            'items': [[i, it.label, it.filename, it.kind, it.size, it.date.timestamp() if it.date else 0,
                       bool(it.exists)] for i, it in enumerate(cache['items'])],
            'checked': sorted(cache['checked']),
        }

    def picker_done(self, checked, action):
        """The file list was closed: action 'download', 'rescan' or 'close'. The ticks are kept."""
        with self.lock:
            pk = self.picker
            self.picker = None
        if not pk:
            return {'ok': False}
        cache = pk['cache']
        cache['checked'] = {int(i) for i in (checked or []) if 0 <= int(i) < len(cache['items'])}
        if action == 'rescan':
            with self.lock:
                self.scan_cache = None
            return self.choose_files(list(self.selected), pk['opts'], rescan=True)
        if action != 'download':
            if self.scan_cache is cache:
                self.log(f'File list closed. The list and your ticks are kept for {SCAN_CACHE_MINUTES} minutes.')
            return {'ok': True}
        chosen = [cache['items'][i] for i in sorted(cache['checked'])]
        if not chosen:
            raise Problem('No files are selected.')
        self.log(f'Selected {len(chosen)} file(s), {fmt_bytes(sum(i.size for i in chosen))}.')
        self._begin(self.a_run(None, pk['opts'], items=chosen), 'download', cache.get('title', ''),
                    self._on_run_finished)
        return {'ok': True}

    def stop_after_current(self):
        if not self.is_downloading():
            return {'ok': False}
        self.stop_event.set()
        with self.lock:
            self.stop_pressed_at = time.monotonic()
        self.log('Stopping: files that are downloading now will be finished, no new files will be started. '
                 f'"Cancel" becomes available again in {CANCEL_LOCK_SECONDS} seconds.')
        return {'ok': True}

    def cancel_download(self):
        if self.is_downloading():
            self.download_future.cancel()
        return {'ok': True}

    def _on_run_finished(self, _):
        p = self.progress
        if self.run_kind != 'download':
            return
        if p.phase == 'stopped' and not p.files_total:
            self.log('Stopped during the scan; nothing was downloaded.')
            return
        text = (f'{"Stopped" if p.phase == "stopped" else "Finished"}: downloaded {p.ok}, '
                f'skipped (already existed) {p.skipped}, errors {p.errors}'
                + (f', not started {p.stopped}' if p.stopped else '') + '.')
        self.log(text)
        self.toast(text, 'error' if p.errors else 'ok')

    def _on_run_error(self, exc):
        with self.progress.lock:
            self.progress.phase = 'cancelled'
            self.progress.end_time = time.monotonic()
            self.progress.active.clear()
        if isinstance(exc, asyncio.CancelledError):
            self.log('Download cancelled. Partially downloaded .part files will be replaced next time.')
        else:
            self.log(f'Download stopped with an error: {exc!r}')
            self.toast(f'Download stopped: {exc}', 'error')
