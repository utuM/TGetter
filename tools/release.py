"""Publisher tool: create the signing key, sign a release and build the zip for GitHub.

    python tools/release.py keygen                  once: creates your signing key
    python tools/release.py release --version 1.1.0 sets the version, signs, builds dist/TGetter-1.1.0.zip
    python tools/release.py sign                    only regenerates and signs the file list
    python tools/release.py build                   only builds the zip from the signed list
    python tools/release.py verify dist/TGetter-1.1.0.zip   checks a zip like the launcher would

The private key is kept OUTSIDE the app folder (default: ~/.tgetter/release-signing-key.json),
encrypted with a password (scrypt + AES-256 + HMAC-SHA256, the same as the session files). Only
the public key goes into the app (release-key.pub). Whoever has the private key and its password
can publish updates that every installed copy accepts, so keep it safe; if it is lost, existing
copies cannot be updated automatically any more (a new key must be installed by hand).

Run it with the app's Python (it needs pyaes):  .venv\\Scripts\\python tools\\release.py ...
The password can also come from the environment variable TGC_RELEASE_PASSWORD (for scripts)."""

import argparse
import getpass
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

from tglauncher import ed25519, integrity, release  # noqa: E402

DEFAULT_KEY = os.path.join(os.path.expanduser('~'), '.tgetter', 'release-signing-key.json')
KEY_FORMAT = 'tgetter-release-key'


def _password(confirm=False):
    env = os.environ.get('TGC_RELEASE_PASSWORD')
    if env:
        return env
    pw = getpass.getpass('Signing key password: ')
    if confirm:
        if len(pw) < 10:
            sys.exit('Use at least 10 characters.')
        if getpass.getpass('Repeat the password: ') != pw:
            sys.exit('The passwords do not match.')
    return pw


def _sessions():
    try:
        from tgetter import sessions
    except ImportError as e:
        sys.exit(f'{e}. Run this tool with the app\'s Python: .venv\\Scripts\\python tools\\release.py')
    return sessions


def _inside_app(path):
    root = os.path.normcase(os.path.abspath(ROOT)) + os.sep
    return os.path.normcase(os.path.abspath(path)).startswith(root)


def keygen(args):
    if _inside_app(args.key):
        sys.exit('Keep the private key outside the app folder, or it would end up in backups and copies.')
    if os.path.exists(args.key) and not args.force:
        sys.exit(f'{args.key} already exists. Use --force only if you really want a new key: copies that '
                 'trust the old key will not accept releases signed with the new one.')
    sessions = _sessions()
    secret = ed25519.generate_private_key()
    public = ed25519.public_key(secret)
    keys = sessions.SessionKeys.derive(_password(confirm=True))
    doc = {'format': KEY_FORMAT, 'kdf': {'salt': sessions._b64e(keys.salt), **keys.kdf},
           'public': public.hex(), 'cipher': sessions.encrypt_payload({'seed': secret.hex()}, keys)}
    os.makedirs(os.path.dirname(os.path.abspath(args.key)), exist_ok=True)
    with open(args.key, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=1)
    with open(os.path.join(ROOT, integrity.PUBLIC_KEY_FILE), 'w', encoding='ascii', newline='\n') as f:
        f.write('# Public key of the TGetter publisher. The launcher installs only releases signed\n'
                '# with the matching private key (kept by the publisher, never in this folder).\n'
                f'{public.hex()}\n')
    print(f'Private key: {args.key}  (encrypted; back it up somewhere safe)')
    print(f'Public key written to {integrity.PUBLIC_KEY_FILE}, fingerprint {integrity.key_id(public)}')


def load_secret(path):
    sessions = _sessions()
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except OSError as e:
        sys.exit(f'Cannot read the signing key {path}: {e}\nCreate one with: tools/release.py keygen')
    if doc.get('format') != KEY_FORMAT:
        sys.exit(f'{path} is not a TGetter signing key.')
    kdf = dict(doc['kdf'])
    salt = sessions._b64d(kdf.pop('salt'))
    keys = sessions.SessionKeys.derive(_password(), salt=salt, kdf=kdf)
    try:
        secret = bytes.fromhex(sessions.decrypt_payload(doc['cipher'], keys)['seed'])
    except sessions.WrongPassword:
        sys.exit('Wrong password for the signing key.')
    if ed25519.public_key(secret).hex() != doc.get('public'):
        sys.exit('The signing key file is damaged.')
    return secret


def set_version(version):
    release.parse_version(version)      # raises on nonsense
    path = os.path.join(ROOT, *release.VERSION_FILE.split('/'))
    with open(path, encoding='utf-8') as f:
        text = f.read()
    if release.version_from_source(text) is None:
        text = text.rstrip('\n') + f"\n\n__version__ = '{version}'\n"
    else:
        text = re.sub(r'''^__version__\s*=\s*['"][^'"]*['"]''', f"__version__ = '{version}'", text, flags=re.M)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def sign(args):
    public = integrity.read_public_key(ROOT)
    if public is None:
        sys.exit(f'No {integrity.PUBLIC_KEY_FILE} in the app folder. Create a key first: tools/release.py keygen')
    if args.version:
        set_version(args.version)
    added, changed, removed = integrity.write_manifest(ROOT)
    for title, items in (('Added', added), ('Changed', changed), ('Removed', removed)):
        for rel in items:
            print(f'{title}: {rel}')
    secret = load_secret(args.key)
    if ed25519.public_key(secret) != public:
        sys.exit(f'This signing key does not match {integrity.PUBLIC_KEY_FILE}: installed copies would reject it.')
    integrity.sign_manifest(ROOT, secret)
    status, text = integrity.signature_status(ROOT)
    print(f'Signed version {release.current_version(ROOT)}: {text}')
    if status != 'signed':
        sys.exit('Signing failed.')


def build(args):
    status, text = integrity.signature_status(ROOT)
    if status != 'signed':
        sys.exit(f'Sign the release first ({text})')
    problems = integrity.verify_integrity(ROOT)
    if problems:
        sys.exit('Files changed after signing: ' + '; '.join(problems[:5]) + '\nRun the sign step again.')
    version = release.current_version(ROOT)
    os.makedirs(os.path.join(ROOT, 'dist'), exist_ok=True)
    out = os.path.join(ROOT, 'dist', f'{release.ASSET_PREFIX}{version}.zip')
    release.build_release_zip(ROOT, out)
    checked, entries = release.verify_release_zip(out, integrity.read_public_key(ROOT))
    print(f'Built {out}: version {checked}, {len(entries)} files, {os.path.getsize(out) / 1024:.0f} KB, '
          'verified like the launcher does.')
    print(f'\nPublish it: on GitHub create a release with the tag v{version} and attach this zip.\n'
          f'(With the GitHub CLI: gh release create v{version} "{out}" --title "TGetter {version}" --notes "...")')
    return out


def verify(args):
    try:
        version, entries = release.verify_release_zip(args.zip, integrity.read_public_key(ROOT))
    except release.ReleaseError as e:
        sys.exit(f'NOT OK: {e}')
    key = integrity.key_id(integrity.read_public_key(ROOT))
    print(f'OK: version {version}, {len(entries)} files, signed with key {key}')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--key', default=DEFAULT_KEY, help=f'private key file (default: {DEFAULT_KEY})')
    sub = p.add_subparsers(dest='cmd', required=True)
    k = sub.add_parser('keygen', help='create a new signing key')
    k.add_argument('--force', action='store_true', help='replace an existing key')
    s = sub.add_parser('sign', help='regenerate and sign the file list')
    s.add_argument('--version', help='set the app version first, e.g. 1.1.0')
    sub.add_parser('build', help='build the release zip from the signed file list')
    r = sub.add_parser('release', help='sign and build in one step')
    r.add_argument('--version', help='set the app version first, e.g. 1.1.0')
    v = sub.add_parser('verify', help='check a release zip like the launcher does')
    v.add_argument('zip')
    args = p.parse_args(argv)
    if args.cmd == 'keygen':
        keygen(args)
    elif args.cmd == 'sign':
        sign(args)
    elif args.cmd == 'build':
        build(args)
    elif args.cmd == 'release':
        sign(args)
        build(args)
    elif args.cmd == 'verify':
        verify(args)


if __name__ == '__main__':
    main()
