# TGetter

A desktop app that downloads photos, videos, audio and, if you choose, other files from Telegram chats, groups and channels. It also downloads paid media that the account has already bought.

## Install and run

| OS | Start |
|---|---|
| Windows | `run.bat` |
| Linux | `./run.sh` |

The first start installs everything into the app folder, with no admin rights and nothing installed system-wide:

1. **uv** (a fixed version, checked against its SHA-256) goes into `.tools/uv`.
2. uv installs **Python 3.13** into `.tools/python` and exactly the package versions locked in `uv.lock` (Telethon, pyaes for the encrypted session files, cryptg for fast downloads, and pywebview for the app window; uv checks each download against the hashes in the lock file) into `.venv`.

`install.bat`, `install.ps1` and `install.sh` do only this installation step; run them again to repair an installation. On Windows, `install.bat` runs `install.ps1`, the installer itself (which can also be run from PowerShell); on Linux, use `install.sh`.

## The launcher

`run.bat` / `run.sh` open a small launcher window before the app. It shows five checks:

| Check | What it means |
|---|---|
| **Python** | The Python and uv versions in use |
| **Packages** | The packages match `uv.lock` exactly; **Repair** reinstalls them |
| **App files** | Every file matches the signed file list (see Integrity check); a failure blocks the start |
| **Signature** | The file list is signed with the publisher's key: an unmodified release |
| **Updates** | Whether GitHub has a newer release |

- **Launch application** starts the app; the launcher stays open as a start-up screen ("Starting TGetter…") until the app window is on screen. Tick *Start the app automatically when every check passes* to skip the window when all is well (it still stops when an update is available or a check fails).
- **⬇ Install update** downloads the new release and checks it completely before changing anything: the signature must match this copy's key, and every file must be in the signed list with the right hash. Then it backs up the current version, including your settings and encrypted sessions, and replaces the app files. If anything fails while replacing, the backup is put back automatically. Finally, the packages are brought up to the new `uv.lock`, and the launcher restarts.
- **Backups…** lists the backups (the newest 5 are kept, in `backups/`). **Restore…** puts a version back, with or without the settings and sessions saved with it; the current state is backed up first. **Install a release zip…** installs a downloaded release by hand, with the same checks.

Updates never touch `data/` (settings, sessions), `.venv`, `.tools` or `backups/`.

### Setting up updates (for the publisher)

1. Put your GitHub repository in `update.json`: `{"github_repo": "owner/name"}`. It must be public (the launcher doesn't use a GitHub account).
2. Create your signing key once:
   ```
   .venv\Scripts\python tools\release.py keygen
   ```
   The private key is saved encrypted with a password in `~/.tgetter/release-signing-key.json`, **outside** the app folder. Back it up: without it, installed copies can't be updated automatically any more. Only the public key goes into the app (`release-key.pub`).
3. For each release:
   ```
   .venv\Scripts\python tools\release.py release --version 1.1.0
   ```
   This sets the version, regenerates and signs the file list, and builds `dist/TGetter-1.1.0.zip` (checked the same way the launcher will check it). Create a GitHub release with the tag `v1.1.0` and attach that zip.

`tools/release.py verify <zip>` checks any release zip.

## The window

The app window is an HTML/CSS front end (`tgetter/web`) shown in the system web view through
pywebview: Edge WebView2 on Windows (built into Windows 11 and current Windows 10), WebKitGTK on Linux.
The design follows the boards in `design/`: lavender and sage, in dark and light.

- **Title bar:** on Windows the window has no system frame; the title bar with the tabs and the account menu is
  part of the page. Windows still moves the window itself: drag the title bar, double-click it to maximize, and
  snap it to screen edges or use Snap Layouts. The edges resize the window, and maximizing keeps the taskbar visible.
  On Linux the normal window frame stays.
- **Theme:** **Auto** (follows the system), **Light** or **Dark**, in the account menu at the top right.
- **No web view?** The app needs one. If pywebview or the web view is missing, it says so and doesn't start: on
  Windows install the Microsoft Edge WebView2 Runtime, on Linux WebKitGTK (for example `gir1.2-webkit2-4.1`), and
  press **Repair** in the launcher if pywebview itself is missing.

## Using it

1. **Account**: your account at the top, your saved sessions below. **Chats** opens once a session is signed in. Each session is one Telegram account with its own
   API ID and API hash (from https://my.telegram.org/apps) and its own password.
   - **Add account** creates a session and signs in: phone number, login code and, if the account has one, the 2FA
     password are asked in the window.
   - **Open session** asks for the session's password. **Disconnect** closes the open session.
   - **⋯** on a session: change its API keys or password, or delete it.
   - **Import session** reads a Telethon `.session` file; like any unencrypted session it is used only after you set a
     password for it (**Protect…**).
   - The account menu at the top right (the name with the green dot) also closes the session or logs out and deletes it.
2. **Chats**: tick the chats to download from (click, Space, or Shift+click for a range); search by name or ID and
   filter by type. **Download options** on the right: destination folder, separate folder per chat, media types,
   and under **Advanced options** what to do when a file already exists (skip, ask, or replace), how many files to
   download at once, how many chunks per big file, and the file names. Then either:
   - **Start download** downloads everything that matches, or
   - **Choose files…** scans the chats first and lists every file, grouped by chat. Each group can be collapsed and
     has its own tick box. Search, the type filter, "hide files already on disk" and sorting (name, type, size, date)
     apply to all groups at once. Tick what you want, then **Download selected**. Closing the list without
     downloading returns to the chat list.
   - The scan is remembered for 30 minutes. If you close the list without downloading, reopening it shows the same
     list with your ticks (**Rescan** refreshes it), and **Start download** uses it too. Files already on disk are
     re-checked each time. The list is forgotten when you change the chats, media types, folder or file naming, or
     switch sessions.
3. **Downloads** (available once a download or a scan has started): overall progress, files done, speed, time left, each file downloading now, and the **Completed**
   list (double-click a file to open its folder). **Finish current & stop** lets the files that are downloading now
   finish and starts no new ones; **Cancel** is then unavailable for 30 seconds. **Cancel** stops everything at once.
   While a download runs, the options and the session actions are locked.

The **Activity log** at the bottom of every page shows what happened. When you close the app during a download, it
first asks "Ready to close?". If a session is open, the last question is whether to keep the session file or delete
it, optionally also logging out of Telegram.

## Session security

A Telegram session contains the account's login key, so anyone who has the file can use the account. Because of that, sessions are never written to disk unencrypted:

- **Encryption:** each session is a `.tgs` file. It is encrypted with a key derived from your password (scrypt), using AES-256-CTR, and protected by HMAC-SHA256, which catches a wrong password or a changed file. The API keys and phone number are stored inside the encrypted part. The chat selection isn't saved: every session starts with no chats selected. Only the created and last-used times are stored as plain text.
- **While a session is open:** Telethon uses an in-memory `StringSession`, so the decrypted login key is never written to disk.
- **Unencrypted `.session` files** (Telethon's own format, for example from older versions or other Telethon scripts) are used only after you set a password for them. If you refuse, the file is left untouched and is not used.
- **Forgotten password:** it can't be recovered. Delete the session and sign in again with a login code.

## Where data is stored (portable mode)

Settings and encrypted sessions are kept in a `data` folder next to `tgetter_app.py`, so you can move or copy the whole app folder, for example to a USB stick. Don't share that folder with anyone, even though the sessions inside are encrypted.

If the app folder isn't writable (for example, in Program Files), the app uses a per-user folder that isn't synced instead: `%LOCALAPPDATA%\TGetter` on Windows, `~/.local/share/TGetter` on Linux, or `~/Library/Application Support/TGetter` on macOS.

Data from older versions in `%APPDATA%\TGetter` (or `~/.config/TGetter`) is moved over automatically on first start. Files are never overwritten.

## Project layout

| Path | What it holds |
|---|---|
| `run.bat`, `run.sh`, `install.*` | Start the launcher; install uv, Python and the packages |
| `pyproject.toml`, `uv.lock`, `.python-version` | The packages and their exact locked versions and hashes; the Python version |
| `tg_launcher.py`, `tglauncher/` | The launcher: checks, updates (`github.py`, `release.py`), backups, signatures (`ed25519.py`, `integrity.py`), uv (`uvtool.py`), window (`ui.py`, with its parts `style.py`, `checks.py`, `updates.py`, `backups_dialog.py`, `common.py`, and `roundimg.py` for the drawn controls) |
| `tgetter_app.py` | Starts the app: checks file integrity and the packages, then opens the window |
| `tgetter.sha256`, `.sig` | SHA-256 of every app file, and the publisher's signature of that list. The `.sig` file appears only after `tools/release.py sign` (which `release` also runs) and is not in a fresh checkout |
| `release-key.pub`, `update.json` | The publisher's public key; the GitHub repository updates come from. `release-key.pub` appears only after `tools/release.py keygen` and is not in a fresh checkout |
| `tools/release.py`, `tools/update_manifest.py` | Signing and building releases; regenerating the file list |
| `tgetter/paths.py` | The data folder (portable mode, with fallback) and `config.json` |
| `tgetter/deps.py` | Dependency check and pip install |
| `tgetter/sessions.py` | Encrypted session files (scrypt, AES-256-CTR, HMAC-SHA256) |
| `tgetter/engine.py` | Media types, file names, chunked download, progress counters |
| `tgetter/downloader.py` | Scanning chats and downloading files |
| `tgetter/webapp/` | The window's controller (`controller.py`, with `accounts.py`, `chats.py`, `runs.py`), the API the page calls (`api.py`), window handling on Windows (`chrome.py`) and opening the window (`window.py`) |
| `tgetter/web/` | The page: `index.html`, `app.css`, the scripts in `js/` (one per page part: `core`, `shell`, `account`, `chats`, `downloads`, `dialogs`, `picker`, `closing`, `demo`, `main`), the icons (`tgetter.ico`, `tgetter.png`) and logos (`logo-dark.png`, `logo-light.png`) |
| `tgetter/native.py` | Plain system message boxes for problems before the window opens (missing packages, no web view) |
| `tgetter/text.py` | Formatting of sizes and times |
| `tools/make_icons.py` | Makes the app icon from the artwork in `design/` |

## Integrity check

Before loading any app code, `tgetter_app.py` (and the launcher) check every file of the app against the SHA-256 hashes in `tgetter.sha256`: the code, the launcher, the start and install scripts, `pyproject.toml` and `uv.lock`, the tools and the tests. The app refuses to start, and lists the problem, if:

- a listed file is missing or modified,
- an extra file that Python could import (`.py`, `.pyc`, `.pyd`, `.so`, …) appears in `tgetter/` or `tglauncher/`,
- the hash list itself is missing or empty.

Line endings don't count as changes, so converting between LF and CRLF is fine. Cached bytecode (`__pycache__`) isn't covered by the hashes, so the launcher never loads or writes it; modules are always compiled from the checked source.

**After you change the code**, update the list:

```
.venv\Scripts\python tools\update_manifest.py
```

It shows which files were added, changed or removed, so you can confirm that only your own changes are included. It also removes the old signature, so the launcher shows the copy as **not signed** until you sign a release (`tools/release.py`).

**What it protects against:** an incomplete copy, a damaged file, an accidental edit, or a module planted into the package. The **signature** (Ed25519, with the private key kept outside the app folder) adds one more guarantee: an update is installed only if it was signed with your key, so a hacked GitHub account or a changed download can't push code to installed copies. Someone who can already edit the app folder on a PC can still change the launcher itself; nothing inside the folder can prevent that.

## Tests

```
.venv\Scripts\python tests\test_integrity.py
.venv\Scripts\python tests\test_sessions.py
.venv\Scripts\python tests\test_launcher.py
.venv\Scripts\python tests\test_webapp.py
.venv\Scripts\python tests\test_lint.py
```

### Checking the source files (`test_lint.py`)

`test_lint.py` reads every source file of the project and lists mistakes (errors, which fail the run) and likely
problems or style (warnings). It changes nothing. `--strict` makes warnings fail the run too, `--errors` lists errors
only, and `--no-browser` skips the browser step. The checks are in `tests/lint/`:

| File | What it checks |
|---|---|
| `python_check.py` | Python: syntax and compiler warnings (such as invalid escapes), undefined names, unused imports, functions defined twice, bare `except:`, `== None`, mutable default arguments, f-strings without placeholders, line length (120; 180 in tests) |
| `web_check.py` | The page: HTML structure (unclosed or mismatched tags, duplicate ids), CSS syntax, and the links between them: ids the scripts look up, icons, CSS variables and classes, files, `api.*()` calls that must exist in `Api` (and in the demo API), Python's calls into `window.app`, names declared twice across the page scripts |
| `browser_check.py` | Loads the page on its demo data in a headless Edge or Chrome: script errors, files that fail to load, and CSS declarations the browser rejects |
| `docs_check.py` | Markdown: unclosed code blocks, links and anchors, file paths in code that do not exist, table rows, heading levels |
| `scripts_check.py` | `.sh` (LF endings, `bash -n`), `.ps1` (PowerShell's own parser), `.bat` (CRLF endings, `goto`/`call` labels, parentheses), JSON and TOML |

All files also get the common checks: trailing spaces, tabs, mixed line endings, a newline at the end. A
warning can be silenced on purpose with `# noqa` (Python) or `// lint-ignore` (scripts, CSS) on that line. The browser
step needs Edge or Chrome and is skipped with a note without one; run it from PowerShell or cmd, as some sandboxed
shells stop the browser.

The tests copy the app into a temporary folder first, so your own `data` folder, sessions and signing key are never touched. `test_webapp.py` (the window's controller: sign-in through the page's prompts, chats, downloads, the "file exists" question, the file list, stop and cancel, sessions, photos) uses a fake Telegram client, and `test_launcher.py` fake GitHub and uv answers, so no network is needed. `test_launcher.py` covers the Ed25519 test vectors from RFC 8032, signing, tampered and incomplete release archives, updating, rollback after a failed update, backups and restore, and the launcher window.

**Previewing the page in a browser:** `.venv\Scripts\python -m http.server 8766 --directory tgetter\web`, then open
http://localhost:8766. Without pywebview the page runs on demo data (the demo password is `password`), so the design
can be checked without signing in.

