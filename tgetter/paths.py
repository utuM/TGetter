"""Where the app keeps its data (portable "data" folder or a per-user fallback) and config.json."""

import json
import os
import platform


APP_NAME = 'TGetter'
OLD_NAMES = ('TG-CGDown',)      # the app's former names: their data folders are moved over
# The app folder: the parent of this package (tgetter_app.py, run.bat and data/ live there).
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Portable mode: settings and (encrypted) sessions live in a "data" folder next to this
# script, so the whole app can be moved or carried on a USB stick as one folder.
# If that folder is not writable (e.g. the app sits in Program Files), a per-user,
# non-roaming folder is used instead.
PORTABLE_DIR = os.path.join(HERE, 'data')
STARTUP_NOTES = []   # messages for the log, collected before the window exists


def _user_data_dir():
    system = platform.system()
    if system == 'Windows':
        # Local, not Roaming: login sessions must not be synced to a domain server.
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    elif system == 'Darwin':
        base = os.path.expanduser('~/Library/Application Support')
    else:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return os.path.join(base, APP_NAME)



def _legacy_data_dirs():
    """Folders where older versions kept their data."""
    system = platform.system()
    dirs = []
    for name in (APP_NAME, *OLD_NAMES):
        if system == 'Windows':
            dirs.append(os.path.join(os.environ.get('APPDATA') or '', name))
        elif system == 'Darwin':
            dirs.append(os.path.expanduser(f'~/Library/Application Support/{name}'))
        else:
            dirs.append(os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), name))
    # The per-user data folder under a former name.
    current = _user_data_dir()
    dirs += [os.path.join(os.path.dirname(current), name) for name in OLD_NAMES]
    return [d for d in dirs if d and os.path.isdir(d) and os.path.basename(d)
            and os.path.normcase(d) != os.path.normcase(current)]



def _is_writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, '.write_test')
        with open(probe, 'w') as f:
            f.write('ok')
        os.remove(probe)
        return True
    except OSError:
        return False



def _migrate_legacy_data(target):
    """Moves config and sessions from an older location into the target folder.
    Files that already exist in the target are never overwritten."""
    import shutil
    for old in _legacy_data_dirs():
        if os.path.normcase(os.path.abspath(old)) == os.path.normcase(os.path.abspath(target)):
            continue
        moved, kept = [], []
        for root_dir, _dirs, files in os.walk(old):
            rel = os.path.relpath(root_dir, old)
            for fname in files:
                src = os.path.join(root_dir, fname)
                dst = os.path.normpath(os.path.join(target, rel, fname))
                if os.path.exists(dst):
                    kept.append(src)
                    continue
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.move(src, dst)
                    moved.append(os.path.join(rel, fname) if rel != '.' else fname)
                except OSError as e:
                    kept.append(f'{src} ({e})')
        if moved:
            STARTUP_NOTES.append(f'Moved {len(moved)} file(s) from {old} to {target}: {", ".join(moved)}')
        if kept:
            STARTUP_NOTES.append(f'Not moved (already present in the new folder or locked), left in place: '
                                 f'{"; ".join(kept)}')
        else:
            # Remove the now-empty old folders, deepest first.
            for root_dir, _dirs, _files in sorted(os.walk(old), key=lambda w: -len(w[0])):
                try:
                    os.rmdir(root_dir)
                except OSError:
                    pass



def get_config_dir():
    path = PORTABLE_DIR if _is_writable(PORTABLE_DIR) else _user_data_dir()
    if path != PORTABLE_DIR:
        STARTUP_NOTES.append(f'The app folder is not writable, so data is stored in {path}')
    os.makedirs(os.path.join(path, 'sessions'), exist_ok=True)
    _migrate_legacy_data(path)
    return path

CONFIG_DIR = get_config_dir()
CONFIG_PATH = os.path.join(CONFIG_DIR, 'config.json')
SESSIONS_DIR = os.path.join(CONFIG_DIR, 'sessions')
# API keys, phone number and selected chats are not stored here: they live inside
# the encrypted session files. Older versions kept api_id, api_hash, phone and session
# in this file; those values are used only to prefill the first session and then removed.
LEGACY_CONFIG_KEYS = ('api_id', 'api_hash', 'phone', 'session', 'selected_chats')
DEFAULT_CONFIG = {
    'out_dir': os.path.join(os.path.expanduser('~'), 'Downloads', 'Telegram'),
    'subfolder_per_chat': True,
    'kinds': ['photo', 'video'],
    'existing': 'skip',          # skip | ask | overwrite
    'naming': 'id',              # id | original
    'parallel': 2,
    'parts': 4,
}


READY_PREFIX = 'tgetter-ready-'


def signal_ready():
    """Tells the launcher that the app window is on screen, so it can close its "Starting…" view.
    The launcher passes a marker file in the temp folder; nothing happens without one."""
    path = os.environ.get('TGC_READY_FILE', '')
    if path and os.path.basename(path).startswith(READY_PREFIX):
        try:
            with open(path, 'w', encoding='ascii') as f:
                f.write('ready')
        except OSError:
            pass


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, encoding='utf-8') as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg



def save_config(cfg):
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except OSError:
        pass
