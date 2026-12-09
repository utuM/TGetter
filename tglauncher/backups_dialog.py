"""The Backups window: list, restore, delete and make backups, or install a release zip by hand."""

import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from tglauncher import integrity, release, uvtool
from tglauncher.common import APP, fmt_size, open_folder
from tglauncher.style import dark_title_bar, PALETTES


class BackupsDialog:
    def __init__(self, launcher):
        self.l = launcher
        base = launcher.base
        win = self.win = tk.Toplevel(launcher.root)
        win.title('Backups')
        win.transient(launcher.root)
        frm = ttk.Frame(win, padding=12)
        frm.pack(fill='both', expand=True)
        ttk.Label(frm, text=f'Backups are kept in {os.path.join(base, release.BACKUP_DIR)} '
                            f'(the newest {release.KEEP_BACKUPS}). One is made automatically before every '
                            'update and every restore.', style='Muted.TLabel', wraplength=560,
                  justify='left').pack(anchor='w', pady=(0, 8))
        self.tree = ttk.Treeview(frm, columns=('version', 'created', 'reason', 'data', 'size'),
                                 show='headings', height=7, selectmode='browse')
        for col, text, width in (('version', 'Version', 80), ('created', 'Created', 140),
                                 ('reason', 'Why', 210), ('data', 'Settings', 70), ('size', 'Size', 70)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor='w')
        self.tree.pack(fill='both', expand=True)
        btns = ttk.Frame(frm)
        btns.pack(fill='x', pady=(10, 0))
        ttk.Button(btns, text='Restore…', style='Outline.TButton', command=self.restore).pack(side='left')
        ttk.Button(btns, text='Delete', command=self.delete).pack(side='left', padx=(8, 0))
        ttk.Button(btns, text='Back up now', command=self.backup_now).pack(side='left', padx=(8, 0))
        ttk.Button(btns, text='Install a release zip…', command=self.install_file).pack(side='left', padx=(8, 0))
        ttk.Button(btns, text='Close', command=win.destroy).pack(side='right')
        ttk.Button(btns, text='Open folder', command=lambda: open_folder(
            os.path.join(base, release.BACKUP_DIR))).pack(side='right', padx=(0, 8))
        self.refresh()
        win.update_idletasks()
        pw, ph = launcher.root.winfo_width(), launcher.root.winfo_height()
        px, py = launcher.root.winfo_rootx(), launcher.root.winfo_rooty()
        w, h = max(620, win.winfo_reqwidth()), max(330, win.winfo_reqheight())
        win.geometry(f'{w}x{h}+{px + (pw - w) // 2}+{py + (ph - h) // 2}')
        dark_title_bar(win, launcher.c is PALETTES['dark'])
        win.grab_set()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        for b in release.list_backups(self.l.base):
            iid = self.tree.insert('', 'end', values=(
                b['version'], time.strftime('%Y-%m-%d %H:%M', time.localtime(b['created'])),
                b['reason'], 'yes' if b['data'] else 'no', fmt_size(b['size'])))
            self.items[iid] = b

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('Backups', 'Select a backup first.', parent=self.win)
            return None
        return self.items[sel[0]]

    def restore(self):
        b = self._selected()
        if not b:
            return
        restore_data = False
        if b['data']:
            answer = messagebox.askyesnocancel(
                'Restore backup',
                f'Restore version {b["version"]} from {os.path.basename(b["path"])}?\n\n'
                'Also restore the settings and sessions saved in this backup?\n'
                '  Yes: app files, settings and sessions\n'
                '  No: app files only (keeps your current settings and sessions)\n\n'
                'The current state is backed up first.', parent=self.win)
            if answer is None:
                return
            restore_data = answer
        elif not messagebox.askyesno('Restore backup', f'Restore version {b["version"]}? '
                                     'The current state is backed up first.', parent=self.win):
            return
        self.win.destroy()

        def work():
            version = release.restore_backup(self.l.base, b['path'], restore_data=restore_data)
            self.l.log(f'Restored version {version}' + (' with settings and sessions.' if restore_data else '.'))
            self.l._check_packages(uvtool.uv_version(self.l.base))
            return version
        self.l._work(work, lambda v: (messagebox.showinfo(f'{APP} launcher', f'Version {v} is restored. '
                                                          'The launcher restarts now.', parent=self.l.root),
                                      self.l.restart()))

    def delete(self):
        b = self._selected()
        if b and messagebox.askyesno('Delete backup', f'Delete {os.path.basename(b["path"])} permanently?',
                                     default='no', parent=self.win):
            try:
                os.remove(b['path'])
            except OSError as e:
                messagebox.showerror('Backups', str(e), parent=self.win)
            self.refresh()

    def backup_now(self):
        try:
            path = release.make_backup(self.l.base, reason='made by hand')
            self.l._log(f'Backup made: {os.path.basename(path)}')
        except OSError as e:
            messagebox.showerror('Backups', str(e), parent=self.win)
        self.refresh()

    def install_file(self):
        path = filedialog.askopenfilename(parent=self.win, title='Choose a release zip',
                                          filetypes=[('Release archive', f'{release.ASSET_PREFIX}*.zip'),
                                                     ('Zip archive', '*.zip')])
        if not path:
            return
        try:
            version, _ = release.verify_release_zip(path, integrity.read_public_key(self.l.base))
        except release.ReleaseError as e:
            messagebox.showerror('Install a release', f'This file cannot be installed:\n\n{e}', parent=self.win)
            return
        if not messagebox.askyesno('Install a release',
                                   f'The archive is a correctly signed release, version {version}.\n\n'
                                   f'Install it? (installed: {release.current_version(self.l.base)})\n'
                                   'A backup is made first.', parent=self.win):
            return
        self.win.destroy()
        self.l._work(lambda: self.l._install_zip(path), self.l._installed)
