"""Pelacakan jendela mediashare (PiP) untuk layout media_share.

Pada live reaction, jendela video yang sedang ditonton sering berpindah posisi
dan berubah ukuran selama live. Satu area tetap hanya benar untuk rentang yang
posisinya tidak berubah. Modul ini:

1. mengambil frame per potongan (chunk) agar hemat memori untuk klip panjang,
2. mencari kotak jendela video dari tepi yang STABIL antar waktu (border jendela
   tidak bergerak walau isinya bergerak) dan memastikan isinya bergerak,
3. menghaluskan hasil antar waktu, membuang loncatan sesaat, menggabungkan
   deteksi yang posisinya sama,
4. mengubahnya menjadi segmen area untuk layouts.build_segmented.

Prinsip aman: kalau ragu, pertahankan area terakhir. Kalau sama sekali tidak ada
deteksi, pemanggil memakai area yang diatur pengguna (area tetap).
"""

import math
import os
import subprocess

import cv2
import numpy as np

try:
    from .layouts import LayoutError, media_heights
    from .multicam import video_size
except ImportError:  # dijalankan dari folder backend/
    from layouts import LayoutError, media_heights
    from multicam import video_size

SAMPLE_WIDTH = 480
SAMPLE_FPS = 4
CHUNK_SECONDS = 36.0        # batas memori: frame hanya disimpan per potongan
EDGE_WINDOW = 4             # jumlah sampel di kiri/kanan untuk peta tepi stabil
PRESENCE = 0.45             # porsi frame minimal agar sebuah tepi dianggap stabil

DEFAULTS = {
    "step": 2.0,            # jarak antar sampel deteksi (detik)
    "min_segment": 3.0,     # segmen lebih pendek digabung ke tetangganya (detik)
    "min_aspect": 1.0,      # lebar/tinggi piksel kotak yang diterima
    "max_aspect": 3.0,
}

_MIN_AREA = 0.015           # luas kotak minimum (pecahan frame)
_MAX_AREA = 0.55            # luas kotak maksimum (pecahan frame)
MIN_MOTION = 8              # selisih piksel yang dianggap gerakan
MIN_SCORE = 0.55            # di bawah ini dianggap tidak yakin -> pakai area sebelumnya
SNAP_BAND = 0.05            # jarak pencarian tepi saat merapikan kotak (pecahan lebar)

_CACHE = {}


def _opt(params, key, lo, hi):
    value = (params or {}).get(key, DEFAULTS[key])
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise LayoutError(f"Parameter '{key}' harus angka.")
    if not (lo <= value <= hi):
        raise LayoutError(f"Parameter '{key}' harus antara {lo} dan {hi}.")
    return value


def sample_frames(ffmpeg_bin, source, start, duration, width=SAMPLE_WIDTH, fps=SAMPLE_FPS):
    """Frame grayscale kecil untuk satu potongan durasi."""
    w, h = video_size(source)
    sh = max(2, int(round(width * h / w / 2)) * 2)
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, duration):.3f}",
        "-i", str(source),
        "-an", "-vf", f"fps={fps},scale={width}:{sh},format=gray",
        "-f", "rawvideo", "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError("Pengambilan frame gagal.")
    size = width * sh
    count = len(result.stdout) // size
    if count == 0:
        raise RuntimeError("Tidak ada frame yang terbaca.")
    return np.frombuffer(result.stdout[: count * size], dtype=np.uint8).reshape(
        count, sh, width
    )


def _window(frames, index):
    lo = max(0, index - EDGE_WINDOW)
    hi = min(len(frames), index + EDGE_WINDOW + 1)
    return frames[lo:hi]


def _stable_edges(window):
    """Peta tepi 0..1 yang bertahan di hampir semua frame jendela.

    Border jendela video tetap di posisi yang sama walau isinya bergerak, jadi
    muncul di hampir semua frame. Wajah/orang bergerak sehingga tepinya hilang
    di sebagian besar frame.
    """
    if len(window) == 0:
        raise RuntimeError("Jendela frame kosong.")
    acc = None
    for frame in window:
        edges = cv2.Canny(cv2.GaussianBlur(frame, (5, 5), 0), 60, 160)
        edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
        acc = edges if acc is None else cv2.add(acc, edges)
    # Cukup sebagian frame: cukup toleran untuk animasi border, tetapi tetap
    # menolak tepi yang hanya muncul sesaat. Nilai di-clamp 0..1.
    return np.clip(
        acc.astype(np.float32) / (255.0 * max(1, int(PRESENCE * len(window)))),
        0.0, 1.0,
    )


def _motion(window):
    """Peta gerakan 0..255 (selisih maksimum antar frame berurutan)."""
    best = None
    for a, b in zip(window, window[1:]):
        diff = cv2.absdiff(a, b)
        best = diff if best is None else np.maximum(best, diff)
    if best is None:
        return np.zeros_like(window[0])
    return cv2.GaussianBlur(best, (5, 5), 0)


def _rect_ok(rect, fw, fh, min_aspect, max_aspect):
    x, y, w, h = rect
    if w < 8 or h < 8:
        return False
    area = (w * h) / float(fw * fh)
    if not (_MIN_AREA <= area <= _MAX_AREA):
        return False
    aspect = w / float(h)
    return min_aspect <= aspect <= max_aspect


def _border_coverage(edges, rect, fw, fh):
    """Rata-rata kekuatan tepi di keempat sisi kotak (0..1)."""
    x, y, w, h = rect
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(fw, x + w), min(fh, y + h)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return 0.0
    top = float(edges[max(0, y0 - 1):y0 + 2, x0:x1].max(axis=0).mean())
    bottom = float(edges[max(0, y1 - 2):y1 + 1, x0:x1].max(axis=0).mean())
    left = float(edges[y0:y1, max(0, x0 - 1):x0 + 2].max(axis=1).mean())
    right = float(edges[y0:y1, max(0, x1 - 2):x1 + 1].max(axis=1).mean())
    sides = (top, bottom, left, right)
    # Kotak boleh menempel tepi frame (tidak ada border di sisi itu).
    flush = (x0 <= 1) + (y0 <= 1) + (x1 >= fw - 1) + (y1 >= fh - 1)
    if flush:
        sides = tuple(1.0 if (i == 0 and x0 <= 1) or (i == 1 and x1 >= fw - 1)
                      or (i == 2 and y0 <= 1) or (i == 3 and y1 >= fh - 1) else v
                      for i, v in enumerate(sides))
    return min(1.0, sum(sides) / 4.0 * 1.6)


def _rect_candidates(edges, fw, fh, min_aspect, max_aspect):
    mask = (edges >= 0.55).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _hierarchy = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        rect = (x, y, w, h)
        if not _rect_ok(rect, fw, fh, min_aspect, max_aspect):
            continue
        area = cv2.contourArea(contour)
        if area / float(max(1, w * h)) < 0.45:
            continue
        out.append(rect)
    return out


def _blob_candidates(motion, fw, fh, min_aspect, max_aspect):
    mask = (motion >= MIN_MOTION).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    mask = cv2.dilate(mask, np.ones((7, 7), np.uint8), iterations=1)
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        rect = (x, y, w, h)
        if not _rect_ok(rect, fw, fh, min_aspect, max_aspect):
            continue
        if area / float(max(1, w * h)) < 0.40:
            continue
        out.append(rect)
    return out


def _score(rect, fw, fh, edges, motion):
    x, y, w, h = rect
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(fw, x + w), min(fh, y + h)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return 0.0
    area = ((x1 - x0) * (y1 - y0)) / float(fw * fh)
    aspect = (x1 - x0) / float(y1 - y0)

    # Jendela video umumnya 16:9; 4:3 dan 1:1 masih diterima.
    aspect_score = math.exp(-0.5 * ((aspect - 16 / 9) / 0.85) ** 2)
    coverage = _border_coverage(edges, rect, fw, fh)
    motion_inside = float(motion[y0:y1, x0:x1].mean()) / 255.0
    motion_score = min(1.0, motion_inside / 0.045)
    area_score = min(1.0, area / 0.08)
    return (
        aspect_score
        * (0.25 + 0.45 * coverage + 0.30 * motion_score)
        * (0.45 + 0.55 * area_score)
    )


def _snap(rect, edges, fw, fh):
    """Geser tiap sisi ke garis tepi terdekat agar kotak tidak bergetar."""
    x, y, w, h = [float(v) for v in rect]
    x0, y0, x1, y1 = x, y, x + w, y + h
    band_x = max(4, int(SNAP_BAND * fw))
    band_y = max(4, int(SNAP_BAND * fh))

    def best_line(profile, start, end, base, band, flush_edge):
        lo = max(0, int(base - band))
        hi = min(len(profile) - 1, int(base + band))
        if hi <= lo:
            return None
        seg = profile[lo:hi + 1]
        peak = float(seg.max())
        if peak < 0.30:
            return None
        idx = lo + int(np.argmax(seg))
        return idx

    col_profile = edges.mean(axis=0)
    row_profile = edges.mean(axis=1)

    if x0 > 2:
        hit = best_line(col_profile, 0, fw, x0, band_x, True)
        if hit is not None and hit < x1 - 10:
            x0 = hit
    if x1 < fw - 2:
        hit = best_line(col_profile, 0, fw, x1, band_x, True)
        if hit is not None and hit > x0 + 10:
            x1 = hit
    if y0 > 2:
        hit = best_line(row_profile, 0, fh, y0, band_y, True)
        if hit is not None and hit < y1 - 10:
            y0 = hit
    if y1 < fh - 2:
        hit = best_line(row_profile, 0, fh, y1, band_y, True)
        if hit is not None and hit > y0 + 10:
            y1 = hit

    return (
        int(round(max(0, min(fw - 1, x0)))),
        int(round(max(0, min(fh - 1, y0)))),
        int(round(min(fw, x1) - max(0, x0))),
        int(round(min(fh, y1) - max(0, y0))),
    )


def _to_region(rect, fw, fh):
    x, y, w, h = rect
    x, y = max(0, x), max(0, y)
    w, h = min(w, fw - x), min(h, fh - y)
    return {
        "x": round(x / float(fw), 4),
        "y": round(y / float(fh), 4),
        "w": round(w / float(fw), 4),
        "h": round(h / float(fh), 4),
    }


def detect_region(window, previous, min_aspect, max_aspect):
    """Area jendela mediashare pada satu waktu, atau (None, skor) bila tidak yakin."""
    frame = window[len(window) // 2]
    fh, fw = frame.shape[:2]
    edges = _stable_edges(window)
    motion = _motion(window)

    candidates = _rect_candidates(edges, fw, fh, min_aspect, max_aspect)
    candidates += _blob_candidates(motion, fw, fh, min_aspect, max_aspect)
    if not candidates:
        return None, 0.0

    scored = []
    for rect in candidates:
        score = _score(rect, fw, fh, edges, motion)
        if previous:
            near = _overlap(_to_region(rect, fw, fh), previous)
            if near > 0.5:
                score *= 1.0 + 0.25 * near
        scored.append((score, rect))

    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_rect = scored[0]
    if best_score < MIN_SCORE:
        return None, max(best_score, 0.0)

    snapped = _snap(best_rect, edges, fw, fh)
    snapped_score = _score(snapped, fw, fh, edges, motion)
    region = _to_region(snapped if snapped_score >= best_score * 0.85 else best_rect, fw, fh)
    return region, max(best_score, snapped_score)


def _overlap(a, b):
    """Berapa bagian kotak a yang tertutup kotak b (0..1)."""
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    if w <= 0 or h <= 0:
        return 0.0
    return (w * h) / float(max(1e-6, a["w"] * a["h"]))


def _median_region(values):
    return {
        key: round(float(np.median([v[key] for v in values])), 4)
        for key in ("x", "y", "w", "h")
    }


def _clamp_region(region):
    x = min(max(float(region["x"]), 0.0), 0.999)
    y = min(max(float(region["y"]), 0.0), 0.999)
    w = min(max(float(region["w"]), 0.02), 1.0 - x)
    h = min(max(float(region["h"]), 0.02), 1.0 - y)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def _smooth_detections(regions):
    """Buang deteksi yang meloncat jauh dari tetangganya, lalu isi celah."""
    cleaned = list(regions)
    for i, region in enumerate(regions):
        if region is None:
            continue
        neighbours = [r for r in regions[max(0, i - 2): i + 3] if r is not None]
        if len(neighbours) < 3:
            continue
        median = _median_region(neighbours)
        cx, cy = region["x"] + region["w"] / 2, region["y"] + region["h"] / 2
        mx, my = median["x"] + median["w"] / 2, median["y"] + median["h"] / 2
        far = abs(cx - mx) > 0.12 or abs(cy - my) > 0.12
        jumped = abs(region["w"] - median["w"]) > 0.10 or abs(region["h"] - median["h"]) > 0.10
        if far and jumped:
            cleaned[i] = None

    filled = list(cleaned)
    last = None
    for i, region in enumerate(filled):
        if region is not None:
            last = region
        elif last is not None:
            filled[i] = last
    upcoming = None
    for i in range(len(filled) - 1, -1, -1):
        if filled[i] is not None:
            upcoming = filled[i]
        elif upcoming is not None:
            filled[i] = upcoming
    return filled


SAME_TOLERANCE = {"center": 0.035, "size": 0.045}


def _group_segments(times, regions, duration, min_segment, raw=None):
    """Gabungkan deteksi yang posisinya sama menjadi segmen berurutan.

    raw = apakah tiap sampel benar-benar terdeteksi (bukan hasil isi celah).
    Saat berpindah area, batas segmen diambil dari titik tengah antara deteksi
    terakhir area lama dan deteksi pertama area baru, bukan dari sampel kosong.
    """
    if not any(r is not None for r in regions):
        return []
    raw = raw if raw is not None else [r is not None for r in regions]

    groups = []
    for index, (t, region) in enumerate(zip(times, regions)):
        if not groups:
            groups.append({"times": [t], "regions": [region], "idx": [index]})
            continue
        last = groups[-1]
        ref = _median_region(last["regions"])
        cx = region["x"] + region["w"] / 2
        cy = region["y"] + region["h"] / 2
        rx = ref["x"] + ref["w"] / 2
        ry = ref["y"] + ref["h"] / 2
        same = (
            abs(cx - rx) <= SAME_TOLERANCE["center"]
            and abs(cy - ry) <= SAME_TOLERANCE["center"]
            and abs(region["w"] - ref["w"]) <= SAME_TOLERANCE["size"]
            and abs(region["h"] - ref["h"]) <= SAME_TOLERANCE["size"]
        )
        if same:
            last["times"].append(t)
            last["regions"].append(region)
            last["idx"].append(index)
        else:
            groups.append({"times": [t], "regions": [region], "idx": [index]})

    def boundary(left, right):
        old = [i for i in left["idx"] if raw[i]]
        new = [i for i in right["idx"] if raw[i]]
        if old and new:
            return (times[old[-1]] + times[new[0]]) / 2
        return (left["times"][-1] + right["times"][0]) / 2

    segments = []
    for i, group in enumerate(groups):
        start = 0.0 if i == 0 else boundary(groups[i - 1], group)
        end = duration if i == len(groups) - 1 else boundary(group, groups[i + 1])
        segments.append({
            "start": max(0.0, round(start, 3)),
            "end": min(duration, round(end, 3)),
            "region": _clamp_region(_median_region(group["regions"])),
        })

    # Segmen terlalu pendek digabung ke tetangga yang posisinya paling dekat.
    changed = True
    while changed and len(segments) > 1:
        changed = False
        for i, seg in enumerate(segments):
            if seg["end"] - seg["start"] >= min_segment:
                continue
            left = segments[i - 1] if i > 0 else None
            right = segments[i + 1] if i + 1 < len(segments) else None

            def distance(other):
                if other is None:
                    return 9.0
                a, b = seg["region"], other["region"]
                return (
                    abs((a["x"] + a["w"] / 2) - (b["x"] + b["w"] / 2))
                    + abs((a["y"] + a["h"] / 2) - (b["y"] + b["h"] / 2))
                    + abs(a["w"] - b["w"]) + abs(a["h"] - b["h"])
                )

            if distance(left) <= distance(right):
                left["end"] = seg["end"]
            else:
                right["start"] = seg["start"]
            del segments[i]
            changed = True
            break

    segments[0]["start"] = 0.0
    segments[-1]["end"] = duration
    return [seg for seg in segments if seg["end"] > seg["start"]]


def track(source, start, duration, ffmpeg_bin, params=None):
    """Deteksi area jendela mediashare sepanjang rentang.

    Kembalikan [{"start", "end", "region", "detected"}] atau [] bila tidak ada
    satu pun deteksi yang cukup yakin.
    """
    params = params or {}
    duration = float(duration)
    if duration <= 0:
        raise LayoutError("Durasi rentang tidak valid.")
    step = _opt(params, "step", 0.5, 30.0)
    min_segment = _opt(params, "min_segment", 1.0, 60.0)
    min_aspect = _opt(params, "min_aspect", 0.8, 2.0)
    max_aspect = _opt(params, "max_aspect", 1.2, 4.0)
    if min_aspect >= max_aspect:
        raise LayoutError("min_aspect harus lebih kecil dari max_aspect.")

    try:
        mtime = os.path.getmtime(source)
    except OSError:
        mtime = 0
    key = (str(source), round(start, 2), round(duration, 2), mtime,
           step, min_segment, min_aspect, max_aspect)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    times = []
    regions = []
    previous = None
    detected_any = False

    chunk_start = 0.0
    while chunk_start < duration - 1e-6:
        chunk_len = min(CHUNK_SECONDS, duration - chunk_start)
        frames = sample_frames(ffmpeg_bin, source, start + chunk_start, chunk_len)
        local = 0.0
        while local <= chunk_len - 1.0 / SAMPLE_FPS:
            index = min(int(round(local * SAMPLE_FPS)), len(frames) - 1)
            window = _window(frames, index)
            region, _score_value = detect_region(window, previous, min_aspect, max_aspect)
            times.append(round(chunk_start + local, 3))
            regions.append(region)
            if region is not None:
                detected_any = True
                previous = region
            local += step
        chunk_start += chunk_len

    if not detected_any:
        _CACHE[key] = []
        return []

    filled = _smooth_detections(regions)
    raw = [r is not None for r in regions]
    segments = _group_segments(times, filled, duration, min_segment, raw)

    for seg in segments:
        mid = (seg["start"] + seg["end"]) / 2
        idx = min(range(len(times)), key=lambda i: abs(times[i] - mid))
        seg["detected"] = regions[idx] is not None

    _CACHE[key] = segments
    if len(_CACHE) > 48:
        _CACHE.pop(next(iter(_CACHE)))
    return segments


def _from_param_segments(items, duration):
    """Segmen area yang dikirim UI (hasil deteksi yang sudah diperiksa pengguna)."""
    parsed = []
    for item in items:
        if not isinstance(item, dict):
            raise LayoutError("Segmen mediashare harus objek {start,end,region}.")
        try:
            start = float(item["start"])
            end = float(item["end"])
        except (KeyError, TypeError, ValueError):
            raise LayoutError("Segmen mediashare butuh start dan end berupa angka.")
        region = item.get("region")
        if not isinstance(region, dict):
            raise LayoutError("Segmen mediashare butuh region {x,y,w,h}.")
        try:
            for key in ("x", "y", "w", "h"):
                float(region[key])
        except (KeyError, TypeError, ValueError):
            raise LayoutError("Region segmen mediashare tidak lengkap.")
        parsed.append({"start": start, "end": end, "region": region,
                       "detected": bool(item.get("detected", True))})

    parsed.sort(key=lambda s: s["start"])
    # Rapikan agar menutup seluruh clip tanpa celah/tumpang tindih.
    out = []
    for seg in parsed:
        start = max(0.0, min(seg["start"], duration))
        end = max(0.0, min(seg["end"], duration))
        if end <= start + 1e-3:
            continue
        if out and start < out[-1]["end"]:
            start = out[-1]["end"]
        if out and start > out[-1]["end"]:
            out[-1]["end"] = start
        out.append({"start": start, "end": end,
                    "region": seg["region"], "detected": seg["detected"]})
    if not out:
        raise LayoutError("Segmen mediashare kosong.")
    out[0]["start"] = 0.0
    out[-1]["end"] = duration
    return out


def plan(source, start, duration, ffmpeg_bin, params=None):
    """Rencana segmen layout media_share dengan area yang mengikuti jendela PiP."""
    params = dict(params or {})
    duration = float(duration)
    ratio = params.get("ratio", "40:60")
    media_heights(ratio)  # validasi rasio

    face = params.get("face")
    if not isinstance(face, dict):
        raise LayoutError("Area reaksi (face) wajib diatur untuk mediashare otomatis.")
    media_fallback = params.get("media") if isinstance(params.get("media"), dict) else None

    # UI boleh mengirim hasil deteksi yang sudah diperiksa; selain itu deteksi di sini.
    manual = params.get("segments")
    if isinstance(manual, list) and manual:
        segments = _from_param_segments(manual, duration)
    else:
        segments = track(source, start, duration, ffmpeg_bin, params)

    if not segments:
        if media_fallback is None:
            raise LayoutError(
                "Jendela mediashare tidak terdeteksi. Atur area mediashare secara manual."
            )
        segments = [{
            "start": 0.0,
            "end": duration,
            "region": media_fallback,
            "detected": False,
        }]

    out = []
    for seg in segments:
        region = _clamp_region(seg["region"])
        out.append({
            "start": round(seg["start"], 3),
            "end": round(seg["end"], 3),
            "layout": "media_share",
            "params": {
                "ratio": ratio,
                "swap": bool(params.get("swap")),
                "fit": str(params.get("fit", "contain")).lower(),
                "media": region,
                "face": face,
            },
            "info": {"region": region, "detected": bool(seg.get("detected"))},
        })
    return {"segments": out, "tracked": any(s["info"]["detected"] for s in out)}


def preview(ffmpeg_bin, source, start, duration, regions):
    """Frame tengah tiap segmen dengan kotak mediashare, sebagai data URL JPEG."""
    import base64

    frames = []
    for item in regions:
        mid = start + item["t"]
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error",
            "-ss", f"{mid:.3f}", "-i", str(source), "-frames:v", "1",
            "-f", "image2pipe", "-vcodec", "png", "pipe:1",
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=60)
        if result.returncode != 0 or not result.stdout:
            continue
        img = cv2.imdecode(np.frombuffer(result.stdout, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        h, w = img.shape[:2]
        img = cv2.resize(img, (640, int(h * 640 / w)))
        ih, iw = img.shape[:2]
        region = item["region"]
        p0 = (int(region["x"] * iw), int(region["y"] * ih))
        p1 = (int((region["x"] + region["w"]) * iw) - 1,
              int((region["y"] + region["h"]) * ih) - 1)
        cv2.rectangle(img, p0, p1, (0, 255, 120), 3)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not ok:
            continue
        frames.append({
            "t": round(item["t"], 2),
            "image": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii"),
        })
    return frames
