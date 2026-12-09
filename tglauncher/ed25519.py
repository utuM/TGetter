"""Ed25519 signatures (RFC 8032) in pure Python.

Used to check that a release was signed with the publisher's key. It follows the reference
implementation in RFC 8032, section 6. It is slow compared with a C library (a few tens of
milliseconds per operation) but needs nothing outside the standard library, and only a handful
of signatures are ever checked. It is not hardened against timing attacks, which matters only
for signing, and signing is done on the publisher's own PC (tools/release.py)."""

import hashlib
import os

_P = 2 ** 255 - 19
_D = -121665 * pow(121666, _P - 2, _P) % _P
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _sha512_int(data):
    return int.from_bytes(hashlib.sha512(data).digest(), 'little')


def _add(a, b):
    """Point addition in extended coordinates (X, Y, Z, T)."""
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    p = _P
    ea = (y1 - x1) * (y2 - x2) % p
    eb = (y1 + x1) * (y2 + x2) % p
    ec = t1 * 2 * _D * t2 % p
    ed = z1 * 2 * z2 % p
    e, f, g, h = eb - ea, ed - ec, ed + ec, eb + ea
    return (e * f % p, g * h % p, f * g % p, e * h % p)


def _mul(scalar, point):
    result = (0, 1, 1, 0)   # neutral element
    while scalar > 0:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _equal(a, b):
    x1, y1, z1, _ = a
    x2, y2, z2, _ = b
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(point):
    x, y, z, _ = point
    zinv = pow(z, _P - 2, _P)
    x, y = x * zinv % _P, y * zinv % _P
    return (y | ((x & 1) << 255)).to_bytes(32, 'little')


def _decompress(data):
    if len(data) != 32:
        return None
    y = int.from_bytes(data, 'little')
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _expand(secret):
    if len(secret) != 32:
        raise ValueError('An Ed25519 private key is 32 bytes.')
    h = hashlib.sha512(secret).digest()
    a = int.from_bytes(h[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def generate_private_key():
    return os.urandom(32)


def public_key(secret):
    a, _ = _expand(secret)
    return _compress(_mul(a, _G))


def sign(secret, message):
    a, prefix = _expand(secret)
    pub = _compress(_mul(a, _G))
    r = _sha512_int(prefix + message) % _Q
    big_r = _compress(_mul(r, _G))
    h = _sha512_int(big_r + pub + message) % _Q
    s = (r + h * a) % _Q
    return big_r + s.to_bytes(32, 'little')


def verify(public, message, signature):
    """True only if signature is a valid signature of message by the owner of public."""
    if len(public) != 32 or len(signature) != 64:
        return False
    point_a = _decompress(public)
    point_r = _decompress(signature[:32])
    if point_a is None or point_r is None:
        return False
    s = int.from_bytes(signature[32:], 'little')
    if s >= _Q:
        return False
    h = _sha512_int(signature[:32] + public + message) % _Q
    return _equal(_mul(s, _G), _add(point_r, _mul(h, point_a)))
