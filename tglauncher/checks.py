"""The checks shown in the launcher: Python and uv, the packages, the app files, the signature and updates."""

import os
import platform

from tglauncher import github, integrity, release, uvtool
from tglauncher.common import CHECKS, lock_hash, LOCK_STAMP


class ChecksMixin:
    """Runs the checks in a background thread. Mixed into Launcher."""

    def run_checks(self):
        if self.busy:
            return
        self.update_info = None
        for key, _ in CHECKS:
            self._set_check(key, 'pending', 'Checking…')
        self.var_version.set(f'Version {release.current_version(self.base)}')
        self._work(self._checks, self._checks_done)

    def _checks(self):
        base = self.base
        uv = uvtool.uv_version(base)
        py = f'Launcher runs on Python {platform.python_version()}.'
        if uv:
            self.set_check('python', 'ok', f'{py} {uv}.')
        else:
            self.set_check('python', 'error', f'{py} uv was not found: run install.bat / install.sh.')

        problems = integrity.verify_integrity(base)
        if problems:
            more = f' (+{len(problems) - 3} more)' if len(problems) > 3 else ''
            self.set_check('files', 'error', '; '.join(problems[:3]) + more +
                           '. Restore a backup (Backups…) or install the release again.')
            for p in problems:
                self.log(f'Integrity: {p}')
        else:
            count = len(integrity.read_manifest(base))
            self.set_check('files', 'ok', f'All {count} files match the file list.')

        status, text = integrity.signature_status(base)
        self.set_check('signature', {'signed': 'ok', 'unsigned': 'warn', 'nokey': 'warn',
                                     'invalid': 'error'}[status], text)

        self._check_packages(uv)
        return self._check_update()

    def _check_packages(self, uv, reinstall=False):
        base = self.base
        if not uv:
            self.set_check('packages', 'error', 'Cannot check without uv.')
            return
        lock = lock_hash(base)
        stamp_path = os.path.join(base, LOCK_STAMP)
        try:
            with open(stamp_path, encoding='ascii') as f:
                stamp = f.read().strip()
        except OSError:
            stamp = None
        if not reinstall and lock and stamp == lock and os.path.isfile(uvtool.venv_python(base)):
            self.set_check('packages', 'ok', 'Installed, exactly as locked in uv.lock.')
            return
        self.set_check('packages', 'pending',
                       'Installing Python and the locked packages (first start can take a minute)…')
        ok = uvtool.sync(base, on_line=lambda line: self.log(f'uv: {line}'), reinstall=reinstall)
        if ok:
            if lock:      # remember which lock file was installed, so the next start is instant
                try:
                    with open(stamp_path, 'w', encoding='ascii') as f:
                        f.write(lock)
                except OSError:
                    pass
            self.set_check('packages', 'ok', 'Installed, exactly as locked in uv.lock (hashes checked by uv).')
        else:
            self.set_check('packages', 'error', 'Installing the packages failed; see the log below. '
                                                'Check the internet connection and press Repair.')

    def _check_update(self):
        repo = github.read_repo(self.base)
        if not repo:
            self.set_check('update', 'warn', 'Not set up: no GitHub repository in update.json.')
            return None
        current = release.current_version(self.base)
        try:
            info = github.latest_release(repo)
        except github.UpdateCheckError as e:
            self.set_check('update', 'warn', f'Could not check: {e}')
            return None
        if release.is_newer(info['version'], current):
            self.set_check('update', 'info', f'Version {info["version"]} is available (installed: {current}).')
            return info
        self.set_check('update', 'ok', f'Up to date ({current}; latest release on GitHub: {info["version"]}).')
        return None

    def _checks_done(self, update_info):
        self.update_info = update_info
        self._refresh_buttons()
        if self.update_info:
            self._log(f'Update available: {self.update_info["version"]}')
        all_ok = all(self.state[k][0] in ('ok',) for k in ('python', 'packages', 'files')) \
            and self.state['signature'][0] != 'error'
        if self.var_auto.get() and all_ok and not self.update_info and not getattr(self, '_auto_done', False):
            self._auto_done = True
            self._log('Every check passed; starting the app.')
            self.root.after(600, self.launch)

    def repair_packages(self):
        self._work(lambda: self._check_packages(uvtool.uv_version(self.base), reinstall=True))
