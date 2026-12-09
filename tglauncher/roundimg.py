"""Rounded button images for the launcher's Tk window. Standard library only.

ttk cannot round corners, but it can draw a button from an image that it stretches like a
9-slice sprite. The images are drawn here (anti-aliased) and given to Tk as PNG data. Each is
blended onto the window background, so Tk can copy it quickly; and its middle is large, so a
button is drawn from few pieces.
"""

import base64
import math
import struct
import zlib


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _png(width, height, rows):
    raw = b''.join(b'\x00' + row for row in rows)

    def chunk(kind, data):
        body = kind + data
        return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xFFFFFFFF)
    return base64.b64encode(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')).decode('ascii')


def _clamp(v):
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def _sdf(px, py, w, h, r):
    qx = abs(px - w / 2) - (w / 2 - r)
    qy = abs(py - h / 2) - (h / 2 - r)
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def rounded_box(w, h, radius, fill, matte, border=None, bw=1.0):
    """Base64 PNG of a w x h rounded rectangle with an optional border, on the matte colour."""
    bw = bw if border else 0.0
    small = 2 * math.ceil(radius + bw) + 5
    sw, sh = min(w, small), min(h, small)
    m, f = _rgb(matte), _rgb(fill)
    b = _rgb(border) if border else None
    rows = []
    for y in range(sh):
        row = []
        for x in range(sw):
            d = _sdf(x + 0.5, y + 0.5, sw, sh, radius)
            outer = _clamp(0.5 - d)
            inner = _clamp(0.5 - d - bw) if b else outer
            r, g, bl = m
            r, g, bl = (f[0] * inner + r * (1 - inner), f[1] * inner + g * (1 - inner), f[2] * inner + bl * (1 - inner))
            if b:
                k = outer - inner
                r, g, bl = b[0] * k + r * (1 - k), b[1] * k + g * (1 - k), b[2] * k + bl * (1 - k)
            row.append(bytes((round(r), round(g), round(bl))))
        rows.append(row)
    cx, cy = sw // 2, sh // 2
    wide = [b''.join(row[:cx]) + row[cx] * (w - sw + 1) + b''.join(row[cx + 1:]) for row in rows]
    return _png(w, h, wide[:cy] + [wide[cy]] * (h - sh + 1) + wide[cy + 1:])


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = _clamp(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _line_cover(px, py, points, width):
    """How much of the pixel at (px, py) a polyline of the given stroke width covers (round caps)."""
    d = min(_seg_dist(px, py, *points[i], *points[i + 1]) for i in range(len(points) - 1))
    return _clamp(width / 2 + 0.5 - d)


def _mix(a, b, k):
    return tuple(a[i] * k + b[i] * (1 - k) for i in range(3))


# Shapes in a unit square, drawn as strokes: the tick and the chevrons.
TICK = ((0.25, 0.53), (0.43, 0.70), (0.76, 0.33))
CHEVRONS = {'right': ((0.38, 0.22), (0.64, 0.5), (0.38, 0.78)),
            'left': ((0.62, 0.22), (0.36, 0.5), (0.62, 0.78)),
            'down': ((0.22, 0.38), (0.5, 0.64), (0.78, 0.38))}


def checkbox(size, radius, fill, matte, border=None, mark=None, bw=1.0, gap=0):
    """Base64 PNG of a rounded check box (size x size), ticked when mark (a colour) is given.
    gap adds matte to the right, the space between the box and its text."""
    m, f = _rgb(matte), _rgb(fill)
    b = _rgb(border) if border else None
    k = _rgb(mark) if mark else None
    pts = [(x * size, y * size) for x, y in TICK]
    stroke = max(1.6, size * 0.13)
    rows = []
    for y in range(size):
        row = []
        for x in range(size + gap):
            px, py = x + 0.5, y + 0.5
            c = m
            if x < size:
                d = _sdf(px, py, size, size, radius)
                outer = _clamp(0.5 - d)
                inner = _clamp(0.5 - d - bw) if b else outer
                c = _mix(f, m, inner)
                if b:
                    c = _mix(b, c, outer - inner)
                if k:
                    c = _mix(k, c, _line_cover(px, py, pts, stroke) * inner)
            row.append(bytes(round(v) for v in c))
        rows.append(b''.join(row))
    return _png(size + gap, size, rows)


def chevron(size, direction, color, matte, stroke=None):
    """Base64 PNG of a thin chevron (an arrow head) pointing right, left or down."""
    m, c = _rgb(matte), _rgb(color)
    pts = [(x * size, y * size) for x, y in CHEVRONS[direction]]
    stroke = stroke or max(1.4, size * 0.12)
    rows = []
    for y in range(size):
        rows.append(b''.join(bytes(round(v) for v in _mix(c, m, _line_cover(x + 0.5, y + 0.5, pts, stroke)))
                             for x in range(size)))
    return _png(size, size, rows)
