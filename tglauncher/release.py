"""Versions, release archives, backups and installing an update. Standard library only.

A release is a zip with every file of the app, the file list tgetter.sha256 and its signature
tgetter.sha256.sig. Before anything is installed, the zip is checked completely: the signature
must be made with the key of the installed copy (release-key.pub), and every file in the zip must
be in the signed list with the right hash, with nothing missing and nothing extra.

Installing never touches personal data (the data folder), the Python environment (.venv), the
tools uv downloads (.tools) or the backups. A backup of the current version is made first, and
if anything goes wrong while files are replaced, that backup is put back automatically."""

import hashlib
import json
import os
import re
import shutil
import time
import zipfile

from tglauncher import ed25519, integrity

BACKUP_DIR = 'backups'
KEEP_BACKUPS = 5
DATA_DIR = 'data'
STAGING_DIR = os.path.join('.tools', 'staging')
VERSION_FILE = 'tgetter/__init__.py'
ASSET_PREFIX = 'TGetter-'
MAX_RELEASE_BYTES = 50 * 2 ** 20      # a release is well under 1 MB; anything this big is wrong
_VERSION_RE = re.compile(r'''^__version__\s*=\s*['"]([^'"]+)['"]''', re.M)


class ReleaseError(Exception):
    """A release archive or backup cannot be used. The message is meant for people."""


# ---------- versions ----------

def parse_version(text):
    """'v1.10.2' -> (1, 10, 2). Anything after the numbers (like '-beta') is ignored."""
    m = re.match(r'v?(\d+(?:\.\d+)*)', (text or '').strip())
    if not m:
        raise ValueError(f'not a version: {text!r}')
    return tuple(int(x) for x in m.group(1).split('.'))


def version_from_source(text):
    m = _VERSION_RE.search(text)
    return m.group(1) if m else None


def current_version(base):
    try:
        with open(os.path.join(base, *VERSION_FILE.split('/')), encoding='utf-8') as f:
            return version_from_source(f.read()) or '0'
    except OSError:
        return '0'


def is_newer(candidate, current):
    try:
        return parse_version(candidate) > parse_version(current)
    except ValueError:
        return False


# ---------- checking a release zip ----------

def _safe_name(name):
    return (name and not name.startswith('/') and '\\' not in name and ':' not in name
            and '..' not in name.split('/'))


def verify_release_zip(zip_path, public):
    """Checks a release archive completely. Returns (version, {path: hash}).
    Raises ReleaseError with the reason if anything is wrong."""
    if public is None:
        raise ReleaseError('This copy has no release key (release-key.pub), so an update cannot be verified.')
    try:
        if os.path.getsize(zip_path) > MAX_RELEASE_BYTES:
            raise ReleaseError('The file is far too large to be a release of this app.')
        zf = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise ReleaseError(f'The file is not a readable zip archive ({e}).')
    with zf:
        files = [i for i in zf.infolist() if not i.is_dir()]
        names = [i.filename for i in files]
        bad = [n for n in names if not _safe_name(n)]
        if bad:
            raise ReleaseError(f'The archive contains an unsafe path: {bad[0]}')
        if len(set(names)) != len(names):
            raise ReleaseError('The archive lists the same file twice.')
        if integrity.MANIFEST not in names or integrity.SIGNATURE not in names:
            raise ReleaseError('The archive has no signed file list, so it is not a release of this app.')
        if sum(i.file_size for i in files) > MAX_RELEASE_BYTES:
            raise ReleaseError('The archive unpacks to far more data than a release of this app.')

        manifest = integrity.normalized(zf.read(integrity.MANIFEST))
        try:
            signature = bytes.fromhex(zf.read(integrity.SIGNATURE).decode('ascii').strip())
        except (UnicodeDecodeError, ValueError):
            raise ReleaseError('The signature in the archive is damaged.')
        if not ed25519.verify(public, manifest, signature):
            raise ReleaseError('The signature does not match the release key of this app. '
                               'The archive was not published by the owner of this app, or it was changed.')
        try:
            entries = integrity.parse_manifest(manifest.decode('utf-8'))
        except (UnicodeDecodeError, ValueError) as e:
            raise ReleaseError(f'The signed file list cannot be read: {e}')

        present = set(names) - {integrity.MANIFEST, integrity.SIGNATURE}
        missing = sorted(set(entries) - present)
        extra = sorted(present - set(entries))
        if missing:
            raise ReleaseError(f'The archive is incomplete; missing: {", ".join(missing[:5])}')
        if extra:
            raise ReleaseError(f'The archive contains files that are not in the signed list: {", ".join(extra[:5])}')
        for rel, digest in entries.items():
            if hashlib.sha256(integrity.normalized(zf.read(rel))).hexdigest() != digest:
                raise ReleaseError(f'A file in the archive does not match the signed list: {rel}')
        version = version_from_source(zf.read(VERSION_FILE).decode('utf-8')) if VERSION_FILE in entries else None
        if not version:
            raise ReleaseError('The archive does not say which version it is.')
    return version, entries


def build_release_zip(base, out_path):
    """Packs the files of the (already signed) list into a release zip."""
    entries = integrity.read_manifest(base)
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(entries) + [integrity.MANIFEST, integrity.SIGNATURE]:
            zf.write(os.path.join(base, *rel.split('/')), rel)
    return out_path


# ---------- backups ----------

def _backup_dir(base):
    return os.path.join(base, BACKUP_DIR)


def _installed_files(base):
    """The release files of the current copy: those in its list, plus the list and its signature."""
    try:
        listed = set(integrity.read_manifest(base))
    except (OSError, ValueError):
        listed = set(integrity.release_files(base))
    listed |= {integrity.MANIFEST, integrity.SIGNATURE}
    return sorted(rel for rel in listed if os.path.isfile(os.path.join(base, *rel.split('/'))))


def make_backup(base, reason='', include_data=True):
    """Zips the current app files (and, if asked, the data folder with settings and the
    encrypted sessions). Keeps only the newest KEEP_BACKUPS backups. Returns the zip path."""
    os.makedirs(_backup_dir(base), exist_ok=True)
    version = current_version(base)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    path = os.path.join(_backup_dir(base), f'{ASSET_PREFIX}{version}-{stamp}.zip')
    n = 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(_backup_dir(base), f'{ASSET_PREFIX}{version}-{stamp}-{n}.zip')
    files = _installed_files(base)
    data_files = []
    if include_data and os.path.isdir(os.path.join(base, DATA_DIR)):
        data_files = [rel for rel in integrity._walk(base, DATA_DIR)]
    info = {'version': version, 'created': time.time(), 'reason': reason,
            'app_files': files, 'data': bool(data_files)}
    tmp = path + '.part'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('backup.json', json.dumps(info, indent=1))
        for rel in files + data_files:
            zf.write(os.path.join(base, *rel.split('/')), rel)
    os.replace(tmp, path)
    prune_backups(base)
    return path


def list_backups(base):
    """Newest first: dicts with path, name, version, created, reason, data, size."""
    result = []
    folder = _backup_dir(base)
    if not os.path.isdir(folder):
        return result
    for name in os.listdir(folder):
        if not (name.startswith(ASSET_PREFIX) and name.endswith('.zip')):
            continue
        path = os.path.join(folder, name)
        try:
            with zipfile.ZipFile(path) as zf:
                info = json.loads(zf.read('backup.json'))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            info = {'version': '?', 'created': os.path.getmtime(path), 'reason': 'unreadable backup'}
        result.append({'path': path, 'name': name, 'version': info.get('version', '?'),
                       'created': info.get('created', 0), 'reason': info.get('reason', ''),
                       'data': bool(info.get('data')), 'size': os.path.getsize(path)})
    result.sort(key=lambda b: b['created'], reverse=True)
    return result


def prune_backups(base, keep=KEEP_BACKUPS):
    for b in list_backups(base)[keep:]:
        try:
            os.remove(b['path'])
        except OSError:
            pass


def _remove_empty_dirs(base, rels):
    for rel in sorted({os.path.dirname(r) for r in rels if '/' in r}, key=len, reverse=True):
        d = os.path.join(base, *rel.split('/'))
        while d and os.path.normpath(d) != os.path.normpath(base):
            try:
                os.rmdir(d)          # only succeeds when empty
            except OSError:
                break
            d = os.path.dirname(d)


def _put_files(base, source, rels, staging):
    """Replaces files in base with those read from source (a zip). Each file is written to a
    staging folder first and then moved into place, so a file is never half-written."""
    os.makedirs(staging, exist_ok=True)
    for rel in rels:
        staged = os.path.join(staging, rel.replace('/', '__'))
        with open(staged, 'wb') as f:
            f.write(source.read(rel))
    for rel in rels:
        target = os.path.join(base, *rel.split('/'))
        os.makedirs(os.path.dirname(target) or base, exist_ok=True)
        os.replace(os.path.join(staging, rel.replace('/', '__')), target)


def restore_backup(base, backup_path, restore_data=False, safety_backup=True):
    """Puts the app files of a backup back (and the data folder, if asked and present).
    Files of the current version that the backup does not have are removed. Unless it is
    itself the automatic rollback of a failed update, the current state is backed up first."""
    try:
        zf = zipfile.ZipFile(backup_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise ReleaseError(f'The backup cannot be read ({e}).')
    with zf:
        try:
            info = json.loads(zf.read('backup.json'))
        except (KeyError, ValueError):
            raise ReleaseError('This is not a backup made by the launcher.')
        names = set(zf.namelist())
        app_files = [r for r in info.get('app_files', []) if r in names and _safe_name(r)]
        data_files = [n for n in names if n.startswith(DATA_DIR + '/') and _safe_name(n) and not n.endswith('/')]
        if not app_files:
            raise ReleaseError('The backup contains no app files.')
        if safety_backup:
            make_backup(base, reason='before restoring a backup')
        current = set(_installed_files(base))
        staging = os.path.join(base, STAGING_DIR)
        try:
            _put_files(base, zf, app_files + (data_files if restore_data else []), staging)
            obsolete = sorted(current - set(app_files))
            for rel in obsolete:
                try:
                    os.remove(os.path.join(base, *rel.split('/')))
                except OSError:
                    pass
            _remove_empty_dirs(base, obsolete)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return info.get('version', '?')


def install_release(base, zip_path, public=None, log=print):
    """Verifies the release, backs up the current version, then replaces the app files.
    On any error while replacing, the backup is restored and the error is raised again.
    Returns (new version, backup path)."""
    public = public if public is not None else integrity.read_public_key(base)
    version, entries = verify_release_zip(zip_path, public)
    log(f'Release {version} verified: signature OK, {len(entries)} files match the signed list.')
    backup = make_backup(base, reason=f'before updating to {version}')
    log(f'Backup of version {current_version(base)}: {os.path.basename(backup)}')
    current = set(_installed_files(base))
    new_files = sorted(entries) + [integrity.MANIFEST, integrity.SIGNATURE]
    staging = os.path.join(base, STAGING_DIR)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            _put_files(base, zf, new_files, staging)
        obsolete = sorted(current - set(new_files))
        for rel in obsolete:
            os.remove(os.path.join(base, *rel.split('/')))
        _remove_empty_dirs(base, obsolete)
        problems = integrity.verify_integrity(base)
        if problems:
            raise ReleaseError('After installing, the files do not pass the check: ' + '; '.join(problems[:3]))
    except Exception:
        log('Installing failed; putting the previous version back from the backup.')
        restore_backup(base, backup, restore_data=False, safety_backup=False)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    log(f'Version {version} installed.')
    return version, backup

