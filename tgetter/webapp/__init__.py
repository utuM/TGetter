"""The app window: an HTML/CSS front end (tgetter/web) in the system web view, via pywebview.

Controller holds all state and does the work (sessions, sign-in, chats, scans, downloads); it has
no window, so tests drive it directly. Api is what the page's JavaScript calls
(window.pywebview.api.*); pywebview runs each call in its own thread, so Controller guards its
state with a lock. Telegram runs in an asyncio loop in a background thread, and the download engine
is DownloaderMixin (tgetter/downloader.py).

The page asks for news with poll() a few times a second. When Python needs an answer from the
person (login code, 2FA password, "file already exists"), it adds a prompt to the next poll and
waits until the page answers it with answer().

The modules:
  controller.py  Controller: shared plumbing (log, toasts, prompts, asyncio loop), options, poll, closing
  accounts.py    SessionsMixin: session files, unlocking, signing in, the account, closing a session
  chats.py       ChatsMixin: the chat list and the chat photos
  runs.py        RunsMixin: scans, downloads, "Choose files…", stop and cancel
  api.py         Api: the calls the page makes
  chrome.py      Windows window chrome: dragging, resizing, maximizing, window size
  window.py      run(): opens the window and wires its events
  common.py      constants and small helpers shared by the others

Without pywebview, or without a web view on the system, run() returns False and tgetter_app.py
says what is missing.
"""

from tgetter.webapp.api import Api
from tgetter.webapp.controller import Controller
from tgetter.webapp.window import run

__all__ = ['Api', 'Controller', 'run']
