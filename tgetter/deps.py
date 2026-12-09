"""Checks that required packages are installed and offers to install them with pip.
Must not import Telethon: it runs before Telethon is known to be available."""

import importlib
import subprocess
import sys
from tgetter.native import ask_yes_no
from tgetter.paths import APP_NAME


def pip_install(*packages):
    cmd = [sys.executable, '-m', 'pip', 'install', '--upgrade', *packages]
    try:
        return subprocess.run(cmd).returncode == 0
    except OSError:
        return False

REQUIRED_MODULES = ('telethon', 'pyaes')   # pyaes: AES for the encrypted session files


def _missing_modules():
    missing = []
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
        except ImportError:
            missing.append(name)
    return missing



def ensure_dependencies():
    missing = _missing_modules()
    if not missing:
        return

    if not ask_yes_no(
            APP_NAME,
            f'Required packages are not installed: {", ".join(missing)}.\n\n'
            f'Install them now with pip into:\n{sys.executable}?'):
        sys.exit(1)
    ok = pip_install(*missing)
    if ok:
        pip_install('cryptg')  # optional; a failure here is fine
    importlib.invalidate_caches()
    if _missing_modules():
        print('Could not install dependencies. Run: python -m pip install telethon pyaes cryptg')
        sys.exit(1)
