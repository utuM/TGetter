#!/usr/bin/env python3
"""TGetter launcher: checks Python, the packages, the app files and the release signature,
installs signed updates from GitHub Releases (with a backup first) and starts the app.

Started by run.bat / run.sh through uv. Uses only the standard library, so it works even when
the app's own packages are missing and can install or repair them."""

import os
import sys

sys.dont_write_bytecode = True       # cached bytecode is not covered by the file check
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import tkinter  # noqa: F401
except ImportError:
    print('Tkinter is missing from this Python. Start the launcher with run.bat / run.sh, '
          'which uses a Python installed by uv that includes it.')
    sys.exit(1)

from tglauncher.ui import main  # noqa: E402

if __name__ == '__main__':
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    main(HERE)
