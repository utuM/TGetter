"""Makes the app icon (tgetter/web/tgetter.ico, tgetter.png) and the in-window logos
(logo-dark.png, logo-light.png) from the design artwork.

Standard library only: the design PNG is decoded here, the logo is cut out on a rounded square,
scaled down with area averaging (premultiplied alpha, so edges stay clean) and written as PNG
images inside an ICO file. Run it again after the artwork changes:
    python tools/make_icons.py
"""

import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'design', 'Lavender shapes with sage square icon.png')
OUT = os.path.join(ROOT, 'tgetter', 'web')
SOURCE_LIGHT = os.path.join(ROOT, 'design', 'Minimal lavender and sage icon.png')
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
LOGO_SIZE = 128
WORK = 512            # the tile is prepared at this size, then scaled down
CORNER = 0.23         # corner radius of the rounded tile, as a part of its size


def read_png(path):
    """Returns (width, height, rows of RGB bytes) for an 8-bit RGB/RGBA, non-interlaced PNG."""
    with open(path, 'rb') as f:
        data = f.read()
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    pos, idat, info = 8, [], None
    while pos < len(data):
        length, kind = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b'IHDR':
            info = struct.unpack('>IIBBBBB', body)
        elif kind == b'IDAT':
            idat.append(body)
        pos += 12 + length
    width, height, depth, ctype, _, _, interlace = info
    assert depth == 8 and ctype in (2, 6) and not interlace, 'unsupported PNG'
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(b''.join(idat))
    stride = width * bpp
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(height):
        ftype = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        if ftype == 1:
            for x in range(bpp, stride):
                line[x] = (line[x] + line[x - bpp]) & 255
        elif ftype == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif ftype == 3:
            for x in range(stride):
                left = line[x - bpp] if x >= bpp else 0
                line[x] = (line[x] + ((left + prev[x]) >> 1)) & 255
        elif ftype == 4:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if bpp == 4:
            line = bytearray(v for k, v in enumerate(line) if k % 4 != 3)
        rows.append(line)
        prev = line if bpp == 3 else bytearray(stride)
    return width, height, rows


def crop_box(width, height, rows):
    """A square around the artwork (pixels that differ clearly from the background)."""
    bg = rows[2][6:9]
    xs, ys = [], []
    for y in range(0, height, 2):
        row = rows[y]
        for x in range(0, width, 2):
            p = row[x * 3:x * 3 + 3]
            if abs(p[0] - bg[0]) + abs(p[1] - bg[1]) + abs(p[2] - bg[2]) > 60:
                xs.append(x)
                ys.append(y)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    side = int(max(x1 - x0, y1 - y0) * 1.42)        # breathing room around the logo
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    return cx - side // 2, cy - side // 2, side


def tile(width, height, rows):
    """The logo on its background, WORK x WORK, as premultiplied RGBA floats with rounded corners."""
    x0, y0, side = crop_box(width, height, rows)
    bg = rows[2][6:9]
    step = side / WORK
    radius = CORNER * WORK
    out = []
    for ty in range(WORK):
        line = []
        for tx in range(WORK):
            # average the source pixels under this tile pixel (box filter)
            sx0, sy0 = x0 + tx * step, y0 + ty * step
            r = g = b = n = 0
            for yy in range(int(sy0), int(sy0 + step)):
                if 0 <= yy < height:
                    row = rows[yy]
                    for xx in range(int(sx0), int(sx0 + step)):
                        if 0 <= xx < width:
                            r += row[xx * 3]
                            g += row[xx * 3 + 1]
                            b += row[xx * 3 + 2]
                            n += 1
            if n:
                r, g, b = r / n, g / n, b / n
            else:
                r, g, b = bg
            # rounded-square mask, anti-aliased by distance to the edge
            px, py = tx + 0.5, ty + 0.5
            qx = abs(px - WORK / 2) - (WORK / 2 - radius)
            qy = abs(py - WORK / 2) - (WORK / 2 - radius)
            dist = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radius
            a = min(1.0, max(0.0, 0.5 - dist))
            line.append((r * a, g * a, b * a, a))
        out.append(line)
    return out


def scale(img, size):
    """Area-average downscale of a square premultiplied image."""
    src = len(img)
    f = src / size
    result = []
    for oy in range(size):
        ya, yb = oy * f, (oy + 1) * f
        line = []
        for ox in range(size):
            xa, xb = ox * f, (ox + 1) * f
            acc = [0.0, 0.0, 0.0, 0.0]
            total = 0.0
            for yy in range(int(ya), min(src, math.ceil(yb))):
                wy = min(yb, yy + 1) - max(ya, yy)
                row = img[yy]
                for xx in range(int(xa), min(src, math.ceil(xb))):
                    w = wy * (min(xb, xx + 1) - max(xa, xx))
                    p = row[xx]
                    acc[0] += p[0] * w
                    acc[1] += p[1] * w
                    acc[2] += p[2] * w
                    acc[3] += p[3] * w
                    total += w
            r, g, b, a = (v / total for v in acc)
            if a > 0:
                line.append((round(r / a), round(g / a), round(b / a), round(a * 255)))
            else:
                line.append((0, 0, 0, 0))
        result.append(line)
    return result


def png_bytes(img):
    size = len(img)
    raw = b''.join(b'\x00' + bytes(v for p in row for v in p) for row in img)

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xFFFFFFFF)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def main():
    width, height, rows = read_png(SOURCE)
    big = tile(width, height, rows)
    images = {size: png_bytes(scale(big, size)) for size in SIZES}
    with open(os.path.join(OUT, 'tgetter.png'), 'wb') as f:
        f.write(images[256])
    header = struct.pack('<HHH', 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    entries, blobs = b'', b''
    for size in SIZES:
        blob = images[size]
        entries += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(blob), offset + len(blobs))
        blobs += blob
    with open(os.path.join(OUT, 'tgetter.ico'), 'wb') as f:
        f.write(header + entries + blobs)
    print(f'Wrote tgetter.ico ({", ".join(map(str, SIZES))} px) and tgetter.png (256 px) to {OUT}')

    # The logo shown inside the windows (title bar, launcher): the dark artwork for the dark
    # theme, the light artwork for the light theme.
    with open(os.path.join(OUT, 'logo-dark.png'), 'wb') as f:
        f.write(png_bytes(scale(big, LOGO_SIZE)))
    w2, h2, rows2 = read_png(SOURCE_LIGHT)
    with open(os.path.join(OUT, 'logo-light.png'), 'wb') as f:
        f.write(png_bytes(scale(tile(w2, h2, rows2), LOGO_SIZE)))
    print(f'Wrote logo-dark.png and logo-light.png ({LOGO_SIZE} px) to {OUT}')


if __name__ == '__main__':
    main()
