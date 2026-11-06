"""Caption animasi untuk render (ASS / libass).

Satu gaya = font + warna + animasi. Template adalah gaya siap pakai
(Hormozi, Typewriter, Karaoke, ...). Gaya "static" meniru caption biasa.

Waktu tiap kata DIPERKIRAKAN dari panjang huruf di dalam segmen (Whisper di sini
hanya memberi waktu per segmen). Cukup rapi untuk efek per kata, tapi bukan
waktu kata yang persis.
"""

import re
from pathlib import Path

CANVAS_W = 1080
CANVAS_H = 1920

ANIMATIONS = ("static", "hormozi", "pop", "karaoke", "typewriter", "fade", "neon", "box")
CASES = ("upper", "lower", "none")
POSITIONS = ("auto", "top", "middle", "bottom")
POSITION_Y = {"top": 420, "middle": 960, "bottom": 1420}

# Batas keras: satu caption maksimal dua baris. Teks dipecah menjadi beberapa
# caption (bukan dipotong) agar tidak ada kata yang hilang.
MAX_CAPTION_LINES = 2

FONT_EXTENSIONS = (".ttf", ".otf")

# Nilai bawaan tiap gaya. Frontend punya salinan yang sama (dicek oleh tes).
DEFAULT_STYLE = {
    "animation": "static", "font": "Arial", "size": 64, "bold": True, "italic": False,
    "case": "none", "color": "#FFFFFF", "highlight": "#FFE600", "outline_color": "#000000",
    "outline": 6, "shadow": 0, "box_color": "#000000", "box_opacity": 70,
    "words": 4, "spacing": 0, "position": "auto", "offset_y": 0,
}

TEMPLATES = {
    "classic": {"label": "Classic", "style": {}},
    "hormozi": {"label": "Alex Hormozi", "style": {
        "animation": "hormozi", "font": "Arial Black", "size": 88, "bold": False, "case": "upper",
        "color": "#FFFFFF", "highlight": "#FFE600", "outline": 9, "words": 3, "position": "middle"}},
    "typewriter": {"label": "Aesthetic Typewriter", "style": {
        "animation": "typewriter", "font": "American Typewriter", "size": 62, "bold": False, "case": "lower",
        "color": "#F5F0E6", "outline": 3, "shadow": 3, "words": 6, "spacing": 1}},
    "karaoke": {"label": "Karaoke", "style": {
        "animation": "karaoke", "font": "Arial Rounded MT Bold", "size": 70, "bold": False,
        "color": "#FFFFFF", "highlight": "#00E5FF", "outline": 7, "words": 4}},
    "pop": {"label": "Pop Bounce", "style": {
        "animation": "pop", "font": "Impact", "size": 120, "bold": False, "case": "upper",
        "color": "#FFFFFF", "highlight": "#FF3D71", "outline": 10, "words": 1, "position": "middle"}},
    "minimal": {"label": "Minimal Fade", "style": {
        "animation": "fade", "font": "Helvetica Neue", "size": 58, "bold": False, "case": "lower",
        "color": "#FFFFFF", "outline": 2, "shadow": 4, "words": 5, "spacing": 2}},
    "neon": {"label": "Neon Glow", "style": {
        "animation": "neon", "font": "Futura", "size": 74, "bold": True, "case": "upper",
        "color": "#FFFFFF", "highlight": "#FF2BD6", "outline": 4, "words": 3}},
    "box": {"label": "Box Highlight", "style": {
        "animation": "box", "font": "Arial", "size": 66, "bold": True, "case": "none",
        "color": "#FFFFFF", "highlight": "#FFE600", "box_color": "#000000", "box_opacity": 75,
        "outline": 14, "words": 3}},
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_FONT = re.compile(r"^[\w .'()\-]{1,60}$")


def _num(raw, key, lo, hi, default, integer=True):
    value = raw.get(key, default)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Pengaturan caption '{key}' harus angka.")
    if not (lo <= value <= hi):
        raise ValueError(f"Pengaturan caption '{key}' harus antara {lo} dan {hi}.")
    return int(round(value)) if integer else value


def _color(raw, key, default):
    value = raw.get(key, default)
    if not isinstance(value, str) or not _HEX.match(value):
        raise ValueError(f"Warna caption '{key}' harus berbentuk #RRGGBB.")
    return value.upper()


def normalize_style(raw):
    """Validasi gaya dari klien. Field kosong memakai bawaan; nilai salah -> ValueError."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Gaya caption harus berupa objek.")
    merged = {**DEFAULT_STYLE, **{k: v for k, v in raw.items() if v is not None}}

    animation = merged["animation"]
    if animation not in ANIMATIONS:
        raise ValueError("Animasi caption tidak dikenal: " + ", ".join(ANIMATIONS) + ".")
    case = merged["case"]
    if case not in CASES:
        raise ValueError("Huruf caption harus: upper, lower, atau none.")
    position = merged["position"]
    if position not in POSITIONS:
        raise ValueError("Posisi caption harus: auto, top, middle, atau bottom.")
    font = merged["font"]
    if not isinstance(font, str) or not _FONT.match(font.strip()):
        raise ValueError("Nama font tidak valid (huruf, angka, spasi, titik, tanda hubung saja).")

    return {
        "animation": animation,
        "font": font.strip(),
        "size": _num(merged, "size", 24, 160, 64),
        "bold": bool(merged["bold"]),
        "italic": bool(merged["italic"]),
        "case": case,
        "color": _color(merged, "color", "#FFFFFF"),
        "highlight": _color(merged, "highlight", "#FFE600"),
        "outline_color": _color(merged, "outline_color", "#000000"),
        "outline": _num(merged, "outline", 0, 20, 6),
        "shadow": _num(merged, "shadow", 0, 12, 0),
        "box_color": _color(merged, "box_color", "#000000"),
        "box_opacity": _num(merged, "box_opacity", 0, 100, 70),
        "words": _num(merged, "words", 1, 8, 4),
        "spacing": _num(merged, "spacing", 0, 12, 0),
        "position": position,
        "offset_y": _num(merged, "offset_y", -400, 400, 0),
    }


def template_style(template_id):
    """Gaya lengkap sebuah template (bawaan + perubahan template)."""
    if template_id not in TEMPLATES:
        raise ValueError("Template caption tidak dikenal.")
    return normalize_style({**DEFAULT_STYLE, **TEMPLATES[template_id]["style"]})


# ---------------------------------------------------------------- ASS helpers
def ass_time(seconds):
    cs = max(0, round(float(seconds) * 100))
    hours, rest = divmod(cs, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, cent = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cent:02d}"


def ass_color(hex_color, alpha=0):
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _tag_color(hex_color):
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H{b}{g}{r}&".upper()


def _clean(text, case):
    text = str(text or "")
    text = text.replace("{", "").replace("}", "").replace("\\", "")
    text = re.sub(r"\s+", " ", text).strip()
    if case == "upper":
        text = text.upper()
    elif case == "lower":
        text = text.lower()
    return text


def _word_times(words, start, end):
    """Bagi waktu [start, end] ke tiap kata menurut panjang huruf (jeda kecil setelah tanda baca)."""
    weights = []
    for word in words:
        weight = max(len(re.sub(r"\W", "", word)), 2) + 0.6
        if word and word[-1] in ".,!?;:…":
            weight += 1.5
        weights.append(weight)
    total = sum(weights) or 1.0
    span = max(end - start, 0.05)
    out, cursor = [], start
    for word, weight in zip(words, weights):
        slot = span * weight / total
        out.append((word, cursor, cursor + slot))
        cursor += slot
    if out:
        out[-1] = (out[-1][0], out[-1][1], end)
    return out


def _chunks(timed, size, style, max_lines=MAX_CAPTION_LINES):
    """Kelompokkan kata; kelompok tidak melewati akhir kalimat, jumlah kata, atau
    batas baris (maksimal `max_lines` baris per caption)."""
    result, current = [], []
    for item in timed:
        current.append(item)
        ends_sentence = item[0] and item[0][-1] in ".!?…"
        text = " ".join(word for word, _, _ in current)
        if len(_lines_for(text, style)) > max_lines and len(current) > 1:
            # Kata terakhir tidak muat dalam batas baris: tutup caption lalu mulai baru.
            current.pop()
            result.append(current)
            current = [item]
        if len(current) >= size or ends_sentence:
            if current:
                result.append(current)
            current = []
    if current:
        result.append(current)
    return result


def _lines_for(text, style):
    """Pecah teks menjadi baris berdasarkan perkiraan lebar huruf."""
    factor = 0.62 if style["case"] == "upper" else 0.55
    if style["bold"]:
        factor += 0.04
    max_chars = max(8, int((CANVAS_W - 180) / (factor * style["size"] + style["spacing"])))
    words, lines, line = text.split(" "), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if len(trial) > max_chars and line:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def _wrap(text, style):
    """Gabungkan baris dengan `\\N`. WrapStyle 2 membuat libass memakai batas ini saja."""
    return r"\N".join(_lines_for(text, style))


def _position_y(style, caption_y):
    base = caption_y if style["position"] == "auto" else POSITION_Y[style["position"]]
    return int(min(max(base + style["offset_y"], 200), 1720))


def _style_line(style):
    karaoke = style["animation"] == "karaoke"
    box = style["animation"] == "box"
    primary = style["highlight"] if karaoke else style["color"]
    secondary = style["color"] if karaoke else style["highlight"]
    if box:
        outline_colour = ass_color(style["box_color"], int(round(255 * (1 - style["box_opacity"] / 100))))
        border_style, outline = 3, style["outline"]
    else:
        outline_colour = ass_color(style["outline_color"])
        border_style, outline = 1, style["outline"]
    return (
        f"Style: Default,{style['font']},{style['size']},{ass_color(primary)},{ass_color(secondary)},"
        f"{outline_colour},&H64000000,{-1 if style['bold'] else 0},{-1 if style['italic'] else 0},0,0,"
        f"100,100,{style['spacing']},0,{border_style},{outline},{style['shadow']},5,90,90,0,1"
    )


def _dialogue(start, end, text, layer=0):
    return f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{text}"


# ------------------------------------------------------------ pembuat animasi
def _events_static(style, timed_chunks, y):
    pos = f"{{\\an5\\pos(540,{y})}}"
    return [_dialogue(c[0][1], c[-1][2], pos + _wrap(" ".join(w for w, _, _ in c), style)) for c in timed_chunks]


def _events_hormozi(style, timed_chunks, y):
    events = []
    pos = f"{{\\an5\\pos(540,{y})}}"
    for chunk in timed_chunks:
        for index, (_, w_start, w_end) in enumerate(chunk):
            next_start = chunk[index + 1][1] if index + 1 < len(chunk) else w_end
            parts = []
            for j, (word, _, _) in enumerate(chunk):
                if j == index:
                    parts.append(
                        f"{{\\1c{_tag_color(style['highlight'])}\\t(0,70,\\fscx118\\fscy118)"
                        f"\\t(70,150,\\fscx100\\fscy100)}}{word}{{\\r}}"
                    )
                else:
                    parts.append(word)
            events.append(_dialogue(w_start, max(next_start, w_start + 0.05), pos + _wrap_marked(parts, chunk, style)))
    return events


def _wrap_marked(parts, chunk, style):
    """Sama seperti _wrap, tetapi pada bagian yang sudah memuat tag (pecah berdasarkan kata asli)."""
    plain = " ".join(w for w, _, _ in chunk)
    wrapped = _wrap(plain, style)
    if r"\N" not in wrapped:
        return " ".join(parts)
    breaks, count = set(), 0
    for line in wrapped.split(r"\N")[:-1]:
        count += len(line.split(" "))
        breaks.add(count)
    out = []
    for i, part in enumerate(parts, start=1):
        out.append(part)
        if i < len(parts):
            out.append(r"\N" if i in breaks else " ")
    return "".join(out)


def _events_pop(style, timed_chunks, y):
    events = []
    for index, chunk in enumerate(timed_chunks):
        color = style["highlight"] if index % 2 else style["color"]
        tags = (
            f"{{\\an5\\pos(540,{y})\\1c{_tag_color(color)}\\fscx35\\fscy35\\fad(40,0)"
            f"\\t(0,110,\\fscx120\\fscy120)\\t(110,200,\\fscx100\\fscy100)}}"
        )
        events.append(_dialogue(chunk[0][1], chunk[-1][2], tags + _wrap(" ".join(w for w, _, _ in chunk), style)))
    return events


def _events_karaoke(style, timed_chunks, y):
    events = []
    for chunk in timed_chunks:
        total_cs = max(1, round((chunk[-1][2] - chunk[0][1]) * 100))
        used, syllables = 0, []
        for index, (word, w_start, w_end) in enumerate(chunk):
            cs = max(1, round((w_end - w_start) * 100))
            if index == len(chunk) - 1:
                cs = max(1, total_cs - used)
            used += cs
            syllables.append(f"{{\\kf{cs}}}{word}")
        wrapped = _wrap_marked(syllables, chunk, style)
        events.append(_dialogue(chunk[0][1], chunk[-1][2], f"{{\\an5\\pos(540,{y})}}" + wrapped))
    return events


def _events_typewriter(style, timed_chunks, y):
    """Huruf muncul satu per satu. Sisa teks tetap ada tapi transparan, jadi tata letak tidak bergeser."""
    events = []
    for chunk in timed_chunks:
        text = _wrap(" ".join(w for w, _, _ in chunk), style)
        c_start, c_end = chunk[0][1], chunk[-1][2]

        # "\\N" (garis baru) tidak boleh ikut diketik.
        skip, k = set(), 0
        while k < len(text):
            if text[k] == "\\" and text[k + 1:k + 2] == "N":
                skip.update((k, k + 1))
                k += 2
            else:
                k += 1
        letters = [i for i, ch in enumerate(text) if ch != " " and i not in skip]
        if not letters:
            continue

        typing_span = max(0.2, min((c_end - c_start) * 0.7, len(letters) * 0.09))
        step = typing_span / len(letters)
        for n, index in enumerate(letters):
            shown, rest = text[: index + 1], text[index + 1:]
            t0 = c_start + n * step
            last = n == len(letters) - 1
            t1 = c_end if last else c_start + (n + 1) * step
            fade = "\\fad(0,180)" if last and t1 - t0 >= 0.3 else ""
            body = shown + ("{\\alpha&HFF&}" + rest if rest else "")
            events.append(_dialogue(t0, max(t1, t0 + 0.02), f"{{\\an5\\pos(540,{y}){fade}}}" + body))
    return events


def _events_fade(style, timed_chunks, y):
    events = []
    for chunk in timed_chunks:
        tags = f"{{\\an5\\move(540,{y + 16},540,{y},0,220)\\fad(200,200)}}"
        events.append(_dialogue(chunk[0][1], chunk[-1][2], tags + _wrap(" ".join(w for w, _, _ in chunk), style)))
    return events


def _events_neon(style, timed_chunks, y):
    events = []
    glow = _tag_color(style["highlight"])
    for chunk in timed_chunks:
        text = _wrap(" ".join(w for w, _, _ in chunk), style)
        pos = f"\\an5\\pos(540,{y})"
        events.append(_dialogue(chunk[0][1], chunk[-1][2],
                                f"{{{pos}\\bord12\\3c{glow}\\1c{glow}\\blur12\\fad(120,120)}}{text}", layer=0))
        events.append(_dialogue(chunk[0][1], chunk[-1][2],
                                f"{{{pos}\\bord{max(style['outline'], 1)}\\3c{glow}\\blur1\\fad(120,120)}}{text}", layer=1))
    return events


def _events_box(style, timed_chunks, y):
    events = []
    pos = f"{{\\an5\\pos(540,{y})}}"
    hl_box = _tag_color(style["highlight"])
    for chunk in timed_chunks:
        for index, (_, w_start, w_end) in enumerate(chunk):
            next_start = chunk[index + 1][1] if index + 1 < len(chunk) else w_end
            parts = []
            for j, (word, _, _) in enumerate(chunk):
                if j == index:
                    parts.append(f"{{\\3c{hl_box}\\1c&H000000&}}{word}{{\\r}}")
                else:
                    parts.append(word)
            events.append(_dialogue(w_start, max(next_start, w_start + 0.05), pos + _wrap_marked(parts, chunk, style)))
    return events


_BUILDERS = {
    "static": _events_static, "hormozi": _events_hormozi, "pop": _events_pop, "karaoke": _events_karaoke,
    "typewriter": _events_typewriter, "fade": _events_fade, "neon": _events_neon, "box": _events_box,
}


def build_ass(segments, style, clip_start, clip_end, duration, caption_y):
    """Bangun isi file ASS. Mengembalikan (teks_ass, jumlah_event). `style` hasil normalize_style."""
    y = _position_y(style, caption_y)
    chunk_size = 9999 if style["animation"] == "static" else style["words"]
    all_events = []
    for segment in segments:
        try:
            original_start = float(segment.get("start", 0))
            original_end = float(segment.get("end", 0))
        except (TypeError, ValueError):
            continue
        if original_end <= clip_start or original_start >= clip_end:
            continue
        start = max(0.0, original_start - clip_start)
        end = min(float(duration), original_end - clip_start)
        text = _clean(segment.get("text", ""), style["case"])
        if not text or end <= start:
            continue
        timed = _word_times(text.split(" "), start, end)
        all_events.extend(_BUILDERS[style["animation"]](style, _chunks(timed, chunk_size, style), y))

    header = "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {CANVAS_W}", f"PlayResY: {CANVAS_H}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        _style_line(style), "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])
    return header + "\n" + "\n".join(all_events) + "\n", len(all_events)


# --------------------------------------------------------------- font khusus
def list_custom_fonts(fonts_dir):
    """Font .ttf/.otf yang diletakkan pengguna di folder fonts. [{file, family}]"""
    fonts_dir = Path(fonts_dir)
    if not fonts_dir.is_dir():
        return []
    found = []
    try:
        from PIL import ImageFont
    except Exception:
        ImageFont = None
    for path in sorted(fonts_dir.iterdir()):
        if path.suffix.lower() not in FONT_EXTENSIONS or not path.is_file():
            continue
        family = path.stem
        if ImageFont is not None:
            try:
                family = ImageFont.truetype(str(path), 20).getname()[0] or family
            except Exception:
                continue  # file font rusak: lewati
        found.append({"file": path.name, "family": family})
    return found


# ------------------------------------------------- deteksi font pengganti (libass)
_FONTSELECT = re.compile(
    r"fontselect: \((?P<req>.*?), (?P<weight>-?\d+), (?P<italic>-?\d+)\) -> "
    r"(?P<file>.*?), (?P<index>-?\d+), (?P<ps>[^\n]*)"
)


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def check_font_fallback(log_text, requested):
    """Peringatan jika libass memakai font lain dari yang diminta; None jika cocok / tidak ada info.

    Dibaca dari log FFmpeg: 'fontselect: (diminta, bobot, miring) -> file, indeks, nama_ps'.
    """
    want = _norm(requested)
    if not want:
        return None
    for match in _FONTSELECT.finditer(log_text or ""):
        if _norm(match.group("req")) != want:
            continue
        chosen = _norm(match.group("ps"))
        stem = _norm(Path(match.group("file")).stem)
        if want in chosen or want in stem:
            return None
        shown = match.group("ps").strip() or Path(match.group("file")).name
        return (
            f"Font '{requested}' tidak ditemukan di komputer ini, jadi dipakai font pengganti ({shown}). "
            "Pasang fontnya, atau taruh file .ttf/.otf di folder backend/fonts."
        )
    return None
