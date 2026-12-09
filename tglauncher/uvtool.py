"""Running uv: the tool that installs Python and the app's exact package versions.

Everything uv downloads stays inside the app folder (portable mode): the Python it installs in
.tools/python, its download cache in .tools/cache, the packages in .venv. The package versions and
their SHA-256 hashes are fixed in uv.lock, which is itself covered by the signed file list, so
`uv sync --frozen` installs exactly what the release was tested with and checks every download."""

import os
import platform
import shutil
import subprocess

WINDOWS = platform.system() == 'Windows'
TOOLS = '.tools'


def uv_env(base):
    env = dict(os.environ)
    env['UV_PYTHON_INSTALL_DIR'] = os.path.join(base, TOOLS, 'python')
    env['UV_CACHE_DIR'] = os.path.join(base, TOOLS, 'cache')
    env['UV_PROJECT_ENVIRONMENT'] = os.path.join(base, '.venv')
    env['UV_PYTHON_PREFERENCE'] = 'only-managed'   # never a random system Python
    env.pop('VIRTUAL_ENV', None)
    return env


def find_uv(base):
    """Path of the uv program, or None. The copy in .tools/uv (installed by install.*) comes first."""
    exe = 'uv.exe' if WINDOWS else 'uv'
    for candidate in (os.environ.get('TGC_UV'), os.path.join(base, TOOLS, 'uv', exe)):
        if candidate and os.path.isfile(candidate):
            return candidate
    return shutil.which('uv')


def _flags():
    return subprocess.CREATE_NO_WINDOW if WINDOWS else 0


def run_uv(base, args, on_line=None):
    """Runs uv with args in the app folder; on_line(text) gets each output line.
    Returns the exit code (127 if uv is missing)."""
    uv = find_uv(base)
    if not uv:
        if on_line:
            on_line('uv is not installed. Run install.bat (Windows) or install.sh (Linux) first.')
        return 127
    proc = subprocess.Popen([uv, *args], cwd=base, env=uv_env(base), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                            encoding='utf-8', errors='replace', creationflags=_flags())
    for line in proc.stdout:
        if on_line and line.strip():
            on_line(line.rstrip())
    return proc.wait()


def uv_version(base):
    uv = find_uv(base)
    if not uv:
        return None
    try:
        out = subprocess.run([uv, '--version'], capture_output=True, text=True, timeout=15,
                             creationflags=_flags())
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def sync(base, on_line=None, reinstall=False):
    """Installs Python and exactly the locked packages into .venv. Returns True on success."""
    args = ['sync', '--frozen', '--no-install-project']
    if reinstall:
        args.append('--reinstall')
    return run_uv(base, args, on_line) == 0


def venv_python(base, gui=True):
    if WINDOWS:
        return os.path.join(base, '.venv', 'Scripts', 'pythonw.exe' if gui else 'python.exe')
    return os.path.join(base, '.venv', 'bin', 'python')


def launch_app(base, ready_file=None):
    """Starts the app with the project's Python, detached from the launcher. The app writes
    ready_file once its window is on screen."""
    python = venv_python(base)
    if not os.path.isfile(python):
        raise FileNotFoundError(f'{python} is missing; the packages are not installed yet.')
    kwargs = {'cwd': base, 'close_fds': True}
    if WINDOWS:
        kwargs['creationflags'] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs['start_new_session'] = True
    env = dict(os.environ)
    env.pop('VIRTUAL_ENV', None)
    if ready_file:
        env['TGC_READY_FILE'] = ready_file
    return subprocess.Popen([python, os.path.join(base, 'tgetter_app.py')], env=env, **kwargs)
