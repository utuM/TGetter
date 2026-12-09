"""Encrypted session store.

A Telethon session holds the account's authorization key: whoever has it can use
the account without a code or password. So sessions are never written to disk in
plain form. Telethon works with an in-memory StringSession, and on disk the session
string (together with API keys, phone and selected chats) is stored encrypted:
  key  = scrypt(password, random salt)  -> 32-byte AES key + 32-byte HMAC key
  data = AES-256-CTR(json payload), random nonce
  mac  = HMAC-SHA256(header + nonce + data)  (detects a wrong password or tampering)"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time

import pyaes
from telethon.sessions import SQLiteSession, StringSession

from tgetter.paths import SESSIONS_DIR


SESSION_EXT = '.tgs'
PLAIN_SESSION_EXT = '.session'
# The file format's ID. It is part of the authenticated header, so it keeps the app's
# former name (TG-CGDown): changing it would make every existing session unreadable.
SESSION_FORMAT = 'tg-cgdown-session'
KDF_PARAMS = {'n': 2 ** 15, 'r': 8, 'p': 1}
MIN_PASSWORD_LEN = 8
SESSION_NAME_RE = re.compile(r'[\w][\w .-]{0,39}')


class WrongPassword(Exception):
    pass



class NotSignedIn(Exception):
    pass



def _b64e(data):
    return base64.b64encode(data).decode('ascii')



def _b64d(text):
    return base64.b64decode(text.encode('ascii'))



class SessionKeys:
    """Keys derived from the password. The password itself is not kept."""

    def __init__(self, salt, kdf, enc_key, mac_key):
        self.salt, self.kdf, self.enc_key, self.mac_key = salt, kdf, enc_key, mac_key

    @classmethod
    def derive(cls, password, salt=None, kdf=None):
        salt = salt or secrets.token_bytes(16)
        kdf = dict(kdf or KDF_PARAMS)
        key = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=kdf['n'], r=kdf['r'], p=kdf['p'],
                             maxmem=256 * 1024 * 1024, dklen=64)
        return cls(salt, kdf, key[:32], key[32:])

    def header(self):
        # Authenticated together with the ciphertext, so the KDF settings cannot be swapped.
        return json.dumps({'format': SESSION_FORMAT, 'version': 1, 'kdf': 'scrypt',
                           'salt': _b64e(self.salt), **self.kdf}, sort_keys=True).encode()



def encrypt_payload(payload, keys):
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    nonce = secrets.token_bytes(16)
    aes = pyaes.AESModeOfOperationCTR(keys.enc_key, counter=pyaes.Counter(int.from_bytes(nonce, 'big')))
    ciphertext = aes.encrypt(data)
    mac = hmac.new(keys.mac_key, keys.header() + nonce + ciphertext, hashlib.sha256).digest()
    return {'nonce': _b64e(nonce), 'data': _b64e(ciphertext), 'mac': _b64e(mac)}



def decrypt_payload(blob, keys):
    nonce, ciphertext, mac = _b64d(blob['nonce']), _b64d(blob['data']), _b64d(blob['mac'])
    expected = hmac.new(keys.mac_key, keys.header() + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected):
        raise WrongPassword()
    aes = pyaes.AESModeOfOperationCTR(keys.enc_key, counter=pyaes.Counter(int.from_bytes(nonce, 'big')))
    return json.loads(aes.decrypt(ciphertext).decode('utf-8'))



def _read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)



def write_session(path, keys, payload, created=None):
    doc = {
        'format': SESSION_FORMAT,
        'version': 1,
        'kdf': {'name': 'scrypt', 'salt': _b64e(keys.salt), **keys.kdf},
        # Only timestamps are stored in plain form; everything else is encrypted.
        'created': created or time.time(),
        'last_used': time.time(),
        'cipher': encrypt_payload(payload, keys),
    }
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)



def unlock_session(path, password):
    """Returns (keys, payload, created). Raises WrongPassword."""
    doc = _read_json(path)
    if doc.get('format') != SESSION_FORMAT:
        raise ValueError('Not a TGetter session file.')
    kdf = doc['kdf']
    keys = SessionKeys.derive(password, _b64d(kdf['salt']), {k: kdf[k] for k in ('n', 'r', 'p')})
    return keys, decrypt_payload(doc['cipher'], keys), doc.get('created')



def session_info(path):
    encrypted = path.endswith(SESSION_EXT)
    name = os.path.basename(path)[:-len(SESSION_EXT if encrypted else PLAIN_SESSION_EXT)]
    info = {'name': name, 'path': path, 'encrypted': encrypted, 'created': None, 'last_used': None}
    if encrypted:
        try:
            doc = _read_json(path)
            info['created'], info['last_used'] = doc.get('created'), doc.get('last_used')
        except (OSError, ValueError):
            info['damaged'] = True
    else:
        try:
            info['last_used'] = os.path.getmtime(path)
        except OSError:
            pass
    return info



def list_sessions():
    result = []
    for fname in os.listdir(SESSIONS_DIR):
        if fname.endswith(SESSION_EXT) or fname.endswith(PLAIN_SESSION_EXT):
            result.append(session_info(os.path.join(SESSIONS_DIR, fname)))
    result.sort(key=lambda s: s['last_used'] or 0, reverse=True)
    return result



def read_plain_session(path):
    """Reads an unencrypted Telethon *.session (SQLite) file and returns it as a session string."""
    session = SQLiteSession(path)
    try:
        string = StringSession.save(session) if session.auth_key is not None else ''
        if not string:
            raise NotSignedIn()
        return string
    finally:
        session.close()
