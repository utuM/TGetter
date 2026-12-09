"""Test helpers.

The app stores its data next to itself (portable mode), so the tests never import the
real copy: they copy tgetter_app.py and the tgetter package into a temporary folder and
import from there. Your own data/ folder and sessions are never touched.
"""
import os
import shutil
import sys
import tempfile

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Test names contain "…" and "→"; print them correctly also when the output is piped on Windows.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass
RESULTS = []


def isolated_app():
    """Copies the app into a temp folder, points it there and returns that folder."""
    root = tempfile.mkdtemp(prefix='tgetter_test_')
    # Every file in the file list, plus the list and its signature. The list is read by hand here,
    # so the real copy of the app's modules is never imported by the tests.
    names = ['tgetter.sha256', 'tgetter.sha256.sig']
    with open(os.path.join(PROJECT, 'tgetter.sha256'), encoding='utf-8') as f:
        names += [line.split(maxsplit=1)[1].strip() for line in f if line.strip() and not line.startswith('#')]
    for rel in names:
        src = os.path.join(PROJECT, *rel.split('/'))
        if os.path.isfile(src):
            dst = os.path.join(root, *rel.split('/'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(src, dst)
    # No "old version" data to migrate from.
    os.environ['APPDATA'] = os.path.join(root, 'roaming')
    os.environ['XDG_CONFIG_HOME'] = os.path.join(root, 'roaming')
    sys.path.insert(0, root)
    return root


def check(name, cond, extra=''):
    RESULTS.append((name, bool(cond)))
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{extra}]' if extra else ''), flush=True)


def summary():
    failed = [n for n, ok in RESULTS if not ok]
    print(f'\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed' + (f'; FAILED: {failed}' if failed else ''))
    return 1 if failed else 0
