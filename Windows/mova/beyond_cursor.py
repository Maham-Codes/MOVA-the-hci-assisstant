"""Beyond the Cursor: the cinematic introduction for MOVA.

The experience has four scenes, all drawn on one Tk canvas:

    1. A symbolic industrial accident: a silhouette, a flash, then darkness
       and "One moment can change a lifetime."
    2. The personal story behind MOVA.
    3. Beyond the Cursor: hand landmarks assemble and become a cursor.
    4. MOVA itself: "Technology should adapt to you.", Enter MOVA and Replay.

Lighting, haze and glows are rendered once per scene with Pillow and NumPy
(both already MOVA dependencies). Movement is done with lightweight canvas
items, driven by one after() loop on the Tk main thread.

This module never opens a camera and never touches the MOVA engine,
detectors, gestures, cursor control, calibration or settings. If anything
fails, the intro falls back to a simple text screen with Enter MOVA, and
closing or skipping always hands control back to the dashboard.
"""

import math
import random
import time
import tkinter as tk
import traceback
from pathlib import Path

import customtkinter as ctk
import numpy as np
import pygame

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    HAS_PIL = True
except Exception:  # Pillow missing: the intro shows the text fallback
    HAS_PIL = False


# ---------------------------------------------------------------------------
# Palette, typography and timing
# ---------------------------------------------------------------------------

BG = '#090C0D'
CARD = '#151C1B'
TEXT = '#F7F3ED'
MUTED = '#B9B2A8'
AMBER = '#D08A5B'
TEAL = '#79C7B6'
WIDTH = 980
HEIGHT = 640

INK = '#050607'          # scene background, almost black
BAR = '#020303'          # letterbox bars
AMBER_HI = '#E8A877'
RUST = '#8A5634'
SILHOUETTE = '#040505'
FLASH = '#FFF1E0'

FONT = 'Segoe UI'
FONT_LIGHT = 'Segoe UI Light'
FONT_SEMI = 'Segoe UI Semibold'

FRAME_MS = 33            # about 30 fps while animating
IDLE_FRAME_MS = 50       # final scene, once everything has settled
BAR_H = 34
GLOW_LEVELS = 12


# ---------------------------------------------------------------------------
# Small maths and colour helpers
# ---------------------------------------------------------------------------

def ease_in_out(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def rotate_points(points, rx=0.0, ry=0.0, rz=0.0):
    result = np.asarray(points, dtype=float).copy()
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    rx_matrix = np.array(((1, 0, 0), (0, cx, -sx), (0, sx, cx)))
    ry_matrix = np.array(((cy, 0, sy), (0, 1, 0), (-sy, 0, cy)))
    rz_matrix = np.array(((cz, -sz, 0), (sz, cz, 0), (0, 0, 1)))
    return result @ rx_matrix.T @ ry_matrix.T @ rz_matrix.T


def project_points(points, center_x, center_y, scale=250.0, camera_z=5.0):
    projected = []
    for x, y, z in np.asarray(points):
        depth = max(1.2, camera_z - z)
        factor = scale / depth
        projected.append((center_x + x * factor, center_y - y * factor, depth))
    return projected


def clamp01(value):
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def seg(t, start, end):
    """Linear progress of t through [start, end], clamped to 0..1."""
    if end <= start:
        return 1.0 if t >= end else 0.0
    return clamp01((t - start) / (end - start))


def smooth(t, start, end):
    return ease_in_out(seg(t, start, end))


def ease_out(x):
    x = clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def window(t, in_start, in_end, out_start, out_end):
    """Fade in over [in_start, in_end], hold, fade out over [out_start, out_end]."""
    return smooth(t, in_start, in_end) * (1.0 - smooth(t, out_start, out_end))


def lerp(a, b, k):
    return a + (b - a) * k


_RGB_CACHE = {}


def _rgb(color):
    value = _RGB_CACHE.get(color)
    if value is None:
        h = color.lstrip('#')
        value = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        _RGB_CACHE[color] = value
    return value


def mix(color_a, color_b, k):
    """Blend two #rrggbb colours; k=0 gives color_a, k=1 gives color_b."""
    k = clamp01(k)
    ra, ga, ba = _rgb(color_a)
    rb, gb, bb = _rgb(color_b)
    return '#%02x%02x%02x' % (int(ra + (rb - ra) * k + 0.5),
                              int(ga + (gb - ga) * k + 0.5),
                              int(ba + (bb - ba) * k + 0.5))


def spaced(text):
    """Letter-spaced capitals for small labels."""
    return '   '.join(' '.join(word) for word in text.split(' '))


# ---------------------------------------------------------------------------
# Pre-rendered imagery (Pillow + NumPy)
# ---------------------------------------------------------------------------

PAN = 90                     # extra backdrop width used for the camera pan
BG_W = WIDTH + PAN
FLOOR_Y = 505
DECK_Y = 300
DECK_X0, DECK_X1 = 210, 510
VAT_CX, VAT_RIM_Y, VAT_RX, VAT_RY = 700, 352, 182, 30
LIQ_CY, LIQ_RX, LIQ_RY = 357, 162, 21
LAMP_X, LAMP_Y = 612, 92


def _gauss(h, w, cx, cy, rx, ry):
    y = np.arange(h, dtype=np.float32)[:, None]
    x = np.arange(w, dtype=np.float32)[None, :]
    return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))


def _composite(arr, layer):
    """Alpha-composite an RGBA PIL layer onto a float RGB array."""
    rgba = np.asarray(layer, dtype=np.float32)
    alpha = rgba[..., 3:4] / 255.0
    return arr * (1.0 - alpha) + rgba[..., :3] * alpha


def render_backdrop():
    """The industrial interior for scene 1, rendered once (about 0.2 s)."""
    w, h, s = BG_W, HEIGHT, 2           # geometry is drawn at 2x for antialiasing

    def sc(*values):
        return [v * s for v in values]

    # 1. Base gradient: dark wall fading up from the floor, darker floor.
    y = np.arange(h, dtype=np.float32)[:, None, None]
    top = np.array((6, 8, 9), np.float32)
    wall = np.array((18, 20, 21), np.float32)
    floor_hi = np.array((14, 15, 16), np.float32)
    floor_lo = np.array((5, 6, 7), np.float32)
    k_wall = np.clip(y / FLOOR_Y, 0, 1)
    k_floor = np.clip((y - FLOOR_Y) / (h - FLOOR_Y), 0, 1)
    column = np.where(y < FLOOR_Y, top + (wall - top) * k_wall,
                      floor_hi + (floor_lo - floor_hi) * k_floor)
    arr = np.broadcast_to(column, (h, w, 3)).astype(np.float32).copy()

    # Soft, low-frequency haze so large areas are never flat.
    rng = np.random.default_rng(7)
    small = (rng.random((12, 22)) * 255).astype(np.uint8)
    haze = np.asarray(Image.fromarray(small, 'L').resize((w, h), Image.BICUBIC),
                      dtype=np.float32) / 255.0
    arr += (haze[..., None] - 0.5) * 7.0

    # 2. Back structure: beams, girder, pipes, lamp, floor grating.
    back = Image.new('RGBA', (w * s, h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(back)
    for x in (60, 330, 880, 1010):
        d.rectangle(sc(x, 0, x + 28, FLOOR_Y), fill=(11, 13, 14, 255))
        d.line(sc(x + 28, 0, x + 28, FLOOR_Y), fill=(44, 34, 27, 255), width=s)
    for x in range(20, w, 74):
        d.line(sc(x, 170, x, FLOOR_Y), fill=(15, 17, 18, 150), width=s)
    d.rectangle(sc(0, 150, w, 166), fill=(12, 14, 15, 255))
    d.line(sc(0, 150, w, 150), fill=(40, 32, 26, 255), width=s)
    d.rectangle(sc(0, 30, w, 44), fill=(19, 21, 22, 255))
    d.line(sc(0, 31, w, 31), fill=(58, 44, 33, 255), width=s)
    d.rectangle(sc(0, 58, w, 65), fill=(16, 18, 19, 255))
    d.rectangle(sc(955, 0, 971, FLOOR_Y), fill=(17, 19, 20, 255))
    d.line(sc(955, 0, 955, FLOOR_Y), fill=(48, 38, 30, 255), width=s)
    d.line(sc(LAMP_X, 0, LAMP_X, LAMP_Y - 22), fill=(26, 26, 26, 255), width=2 * s)
    d.polygon(sc(LAMP_X - 22, LAMP_Y - 22, LAMP_X + 22, LAMP_Y - 22,
                 LAMP_X + 40, LAMP_Y, LAMP_X - 40, LAMP_Y), fill=(24, 24, 24, 255))
    d.line(sc(LAMP_X - 40, LAMP_Y, LAMP_X + 40, LAMP_Y), fill=(120, 84, 52, 255), width=2 * s)
    vx = w * 0.5
    for i in range(1, 9):
        yy = FLOOR_Y + (h - FLOOR_Y) * (i / 8.0) ** 1.6
        d.line(sc(0, yy, w, yy), fill=(18, 19, 20, 255), width=s)
    for x in range(-400, w + 400, 70):
        d.line(sc(vx + (x - vx), FLOOR_Y, vx + (x - vx) * 1.9, h),
               fill=(17, 18, 19, 255), width=s)
    arr = _composite(arr, back.resize((w, h), Image.LANCZOS))

    # 3. The vat body, shaded as a lit cylinder.
    xg = np.arange(w, dtype=np.float32)[None, :]
    yg = np.arange(h, dtype=np.float32)[:, None]
    u = (xg - VAT_CX) / VAT_RX
    n = np.sqrt(np.clip(1.0 - u * u, 0.0, 1.0))
    dot = np.clip(-0.42 * u + 0.9 * n, 0.0, 1.0)
    shade = 0.16 + 0.84 * dot ** 1.4
    bottom = FLOOR_Y + 14.0 * n
    edge_a = np.clip((1.0 - np.abs(u)) * VAT_RX, 0.0, 1.0)
    body_a = edge_a * (yg >= VAT_RIM_Y) * np.clip(bottom - yg + 0.5, 0.0, 1.0)
    vert = np.clip((yg - VAT_RIM_Y) / (FLOOR_Y - VAT_RIM_Y), 0.0, 1.0)
    steel = np.array((36, 39, 41), np.float32)
    colour = steel * shade[..., None] * (1.0 - 0.35 * vert[..., None])
    colour = colour + np.array((60, 34, 16), np.float32) * (dot * (1.0 - vert))[..., None] * 0.35
    teal_edge = np.clip((u - 0.74) / 0.26, 0.0, 1.0) * n
    colour = colour + np.array((10, 40, 36), np.float32) * teal_edge[..., None]
    arr = arr * (1.0 - body_a[..., None]) + colour * body_a[..., None]

    # 4. Front geometry: rim, liquid, bands, catwalk, railing, stairs.
    front = Image.new('RGBA', (w * s, h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(front)
    rim_box = sc(VAT_CX - VAT_RX, VAT_RIM_Y - VAT_RY, VAT_CX + VAT_RX, VAT_RIM_Y + VAT_RY)
    d.ellipse(rim_box, fill=(8, 10, 11, 255))
    d.ellipse(sc(VAT_CX - LIQ_RX, LIQ_CY - LIQ_RY, VAT_CX + LIQ_RX, LIQ_CY + LIQ_RY),
              fill=(9, 34, 32, 255))
    d.ellipse(rim_box, outline=(44, 46, 48, 255), width=7 * s)
    inset = sc(VAT_CX - VAT_RX + 3, VAT_RIM_Y - VAT_RY + 2, VAT_CX + VAT_RX - 3, VAT_RIM_Y + VAT_RY - 2)
    d.arc(inset, start=195, end=300, fill=(150, 102, 62, 255), width=2 * s)
    d.arc(inset, start=20, end=70, fill=(40, 90, 84, 255), width=2 * s)
    for band_y in (418, 476):
        d.arc(sc(VAT_CX - VAT_RX, band_y - VAT_RY, VAT_CX + VAT_RX, band_y + VAT_RY),
              start=0, end=180, fill=(46, 48, 50, 200), width=3 * s)
        d.arc(sc(VAT_CX - VAT_RX, band_y - VAT_RY + 4, VAT_CX + VAT_RX, band_y + VAT_RY + 4),
              start=0, end=180, fill=(12, 13, 14, 200), width=2 * s)
    for u0 in (-0.62, -0.05, 0.55):
        sx = VAT_CX + VAT_RX * u0
        top_y = VAT_RIM_Y + VAT_RY * math.sqrt(1 - u0 * u0)
        d.line(sc(sx, top_y + 3, sx, FLOOR_Y + 10), fill=(18, 20, 21, 220), width=2 * s)
    hx, hy, r = VAT_CX - 56, 445, 20
    d.polygon(sc(hx, hy - r, hx + r, hy, hx, hy + r, hx - r, hy), outline=(128, 84, 44, 255))
    d.line(sc(hx, hy - r, hx + r, hy, hx, hy + r, hx - r, hy, hx, hy - r),
           fill=(128, 84, 44, 255), width=3 * s)
    d.polygon(sc(hx, hy - 10, hx + 10, hy, hx, hy + 10, hx - 10, hy), fill=(70, 46, 24, 255))
    pipe_x = VAT_CX + VAT_RX - 6
    d.rectangle(sc(pipe_x, 449, w, 461), fill=(22, 24, 25, 255))
    d.line(sc(pipe_x, 449, w, 449), fill=(60, 46, 34, 255), width=s)
    d.rectangle(sc(pipe_x + 6, 444, pipe_x + 14, 466), fill=(30, 32, 33, 255))
    d.ellipse(sc(pipe_x + 28, 443, pipe_x + 52, 467), outline=(34, 36, 37, 255), width=3 * s)
    d.line(sc(DECK_X0 - 110, FLOOR_Y, DECK_X0, DECK_Y + 12), fill=(16, 17, 18, 255), width=6 * s)
    for i in range(1, 8):
        k = i / 8.0
        px, py = lerp(DECK_X0 - 110, DECK_X0, k), lerp(FLOOR_Y, DECK_Y + 12, k)
        d.line(sc(px - 4, py, px + 22, py), fill=(20, 21, 22, 255), width=3 * s)
    for post_x in (240, 478):
        d.rectangle(sc(post_x, DECK_Y + 12, post_x + 10, FLOOR_Y), fill=(15, 16, 17, 255))
    d.line(sc(250, DECK_Y + 20, 478, FLOOR_Y - 10), fill=(17, 18, 19, 255), width=4 * s)
    d.line(sc(250, FLOOR_Y - 10, 478, DECK_Y + 20), fill=(17, 18, 19, 255), width=4 * s)
    d.rectangle(sc(DECK_X0, DECK_Y, DECK_X1, DECK_Y + 12), fill=(22, 23, 24, 255))
    for x in range(DECK_X0, DECK_X1 - 12, 16):
        d.polygon(sc(x, DECK_Y + 12, x + 8, DECK_Y + 12, x + 16, DECK_Y + 4, x + 8, DECK_Y + 4),
                  fill=(84, 56, 28, 255))
    d.line(sc(DECK_X0, DECK_Y, DECK_X1, DECK_Y), fill=(110, 76, 46, 255), width=2 * s)
    posts = list(range(DECK_X0 + 8, DECK_X1 - 40, 64))
    for px in posts:
        d.line(sc(px, DECK_Y, px, DECK_Y - 58), fill=(24, 25, 26, 255), width=4 * s)
    d.line(sc(posts[0], DECK_Y - 58, posts[-1], DECK_Y - 58), fill=(26, 27, 28, 255), width=4 * s)
    d.line(sc(posts[0], DECK_Y - 60, posts[-1], DECK_Y - 60), fill=(110, 76, 48, 255), width=s)
    d.line(sc(posts[0], DECK_Y - 30, posts[-1], DECK_Y - 30), fill=(22, 23, 24, 255), width=3 * s)
    arr = _composite(arr, front.resize((w, h), Image.LANCZOS))

    # 5. Light: lamp cone, bulb, pools on floor and deck, liquid glow.
    q = 4
    cone = Image.new('L', (w // q, h // q), 0)
    ImageDraw.Draw(cone).polygon(
        [((LAMP_X - 34) / q, LAMP_Y / q), ((LAMP_X + 34) / q, LAMP_Y / q),
         ((LAMP_X + 270) / q, (FLOOR_Y + 40) / q), ((LAMP_X - 240) / q, (FLOOR_Y + 40) / q)],
        fill=255)
    cone = cone.filter(ImageFilter.GaussianBlur(7)).resize((w, h), Image.BILINEAR)
    cone = np.asarray(cone, dtype=np.float32) / 255.0
    fall = np.clip(1.0 - (yg - LAMP_Y) / 520.0, 0.3, 1.0)
    amber = np.array((255, 168, 100), np.float32)
    teal = np.array((90, 200, 180), np.float32)
    arr += (cone * fall)[..., None] * amber * 0.13
    arr += _gauss(h, w, LAMP_X, LAMP_Y + 4, 80, 44)[..., None] * np.array((255, 190, 130), np.float32) * 0.5
    arr += _gauss(h, w, LAMP_X, LAMP_Y + 2, 20, 8)[..., None] * np.array((255, 225, 190), np.float32) * 0.9
    arr += _gauss(h, w, LAMP_X - 10, FLOOR_Y + 30, 270, 52)[..., None] * amber * 0.2
    arr += _gauss(h, w, 470, DECK_Y - 70, 160, 120)[..., None] * amber * 0.09
    arr += _gauss(h, w, 430, DECK_Y + 2, 170, 26)[..., None] * amber * 0.12
    arr += _gauss(h, w, VAT_CX, LIQ_CY - 6, 200, 70)[..., None] * teal * 0.14
    arr += _gauss(h, w, VAT_CX, LIQ_CY - 70, 210, 120)[..., None] * teal * 0.05

    # 6. Vignette and a faint teal lift in the shadows.
    vignette = _gauss(h, w, w * 0.5, h * 0.46, w * 0.78, h * 0.9)
    arr *= (0.3 + 0.7 * vignette)[..., None]
    lum = arr.mean(axis=2, keepdims=True) / 255.0
    arr += (1.0 - np.clip(lum * 4.0, 0, 1)) * np.array((0, 2, 2), np.float32)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), 'RGB')


def render_foreground_column(width, height, blur, scale=1.0):
    """A dark, out-of-focus structural column for foreground parallax.

    width, height and blur are logical; scale renders it at the display size."""
    width, height = max(1, int(round(width * scale))), max(1, int(round(height * scale)))
    blur = blur * scale
    pad = int(round(blur * 3))
    img = Image.new('RGBA', (width + pad * 2, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((pad, 0, pad + width, height), fill=(3, 4, 4, 255))
    d.line((pad + width, 0, pad + width, height), fill=(70, 46, 30, 255),
           width=max(1, int(round(2 * scale))))
    return img.filter(ImageFilter.GaussianBlur(blur))


def render_flash_curtain(strength, size=(WIDTH, HEIGHT)):
    return Image.new('RGBA', size, _rgb(FLASH) + (int(255 * strength),))


_BACKDROP_BASE = None


def backdrop_base():
    """The logical-size backdrop, rendered once and reused when the window is resized."""
    global _BACKDROP_BASE
    if _BACKDROP_BASE is None:
        _BACKDROP_BASE = render_backdrop()
    return _BACKDROP_BASE


class ScaledCanvas:
    """Wraps a tk.Canvas so scenes keep drawing in the logical WIDTH x HEIGHT space.

    Coordinates, line widths and font sizes are scaled uniformly (aspect ratio is
    preserved) and the logical frame is centred in the real canvas. Scenes never
    see the scale, so per-frame updates cannot accumulate scaling."""

    def __init__(self, raw):
        self.raw = raw
        self.s, self.ox, self.oy = 1.0, 0.0, 0.0
        self.cw, self.ch = WIDTH, HEIGHT

    def set_view(self, cw, ch):
        self.cw, self.ch = max(1, int(cw)), max(1, int(ch))
        self.s = max(0.1, min(self.cw / WIDTH, self.ch / HEIGHT))
        self.ox = (self.cw - WIDTH * self.s) / 2.0
        self.oy = (self.ch - HEIGHT * self.s) / 2.0

    def pixel_size(self):
        return self.cw, self.ch

    def full_box(self):
        """The whole real canvas expressed in logical coordinates."""
        return (-self.ox / self.s, -self.oy / self.s,
                (self.cw - self.ox) / self.s, (self.ch - self.oy) / self.s)

    def _flat(self, args):
        if len(args) == 1 and not isinstance(args[0], (int, float)):
            return list(args[0])
        return list(args)

    def _fwd(self, args):
        values = self._flat(args)
        out = []
        for i in range(0, len(values) - 1, 2):
            out.append(values[i] * self.s + self.ox)
            out.append(values[i + 1] * self.s + self.oy)
        return out

    def _inv(self, values):
        out = []
        for i in range(0, len(values) - 1, 2):
            out.append((values[i] - self.ox) / self.s)
            out.append((values[i + 1] - self.oy) / self.s)
        return out

    def _opts(self, kw):
        kw = dict(kw)
        width = kw.get('width')
        if isinstance(width, (int, float)) and width:
            kw['width'] = max(1.0, width * self.s) if width >= 1 else width * self.s
        font = kw.get('font')
        if isinstance(font, (tuple, list)) and len(font) >= 2:
            kw['font'] = (font[0], max(1, int(round(font[1] * self.s)))) + tuple(font[2:])
        return kw

    def _create(self, name, args, kw):
        return getattr(self.raw, name)(*self._fwd(args), **self._opts(kw))

    def create_rectangle(self, *args, **kw): return self._create('create_rectangle', args, kw)
    def create_oval(self, *args, **kw): return self._create('create_oval', args, kw)
    def create_line(self, *args, **kw): return self._create('create_line', args, kw)
    def create_polygon(self, *args, **kw): return self._create('create_polygon', args, kw)
    def create_arc(self, *args, **kw): return self._create('create_arc', args, kw)
    def create_text(self, *args, **kw): return self._create('create_text', args, kw)
    def create_image(self, *args, **kw): return self._create('create_image', args, kw)

    def coords(self, item, *args):
        if not args:
            return self._inv(self.raw.coords(item))
        return self.raw.coords(item, *self._fwd(args))

    def itemconfigure(self, item, cnf=None, **kw):
        if cnf is not None or not kw:
            return self.raw.itemconfigure(item, cnf, **kw)
        return self.raw.itemconfigure(item, **self._opts(kw))

    itemconfig = itemconfigure

    def bbox(self, *args):
        box = self.raw.bbox(*args)
        if not box:
            return box
        x0, y0, x1, y1 = self._inv(box)
        return (x0, y0, x1, y1)

    def __getattr__(self, name):
        return getattr(self.raw, name)


class GlowCache:
    """Soft radial glow sprites, cached per size, colour and brightness level."""

    def __init__(self, master):
        self.master = master
        self._masks = {}
        self._images = {}

    def _mask(self, w, h):
        key = (w, h)
        mask = self._masks.get(key)
        if mask is None:
            y = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
            x = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
            r2 = x * x + y * y
            mask = np.exp(-r2 * 4.0) * np.clip(1.0 - r2, 0.0, 1.0)
            self._masks[key] = mask
        return mask

    def get(self, w, h, color, peak, level):
        key = (w, h, color, peak, level)
        image = self._images.get(key)
        if image is None:
            alpha = np.clip(self._mask(w, h) * (255.0 * peak * level / GLOW_LEVELS), 0, 255)
            r, g, b = _rgb(color)
            rgba = np.empty((h, w, 4), np.uint8)
            rgba[..., 0], rgba[..., 1], rgba[..., 2] = r, g, b
            rgba[..., 3] = alpha.astype(np.uint8)
            image = ImageTk.PhotoImage(Image.fromarray(rgba, 'RGBA'), master=self.master)
            self._images[key] = image
        return image

    def clear(self):
        self._images.clear()
        self._masks.clear()


# ---------------------------------------------------------------------------
# Scene building blocks
# ---------------------------------------------------------------------------

class GlowSprite:
    """A canvas image whose brightness steps through cached glow levels."""

    def __init__(self, scene, w, h, color, peak, tags=('scene',)):
        self.canvas = scene.canvas
        self.cache = scene.app.glows
        self.spec = (w, h, color, peak)
        self.item = self.canvas.create_image(0, 0, anchor='center', state='hidden', tags=tags)
        self.level = 0

    def set(self, x, y, intensity):
        level = int(round(clamp01(intensity) * GLOW_LEVELS))
        if level <= 0:
            if self.level != 0:
                self.canvas.itemconfigure(self.item, state='hidden')
                self.level = 0
            return
        if level != self.level:
            w, h, color, peak = self.spec
            s = self.canvas.s
            image = self.cache.get(max(2, int(round(w * s))), max(2, int(round(h * s))),
                                   color, peak, level)
            self.canvas.itemconfigure(self.item, image=image, state='normal')
            self.level = level
        self.canvas.coords(self.item, x, y)


class FadeText:
    """Canvas text that fades by blending its colour from the background."""

    def __init__(self, scene, x, y, text, font, color, width=0, ground=INK, tags=('scene',)):
        self.canvas = scene.canvas
        self.x, self.y = x, y
        self.color = color
        self.ground = ground
        self.item = self.canvas.create_text(x, y, text=text, font=font, fill=ground,
                                            width=width, justify='center',
                                            state='hidden', tags=tags)
        self.visible = False
        self.fill = None

    def set(self, vis, dy=0.0, color=None):
        if vis <= 0.004:
            if self.visible:
                self.canvas.itemconfigure(self.item, state='hidden')
                self.visible = False
            return
        fill = mix(self.ground, color or self.color, vis)
        if not self.visible:
            self.canvas.itemconfigure(self.item, state='normal')
            self.visible = True
        if fill != self.fill:
            self.canvas.itemconfigure(self.item, fill=fill)
            self.fill = fill
        self.canvas.coords(self.item, self.x, self.y + dy)


class Motes:
    """Slow drifting particles used for atmosphere in scenes 2 and 4."""

    def __init__(self, scene, count, seed, colors=(AMBER, TEAL, '#8F7C6A')):
        rng = random.Random(seed)
        self.canvas = scene.canvas
        self.motes = []
        for _ in range(count):
            self.motes.append({
                'x': rng.uniform(0, WIDTH), 'y': rng.uniform(BAR_H, HEIGHT - BAR_H),
                'vx': rng.uniform(-4, 4), 'vy': rng.uniform(-9, -2),
                'ph': rng.uniform(0, math.tau), 'f': rng.uniform(0.4, 1.3),
                'r': rng.uniform(0.8, 2.1), 'base': rng.uniform(0.25, 0.7),
                'color': rng.choice(colors),
                'item': self.canvas.create_oval(0, 0, 0, 0, fill=INK, outline='',
                                                state='hidden', tags='scene'),
            })

    def update(self, t, intensity):
        span_y = HEIGHT - 2 * BAR_H
        for m in self.motes:
            b = intensity * m['base'] * (0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * m['f'] + m['ph'])))
            if b < 0.02:
                self.canvas.itemconfigure(m['item'], state='hidden')
                continue
            x = (m['x'] + m['vx'] * t + math.sin(t * 0.3 + m['ph']) * 8) % WIDTH
            y = BAR_H + (m['y'] - BAR_H + m['vy'] * t) % span_y
            r = m['r']
            self.canvas.coords(m['item'], x - r, y - r, x + r, y + r)
            self.canvas.itemconfigure(m['item'], fill=mix(INK, m['color'], b), state='normal')


# Silhouette rig for scene 1. Angles are degrees in the body frame:
# limbs are measured from straight down (positive swings forward, toward
# the vat), the torso and head from straight up (positive leans forward).
TORSO, NECK, HEAD_R = 46.0, 7.0, 11.0
UPPER_ARM, FOREARM, THIGH, SHIN = 25.0, 23.0, 32.0, 31.0

POSE_STAND = dict(lean=-2, head=8, ua_b=6, fa_b=10, ua_f=-4, fa_f=12,
                  th_b=-5, sh_b=3, th_f=6, sh_f=-2)
POSE_TRIP = dict(lean=16, head=14, ua_b=-38, fa_b=22, ua_f=58, fa_f=30,
                 th_b=-16, sh_b=20, th_f=26, sh_f=-6)
POSE_TIP = dict(lean=8, head=12, ua_b=138, fa_b=18, ua_f=118, fa_f=22,
                th_b=-24, sh_b=34, th_f=16, sh_f=14)
POSE_FALL = dict(lean=-4, head=-6, ua_b=-150, fa_b=-25, ua_f=122, fa_f=34,
                 th_b=-52, sh_b=48, th_f=28, sh_f=44)


def lerp_pose(a, b, k):
    return {key: lerp(a[key], b[key], k) for key in a}


def figure_points(hip, tilt, pose):
    """Forward kinematics; positive tilt pitches the whole body toward +x."""
    th = math.radians(tilt)
    ct, st = math.cos(th), math.sin(th)

    def turn(vx, vy):
        return vx * ct - vy * st, vx * st + vy * ct

    def down(angle):
        r = math.radians(angle)
        return turn(math.sin(r), math.cos(r))

    def up(angle):
        r = math.radians(angle)
        return turn(math.sin(r), -math.cos(r))

    hx, hy = hip
    tx, ty = up(pose['lean'])
    shoulder = (hx + tx * TORSO, hy + ty * TORSO)
    nx, ny = up(pose['lean'] + pose['head'])
    neck = (shoulder[0] + nx * NECK, shoulder[1] + ny * NECK)
    head = (neck[0] + nx * HEAD_R, neck[1] + ny * HEAD_R)
    pts = {'hip': hip, 'shoulder': shoulder, 'neck': neck, 'head': head}
    for side in ('b', 'f'):
        ux, uy = down(pose['ua_' + side])
        elbow = (shoulder[0] + ux * UPPER_ARM, shoulder[1] + uy * UPPER_ARM)
        fx, fy = down(pose['ua_' + side] + pose['fa_' + side])
        pts['elbow_' + side] = elbow
        pts['hand_' + side] = (elbow[0] + fx * FOREARM, elbow[1] + fy * FOREARM)
        kx, ky = down(pose['th_' + side])
        knee = (hx + kx * THIGH, hy + ky * THIGH)
        sx, sy = down(pose['th_' + side] + pose['sh_' + side])
        pts['knee_' + side] = knee
        pts['foot_' + side] = (knee[0] + sx * SHIN, knee[1] + sy * SHIN)
    return pts


class Figure:
    """A rim-lit human silhouette made of round-capped canvas lines."""

    RIM_OFFSET = (1.9, -1.4)
    ORDER = (
        ('far', 'shoulder', 'elbow_b', 10), ('far', 'elbow_b', 'hand_b', 9),
        ('far', 'hip', 'knee_b', 15), ('far', 'knee_b', 'foot_b', 12),
        ('core', 'hip', 'shoulder', 21), ('core', 'shoulder', 'neck', 8),
        ('head', None, None, 0),
        ('near', 'hip', 'knee_f', 15), ('near', 'knee_f', 'foot_f', 12),
        ('near', 'shoulder', 'elbow_f', 10), ('near', 'elbow_f', 'hand_f', 9),
    )

    def __init__(self, scene, tags):
        c = self.canvas = scene.canvas
        self.parts = []
        for layer, a, b, width in self.ORDER:
            if layer == 'head':
                rim = c.create_oval(0, 0, 0, 0, fill=RUST, outline='', tags=tags)
                body = c.create_oval(0, 0, 0, 0, fill=SILHOUETTE, outline='', tags=tags)
            else:
                rim = c.create_line(0, 0, 1, 1, width=width + 3, fill=RUST,
                                    capstyle='round', tags=tags)
                body = c.create_line(0, 0, 1, 1, width=width, fill=SILHOUETTE,
                                     capstyle='round', tags=tags)
            self.parts.append((layer, a, b, rim, body))
        self.rim_colors = {}

    def draw(self, pts, dx, rim, far_rim):
        c = self.canvas
        ox, oy = self.RIM_OFFSET
        for layer, a, b, rim_item, body_item in self.parts:
            color = far_rim if layer == 'far' else rim
            if self.rim_colors.get(rim_item) != color:
                c.itemconfigure(rim_item, fill=color)
                self.rim_colors[rim_item] = color
            if layer == 'head':
                hx, hy = pts['head'][0] - dx, pts['head'][1]
                r = HEAD_R
                c.coords(rim_item, hx - r - 1.2 + ox, hy - r - 1.2 + oy, hx + r + 1.2 + ox, hy + r + 1.2 + oy)
                c.coords(body_item, hx - r, hy - r, hx + r, hy + r)
                continue
            ax, ay = pts[a][0] - dx, pts[a][1]
            bx, by = pts[b][0] - dx, pts[b][1]
            c.coords(rim_item, ax + ox, ay + oy, bx + ox, by + oy)
            c.coords(body_item, ax, ay, bx, by)


def round_rect_points(x0, y0, x1, y1, r):
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
            x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------

class Scene:
    """Base class: build() creates canvas items, update(t) animates them and
    returns True when the scene has finished."""

    def __init__(self, app):
        self.app = app
        self.canvas = app.canvas
        self.images = []

    # Attributes that must survive a rebuild at a new window size, so a resize
    # in the middle of a scene does not replay one-shot events.
    KEEP = ()

    def snapshot(self):
        return {name: getattr(self, name) for name in self.KEEP if hasattr(self, name)}

    def restore(self, state):
        for name, value in state.items():
            setattr(self, name, value)
        self.restored()

    def restored(self):
        pass

    def build(self):
        pass

    def update(self, t):
        return False

    def frame_ms(self, t):
        return FRAME_MS

    def photo(self, pil_image):
        image = ImageTk.PhotoImage(pil_image, master=self.canvas.raw)
        self.images.append(image)
        return image

    def dispose(self):
        try:
            self.canvas.delete('scene')
        except Exception:
            pass
        self.images.clear()


class AccidentScene(Scene):
    """Scene 1: the symbolic accident. Nothing graphic is ever shown: the
    figure is a silhouette and the frame turns to light before any contact."""

    TRIP_AT, TIP_AT, RELEASE_AT = 5.3, 5.85, 6.5
    SLOWMO = 0.62
    STAND_X = 468.0
    WORLD = ('scene', 'world')
    FX = ('scene', 'fx')
    KEEP = ('flash_t', 'world_cleared', 'pivot', 'release')

    def build(self):
        c = self.canvas
        s = c.s
        rng = random.Random(11)
        base = backdrop_base()
        if abs(s - 1.0) > 1e-3:
            base = base.resize((max(1, int(round(BG_W * s))), max(1, int(round(HEIGHT * s)))),
                               Image.LANCZOS)
        self.backdrop = c.create_image(0, 0, image=self.photo(base),
                                       anchor='nw', tags=self.WORLD)
        self.haze_glow = GlowSprite(self, 640, 360, '#3E8F84', 0.11, self.WORLD)
        self.liquid_glow = GlowSprite(self, 520, 190, '#5FBFAE', 0.26, self.WORLD)
        self.lamp_glow = GlowSprite(self, 300, 230, '#FFC48F', 0.5, self.WORLD)
        self.shimmer = [c.create_oval(0, 0, 0, 0, outline=INK, width=1, tags=self.WORLD)
                        for _ in range(3)]
        self.vapor = [{
            'x': VAT_CX + rng.uniform(-120, 120), 'off': rng.random(),
            'speed': rng.uniform(0.07, 0.12), 'ph': rng.uniform(0, math.tau),
            'size': rng.uniform(2.0, 4.5),
            'item': c.create_oval(0, 0, 0, 0, fill=INK, outline='', tags=self.WORLD),
        } for _ in range(16)]
        self.dust = [{
            'x': rng.uniform(430, 830), 'y': rng.uniform(110, 470),
            'ph': rng.uniform(0, math.tau), 'r': rng.uniform(0.9, 1.9),
            'item': c.create_oval(0, 0, 0, 0, fill=INK, outline='', tags=self.WORLD),
        } for _ in range(28)]
        self.shadow = c.create_oval(0, 0, 0, 0, fill='#0A0908', outline='', tags=self.WORLD)
        self.figure = Figure(self, self.WORLD)
        self.fg_left = c.create_image(0, 0, anchor='nw', tags=self.WORLD,
                                      image=self.photo(render_foreground_column(70, HEIGHT, 5, s)))
        self.fg_right = c.create_image(0, 0, anchor='nw', tags=self.WORLD,
                                       image=self.photo(render_foreground_column(12, 380, 2, s)))
        # The curtain and flash cover the whole window, not just the logical frame.
        fx0, fy0, fx1, fy1 = c.full_box()
        flash_size = c.pixel_size()
        self.curtain = c.create_rectangle(fx0 - 4, fy0 - 4, fx1 + 4, fy1 + 4, fill=INK,
                                          outline='', tags=self.FX)
        self.flash_soft = c.create_image(fx0, fy0, anchor='nw', state='hidden', tags=self.FX,
                                         image=self.photo(render_flash_curtain(0.32, flash_size)))
        self.flash_mid = c.create_image(fx0, fy0, anchor='nw', state='hidden', tags=self.FX,
                                        image=self.photo(render_flash_curtain(0.66, flash_size)))
        self.flash_rect = c.create_rectangle(fx0 - 4, fy0 - 4, fx1 + 4, fy1 + 4, fill=FLASH,
                                             outline='', state='hidden', tags=self.FX)
        self.caption = FadeText(self, WIDTH / 2, HEIGHT / 2 - 6,
                                'One moment can change a lifetime.',
                                (FONT_LIGHT, 30), TEXT, tags=('scene', 'top'))
        self.pivot = None
        self.release = None
        self.flash_t = None
        self.world_cleared = False

    def restored(self):
        # Resized after the flash: the world is already gone and the flash
        # rectangle is the active layer.
        if self.world_cleared:
            c = self.canvas
            c.delete('world')
            c.itemconfigure(self.flash_rect, state='normal')

    # -- the figure ------------------------------------------------------
    def _stance_hip(self, pose, tilt, hip_x):
        pts = figure_points((0.0, 0.0), tilt, pose)
        lowest = max(pts['foot_b'][1], pts['foot_f'][1])
        return (hip_x, DECK_Y - lowest - 4.0)

    def _pivot_hip(self, pose, tilt):
        pts = figure_points((0.0, 0.0), tilt, pose)
        return (self.pivot[0] - pts['foot_f'][0], self.pivot[1] - pts['foot_f'][1])

    def _figure_state(self, t):
        if self.pivot is None and t >= self.TIP_AT:
            hip = self._stance_hip(POSE_TRIP, 9.0, self.STAND_X + 16.0)
            self.pivot = figure_points(hip, 9.0, POSE_TRIP)['foot_f']
        if self.release is None and t >= self.RELEASE_AT:
            self.release = self._pivot_hip(POSE_TIP, 50.0)

        if t < self.TRIP_AT:
            pose = dict(POSE_STAND)
            pose['lean'] += math.sin(t * 1.3) * 1.2
            pose['head'] += math.sin(t * 0.7) * 2.0
            return self._stance_hip(pose, 0.0, self.STAND_X), 0.0, pose
        if t < self.TIP_AT:
            k = smooth(t, self.TRIP_AT, self.TIP_AT)
            pose = lerp_pose(POSE_STAND, POSE_TRIP, k)
            tilt = 9.0 * k
            return self._stance_hip(pose, tilt, self.STAND_X + 16.0 * k), tilt, pose
        if t < self.RELEASE_AT:
            k = seg(t, self.TIP_AT, self.RELEASE_AT) ** 1.6
            pose = lerp_pose(POSE_TRIP, POSE_TIP, ease_in_out(k))
            tilt = 9.0 + 41.0 * k
            return self._pivot_hip(pose, tilt), tilt, pose
        tau = (t - self.RELEASE_AT) * self.SLOWMO
        pose = lerp_pose(POSE_TIP, POSE_FALL, smooth(t, self.RELEASE_AT, self.RELEASE_AT + 0.9))
        tilt = 50.0 + min(22.0, 60.0 * tau)
        hip = (self.release[0] + 235.0 * tau,
               self.release[1] - 55.0 * tau + 500.0 * tau * tau)
        return hip, tilt, pose

    def _should_flash(self, t, pts):
        if t < self.RELEASE_AT:
            return False
        if t >= self.RELEASE_AT + 1.2:
            return True
        lowest = max(pts['hand_f'][1], pts['head'][1], pts['shoulder'][1])
        reach = max(pts['hand_f'][0], pts['head'][0])
        # Turn to light while the figure is still clearly above the liquid.
        return lowest >= LIQ_CY - 58 and reach > VAT_CX - VAT_RX + 60

    # -- per frame -------------------------------------------------------
    def update(self, t):
        c = self.canvas
        if self.flash_t is not None:
            return self._after_flash(t - self.flash_t)

        # The lamp struggles on: a few flickers reveal the room.
        dark = t < 0.55 or 0.62 <= t < 0.80 or 0.86 <= t < 1.15
        c.itemconfigure(self.curtain, state='normal' if dark else 'hidden')

        cam = 18.0 + 52.0 * smooth(t, 0.0, 7.6)
        c.coords(self.backdrop, -cam, 0)

        hip, tilt, pose = self._figure_state(t)
        pts = figure_points(hip, tilt, pose)
        near = clamp01((hip[0] - 480.0) / 150.0)

        flick = 0.8 + 0.07 * math.sin(t * 23.0) * math.sin(t * 3.1)
        self.lamp_glow.set(LAMP_X - cam, LAMP_Y + 8, flick)
        self.liquid_glow.set(VAT_CX - cam, LIQ_CY - 4, 0.55 + 0.1 * math.sin(t * 1.7) + 0.35 * near)
        self.haze_glow.set(VAT_CX - cam, LIQ_CY - 90, 0.6 + 0.15 * math.sin(t * 0.9) + 0.3 * near)

        for i, item in enumerate(self.shimmer):
            cx = VAT_CX - cam + math.sin(t * 0.55 + i * 2.1) * 18
            cy = LIQ_CY + 1 + i * 2.5
            rx = LIQ_RX * (0.32 + 0.2 * i) + 6 * math.sin(t * 0.8 + i)
            ry = LIQ_RY * (0.28 + 0.18 * i)
            glint = 0.25 + 0.2 * (0.5 + 0.5 * math.sin(t * 1.4 + i * 1.7)) + 0.3 * near
            c.coords(item, cx - rx, cy - ry, cx + rx, cy + ry)
            c.itemconfigure(item, outline=mix('#0B2321', '#4FA597', glint))

        for v in self.vapor:
            cycle = (v['off'] + t * v['speed']) % 1.0
            y = LIQ_CY - 6 - cycle * 170
            x = v['x'] - cam + math.sin(v['ph'] + t * 0.8) * 14 * cycle
            b = math.sin(math.pi * cycle) * 0.3 * (1.0 + 0.6 * near)
            if b < 0.05:
                c.itemconfigure(v['item'], state='hidden')
                continue
            r = v['size'] * (0.5 + cycle * 0.9)
            c.coords(v['item'], x - r, y - r, x + r, y + r)
            c.itemconfigure(v['item'], state='normal', fill=mix('#122523', '#5A9C92', b))

        for p in self.dust:
            x = p['x'] - cam + math.sin(t * 0.21 + p['ph']) * 14
            y = p['y'] + math.sin(t * 0.17 + p['ph'] * 1.3) * 22
            b = 0.25 + 0.35 * (0.5 + 0.5 * math.sin(t * 0.9 + p['ph']))
            r = p['r']
            c.coords(p['item'], x - r, y - r, x + r, y + r)
            c.itemconfigure(p['item'], fill=mix('#141311', '#D7A374', b))

        grounded = 1.0 - smooth(t, self.TIP_AT, self.RELEASE_AT)
        if grounded > 0.02:
            fx = (pts['foot_b'][0] + pts['foot_f'][0]) / 2.0 - cam
            c.coords(self.shadow, fx - 28, DECK_Y - 2, fx + 28, DECK_Y + 3)
            c.itemconfigure(self.shadow, state='normal', fill=mix('#1D1913', '#050505', grounded))
        else:
            c.itemconfigure(self.shadow, state='hidden')

        rim = mix(RUST, '#3F8E83', near)
        far_rim = mix('#3A2618', '#1F4842', near)
        self.figure.draw(pts, cam, rim, far_rim)

        c.coords(self.fg_left, -30 - cam * 1.4, 0)
        c.coords(self.fg_right, WIDTH - 90 - (cam - 40) * 2.0, 0)

        if self._should_flash(t, pts):
            self.flash_t = t
            return self._after_flash(0.0)
        return False

    def _after_flash(self, f):
        """f = seconds since the flash began."""
        c = self.canvas
        if f < 0.05:
            c.itemconfigure(self.flash_soft, state='normal')
        elif f < 0.10:
            c.itemconfigure(self.flash_soft, state='hidden')
            c.itemconfigure(self.flash_mid, state='normal')
        else:
            if not self.world_cleared:
                c.itemconfigure(self.flash_mid, state='hidden')
                c.itemconfigure(self.flash_rect, state='normal')
                c.delete('world')
                self.world_cleared = True
            color = FLASH if f < 0.24 else mix(FLASH, INK, smooth(f, 0.24, 1.5))
            c.itemconfigure(self.flash_rect, fill=color)
        vis = window(f, 3.0, 4.6, 7.4, 8.7)
        self.caption.set(vis, dy=6.0 * (1.0 - ease_out(seg(f, 3.0, 4.6))))
        return f >= 9.3

    def frame_ms(self, t):
        if self.flash_t is not None and t - self.flash_t > 1.6:
            return 40
        return FRAME_MS


class StoryScene(Scene):
    """Scene 2: the personal story, one statement at a time."""

    LINES = (
        {'text': 'Behind MOVA is a story that made us rethink how people '
                 'interact with technology.', 'size': 27, 'color': TEXT},
        {'text': 'A close relative of one of our team members was involved in a severe '
                 'chemical accident as a child. It permanently changed the way he can '
                 'use his hands.', 'size': 22, 'color': TEXT},
        {'text': 'Everyday actions most of us never think about, like holding a mouse '
                 'or typing a message, can take real effort for him.',
         'size': 22, 'color': TEXT},
        {'text': 'Most computers are designed around one way of interacting. '
                 'People are expected to adapt to them.', 'size': 22, 'color': TEXT},
        {'kicker': 'So we asked a simple question.',
         'text': 'Why should accessing technology depend on someone\u2019s ability '
                 'to use their hands?', 'size': 26, 'color': AMBER_HI},
    )

    def build(self):
        c = self.canvas
        self.band = GlowSprite(self, 900, 230, '#C9824F', 0.2)
        self.cool = GlowSprite(self, 560, 560, '#3D8C80', 0.16)
        self.warm = GlowSprite(self, 420, 420, '#B5683C', 0.12)
        self.motes = Motes(self, 46, seed=21)
        self.label = FadeText(self, WIDTH / 2, 104, spaced('THE STORY BEHIND MOVA'),
                              (FONT_SEMI, 10), MUTED)
        self.rule = c.create_line(0, 0, 0, 0, fill=INK, width=1, state='hidden', tags='scene')
        self.entries = []
        start = 1.3
        for line in self.LINES:
            words = len(line['text'].split()) + len(line.get('kicker', '').split())
            hold = 1.5 + words * 0.19
            entry = {
                'a': start, 'b': start + 1.2, 'c': start + 1.2 + hold, 'd': start + 2.2 + hold,
                'main': FadeText(self, WIDTH / 2, HEIGHT / 2 + (14 if 'kicker' in line else 0),
                                 line['text'], (FONT_LIGHT, line['size']), line['color'],
                                 width=740),
                'kicker': None,
            }
            if 'kicker' in line:
                entry['kicker'] = FadeText(self, WIDTH / 2, HEIGHT / 2 - 58, line['kicker'],
                                           (FONT, 15), MUTED)
            self.entries.append(entry)
            start = entry['d'] + 0.3
        self.end = start + 1.0

    def update(self, t):
        c = self.canvas
        amb = smooth(t, 0.0, 1.6) * (1.0 - smooth(t, self.end - 1.5, self.end - 0.1))
        self.band.set(WIDTH / 2, HEIGHT / 2 + 8, amb * (0.75 + 0.15 * math.sin(t * 0.5)))
        self.cool.set(160 + math.sin(t * 0.07) * 40, 180 + math.sin(t * 0.05) * 20, amb * 0.9)
        self.warm.set(WIDTH - 170, HEIGHT - 160 + math.sin(t * 0.1) * 20, amb * 0.8)
        self.motes.update(t, amb)
        self.label.set(amb)

        strongest, strongest_vis = None, 0.0
        for e in self.entries:
            vis = window(t, e['a'], e['b'], e['c'], e['d'])
            dy = 10.0 * (1.0 - ease_out(seg(t, e['a'], e['b']))) - 6.0 * smooth(t, e['c'], e['d'])
            e['main'].set(vis, dy)
            if e['kicker']:
                e['kicker'].set(window(t, e['a'] - 0.4, e['b'] - 0.4, e['c'], e['d']), dy)
            if vis > strongest_vis:
                strongest, strongest_vis = e, vis

        box = c.bbox(strongest['main'].item) if strongest and strongest_vis > 0.01 else None
        if box:
            y = box[3] + 22
            half = 34.0 * strongest_vis
            c.coords(self.rule, WIDTH / 2 - half, y, WIDTH / 2 + half, y)
            c.itemconfigure(self.rule, state='normal', fill=mix(INK, AMBER, strongest_vis * 0.9))
        else:
            c.itemconfigure(self.rule, state='hidden')
        return t >= self.end


# 21 MediaPipe-style hand landmarks (an open right hand) and their links.
HAND_LANDMARKS = np.array((
    (0.00, -1.30, 0.00),
    (-0.45, -1.00, 0.10), (-0.80, -0.60, 0.15), (-1.05, -0.20, 0.18), (-1.25, 0.15, 0.20),
    (-0.45, 0.00, 0.05), (-0.52, 0.60, 0.08), (-0.56, 1.00, 0.10), (-0.58, 1.35, 0.12),
    (-0.05, 0.08, 0.05), (-0.05, 0.75, 0.08), (-0.05, 1.18, 0.10), (-0.05, 1.55, 0.12),
    (0.33, 0.02, 0.05), (0.38, 0.62, 0.08), (0.41, 1.00, 0.10), (0.43, 1.32, 0.11),
    (0.68, -0.12, 0.04), (0.78, 0.35, 0.06), (0.84, 0.65, 0.07), (0.88, 0.92, 0.08),
)) - np.array((0.0, 0.12, 0.0))
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
)
FINGERTIPS = (4, 8, 12, 16, 20)
CURSOR_SHAPE = ((0, 0), (0, 23), (6, 18), (10.5, 27), (14.5, 25), (10, 16.5), (17, 16.5))


class HandScene(Scene):
    """Scene 3: Beyond the Cursor. Landmarks gather into a hand, the hand
    is read, and its movement becomes a cursor that selects something."""

    HAND_CX, HAND_CY = 380, 318
    TARGET = (760, 358)
    END = 16.8
    KEEP = ('anchor', 'trail_points')
    def build(self):
        c = self.canvas
        rng = random.Random(5)
        self.backdrop = GlowSprite(self, 760, 600, '#2F7A6E', 0.22)
        self.grid = []
        for gy in range(150, 560, 82):
            for gx in range(90, WIDTH, 100):
                self.grid.append(c.create_oval(gx - 1, gy - 1, gx + 1, gy + 1, fill=INK,
                                               outline='', tags='scene'))
        self.label = FadeText(self, WIDTH / 2, 70, spaced('BEYOND THE CURSOR'),
                              (FONT_SEMI, 10), MUTED)
        self.edges = [c.create_line(0, 0, 1, 1, fill=INK, width=2, capstyle='round',
                                    state='hidden', tags='scene') for _ in HAND_CONNECTIONS]
        self.scan_glow = GlowSprite(self, 620, 46, TEAL, 0.35)
        self.scan_line = c.create_line(0, 0, 1, 1, fill=INK, width=1, state='hidden', tags='scene')
        self.ambient = [{
            'x': rng.uniform(0, WIDTH), 'y': rng.uniform(BAR_H, HEIGHT - BAR_H),
            'target': rng.randrange(21), 'delay': rng.uniform(0, 0.8),
            'item': c.create_oval(0, 0, 0, 0, fill=INK, outline='', state='hidden', tags='scene'),
        } for _ in range(56)]
        self.halos = [c.create_oval(0, 0, 0, 0, outline=INK, width=2, state='hidden', tags='scene')
                      for _ in FINGERTIPS]
        self.nodes = [c.create_oval(0, 0, 0, 0, fill=INK, outline=INK, width=1,
                                    state='hidden', tags='scene') for _ in range(21)]
        self.scatter = [(rng.uniform(60, WIDTH - 60), rng.uniform(80, HEIGHT - 80))
                        for _ in range(21)]

        # The interface card the cursor will select.
        self.card = c.create_polygon(round_rect_points(640, 236, 880, 400, 14), smooth=True,
                                     fill=INK, outline=INK, width=1, state='hidden', tags='scene')
        self.card_bits = []
        for i, x in enumerate((662, 678, 694)):
            self.card_bits.append(c.create_oval(x - 4, 256 - 4, x + 4, 256 + 4, fill=INK,
                                                outline='', state='hidden', tags='scene'))
        for y, length in ((290, 170), (308, 130), (326, 150)):
            self.card_bits.append(c.create_line(662, y, 662 + length, y, fill=INK, width=4,
                                                capstyle='round', state='hidden', tags='scene'))
        self.button = c.create_polygon(round_rect_points(690, 340, 830, 376, 10), smooth=True,
                                       fill=INK, outline=INK, width=1, state='hidden', tags='scene')
        self.button_label = c.create_text(760, 358, text='CONTINUE', font=(FONT_SEMI, 11),
                                          fill=INK, state='hidden', tags='scene')

        self.trail = [c.create_line(0, 0, 1, 1, fill=INK, width=2, capstyle='round',
                                    state='hidden', tags='scene') for _ in range(16)]
        self.trail_points = []
        self.ripple = c.create_oval(0, 0, 0, 0, outline=INK, width=2, state='hidden', tags='scene')
        self.dwell = c.create_arc(0, 0, 1, 1, start=90, extent=0, style='arc', outline=INK,
                                  width=3, state='hidden', tags='scene')
        self.cursor_glow = GlowSprite(self, 160, 160, '#E39A62', 0.6)
        self.cursor = c.create_polygon(0, 0, 0, 0, 0, 0, fill=INK, outline=INK, width=1,
                                       state='hidden', tags='scene')
        self.caption = FadeText(self, WIDTH / 2, 534, 'When one way of interacting becomes '
                                'difficult, there should always be another.',
                                (FONT_LIGHT, 18), TEXT, width=860)
        self.caption2 = FadeText(self, WIDTH / 2, 584, 'Different abilities. Different ways '
                                 'to interact. Equal access to technology.',
                                 (FONT, 13), TEAL, width=820)
        self.anchor = None

    def _cursor_at(self, x, y, scale, fill, outline):
        c = self.canvas
        coords = []
        for px, py in CURSOR_SHAPE:
            coords.extend((x + px * scale, y + py * scale))
        c.coords(self.cursor, *coords)
        c.itemconfigure(self.cursor, fill=fill, outline=outline, state='normal')

    def update(self, t):
        c = self.canvas
        master = 1.0 - smooth(t, self.END - 1.3, self.END - 0.2)

        self.label.set(smooth(t, 0.1, 1.2) * master)
        self.backdrop.set(self.HAND_CX, self.HAND_CY,
                          smooth(t, 0.2, 2.0) * master * (0.85 + 0.1 * math.sin(t * 0.6)))
        grid_color = mix(INK, '#13201F', smooth(t, 0.3, 2.2) * master)
        if getattr(self, '_grid_color', None) != grid_color:
            for item in self.grid:
                c.itemconfigure(item, fill=grid_color)
            self._grid_color = grid_color

        # Hand pose: a gentle, living rotation.
        ry = 0.42 * math.sin((t - 1.0) * 0.5)
        rx = 0.14 + 0.05 * math.sin(t * 0.37)
        rz = -0.06 + 0.03 * math.sin(t * 0.29)
        proj = project_points(rotate_points(HAND_LANDMARKS, rx, ry, rz),
                              self.HAND_CX, self.HAND_CY, scale=700, camera_z=5.0)

        if self.anchor is None and t >= 9.4:
            self.anchor = (proj[8][0], proj[8][1])

        positions = []
        for i, (px, py, depth) in enumerate(proj):
            k = ease_out(seg(t, 0.4 + i * 0.035, 2.7 + i * 0.035))
            sx, sy = self.scatter[i]
            x, y = lerp(sx, px, k), lerp(sy, py, k)
            if self.anchor is not None:
                dist = math.hypot(px - proj[8][0], py - proj[8][1]) / 400.0
                ck = smooth(t, 9.4 + dist * 0.5, 10.5 + dist * 0.4)
                x, y = lerp(x, self.anchor[0], ck), lerp(y, self.anchor[1], ck)
            positions.append((x, y, depth))

        collapse = smooth(t, 9.4, 10.9)
        node_vis = smooth(t, 0.4, 1.4) * (1.0 - smooth(t, 10.4, 10.9)) * master

        # Scan line sweeping over the hand.
        scan_k = seg(t, 4.2, 5.7)
        scan_vis = math.sin(math.pi * scan_k) if 0.0 < scan_k < 1.0 else 0.0
        scan_y = lerp(100, 540, ease_in_out(scan_k))
        if scan_vis > 0.01:
            self.scan_glow.set(self.HAND_CX, scan_y, scan_vis * master)
            c.coords(self.scan_line, self.HAND_CX - 230, scan_y, self.HAND_CX + 230, scan_y)
            c.itemconfigure(self.scan_line, state='normal', fill=mix(INK, '#A6E6D8', scan_vis * 0.8))
        else:
            self.scan_glow.set(0, 0, 0)
            c.itemconfigure(self.scan_line, state='hidden')

        edge_vis = smooth(t, 2.2, 3.6) * (1.0 - smooth(t, 9.3, 9.9)) * master
        for item, (a, b) in zip(self.edges, HAND_CONNECTIONS):
            if edge_vis < 0.01:
                c.itemconfigure(item, state='hidden')
                continue
            ax, ay, _ = positions[a]
            bx, by, _ = positions[b]
            c.coords(item, ax, ay, bx, by)
            c.itemconfigure(item, state='normal', fill=mix(INK, '#3C8A7D', edge_vis * 0.85))

        for i, item in enumerate(self.nodes):
            if node_vis < 0.01:
                c.itemconfigure(item, state='hidden')
                continue
            x, y, depth = positions[i]
            near = clamp01((5.6 - depth) / 1.0)
            r = (2.2 + 1.6 * smooth(t, 2.0, 3.2) + 0.8 * near) * (1.0 - 0.5 * collapse)
            boost = clamp01(1.0 - abs(y - scan_y) / 40.0) * scan_vis
            color = mix(TEAL, AMBER_HI, collapse)
            fill = mix(INK, mix(color, '#E8FFF8', boost), node_vis * (0.75 + 0.25 * near))
            c.coords(item, x - r, y - r, x + r, y + r)
            c.itemconfigure(item, state='normal', fill=fill,
                            outline=mix(INK, '#D9FFF4', node_vis * (0.4 + 0.6 * boost)))

        for i, item in enumerate(self.halos):
            start = 5.9 + i * 0.45
            k = seg(t, start, start + 0.9)
            if 0.0 < k < 1.0 and t < 9.4:
                x, y, _ = positions[FINGERTIPS[i]]
                r = 7 + 16 * ease_out(k)
                c.coords(item, x - r, y - r, x + r, y + r)
                c.itemconfigure(item, state='normal', outline=mix(INK, AMBER, (1.0 - k) * master))
            else:
                c.itemconfigure(item, state='hidden')

        for p in self.ambient:
            k = ease_out(seg(t, 0.2 + p['delay'], 2.6 + p['delay']))
            vis = smooth(t, 0.1, 0.8) * (1.0 - smooth(t, 2.4 + p['delay'], 3.2 + p['delay']))
            if vis < 0.01:
                c.itemconfigure(p['item'], state='hidden')
                continue
            tx, ty, _ = positions[p['target']]
            x, y = lerp(p['x'], tx, k), lerp(p['y'], ty, k)
            c.coords(p['item'], x - 1.3, y - 1.3, x + 1.3, y + 1.3)
            c.itemconfigure(p['item'], state='normal', fill=mix(INK, TEAL, vis * 0.7))

        self._interface(t, master)

        self.caption.set(window(t, 3.2, 4.4, 9.2, 10.0) * master,
                         dy=8.0 * (1.0 - ease_out(seg(t, 3.2, 4.4))))
        self.caption2.set(window(t, 6.6, 7.6, self.END - 1.6, self.END - 0.6),
                          dy=8.0 * (1.0 - ease_out(seg(t, 6.6, 7.6))))
        return t >= self.END

    def _interface(self, t, master):
        """Card, cursor, glide, dwell and click."""
        c = self.canvas
        card_vis = smooth(t, 9.6, 10.6) * master
        lit = smooth(t, 14.3, 14.6)
        if card_vis > 0.01:
            c.itemconfigure(self.card, state='normal', fill=mix(INK, '#0E1517', card_vis),
                            outline=mix(INK, mix('#26302F', TEAL, lit), card_vis))
            for item in self.card_bits:
                kind = c.type(item)
                color = mix(INK, '#1E2828' if kind == 'line' else '#2B3535', card_vis)
                c.itemconfigure(item, state='normal', fill=color)
            c.itemconfigure(self.button, state='normal',
                            fill=mix(INK, mix('#141D1E', '#2A5E55', lit), card_vis),
                            outline=mix(INK, mix(AMBER, TEAL, lit), card_vis))
            c.itemconfigure(self.button_label, state='normal',
                            fill=mix(INK, mix(MUTED, TEXT, lit), card_vis))
        else:
            for item in [self.card, self.button, self.button_label] + self.card_bits:
                c.itemconfigure(item, state='hidden')

        if self.anchor is None or t < 10.3:
            c.itemconfigure(self.cursor, state='hidden')
            self.cursor_glow.set(0, 0, 0)
            for item in self.trail:
                c.itemconfigure(item, state='hidden')
            return

        appear = ease_out(seg(t, 10.3, 11.0))
        glide = smooth(t, 11.2, 13.1)
        p0 = self.anchor
        p3 = self.TARGET
        p1 = (p0[0] + 60, p0[1] - 120)
        p2 = (p3[0] - 140, p3[1] + 40)
        u = glide
        v = 1.0 - u
        x = v ** 3 * p0[0] + 3 * v * v * u * p1[0] + 3 * v * u * u * p2[0] + u ** 3 * p3[0]
        y = v ** 3 * p0[1] + 3 * v * v * u * p1[1] + 3 * v * u * u * p2[1] + u ** 3 * p3[1]
        press = 1.0 - 0.12 * math.sin(math.pi * seg(t, 14.3, 14.55))
        vis = appear * master
        self._cursor_at(x, y, (0.4 + 0.6 * appear) * press,
                        mix(INK, AMBER_HI, vis), mix(INK, TEXT, vis))
        self.cursor_glow.set(x + 6, y + 10, vis * (0.75 + 0.25 * lit))

        if 11.2 <= t <= 13.3:
            self.trail_points.append((x, y))
            self.trail_points = self.trail_points[-(len(self.trail) + 1):]
        elif t > 13.3 and self.trail_points:
            self.trail_points.pop(0)
        for i, item in enumerate(self.trail):
            if i + 1 >= len(self.trail_points):
                c.itemconfigure(item, state='hidden')
                continue
            (ax, ay), (bx, by) = self.trail_points[i], self.trail_points[i + 1]
            k = (i + 1) / float(len(self.trail_points))
            c.coords(item, ax, ay, bx, by)
            c.itemconfigure(item, state='normal', fill=mix(INK, AMBER, k * 0.8 * master))

        dwell = seg(t, 13.2, 14.3)
        if 0.0 < dwell < 1.0:
            r = 20
            c.coords(self.dwell, x - r, y - r, x + r, y + r)
            c.itemconfigure(self.dwell, state='normal', extent=-359.9 * dwell,
                            outline=mix(INK, TEAL, master))
        else:
            c.itemconfigure(self.dwell, state='hidden')

        ripple = seg(t, 14.3, 15.2)
        if 0.0 < ripple < 1.0:
            r = 10 + 60 * ease_out(ripple)
            c.coords(self.ripple, x - r, y - r, x + r, y + r)
            c.itemconfigure(self.ripple, state='normal', outline=mix(INK, TEAL, (1.0 - ripple) * master))
        else:
            c.itemconfigure(self.ripple, state='hidden')


class IntroScene(Scene):
    """Scene 4: MOVA. Waits for Enter MOVA or Replay."""

    KEEP = ('buttons_shown',)

    def build(self):
        c = self.canvas
        self.motes = Motes(self, 50, seed=34)
        self.glow = GlowSprite(self, 780, 380, '#C47A45', 0.26)
        self.teal = GlowSprite(self, 520, 200, '#3E8F84', 0.18)
        self.label = FadeText(self, WIDTH / 2, 170, spaced('INTRODUCING'), (FONT_SEMI, 10), MUTED)
        self.word = FadeText(self, WIDTH / 2, 240, 'M O V A', (FONT_SEMI, 60), TEXT)
        self.rule = c.create_line(0, 0, 0, 0, fill=INK, width=2, state='hidden', tags='scene')
        self.statement = FadeText(self, WIDTH / 2, 346, 'Technology should adapt to you.',
                                  (FONT_LIGHT, 28), AMBER_HI)
        self.sub = FadeText(self, WIDTH / 2, 390,
                            'Face   \u00b7   Hand   \u00b7   Your own gestures',
                            (FONT, 12), MUTED)
        self.buttons_shown = False

    def update(self, t):
        c = self.canvas
        self.motes.update(t, smooth(t, 0.2, 2.0))
        breathe = 0.9 + 0.1 * math.sin(t * 0.8)
        self.glow.set(WIDTH / 2, 250, smooth(t, 0.3, 2.2) * 0.85 * breathe)
        self.teal.set(WIDTH / 2, 300, smooth(t, 1.4, 3.0) * 0.7)
        self.label.set(smooth(t, 0.4, 1.4))
        rise = 1.0 - ease_out(seg(t, 0.6, 2.0))
        self.word.set(smooth(t, 0.6, 2.0), dy=14.0 * rise)
        grow = ease_out(seg(t, 1.6, 2.6))
        if grow > 0.01:
            c.coords(self.rule, WIDTH / 2 - 90 * grow, 296, WIDTH / 2 + 90 * grow, 296)
            c.itemconfigure(self.rule, state='normal', fill=mix(INK, TEAL, grow))
        self.statement.set(smooth(t, 2.4, 3.6), dy=10.0 * (1.0 - ease_out(seg(t, 2.4, 3.6))))
        self.sub.set(smooth(t, 3.2, 4.2) * 0.9)
        if t >= 3.9 and not self.buttons_shown:
            self.buttons_shown = True
            self.app.show_final_buttons()
        return False

    def frame_ms(self, t):
        return FRAME_MS if t < 6.0 else IDLE_FRAME_MS


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class BeyondCursorExperience(ctk.CTkToplevel):
    """The intro window. Same constructor as before: (dashboard, on_enter).

    on_enter is called exactly once, whether the user finishes the intro,
    presses Skip Intro or Escape, or closes the window."""

    SCENES = {1: AccidentScene, 2: StoryScene, 3: HandScene, 4: IntroScene}

    def __init__(self, dashboard, on_enter):
        super().__init__(dashboard)
        self.dashboard = dashboard
        self.on_enter = on_enter
        self.stage = 1
        self.jobs = []
        self.scene_frame = 0
        self.scene = None
        self.canvas = None
        self.raw = None
        self.glows = None
        self._alive = True
        self._entered = False
        self._tick_job = None
        self._resize_job = None
        self._view_size = None
        self._scene_start = 0.0
        self._overlay = []
        self._hud_dots = []

        self.title('Beyond the Cursor')
        self.geometry('980x640')
        self.minsize(860, 580)
        self.after_idle(self._maximize_responsive)
        self.configure(fg_color=INK)
        self.protocol('WM_DELETE_WINDOW', self.enter_mova)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.content = ctk.CTkFrame(self, fg_color=INK, corner_radius=0)
        self.content.grid(row=0, column=0, sticky='nsew')
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.skip_button = ctk.CTkButton(self, text='Skip Intro', width=104, height=26,
                                         corner_radius=13, font=(FONT, 12),
                                         fg_color='#141A1A', hover_color='#26302E',
                                         text_color=MUTED, bg_color=BAR,
                                         command=self.enter_mova)
        self.next_button = ctk.CTkButton(self, text='Next  \u203a', width=74, height=26,
                                         corner_radius=13, font=(FONT, 12),
                                         fg_color='#141A1A', hover_color='#26302E',
                                         text_color=MUTED, bg_color=BAR,
                                         command=self.next_scene)

        self.bind('<Escape>', lambda _event: self.enter_mova())
        self.bind('<Right>', lambda _event: self.next_scene())
        self.bind('<space>', lambda _event: self.next_scene())

        self.start_music()
        self.build_stage()
        self.schedule(150, self._bring_to_front)
        
    # --- AUDIOOO STARTSSS HEREEE
    
    def start_music(self):
        try:
            audio_path = Path(__file__).parent.parent / "assets" / "audio" / "mova_intro_soundtrack_80sec.wav"

            if not audio_path.exists():
                return

            if not pygame.mixer.get_init():
                pygame.mixer.init()

            pygame.mixer.music.load(str(audio_path))
            pygame.mixer.music.set_volume(0.35)
            pygame.mixer.music.play()

        except Exception as e:
            print("Intro music could not start:", e)

    def stop_music(self):
        try:
            if pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                pygame.mixer.music.fadeout(1500)
        except Exception as e:
            print("Intro music could not stop:", e)
            
    # --- AUDIOO CODE ENDS HEREEEE
    # -- scheduling and lifecycle ---------------------------------------
    def schedule(self, delay, callback):
        try:
            job = self.after(delay, callback)
            self.jobs.append(job)
            if len(self.jobs) > 64:
                del self.jobs[:-64]
            return job
        except Exception:
            return None

    def clear_jobs(self):
        for job in list(self.jobs):
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self.jobs.clear()

    def _cancel_tick(self):
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None

    def _dispose_scene(self):
        if self.scene is not None:
            try:
                self.scene.dispose()
            except Exception:
                pass
            self.scene = None
        if self.glows is not None:
            self.glows.clear()

    def clear_content(self):
        for child in self.content.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        self.canvas = None
        self.raw = None
        self._overlay = []

    def destroy(self):
        self._alive = False
        self._cancel_tick()
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        self.clear_jobs()
        self._dispose_scene()
        try:
            super().destroy()
        except Exception:
            pass

    def safe_destroy(self):
        self.clear_jobs()
        self.stop_music()
        try:
            self.destroy()
        except Exception:
            pass
        
    def enter_mova(self):
        if self._entered:
            return
        self._entered = True
        self.safe_destroy()
        try:
            self.on_enter()
        except Exception:
            traceback.print_exc()
            try:
                self.dashboard.deiconify()
                self.dashboard.lift()
                self.dashboard.show_page('overview')
            except Exception:
                pass

    def _bring_to_front(self):
        try:
            self._maximize_responsive()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _maximize_responsive(self):
        """Maximize the intro while keeping it a normal resizable window."""
        try:
            self.state('zoomed')
        except tk.TclError:
            try:
                self.attributes('-zoomed', True)
            except tk.TclError:
                pass

    # -- canvas, HUD and controls ---------------------------------------
    def _ensure_canvas(self):
        if self.canvas is not None:
            return
        raw = tk.Canvas(self.content, width=WIDTH, height=HEIGHT, highlightthickness=0,
                        bd=0, bg=INK)
        # The canvas fills the whole intro window; ScaledCanvas letterboxes the
        # logical WIDTH x HEIGHT frame inside it.
        raw.grid(row=0, column=0, sticky='nsew')
        self.raw = raw
        self.canvas = ScaledCanvas(raw)
        self._view_size = (WIDTH, HEIGHT)
        self.glows = GlowCache(raw)
        self._layout_chrome()
        self._place_controls(resize=True)
        raw.bind('<Configure>', self._on_canvas_configure)

    def _layout_chrome(self):
        """Letterbox masks, full-width bars and progress dots for the current view."""
        raw, c = self.raw, self.canvas
        s, ox, oy, cw, ch = c.s, c.ox, c.oy, c.cw, c.ch
        fw, fh, bar = WIDTH * s, HEIGHT * s, BAR_H * s
        raw.delete('hud')
        raw.delete('mask')
        # Scene art that pans past the logical frame stays clipped like it was in
        # the original fixed-size canvas.
        for box in ((0, 0, ox, ch), (ox + fw, 0, cw, ch), (0, 0, cw, oy), (0, oy + fh, cw, ch)):
            raw.create_rectangle(*box, fill=INK, outline='', tags='mask')
        raw.create_rectangle(0, oy, cw, oy + bar, fill=BAR, outline='', tags='hud')
        raw.create_rectangle(0, oy + fh - bar, cw, oy + fh, fill=BAR, outline='', tags='hud')
        self._hud_dots = []
        for i in range(len(self.SCENES)):
            x = ox + fw / 2 + (i - 1.5) * 16 * s
            y = oy + fh - bar / 2
            r = 2.5 * s
            self._hud_dots.append(raw.create_oval(x - r, y - r, x + r, y + r,
                                                  fill='#252B2B', outline='', tags='hud'))
        self._stack()
        self._update_hud()

    def _stack(self):
        raw = self.raw
        if raw is None:
            return
        raw.tag_raise('mask')
        raw.tag_raise('fx')
        raw.tag_raise('top')
        raw.tag_raise('hud')

    @staticmethod
    def _k(widget):
        """CustomTkinter's own DPI factor, applied to widget sizes and place() offsets."""
        try:
            return max(0.1, float(widget._get_widget_scaling()))
        except Exception:
            return 1.0

    def _place_controls(self, resize=False):
        """Skip Intro / Next sit in the top bar at the window's right edge."""
        if self.raw is None:
            return
        c = self.canvas
        s = c.s
        k = self._k(self.skip_button)
        height = max(14, int(round(26 * s / k)))
        if resize:
            font = (FONT, max(6, int(round(12 * s / k))))
            self.skip_button.configure(width=int(round(104 * s / k)), height=height,
                                       corner_radius=height // 2, font=font)
            self.next_button.configure(width=int(round(74 * s / k)), height=height,
                                       corner_radius=height // 2, font=font)
        y = int(round((c.oy + (BAR_H * s - 26 * s) / 2) / k))
        self.skip_button.place(in_=self.raw, x=int(round((c.cw - 14 * s) / k)), y=y, anchor='ne')
        if self.stage >= len(self.SCENES):
            self.next_button.place_forget()
        else:
            self.next_button.place(in_=self.raw, x=int(round((c.cw - 128 * s) / k)), y=y,
                                   anchor='ne')
        self.skip_button.lift()
        self.next_button.lift()

    def _update_hud(self):
        if self.canvas is None:
            return
        for i, dot in enumerate(self._hud_dots):
            self.canvas.itemconfigure(dot, fill=AMBER if i + 1 == self.stage else '#252B2B')
        self.raw.tag_raise('hud')
        self._place_controls()

    def _on_canvas_configure(self, _event):
        if not self._alive or self.canvas is None:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        # Wait until the user stops dragging; rebuilding is much heavier than a resize event.
        self._resize_job = self.after(120, self._relayout)

    def _relayout(self):
        self._resize_job = None
        if not self._alive or self._entered or self.canvas is None:
            return
        try:
            cw, ch = self.raw.winfo_width(), self.raw.winfo_height()
        except Exception:
            return
        if cw < 50 or ch < 50 or (cw, ch) == self._view_size:
            return
        self._view_size = (cw, ch)
        self.canvas.set_view(cw, ch)
        self._layout_chrome()
        self._place_controls(resize=True)
        self._place_final_buttons(resize=True)
        self._rebuild_scene()

    def _rebuild_scene(self):
        """Rebuild the running scene at the new scale, keeping its clock.

        The scene keeps drawing in logical coordinates, so nothing compounds."""
        scene = self.scene
        if scene is None or self.canvas is None:
            return
        state = scene.snapshot()
        self._cancel_tick()
        self._dispose_scene()
        try:
            self.scene = self.SCENES[self.stage](self)
            self.scene.build()
            self.scene.restore(state)
            self._stack()
        except Exception:
            traceback.print_exc()
            self._fail()
            return
        self._tick_job = self.after(1, self._tick)

    def _clear_overlay(self):
        for widget in self._overlay:
            try:
                widget.destroy()
            except Exception:
                pass
        self._overlay = []

    def show_final_buttons(self):
        if self.canvas is None:
            return
        enter = ctk.CTkButton(self.content, text='ENTER MOVA', width=220, height=52,
                              corner_radius=26, fg_color=AMBER, hover_color='#B9784D',
                              text_color='#17120F', font=(FONT_SEMI, 16), bg_color=INK,
                              command=self.enter_mova)
        replay = ctk.CTkButton(self.content, text='\u21ba  Replay intro', width=150, height=34,
                               corner_radius=17, fg_color=INK, hover_color='#141A1A',
                               text_color=MUTED, font=(FONT, 12), bg_color=INK,
                               command=self.replay)
        self._overlay = [enter, replay]
        self._place_final_buttons(resize=True)
        try:
            enter.focus_set()
        except Exception:
            pass

    def _place_final_buttons(self, resize=False):
        """Centre Enter MOVA and Replay under the logical frame's centre line."""
        if not self._overlay or self.raw is None:
            return
        c = self.canvas
        s = c.s
        enter, replay = self._overlay
        k = self._k(enter)
        if resize:
            enter.configure(width=int(round(220 * s / k)), height=int(round(52 * s / k)),
                            corner_radius=int(round(26 * s / k)),
                            font=(FONT_SEMI, max(6, int(round(16 * s / k)))))
            replay.configure(width=int(round(150 * s / k)), height=int(round(34 * s / k)),
                             corner_radius=int(round(17 * s / k)),
                             font=(FONT, max(6, int(round(12 * s / k)))))
        x = int(round((c.ox + WIDTH * s / 2) / k))
        enter.place(in_=self.raw, x=x, y=int(round((c.oy + 430 * s) / k)), anchor='n')
        replay.place(in_=self.raw, x=x, y=int(round((c.oy + 498 * s) / k)), anchor='n')

    # -- scene flow -----------------------------------------------------
    def build_stage(self):
        if not HAS_PIL:
            self.build_text_fallback()
            return
        try:
            self._ensure_canvas()
        except Exception:
            traceback.print_exc()
            self.build_text_fallback()
            return
        self.go_stage(1)

    def go_stage(self, stage):
        if not self._alive or self._entered:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if self.canvas is None:
            return
        self._cancel_tick()
        self.clear_jobs()
        self._dispose_scene()
        self._clear_overlay()
        self.stage = stage
        self.scene_frame = 0
        self._update_hud()
        try:
            self.scene = self.SCENES[stage](self)
            self.scene.build()
            self._stack()
        except Exception:
            traceback.print_exc()
            self._fail()
            return
        self._scene_start = time.perf_counter()
        self._tick_job = self.after(16, self._tick)

    def next_scene(self):
        if self.canvas is not None and self.stage < len(self.SCENES):
            self.go_stage(self.stage + 1)
            
    def replay(self):
        if self.canvas is not None:
            self.stop_music()
            self.start_music()
            self.go_stage(1)

    def _tick(self):
        self._tick_job = None
        if not self._alive or self.scene is None:
            return
        t = time.perf_counter() - self._scene_start
        self.scene_frame += 1
        try:
            done = self.scene.update(t)
        except Exception:
            traceback.print_exc()
            self._fail()
            return
        if done and self.stage < len(self.SCENES):
            self.go_stage(self.stage + 1)
            return
        if self._alive:
            self._tick_job = self.after(self.scene.frame_ms(t), self._tick)

    def _fail(self):
        """Any error: stop animating and show the simple screen with Enter MOVA."""
        self._cancel_tick()
        self._dispose_scene()
        self._clear_overlay()
        try:
            self.next_button.place_forget()
            self.skip_button.place(in_=self, relx=1.0, x=-18, y=14, anchor='ne')
        except Exception:
            pass
        self.build_text_fallback()

    def build_text_fallback(self):
        self.clear_content()
        frame = ctk.CTkFrame(self.content, fg_color=INK)
        frame.place(relx=.5, rely=.5, anchor='center')
        ctk.CTkLabel(frame, text='Why We Built MOVA',
                     font=(FONT, 30, 'bold'), text_color=TEXT).pack(pady=(20, 18))
        ctk.CTkLabel(frame,
                     text='Technology should adapt to human abilities.',
                     wraplength=680, font=(FONT, 18),
                     text_color=MUTED).pack(pady=(0, 24))
        ctk.CTkButton(frame, text='ENTER MOVA', width=220, height=56,
                      fg_color=AMBER, hover_color='#B9784D',
                      text_color='#17120F', command=self.enter_mova).pack(pady=(0, 20))
        try:
            self.skip_button.place(in_=self, relx=1.0, x=-18, y=14, anchor='ne')
            self.skip_button.lift()
        except Exception:
            pass


def launch_intro(dashboard, on_enter):
    """Open the intro safely. If it cannot be created, go straight to MOVA."""
    try:
        return BeyondCursorExperience(dashboard, on_enter)
    except Exception:
        traceback.print_exc()
        try:
            on_enter()
        except Exception:
            try:
                dashboard.deiconify()
                dashboard.lift()
            except Exception:
                pass
        return None
