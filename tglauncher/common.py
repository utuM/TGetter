"""Names and small helpers shared by the launcher's window parts."""

import os
import platform
import subprocess

from tglauncher import integrity


APP = 'TGetter'
SETTINGS = os.path.join('data', 'launcher.json')
LOCK_STAMP = os.path.join('.venv', '.tgc-lock.sha256')   # hash of the uv.lock that is installed
ICONS = {'pending': '…', 'ok': '✔', 'warn': '⚠', 'off': '○', 'error': '✖', 'info': '●'}
CHECKS = (('python', 'Python'), ('packages', 'Packages'), ('files', 'App files'),
          ('signature', 'Signature'), ('update', 'Updates'))


def work_area(root):
    """(x, y, width, height) of the screen area not covered by the taskbar."""
    if platform.system() == 'Windows':
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
                return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 60


def fmt_size(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024


def lock_hash(base):
    try:
        return integrity.file_hash(os.path.join(base, 'uv.lock'))
    except OSError:
        return None


def open_folder(path):
    try:
        if platform.system() == 'Windows':
            os.startfile(path)  # noqa
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception:
        pass
