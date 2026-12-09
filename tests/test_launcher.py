"""Launcher: signatures, release archives, updates, backups, rollback, GitHub check and the window.
No network and no real data: GitHub and uv are replaced by fakes, and everything happens in
temporary copies of the app. Run: python tests/test_launcher.py"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import check, isolated_app, summary  # noqa: E402

root = isolated_app()
from tglauncher import ed25519, github, integrity, release, uvtool  # noqa: E402

check('modules under test are the temp copy', os.path.dirname(os.path.dirname(integrity.__file__)) == root)


def p(*parts):
    return os.path.join(root, *parts)


def write(rel, text):
    path = p(*rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def read(rel):
    with open(p(*rel.split('/')), encoding='utf-8') as f:
        return f.read()


# ---------- Ed25519 (RFC 8032 test vectors) ----------
vectors = [
    ('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60',
     'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a', '',
     'e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b'),
    ('4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb',
     '3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c', '72',
     '92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00'),
]
for n, (sk, pk, msg, sig) in enumerate(vectors, 1):
    sk, pk, msg, sig = map(bytes.fromhex, (sk, pk, msg, sig))
    check(f'Ed25519 RFC 8032 vector {n}', ed25519.public_key(sk) == pk and ed25519.sign(sk, msg) == sig
          and ed25519.verify(pk, msg, sig))
check('Ed25519 rejects a changed message', not ed25519.verify(pk, msg + b'!', sig))
check('Ed25519 rejects a changed signature', not ed25519.verify(pk, msg, sig[:-1] + bytes([sig[-1] ^ 1])))
check('Ed25519 rejects another key', not ed25519.verify(vectors[0][1] and bytes.fromhex(vectors[0][1]), msg, sig))

# ---------- the publisher tool: key, signing, building ----------
key_dir = tempfile.mkdtemp(prefix='tgc_key_')
key_path = os.path.join(key_dir, 'key.json')
os.environ['TGC_RELEASE_PASSWORD'] = 'correct horse battery'
sys.path.insert(0, p('tools'))
import release as tool  # noqa: E402  (tools/release.py of the temp copy)

try:
    tool.main(['--key', p('inside.json'), 'keygen'])
    check('keygen refuses a key inside the app folder', False)
except SystemExit as e:
    check('keygen refuses a key inside the app folder', 'outside' in str(e))
tool.main(['--key', key_path, 'keygen'])
public = integrity.read_public_key(root)
with open(key_path, encoding='utf-8') as f:
    key_doc = json.load(f)
check('keygen writes release-key.pub and an encrypted private key',
      public is not None and key_doc['public'] == public.hex() and 'seed' not in json.dumps(key_doc))

os.environ['TGC_RELEASE_PASSWORD'] = 'wrong password!'
try:
    tool.main(['--key', key_path, 'sign'])
    check('signing with a wrong password fails', False)
except SystemExit as e:
    check('signing with a wrong password fails', 'Wrong password' in str(e))
os.environ['TGC_RELEASE_PASSWORD'] = 'correct horse battery'

tool.main(['--key', key_path, 'release', '--version', '1.0.0'])
check('signed copy: signature status is "signed"', integrity.signature_status(root)[0] == 'signed')
check('signed copy passes the file check', integrity.verify_integrity(root) == [], integrity.verify_integrity(root))
zip_v1 = p('dist', 'TGetter-1.0.0.zip')
check('release zip built', os.path.isfile(zip_v1))
v1_copy = os.path.join(key_dir, 'TGetter-1.0.0.zip')
shutil.copy(zip_v1, v1_copy)

# Signature status of local changes.
saved_readme = read('README.md')
write('README.md', saved_readme + '\nlocal note\n')
check('a changed file is reported by the file check', integrity.verify_integrity(root) == ['Modified: README.md'])
integrity.write_manifest(root)
check('after regenerating the list the copy is "unsigned"', integrity.signature_status(root)[0] == 'unsigned')
with open(p(integrity.SIGNATURE), 'w') as f:
    f.write(ed25519.sign(b'\x01' * 32, integrity.manifest_bytes(root)).hex())
check('a signature by another key is "invalid"', integrity.signature_status(root)[0] == 'invalid')
write('README.md', saved_readme)
tool.main(['--key', key_path, 'sign'])
check('signing again makes it "signed"', integrity.signature_status(root)[0] == 'signed')

# ---------- versions ----------
check('version compare', release.is_newer('1.10.0', '1.9.9') and release.is_newer('v2', '1.99')
      and not release.is_newer('1.0.0', '1.0.0') and not release.is_newer('nonsense', '1.0'))

# ---------- building version 1.1.0 (adds a file, removes a file, changes code) ----------
write('tgetter/new_module.py', '"""added in 1.1.0"""\n')
os.remove(p('tests', 'test_sessions.py'))
engine_v1 = read('tgetter/engine.py')
write('tgetter/engine.py', engine_v1 + '\n# 1.1.0\n')
tool.main(['--key', key_path, 'release', '--version', '1.1.0'])
zip_v11 = os.path.join(key_dir, 'TGetter-1.1.0.zip')
shutil.copy(p('dist', 'TGetter-1.1.0.zip'), zip_v11)
shutil.rmtree(p('dist'))

# Go back to the installed 1.0.0 (as a user would have it): unpack v1 over a clean copy.
for rel in list(integrity.read_manifest(root)) + [integrity.MANIFEST, integrity.SIGNATURE]:
    os.remove(p(*rel.split('/')))
with zipfile.ZipFile(v1_copy) as zf:
    zf.extractall(root)
check('test setup: 1.0.0 installed and signed', release.current_version(root) == '1.0.0'
      and integrity.verify_integrity(root) == [] and integrity.signature_status(root)[0] == 'signed')


# ---------- checking release archives ----------
def tampered(name, change):
    out = os.path.join(key_dir, name)
    with zipfile.ZipFile(zip_v11) as src, zipfile.ZipFile(out, 'w') as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            result = change(item.filename, data)
            if result is not None:
                dst.writestr(item.filename, result)
        extra = change('<extra>', None)
        if extra:
            dst.writestr(*extra)
    return out


def rejects(path, words, key=None):
    try:
        release.verify_release_zip(path, key or public)
        return False
    except release.ReleaseError as e:
        return words.lower() in str(e).lower()


check('a genuine release verifies', release.verify_release_zip(zip_v11, public)[0] == '1.1.0')
check('a changed file is rejected', rejects(tampered('t1.zip', lambda n, d: d + b'#evil' if n == 'tgetter/engine.py' else (None if n == '<extra>' else d)), 'does not match'))
check('an extra file is rejected', rejects(tampered('t2.zip', lambda n, d: ('tgetter/evil.py', b'x') if n == '<extra>' else d), 'not in the signed list'))
check('a missing file is rejected', rejects(tampered('t3.zip', lambda n, d: None if n in ('tgetter/paths.py', '<extra>') else d), 'missing'))
check('a re-signed list (other key) is rejected', rejects(tampered('t4.zip', lambda n, d: (
    ed25519.sign(b'\x02' * 32, integrity.normalized(zipfile.ZipFile(zip_v11).read(integrity.MANIFEST))).hex().encode()
    if n == integrity.SIGNATURE else (None if n == '<extra>' else d))), 'does not match the release key'))
check('an unsigned archive is rejected', rejects(tampered('t5.zip', lambda n, d: None if n in (integrity.SIGNATURE, '<extra>') else d), 'no signed file list'))
check('a path outside the folder is rejected', rejects(tampered('t6.zip', lambda n, d: ('../outside.py', b'x') if n == '<extra>' else d), 'unsafe path'))
try:
    release.verify_release_zip(zip_v11, None)
    check('without a release key an update is refused', False)
except release.ReleaseError as e:
    check('without a release key an update is refused', 'no release key' in str(e))
with open(os.path.join(key_dir, 'junk.zip'), 'wb') as f:
    f.write(b'not a zip')
check('a non-zip file is rejected', rejects(os.path.join(key_dir, 'junk.zip'), 'not a readable zip'))

# ---------- installing an update ----------
write('data/config.json', '{"theme": "dark"}')
write('data/sessions/main.tgs', '{"encrypted": true}')
user_file = p('my_notes.txt')
with open(user_file, 'w') as f:
    f.write('mine')
logs = []
version, backup = release.install_release(root, zip_v11, log=logs.append)
check('update installed: version 1.1.0', version == '1.1.0' and release.current_version(root) == '1.1.0')
check('update: new file added, removed file deleted, changed file replaced',
      os.path.isfile(p('tgetter', 'new_module.py')) and not os.path.exists(p('tests', 'test_sessions.py'))
      and read('tgetter/engine.py').endswith('# 1.1.0\n'))
check('update: installed copy passes the check and is signed',
      integrity.verify_integrity(root) == [] and integrity.signature_status(root)[0] == 'signed')
check('update: personal data and other files are untouched',
      read('data/config.json') == '{"theme": "dark"}' and os.path.isfile(p('data', 'sessions', 'main.tgs'))
      and open(user_file).read() == 'mine')
b = release.list_backups(root)
check('update: a backup of 1.0.0 with the data folder was made first',
      len(b) == 1 and b[0]['version'] == '1.0.0' and b[0]['data'] and 'before updating to 1.1.0' in b[0]['reason'])
with zipfile.ZipFile(backup) as zf:
    names = set(zf.namelist())
check('backup holds the old app files and the data', 'tests/test_sessions.py' in names
      and 'data/sessions/main.tgs' in names and 'tgetter/new_module.py' not in names)
check('staging folder is cleaned up', not os.path.exists(p('.tools', 'staging')))

# ---------- restoring a backup ----------
write('data/config.json', '{"theme": "light"}')
release.restore_backup(root, backup, restore_data=False)
check('restore: back to 1.0.0 with matching files', release.current_version(root) == '1.0.0'
      and not os.path.exists(p('tgetter', 'new_module.py')) and os.path.isfile(p('tests', 'test_sessions.py'))
      and integrity.verify_integrity(root) == [] and integrity.signature_status(root)[0] == 'signed')
check('restore without data keeps the current settings', read('data/config.json') == '{"theme": "light"}')
check('restore made a safety backup of 1.1.0 first',
      any(x['version'] == '1.1.0' and 'before restoring' in x['reason'] for x in release.list_backups(root)))
release.restore_backup(root, backup, restore_data=True)
check('restore with data puts the old settings back', read('data/config.json') == '{"theme": "dark"}')

# ---------- a failed update is rolled back ----------
orig_put = release._put_files
calls = []


def failing_put(base, source, rels, staging):
    if not calls:
        calls.append(1)
        orig_put(base, source, rels[:5], staging)    # half of the files replaced, then a crash
        raise OSError('disk full (simulated)')
    return orig_put(base, source, rels, staging)


release._put_files = failing_put
try:
    release.install_release(root, zip_v11, log=logs.append)
    check('failed update raises', False)
except OSError:
    check('failed update raises', True)
release._put_files = orig_put
check('failed update: 1.0.0 is back, intact and signed', release.current_version(root) == '1.0.0'
      and integrity.verify_integrity(root) == [] and integrity.signature_status(root)[0] == 'signed'
      and not os.path.exists(p('tgetter', 'new_module.py')))

# A tampered archive never touches the installed files.
before = integrity.read_manifest(root)
try:
    release.install_release(root, os.path.join(key_dir, 't1.zip'), log=logs.append)
    check('tampered update refused', False)
except release.ReleaseError:
    check('tampered update refused, nothing changed', integrity.read_manifest(root) == before
          and integrity.verify_integrity(root) == [])

# Only the newest backups are kept.
for _ in range(release.KEEP_BACKUPS + 2):
    release.make_backup(root, reason='test', include_data=False)
check(f'only the newest {release.KEEP_BACKUPS} backups are kept', len(release.list_backups(root)) == release.KEEP_BACKUPS)


# ---------- GitHub release check (fake answers) ----------
class FakeResp(io.BytesIO):
    def __init__(self, data, length=None):
        super().__init__(data)
        self.headers = {'Content-Length': str(length if length is not None else len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def api(answer):
    return lambda url, timeout, accept=None: FakeResp(json.dumps(answer).encode())


good = {'tag_name': 'v1.1.0', 'body': 'Faster.', 'html_url': 'https://github.com/o/r/releases/v1.1.0',
        'assets': [{'name': 'TGetter-1.1.0.zip', 'size': 1234,
                    'browser_download_url': 'https://github.com/o/r/releases/download/v1.1.0/TGetter-1.1.0.zip'}]}
info = github.latest_release('o/r', opener=api(good))
check('GitHub: latest release parsed', info['version'] == '1.1.0' and info['asset_name'] == 'TGetter-1.1.0.zip')
for name, answer, words in (
        ('no zip asset', {**good, 'assets': [{'name': 'other.zip', 'browser_download_url': 'https://github.com/x'}]}, 'has no'),
        ('asset not on GitHub', {**good, 'assets': [{**good['assets'][0], 'browser_download_url': 'https://evil.example/x.zip'}]}, 'not hosted on github')):
    try:
        github.latest_release('o/r', opener=api(answer))
        check(f'GitHub: {name} refused', False)
    except github.UpdateCheckError as e:
        check(f'GitHub: {name} refused', words in str(e).lower(), str(e))
try:
    github.latest_release('o/r; rm -rf /', opener=api(good))
    check('GitHub: odd repository names refused', False)
except github.UpdateCheckError:
    check('GitHub: odd repository names refused', True)
write('update.json', '{"github_repo": "owner/repo"}')
check('update.json read', github.read_repo(root) == 'owner/repo')
write('update.json', '{"github_repo": "../../x"}')
check('invalid update.json ignored', github.read_repo(root) == '')
dl = os.path.join(key_dir, 'dl.zip')
with open(zip_v11, 'rb') as f:
    payload = f.read()
github.download('https://github.com/o/r/x.zip', dl, opener=lambda u, t, a=None: FakeResp(payload))
check('download writes the file', open(dl, 'rb').read() == payload and not os.path.exists(dl + '.part'))
try:
    github.download('https://github.com/o/r/x.zip', dl + '2', opener=lambda u, t, a=None: FakeResp(b'x', length=10 ** 9))
    check('oversized download refused', False)
except github.UpdateCheckError:
    check('oversized download refused', not os.path.exists(dl + '2') and not os.path.exists(dl + '2.part'))

# ---------- the launcher window, with fake uv and GitHub ----------
import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402
from tglauncher import ui  # noqa: E402

write('update.json', '{"github_repo": "owner/repo"}')
integrity.write_manifest(root)          # update.json changed: re-sign like a publisher would
sys.path.insert(0, p('tools'))
tool.main(['--key', key_path, 'sign'])
uvtool.uv_version = lambda base: 'uv 0.0.0 (fake)'
synced = []
uvtool.sync = lambda base, on_line=None, reinstall=False: synced.append(reinstall) or True
os.makedirs(os.path.dirname(uvtool.venv_python(root)), exist_ok=True)
open(uvtool.venv_python(root), 'w').close()
launched = []
uvtool.launch_app = lambda base, ready_file=None: launched.append(base)
github.latest_release = lambda repo, timeout=8, opener=None: {**info, 'asset_url': 'https://github.com/o/r/x.zip'}
github.download = lambda url, dest, progress=None, timeout=30, opener=None: shutil.copy(zip_v11, dest) or dest
answers = []
messagebox.askyesno = lambda *a, **k: answers.append(a[0]) or True
messagebox.showinfo = lambda *a, **k: answers.append(a[0])
messagebox.showerror = lambda *a, **k: answers.append(('ERROR', a))
restarted = []
ui.Launcher.restart = lambda self: restarted.append(True)

r = tk.Tk()
launcher = ui.Launcher(r, root)


def wait(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r.update()
        if cond():
            return True
        time.sleep(0.02)
    return False


wait(lambda: not launcher.busy)
st = {k: v[0] for k, v in launcher.state.items()}
check('launcher: checks pass (python, packages, files, signature)',
      st['python'] == 'ok' and st['packages'] == 'ok' and st['files'] == 'ok' and st['signature'] == 'ok', st)
check('launcher: update 1.1.0 offered', st['update'] == 'info' and str(launcher.btn_update['state']) == 'normal')
check('launcher: packages installed (uv sync)', synced == [False], synced)
check('launcher: Start is enabled', str(launcher.btn_launch['state']) == 'normal')

launcher.install_update()
wait(lambda: restarted, 30)
check('launcher: update installed and launcher restarted', restarted and release.current_version(root) == '1.1.0'
      and integrity.verify_integrity(root) == [], answers[-1:])

# A broken file blocks the start.
restarted.clear()
r.destroy()
write('tgetter/engine.py', 'broken')
r = tk.Tk()
launcher = ui.Launcher(r, root)
wait(lambda: not launcher.busy)
check('launcher: a modified file blocks Start', launcher.state['files'][0] == 'error'
      and str(launcher.btn_launch['state']) == 'disabled', launcher.state['files'])
r.destroy()

shutil.rmtree(key_dir, ignore_errors=True)
sys.exit(summary())
