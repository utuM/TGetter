"""Scanning chats and downloading files; mixed into the window's Controller (tgetter/webapp/).

The host provides: client, progress, stop_event, log(text), and ask_ui(fn, *args) with
_dlg_exists(path, existing_size, new_size) -> (redownload, apply_to_all)."""

import asyncio
import os
import time

from telethon.errors import FileReferenceExpiredError, FloodWaitError
from telethon.tl.types import MessageMediaDocument

from tgetter.engine import (CHUNKED_MIN_SIZE, Item, MAX_ATTEMPTS, build_filename, classify, download_chunked,
                            extract_media, media_size)
from tgetter.text import fmt_bytes


class DownloaderMixin:
    """Scanning chats and downloading files (runs in the asyncio thread)."""

    async def a_scan(self, targets, opts, mode):
        """Collects the files to download.
        mode 'policy': applies the "if the file already exists" option (may ask the user);
        mode 'all':    returns every file and only marks those already on disk (for the file picker)."""
        p = self.progress
        kinds = set(opts['kinds'])
        ask_state = {}
        items = []

        self.log(f'Scanning {len(targets)} chat(s) for: {", ".join(sorted(kinds))}')
        for entity, label, out_dir in targets:
            if self.stop_event.is_set():
                break
            os.makedirs(out_dir, exist_ok=True)
            scanned = found = existing = locked = skipped_here = 0
            async for msg in self.client.iter_messages(entity):
                if self.stop_event.is_set():
                    self.log(f'[{label}] scan stopped on request after {scanned} messages.')
                    break
                scanned += 1
                if scanned % 100 == 0:
                    p.scan_text = f'Scanning «{label}»: {scanned} messages, {found} files found'
                for index, media in extract_media(msg):
                    if media is None:
                        locked += 1
                        continue
                    kind = classify(media)
                    if kind not in kinds:
                        continue
                    fname = build_filename(msg.id, index, media, opts['naming'])
                    path = os.path.join(out_dir, fname)
                    size = media_size(media)
                    exists = os.path.exists(path)
                    if exists:
                        existing += 1
                        if mode == 'policy' and not await self._redownload_existing(path, size, opts, ask_state):
                            skipped_here += 1
                            continue
                    found += 1
                    items.append(Item(entity, label, msg.id, index, media, out_dir, fname, size,
                                      kind, msg.date, exists))
            self.log(f'[{label}] folder: {os.path.abspath(out_dir)}')
            if mode == 'policy':
                with p.lock:
                    p.skipped += skipped_here
                self.log(f'[{label}] messages: {scanned}, to download: {found}, '
                         f'skipped as already downloaded: {skipped_here}'
                         + (f', paid media not bought: {locked}' if locked else ''))
            else:
                self.log(f'[{label}] messages: {scanned}, files found: {found}, already on disk: {existing}'
                         + (f', paid media not bought: {locked}' if locked else ''))
        return items

    async def _redownload_existing(self, path, size, opts, ask_state):
        """Applies the "if the file already exists" option to one existing file.
        ask_state is shared within one run, so "do the same for all" is remembered."""
        policy = opts['existing']
        if policy != 'ask':
            return policy == 'overwrite'
        if 'remembered' not in ask_state:
            redownload, apply_all = await self.ask_ui(self._dlg_exists, path, os.path.getsize(path), size)
            if not apply_all:
                return redownload
            ask_state['remembered'] = redownload
        return ask_state['remembered']

    async def a_filter_existing(self, items, opts):
        """Applies the "if the file already exists" option to a remembered file list."""
        p = self.progress
        keep, skipped, ask_state = [], 0, {}
        for it in items:
            if self.stop_event.is_set():
                break
            if it.exists and not await self._redownload_existing(it.path, it.size, opts, ask_state):
                skipped += 1
                continue
            keep.append(it)
        with p.lock:
            p.skipped += skipped
        self.log(f'From the remembered list: to download {len(keep)}, skipped as already downloaded {skipped}.')
        return keep

    async def a_scan_for_picker(self, targets, opts):
        p = self.progress
        with p.lock:
            p.reset()
            p.phase = 'scan'
        items = await self.a_scan(targets, opts, 'all')
        with p.lock:
            p.phase = 'idle'
        return items

    async def a_run(self, targets, opts, items=None, apply_policy=False):
        """Downloads the given items, or scans the targets first when items is None.
        apply_policy: items come from a remembered scan, so the "already exists" option still applies."""
        p = self.progress
        with p.lock:
            p.reset()
            p.phase = 'scan'
        if items is None or apply_policy:
            if items is None:
                items = await self.a_scan(targets, opts, 'policy')
            else:
                items = await self.a_filter_existing(items, opts)
            if self.stop_event.is_set():
                with p.lock:
                    p.phase = 'stopped'
                    p.start_time = p.end_time = time.monotonic()
                return

        with p.lock:
            p.files_total = len(items)
            p.bytes_total = sum(i.size for i in items)
            p.phase = 'download'
            p.start_time = time.monotonic()
        self.log(f'Total to download: {len(items)} files, {fmt_bytes(p.bytes_total)}; '
                 f'{opts["parallel"]} at once, {opts["parts"]} chunks per big file.')

        sem = asyncio.Semaphore(opts['parallel'])
        # return_exceptions: one failing file must never end the run while other downloads keep going.
        await asyncio.gather(*(self.a_download_safe(sem, it, opts['parts']) for it in items),
                             return_exceptions=True)

        with p.lock:
            p.phase = 'stopped' if self.stop_event.is_set() else 'done'
            p.end_time = time.monotonic()

    async def a_download_safe(self, sem, it, parts):
        try:
            return await self.a_download_one(sem, it, parts)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            p = self.progress
            with p.lock:
                p.active.pop(id(it), None)
                p.errors += 1
                p.bytes_finished += it.size
                p.finished.append({'chat': it.label, 'file': it.filename, 'kind': it.kind, 'size': it.size,
                                   'ok': False, 'note': f'unexpected error {e!r}', 'path': it.path})
            self.log(f'[{it.label}] {it.filename}: unexpected error {e!r}')
            return 'error'

    async def a_download_one(self, sem, it, parts):
        p = self.progress
        key = id(it)
        # Each file is written to a temporary .part file and renamed only when complete,
        # so an interrupted download never leaves a broken file under the final name.
        part_path = it.path + '.part'

        async with sem:
            if self.stop_event.is_set():
                with p.lock:
                    p.stopped += 1
                return 'stopped'
            with p.lock:
                p.active[key] = [it.label, it.filename, 0, it.size, time.monotonic()]
            last = 0

            def on_progress(cur, total):
                nonlocal last
                delta = cur - last if cur >= last else cur
                last = cur
                with p.lock:
                    p.transferred += max(delta, 0)
                    a = p.active.get(key)
                    if a:
                        a[2] = cur
                        if total:
                            a[3] = total

            def finish(result, message=None):
                with p.lock:
                    a = p.active.pop(key, None)
                    if result == 'ok':
                        p.ok += 1
                        try:
                            p.bytes_finished += os.path.getsize(it.path)
                        except OSError:
                            p.bytes_finished += it.size
                    else:
                        p.errors += 1
                        # Count the bytes as "handled" so the overall bar can still reach 100%.
                        p.bytes_finished += a[3] if a else it.size
                    p.finished.append({'chat': it.label, 'file': it.filename, 'kind': it.kind,
                                       'size': it.size, 'ok': result == 'ok',
                                       'note': '' if result == 'ok' else (message or ''), 'path': it.path})
                    done = p.ok + p.errors
                    total = p.files_total
                if message:
                    self.log(f'[{it.label}] {it.filename}: {message} ({done}/{total})')

            attempt = 0
            while attempt < MAX_ATTEMPTS:
                attempt += 1
                last = 0
                with p.lock:
                    if key in p.active:
                        p.active[key][2] = 0
                try:
                    if os.path.exists(part_path):
                        os.remove(part_path)
                    doc = it.media.document if isinstance(it.media, MessageMediaDocument) else None
                    if parts > 1 and doc is not None and (doc.size or 0) >= CHUNKED_MIN_SIZE:
                        await download_chunked(self.client, doc, part_path, parts, on_progress)
                        saved = part_path
                    else:
                        saved = await self.client.download_media(it.media, part_path,
                                                                 progress_callback=on_progress)
                        if saved is None:
                            finish('error', 'the message has no file to download')
                            return 'error'
                    os.replace(saved, it.path)
                    finish('ok', 'done')
                    return 'ok'
                except FloodWaitError as e:
                    # FloodWait does not use up an attempt.
                    attempt -= 1
                    self.log(f'[{it.label}] {it.filename}: Telegram asks to wait {e.seconds} s')
                    await asyncio.sleep(e.seconds + 1)
                except FileReferenceExpiredError:
                    # File references expire after a while, so the message is fetched again for a fresh one.
                    try:
                        msg = await self.client.get_messages(it.entity, ids=it.msg_id)
                        fresh = dict(extract_media(msg)).get(it.index) if msg else None
                        if fresh is None:
                            finish('error', 'the message is no longer available')
                            return 'error'
                        it.media = fresh
                    except Exception as e:
                        finish('error', f'could not refresh the file reference: {e!r}')
                        return 'error'
                except asyncio.CancelledError:
                    with p.lock:
                        p.active.pop(key, None)
                    raise
                except Exception as e:
                    if attempt >= MAX_ATTEMPTS:
                        finish('error', f'error {e!r}')
                        return 'error'
                    self.log(f'[{it.label}] {it.filename}: error {e!r}, retrying ({attempt}/{MAX_ATTEMPTS})')
                    await asyncio.sleep(2 * attempt)

            finish('error', 'attempts exhausted')
            return 'error'
