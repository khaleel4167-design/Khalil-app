"""
رسم الخلفية وبطاقة التاريخ — نفس تصميم نسخة الأندرويد.
نرسم بدقة مضاعفة ونصغّر عشان الحواف تطلع ناعمة.
"""
import math
import random
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features

from . import hijri
from .resources import font_path
from .settings import Style, photo_file

RAQM = features.check("raqm")
try:  # احتياط لو ما توفّر محرك تشكيل الحروف
    import arabic_reshaper  # type: ignore
    from bidi.algorithm import get_display  # type: ignore
except Exception:  # pragma: no cover
    arabic_reshaper = None


def rgb(h: int):
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255)


@dataclass
class Theme:
    name: str
    top: int
    mid: int
    bottom: int
    text: int
    accent: int
    stars: bool
    pattern: bool
    glass: bool = False


THEMES = [
    Theme("ليل", 0x0A0F24, 0x18224A, 0x3B2C5E, 0xF5EBD7, 0xE8C77A, True, False),
    Theme("زمرد", 0x0B2E25, 0x134A3B, 0x1F6B52, 0xF6EBD0, 0xE3BE6E, False, True),
    Theme("رمل", 0xF6E9D0, 0xE8CFA5, 0xCFA672, 0x3E2A18, 0x8C5E26, False, True),
    Theme("ورد", 0xF8E1DE, 0xE8B9BC, 0xB9808C, 0x452330, 0x8E4A5A, False, False),
    Theme("زجاجي", 0x0A0F24, 0x18224A, 0x3B2C5E, 0xFFFFFF, 0xF0D08A, True, False, glass=True),
]

FONTS = [
    ("نسخ", "amiri_bold.ttf"),
    ("رقعة", "aref_ruqaa_bold.ttf"),
    ("كوفي", "reem_kufi.ttf"),
    ("حديث", "tajawal_bold.ttf"),
]
# خطوط فيها أشكال الحروف الجاهزة (لو ما فيه تشكيل)
_FALLBACK_FONT = "amiri_bold.ttf"

SS = 2  # دقة الرسم المضاعفة


def theme_of(s: Style) -> Theme:
    return THEMES[s.theme] if 0 <= s.theme < len(THEMES) else THEMES[-1]


# ------------------------------------------------------------------ أدوات

def _gradient(w: int, h: int, colors, stops, x0, y0, x1, y1) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = x1 - x0, y1 - y0
    t = ((xx - x0) * dx + (yy - y0) * dy) / max(dx * dx + dy * dy, 1e-6)
    t = np.clip(t, 0, 1)
    out = np.zeros((h, w, 3), np.float32)
    cols = [np.array(rgb(c), np.float32) for c in colors]
    for ch in range(3):
        out[..., ch] = np.interp(t, stops, [c[ch] for c in cols])
    return Image.fromarray(out.astype(np.uint8), "RGB").convert("RGBA")


def _star8(cx, cy, r):
    pts = []
    for k in range(2):
        a0 = math.pi / 4 * k
        pts.append([(cx + r * math.cos(a0 + math.pi / 2 * i), cy + r * math.sin(a0 + math.pi / 2 * i))
                    for i in range(4)])
    return pts


def _draw_star8(d: ImageDraw.ImageDraw, cx, cy, r, fill):
    for sq in _star8(cx, cy, r):
        d.polygon(sq, fill=fill)


def _stars(img: Image.Image, seed: int, accent: int, count: int):
    w, h = img.size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rnd = random.Random(seed)
    for _ in range(count):
        x, y = rnd.random() * w, rnd.random() * h
        r = (0.4 + rnd.random() * 1.6) * w / 1080 * 2
        col = rgb(accent) if rnd.randrange(6) == 0 else (255, 255, 255)
        a = 40 + rnd.randrange(150)
        d.ellipse((x - r, y - r, x + r, y + r), fill=col + (a,))
    img.alpha_composite(layer)


def _pattern(img: Image.Image, color: int):
    w, h = img.size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    step = w / 6
    lw = max(1, round(w / 540))
    row, y = 0, 0.0
    while y < h + step:
        x = 0.0 if row % 2 == 0 else step / 2
        while x < w + step:
            for sq in _star8(x, y, step * 0.32):
                d.polygon(sq, outline=rgb(color) + (0x0E,), width=lw)
            x += step
        y += step * 0.866
        row += 1
    img.alpha_composite(layer)


def _font(file: str, size: float) -> ImageFont.FreeTypeFont:
    layout = ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC
    return ImageFont.truetype(str(font_path(file)), max(1, int(round(size))), layout_engine=layout)


def _prep(text: str) -> str:
    if RAQM or arabic_reshaper is None:
        return text
    return get_display(arabic_reshaper.reshape(text))


class _Writer:
    """يكتب نص عربي في خانة، ويصغّره لو ما وسع."""

    def __init__(self, img: Image.Image, font_file: str, shadow: bool):
        self.img = img
        self.file = font_file if RAQM else _FALLBACK_FONT
        self.shadow = shadow

    def put(self, text, size, color, x, top, slot, max_w, anchor="mm", alpha=255):
        text = _prep(text)
        f = _font(self.file, size)
        tw = f.getlength(text)
        if tw > max_w:
            f = _font(self.file, size * max_w / tw)
        y = top + slot / 2
        kw = {"font": f, "anchor": anchor}
        if RAQM:
            kw["direction"] = "rtl"
            kw["language"] = "ar"
        if self.shadow:
            sh = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((x, y + f.size * 0.02), text, fill=(0, 0, 0, 0x66), **kw)
            sh = sh.filter(ImageFilter.GaussianBlur(f.size * 0.06))
            self.img.alpha_composite(sh)
        ImageDraw.Draw(self.img).text((x, y), text, fill=rgb(color) + (alpha,), **kw)


def _rounded_mask(size, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), r, fill=255)
    return m


# ------------------------------------------------------------------ البطاقة

def render_card(s: Style, day: hijri.DayInfo, width: int) -> Image.Image:
    t = theme_of(s)
    font_file = FONTS[s.font][1] if 0 <= s.font < len(FONTS) else FONTS[0][1]
    big = s.card_size == 1
    extra = s.extra_text.strip()
    d = lambda n: hijri.digits(n, s.arabic_digits)  # noqa: E731

    w = width * SS
    if big and s.dates == 0:
        h = w * (0.46 if not extra else 0.54)
    elif big:
        h = w * 0.34
    elif s.dates == 0:
        h = w * (0.2 if not extra else 0.27)
    else:
        h = w * (0.14 if not extra else 0.21)
    h = int(h)
    r = w * 0.06

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if t.glass:
        ImageDraw.Draw(img).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=(0, 0, 0, 0x52),
                                              outline=(255, 255, 255, 0x55), width=max(1, int(w * 0.003)))
    else:
        bg = _gradient(w, h, [t.top, t.mid, t.bottom], [0, 0.6, 1], w, 0, 0, h)
        if t.stars:
            _stars(bg, zlib.crc32(day.key.encode()), t.accent, 50)
        if t.pattern:
            _pattern(bg, t.text)
        img.paste(bg, (0, 0), _rounded_mask((w, h), r))

    wr = _Writer(img, font_file, shadow=t.glass)
    draw = ImageDraw.Draw(img)
    accent = rgb(t.accent) + (255,)
    hij = f"{d(day.hijri_day)} {day.hijri_month} {d(day.hijri_year)} هـ"
    greg = f"{d(day.greg_day)} {day.greg_month} {d(day.greg_year)} م"

    if not big:
        lines = []
        if s.dates == 0:
            lines += [(f"{day.day_name} {hij}", w * 0.06, t.text, 255), (greg, w * 0.045, t.text, 0xD0)]
        elif s.dates == 1:
            lines += [(f"{day.day_name} {hij}", w * 0.06, t.text, 255)]
        else:
            lines += [(f"{day.day_name} {greg}", w * 0.06, t.text, 255)]
        if extra:
            lines.append((extra, w * 0.042, t.accent, 255))
        slots = [ln[1] * 1.5 for ln in lines]
        y = h / 2 - sum(slots) / 2
        for (text, size, col, a), slot in zip(lines, slots):
            wr.put(text, size, col, w / 2, y, slot, w * 0.8, alpha=a)
            y += slot
        _draw_star8(draw, w * 0.05, h / 2, w * 0.014, accent)
        _draw_star8(draw, w * 0.95, h / 2, w * 0.014, accent)
        return img.resize((width, h // SS), Image.LANCZOS)

    if s.dates == 0:
        top_slot = h * 0.17
        wr.put(day.day_name, w * 0.05, t.accent, w / 2, h * 0.03, top_slot, w * 0.6)
        col_top = h * 0.03 + top_slot
        col_h = (h - col_top - h * 0.05) if not extra else (h - col_top - h * 0.17)

        def column(cx, num, month, year):
            wr.put(d(num), col_h * 0.5, t.text, cx, col_top, col_h * 0.52, w * 0.4)
            wr.put(month, col_h * 0.15, t.text, cx, col_top + col_h * 0.52, col_h * 0.24, w * 0.4)
            wr.put(year, col_h * 0.11, t.text, cx, col_top + col_h * 0.76, col_h * 0.22, w * 0.4, alpha=0xC0)

        column(w * 0.74, day.hijri_day, day.hijri_month, f"{d(day.hijri_year)} هـ")
        column(w * 0.26, day.greg_day, day.greg_month, f"{d(day.greg_year)} م")
        mid = col_top + col_h / 2
        lw = max(1, int(w * 0.003))
        sep = rgb(t.accent) + (0x90,)
        draw.line((w / 2, col_top + col_h * 0.1, w / 2, mid - w * 0.03), fill=sep, width=lw)
        draw.line((w / 2, mid + w * 0.03, w / 2, col_top + col_h * 0.9), fill=sep, width=lw)
        _draw_star8(draw, w / 2, mid, w * 0.016, accent)
        if extra:
            wr.put(extra, w * 0.045, t.accent, w / 2, col_top + col_h, h * 0.14, w * 0.85)
        return img.resize((width, h // SS), Image.LANCZOS)

    # كبيرة بتقويم واحد: الرقم يمين والتفاصيل جنبه
    is_h = s.dates == 1
    pad = h * 0.14
    right = w - pad
    num_text = d(day.hijri_day if is_h else day.greg_day)
    nf = _font(wr.file, h * 0.62)
    num_w = max(nf.getlength(_prep(num_text)), h * 0.45)
    wr.put(num_text, h * 0.62, t.accent, right - num_w / 2, 0, h, num_w * 1.2)
    sx = right - num_w - pad * 0.7
    draw.line((sx, h * 0.2, sx, h * 0.8), fill=rgb(t.accent) + (0x80,), width=max(1, int(w * 0.003)))
    text_right = sx - pad * 0.7
    max_w = text_right - pad - h * 0.2
    lines = [
        (f"{day.day_name}، {day.hijri_month if is_h else day.greg_month}", h * 0.2, t.text, 255),
        (f"{d(day.hijri_year)} هـ" if is_h else f"{d(day.greg_year)} م", h * 0.13, t.text, 0xC8),
    ]
    if extra:
        lines.append((extra, h * 0.12, t.accent, 255))
    slots = [ln[1] * 1.45 for ln in lines]
    y = h / 2 - sum(slots) / 2
    for (text, size, col, a), slot in zip(lines, slots):
        wr.put(text, size, col, text_right, y, slot, max_w, anchor="rm", alpha=a)
        y += slot
    _draw_star8(draw, pad + h * 0.08, h / 2, h * 0.07, accent)
    return img.resize((width, h // SS), Image.LANCZOS)


# ------------------------------------------------------------------ الخلفية كاملة

def _photo(w: int, h: int) -> Image.Image | None:
    p: Path = photo_file()
    if not p.exists() or p.stat().st_size == 0:
        return None
    try:
        im = Image.open(p)
        im = ImageOps.exif_transpose(im).convert("RGB")
        return ImageOps.fit(im, (w, h), Image.LANCZOS).convert("RGBA")
    except Exception:
        return None


def render_wallpaper(s: Style, day: hijri.DayInfo, w: int, h: int) -> Image.Image:
    t = theme_of(s)
    bg = _photo(w, h) if s.use_photo else None
    if bg is None:
        bg = _gradient(w, h, [t.top, t.mid, t.bottom], [0, 0.55, 1], 0, 0, 0, h)
        if t.stars:
            _stars(bg, zlib.crc32(day.key.encode()), t.accent, 140 if h > w else 220)
        if t.pattern:
            _pattern(bg, t.text)

    # عرض البطاقة: على الجوال 88٪، وعلى شاشة الكمبيوتر العريضة أصغر
    cw = int(min(w * 0.88, h * 0.62))
    card = render_card(s, day, cw)
    margin = w * 0.06
    if s.pos_x == 0:
        left = w - margin - cw
    elif s.pos_x == 2:
        left = margin
    else:
        left = (w - cw) / 2
    top = h * s.pos_y - card.height / 2
    top = min(max(top, h * 0.04), h * 0.96 - card.height)
    left, top = int(left), int(top)

    if not theme_of(s).glass:
        sh = Image.new("RGBA", bg.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle(
            (left, top + cw * 0.012, left + cw, top + card.height + cw * 0.012), cw * 0.06, fill=(0, 0, 0, 0x55))
        bg.alpha_composite(sh.filter(ImageFilter.GaussianBlur(cw * 0.025)))
    bg.alpha_composite(card, (left, top))
    return bg.convert("RGB")
