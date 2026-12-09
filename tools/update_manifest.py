"""Regenerates tgetter.sha256, the SHA-256 list of every file of the app.

Run it after you change any file of the app:
    python tools/update_manifest.py

It lists what was added, changed or removed compared with the previous list, so you can
confirm that only the files you meant to change are different. The old signature
(tgetter.sha256.sig) no longer matches and is removed: the launcher then shows the copy as
"not signed" until you sign a release with tools/release.py.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

from tglauncher import integrity  # noqa: E402  (the same code the app and the launcher use)


def main():
    added, changed, removed = integrity.write_manifest(ROOT)
    for title, items in (('Added', added), ('Changed', changed), ('Removed', removed)):
        for rel in items:
            print(f'{title}: {rel}')
    count = len(integrity.read_manifest(ROOT))
    print(f'{integrity.MANIFEST}: {count} files' + ('' if added or changed or removed else ', no changes'))


if __name__ == '__main__':
    main()
