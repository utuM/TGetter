"""Plain system message boxes, for the few questions asked before the app window exists
(missing packages, no web view). Standard library only: a native box on Windows, Tk where it
happens to be installed elsewhere, and the console otherwise."""

import sys


def _windows_box(title, text, flags):
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags)


def _tk_box(kind, title, text):
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    try:
        return getattr(messagebox, kind)(title, text, parent=root)
    finally:
        root.destroy()


def show_error(title, text):
    print(text, file=sys.stderr)
    try:
        if sys.platform == 'win32':
            _windows_box(title, text, 0x10)            # MB_ICONERROR
        else:
            _tk_box('showerror', title, text)
    except Exception:
        pass


def ask_yes_no(title, text):
    try:
        if sys.platform == 'win32':
            return _windows_box(title, text, 0x04 | 0x20) == 6   # MB_YESNO | MB_ICONQUESTION -> IDYES
        return bool(_tk_box('askyesno', title, text))
    except Exception:
        try:
            return input(f'{text}\n[y/N] ').strip().lower() in ('y', 'yes')
        except EOFError:
            return False
