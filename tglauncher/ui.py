"""The launcher window: shows the checks, installs updates, manages backups, starts the app.

The checks run in a background thread and report to the window through a queue, so the window
stays responsive while uv installs packages or a release downloads."""

import json
import os
import platform
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from tglauncher import release, uvtool
from tglauncher.backups_dialog import BackupsDialog
from tglauncher.checks import ChecksMixin
from tglauncher.common import APP, CHECKS, ICONS, SETTINGS, work_area
from tglauncher.style import dark_title_bar, PALETTES, StyleMixin, theme_mode
from tglauncher.updates import UpdatesMixin


class Launcher(StyleMixin, ChecksMixin, UpdatesMixin):
    """The launcher window. Its parts: StyleMixin (style.py), ChecksMixin (checks.py) and
    UpdatesMixin (updates.py); the Backups window is backups_dialog.py, shared names are in common.py.
    This module builds the window and has the Diagnostics panel, the thread plumbing, the status
    pill and buttons, and starting the app."""

    def __init__(self, root, base):
        self.root, self.base = root, base
        self.q = queue.Queue()
        self.busy = False
        self.state = {key: ('pending', '') for key, _ in CHECKS}
        self.update_info = None
        self.settings = self._load_settings()
        dark = theme_mode(base)
        self.c = PALETTES['dark' if dark else 'light']
        self._button_images = []    # Tk forgets images that Python does not keep
        self._drawn = False         # True once the drawn (image) styles exist
        self._style()

        root.title(f'{APP} launcher')
        root.configure(background=self.c['bg'])
        root.protocol('WM_DELETE_WINDOW', self.close)
        self._build()
        root.update_idletasks()
        ax, ay, aw, ah = work_area(root)
        w, h = min(max(440, root.winfo_reqwidth()), aw), min(root.winfo_reqheight(), ah)
        root.geometry(f'{w}x{h}+{ax + (aw - w) // 2}+{ay + max(0, (ah - h) // 3)}')
        root.minsize(w, min(h, 420))
        dark_title_bar(root, dark)
        root.after(50, self._poll)
        self.run_checks()

    def _build(self):
        c = self.c
        outer = self.outer = ttk.Frame(self.root, padding=(22, 14, 22, 12))
        outer.pack(fill='both', expand=True)
        outer.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        # Left: the launcher itself. Right (hidden at first): the Diagnostics panel.
        col = self.col = ttk.Frame(outer)
        col.grid(row=0, column=0, sticky='new', padx=10)

        self._logo_img = self._logo()
        if self._logo_img is not None:
            ttk.Label(col, image=self._logo_img).pack()
        ttk.Label(col, text=APP, style='Title.TLabel').pack(pady=(8, 0))
        self.var_version = tk.StringVar(value=f'Version {release.current_version(self.base)}')
        ttk.Label(col, textvariable=self.var_version, style='Muted.TLabel').pack()
        self.pill = ttk.Label(col, text='Checking…')
        self._pill_styles = {}
        self._set_pill('Checking…', c['muted'], c['surface2'])
        self.pill.pack(pady=(8, 2))
        self.btn_update = ttk.Button(col, text='⬇  Install update', style='Outline.TButton',
                                     command=self.install_update, state='disabled')

        self.checks_frame = ttk.Frame(col)
        self.checks_frame.pack(fill='x', pady=(8, 2))
        grid = self.checks_frame
        grid.columnconfigure(1, weight=1)
        self.rows = {}
        for i, (key, title) in enumerate(CHECKS):
            icon = ttk.Label(grid, text=ICONS['pending'], style='pending.Icon.TLabel', width=2, anchor='center')
            icon.grid(row=i, column=0, sticky='w', pady=3, padx=(0, 8))
            ttk.Label(grid, text=title, style='Check.TLabel').grid(row=i, column=1, sticky='w', pady=3)
            status = ttk.Label(grid, text='Checking…', style='pending.Status.TLabel')
            status.grid(row=i, column=2, sticky='e', pady=3)
            self.rows[key] = (icon, status)

        ttk.Separator(col).pack(fill='x', pady=(8, 10))

        # Shown only while a release downloads.
        self.pbar = ttk.Progressbar(col, maximum=1000, mode='determinate')
        self.btn_launch = ttk.Button(col, text='▷   Launch application', style='Accent.TButton',
                                     command=self.launch, state='disabled')
        self.btn_launch.pack(fill='x')
        self.btns = self.btn_launch
        links = ttk.Frame(col)
        links.pack(pady=(6, 2))
        self.btn_repair = ttk.Button(links, text='Repair', style='Link.TButton', command=self.repair_packages)
        self.btn_repair.pack(side='left')
        ttk.Label(links, text='|', style='Muted.TLabel').pack(side='left', padx=6)
        ttk.Button(links, text='Backups', style='Link.TButton', command=self.open_backups).pack(side='left')
        ttk.Label(links, text='|', style='Muted.TLabel').pack(side='left', padx=6)
        self.btn_check = ttk.Button(links, text='Check again', style='Link.TButton', command=self.run_checks)
        self.btn_check.pack(side='left')

        self.var_auto = tk.BooleanVar(value=bool(self.settings.get('autostart')))
        ttk.Checkbutton(col, text='Launch automatically when every check passes',
                        variable=self.var_auto, command=self._save_settings).pack(pady=(6, 4))

        ttk.Separator(col).pack(fill='x', pady=(8, 4))
        self._chevrons = self._chevron_images()
        self.btn_diag = ttk.Button(col, text='Diagnostics', style='Ghost.TButton', compound='right',
                                   command=self._toggle_diag)
        self._set_diag_button(False)
        self.btn_diag.pack()

        # Diagnostics: one log, in a panel beside the launcher. Each check writes its full result
        # there once, then uv's output.
        self._logged = {}
        self.diag_sep = ttk.Separator(outer, orient='vertical')
        self.diag = ttk.Frame(outer)
        head = ttk.Frame(self.diag)
        head.pack(fill='x', pady=(2, 6))
        ttk.Label(head, text='Diagnostics', style='Check.TLabel').pack(side='left')
        ttk.Button(head, text='Copy', style='Link.TButton', command=self._copy_log).pack(side='right')
        card = ttk.Frame(self.diag, style='Card.TFrame' if self._drawn else 'TFrame')
        card.pack(fill='both', expand=True)
        inner = tk.Frame(card, background=c['surface'], borderwidth=0, highlightthickness=0 if self._drawn else 1,
                         highlightbackground=c['border'])
        inner.pack(fill='both', expand=True, padx=5, pady=5)
        self.log_box = tk.Text(inner, width=50, height=4, wrap='word', state='disabled', relief='flat',
                               borderwidth=0, highlightthickness=0, background=c['surface'], foreground=c['muted'],
                               selectbackground=c['select'], selectforeground=c['fg'], padx=6, pady=4,
                               font=('Consolas' if platform.system() == 'Windows' else 'TkFixedFont', 9))
        sb = ttk.Scrollbar(inner, orient='vertical', command=self.log_box.yview,
                           style='Slim.Vertical.TScrollbar' if self._drawn else 'Vertical.TScrollbar')
        self.log_box.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y', pady=4)
        self.log_box.pack(side='left', fill='both', expand=True)

    def _set_diag_button(self, opened):
        direction = 'left' if opened else 'right'
        if self._chevrons:
            ch = self._chevrons
            self.btn_diag.configure(text='Diagnostics  ', image=(
                ch[direction, 'normal'], 'pressed', ch[direction, 'pressed'], 'active', ch[direction, 'active']))
        else:
            self.btn_diag.configure(text=('‹  ' if opened else '›  ') + 'Diagnostics')

    def _copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.log_box.get('1.0', 'end-1c'))

    def _toggle_diag(self):
        """Opens or closes the Diagnostics panel at the right of the launcher. The window widens
        for it (moving left if it would leave the screen) and goes back to its place when closed."""
        root = self.root
        root.update_idletasks()
        ax, ay, aw, ah = work_area(root)
        w, h, x, y = root.winfo_width(), root.winfo_height(), root.winfo_x(), root.winfo_y()
        frame_w = root.winfo_rootx() - x          # the window border at each side
        if self.diag.winfo_ismapped():
            self.diag.grid_forget()
            self.diag_sep.grid_forget()
            self.outer.columnconfigure(0, weight=1, minsize=0)
            self.outer.columnconfigure(2, weight=0)
            w, x = self._closed_at
            self._set_diag_button(False)
        else:
            # The launcher column keeps its width; the panel is added beside it.
            self.outer.columnconfigure(0, weight=0, minsize=self.col.winfo_width() + 20)
            root.update_idletasks()
            before = root.winfo_reqwidth()
            self.diag_sep.grid(row=0, column=1, sticky='ns', padx=(8, 16))
            self.diag.grid(row=0, column=2, sticky='nsew')
            self.outer.columnconfigure(2, weight=1)
            root.update_idletasks()
            self._closed_at = (w, x)
            w += root.winfo_reqwidth() - before
            right = ax + aw - 2 * frame_w
            if x + w > right:
                x = max(ax, right - w)
            w = min(w, aw - 2 * frame_w)
            self._set_diag_button(True)
        root.geometry(f'{w}x{h}+{x}+{y}')

    def _fit_to_content(self):
        """Resizes the window to its content, kept inside the free screen area (above the taskbar)."""
        root = self.root
        root.update_idletasks()
        ax, ay, aw, ah = work_area(root)
        frame_extra = root.winfo_rooty() - root.winfo_y()           # title bar height
        w = root.winfo_width()
        h = min(root.winfo_reqheight(), ah - frame_extra - 8)
        x, y = root.winfo_x(), root.winfo_y()
        if y + h + frame_extra > ay + ah:
            y = max(ay, ay + ah - h - frame_extra - 8)
        root.geometry(f'{w}x{h}+{x}+{y}')

    def _load_settings(self):
        try:
            with open(os.path.join(self.base, SETTINGS), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_settings(self):
        self.settings['autostart'] = bool(self.var_auto.get())
        try:
            os.makedirs(os.path.join(self.base, 'data'), exist_ok=True)
            with open(os.path.join(self.base, SETTINGS), 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=1)
        except OSError:
            pass

    def post(self, fn, *args):
        self.q.put(lambda: fn(*args))

    def _poll(self):
        self.root.after(50, self._poll)
        while True:
            try:
                fn = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as e:      # a UI callback must never stop the poller
                self._log(f'UI error: {e!r}')

    def log(self, text):
        self.post(self._log, text)

    def _log(self, text):
        self.log_box.configure(state='normal')
        self.log_box.insert('end', time.strftime('%H:%M:%S ') + text + '\n')
        if int(self.log_box.index('end-1c').split('.')[0]) > 2000:
            self.log_box.delete('1.0', '500.0')
        self.log_box.see('end')
        self.log_box.configure(state='disabled')

    def set_check(self, key, status, text):
        self.post(self._set_check, key, status, text)

    @staticmethod
    def _short(key, status, text):
        """The few words shown next to a check; the full text is under Diagnostics."""
        if status == 'pending':
            return 'Checking…', 'pending'
        if status == 'error':
            return 'Problem', 'error'
        if status == 'info':
            return 'Update available', 'info'
        if status == 'ok':
            return {'files': 'Verified', 'signature': 'Signed', 'update': 'Up to date'}.get(key, 'Ready'), 'ok'
        if text.startswith(('No release key', 'Not set up')):
            return 'Not configured', 'off'
        if key == 'signature':
            return 'Not signed', 'warn'
        return 'Unavailable', 'warn'

    def _set_check(self, key, status, text):
        self.state[key] = (status, text)
        icon, label = self.rows[key]
        short, look = self._short(key, status, text)
        icon.configure(text=ICONS[look], style=f'{look}.Icon.TLabel')
        label.configure(text=short, style=f'{look}.Status.TLabel')
        if status != 'pending' and self._logged.get(key) != text:   # each result once, not on every check
            self._logged[key] = text
            self._log(f'{dict(CHECKS)[key]}: {text}')

    def _set_busy(self, busy):
        self.busy = busy
        for b in (self.btn_check, self.btn_repair):
            b.configure(state='disabled' if busy else 'normal')
        self._refresh_buttons()

    def _refresh_buttons(self):
        ok = self.state['files'][0] == 'ok' and self.state['packages'][0] in ('ok', 'warn')
        self.btn_launch.configure(state='normal' if ok and not self.busy else 'disabled')
        self.btn_update.configure(state='normal' if self.update_info and not self.busy else 'disabled')
        if self.update_info:
            self.btn_update.configure(text=f'⬇  Install update {self.update_info["version"]}')
            if not self.btn_update.winfo_ismapped():
                self.btn_update.pack(pady=(6, 0), after=self.pill)
        elif self.btn_update.winfo_ismapped():
            self.btn_update.pack_forget()
        self._refresh_pill(ok)

    def _refresh_pill(self, ok):
        c = self.c
        states = [s for s, _ in self.state.values()]
        if 'pending' in states:
            text, fg, bg = 'Checking…', c['muted'], c['surface2']
        elif 'error' in states:
            text, fg, bg = '●  Needs attention', c['error'], c['error_soft']
        elif self.update_info:
            text, fg, bg = '●  Update available', c['accent'], c['info_soft']
        elif ok:
            text, fg, bg = '●  Ready to launch', c['ok'], c['ok_soft']
        else:
            text, fg, bg = 'Not ready', c['muted'], c['surface2']
        self._set_pill(text, fg, bg)

    def _work(self, fn, done=None):
        """Runs fn() in a background thread with the buttons locked."""
        self._set_busy(True)

        def run():
            result, error = None, None
            try:
                result = fn()
            except Exception as e:
                error = e
            self.post(self._work_done, done, result, error)
        threading.Thread(target=run, daemon=True).start()

    def _work_done(self, done, result, error):
        self._set_busy(False)
        if error is not None:
            self.pbar.pack_forget()
            self._log(f'Error: {error}')
            messagebox.showerror(f'{APP} launcher', str(error), parent=self.root)
        elif done:
            done(result)

    def launch(self):
        if self.state['signature'][0] == 'error' and not messagebox.askyesno(
                f'{APP} launcher', 'The file list was changed after the release was signed.\n\n'
                'Start the app anyway?', icon='warning', default='no', parent=self.root):
            return
        import tempfile
        ready = os.path.join(tempfile.gettempdir(), f'tgetter-ready-{os.getpid()}')
        try:
            if os.path.exists(ready):
                os.remove(ready)
            proc = uvtool.launch_app(self.base, ready)
        except OSError as e:
            messagebox.showerror(f'{APP} launcher', f'The app could not be started:\n{e}', parent=self.root)
            return
        self._show_starting(proc, ready)

    STARTING_TIMEOUT = 120   # seconds; after that the launcher closes anyway

    def _show_starting(self, proc, ready):
        """Keeps the launcher on screen as a start-up screen until the app window is visible:
        starting Python, the web view and the app takes a few seconds."""
        c = self.c
        self.busy = True
        for b in (self.btn_launch, self.btn_check, self.btn_repair, self.btn_update):
            b.configure(state='disabled')
        self.btn_launch.configure(text='Starting TGetter…')
        self._set_pill('●  Starting…', c['accent'], c['info_soft'])
        self.pbar.configure(mode='indeterminate')
        self.pbar.pack(fill='x', pady=(0, 10), before=self.btns)
        self.pbar.start(12)
        self._fit_to_content()
        self._log('Starting the app…')
        started = time.monotonic()

        def check():
            if os.path.exists(ready):
                try:
                    os.remove(ready)
                except OSError:
                    pass
                self.root.destroy()
                return
            code = proc.poll()
            if code is not None:
                self.busy = False
                self.pbar.stop()
                self.pbar.pack_forget()
                self._fit_to_content()
                self.btn_launch.configure(text='▷   Launch application')
                self._refresh_buttons()
                self.btn_check.configure(state='normal')
                self.btn_repair.configure(state='normal')
                self._log(f'The app closed before its window opened (exit code {code}).')
                messagebox.showerror(
                    f'{APP} launcher', f'The app closed before its window opened (exit code {code}).\n\n'
                    'Press "Check again" or "Repair", or start it once from a terminal to see the error:\n'
                    '  .venv\\Scripts\\python tgetter_app.py', parent=self.root)
                return
            if time.monotonic() - started > self.STARTING_TIMEOUT:
                self.root.destroy()
                return
            self.root.after(200, check)
        self.root.after(200, check)

    def close(self):
        if self.busy and not messagebox.askyesno(
                f'{APP} launcher', 'Work is still in progress. Close anyway?', default='no', parent=self.root):
            return
        self.root.destroy()

    def open_backups(self):
        BackupsDialog(self)


def main(base):
    root = tk.Tk()
    Launcher(root, base)
    root.mainloop()
