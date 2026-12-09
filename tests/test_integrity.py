"""Start-up integrity check of the modules. Run: python tests/test_integrity.py"""
import os
import shutil
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import check, isolated_app, summary  # noqa: E402

root = isolated_app()
import tgetter_app as launcher  # noqa: E402  (the copy in the temp folder)


def module(rel):
    return os.path.join(root, *rel.split('/'))


def verify():
    return launcher.verify_integrity(root)


check('the launcher being tested is the temp copy', os.path.dirname(launcher.__file__) == root)
check('untouched copy passes', verify() == [], verify())

# Line endings only: must still pass.
path = module('tgetter/engine.py')
original = open(path, 'rb').read()
open(path, 'wb').write(original.replace(b'\n', b'\r\n'))
check('LF -> CRLF conversion is not a modification', verify() == [], verify())

# A real change.
open(path, 'wb').write(original + b'\n# injected\n')
check('modified module detected', verify() == ['Modified: tgetter/engine.py'], verify())
open(path, 'wb').write(original)

# A missing module.
shutil.move(module('tgetter/text.py'), os.path.join(root, 'text.bak'))
check('missing module detected', verify() == ['Missing: tgetter/text.py'], verify())
shutil.move(os.path.join(root, 'text.bak'), module('tgetter/text.py'))

# Planted modules: a binary extension would be imported instead of engine.py, and an extra .py could be imported too.
for planted in ('tgetter/engine.pyd', 'tgetter/web/extra.py', 'tgetter/sessions.pyc', 'tglauncher/evil.py'):
    open(module(planted), 'wb').write(b'x')
    check(f'unexpected file detected: {planted}', verify() == [f'Unexpected file (not in the list): {planted}'], verify())
    os.remove(module(planted))

# Bytecode cache is ignored by the check (the launcher never loads it).
os.makedirs(module('tgetter/__pycache__'), exist_ok=True)
open(module('tgetter/__pycache__/engine.cpython-315.pyc'), 'wb').write(b'x')
check('__pycache__ is not reported', verify() == [], verify())

# Missing or empty manifest.
manifest = os.path.join(root, launcher.MANIFEST)
saved = open(manifest, 'rb').read()
os.remove(manifest)
check('missing manifest blocks start', len(verify()) == 1 and 'missing' in verify()[0])
open(manifest, 'w').write('# nothing\n')
check('empty manifest blocks start', len(verify()) == 1 and 'empty' in verify()[0])
open(manifest, 'wb').write(saved)

# The launcher refuses to start and reports the problem (the error window is replaced here).
open(path, 'ab').write(b'# changed\n')
reported = []
launcher.report_integrity_failure = reported.append
launcher.HERE = root
try:
    launcher.main()
    check('launcher stops on a failed check', False)
except SystemExit as e:
    check('launcher stops on a failed check', e.code == 2 and reported == [['Modified: tgetter/engine.py']],
          (e.code, reported))
open(path, 'wb').write(original)
check('restored copy passes again', verify() == [], verify())

sys.exit(summary())
