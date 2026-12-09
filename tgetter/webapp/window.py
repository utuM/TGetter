"""Opening the window (pywebview) and wiring its events to the controller and the page."""

import os
import sys
import threading

from tgetter.paths import APP_NAME, signal_ready
from tgetter.webapp.api import Api
from tgetter.webapp.chrome import (app_user_model_id, enable_app_region, fit_maximized_bounds, fit_window,
                                   MIN_SIZE, round_corners, WINDOW_SIZE)
from tgetter.webapp.common import ICON, WEB_DIR
from tgetter.webapp.controller import Controller


def run():
    """Opens the window. Returns False if pywebview or a web view is not available."""
    try:
        import webview
    except ImportError:
        return False
    app_user_model_id()
    controller = Controller()
    api = Api(controller)
    frameless = sys.platform == 'win32'   # elsewhere the system frame stays (no native resize from the page)
    api._app_region = frameless and enable_app_region()
    width, height = WINDOW_SIZE     # fit_window() adapts it to the monitor before the window shows
    theme = controller.cfg.get('theme', 'auto')
    window = webview.create_window(
        f'{APP_NAME}', url=os.path.join(WEB_DIR, 'index.html'), js_api=api,
        width=width, height=height, min_size=MIN_SIZE, frameless=frameless, easy_drag=False,
        shadow=True, background_color='#F7F4FA' if theme == 'light' else '#1B1622', text_select=False)
    api._attach(window)

    def on_shown():
        round_corners(window)
        fit_maximized_bounds(window)
        signal_ready()

    def tell_page(maximized):
        threading.Thread(target=lambda: window.evaluate_js(f'window.app && app.setMaximized({str(maximized).lower()})'),
                         daemon=True).start()

    def on_closing():
        if not api._quitting:
            # The page asks "Ready to close?" and the session question, then calls Api.quit().
            threading.Thread(target=lambda: window.evaluate_js('window.app && app.requestClose()'),
                             daemon=True).start()
            return False
        return True

    window.events.before_show += lambda: fit_window(window)
    window.events.shown += on_shown
    window.events.closing += on_closing
    window.events.maximized += lambda: tell_page(True)
    window.events.restored += lambda: tell_page(False)
    window.events.moved += lambda *a: fit_maximized_bounds(window)   # another monitor may have another work area
    try:
        webview.start(debug=bool(os.environ.get('TGETTER_WEB_DEBUG')), private_mode=True, icon=ICON)
    except Exception as exc:   # no usable web view (missing WebView2 runtime, no GTK WebKit, ...)
        controller.log(f'The styled window could not start: {exc!r}')
        controller.shutdown('keep')
        return False
    if not api._quitting:
        controller.shutdown('keep')
    return True
