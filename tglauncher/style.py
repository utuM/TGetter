"""The launcher's look: the lavender + sage palettes of the app, the ttk styles, and the drawn
(rounded) buttons, check box, chevrons and status pill (images from roundimg.py)."""

import json
import os
import platform
import subprocess
import tkinter as tk
from tkinter import ttk

from tglauncher import roundimg


# The same lavender + sage colours as the app's window (design/ boards).
PALETTES = {
    'dark': {'bg': '#1d1925', 'surface': '#27212f', 'surface2': '#2d2637', 'hover': '#322b3d',
             'border': '#3a3245', 'fg': '#ece6f5', 'muted': '#9a90aa', 'disabled': '#6f6680',
             'accent': '#b9a0ec', 'accent_hover': '#c8b2f4', 'accent_ink': '#241c31', 'heading': '#ece6f5',
             'ok': '#9fc78a', 'ok_soft': '#2d3a2a', 'warn': '#e7c37a', 'error': '#f08a8a',
             'error_soft': '#3a2629', 'info_soft': '#342c46', 'select': '#3a3048'},
    'light': {'bg': '#f8f6f9', 'surface': '#ffffff', 'surface2': '#f3f0f6', 'hover': '#f0ebf7',
              'border': '#e4dde9', 'fg': '#2a2236', 'muted': '#6d6480', 'disabled': '#9d95ac',
              'accent': '#8a68d6', 'accent_hover': '#7a57c9', 'accent_ink': '#ffffff', 'heading': '#2a2236',
              'ok': '#5f9a4b', 'ok_soft': '#e6f1df', 'warn': '#a8761b', 'error': '#c9443e',
              'error_soft': '#f8e3e1', 'info_soft': '#ede6fa', 'select': '#ece4fa'},
}
FONT = 'Segoe UI' if platform.system() == 'Windows' else 'TkDefaultFont'


def system_dark():
    if platform.system() == 'Windows':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                return winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] == 0
        except OSError:
            return False
    try:
        out = subprocess.run(['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme'],
                             capture_output=True, text=True, timeout=2)
        return 'dark' in out.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def theme_mode(base):
    try:
        with open(os.path.join(base, 'data', 'config.json'), encoding='utf-8') as f:
            mode = json.load(f).get('theme', 'auto')
    except (OSError, ValueError, AttributeError):
        mode = 'auto'
    return mode == 'dark' or (mode not in ('dark', 'light') and system_dark())


def dark_title_bar(win, dark):
    if platform.system() != 'Windows':
        return
    try:
        import ctypes
        hwnd = int(win.wm_frame(), 16)
        value = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


class StyleMixin:
    """ttk styles and drawn images. Mixed into Launcher."""

    def _style(self):
        c = self.c
        s = ttk.Style(self.root)
        s.theme_use('clam')
        s.configure('.', background=c['bg'], foreground=c['fg'], bordercolor=c['border'], font=(FONT, 9),
                    lightcolor=c['bg'], darkcolor=c['bg'], troughcolor=c['surface2'], focuscolor=c['accent'],
                    fieldbackground=c['surface'], selectbackground=c['select'], selectforeground=c['fg'])
        s.map('.', foreground=[('disabled', c['disabled'])], background=[])
        s.configure('TFrame', background=c['bg'])
        s.configure('TLabel', background=c['bg'], foreground=c['fg'])
        s.configure('Muted.TLabel', foreground=c['muted'])
        s.configure('Title.TLabel', font=(FONT, 15, 'bold'), foreground=c['heading'])
        s.configure('Check.TLabel', font=(FONT, 9, 'bold'))
        for name, color in (('ok', c['ok']), ('warn', c['warn']), ('error', c['error']), ('off', c['muted']),
                            ('pending', c['muted']), ('info', c['accent'])):
            s.configure(f'{name}.Icon.TLabel', foreground=color, font=(FONT, 10, 'bold'))
            s.configure(f'{name}.Status.TLabel', foreground=color if name != 'pending' else c['muted'])
        s.configure('TButton', background=c['surface2'], foreground=c['fg'], bordercolor=c['border'],
                    lightcolor=c['surface2'], darkcolor=c['surface2'], padding=(12, 5), focusthickness=0)
        s.map('TButton', background=[('disabled', c['bg']), ('pressed', c['border']), ('active', c['hover'])],
              lightcolor=[('disabled', c['bg']), ('active', c['hover'])],
              darkcolor=[('disabled', c['bg']), ('active', c['hover'])])
        s.configure('Accent.TButton', background=c['accent'], foreground=c['accent_ink'], bordercolor=c['accent'],
                    lightcolor=c['accent'], darkcolor=c['accent'], font=(FONT, 10, 'bold'), padding=(14, 6))
        s.map('Accent.TButton', background=[('disabled', c['surface2']), ('active', c['accent_hover'])],
              lightcolor=[('disabled', c['surface2']), ('active', c['accent_hover'])],
              darkcolor=[('disabled', c['surface2']), ('active', c['accent_hover'])],
              bordercolor=[('disabled', c['surface2']), ('active', c['accent_hover'])],
              foreground=[('disabled', c['disabled'])])
        s.configure('Outline.TButton', background=c['bg'], foreground=c['accent'], bordercolor=c['accent'],
                    lightcolor=c['bg'], darkcolor=c['bg'], font=(FONT, 9, 'bold'), padding=(12, 4))
        s.map('Outline.TButton', background=[('active', c['info_soft'])], lightcolor=[('active', c['info_soft'])],
              darkcolor=[('active', c['info_soft'])], foreground=[('disabled', c['disabled'])])
        # Links, like the "Repair | Backups | Check again" row of the design.
        s.configure('Link.TButton', background=c['bg'], foreground=c['accent'], bordercolor=c['bg'],
                    lightcolor=c['bg'], darkcolor=c['bg'], padding=(4, 1), font=(FONT, 9, 'underline'))
        s.map('Link.TButton', background=[('active', c['bg'])], lightcolor=[('active', c['bg'])],
              darkcolor=[('active', c['bg'])], bordercolor=[('active', c['bg'])],
              foreground=[('disabled', c['disabled']), ('active', c['accent_hover'])])
        # The Diagnostics toggle: quiet text with a drawn chevron, a soft rounded background on hover.
        s.configure('Ghost.TButton', background=c['bg'], foreground=c['muted'], bordercolor=c['bg'],
                    lightcolor=c['bg'], darkcolor=c['bg'], font=(FONT, 9, 'bold'), padding=(10, 4))
        s.map('Ghost.TButton', foreground=[('active', c['heading'])])
        s.configure('TCheckbutton', background=c['bg'], foreground=c['fg'], indicatorbackground=c['surface'],
                    indicatorforeground=c['accent'], upperbordercolor=c['muted'], lowerbordercolor=c['muted'])
        s.map('TCheckbutton', background=[('active', c['bg'])], indicatorbackground=[('selected', c['surface'])])
        s.configure('TSeparator', background=c['border'])
        s.configure('Horizontal.TProgressbar', background=c['accent'], troughcolor=c['surface2'],
                    bordercolor=c['surface2'], lightcolor=c['accent'], darkcolor=c['accent'], thickness=6)
        s.configure('Treeview', background=c['surface'], fieldbackground=c['surface'], foreground=c['fg'],
                    bordercolor=c['border'], rowheight=26)
        s.map('Treeview', background=[('selected', c['select'])], foreground=[('selected', c['fg'])])
        s.configure('Treeview.Heading', background=c['surface2'], foreground=c['muted'], relief='flat',
                    bordercolor=c['surface2'], lightcolor=c['surface2'], darkcolor=c['surface2'])
        self.root.option_add('*Toplevel.background', c['bg'])
        try:
            self._round_buttons(s)
        except tk.TclError:
            pass      # square buttons still work

    def _round_buttons(self, s):
        """Rounded corners for the buttons (Tk draws them from images, see roundimg.py)."""
        c = self.c
        scale = max(1.0, self.root.winfo_fpixels('1i') / 96.0)
        r = round(7 * scale)
        w, h, n = 2 * r + 300, 2 * r + 30, 2 * r + 4

        def image(fill, border=None):
            data = roundimg.rounded_box(w, h, r, fill, c['bg'], border, 1.0 * scale)
            img = tk.PhotoImage(master=self.root, data=data)
            self._button_images.append(img)
            return img

        for style, normal, hover, pressed, disabled in (
                ('TButton', (c['surface2'], c['border']), (c['hover'], c['border']), (c['border'], None),
                 (c['bg'], c['border'])),
                ('Accent.TButton', (c['accent'], None), (c['accent_hover'], None), (c['accent_hover'], None),
                 (c['surface2'], None)),
                ('Outline.TButton', (c['bg'], c['accent']), (c['info_soft'], c['accent']),
                 (c['info_soft'], c['accent']),
                 (c['bg'], c['border'])),
                ('Ghost.TButton', (c['bg'], None), (c['surface2'], None), (c['hover'], None), (c['bg'], None))):
            element = style.replace('.', '_') + '.roundbg'
            s.element_create(element, 'image', image(*normal),
                             ('disabled', image(*disabled)), ('pressed', image(*pressed)), ('active', image(*hover)),
                             border=r + 1, padding=1, sticky='nsew', width=n, height=n)
            s.layout(style, [(element, {'sticky': 'nsew', 'children': [
                ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})]})])
            # ttk fills the widget with its background first: the window colour, so the corners show
            s.configure(style, background=c['bg'])
            s.map(style, background=[])
        # Links are text only (they would inherit the button's shape).
        plain = [('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})]
        s.layout('Link.TButton', plain)

        # The check box: a rounded box with a drawn tick, in the accent colour when ticked.
        size, gap = round(16 * scale), round(8 * scale)

        def box(fill, border, mark=None):
            img = tk.PhotoImage(master=self.root, data=roundimg.checkbox(
                size, round(4.5 * scale), fill, c['bg'], border, mark, 1.2 * scale, gap))
            self._button_images.append(img)
            return img
        s.element_create('Round.indicator', 'image', box(c['surface'], c['muted']),
                         ('selected', 'active', box(c['accent_hover'], c['accent_hover'], c['accent_ink'])),
                         ('selected', box(c['accent'], c['accent'], c['accent_ink'])),
                         ('active', box(c['surface'], c['accent'])), sticky='')
        s.layout('TCheckbutton', [('Checkbutton.padding', {'sticky': 'nsew', 'children': [
            ('Round.indicator', {'side': 'left', 'sticky': ''}),
            ('Checkbutton.label', {'side': 'left', 'sticky': 'w'})]})])
        s.configure('TCheckbutton', padding=(2, 3))
        s.map('TCheckbutton', foreground=[('active', c['heading'])])

        # A rounded card for the Diagnostics log, and a slim scroll bar with a rounded thumb.
        rc = round(8 * scale)
        card = tk.PhotoImage(master=self.root, data=roundimg.rounded_box(
            2 * rc + 40, 2 * rc + 40, rc, c['surface'], c['bg'], c['border'], 1.0 * scale))
        self._button_images.append(card)
        s.element_create('Card.bg', 'image', card, border=rc + 1, sticky='nsew')
        s.layout('Card.TFrame', [('Card.bg', {'sticky': 'nsew'})])
        tw, tr = round(6 * scale), round(3 * scale)

        def thumb(color):
            img = tk.PhotoImage(master=self.root, data=roundimg.rounded_box(tw, 2 * tr + 20, tr, color, c['surface']))
            self._button_images.append(img)
            return img
        s.element_create('Slim.thumb', 'image', thumb(c['border']), ('pressed', thumb(c['muted'])),
                         ('active', thumb(c['disabled'])), border=tr + 1, sticky='nsew', width=tw)
        s.layout('Slim.Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
            ('Slim.thumb', {'expand': 1, 'sticky': 'nsew'})]})])
        s.configure('Slim.Vertical.TScrollbar', troughcolor=c['surface'], bordercolor=c['surface'],
                    lightcolor=c['surface'], darkcolor=c['surface'], background=c['surface'])
        self._drawn = True

    def _logo(self):
        """The logo for the header: the dark or light artwork, matching the theme (Tk reads PNG
        itself). The window icon is the app icon, as in the taskbar."""
        web = os.path.join(self.base, 'tgetter', 'web')
        try:
            icon = tk.PhotoImage(master=self.root, file=os.path.join(web, 'tgetter.png'))
            self._icon_full = icon
            self.root.iconphoto(True, icon)
        except (tk.TclError, OSError):
            pass
        try:
            name = 'logo-dark.png' if self.c is PALETTES['dark'] else 'logo-light.png'
            img = tk.PhotoImage(master=self.root, file=os.path.join(web, name))
            return img.subsample(max(1, round(img.width() / 44)))
        except (tk.TclError, OSError):
            return None

    def _chevron_images(self):
        """Drawn chevrons for the Diagnostics toggle: one per direction and button state (the
        image sits on the button's background, which changes on hover)."""
        if not self._drawn:
            return None
        c = self.c
        scale = max(1.0, self.root.winfo_fpixels('1i') / 96.0)
        size = round(12 * scale)
        images = {}
        for direction in ('right', 'left'):
            for state, color, matte in (('normal', c['muted'], c['bg']), ('active', c['heading'], c['surface2']),
                                        ('pressed', c['heading'], c['hover'])):
                img = tk.PhotoImage(master=self.root, data=roundimg.chevron(size, direction, color, matte))
                self._button_images.append(img)
                images[direction, state] = img
        return images

    def _set_pill(self, text, fg, bg):
        """The status pill under the version: a rounded label in the state's colours."""
        key = (fg, bg)
        style = self._pill_styles.get(key)
        if style is None:
            style = f'Pill{len(self._pill_styles)}.TLabel'
            s = ttk.Style(self.root)
            s.configure(style, foreground=fg, background=self.c['bg'], font=(FONT, 9, 'bold'), padding=(14, 4))
            try:
                scale = max(1.0, self.root.winfo_fpixels('1i') / 96.0)
                r = round(11 * scale)
                data = roundimg.rounded_box(2 * r + 300, 2 * r + 2, r, bg, self.c['bg'])
                img = tk.PhotoImage(master=self.root, data=data)
                self._button_images.append(img)
                element = style.replace('.', '_') + '.pillbg'
                s.element_create(element, 'image', img, border=r + 1, padding=0, sticky='nsew',
                                 width=2 * r + 2, height=2 * r + 2)
                s.layout(style, [(element, {'sticky': 'nsew', 'children': [
                    ('Label.padding', {'sticky': 'nsew', 'children': [('Label.label', {'sticky': 'nsew'})]})]})])
            except (tk.TclError, AttributeError):
                s.configure(style, background=bg)     # square, but still coloured
            self._pill_styles[key] = style
        self.pill.configure(text=text, style=style)
