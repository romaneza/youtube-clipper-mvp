"""Badge "Source video" (ikon YouTube + nama channel) untuk video 9:16.

Badge digambar sebagai PNG transparan lalu ditempel FFmpeg di tengah atas.

Area aman (kanvas 1080x1920) dipilih agar tidak tertutup UI aplikasi:
- atas  : 270 px (Reels menutup sekitar 14% bagian atas; TikTok/Shorts lebih sedikit)
- kiri/kanan: 120 px
"""

import hashlib
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CANVAS_W = 1080
SAFE_TOP = 154
SAFE_SIDE = 120
MAX_CHARS = 60

FONT_SIZE = 40
PAD_X = 30
PAD_Y = 18
ICON_H = 44
GAP = 16
SS = 4  # supersampling untuk ikon agar tepinya halus

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def clean_text(text):
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_CHARS]


_notdef_cache = {}


def _glyph_image(font, ch):
    img = Image.new("L", (FONT_SIZE * 2, FONT_SIZE * 2), 0)
    ImageDraw.Draw(img).text((4, 4), ch, font=font, fill=255)
    return img


def _has_glyph(font, ch):
    """True jika font punya glyph asli untuk karakter (bukan kotak 'tofu' / kosong)."""
    if ch.isspace():
        return True
    try:
        glyph = _glyph_image(font, ch)
        if glyph.getbbox() is None:
            return False
        key = getattr(font, "path", None) or id(font)
        if key not in _notdef_cache:
            _notdef_cache[key] = _glyph_image(font, "\uffff").tobytes()
        return glyph.tobytes() != _notdef_cache[key]
    except Exception:
        return False


_fonts_cache = None


def _load_fonts():
    """Muat font sekali saja (dipakai ulang di semua panggilan)."""
    global _fonts_cache
    if _fonts_cache is not None:
        return _fonts_cache
    fonts = []
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                fonts.append(ImageFont.truetype(path, FONT_SIZE))
            except OSError:
                continue
    if not fonts:
        raise RuntimeError("Tidak ada font yang bisa dipakai untuk badge.")
    _fonts_cache = fonts
    return fonts


def _pick_font(text):
    """Font pertama yang mencakup semua karakter; jika tidak ada, buang karakter tak didukung."""
    fonts = _load_fonts()
    for font in fonts:
        if all(_has_glyph(font, ch) for ch in text):
            return font, text
    font = fonts[0]
    kept = "".join(ch for ch in text if _has_glyph(font, ch))
    return font, re.sub(r"\s+", " ", kept).strip()


def _youtube_icon(height):
    """Ikon YouTube (kotak merah membulat + segitiga putih), proporsi sekitar 10:7."""
    h = height * SS
    w = int(h * 10 / 7)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=int(h * 0.30), fill=(255, 0, 0, 255))
    tw, th = int(h * 0.40), int(h * 0.46)
    cx, cy = w // 2 + int(h * 0.03), h // 2
    d.polygon(
        [(cx - tw // 2, cy - th // 2), (cx - tw // 2, cy + th // 2), (cx + tw // 2, cy)],
        fill=(255, 255, 255, 255),
    )
    return img.resize((w // SS, h // SS), Image.LANCZOS)


def render_badge(text, icon=True):
    """Kembalikan gambar RGBA badge, atau None jika tidak ada teks yang bisa ditampilkan."""
    text = clean_text(text)
    if not text:
        return None
    font, text = _pick_font(text)
    if not text:
        return None

    icon_img = _youtube_icon(ICON_H) if icon else None
    icon_w = icon_img.width if icon_img else 0
    max_w = CANVAS_W - 2 * SAFE_SIDE
    max_text_w = max_w - 2 * PAD_X - (icon_w + GAP if icon_img else 0)

    ellipsis = "…" if _has_glyph(font, "…") else "..."
    shown = text
    if font.getlength(shown) > max_text_w:
        while len(shown) > 1 and font.getlength(shown.rstrip() + ellipsis) > max_text_w:
            shown = shown[:-1]
        shown = shown.rstrip() + ellipsis

    text_w = int(font.getlength(shown))
    asc, desc = font.getmetrics()
    text_h = asc + desc
    content_h = max(text_h, ICON_H if icon_img else 0)
    width = PAD_X * 2 + (icon_w + GAP if icon_img else 0) + text_w
    height = PAD_Y * 2 + content_h

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, width - 1, height - 1), radius=height // 2, fill=(0, 0, 0, 120))
    x = PAD_X
    if icon_img:
        img.alpha_composite(icon_img, (x, (height - icon_img.height) // 2))
        x += icon_w + GAP
    d.text((x, (height - text_h) // 2), shown, font=font, fill=(255, 255, 255, 255))
    return img


def make_badge(text, icon, directory):
    """Tulis PNG badge ke `directory` (di-cache per teks+ikon). Mengembalikan (path, y) atau None."""
    text = clean_text(text)
    if not text:
        return None
    key = hashlib.sha1(f"v1|{int(bool(icon))}|{text}".encode("utf-8")).hexdigest()[:12]
    path = Path(directory) / f"badge_{key}.png"
    if not path.exists():
        img = render_badge(text, icon)
        if img is None:
            return None
        tmp = path.with_suffix(".tmp.png")
        img.save(tmp, "PNG")
        tmp.replace(path)
    return str(path), SAFE_TOP
