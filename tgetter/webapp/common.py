"""Constants and small helpers shared by the controller parts, the API and the window."""

import base64
import os
import sys


# The page (HTML/CSS/JS) lives in tgetter/web, next to this package.
WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
ICON = os.path.join(WEB_DIR, 'tgetter.ico' if sys.platform == 'win32' else 'tgetter.png')
SCAN_CACHE_MINUTES = 30
CANCEL_LOCK_SECONDS = 30     # after "Finish current & stop", Cancel comes back after this long
LOG_KEEP = 3000
PHOTO_PAUSE = 0.05           # between two chat photo downloads, to stay far from Telegram's limits


def photo_url(data):
    """Profile photos are small JPEGs; the page shows them as data: URLs. They are kept in
    memory only and never written to disk."""
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii') if data else ''


def has_photo(entity):
    photo = getattr(entity, 'photo', None)
    return photo is not None and type(photo).__name__ not in ('UserProfilePhotoEmpty', 'ChatPhotoEmpty')
KIND_WORDS = {'photo': 'photos', 'video': 'videos', 'audio': 'audio', 'other': 'files'}


def kinds_key(kinds):
    return ','.join(sorted(kinds))


def kinds_text(kinds):
    words = [KIND_WORDS.get(k, k) for k in sorted(kinds, key=list(KIND_WORDS).index)]
    return words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' or ' + words[-1]


OPTION_KEYS = ('out_dir', 'subfolder_per_chat', 'kinds', 'existing', 'naming', 'parallel', 'parts')


class LoginCancelled(Exception):
    pass


class Problem(Exception):
    """An error meant for people; the page shows its text."""


def display_name(me):
    return ' '.join(x for x in (getattr(me, 'first_name', None), getattr(me, 'last_name', None)) if x) \
        or str(getattr(me, 'id', ''))


def open_path(path):
    import subprocess
    if sys.platform == 'win32':
        os.startfile(path)  # noqa: S606 - opening a local folder for the person
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])
