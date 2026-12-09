"""Which files make up a release, their SHA-256 list (tgetter.sha256), and its signature.

The list covers every file of the app that is shipped: the launcher, the app package, the start
and install scripts, the dependency lock file and the tools. tgetter_app.py checks it before loading
any app code; the launcher checks it too, and also checks the signature of the list, which shows
whether the files are exactly a release the publisher signed.

Standard library only."""

import hashlib
import os
import time

from tglauncher import ed25519

MANIFEST = 'tgetter.sha256'
SIGNATURE = MANIFEST + '.sig'
PUBLIC_KEY_FILE = 'release-key.pub'

# Top-level files of a release (each is listed only if it exists).
TOP_FILES = ('tgetter_app.py', 'tg_launcher.py', 'pyproject.toml', 'uv.lock', '.python-version',
             'run.bat', 'run.sh', 'install.bat', 'install.ps1', 'install.sh', 'README.md',
             'update.json', PUBLIC_KEY_FILE, '.gitignore')
# Folders shipped completely (except caches).
TREES = ('tgetter', 'tglauncher', 'tools', 'tests')
# Folders Python imports app code from: no unlisted importable file may appear in them.
PACKAGES = ('tgetter', 'tglauncher')
# Python can import code from any of these.
IMPORTABLE_SUFFIXES = ('.py', '.pyw', '.pyc', '.pyo', '.pyd', '.so', '.dylib', '.dll')
SKIP_DIRS = {'__pycache__'}


def _path(base, rel):
    return os.path.join(base, *rel.split('/'))


def normalized(data):
    """Line endings are not part of the content: a checkout that turns LF into CRLF is fine."""
    return data.replace(b'\r\n', b'\n')


def file_hash(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(normalized(f.read())).hexdigest()


def _walk(base, top):
    for root, dirs, files in os.walk(os.path.join(base, top)):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            yield os.path.relpath(os.path.join(root, name), base).replace(os.sep, '/')


def release_files(base):
    """Every file that belongs in the list, as relative paths with '/'."""
    found = [rel for rel in TOP_FILES if os.path.isfile(_path(base, rel))]
    for top in TREES:
        found += [rel for rel in _walk(base, top) if not rel.endswith(('.pyc', '.pyo'))]
    return sorted(found)


def package_files(base):
    """Importable files inside the app's packages (checked for planted modules)."""
    return sorted(rel for top in PACKAGES for rel in _walk(base, top)
                  if rel.lower().endswith(IMPORTABLE_SUFFIXES))


def parse_manifest(text):
    """{relative path: sha256}. The format is that of `sha256sum`."""
    entries = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        digest, rel = line.split(maxsplit=1)
        rel = rel.lstrip('*')
        if rel.startswith('/') or '..' in rel.split('/') or ':' in rel or '\\' in rel:
            raise ValueError(f'unsafe path in the file list: {rel}')
        entries[rel] = digest.lower()
    return entries


def read_manifest(base):
    with open(_path(base, MANIFEST), encoding='utf-8') as f:
        return parse_manifest(f.read())


def build_manifest(base):
    """Hashes every release file and returns (text of the new list, {path: hash})."""
    entries = {rel: file_hash(_path(base, rel)) for rel in release_files(base)}
    lines = ['# SHA-256 of every file of TGetter. tgetter_app.py and the launcher check it before',
             '# running anything; tgetter.sha256.sig is the publisher\'s signature of this list.',
             f'# Generated {time.strftime("%Y-%m-%d %H:%M")}. Line endings are normalised to LF.']
    lines += [f'{digest}  {rel}' for rel, digest in sorted(entries.items())]
    return '\n'.join(lines) + '\n', entries


def write_manifest(base):
    """Writes a new list. Returns (added, changed, removed) compared with the old one.
    Any old signature no longer matches and is removed."""
    try:
        old = read_manifest(base)
    except (OSError, ValueError):
        old = {}
    text, new = build_manifest(base)
    with open(_path(base, MANIFEST), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    sig = _path(base, SIGNATURE)
    if os.path.exists(sig):
        os.remove(sig)
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(r for r in set(new) & set(old) if new[r] != old[r])
    return added, changed, removed


def verify_integrity(base):
    """Returns a list of problems; an empty list means every listed file is present and unchanged
    and no unlisted module was planted in the packages."""
    try:
        expected = read_manifest(base)
    except FileNotFoundError:
        return [f'The file list {MANIFEST} is missing, so the files cannot be checked.']
    except (OSError, ValueError) as e:
        return [f'The file list {MANIFEST} cannot be read: {e}']
    if not expected:
        return [f'The file list {MANIFEST} is empty.']

    problems = []
    for rel, digest in sorted(expected.items()):
        path = _path(base, rel)
        if not os.path.isfile(path):
            problems.append(f'Missing: {rel}')
        elif file_hash(path) != digest:
            problems.append(f'Modified: {rel}')
    for rel in package_files(base):
        if rel not in expected:
            problems.append(f'Unexpected file (not in the list): {rel}')
    return problems


# ---------- signature of the list ----------

def read_public_key(base):
    """The publisher's public key (32 bytes) or None if the app has none yet."""
    try:
        with open(_path(base, PUBLIC_KEY_FILE), encoding='ascii') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    key = bytes.fromhex(line)
                    return key if len(key) == 32 else None
    except (OSError, ValueError):
        pass
    return None


def key_id(public):
    """A short fingerprint to show to people, e.g. '3f2a 91c0 7b4e 12d8'."""
    h = hashlib.sha256(public).hexdigest()[:16]
    return ' '.join(h[i:i + 4] for i in range(0, 16, 4))


def manifest_bytes(base):
    with open(_path(base, MANIFEST), 'rb') as f:
        return normalized(f.read())


def sign_manifest(base, secret):
    signature = ed25519.sign(secret, manifest_bytes(base))
    with open(_path(base, SIGNATURE), 'w', encoding='ascii', newline='\n') as f:
        f.write(signature.hex() + '\n')
    return signature


def signature_status(base, public=None):
    """('signed' | 'unsigned' | 'invalid' | 'nokey', text for people)."""
    public = public if public is not None else read_public_key(base)
    if public is None:
        return 'nokey', 'No release key in this copy, so signatures and updates cannot be checked.'
    try:
        with open(_path(base, SIGNATURE), encoding='ascii') as f:
            signature = bytes.fromhex(f.read().strip())
    except FileNotFoundError:
        return 'unsigned', 'The file list is not signed (a developer build or locally changed files).'
    except (OSError, ValueError):
        return 'invalid', 'The signature file is damaged.'
    try:
        data = manifest_bytes(base)
    except OSError:
        return 'invalid', 'The file list is missing.'
    if ed25519.verify(public, data, signature):
        return 'signed', f'Signed release (key {key_id(public)}).'
    return 'invalid', 'The signature does not match the file list: it was changed after the release was signed.'
