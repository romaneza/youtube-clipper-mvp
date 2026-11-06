"""Layout renderer untuk output 9:16 (1080x1920).

Setiap layout = fungsi yang mengubah parameter menjadi filter_complex FFmpeg
dengan label output [vout]. Koordinat memakai pecahan 0..1 dari video sumber,
jadi tidak perlu tahu resolusi sumber.

Layout "center" sengaja TIDAK ada di sini: render lama tetap dipakai apa adanya.
"""

W, H = 1080, 1920

LAYOUTS = {
    "talking_head",      # satu orang, crop statis mengikuti focus_x
    "blur_landscape",    # video landscape utuh di tengah + latar blur
    "split_two",         # 2 speaker atas/bawah, crop tetap per orang
    "gaming_split",      # gameplay atas + facecam bawah (rasio bisa diatur)
    "gaming_overlay",    # gameplay penuh + facecam kecil mengambang
    "gaming_custom",     # gameplay & facecam diatur manual (area bebas posisi, rasio terkunci)
    "media_share",       # reaction: area mediashare (utuh) di atas + reaksi di bawah
}

# Rasio tinggi gameplay : facecam pada kanvas 9:16. Hanya 3 nilai yang diizinkan.
CUSTOM_RATIOS = {"70:30": 0.70, "65:35": 0.65, "60:40": 0.60}

# Rasio tinggi area mediashare : area reaksi pada kanvas 9:16.
MEDIA_RATIOS = {"30:70": 0.30, "35:65": 0.35, "40:60": 0.40, "50:50": 0.50, "60:40": 0.60}

def media_heights(ratio):
    """Tinggi kotak mediashare dan reaksi (px, kanvas 1080x1920)."""
    if ratio not in MEDIA_RATIOS:
        raise LayoutError("ratio harus salah satu dari: " + ", ".join(MEDIA_RATIOS) + ".")
    media_h = int(round(H * MEDIA_RATIOS[ratio] / 2)) * 2
    return media_h, H - media_h


def custom_heights(ratio):
    """Tinggi kotak gameplay dan facecam (px, kanvas 1080x1920) untuk satu rasio."""
    if ratio not in CUSTOM_RATIOS:
        raise LayoutError("ratio harus salah satu dari: " + ", ".join(CUSTOM_RATIOS) + ".")
    game_h = int(round(H * CUSTOM_RATIOS[ratio] / 2)) * 2
    return game_h, H - game_h


class LayoutError(ValueError):
    pass


def _num(params, key, default, lo=0.0, hi=1.0):
    value = params.get(key, default)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise LayoutError(f"Parameter '{key}' harus angka.")
    if not (lo <= value <= hi):
        raise LayoutError(f"Parameter '{key}' harus antara {lo} dan {hi}.")
    return value


def _region(params, key, default):
    """Region = {x, y, w, h} pecahan dari sumber. Divalidasi agar tetap di dalam frame."""
    r = params.get(key, default)
    if not isinstance(r, dict):
        raise LayoutError(f"Parameter '{key}' harus objek {{x,y,w,h}}.")
    out = {}
    for name in ("x", "y", "w", "h"):
        try:
            out[name] = float(r[name])
        except (KeyError, TypeError, ValueError):
            raise LayoutError(f"Region '{key}' butuh field numerik '{name}'.")
    if out["w"] < 0.05 or out["h"] < 0.05:
        raise LayoutError(f"Region '{key}' terlalu kecil.")
    if out["x"] < 0 or out["y"] < 0 or out["x"] + out["w"] > 1.0001 or out["y"] + out["h"] > 1.0001:
        raise LayoutError(f"Region '{key}' keluar dari frame.")
    return out


CORNERS = ("bottom_right", "bottom_left", "top_right", "top_left")


def _corner_region(corner, w=0.28, h=0.36, margin=0.02):
    """Perkiraan kotak facecam di salah satu sudut frame (hanya tebakan awal)."""
    if corner not in CORNERS:
        raise LayoutError(f"facecam_corner harus salah satu dari {', '.join(CORNERS)}.")
    x = margin if corner.endswith("left") else 1.0 - margin - w
    y = margin * 2 if corner.startswith("top") else 1.0 - margin * 2 - h
    return {"x": x, "y": y, "w": w, "h": h}


def _facecam(params):
    if "facecam" in params:
        return _region(params, "facecam", None)
    return _corner_region(params.get("facecam_corner", "bottom_right"))


def _avoid_facecam(game, face):
    """Geser jendela gameplay (horizontal) agar tidak memuat sisa facecam."""
    gx0, gx1 = game["x"], game["x"] + game["w"]
    fx0, fx1 = face["x"], face["x"] + face["w"]
    if gx1 <= fx0 or gx0 >= fx1:
        return game
    pad = 0.04  # jarak aman: perkiraan kotak facecam bisa sedikit lebih sempit dari aslinya
    target = fx1 + pad if face["x"] + face["w"] / 2 < 0.5 else fx0 - pad - game["w"]
    new_x = min(max(target, 0.0), 1.0 - game["w"])
    return {**game, "x": new_x}


def caption_y(name, params=None):
    """Posisi vertikal caption (px, kanvas 1920) agar tidak menimpa facecam / orang kedua."""
    params = params or {}
    if name == "split_two":
        return H // 2                      # tepat di garis pembagi
    if name == "media_share":
        media_h, face_h = media_heights(params.get("ratio"))
        if params.get("swap"):
            return face_h + 110            # reaksi di atas: caption di atas area mediashare
        return H - 500                     # mediashare di atas: caption di bagian bawah reaksi
    if name == "gaming_custom":
        game_h, face_h = custom_heights(params.get("ratio"))
        if params.get("swap"):
            return face_h + 110            # facecam di atas: caption tepat di bawah garis pembagi
        return max(200, game_h - 90)       # gameplay di atas: caption di dasar gameplay
    if name == "gaming_split":
        ratio = _num(params, "top_ratio", 0.70, 0.3, 0.8)
        top_h = int(round(H * ratio / 2)) * 2
        return max(200, top_h - 90)        # di dasar area gameplay
    if name == "gaming_overlay":
        return 1180                        # di atas facecam kecil
    return 1420                            # perilaku lama (center, talking_head, blur)


def _cover(label_in, region, tw, th, label_out):
    """Potong region lalu isi penuh kotak tw x th (tanpa distorsi)."""
    return (
        f"[{label_in}]crop=iw*{region['w']:.5f}:ih*{region['h']:.5f}:"
        f"iw*{region['x']:.5f}:ih*{region['y']:.5f},"
        f"scale={tw}:{th}:force_original_aspect_ratio=increase,"
        f"crop={tw}:{th},setsar=1[{label_out}]"
    )


def _contain(label_in, region, tw, th, label_out, blur=20):
    """Potong region lalu muat UTUH di kotak tw x th (tidak memotong isi), latar diburamkan.

    Dipakai untuk area mediashare: bingkai video yang ditonton harus tetap utuh,
    jadi sisa ruang diisi versi buram dari region yang sama.
    """
    radius = max(1, int(round(blur / 4)))
    return (
        f"[{label_in}]crop=iw*{region['w']:.5f}:ih*{region['h']:.5f}:"
        f"iw*{region['x']:.5f}:ih*{region['y']:.5f},split=2[{label_out}bg][{label_out}fg];"
        f"[{label_out}bg]scale={tw // 2}:{th // 2}:force_original_aspect_ratio=increase,"
        f"crop={tw // 2}:{th // 2},boxblur={radius}:2,scale={tw}:{th},setsar=1[{label_out}bg2];"
        f"[{label_out}fg]scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1[{label_out}fg2];"
        f"[{label_out}bg2][{label_out}fg2]overlay=(W-w)/2:(H-h)/2[{label_out}]"
    )

def _portrait_window(focus_x, aspect_w, aspect_h):
    """Region selebar 'aspect' penuh tinggi, berpusat di focus_x (bagian dari frame 16:9 umum).

    Dihitung sebagai pecahan lebar memakai asumsi sumber 16:9; scale/crop akhir
    menjaga hasil tetap benar walau sumber beda rasio.
    """
    src_aspect = 16 / 9
    w_frac = min(1.0, (aspect_w / aspect_h) / src_aspect)
    x = min(max(focus_x - w_frac / 2, 0.0), 1.0 - w_frac)
    return {"x": x, "y": 0.0, "w": w_frac, "h": 1.0}


def build_layout(name, params=None, src="0:v", out="vout", p=""):
    """Kembalikan string filter_complex.

    src = label input video, out = label output, p = prefix untuk label internal
    (agar beberapa layout bisa digabung dalam satu graph tanpa bentrok nama).
    """
    params = params or {}
    if name not in LAYOUTS:
        raise LayoutError(f"Layout '{name}' tidak dikenal.")

    def L(label):
        return f"{p}{label}"

    if name == "talking_head":
        focus_x = _num(params, "focus_x", 0.5)
        region = _portrait_window(focus_x, W, H)
        return _cover(src, region, W, H, out)

    if name == "blur_landscape":
        blur = _num(params, "blur", 20, 1, 60)
        # Blur dikerjakan di 1/4 resolusi lalu diperbesar: hasilnya nyaris sama
        # (latar memang buram) tapi render sekitar 2x lebih cepat.
        radius = max(1, int(round(blur / 4)))
        return (
            f"[{src}]split=2[{L('bgsrc')}][{L('fgsrc')}];"
            f"[{L('bgsrc')}]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,"
            f"crop={W // 4}:{H // 4},boxblur={radius}:2,"
            f"scale={W}:{H},setsar=1[{L('bg')}];"
            f"[{L('fgsrc')}]scale={W}:-2,setsar=1[{L('fg')}];"
            f"[{L('bg')}][{L('fg')}]overlay=(W-w)/2:(H-h)/2[{out}]"
        )

    if name == "split_two":
        left = {"x": 0.0, "y": 0.05, "w": 0.5, "h": 0.85}
        right = {"x": 0.5, "y": 0.05, "w": 0.5, "h": 0.85}
        if params.get("swap"):
            left, right = right, left
        top = _region(params, "top", left)
        bottom = _region(params, "bottom", right)
        half = H // 2
        return (
            f"[{src}]split=2[{L('a')}][{L('b')}];"
            + _cover(L("a"), top, W, half, L("t")) + ";"
            + _cover(L("b"), bottom, W, half, L("u")) + ";"
            + f"[{L('t')}][{L('u')}]vstack=inputs=2[{out}]"
        )

    if name == "media_share":
        media_h, face_h = media_heights(params.get("ratio"))
        media = _region(params, "media", None)
        face = _region(params, "face", None)
        fit = str(params.get("fit", "contain")).lower()
        if fit not in ("contain", "cover"):
            raise LayoutError("fit harus 'contain' atau 'cover'.")

        # swap = reaksi di atas, mediashare di bawah.
        face_on_top = bool(params.get("swap"))
        if face_on_top:
            top_region, top_h, top_is_media = face, face_h, False
            bottom_region, bottom_h, bottom_is_media = media, media_h, True
        else:
            top_region, top_h, top_is_media = media, media_h, True
            bottom_region, bottom_h, bottom_is_media = face, face_h, False

        def _build_part(src_label, region, height, out_label, is_media):
            if is_media and fit == "contain":
                return _contain(src_label, region, W, height, out_label)
            return _cover(src_label, region, W, height, out_label)

        top_graph = _build_part(L("f") if face_on_top else L("m"), top_region, top_h, L("t"), top_is_media)
        bottom_graph = _build_part(L("m") if face_on_top else L("f"), bottom_region, bottom_h, L("b"), bottom_is_media)
        return (
            f"[{src}]split=2[{L('m')}][{L('f')}];"
            + top_graph + ";"
            + bottom_graph + ";"
            + f"[{L('t')}][{L('b')}]vstack=inputs=2[{out}]"
        )

    if name == "gaming_custom":
        game_h, face_h = custom_heights(params.get("ratio"))
        game = _region(params, "gameplay", None)
        face = _region(params, "facecam", None)
        # Jika bentuk area tidak persis sama dengan kotak tujuan, _cover memotong
        # bagian tengahnya (tidak pernah memeras/mendistorsi gambar).
        if params.get("swap"):
            first, first_h, second, second_h = face, face_h, game, game_h
        else:
            first, first_h, second, second_h = game, game_h, face, face_h
        return (
            f"[{src}]split=2[{L('g')}][{L('f')}];"
            + _cover(L("g"), first, W, first_h, L("a1")) + ";"
            + _cover(L("f"), second, W, second_h, L("a2")) + ";"
            + f"[{L('a1')}][{L('a2')}]vstack=inputs=2[{out}]"
        )

    if name in ("gaming_split", "gaming_overlay"):
        face = _facecam(params)
        auto_window = "gameplay" not in params and "game_focus_x" not in params
        game = _region(
            params, "gameplay",
            _portrait_window(_num(params, "game_focus_x", 0.5), W, H),
        )
        if auto_window:
            game = _avoid_facecam(game, face)

        if name == "gaming_split":
            ratio = _num(params, "top_ratio", 0.70, 0.3, 0.8)
            top_h = int(round(H * ratio / 2)) * 2
            bottom_h = H - top_h
            game_top = _region(
                params, "gameplay",
                _portrait_window(_num(params, "game_focus_x", 0.5), W, top_h),
            )
            if auto_window:
                game_top = _avoid_facecam(game_top, face)
            return (
                f"[{src}]split=2[{L('g')}][{L('f')}];"
                + _cover(L("g"), game_top, W, top_h, L("gp")) + ";"
                + _cover(L("f"), face, W, bottom_h, L("fc")) + ";"
                + f"[{L('gp')}][{L('fc')}]vstack=inputs=2[{out}]"
            )

        size = _num(params, "overlay_width", 0.40, 0.2, 0.7)
        margin = int(_num(params, "overlay_margin", 24, 0, 200))
        ow = int(round(W * size / 2)) * 2
        oh = int(round(ow * (face["h"] / face["w"]) * (9 / 16) / 2)) * 2
        oh = max(2, min(oh, 640))
        return (
            f"[{src}]split=2[{L('g')}][{L('f')}];"
            + _cover(L("g"), game, W, H, L("gp")) + ";"
            + _cover(L("f"), face, ow, oh, L("fc")) + ";"
            + f"[{L('gp')}][{L('fc')}]overlay=W-w-{margin}:H-h-{margin + 120}[{out}]"
        )

    raise LayoutError(f"Layout '{name}' belum diimplementasikan.")


def build_segmented(segments, total_duration=None):
    """Gabungkan beberapa layout berurutan dalam satu filter_complex ber-output [vout].

    segments: [{"start": detik, "end": detik, "layout": "...", "params": {...}}, ...]
    Waktu relatif terhadap awal clip. Segmen harus berurutan dan menutup seluruh clip.
    """
    if not segments:
        raise LayoutError("Rencana segmen kosong.")
    parts = []
    labels = []
    for i, seg in enumerate(segments):
        start, end = float(seg["start"]), float(seg["end"])
        if end <= start:
            raise LayoutError("Segmen dengan durasi nol/negatif.")
        pre = f"s{i}"
        inner = build_layout(seg["layout"], seg.get("params"), src=f"{pre}in", out=f"{pre}lay", p=f"{pre}_")
        parts.append(
            f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[{pre}in]"
        )
        parts.append(inner)
        parts.append(f"[{pre}lay]fps=30,format=yuv420p,setsar=1[{pre}out]")
        labels.append(f"[{pre}out]")
    if len(segments) == 1:
        # tetap lewat concat n=1 agar label akhir konsisten
        pass
    parts.append("".join(labels) + f"concat=n={len(segments)}:v=1:a=0[vout]")
    return ";".join(parts)
