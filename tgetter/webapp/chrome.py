"""Windows window chrome: dragging, resizing, maximizing and the size of the frameless window."""

import os
import sys
import threading
import time


# ---------------------------------------------------------------------- Windows window chrome
# On Windows the window has no system frame: the page draws the title bar with the tabs, as in
# the design. WebView2's "non-client region" support turns the page's `app-region: drag` areas
# into a real title bar, so Windows itself moves the window: snapping to screen edges, Snap
# Layouts and double-click to maximize all work. The edges are resized by a short tracking loop
# started from the page's invisible grips.
_RESIZE_EDGES = ('left', 'right', 'top', 'bottom', 'top-left', 'top-right', 'bottom-left', 'bottom-right')


def enable_app_region():
    """Lets CSS `app-region: drag` areas act as the window's title bar (WebView2 1.0.2420+).
    pywebview has no switch for it, so its WebView2 start-up handler is wrapped."""
    if sys.platform != 'win32':
        return False
    try:
        from webview.platforms import edgechromium
    except Exception:
        return False
    original = edgechromium.EdgeChrome.on_webview_ready
    if getattr(original, '_tgetter', False):
        return True

    def on_webview_ready(self, sender, args):
        if args.IsSuccess:
            try:
                sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
            except Exception:
                pass
        return original(self, sender, args)

    on_webview_ready._tgetter = True
    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready
    return True


def _hwnd(window):
    if sys.platform != 'win32' or window is None:
        return 0
    try:
        return int(window.native.Handle.ToInt64())
    except Exception:
        return 0


def _on_ui_thread(window, fn):
    """Runs fn on the window's UI thread (WinForms controls may only be changed there)."""
    try:
        from System import Action
        form = window.native
        if form.InvokeRequired:
            form.Invoke(Action(fn))
        else:
            fn()
    except Exception:
        pass


def fit_maximized_bounds(window):
    """A frameless window maximizes over the whole screen, taskbar included. Limiting its
    maximized size to the monitor's work area keeps the taskbar visible."""
    if sys.platform != 'win32' or window is None:
        return

    def apply():
        from System.Drawing import Rectangle
        from System.Windows.Forms import Screen
        form = window.native
        screen = Screen.FromHandle(form.Handle)
        work, bounds = screen.WorkingArea, screen.Bounds
        # Relative to the monitor, as Windows expects for a maximized window's position.
        form.MaximizedBounds = Rectangle(work.X - bounds.X, work.Y - bounds.Y, work.Width, work.Height)
    _on_ui_thread(window, apply)


def _mouse_down():
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)


def _cursor():
    import ctypes
    from ctypes import wintypes
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _window_rect(hwnd):
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _work_area(hwnd):
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT),
                    ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    r = info.rcWork
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _dpi_scale(hwnd):
    import ctypes
    try:
        return ctypes.windll.user32.GetDpiForWindow(hwnd) / 96.0
    except Exception:
        return 1.0


def start_edge_resize(window, edge, min_size=None):
    """Resizes the window from an edge while the left mouse button is held (a short loop in a
    helper thread). The page shows invisible grips along the edges that start it."""
    hwnd = _hwnd(window)
    if not hwnd or edge not in _RESIZE_EDGES or not _mouse_down():
        return
    import ctypes
    user32 = ctypes.windll.user32
    scale = _dpi_scale(hwnd)
    min_w, min_h = (int(v * scale) for v in (min_size or MIN_SIZE))
    x0, y0, w0, h0 = _window_rect(hwnd)
    cx0, cy0 = _cursor()

    def track():
        last = None
        while _mouse_down():
            cx, cy = _cursor()
            dx, dy = cx - cx0, cy - cy0
            x, y, w, h = x0, y0, w0, h0
            if 'left' in edge:
                w = max(min_w, w0 - dx)
                x = x0 + w0 - w
            if 'right' in edge:
                w = max(min_w, w0 + dx)
            if edge.startswith('top'):
                h = max(min_h, h0 - dy)
                y = y0 + h0 - h
            if edge.startswith('bottom'):
                h = max(min_h, h0 + dy)
            if (x, y, w, h) != last:
                user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004 | 0x0010)   # NOZORDER | NOACTIVATE
                last = (x, y, w, h)
            time.sleep(0.008)
    threading.Thread(target=track, name='tgetter-resize', daemon=True).start()


def start_manual_drag(window):
    """Moves the window while the left mouse button is held. Only used when WebView2 is too old
    for `app-region: drag` (no snapping then)."""
    hwnd = _hwnd(window)
    if not hwnd or not _mouse_down():
        return
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsZoomed(hwnd):
        return
    x0, y0, _, _ = _window_rect(hwnd)
    cx0, cy0 = _cursor()

    def track():
        while _mouse_down():
            cx, cy = _cursor()
            user32.SetWindowPos(hwnd, 0, x0 + cx - cx0, y0 + cy - cy0, 0, 0, 0x0001 | 0x0004 | 0x0010)
            time.sleep(0.008)
    threading.Thread(target=track, name='tgetter-drag', daemon=True).start()


def toggle_maximize(window):
    """Maximizes (within the work area, see fit_maximized_bounds) or restores. Returns True when
    the window is now maximized."""
    hwnd = _hwnd(window)
    if not hwnd:
        try:
            window.maximize()
        except Exception:
            pass
        return True
    import ctypes
    if ctypes.windll.user32.IsZoomed(hwnd):
        window.restore()
        return False
    fit_maximized_bounds(window)
    window.maximize()
    return True


def is_maximized(window):
    hwnd = _hwnd(window)
    if not hwnd:
        return False
    import ctypes
    return bool(ctypes.windll.user32.IsZoomed(hwnd))


# Default window size in scaled pixels, and the most of the screen's free area it may take.
WINDOW_SIZE = (1000, 680)
MIN_SIZE = (820, 560)
SCREEN_SHARE = (0.72, 0.82)


def fit_window(window):
    """Sizes the window for the monitor it is on: the default size, but never more than a share of
    the screen's free area (the taskbar is not part of it), and centred. Runs before the window is
    shown. The move is asynchronous: the window's own thread is waiting for this to finish."""
    hwnd = _hwnd(window)
    if not hwnd:
        return
    import ctypes
    scale = _dpi_scale(hwnd)
    ax, ay, aw, ah = _work_area(hwnd)
    w = max(int(MIN_SIZE[0] * scale), min(int(WINDOW_SIZE[0] * scale), int(aw * SCREEN_SHARE[0])))
    h = max(int(MIN_SIZE[1] * scale), min(int(WINDOW_SIZE[1] * scale), int(ah * SCREEN_SHARE[1])))
    w, h = min(w, aw), min(h, ah)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, ax + (aw - w) // 2, ay + (ah - h) // 2, w, h,
                                      0x0004 | 0x0010 | 0x4000)   # NOZORDER | NOACTIVATE | ASYNCWINDOWPOS


def round_corners(window):
    """Windows 11: rounded corners for the frameless window."""
    hwnd = _hwnd(window)
    if not hwnd:
        return
    import ctypes
    value = ctypes.c_int(2)    # DWMWCP_ROUND
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(value), ctypes.sizeof(value))


def center_next_dialog(window, timeout=5.0):
    """Windows opens file dialogs where it last put them, so a helper thread centres the next one
    over the window once it appears."""
    parent = _hwnd(window)
    if not parent:
        return
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    pid = os.getpid()

    def find_dialog():
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(hwnd) and user32.GetWindow(hwnd, 4) == parent:
                name = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, name, 64)
                if name.value == '#32770':
                    found.append(hwnd)
                    return False
            return True
        user32.EnumWindows(callback, 0)
        return found[0] if found else 0

    def work():
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            dialog = find_dialog()
            if dialog:
                time.sleep(0.03)
                px, py, pw, ph = _window_rect(parent)
                _, _, w, h = _window_rect(dialog)
                ax, ay, aw, ah = _work_area(parent)
                x = max(ax, min(px + (pw - w) // 2, ax + aw - w))
                y = max(ay, min(py + (ph - h) // 2, ay + ah - h))
                user32.SetWindowPos(dialog, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)
                return
            time.sleep(0.02)
    threading.Thread(target=work, name='tgetter-center-dialog', daemon=True).start()


def app_user_model_id():
    """Own taskbar button and icon on Windows, instead of python.exe's."""
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('TGetter.App')
        except Exception:
            pass
