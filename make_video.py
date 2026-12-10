#!/usr/bin/env python3
"""Astral Age Sprint: One Minute of Star Magic.

Generates the 60-second vertical pilot video (1080x1920, H.264 + audio)
for the make.fun bounty "Astral Age Sprint: One Minute of Star Magic".

Everything is original: the hooded traveller, the starfields, the nebulae,
the crystal city and the ambient score are all drawn / synthesised in code
here. No borrowed footage, art, music or characters.

Run:  python3 make_video.py
Writes: frames/ (temporary PNG frames, deleted at the end),
        audio.wav (synthesised ambient score),
        video.mp4 (the finished vertical video, 1080x1920, 60 s).
"""
import math
import os
import random
import struct
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES_DIR = os.path.join(HERE, "frames")

W, H = 720, 1280          # render size; ffmpeg upscales to 1080x1920
FPS = 24
DUR = 60.0
NFRAMES = int(FPS * DUR)
SHOT_LEN = DUR / 8.0      # 7.5 s per shot

random.seed(20261210)
np.random.seed(20261210)

# ---------------------------------------------------------------- helpers

def find_font(bold=True, size=64):
    for cand in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.exists(cand):
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                pass
    return ImageFont.load_default()


def vgrad(top, mid, bottom):
    """Vertical three-stop gradient, returns an RGB image."""
    t = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top_a = np.array(top, dtype=np.float32)
    mid_a = np.array(mid, dtype=np.float32)
    bot_a = np.array(bottom, dtype=np.float32)
    upper = top_a + (mid_a - top_a) * np.clip(t * 2, 0, 1)
    lower = mid_a + (bot_a - mid_a) * np.clip(t * 2 - 1, 0, 1)
    arr = np.where(t < 0.5, upper, lower)
    arr = np.repeat(arr, W, axis=1)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def radial_glow(size, color, core=0.25):
    """Soft radial glow sprite (RGBA), brightest in the middle."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    cx = cy = size / 2.0
    r = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / (size / 2.0)
    a = np.clip(1.0 - r, 0, 1) ** 2.2
    a = (a * 255).astype(np.uint8)
    rgb = np.zeros((size, size, 3), dtype=np.uint8)
    rgb[:, :] = color
    img = np.dstack([rgb, a])
    return Image.fromarray(img, "RGBA")


def blob(size, color, blur=60):
    """A soft nebula blob: radial falloff, blurred."""
    img = radial_glow(size, color)
    return img.filter(ImageFilter.GaussianBlur(blur))


GLOW = radial_glow(256, (255, 255, 255))
GLOW_GOLD = radial_glow(256, (255, 196, 110))
GLOW_CYAN = radial_glow(256, (120, 220, 255))
GLOW_PINK = radial_glow(256, (255, 140, 220))
GLOW_VIOLET = radial_glow(256, (190, 140, 255))

# Pre-rendered nebula layers (reused, translated per frame for parallax).
NEBULAE = [
    blob(700, (150, 60, 200)),
    blob(600, (40, 140, 190)),
    blob(520, (220, 60, 140)),
    blob(460, (90, 60, 220)),
]

# One starfield, twinkled per frame by alpha.
STARS = []
for _ in range(300):
    STARS.append((
        random.uniform(0, W), random.uniform(0, H * 0.92),
        random.uniform(0.6, 2.4),
        random.uniform(0.4, 1.6),          # twinkle speed
        random.uniform(0, 6.28),           # twinkle phase
        random.choice([(255, 255, 255), (207, 232, 255),
                       (255, 217, 160), (230, 204, 255), (160, 240, 255)]),
    ))


def draw_stars(img, t, density=1.0, drift=0.0):
    d = ImageDraw.Draw(img, "RGBA")
    for (x, y, r, spd, ph, col) in STARS:
        if random.random() > density:
            continue
        a = 0.55 + 0.45 * math.sin(t * spd + ph)
        xx = (x + drift * t) % W
        d.ellipse([xx - r, y - r, xx + r, y + r],
                  fill=col + (int(235 * a),))
    return img


def paste_glow(img, sprite, cx, cy, size, alpha=255):
    if size < 1:
        return
    s = sprite.resize((size, size), Image.LANCZOS)
    if alpha < 255:
        a = s.split()[3].point(lambda v: v * alpha // 255)
        s.putalpha(a)
    img.paste(s, (int(cx - size / 2), int(cy - size / 2)), s)


def draw_text_glow(img, text, font, cx, cy, core=(255, 255, 255),
                   glow=(150, 120, 255), glow_size=90):
    """Centred text with a soft coloured halo."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x, y = cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]
    for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2), (1, 1), (-1, -1)):
        d.text((x + dx, y + dy), text, font=font, fill=glow + (255,))
    layer = layer.filter(ImageFilter.GaussianBlur(3))
    img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    d.text((x, y), text, font=font, fill=core + (255,))
    return img


def draw_traveller(img, cx, feet_y, s, t, cloak=(58, 32, 96),
                   trim=(120, 220, 255), staff=True, orb=True,
                   bob=0.0, facing=1):
    """The hooded traveller. s = figure height in px. Returns hand pos."""
    d = ImageDraw.Draw(img, "RGBA")
    bob_y = math.sin(t * 2.2) * 3 * bob
    top_y = feet_y - s + bob_y
    shoulder_w = s * 0.30
    hem_w = s * 0.52
    # cloak body
    pts = [
        (cx - shoulder_w * 0.55, top_y + s * 0.16),
        (cx + shoulder_w * 0.55, top_y + s * 0.16),
        (cx + hem_w, feet_y - s * 0.02),
        (cx + hem_w * 0.55, feet_y + s * 0.03),
        (cx + hem_w * 0.15, feet_y - s * 0.01),
        (cx - hem_w * 0.2, feet_y + s * 0.035),
        (cx - hem_w * 0.6, feet_y - s * 0.005),
        (cx - hem_w, feet_y - s * 0.02),
    ]
    d.polygon(pts, fill=cloak + (255,))
    # cloak fold lines
    for f in (-0.55, -0.2, 0.18, 0.5):
        x0 = cx + shoulder_w * f
        x1 = cx + hem_w * f * 1.15
        d.line([(x0, top_y + s * 0.2), (x1, feet_y - s * 0.02)],
               fill=(20, 10, 45, 160), width=max(2, int(s * 0.012)))
    # hood
    hood_cx, hood_cy = cx, top_y + s * 0.13
    hr = s * 0.155
    d.ellipse([hood_cx - hr, hood_cy - hr * 1.15,
               hood_cx + hr, hood_cy + hr * 0.95], fill=cloak + (255,))
    # face shadow
    fr = hr * 0.62
    d.ellipse([hood_cx - fr, hood_cy - fr * 0.75,
               hood_cx + fr, hood_cy + fr * 0.85], fill=(8, 4, 20, 255))
    # glowing eyes
    ey = hood_cy - fr * 0.05
    for ex in (hood_cx - fr * 0.32, hood_cx + fr * 0.32):
        paste_glow(img, GLOW_CYAN, ex, ey, int(fr * 0.9), alpha=200)
        d.ellipse([ex - 2.5, ey - 2.5, ex + 2.5, ey + 2.5],
                  fill=(190, 245, 255, 255))
    # trim along hem
    d.line([(cx - hem_w, feet_y - s * 0.02), (cx + hem_w, feet_y - s * 0.02)],
           fill=trim + (200,), width=max(2, int(s * 0.02)))
    hand = (cx + shoulder_w * 0.9 * facing, top_y + s * 0.42 + bob_y)
    if staff:
        top = (hand[0] + 26 * facing, hand[1] - s * 0.62)
        d.line([hand, top], fill=(90, 60, 40, 255), width=max(3, int(s * 0.02)))
        if orb:
            paste_glow(img, GLOW_GOLD, top[0], top[1], int(s * 0.42), alpha=230)
            d.ellipse([top[0] - s * 0.05, top[1] - s * 0.05,
                       top[0] + s * 0.05, top[1] + s * 0.05],
                      fill=(255, 240, 200, 255))
    return hand


def draw_planet(img, cx, cy, r, t):
    """Ringed planet with slow-moving bands, clipped to a circle."""
    d = ImageDraw.Draw(img, "RGBA")
    # rings (behind the body)
    d.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
              outline=(255, 200, 130, 170), width=7)
    d.ellipse([cx - r * 1.65, cy - r * 0.34, cx + r * 1.65, cy + r * 0.34],
              outline=(255, 220, 170, 120), width=4)
    # body: horizontal bands, drawn on their own layer
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    for i in range(14):
        y0 = cy - r + i * (2 * r / 14)
        y1 = y0 + (2 * r / 14)
        shade = 200 + int(40 * math.sin(i * 1.7 + t * 0.1))
        col = (min(255, shade + 30), int(shade * 0.72), int(shade * 0.42))
        bd.rectangle([cx - r, y0, cx + r, y1], fill=col + (255,))
    # terminator shadow on the right side
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.ellipse([cx - r * 0.2, cy - r, cx + r * 1.1, cy + r],
               fill=(10, 8, 40, 150))
    layer = Image.alpha_composite(body, sh)
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    layer.putalpha(Image.composite(layer.split()[3],
                                   Image.new("L", (W, H), 0), mask))
    img.alpha_composite(layer)
    # rings (front)
    d.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
              outline=(255, 210, 140, 90), width=3)


def ridge(img, y_base, amp, color=(12, 7, 26)):
    d = ImageDraw.Draw(img, "RGBA")
    pts = [(0, H)]
    for x in range(0, W + 40, 40):
        pts.append((x, y_base + math.sin(x * 0.011 + 1.3) * amp
                    + math.sin(x * 0.004) * amp * 1.6))
    pts.append((W, H))
    d.polygon(pts, fill=color + (255,))


# ---------------------------------------------------------------- shots

def shot_base(palette, t, nebula_offsets):
    img = vgrad(*palette).convert("RGBA")
    for (neb, ox, oy, sc) in nebula_offsets:
        w, h = int(neb.width * sc), int(neb.height * sc)
        n = neb.resize((w, h), Image.LANCZOS)
        img.paste(n, (int(ox), int(oy)), n)
    return img


def render_shot(shot, lt, t):
    """lt: local time within the shot (0..7.5). t: global time."""
    p = lt / SHOT_LEN
    if shot == 0:      # opening ridge, ringed planet, twin moons
        img = shot_base(((11, 16, 53), (59, 29, 94), (18, 10, 36)), t,
                        [(NEBULAE[0], -120 + 8 * t, -80, 1.1),
                         (NEBULAE[2], 380, 300, 0.8)])
        draw_stars(img, t, drift=0.4)
        draw_planet(img, W * 0.68, H * 0.26, 150, t)
        # twin moons
        paste_glow(img, GLOW, W * 0.18, H * 0.16, 90, alpha=180)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([W * 0.18 - 26, H * 0.16 - 26, W * 0.18 + 26, H * 0.16 + 26],
                  fill=(235, 230, 255, 255))
        d.ellipse([W * 0.86 - 14, H * 0.10 - 14, W * 0.86 + 14, H * 0.10 + 14],
                  fill=(255, 225, 190, 255))
        ridge(img, H * 0.86, 26)
        ridge(img, H * 0.93, 18, color=(8, 5, 20))
        draw_traveller(img, W * 0.5, H * 0.90, 300, t, bob=0.4)
        # title
        a = min(1.0, max(0.0, (lt - 1.2) / 1.2)) * min(1.0, max(0.0, (7.0 - lt) / 1.0))
        if a > 0:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            draw_text_glow(ov, "ASTRAL AGE", find_font(size=92), W / 2, H * 0.42,
                           glow=(170, 130, 255))
            draw_text_glow(ov, "A  N E W  S E R I E S", find_font(size=30),
                           W / 2, H * 0.42 + 78, glow=(120, 200, 255))
            ov.putalpha(ov.split()[3].point(lambda v: int(v * a)))
            img.alpha_composite(ov)
        return img
    if shot == 1:      # nebula canyon walk
        img = shot_base(((26, 11, 46), (94, 29, 78), (13, 7, 22)), t,
                        [(NEBULAE[2], -160, 120, 1.2),
                         (NEBULAE[1], 300, -60, 0.9),
                         (NEBULAE[3], 120, 700, 1.0)])
        draw_stars(img, t, drift=0.8)
        d = ImageDraw.Draw(img, "RGBA")
        # crystal shards
        for (cx0, hgt, col) in ((90, 420, (120, 230, 255)), (210, 300, (255, 140, 220)),
                                (560, 470, (140, 240, 255)), (650, 330, (200, 160, 255))):
            sway = math.sin(t * 0.7 + cx0) * 6
            pts = [(cx0 + sway, H - hgt), (cx0 + 34 + sway, H - hgt * 0.55),
                   (cx0 + 10 + sway, H), (cx0 - 26 + sway, H - hgt * 0.4)]
            d.polygon(pts, fill=col + (90,))
            d.polygon(pts, outline=col + (220,), width=2)
            paste_glow(img, GLOW_CYAN, cx0, H - hgt * 0.7, 120, alpha=90)
        # canyon walls
        d.polygon([(0, H), (0, H * 0.55), (150, H * 0.62), (110, H)],
                  fill=(20, 8, 38, 255))
        d.polygon([(W, H), (W, H * 0.5), (560, H * 0.58), (620, H)],
                  fill=(24, 10, 44, 255))
        draw_traveller(img, W * 0.5 + math.sin(t * 0.5) * 12, H * 0.88, 330,
                       t, bob=1.0)
        return img
    if shot == 2:      # close-up: the traveller's face
        img = shot_base(((13, 10, 46), (42, 20, 80), (7, 5, 18)), t,
                        [(NEBULAE[0], -200, -100, 1.3),
                         (NEBULAE[3], 350, 500, 1.0)])
        draw_stars(img, t)
        zoom = 1.0 + p * 0.08
        cx = W * 0.5
        draw_traveller(img, cx, H * 1.01, 900 * zoom, t, bob=0.15,
                       trim=(150, 230, 255))
        # star-map shimmer on the cloak
        d = ImageDraw.Draw(img, "RGBA")
        for (sx, sy, sr) in ((0.38, 0.62, 3), (0.55, 0.70, 2.5), (0.63, 0.58, 3.5),
                             (0.44, 0.78, 2), (0.58, 0.84, 3)):
            tw = 0.5 + 0.5 * math.sin(t * 2 + sx * 20)
            d.ellipse([W * sx - sr, H * sy - sr, W * sx + sr, H * sy + sr],
                      fill=(160, 230, 255, int(200 * tw)))
        return img
    if shot == 3:      # floating crystal spire city
        img = shot_base(((8, 26, 58), (18, 58, 94), (5, 9, 20)), t,
                        [(NEBULAE[1], -140, 60, 1.2), (NEBULAE[0], 300, 500, 0.9)])
        draw_stars(img, t, drift=0.6)
        d = ImageDraw.Draw(img, "RGBA")
        # comets
        for k in range(3):
            ct = ((t * 0.35 + k * 0.37) % 1.0)
            cx0 = W * (0.1 + ct * 1.1)
            cy0 = H * (0.12 + k * 0.12 + ct * 0.25)
            d.line([(cx0, cy0), (cx0 - 120, cy0 - 46)],
                   fill=(200, 235, 255, 200), width=3)
            paste_glow(img, GLOW_CYAN, cx0, cy0, 60, alpha=160)
        # spires
        for (bx, bw, bh, col) in ((80, 70, 520, (90, 190, 255)),
                                  (200, 96, 700, (140, 120, 255)),
                                  (360, 80, 600, (90, 200, 230)),
                                  (500, 110, 760, (170, 140, 255)),
                                  (620, 60, 460, (100, 180, 255))):
            top = H * 0.78 - bh + math.sin(t * 0.4 + bx) * 8
            d.polygon([(bx, H * 0.78), (bx + bw / 2, top),
                       (bx + bw, H * 0.78)], fill=col + (70,))
            d.polygon([(bx, H * 0.78), (bx + bw / 2, top),
                       (bx + bw, H * 0.78)], outline=col + (230,), width=2)
            paste_glow(img, GLOW_CYAN, bx + bw / 2, top + 10, 110, alpha=110)
            for wy in range(0, int(bh * 0.7), 46):
                d.rectangle([bx + bw * 0.32, H * 0.78 - wy - 26,
                             bx + bw * 0.68, H * 0.78 - wy - 12],
                            fill=(255, 240, 180, 220))
        # floating islands
        d.polygon([(0, H * 0.80), (W, H * 0.80), (W, H * 0.86), (0, H * 0.86)],
                  fill=(10, 12, 34, 255))
        draw_traveller(img, W * 0.5, H * 0.80, 190, t, bob=0.3)
        return img
    if shot == 4:      # the staff conjures a galaxy orb
        img = shot_base(((22, 11, 51), (74, 29, 110), (10, 6, 24)), t,
                        [(NEBULAE[0], -100, 200, 1.1), (NEBULAE[3], 380, -80, 0.9)])
        draw_stars(img, t)
        ridge(img, H * 0.88, 22)
        hand = draw_traveller(img, W * 0.42, H * 0.90, 330, t, bob=0.4,
                              staff=False)
        # rising staff + swirling galaxy orb above the hand
        ox, oy = W * 0.62, H * 0.30
        d = ImageDraw.Draw(img, "RGBA")
        d.line([hand, (ox, oy + 40)], fill=(90, 60, 40, 255), width=7)
        grow = min(1.0, p * 1.6)
        R = 150 * grow
        paste_glow(img, GLOW_VIOLET, ox, oy, int(R * 3.4), alpha=200)
        # spiral arms
        for arm in range(3):
            pts = []
            for k in range(40):
                ang = arm * 2.09 + k * 0.16 + t * 0.9
                rr = R * k / 40.0
                pts.append((ox + math.cos(ang) * rr, oy + math.sin(ang) * rr * 0.62))
            d.line(pts, fill=(255, 200, 240, 220), width=4)
            d.line(pts, fill=(150, 220, 255, 160), width=9)
        d.ellipse([ox - R * 0.28, oy - R * 0.28, ox + R * 0.28, oy + R * 0.28],
                  fill=(255, 245, 220, 255))
        return img
    if shot == 5:      # the galaxy blooms; star-wisps dance
        img = shot_base(((11, 16, 53), (110, 29, 94), (18, 10, 36)), t,
                        [(NEBULAE[2], -120, -40, 1.2), (NEBULAE[1], 320, 420, 1.0)])
        draw_stars(img, t)
        ox, oy = W * 0.5, H * 0.34
        R = 260 + 30 * math.sin(t * 0.8)
        paste_glow(img, GLOW_VIOLET, ox, oy, int(R * 2.6), alpha=210)
        d = ImageDraw.Draw(img, "RGBA")
        for arm in range(4):
            pts = []
            for k in range(60):
                ang = arm * 1.57 + k * 0.11 + t * 0.5
                rr = R * k / 60.0
                pts.append((ox + math.cos(ang) * rr, oy + math.sin(ang) * rr * 0.6))
            d.line(pts, fill=(255, 190, 235, 200), width=4)
        d.ellipse([ox - 46, oy - 46, ox + 46, oy + 46], fill=(255, 246, 220, 255))
        ridge(img, H * 0.90, 20)
        draw_traveller(img, W * 0.5, H * 0.92, 260, t, bob=0.5, staff=False)
        # dancing wisps
        for k in range(9):
            ang = t * (0.6 + k * 0.05) + k * 0.7
            wx = W * 0.5 + math.cos(ang) * (180 + 60 * math.sin(t + k))
            wy = H * 0.72 + math.sin(ang * 1.7) * 90
            paste_glow(img, GLOW_GOLD if k % 2 else GLOW_CYAN, wx, wy, 70,
                       alpha=190)
            d.ellipse([wx - 4, wy - 4, wx + 4, wy + 4], fill=(255, 255, 255, 255))
        return img
    if shot == 6:      # riding a comet across the sky
        img = shot_base(((5, 10, 36), (29, 42, 94), (10, 6, 24)), t,
                        [(NEBULAE[1], -160, 100, 1.1), (NEBULAE[0], 300, 600, 0.9)])
        draw_stars(img, t, drift=2.5)
        d = ImageDraw.Draw(img, "RGBA")
        # speed lines
        for k in range(24):
            y0 = random.Random(k * 7).uniform(0, H)
            x0 = (random.Random(k * 13).uniform(0, W) - t * 260) % W
            d.line([(x0, y0), (x0 + 90 + k * 3, y0 - 12)],
                   fill=(180, 220, 255, 70), width=2)
        # comet trail
        cx0, cy0 = W * 0.5, H * 0.52
        for k in range(30):
            a = max(0, 200 - k * 7)
            d.line([(cx0 - k * 14, cy0 + k * 5), (cx0 - (k + 1) * 14, cy0 + (k + 1) * 5)],
                   fill=(255, 220, 160, a), width=10)
        paste_glow(img, GLOW_GOLD, cx0, cy0, 200, alpha=220)
        d.ellipse([cx0 - 26, cy0 - 26, cx0 + 26, cy0 + 26],
                  fill=(255, 244, 210, 255))
        draw_traveller(img, cx0 + 10, cy0 + 30, 240, t, bob=0.8, staff=False)
        return img
    # shot 7: finale — back on the ridge, holding the galaxy
    img = shot_base(((16, 18, 58), (74, 32, 100), (20, 11, 38)), t,
                    [(NEBULAE[0], -120 + 8 * t, -80, 1.1),
                     (NEBULAE[2], 380, 300, 0.8)])
    draw_stars(img, t, drift=0.4)
    draw_planet(img, W * 0.68, H * 0.26, 150, t)
    paste_glow(img, GLOW, W * 0.18, H * 0.16, 90, alpha=180)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([W * 0.18 - 26, H * 0.16 - 26, W * 0.18 + 26, H * 0.16 + 26],
              fill=(235, 230, 255, 255))
    ridge(img, H * 0.86, 26)
    ridge(img, H * 0.93, 18, color=(8, 5, 20))
    # traveller holds the small galaxy in both hands
    hand = draw_traveller(img, W * 0.5, H * 0.90, 300, t, bob=0.4, staff=False)
    gx, gy = W * 0.5, H * 0.90 - 300 * 0.52
    paste_glow(img, GLOW_VIOLET, gx, gy, 170, alpha=220)
    for arm in range(3):
        pts = []
        for k in range(26):
            ang = arm * 2.09 + k * 0.2 + t * 1.1
            rr = 52 * k / 26.0
            pts.append((gx + math.cos(ang) * rr, gy + math.sin(ang) * rr * 0.6))
        d.line(pts, fill=(255, 200, 240, 230), width=3)
    d.ellipse([gx - 16, gy - 16, gx + 16, gy + 16], fill=(255, 246, 220, 255))
    a = min(1.0, max(0.0, (lt - 0.8) / 1.2))
    if a > 0:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_text_glow(ov, "ASTRAL AGE", find_font(size=84), W / 2, H * 0.40,
                       glow=(170, 130, 255))
        draw_text_glow(ov, "ONE MINUTE OF STAR MAGIC", find_font(size=28),
                       W / 2, H * 0.40 + 72, glow=(120, 200, 255))
        ov.putalpha(ov.split()[3].point(lambda v: int(v * a)))
        img.alpha_composite(ov)
    return img


# ---------------------------------------------------------------- audio

def make_audio(path):
    """Original ambient score: slow detuned pads, pentatonic chimes, shimmer."""
    sr = 44100
    n = int(sr * DUR)
    t = np.arange(n, dtype=np.float32) / sr
    out = np.zeros(n, dtype=np.float32)
    # pad: A minor add9, slow swell
    pad_notes = [110.0, 164.81, 220.0, 246.94, 277.18, 329.63]
    for i, f in enumerate(pad_notes):
        det = 1.0 + (0.0015 if i % 2 else -0.0015)
        env = 0.5 + 0.5 * np.sin(2 * np.pi * t / 30.0 + i * 1.1)
        out += 0.10 * env * np.sin(2 * np.pi * f * det * t)
        out += 0.05 * env * np.sin(2 * np.pi * f * 2.0 * t + 0.7)
    # slow shimmer: filtered noise via summed sines
    for f in (523.25, 783.99, 1046.5):
        out += 0.012 * np.sin(2 * np.pi * f * t + np.sin(2 * np.pi * t / 7.0) * 2)
    # chimes at each shot boundary (pentatonic)
    chime = [440.0, 523.25, 659.25, 880.0, 1046.5, 1318.5, 784.0, 987.77]
    for s_idx in range(8):
        t0 = s_idx * SHOT_LEN + 0.4
        f = chime[s_idx]
        idx = np.arange(int(sr * 3.0))
        tt = idx / sr
        env = np.exp(-tt * 1.6)
        start = int(t0 * sr)
        seg = 0.22 * env * np.sin(2 * np.pi * f * tt)
        seg += 0.10 * env * np.sin(2 * np.pi * f * 2.0 * tt)
        end = min(n, start + len(seg))
        out[start:end] += seg[: end - start]
    # master fade in/out
    fade = np.minimum(1.0, t / 2.0) * np.minimum(1.0, (DUR - t) / 3.0)
    out *= fade
    out *= 0.85 / max(1e-6, np.max(np.abs(out)))
    stereo = np.stack([out, out * 0.96], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print("audio:", path, os.path.getsize(path), "bytes")


# ---------------------------------------------------------------- main

def main():
    os.makedirs(FRAMES_DIR, exist_ok=True)
    fade = 0.45  # crossfade seconds at each shot boundary
    for i in range(NFRAMES):
        t = i / FPS
        shot = min(7, int(t / SHOT_LEN))
        lt = t - shot * SHOT_LEN
        img = render_shot(shot, lt, t)
        # crossfade into the next shot near the boundary
        if shot < 7 and lt > SHOT_LEN - fade:
            nxt = render_shot(shot + 1, lt - SHOT_LEN + fade, t)
            a = (lt - (SHOT_LEN - fade)) / fade
            img = Image.blend(img.convert("RGB"), nxt.convert("RGB"), a).convert("RGBA")
        img.convert("RGB").save(os.path.join(FRAMES_DIR, "f%04d.png" % i))
        if i % 120 == 0:
            print("frame", i, "/", NFRAMES, flush=True)
    print("frames done")
    make_audio(os.path.join(HERE, "audio.wav"))
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-framerate", str(FPS), "-i", os.path.join(FRAMES_DIR, "f%04d.png"),
        "-i", os.path.join(HERE, "audio.wav"),
        "-vf", "scale=1080:1920:flags=lanczos",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        os.path.join(HERE, "video.mp4"),
    ]
    subprocess.run(cmd, check=True)
    print("video:", os.path.join(HERE, "video.mp4"),
          os.path.getsize(os.path.join(HERE, "video.mp4")), "bytes")


if __name__ == "__main__":
    main()
