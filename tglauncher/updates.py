"""Installing an update from GitHub (or a release zip), then restarting the launcher."""

import os
import platform
import subprocess
import sys
from tkinter import messagebox

from tglauncher import github, release, uvtool
from tglauncher.common import APP, fmt_size


class UpdatesMixin:
    """Downloads, verifies and installs a release. Mixed into Launcher."""

    def _progress(self, done, total):
        def show():
            if not self.pbar.winfo_ismapped():
                self.pbar.pack(fill='x', pady=(0, 10), before=self.btns)
            self.pbar.configure(value=(done / total * 1000) if total else 0)
        self.post(show)

    def install_update(self):
        info = self.update_info
        if not info:
            return
        notes = info['notes'][:900] + ('…' if len(info['notes']) > 900 else '')
        text = (f'Install version {info["version"]}? (installed: {release.current_version(self.base)})\n\n'
                + (f'What is new:\n{notes}\n\n' if notes else '')
                + 'First a backup of the current version is made, including your settings and encrypted '
                  'sessions. If anything goes wrong, the current version is put back automatically.')
        if not messagebox.askyesno(f'{APP} launcher', text, parent=self.root):
            return
        self._work(lambda: self._download_and_install(info), self._installed)

    def _download_and_install(self, info):
        folder = os.path.join(self.base, '.tools', 'downloads')
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, os.path.basename(info['asset_name']))
        self.log(f'Downloading {info["asset_name"]} ({fmt_size(info["size"])})…')
        github.download(info['asset_url'], dest, progress=self._progress)
        try:
            return self._install_zip(dest)
        finally:
            try:
                os.remove(dest)
            except OSError:
                pass

    def _install_zip(self, path):
        version, backup = release.install_release(self.base, path, log=self.log)
        self.log('Updating the packages to the versions the new release locks…')
        self._check_packages(uvtool.uv_version(self.base))
        return version

    def _installed(self, version):
        self.pbar.configure(value=0)
        self.pbar.pack_forget()
        messagebox.showinfo(f'{APP} launcher', f'Version {version} is installed. The launcher restarts now.',
                            parent=self.root)
        self.restart()

    def restart(self):
        """The launcher itself may have been updated, so it starts again from the new files."""
        flags = subprocess.CREATE_NO_WINDOW if platform.system() == 'Windows' else 0
        subprocess.Popen([sys.executable, os.path.join(self.base, 'tg_launcher.py')], cwd=self.base,
                         creationflags=flags)
        self.root.destroy()
