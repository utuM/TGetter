"""The styled window's controller (tgetter/webapp/), driven directly without a window.

Covers: sessions (create, wrong password, change keys and password, protect a plain .session,
delete), sign-in through page prompts (phone, code, 2FA), chats, downloads with the "file already
exists" question, the remembered file list, Finish current & stop, Cancel, the page's poll, and
closing. A fake Telegram client is used, so no network is needed. Run: python tests/test_webapp.py"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import check, isolated_app, summary  # noqa: E402

isolated_app()

from telethon.crypto import AuthKey  # noqa: E402
from telethon.errors import SessionPasswordNeededError  # noqa: E402
from telethon.sessions import SQLiteSession  # noqa: E402
from telethon.tl.types import MessageMediaPhoto, Photo, PhotoSize  # noqa: E402

from tgetter import downloader, paths, sessions, webapp  # noqa: E402

_sleep = asyncio.sleep


async def fast_sleep(s, *a, **k):     # retry back-off without waiting
    return await _sleep(min(s, 0.01))
asyncio.sleep = fast_sleep
downloader.MAX_ATTEMPTS = 2


class Msg:
    def __init__(self, i):
        self.id = i
        self.media = MessageMediaPhoto(photo=Photo(id=i, access_hash=1, file_reference=b'', date=None,
                                                   sizes=[PhotoSize('y', 1, 1, 100_000)], dc_id=1))
        self.date = datetime.now(timezone.utc)


class ChatPhoto:            # stand-ins for Telethon's photo types (only the type name is checked)
    pass


class ChatPhotoEmpty:
    pass


class Entity:
    def __init__(self, i, photo):
        self.id, self.photo = i, photo


class Dialog:
    def __init__(self, i, name, kind, photo=None):
        self.id, self.name, self.entity = i, name, Entity(i, photo)
        self.is_user, self.is_group = kind == 'user', kind == 'group'


class Me:
    first_name, last_name, username, id, phone = 'Alex', None, 'alex', 42, '12025550123'


class FakeClient:
    session = None

    def __init__(self, n=6, delay=0.3, authorized=False, twofa=False):
        self.msgs = [Msg(i) for i in range(n, 0, -1)]
        self.delay = delay
        self.authorized, self.twofa = authorized, twofa
        self.logged_out = self.disconnected = False
        self.codes = []

    async def connect(self): pass
    async def is_user_authorized(self): return self.authorized
    async def send_code_request(self, phone):
        class Sent:
            phone_code_hash = 'h'
        return Sent()
    async def sign_in(self, phone=None, code=None, phone_code_hash=None, password=None):
        if password is not None:
            if password != 'cloud-pass':
                from telethon.errors import PasswordHashInvalidError
                raise PasswordHashInvalidError(None)
            self.authorized = True
            return
        self.codes.append(code)
        if self.twofa:
            raise SessionPasswordNeededError(None)
        self.authorized = True
    async def get_me(self): return Me()
    async def iter_dialogs(self):
        for d in (Dialog(1, 'Design Archive', 'channel', ChatPhoto()), Dialog(2, 'Weekend plans', 'group', ChatPhotoEmpty()),
                  Dialog(42, 'Alex', 'user', ChatPhoto())):
            yield d
    async def download_profile_photo(self, entity, file=None, download_big=True):
        self.photo_calls = getattr(self, 'photo_calls', []) + [getattr(entity, 'id', entity)]
        assert file is bytes and not download_big    # small photos, in memory only
        return bytes([0xFF, 0xD8]) + b' photo of ' + str(getattr(entity, 'id', entity)).encode()
    async def iter_messages(self, entity):
        if getattr(entity, 'id', None) == 42:      # this chat has no media at all
            return
        for m in self.msgs:
            await _sleep(0.001)
            yield m
    async def download_media(self, media, path, progress_callback=None):
        total = 100_000
        for k in range(1, 5):
            await _sleep(self.delay / 4)
            progress_callback(k * total // 4, total)
        with open(path, 'wb') as f:
            f.write(b'x' * 10)
        return path
    async def disconnect(self): self.disconnected = True
    async def log_out(self): self.logged_out = True


def wait(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def prompt(c, kind, timeout=10):
    """The prompt of this kind the page would show, once it appears."""
    found = []
    wait(lambda: found.extend(p for p in c.poll()['prompts'] if p['kind'] == kind) or found, timeout)
    return found[0] if found else None


out = tempfile.mkdtemp(prefix='tgcg_web_')
cfg = dict(paths.DEFAULT_CONFIG, out_dir=out, subfolder_per_chat=False, existing='skip')
c = webapp.Controller(cfg=cfg)
client = FakeClient(twofa=True)
c.make_client = lambda payload: client
api = webapp.Api(c)

# ---------- start-up data ----------
info = api.init()
check('init: options, kinds, version', info['options']['out_dir'] == out and 'photo' in info['kinds'] and info['version'])

# ---------- creating a session: validation, then sign-in through prompts ----------
form = {'name': 'main', 'api_id': '123', 'api_hash': 'a' * 32, 'password': 'short', 'password2': 'short'}
check('create: short password refused', 'at least' in api.create_session(form).get('error', ''))
check('create: bad API hash refused', 'hexadecimal' in api.create_session({**form, 'api_hash': 'xyz', 'password': 'longenough1', 'password2': 'longenough1'}).get('error', ''))
check('create: passwords must match', 'do not match' in api.create_session({**form, 'password': 'longenough1', 'password2': 'other12345'}).get('error', ''))
r = api.create_session({**form, 'password': 'longenough1', 'password2': 'longenough1'})
check('create: accepted', r == {'ok': True}, r)
check('account is connecting', c.account()['state'] == 'connecting')
wait(lambda: c.account().get('stage') == 'Signing in to Telegram…')
poll = c.poll()
check('the page is told what signing in is doing', poll['account']['stage'] == 'Signing in to Telegram…'
      and poll['activity'] == {'text': 'Signing in to Telegram…', 'strong': True}, (poll['account'], poll['activity']))

p = prompt(c, 'phone')
check('sign-in asks for the phone number', p is not None)
api.answer(p['id'], '+1 202 555 0123')
p = prompt(c, 'code')
check('then for the login code', p is not None and p['phone'] == '+12025550123', p)
api.answer(p['id'], '12345')
p = prompt(c, 'password2fa')
check('then for the 2FA password', p is not None)
api.answer(p['id'], 'wrong')
wait(lambda: any(x['kind'] == 'password2fa' and x.get('error') for x in c.poll()['prompts']))
p = prompt(c, 'password2fa')
check('a wrong 2FA password is asked again with an error', p is not None and 'Wrong' in p['error'], p)
api.answer(p['id'], 'cloud-pass')
check('signed in', wait(lambda: c.account()['state'] == 'connected'), c.account())
a = c.account()
check('account shows the name and session', a['name'] == 'Alex' and a['session'] == 'main' and a['username'] == 'alex')
check('session list: active', [s['status'] for s in api.sessions()] == ['active'], api.sessions())
check('chats read after sign-in', wait(lambda: len(c.chats()['chats']) == 3), c.chats())
check('the profile photo is loaded at sign-in', a.get('photo', '').startswith('data:image/jpeg;base64,'))
check('chat photos load in the background', wait(lambda: len(api.photos(0)['photos']) == 2))
ph = api.photos(0)
check('only chats that have a photo are downloaded; none is written to disk',
      sorted(ph['photos']) == [1, 42] and sorted(map(str, client.photo_calls)) == ['1', '42', 'me']
      and not any(n.endswith(('.jpg', '.jpeg')) for n in os.listdir(paths.CONFIG_DIR)), (ph['photos'].keys(), client.photo_calls))
check('photos are sent to the page only once', api.photos(ph['rev'])['photos'] == {})
check('poll reports the photo revision', c.poll()['photosRev'] == ph['rev'])
check('nothing is loading any more: no activity shown', c.poll()['activity'] is None and c.account()['stage'] == '')
saved = sessions.unlock_session(os.path.join(paths.SESSIONS_DIR, 'main.tgs'), 'longenough1')[1]
check('the session file is saved encrypted with the account', saved['account'].startswith('Alex') and saved['phone'] == '+12025550123')

# ---------- download options ----------
opts = api.save_options({'parallel': '99', 'parts': 0, 'kinds': ['photo', 'bogus'], 'existing': 'nonsense'})
check('options are validated', opts['parallel'] == 16 and opts['parts'] == 1 and opts['kinds'] == ['photo'] and opts['existing'] == 'skip', opts)
api.save_options({'parallel': 2, 'parts': 4})

# ---------- a download ----------
check('start: needs chats', 'Select at least one chat' in api.start_download([], {}).get('error', ''))
check('start: needs media types', 'media type' in api.start_download([1], {'kinds': []}).get('error', ''))
r = api.start_download([1], {'kinds': ['photo'], 'existing': 'skip'})
check('start: accepted', r == {'ok': True}, r)
poll = c.poll()
check('poll: a run is reported', poll['run']['running'] and poll['run']['title'] == 'Design Archive', poll['run'])
check('a second start is refused while running', 'already running' in api.start_download([1], {}).get('error', ''))
check('download finishes', wait(lambda: not c.is_downloading(), 30))
poll = c.poll()
run = poll['run']
check('all 6 files downloaded', run['phase'] == 'done' and run['ok'] == 6 and run['files'] == 6, run)
check('finished files reported to the page', len(poll['finished']) == 6 and all(f['ok'] for f in poll['finished']))
since = {'run': run['id'], 'fin': poll['finSeq'], 'log': poll['logSeq'], 'toast': poll['toastSeq']}
again = c.poll(since)
check('poll sends only news', again['finished'] == [] and again['log'] == [] and again['toasts'] == [])

# ---------- "file already exists": ask, and "do the same for all" ----------
r = api.start_download([1], {'kinds': ['photo'], 'existing': 'ask'})
p = prompt(c, 'exists')
check('existing file: the page is asked', p is not None and p['path'].endswith('.jpg'), p)
api.answer(p['id'], {'redownload': False, 'all': True})
check('download ends', wait(lambda: not c.is_downloading(), 30))
run = c.poll()['run']
check('"skip all" skipped every existing file, asked once', run['skipped'] == 6 and run['files'] == 0, run)

# ---------- the file list ("Choose files…") ----------
token = c.poll()['pickerToken']
r = api.choose_files([1, 2], {'kinds': ['photo'], 'existing': 'skip'})
check('file list: scan started', r == {'ok': True, 'ready': False}, r)
check('file list ready', wait(lambda: c.poll()['pickerToken'] > token, 30))
data = api.picker_items()
# Two chats: each gets its own subfolder, so none of these files are on disk yet.
check('file list: 12 files, all new and ticked', len(data['items']) == 12
      and len(data['checked']) == 12 and not any(row[6] for row in data['items']), data['checked'])
api.picker_done([], 'close')
token = c.poll()['pickerToken']
r = api.choose_files([1, 2], {'kinds': ['photo']})
check('reopening uses the remembered list (no new scan)', r == {'ok': True, 'ready': True} and c.poll()['pickerToken'] == token + 1, r)
check('the ticks were kept', api.picker_items()['checked'] == [])
first = [row[0] for row in api.picker_items()['items'] if not row[6]][:2]
check('downloading the ticked files', api.picker_done(first, 'download') == {'ok': True})
check('download ends', wait(lambda: not c.is_downloading(), 30))
check('exactly the 2 ticked files', c.poll()['run']['ok'] == 2, c.poll()['run'])

# ---------- a chat without media: remembered, and not scanned again in vain ----------
token = c.poll()['pickerToken']
r = api.choose_files([42], {'kinds': ['photo']})
check('scan of a chat without media starts', r == {'ok': True, 'ready': False}, r)
wait(lambda: not c.is_downloading(), 15)
poll = c.poll()
check('no file list is opened for it', poll['pickerToken'] == token)
check('the page is told: no photos in that chat', poll['noMedia'] == {42: ['photo']}, poll['noMedia'])
check('the person is told which chat', any('No photos were found in Alex' in t['text'] for t in poll['toasts']), poll['toasts'])
r = api.choose_files([42], {'kinds': ['photo']})
check('a second "Choose files" for it is refused with the reason', 'No photos were found' in r.get('error', ''), r)
r = api.start_download([42], {'kinds': ['photo']})
check('"Start download" for it is refused too', 'No photos were found' in r.get('error', ''), r)
r = api.choose_files([42], {'kinds': ['photo', 'video']})
check('other media types may be scanned', r.get('ok'), r)
wait(lambda: not c.is_downloading(), 15)
api.refresh_chats()
check('reading the chat list again forgets it', wait(lambda: c.poll()['noMedia'] == {} and not c.chats_loading), c.poll()['noMedia'])
api.save_options({'kinds': ['photo']})

# ---------- Finish current & stop, then Cancel ----------
for name in os.listdir(out):
    path = os.path.join(out, name)
    shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
client.delay = 1.5
api.save_options({'parallel': 1})
api.start_download([1], {'kinds': ['photo']})
check('download running', wait(lambda: c.poll()['run']['active'], 15))
api.stop_after_current()
run = c.poll()['run']
check('after "Finish current & stop": stopping, Cancel locked for a while', run['stopping'] and not run['canCancel'] and run['cancelIn'] > 20, run)
check('stops after the current file', wait(lambda: not c.is_downloading(), 30))
run = c.poll()['run']
check('one file finished, the rest not started', run['phase'] == 'stopped' and run['ok'] == 1 and run['notStarted'] == 5, run)
api.start_download([1], {'kinds': ['photo']})
check('download running again', wait(lambda: c.poll()['run']['active'], 15))
check('Cancel is available', c.poll()['run']['canCancel'])
api.cancel_download()
check('cancelled', wait(lambda: not c.is_downloading(), 10) and c.poll()['run']['phase'] == 'cancelled')
client.delay = 0.05
api.save_options({'parallel': 2})

# ---------- session management while one is open ----------
spath = os.path.join(paths.SESSIONS_DIR, 'main.tgs')
check('wrong password refused', 'Wrong password' in api.change_password(spath, 'nope', {'password': 'newpassword1', 'password2': 'newpassword1'}).get('error', ''))
check('change password', api.change_password(spath, 'longenough1', {'password': 'newpassword1', 'password2': 'newpassword1'}) == {'ok': True})
check('new password works', sessions.unlock_session(spath, 'newpassword1')[1]['api_id'] == 123)
r = api.change_api_keys(spath, 'newpassword1', {'api_id': '456', 'api_hash': 'b' * 32})
check('change API keys (open session: used next time)', r.get('ok') and 'next time' in r.get('note', ''), r)
check('the open session cannot be deleted', 'open' in api.delete_session(spath).get('error', ''))

# ---------- close, open with password, protect a plain .session ----------
api.close_session()
check('session closed', wait(lambda: c.account()['state'] == 'none') and client.disconnected)
check('session list: locked', [s['status'] for s in api.sessions()] == ['locked'])
check('open with a wrong password', 'Wrong password' in api.open_session(spath, 'bad').get('error', ''))
client.authorized = True
check('open with the right password', api.open_session(spath, 'newpassword1') == {'ok': True})
check('connected without a login code (already authorized)', wait(lambda: c.account()['state'] == 'connected'))
api.close_session()
wait(lambda: c.account()['state'] == 'none')

plain = os.path.join(tempfile.mkdtemp(), 'old.session')
s = SQLiteSession(plain)
s.set_dc(2, '149.154.167.51', 443)
s.auth_key = AuthKey(os.urandom(256))
s.save()
s.close()
info = api.check_plain(plain)
check('plain session: a name is suggested, original kept by default', info['name'] == 'old' and not info['deleteDefault'], info)
r = api.protect_session(plain, {'name': 'main', 'api_id': '1', 'api_hash': 'c' * 32, 'password': 'protected1', 'password2': 'protected1'})
check('plain session: name already taken', 'already exists' in r.get('error', ''), r)
r = api.protect_session(plain, {'name': 'old', 'api_id': '1', 'api_hash': 'c' * 32, 'password': 'protected1',
                                 'password2': 'protected1', 'delete_original': True})
check('plain session encrypted and opened', r == {'ok': True}, r)
check('the unencrypted original was deleted', not os.path.exists(plain))
check('connected with it', wait(lambda: c.account()['state'] == 'connected'))
api.close_session()
wait(lambda: c.account()['state'] == 'none')
check('delete a closed session', api.delete_session(os.path.join(paths.SESSIONS_DIR, 'old.tgs')) == {'ok': True}
      and [s['name'] for s in api.sessions()] == ['main'])

# ---------- closing the app: log out and delete ----------
api.open_session(spath, 'newpassword1')
wait(lambda: c.account()['state'] == 'connected')
c.shutdown('delete_logout')
check('closing with "delete and log out"', client.logged_out and not os.path.exists(spath))

shutil.rmtree(out, ignore_errors=True)
sys.exit(summary())
