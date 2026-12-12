"""Generate Pigeon tray/shortcut icons: a coloured rounded badge with a white
pigeon silhouette (head, beak, body, tail, eye), written as multi-size .ico.

Pure stdlib: shapes are rasterised with supersampling coverage, packed as
BMP/DIB entries (small sizes) and PNG entries (large sizes)."""

import math
import os
import struct
import sys
import zlib

# ----------------------------------------------------------------- geometry

def _rr_inside(x, y, x0, y0, x1, y1, r):
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    dx, dy = x - cx, y - cy
    return dx * dx + dy * dy <= r * r


def _ellipse_inside(x, y, cx, cy, rx, ry, rot_deg=0.0):
    dx, dy = x - cx, y - cy
    if rot_deg:
        t = math.radians(rot_deg)
        c, s = math.cos(t), math.sin(t)
        dx, dy = c * dx + s * dy, -s * dx + c * dy
    return (dx / rx) ** 2 + (dy / ry) ** 2 <= 1.0


def _tri_inside(px, py, a, b, c):
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])

    d1 = sign((px, py), a, b)
    d2 = sign((px, py), b, c)
    d3 = sign((px, py), c, a)
    has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (has_neg and has_pos)


def _quad_inside(px, py, pts):
    a, b, c, d = pts
    return _tri_inside(px, py, a, b, c) or _tri_inside(px, py, a, c, d)


# bird shapes in a normalised 0..1 box (y grows downwards)
BODY = (0.470, 0.600, 0.255, 0.180, -8.0)
NECK1 = (0.615, 0.430, 0.140, 0.140, 0.0)
NECK2 = (0.560, 0.505, 0.165, 0.165, 0.0)
HEAD = (0.690, 0.320, 0.135, 0.135, 0.0)
BEAK = ((0.775, 0.300), (0.930, 0.335), (0.778, 0.372))
TAIL = ((0.310, 0.500), (0.055, 0.760), (0.140, 0.810), (0.345, 0.660))
EYE = (0.727, 0.294, 0.034)


def badge_cov(x, y):
    return 1.0 if _rr_inside(x, y, 0.030, 0.030, 0.970, 0.970, 0.250) else 0.0


def bird_cov(x, y):
    if _ellipse_inside(x, y, *BODY):
        return 1.0
    if _ellipse_inside(x, y, *NECK1) or _ellipse_inside(x, y, *NECK2):
        return 1.0
    if _ellipse_inside(x, y, *HEAD):
        return 1.0
    if _tri_inside(x, y, *BEAK):
        return 1.0
    if _quad_inside(x, y, TAIL):
        return 1.0
    return 0.0


def eye_cov(x, y):
    return 1.0 if _ellipse_inside(x, y, EYE[0], EYE[1], EYE[2], EYE[2]) else 0.0


# ----------------------------------------------------------------- raster

def render(size, badge_rgb, bird_rgb=(255, 255, 255)):
    ss = 8 if size <= 24 else (4 if size <= 96 else 2)
    step = 1.0 / (size * ss)
    px = bytearray(size * size * 4)
    for py in range(size):
        for pxi in range(size):
            b_acc = w_acc = e_acc = 0
            for sy in range(ss):
                y = (py + (sy + 0.5) / ss) / size
                for sx in range(ss):
                    x = (pxi + (sx + 0.5) / ss) / size
                    if badge_cov(x, y):
                        b_acc += 1
                        if bird_cov(x, y):
                            w_acc += 1
                            if eye_cov(x, y):
                                e_acc += 1
            n = ss * ss
            cov_badge = b_acc / n
            cov_bird = (w_acc / n) * cov_badge
            cov_eye = (e_acc / n) * cov_badge

            # composite: badge, then white bird, then badge-coloured eye
            col = [0.0, 0.0, 0.0]
            alpha = 0.0
            for cov, src in ((cov_badge, badge_rgb), (cov_bird, bird_rgb), (cov_eye, badge_rgb)):
                if cov <= 0:
                    continue
                new_a = cov + alpha * (1 - cov)
                for k in range(3):
                    col[k] = (src[k] * cov + col[k] * alpha * (1 - cov)) / new_a
                alpha = new_a

            i = (py * size + pxi) * 4
            px[i] = int(round(col[0]))
            px[i + 1] = int(round(col[1]))
            px[i + 2] = int(round(col[2]))
            px[i + 3] = int(round(alpha * 255))
    return bytes(px)


# ----------------------------------------------------------------- writers

def png_bytes(w, h, rgba):
    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def bmp_entry(size, rgba):
    rows = []
    for y in range(size - 1, -1, -1):
        row = bytearray()
        for x in range(size):
            i = (y * size + x) * 4
            row += bytes((rgba[i + 2], rgba[i + 1], rgba[i], rgba[i + 3]))
        rows.append(bytes(row))
    xor = b"".join(rows)
    mask = bytes(((size + 31) // 32) * 4 * size)
    header = struct.pack(
        "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(xor) + len(mask), 0, 0, 0, 0
    )
    return header + xor + mask


def write_ico(path, images):
    blobs, entries = [], []
    offset = 6 + 16 * len(images)
    for size, rgba in images:
        blob = png_bytes(size, size, rgba) if size >= 128 else bmp_entry(size, rgba)
        entries.append(
            struct.pack(
                "<BBBBHHII",
                size if size < 256 else 0,
                size if size < 256 else 0,
                0,
                0,
                1,
                32,
                len(blob),
                offset,
            )
        )
        blobs.append(blob)
        offset += len(blob)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<HHH", 0, 1, len(images)))
        for entry in entries:
            fh.write(entry)
        for blob in blobs:
            fh.write(blob)


SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
STATUS = {
    "green": (34, 160, 74),
    "yellow": (219, 154, 4),
    "grey": (128, 138, 152),
}
APP = (37, 99, 235)


def build(asset_dir, root_dir):
    made = []
    for state, rgb in STATUS.items():
        path = os.path.join(asset_dir, f"pigeon-tray-{state}.ico")
        write_ico(path, [(s, render(s, rgb)) for s in SIZES])
        made.append(path)
    app_ico = os.path.join(root_dir, "app.ico")
    write_ico(app_ico, [(s, render(s, APP)) for s in SIZES])
    made.append(app_ico)
    return made


def build_preview(path):
    """Sheet showing each status at 16/24/32/48 px, 8x scaled, on dark + light."""
    scale = 8
    sizes = (16, 24, 32, 48)
    pad = 12
    cell_w = max(sizes) * scale + pad
    rows = list(STATUS.items()) + [("app icon", APP)]
    width = cell_w * len(sizes) + pad
    height = (cell_w + 26) * len(rows) + pad
    buf = bytearray(width * height * 4)

    def put(px, py, rgb, alpha=255):
        if not (0 <= px < width and 0 <= py < height):
            return
        i = (py * width + px) * 4
        a = alpha / 255.0
        for k in range(3):
            buf[i + k] = int(round(rgb[k] * a + buf[i + k] * (1 - a)))
        buf[i + 3] = max(buf[i + 3], alpha)

    def fill(x0, y0, x1, y1, rgb):
        for py in range(y0, y1):
            for px in range(x0, x1):
                put(px, py, rgb)

    fill(0, 0, width, height // 2, (32, 34, 38))
    fill(0, height // 2, width, height, (240, 241, 244))

    for ri, (label, rgb) in enumerate(rows):
        for ci, size in enumerate(sizes):
            rgba = render(size, rgb)
            ox = pad // 2 + ci * cell_w + (cell_w - size * scale) // 2
            oy = pad + ri * (cell_w + 26) + (cell_w - size * scale) // 2
            for y in range(size):
                for x in range(size):
                    i = (y * size + x) * 4
                    a = rgba[i + 3]
                    if a == 0:
                        continue
                    for dy in range(scale):
                        for dx in range(scale):
                            put(
                                ox + x * scale + dx,
                                oy + y * scale + dy,
                                (rgba[i], rgba[i + 1], rgba[i + 2]),
                                a,
                            )
    with open(path, "wb") as fh:
        fh.write(png_bytes(width, height, bytes(buf)))
    return path


if __name__ == "__main__":
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    asset_dir = os.path.join(root_dir, "windows")
    
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "outputs")
    for p in build(asset_dir, root_dir):
        print("wrote", p, os.path.getsize(p), "bytes")
    preview = build_preview(os.path.join(out_dir, "pigeon-icon-preview.png"))
    print("wrote", preview, os.path.getsize(preview), "bytes")
