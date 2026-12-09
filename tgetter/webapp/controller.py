"""Controller: all state behind the window, and the work, without the window itself.

It is put together from mixins: SessionsMixin (accounts.py), ChatsMixin (chats.py), RunsMixin (runs.py)
and DownloaderMixin (tgetter/downloader.py). This module has the shared plumbing (log, toasts,
prompts, the asyncio loop), the start-up data and options, the page's poll, and closing."""

import asyncio
import concurrent.futures
import itertools
import os
import sys
import threading
import time
from collections import deque

from tgetter import __version__
from tgetter.downloader import DownloaderMixin
from tgetter.engine import HAS_CRYPTG, KIND_LABELS, NAMING_LABELS, Progress
from tgetter.paths import APP_NAME, CONFIG_DIR, load_config, save_config, SESSIONS_DIR
from tgetter.sessions import MIN_PASSWORD_LEN
from tgetter.text import fmt_bytes, fmt_eta, fmt_time
from tgetter.webapp.accounts import SessionsMixin
from tgetter.webapp.chats import ChatsMixin
from tgetter.webapp.common import CANCEL_LOCK_SECONDS, LOG_KEEP, Problem
from tgetter.webapp.runs import RunsMixin


class Controller(SessionsMixin, ChatsMixin, RunsMixin, DownloaderMixin):
    """Everything behind the styled window, without the window."""

    def __init__(self, cfg=None, start_loop=True):
        self.cfg = cfg if cfg is not None else load_config()
        self.lock = threading.RLock()
        self.session_lock = threading.Lock()
        self.progress = Progress()
        self.stop_event = threading.Event()
        self.client = None
        self.me = None
        self.current = None          # {'info', 'keys', 'payload', 'created', 'client'}
        self.conn = 'none'           # none | connecting | connected
        self.dialogs = []
        self.chats_rev = 0
        self.chats_loading = False
        self.chats_found = 0         # counted while the chat list is being read
        self.conn_stage = ''         # what signing in is doing right now, for the page
        self.sessions_rev = 0
        self.selected = set()
        # Chats a full scan found nothing in, per set of media types: {chat id: {kinds key: time}}.
        # Scanning them again for the same types is refused until the list is read again.
        self.no_media = {}
        # chat photos: downloaded one by one in the background (visible chats first), kept in memory
        self.photos = {}             # chat id -> data: URL ('' when the chat has none)
        self.photos_rev = 0
        self._photo_events = []      # (rev, chat id), so the page asks only for new ones
        self._photo_queue = deque()
        self._photo_entities = {}
        self._photo_worker = None
        self.account_photo = ''
        self.download_future = None
        self.run_id = 0
        self.run_title = ''
        self.run_kind = ''           # 'download' | 'picker'
        self.stop_pressed_at = None
        self.scan_cache = None
        self.picker_token = 0        # grows when a scan for "Choose files…" is ready to show
        self.picker = None           # {'cache', 'opts'} for the list being shown
        self.speed_samples = deque()
        self._log = deque(maxlen=LOG_KEEP)
        self._log_seq = 0
        self._prompts = {}
        self._prompt_ids = itertools.count(1)
        self._toasts = deque(maxlen=20)
        self._toast_seq = 0
        self.loop = asyncio.new_event_loop()
        if start_loop:
            threading.Thread(target=self._run_loop, name='tgetter-asyncio', daemon=True).start()
        self.log(f'Data folder: {CONFIG_DIR}')
        if not HAS_CRYPTG:
            self.log('Warning: cryptg is not installed, so downloads will be slower.')

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    # ------------------------------------------------------------------ plumbing
    def log(self, text):
        with self.lock:
            self._log_seq += 1
            self._log.append((self._log_seq, f'{time.strftime("%H:%M:%S")}  {text}'))

    def toast(self, text, level='info'):
        with self.lock:
            self._toast_seq += 1
            self._toasts.append({'id': self._toast_seq, 'text': text, 'level': level})

    def submit(self, coro, on_ok=None, on_err=None):
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def done(f):
            if f.cancelled():
                if on_err:
                    on_err(asyncio.CancelledError())
                return
            exc = f.exception()
            if exc is not None:
                if on_err:
                    on_err(exc)
                else:
                    self.log(f'Error: {exc!r}')
            elif on_ok:
                on_ok(f.result())

        fut.add_done_callback(done)
        return fut

    async def ask_page(self, spec):
        """Shows a prompt in the page and waits for its answer (None when dismissed)."""
        fut = concurrent.futures.Future()
        with self.lock:
            pid = next(self._prompt_ids)
            self._prompts[pid] = {'spec': spec, 'future': fut}
        try:
            return await asyncio.wrap_future(fut)
        finally:
            with self.lock:
                self._prompts.pop(pid, None)

    def answer(self, pid, value):
        with self.lock:
            prompt = self._prompts.get(int(pid))
        if prompt and not prompt['future'].done():
            prompt['future'].set_result(value)

    # DownloaderMixin asks "the file already exists" through these two.
    async def ask_ui(self, fn, *args):
        spec = fn(*args)
        answer = await self.ask_page(spec)
        if spec.get('kind') == 'exists':
            answer = answer or {}
            return bool(answer.get('redownload')), bool(answer.get('all'))
        return answer

    def _dlg_exists(self, path, existing_size, new_size):
        return {'kind': 'exists', 'path': path, 'existing': fmt_bytes(existing_size),
                'size': fmt_bytes(new_size) if new_size else 'unknown'}

    def is_downloading(self):
        return self.download_future is not None and not self.download_future.done()

    def _check_idle(self):
        if self.is_downloading():
            raise Problem('Stop the download first.')

    # ------------------------------------------------------------------ start-up data
    def init(self):
        with self.lock:
            return {
                'app': APP_NAME, 'version': __version__, 'platform': sys.platform,
                'options': self.options(), 'theme': self.cfg.get('theme', 'auto'),
                'kinds': KIND_LABELS, 'namings': NAMING_LABELS,
                'sessionsDir': SESSIONS_DIR, 'dataDir': CONFIG_DIR,
                'minPassword': MIN_PASSWORD_LEN, 'hasCryptg': HAS_CRYPTG,
            }

    def options(self):
        c = self.cfg
        return {'out_dir': c.get('out_dir', ''), 'subfolder_per_chat': bool(c.get('subfolder_per_chat', True)),
                'kinds': list(c.get('kinds', ['photo', 'video'])), 'existing': c.get('existing', 'skip'),
                'naming': c.get('naming', 'id'), 'parallel': int(c.get('parallel', 2)),
                'parts': int(c.get('parts', 4))}

    def save_options(self, values):
        """Validates and remembers the download options. Returns the stored values."""
        values = values or {}
        with self.lock:
            opts = self.options()
            if 'out_dir' in values:
                opts['out_dir'] = str(values['out_dir'] or '').strip()
            if 'subfolder_per_chat' in values:
                opts['subfolder_per_chat'] = bool(values['subfolder_per_chat'])
            if 'kinds' in values:
                opts['kinds'] = [k for k in KIND_LABELS if k in (values['kinds'] or [])]
            if values.get('existing') in ('skip', 'ask', 'overwrite'):
                opts['existing'] = values['existing']
            if values.get('naming') in NAMING_LABELS:
                opts['naming'] = values['naming']
            for key in ('parallel', 'parts'):
                if key in values:
                    try:
                        opts[key] = max(1, min(16, int(values[key])))
                    except (TypeError, ValueError):
                        pass
            self.cfg.update(opts)
            save_config(self.cfg)
            return opts

    def set_theme(self, mode):
        if mode in ('auto', 'dark', 'light'):
            with self.lock:
                self.cfg['theme'] = mode
                save_config(self.cfg)
        return self.cfg.get('theme', 'auto')

    # ------------------------------------------------------------------ the page's poll
    def _run_state(self):
        p = self.progress
        now = time.monotonic()
        with p.lock:
            phase = p.phase
            files_total, ok, errors, skipped, stopped = p.files_total, p.ok, p.errors, p.skipped, p.stopped
            bytes_total = p.bytes_total
            active = [list(a) for a in p.active.values()]
            bytes_done = p.bytes_finished + sum(a[2] for a in active)
            transferred, start, end = p.transferred, p.start_time, p.end_time
            scan_text = p.scan_text
        samples = self.speed_samples
        if phase == 'download':
            samples.append((now, transferred))
            while len(samples) > 2 and now - samples[0][0] > 5:
                samples.popleft()
        speed = 0.0
        if len(samples) >= 2 and samples[-1][0] - samples[0][0] > 0.3:
            speed = (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0])
        running = self.is_downloading()
        if phase == 'done':
            frac = 1.0   # real file sizes can differ a little from what Telegram reports
        elif bytes_total:
            frac = min(1.0, bytes_done / bytes_total)
        else:
            frac = (ok + errors) / files_total if files_total else 0.0
        elapsed = ((end or now) - start) if start else 0
        eta = (bytes_total - bytes_done) / speed if (speed > 0 and phase == 'download') else None
        stop_at = self.stop_pressed_at
        return {
            'id': self.run_id, 'kind': self.run_kind, 'title': self.run_title, 'phase': phase,
            'running': running, 'stopping': self.stop_event.is_set() and running,
            'canCancel': running and (stop_at is None or now - stop_at >= CANCEL_LOCK_SECONDS),
            'cancelIn': max(0, int(CANCEL_LOCK_SECONDS - (now - stop_at))) if (running and stop_at) else 0,
            'pct': round(frac * 100, 1), 'files': files_total, 'done': ok + errors, 'ok': ok, 'errors': errors,
            'skipped': skipped, 'notStarted': stopped, 'bytesDone': fmt_bytes(bytes_done),
            'bytesTotal': fmt_bytes(bytes_total), 'speed': f'{fmt_bytes(speed)}/s' if phase == 'download' else '',
            'avgSpeed': fmt_bytes(transferred / elapsed) + '/s' if elapsed > 0 and phase != 'download' else '',
            'eta': fmt_eta(eta), 'elapsed': fmt_time(elapsed), 'scanText': scan_text,
            'active': [{'chat': a[0], 'file': a[1], 'pct': round(a[2] * 100 / a[3]) if a[3] else 0,
                        'size': f'{fmt_bytes(a[2])} / {fmt_bytes(a[3])}' if a[3] else fmt_bytes(a[2])}
                       for a in active],
        }

    def poll(self, since=None):
        """News for the page since its last poll. since: {'log', 'run', 'fin', 'toast'}."""
        since = since or {}
        state = self._run_state()
        with self.lock:
            log_after = int(since.get('log', 0) or 0)
            lines = [text for seq, text in self._log if seq > log_after]
            prompts = [{'id': pid, **p['spec']} for pid, p in self._prompts.items()]
            toasts = [t for t in self._toasts if t['id'] > int(since.get('toast', 0) or 0)]
            out = {
                'account': self.account(), 'sessionsRev': self.sessions_rev,
                'chatsRev': self.chats_rev, 'chatsLoading': self.chats_loading, 'photosRev': self.photos_rev,
                'activity': self._activity(), 'noMedia': self.no_media_state(),
                'run': state, 'prompts': prompts, 'pickerToken': self.picker_token,
                'log': lines[-500:], 'logSeq': self._log_seq,
                'toasts': toasts, 'toastSeq': self._toast_seq,
            }
        with self.progress.lock:
            finished = self.progress.finished
            start = int(since.get('fin', 0) or 0) if int(since.get('run', -1)) == state['id'] else 0
            out['finished'] = [{'chat': f['chat'], 'file': f['file'], 'kind': f['kind'], 'ok': f['ok'],
                                'size': fmt_bytes(f['size']), 'note': f['note']} for f in finished[start:]]
            out['finishedReset'] = start == 0
            out['finSeq'] = len(finished)
        return out

    def finished_path(self, index):
        with self.progress.lock:
            try:
                return self.progress.finished[int(index)]['path']
            except (IndexError, ValueError):
                return None

    # ------------------------------------------------------------------ closing
    def shutdown(self, action='keep'):
        """Ends everything: stops a download, saves or deletes the session, stops the loop.
        action: 'keep' | 'delete' | 'delete_logout'."""
        if self.is_downloading():
            self.download_future.cancel()
        for prompt in list(self._prompts.values()):
            if not prompt['future'].done():
                prompt['future'].set_result(None)
        session_path = self.current['info']['path'] if self.current else None
        self._save_current_session()

        async def a_shutdown():
            if self.client is None:
                return
            if action == 'delete_logout':
                try:
                    await self.client.log_out()
                    return
                except Exception:
                    pass
            await self.client.disconnect()

        if self.loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(a_shutdown(), self.loop).result(timeout=10)
            except Exception:
                pass
        if action in ('delete', 'delete_logout') and session_path:
            try:
                os.remove(session_path)
            except OSError:
                pass
        self.loop.call_soon_threadsafe(self.loop.stop)
