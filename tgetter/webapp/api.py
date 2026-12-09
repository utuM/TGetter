"""Api: what the page's JavaScript calls (window.pywebview.api.*). Each call runs in its own
thread (pywebview); errors meant for people come back as {"error": text}."""

import os
import webbrowser

from tgetter.webapp.chrome import (center_next_dialog, is_maximized, start_edge_resize, start_manual_drag,
                                   toggle_maximize)
from tgetter.webapp.common import open_path, Problem


# ---------------------------------------------------------------------- the API the page calls
def _guard(fn):
    """Problems become {'error': text} for the page instead of exceptions."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Problem as e:
            return {'error': str(e)}
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


class Api:
    """Methods the page calls. Kept thin: the work is in Controller."""

    def __init__(self, controller):
        self._c = controller
        self._window = None
        self._quitting = False
        self._app_region = False

    def _attach(self, window):
        # pywebview exposes public attributes to the page too; the window stays private
        self._window = window

    def init(self):
        info = self._c.init()
        info['frameless'] = bool(self._window is not None and getattr(self._window, 'frameless', False))
        info['appRegion'] = self._app_region
        info['maximized'] = is_maximized(self._window)
        return info

    def poll(self, since=None):
        return self._c.poll(since)

    def answer(self, pid, value):
        self._c.answer(pid, value)

    # sessions
    def sessions(self):
        return self._c.sessions()

    def suggest_name(self):
        return {'name': self._c.suggest_name(), **self._c.legacy_api()}

    @_guard
    def create_session(self, form):
        return self._c.create_session(form or {})

    @_guard
    def open_session(self, path, password):
        return self._c.open_session(path, password)

    @_guard
    def protect_session(self, path, form):
        return self._c.protect_session(path, form or {})

    @_guard
    def check_plain(self, path):
        return self._c.check_plain(path)

    @_guard
    def change_api_keys(self, path, password, form):
        return self._c.change_api_keys(path, password, form or {})

    @_guard
    def change_password(self, path, password, form):
        return self._c.change_password(path, password, form or {})

    @_guard
    def delete_session(self, path):
        return self._c.delete_session(path)

    @_guard
    def close_session(self):
        return self._c.close_session()

    @_guard
    def logout(self):
        return self._c.logout()

    @_guard
    def import_session(self):
        import webview
        center_next_dialog(self._window)
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN, directory=os.path.expanduser('~'),
            file_types=('Telegram session (*.session)', 'All files (*.*)'))
        if not result:
            return None
        path = result[0] if isinstance(result, (list, tuple)) else result
        return self._c.check_plain(path)

    # chats and options
    def chats(self):
        return self._c.chats()

    def refresh_chats(self):
        return self._c.refresh_chats()

    def photos(self, since=0):
        return self._c.photos_since(since)

    def photo_priority(self, ids):
        return self._c.photo_priority(ids)

    def save_options(self, values):
        return self._c.save_options(values)

    def set_theme(self, mode):
        theme = self._c.set_theme(mode)
        return theme

    def choose_folder(self, current=''):
        import webview
        center_next_dialog(self._window)
        start = current or self._c.cfg.get('out_dir') or os.path.expanduser('~')
        if not os.path.isdir(start):
            start = os.path.expanduser('~')
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        if not result:
            return None
        return result[0] if isinstance(result, (list, tuple)) else result

    def open_folder(self, path=''):
        path = str(path or self._c.cfg.get('out_dir') or '').strip()
        if path:
            os.makedirs(path, exist_ok=True)
            open_path(path)

    def show_finished(self, index):
        path = self._c.finished_path(index)
        if path and os.path.exists(path):
            open_path(os.path.dirname(path))

    def open_api_page(self):
        webbrowser.open('https://my.telegram.org/apps')

    # downloads
    @_guard
    def start_download(self, chat_ids, values):
        return self._c.start_download(chat_ids, values)

    @_guard
    def choose_files(self, chat_ids, values, rescan=False):
        return self._c.choose_files(chat_ids, values, bool(rescan))

    def picker_items(self):
        return self._c.picker_items()

    @_guard
    def picker_done(self, checked, action):
        return self._c.picker_done(checked, action)

    def stop_after_current(self):
        return self._c.stop_after_current()

    def cancel_download(self):
        return self._c.cancel_download()

    # window
    def quit(self, action='keep'):
        """The page has asked every closing question; closes for real."""
        self._quitting = True
        self._c.shutdown(action if action in ('keep', 'delete', 'delete_logout') else 'keep')
        self._window.destroy()

    def win_minimize(self):
        self._window.minimize()

    def win_toggle_maximize(self):
        return toggle_maximize(self._window)

    def win_drag(self):
        """Fallback when the title bar cannot be a native drag area."""
        if not self._app_region:
            start_manual_drag(self._window)

    def win_resize(self, edge):
        start_edge_resize(self._window, str(edge))
