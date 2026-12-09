"""Sessions and the signed-in account: create, unlock, protect, change, delete; connecting, signing in, closing."""

import os
import platform
import re

from telethon import TelegramClient
from telethon.errors import (PasswordHashInvalidError, PhoneCodeExpiredError, PhoneCodeInvalidError,
                             PhoneNumberInvalidError, SessionPasswordNeededError)
from telethon.sessions import StringSession

from tgetter import __version__
from tgetter.engine import make_safe_name
from tgetter.paths import APP_NAME, LEGACY_CONFIG_KEYS, save_config, SESSIONS_DIR
from tgetter.sessions import (list_sessions, MIN_PASSWORD_LEN, NotSignedIn, read_plain_session, SESSION_EXT,
                              session_info, SESSION_NAME_RE, SessionKeys, unlock_session, write_session,
                              WrongPassword)
from tgetter.text import fmt_ts
from tgetter.webapp.common import display_name, LoginCancelled, photo_url, Problem


class SessionsMixin:
    """Session files and the Telegram connection. Mixed into Controller."""

    def sessions(self):
        try:
            found = list_sessions()
        except OSError as e:
            self.log(f'Cannot read the sessions folder: {e}')
            found = []
        open_path = self.current['info']['path'] if self.current else None
        out = []
        for s in found:
            if s.get('damaged'):
                status = 'damaged'
            elif not s['encrypted']:
                status = 'unprotected'
            elif s['path'] == open_path:
                status = 'active' if self.conn == 'connected' else 'connecting'
            else:
                status = 'locked'
            out.append({'name': s['name'], 'path': s['path'], 'encrypted': bool(s['encrypted']),
                        'status': status, 'created': fmt_ts(s.get('created')),
                        'used': fmt_ts(s.get('last_used'))})
        return out

    def _taken(self, exclude_path=None):
        return {s['name'].lower() for s in list_sessions() if s['encrypted'] and s['path'] != exclude_path}

    def _validate_form(self, form, *, name=False, api=False, password=False, taken=()):
        """Checks a session form from the page. Returns the clean values or raises Problem."""
        out = {}
        if name:
            value = str(form.get('name', '')).strip()
            if not SESSION_NAME_RE.fullmatch(value):
                raise Problem('Session name: 1–40 letters, digits, spaces, dots, dashes or underscores.')
            if value.lower() in taken:
                raise Problem(f'A session named «{value}» already exists.')
            out['name'] = value
        if api:
            api_id = str(form.get('api_id', '')).strip()
            api_hash = str(form.get('api_hash', '')).strip()
            if not api_id.isdigit():
                raise Problem('API ID must be a number.')
            if not re.fullmatch(r'[0-9a-fA-F]{32}', api_hash):
                raise Problem('API hash must be 32 hexadecimal characters.')
            out['api_id'], out['api_hash'] = int(api_id), api_hash.lower()
        if password:
            pw = str(form.get('password', ''))
            if len(pw) < MIN_PASSWORD_LEN:
                raise Problem(f'The password must be at least {MIN_PASSWORD_LEN} characters long.')
            if pw != str(form.get('password2', '')):
                raise Problem('The passwords do not match.')
            out['password'] = pw
        return out

    def _forget_legacy_config(self):
        if any(k in self.cfg for k in LEGACY_CONFIG_KEYS):
            for k in LEGACY_CONFIG_KEYS:
                self.cfg.pop(k, None)
            save_config(self.cfg)
            self.log('Removed API keys left in plain config.json by an older version.')

    def legacy_api(self):
        return {'api_id': str(self.cfg.get('api_id', '') or ''), 'api_hash': str(self.cfg.get('api_hash', '') or '')}

    def suggest_name(self):
        taken = {s['name'].lower() for s in list_sessions()}
        if 'main' not in taken:
            return 'main'
        n = 2
        while f'account {n}' in taken:
            n += 1
        return f'account {n}'

    def create_session(self, form):
        self._check_idle()
        r = self._validate_form(form, name=True, api=True, password=True, taken=self._taken())
        keys = SessionKeys.derive(r['password'])
        payload = {'api_id': r['api_id'], 'api_hash': r['api_hash'], 'phone': self.cfg.get('phone', ''),
                   'account': '', 'session': ''}
        path = os.path.join(SESSIONS_DIR, r['name'] + SESSION_EXT)
        try:
            write_session(path, keys, payload)
        except OSError as e:
            raise Problem(f'Cannot save the session: {e}')
        self._forget_legacy_config()
        info = session_info(path)
        self.log(f'Session «{r["name"]}» created.')
        self._open(info, keys, payload, info['created'])
        return {'ok': True}

    def check_plain(self, path):
        """For importing or protecting an unencrypted .session file: is it usable, and what name to suggest."""
        path = os.path.normpath(str(path))
        try:
            read_plain_session(path)
        except NotSignedIn:
            raise Problem(f'«{os.path.basename(path)}» is not signed in to any account, so there is nothing to use.')
        except Exception as e:
            raise Problem(f'Cannot read «{path}»: {e!r}')
        base = os.path.splitext(os.path.basename(path))[0]
        name = make_safe_name(base, 'imported')[:40]
        if not SESSION_NAME_RE.fullmatch(name):
            name = 'imported'
        taken, unique, n = self._taken(), name, 2
        while unique.lower() in taken:
            unique = f'{name} {n}'
            n += 1
        inside = os.path.dirname(path) == os.path.normpath(SESSIONS_DIR)
        return {'path': path, 'name': unique, 'deleteDefault': inside, **self.legacy_api()}

    def protect_session(self, path, form):
        """Encrypts an unencrypted session file with a password and opens it."""
        self._check_idle()
        path = os.path.normpath(str(path))
        r = self._validate_form(form, name=True, api=True, password=True, taken=self._taken())
        try:
            session_string = read_plain_session(path)
        except NotSignedIn:
            raise Problem(f'«{os.path.basename(path)}» is not signed in to any account.')
        except Exception as e:
            raise Problem(f'Cannot read «{path}»: {e!r}')
        keys = SessionKeys.derive(r['password'])
        payload = {'api_id': r['api_id'], 'api_hash': r['api_hash'], 'phone': '', 'account': '',
                   'session': session_string}
        new_path = os.path.join(SESSIONS_DIR, r['name'] + SESSION_EXT)
        try:
            write_session(new_path, keys, payload)
        except OSError as e:
            raise Problem(f'Cannot save the encrypted session: {e}')
        self.log(f'Session «{r["name"]}» encrypted and saved.')
        if form.get('delete_original'):
            for p in (path, path + '-journal'):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError as e:
                    self.log(f'Could not delete the unencrypted file {p}: {e}')
            self.log(f'Deleted the unencrypted original: {path}')
        self._forget_legacy_config()
        info = session_info(new_path)
        self._open(info, keys, payload, info['created'])
        return {'ok': True}

    def _find(self, path):
        path = os.path.normpath(str(path))
        for s in list_sessions():
            if os.path.normpath(s['path']) == path:
                return s
        raise Problem('That session file no longer exists.')

    def _unlock(self, s, password):
        if s.get('damaged'):
            raise Problem(f'The session file is damaged and cannot be read: {s["path"]}')
        if not s['encrypted']:
            raise Problem('This session is not encrypted yet; set a password for it first.')
        try:
            return unlock_session(s['path'], str(password or ''))
        except WrongPassword:
            raise Problem('Wrong password.')
        except (OSError, ValueError, KeyError) as e:
            raise Problem(f'Cannot read the session file: {e}')

    def open_session(self, path, password):
        self._check_idle()
        s = self._find(path)
        if self.current and os.path.normpath(self.current['info']['path']) == os.path.normpath(s['path']) \
                and self.conn == 'connected':
            return {'ok': True, 'already': True}
        keys, payload, created = self._unlock(s, password)
        self._open(s, keys, payload, created)
        return {'ok': True}

    def change_api_keys(self, path, password, form):
        self._check_idle()
        s = self._find(path)
        keys, payload, created = self._unlock(s, password)
        r = self._validate_form(form, api=True)
        is_open = self.current and os.path.normpath(self.current['info']['path']) == os.path.normpath(s['path'])
        if is_open:
            payload = self.current['payload']
        payload['api_id'], payload['api_hash'] = r['api_id'], r['api_hash']
        try:
            write_session(s['path'], keys, payload, created)
        except OSError as e:
            raise Problem(f'Cannot save the session: {e}')
        self.log(f'API keys of session «{s["name"]}» changed.')
        self._bump_sessions()
        return {'ok': True, 'note': 'The new keys are used the next time this session is opened.' if is_open else ''}

    def change_password(self, path, password, form):
        self._check_idle()
        s = self._find(path)
        _, payload, created = self._unlock(s, password)
        r = self._validate_form(form, password=True)
        keys = SessionKeys.derive(r['password'])
        is_open = self.current and os.path.normpath(self.current['info']['path']) == os.path.normpath(s['path'])
        if is_open:
            payload = self.current['payload']
        try:
            write_session(s['path'], keys, payload, created)
        except OSError as e:
            raise Problem(f'Cannot save the session: {e}')
        if is_open:
            self.current['keys'] = keys
        self.log(f'Password of session «{s["name"]}» changed.')
        self._bump_sessions()
        return {'ok': True}

    def delete_session(self, path):
        self._check_idle()
        s = self._find(path)
        if self.current and os.path.normpath(self.current['info']['path']) == os.path.normpath(s['path']):
            raise Problem('This session is open. Close it first, or use "Log out and delete".')
        try:
            os.remove(s['path'])
            if os.path.exists(s['path'] + '-journal'):
                os.remove(s['path'] + '-journal')
        except OSError as e:
            raise Problem(f'Cannot delete: {e}')
        self.log(f'Session «{s["name"]}» deleted.')
        self._bump_sessions()
        return {'ok': True}

    def _bump_sessions(self):
        with self.lock:
            self.sessions_rev += 1

    def _save_current_session(self):
        """Encrypts the open session (with its fresh login data) back to disk. Safe from any thread."""
        with self.session_lock:
            cur = self.current
            if not cur:
                return
            client = cur.get('client')
            if client is not None and isinstance(getattr(client, 'session', None), StringSession):
                string = client.session.save()
                if string:
                    cur['payload']['session'] = string
            cur['payload'].pop('selected_chats', None)
            try:
                write_session(cur['info']['path'], cur['keys'], cur['payload'], cur['created'])
            except OSError as e:
                self.log(f'Could not save the session: {e}')

    def make_client(self, payload):
        """The Telegram client for a session (tests replace this)."""
        return TelegramClient(StringSession(payload.get('session') or ''), int(payload['api_id']),
                              payload['api_hash'], device_model=f'{APP_NAME} ({platform.system()})',
                              app_version=__version__)

    def _open(self, info, keys, payload, created):
        if self.current:
            self._save_current_session()
        with self.lock:
            self.current = {'info': info, 'keys': keys, 'payload': payload, 'created': created}
            self.conn = 'connecting'
            self.conn_stage = 'Connecting to Telegram…'
            self.me = None
            self.dialogs, self.selected, self.scan_cache = [], set(), None
            self.chats_rev += 1
            self.sessions_rev += 1
        self._forget_photos()
        self.submit(self.a_connect(self.current), on_ok=self._on_connected, on_err=self._on_connect_error)

    async def a_connect(self, cur):
        payload = cur['payload']
        if self.client is not None:
            await self.client.disconnect()
            self.client = None
        self.conn_stage = 'Connecting to Telegram…'
        client = self.make_client(payload)
        await client.connect()
        self.client = client
        cur['client'] = client
        self.conn_stage = 'Checking the login…'
        if not await client.is_user_authorized():
            self.conn_stage = 'Signing in to Telegram…'
            payload['phone'] = await self.a_login(client, payload.get('phone') or '')
        self.conn_stage = 'Loading your profile…'
        me = await client.get_me()
        try:
            self.account_photo = photo_url(await client.download_profile_photo('me', file=bytes, download_big=False))
        except Exception as e:       # a missing photo must never stop the sign-in
            self.account_photo = ''
            self.log(f'Could not load the profile photo: {e!r}')
        return me

    async def a_login(self, client, phone):
        error = ''
        while True:
            phone = await self.ask_page({'kind': 'phone', 'value': phone, 'error': error})
            if not phone:
                raise LoginCancelled()
            phone = str(phone).replace(' ', '')
            try:
                sent = await client.send_code_request(phone)
                break
            except PhoneNumberInvalidError:
                error = 'Telegram does not accept this phone number.'
        self.log(f'Login code sent to {phone}.')

        error = ''
        while True:
            code = await self.ask_page({'kind': 'code', 'phone': phone, 'error': error})
            if not code:
                raise LoginCancelled()
            try:
                await client.sign_in(phone=phone, code=str(code).strip(), phone_code_hash=sent.phone_code_hash)
                return phone
            except PhoneCodeInvalidError:
                error = 'Wrong code, try again.'
            except PhoneCodeExpiredError:
                sent = await client.send_code_request(phone)
                error = 'The code expired. A new code has been sent.'
            except SessionPasswordNeededError:
                break

        error = ''
        while True:
            pw = await self.ask_page({'kind': 'password2fa', 'error': error})
            if not pw:
                raise LoginCancelled()
            try:
                await client.sign_in(password=str(pw))
                return phone
            except PasswordHashInvalidError:
                error = 'Wrong password, try again.'

    def _on_connected(self, me):
        cur = self.current
        if cur is None:
            return
        name = display_name(me)
        username = getattr(me, 'username', None)
        cur['payload']['account'] = name + (f' (@{username})' if username else '')
        self._save_current_session()   # before reporting "connected", so the file is already up to date
        with self.lock:
            self.me = me
            self.conn = 'connected'
            self.sessions_rev += 1
        self.log(f'Session «{cur["info"]["name"]}» opened, signed in as {cur["payload"]["account"]}')
        self.toast(f'Signed in as {name}', 'ok')
        self.refresh_chats()

    def _on_connect_error(self, exc):
        name = self.current['info']['name'] if self.current else ''
        with self.lock:
            self.current = None
            self.conn = 'none'
            self.sessions_rev += 1

        async def a_drop():
            if self.client is not None:
                await self.client.disconnect()
                self.client = None
        self.submit(a_drop())
        if isinstance(exc, LoginCancelled):
            self.log(f'Sign-in to «{name}» cancelled.')
            return
        self.log(f'Sign-in to «{name}» failed: {exc!r}')
        self.toast(f'Sign-in failed: {exc}. If the API keys are wrong, use "Change API keys".', 'error')

    def account(self):
        with self.lock:
            if not self.current:
                return {'state': 'none'}
            me = self.me
            out = {'state': self.conn, 'stage': self.conn_stage if self.conn == 'connecting' else '',
                   'session': self.current['info']['name'],
                   'path': self.current['info']['path']}
            if me is not None:
                out.update({'name': display_name(me), 'username': getattr(me, 'username', None) or '',
                            'phone': getattr(me, 'phone', None) or self.current['payload'].get('phone', ''),
                            'id': getattr(me, 'id', 0), 'photo': self.account_photo})
            return out

    def _closed(self, message):
        with self.lock:
            self.current = None
            self.conn = 'none'
            self.me = None
            self.dialogs, self.selected, self.scan_cache = [], set(), None
            self.chats_rev += 1
            self.sessions_rev += 1
        self._forget_photos()
        self.log(message)
        self.toast(message)

    def close_session(self):
        self._check_idle()
        if not self.current:
            return {'ok': True}
        self._save_current_session()
        name = self.current['info']['name']

        async def a_close():
            if self.client is not None:
                await self.client.disconnect()
                self.client = None
        self.submit(a_close(), on_ok=lambda _: self._closed(f'Session «{name}» closed.'))
        return {'ok': True}

    def logout(self):
        self._check_idle()
        if not self.current:
            return {'ok': True}
        name, path = self.current['info']['name'], self.current['info']['path']

        async def a_logout():
            if self.client:
                await self.client.log_out()
                self.client = None

        def done(_):
            try:
                os.remove(path)
            except OSError as e:
                self.log(f'Could not delete {path}: {e}')
            self._closed(f'Logged out; session «{name}» deleted.')
        self.submit(a_logout(), on_ok=done)
        return {'ok': True}
