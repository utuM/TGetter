#!/usr/bin/env python3
"""
TGetter: desktop app (Windows / Linux / macOS) for downloading photos, videos
and audio from Telegram chats, groups and channels. It also downloads paid
media that the account has already bought.

Downloads run in parallel, large files are split into parallel chunks, unfinished
files are kept as temporary .part files, and Telegram's FloodWait limits are
respected. Logins are kept in encrypted multi-account sessions; chats and files
can be chosen, existing files skipped or replaced, and progress is shown live.

Run:  python tgetter_app.py   (or run.bat / run.sh)

The code lives in the tgetter package:
  tgetter/paths.py       data folder (portable mode) and config.json
  tgetter/deps.py        dependency check / pip install
  tgetter/sessions.py    encrypted session files
  tgetter/engine.py      media types, file names, chunked download, progress counters
  tgetter/downloader.py  scanning chats and downloading files
  tgetter/webapp/        the window (pywebview), its controller and the API; the page is in tgetter/web/
  tgetter/native.py      plain message boxes for problems before the window opens

Before any of that code is loaded, every file of the app is checked against tgetter.sha256
(see tglauncher/integrity.py). After changing the code, run: python tools/update_manifest.py
Normally the app is started by the launcher (tg_launcher.py, via run.bat / run.sh), which also
checks the packages and the release signature and installs updates.
"""

import os
import sys
import tempfile

# Nothing below may leave cached bytecode behind: it is not covered by the check.
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = 'tgetter'

# The hashing and the file list live in the launcher package (standard library only), so the app,
# the launcher and tools/update_manifest.py always agree on them.
from tglauncher.integrity import (IMPORTABLE_SUFFIXES, MANIFEST, file_hash, package_files,  # noqa: E402,F401
                                  read_manifest, verify_integrity)


def report_integrity_failure(problems):
    text = ('The application files failed the integrity check, so the app will not start:\n\n'
            + '\n'.join(f'  • {p}' for p in problems[:15])
            + (f'\n  … and {len(problems) - 15} more' if len(problems) > 15 else '')
            + '\n\nRestore the original files (for example, copy the app folder again). '
              'If you changed the code yourself, run:\n  python tools/update_manifest.py')
    print(text, file=sys.stderr)
    # Shown without loading the app package: its files are exactly what failed the check.
    try:
        if sys.platform == 'win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, 'TGetter: integrity check failed', 0x10)
        else:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror('TGetter: integrity check failed', text)
            root.destroy()
    except Exception:
        pass


def main():
    problems = verify_integrity(HERE)
    if problems:
        report_integrity_failure(problems)
        sys.exit(2)

    # Load the package only from the verified source files: cached bytecode in __pycache__
    # is not covered by the check, so it is neither read nor written.
    sys.dont_write_bytecode = True
    sys.pycache_prefix = os.path.join(tempfile.gettempdir(), f'tgetter-nocache-{os.getpid()}')

    from tgetter.deps import ensure_dependencies
    # Must run before anything imports Telethon, so it can offer to install it.
    ensure_dependencies()

    # The window: HTML/CSS in the system web view, via pywebview.
    from tgetter.webapp import run as run_web
    if not run_web():
        from tgetter.native import show_error
        show_error('TGetter', 'The app window could not open: it needs pywebview and a web view on this system.\n\n'
                   '  Windows: the Microsoft Edge WebView2 Runtime (built into Windows 11)\n'
                   '  Linux: WebKitGTK (for example: sudo apt install gir1.2-webkit2-4.1)\n\n'
                   'Start the app with run.bat / run.sh, which installs pywebview, and press Repair '
                   'in the launcher if it is missing.')
        sys.exit(1)


if __name__ == '__main__':
    main()
