"""Encrypted session store and media helpers. Run: python tests/test_sessions.py"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import check, isolated_app, summary  # noqa: E402

root = isolated_app()

from tgetter import paths, sessions, engine  # noqa: E402
from telethon.crypto import AuthKey  # noqa: E402
from telethon.sessions import SQLiteSession, StringSession  # noqa: E402
from telethon.tl.types import (  # noqa: E402
    Document, DocumentAttributeAudio, DocumentAttributeFilename, DocumentAttributeVideo,
    MessageMediaDocument, MessageMediaPhoto, Photo, PhotoSize, PhotoSizeProgressive,
)

check('portable data folder is next to the app', paths.CONFIG_DIR == os.path.join(root, 'data'), paths.CONFIG_DIR)

# --- encryption ---
keys = sessions.SessionKeys.derive('correct horse')
path = os.path.join(paths.SESSIONS_DIR, 'alpha.tgs')
payload = {'api_id': 1, 'api_hash': 'a' * 32, 'session': 'SECRET-SESSION', 'phone': '+15550001234', 'selected_chats': [5]}
sessions.write_session(path, keys, payload)
raw = open(path, encoding='utf-8').read()
check('nothing secret stored in plain text', not any(x in raw for x in ('SECRET-SESSION', 'a' * 32, '+15550001234')))
_, decrypted, _ = sessions.unlock_session(path, 'correct horse')
check('decrypt returns the same payload', decrypted == payload)
try:
    sessions.unlock_session(path, 'wrong')
    check('wrong password rejected', False)
except sessions.WrongPassword:
    check('wrong password rejected', True)
doc = json.loads(raw)
data = bytearray(sessions._b64d(doc['cipher']['data']))
data[0] ^= 1
doc['cipher']['data'] = sessions._b64e(bytes(data))
with open(path + '.bad', 'w') as f:
    json.dump(doc, f)
try:
    sessions.unlock_session(path + '.bad', 'correct horse')
    check('tampered file detected', False)
except sessions.WrongPassword:
    check('tampered file detected', True)
os.remove(path + '.bad')

# --- plain .session files ---
plain = os.path.join(paths.SESSIONS_DIR, 'old.session')
s = SQLiteSession(plain)
s.set_dc(2, '149.154.167.51', 443)
s.auth_key = AuthKey(os.urandom(256))
s.save()
key = s.auth_key.key
s.close()
check('plain session converts to a session string',
      StringSession(sessions.read_plain_session(plain)).auth_key.key == key)
empty = os.path.join(paths.SESSIONS_DIR, 'empty.session')
SQLiteSession(empty).close()
try:
    sessions.read_plain_session(empty)
    check('plain session without a login is refused', False)
except sessions.NotSignedIn:
    check('plain session without a login is refused', True)
os.remove(empty)
listed = {(x['name'], x['encrypted']) for x in sessions.list_sessions()}
check('session list shows encrypted and plain files', listed == {('alpha', True), ('old', False)}, listed)

# --- media helpers ---
def doc_media(attrs, mime, size=100):
    return MessageMediaDocument(document=Document(id=1, access_hash=1, file_reference=b'', date=None,
                                                  mime_type=mime, size=size, dc_id=1, attributes=attrs))


video = doc_media([DocumentAttributeVideo(duration=1, w=1, h=1)], 'video/mp4', 50_000_000)
voice = doc_media([DocumentAttributeAudio(duration=1, voice=True)], 'audio/ogg')
song = doc_media([DocumentAttributeFilename('My: song.mp3')], 'audio/mpeg')
photo = MessageMediaPhoto(photo=Photo(id=1, access_hash=1, file_reference=b'', date=None, dc_id=1,
                                      sizes=[PhotoSize('m', 1, 1, 1000), PhotoSizeProgressive('y', 1, 1, [10, 5000])]))
check('media types classified', [engine.classify(m) for m in (video, voice, song, photo)]
      == ['video', 'audio', 'audio', 'photo'])
check('largest photo size used', engine.media_size(photo) == 5000)
check('file names: message id + extension', engine.build_filename(42, None, video, 'id') == '42.mp4'
      and engine.build_filename(42, 1, photo, 'id') == '42_1.jpg')
check('original names are made safe', engine.build_filename(42, None, song, 'original') == '42_My_ song.mp3')

sys.exit(summary())
