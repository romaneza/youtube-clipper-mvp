"""Football Highlights — render 9:16 / 16:9 dengan papan skor yang tetap terlihat.

Mode:
  vertical_blur  9:16, pertandingan landscape di tengah + latar blur (papan skor ikut terlihat di dalam gambar)
  vertical_crop  9:16, potong vertikal (opsional mengikuti aksi - EKSPERIMEN). Sudut tempat papan skor
                 biasanya berada ikut terpotong, karena itu papan skor di-pin.
  landscape      16:9 asli (diskalakan ke 1920x1080 bila perlu)

Papan skor di-pin di bagian atas frame 9:16 dalam ukuran diperbesar, dan disembunyikan otomatis saat
papan skor sendiri hilang (replay), supaya tidak muncul tambalan rumput.
Smart crop BUKAN pelacak bola: ia mengikuti pusat gerakan pemain setelah gerak kamera dikompensasi.
"""

import re
import subprocess
from pathlib import Path

import numpy as np

try:
    from . import football_scoreboard as _sb
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoreboard as _sb

MODES = ("vertical_blur", "vertical_crop", "landscape")
V_W, V_H = 1080, 1920
L_W, L_H = 1920, 1080
PIN_MAX_W = int(V_W * 0.62)
PIN_MAX_H = 230
PIN_Y = 120                                   # di bawah area UI atas Shorts/Reels/TikTok


class RenderError(Exception):
    pass


def pin_geometry(rect, src_w, src_h):
    """Ukuran dan posisi papan skor yang di-pin: (crop_x, crop_y, crop_w, crop_h, pin_w, pin_h, pin_x, pin_y)."""
    cx, cy, cw, ch = _sb.rect_px(rect, src_w, src_h)
    aspect = cw / float(ch)
    pw = min(PIN_MAX_W, int(PIN_MAX_H * aspect))
    pw -= pw % 2
    ph = max(2, int(round(pw / aspect / 2.0)) * 2)
    return cx, cy, cw, ch, pw, ph, (V_W - pw) // 2, PIN_Y


def _hide_expr(absent, start, end):
    """Ekspresi enable: papan skor tampil kecuali saat interval 'hilang' (waktu relatif ke awal klip)."""
    parts = []
    for a, b in absent or []:
        a, b = a - start, b - start
        if b > 0 and a < end - start:
            parts.append(f"between(t,{max(a, 0):.2f},{b:.2f})")
    return f"not({'+'.join(parts)})" if parts else "1"


def _segment(p0, p1):
    (t0, v0), (t1, v1) = p0, p1
    span = max(t1 - t0, 1e-3)
    return f"{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.2f})/{span:.2f}"


def _tree(pts):
    """Pohon biner dari if(lt(t,..)): kedalaman ~log2(n), karena FFmpeg menolak ekspresi bersarang terlalu dalam."""
    if len(pts) == 2:
        return _segment(pts[0], pts[1])
    mid = len(pts) // 2
    return f"if(lt(t,{pts[mid][0]:.2f}),{_tree(pts[:mid + 1])},{_tree(pts[mid:])})"


def piecewise(points, lo, hi, min_gap=0.5):
    """Interpolasi linier (t, nilai) menjadi ekspresi FFmpeg, dijepit ke [lo, hi]. Titik dijarangkan (min_gap detik)."""
    pts = sorted((float(t), float(v)) for t, v in points)
    thinned = []
    for t, v in pts:
        if not thinned or t - thinned[-1][0] >= min_gap - 1e-9:
            thinned.append((t, v))
    if thinned and pts and thinned[-1] != pts[-1] and pts[-1][0] - thinned[-1][0] > 0.05:
        thinned.append(pts[-1])
    pts = thinned
    if not pts:
        return "0"
    if len(pts) == 1:
        return f"{min(max(pts[0][1], lo), hi):.1f}"
    expr = f"if(lt(t,{pts[0][0]:.2f}),{pts[0][1]:.1f},if(lt(t,{pts[-1][0]:.2f}),{_tree(pts)},{pts[-1][1]:.1f}))"
    return f"min(max({expr},{lo:.1f}),{hi:.1f})"


def build_graph(mode, src_w, src_h, rect=None, pin=True, absent=None, start=0.0, end=30.0, focus=None):
    """filter_complex untuk satu mode. Mengembalikan (graph, out_w, out_h, info)."""
    if mode not in MODES:
        raise RenderError(f"Mode tidak dikenal: {mode}")
    info = {"mode": mode, "pin": False, "pin_geometry": None}
    if mode == "landscape":
        graph = f"[0:v]scale={L_W}:{L_H}:force_original_aspect_ratio=decrease,pad={L_W}:{L_H}:(ow-iw)/2:(oh-ih)/2,setsar=1[vout]"
        return graph, L_W, L_H, info

    if mode == "vertical_blur":
        graph = (f"[0:v]split=2[bg][fg];"
                 f"[bg]scale={V_W}:{V_H}:force_original_aspect_ratio=increase,crop={V_W}:{V_H},gblur=sigma=40[bgb];"
                 f"[fg]scale={V_W}:-2[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2[base]")
    else:
        crop_w = int(src_h * 9 / 16) // 2 * 2
        if crop_w >= src_w:                                            # sumber sudah vertikal/kotak
            graph = f"[0:v]scale={V_W}:{V_H}:force_original_aspect_ratio=increase,crop={V_W}:{V_H}[base]"
        else:
            # focus berisi posisi TENGAH aksi; filter crop memakai tepi KIRI jendela
            x = piecewise([(t, v - crop_w / 2.0) for t, v in focus], 0, src_w - crop_w) if focus else f"{(src_w - crop_w) // 2}"
            graph = f"[0:v]crop={crop_w}:{src_h}:x='{x}':y=0,scale={V_W}:{V_H}[base]"

    if pin and rect:
        cx, cy, cw, ch, pw, ph, px, py = pin_geometry(rect, src_w, src_h)
        enable = _hide_expr(absent, start, end)
        graph = (f"[0:v]split=2[srcmain][srcsb];" + graph.replace("[0:v]", "[srcmain]", 1)
                 + f";[srcsb]crop={cw}:{ch}:{cx}:{cy},scale={pw}:{ph}[sb];[base][sb]overlay={px}:{py}:enable='{enable}'[vout]")
        info["pin"] = True
        info["pin_geometry"] = {"x": px, "y": py, "w": pw, "h": ph}
    else:
        graph += ";[base]null[vout]"
    return graph, V_W, V_H, info


# ------------------------------------------------------------------ smart crop (eksperimen)
def _profile_shift(prev, cur, rows):
    """Geser horizontal (piksel, sub-piksel) lewat korelasi profil kolom + kepercayaannya (0-1).

    Tiap frame diringkas jadi rata-rata per kolom, sehingga beberapa objek kecil yang bergerak sendiri
    hampir tak berpengaruh dibanding seluruh latar. Hanya baris bebas dari papan skor yang dipakai.
    """
    a = prev[rows].mean(axis=0).astype(np.float64)
    b = cur[rows].mean(axis=0).astype(np.float64)
    a -= a.mean(); b -= b.mean()
    na, nb = float(np.sqrt((a * a).sum())), float(np.sqrt((b * b).sum()))
    if na < 1e-3 or nb < 1e-3:
        return None, 0.0
    n = len(a)
    corr = np.fft.irfft(np.fft.rfft(b, 2 * n) * np.conj(np.fft.rfft(a, 2 * n)), 2 * n) / (na * nb)
    limit = max(2, int(0.15 * n))
    lags = np.r_[np.arange(0, limit + 1), np.arange(-limit, 0)]
    vals = corr[lags % (2 * n)]
    k = int(np.argmax(vals))
    lag, peak = int(lags[k]), float(vals[k])
    c0, cm, cp = corr[lag % (2 * n)], corr[(lag - 1) % (2 * n)], corr[(lag + 1) % (2 * n)]
    denom = cm - 2 * c0 + cp
    frac = 0.5 * (cm - cp) / denom if abs(denom) > 1e-9 else 0.0
    return lag + float(np.clip(frac, -0.5, 0.5)), peak


def global_motion(prev, cur, mask, window):
    """Gerak global kamera (dx, dy). Utama: korelasi profil kolom (tahan objek kontras); cadangan: median
    optical flow; terakhir phase correlation. dy diabaikan pada jalur utama (panning kamera dominan horizontal)."""
    cv2 = _sb._cv2()
    rows = mask.all(axis=1)
    if rows.sum() >= 8:
        dx, conf = _profile_shift(prev, cur, rows)
        if dx is not None and conf >= 0.35:
            return float(dx), 0.0
    mask_u8 = mask.astype(np.uint8) * 255
    prev8, cur8 = prev.astype(np.uint8), cur.astype(np.uint8)
    pts = cv2.goodFeaturesToTrack(prev8, maxCorners=250, qualityLevel=0.01, minDistance=5, mask=mask_u8)
    if pts is not None and len(pts) >= 20:
        nxt, status, _ = cv2.calcOpticalFlowPyrLK(prev8, cur8, pts, None, winSize=(15, 15), maxLevel=2)
        flow = (nxt - pts).reshape(-1, 2)[status.ravel() == 1]
        if len(flow) >= 15:
            return float(np.median(flow[:, 0])), float(np.median(flow[:, 1]))
    (dx, dy), _ = cv2.phaseCorrelate(prev, cur, window)
    return float(dx), float(dy)


def focus_path(source, start, end, size, rect=None, ffmpeg=None, fps=4, center_bias=0.3):
    """Perkiraan pusat aksi per 1/fps detik: [(t_relatif, x_piksel_sumber_tengah)].

    Gerak global kamera dikompensasi (phase correlation) sehingga sisa gerakan = pemain/bola.
    Bukan pelacak bola; dibuat konservatif: dicampur ke tengah, dihaluskan, dan dibatasi kecepatannya.
    """
    cv2 = _sb._cv2()
    src_w, src_h = size
    fw, fh = 192, max(2, int(round(192 * src_h / src_w / 2)) * 2)
    cmd = [ffmpeg or _sb.ffmpeg_path(), "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source), "-an",
           "-vf", f"fps={fps},scale={fw}:{fh},format=gray", "-f", "rawvideo", "pipe:1"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (fw * fh)
    if n < 2:
        return []
    frames = np.frombuffer(raw[: n * fw * fh], np.uint8).reshape(n, fh, fw).astype(np.float32)
    mask = np.ones((fh, fw), bool)
    mask[:int(fh * 0.08)] = False
    mask[-int(fh * 0.08):] = False
    if rect:
        x, y, w, h = _sb.rect_px(rect, fw, fh)
        mask[max(0, y - 2): y + h + 2, max(0, x - 2): x + w + 2] = False
    window = cv2.createHanningWindow((fw, fh), cv2.CV_32F)
    mask_u8 = mask.astype(np.uint8) * 255
    raw_focus = []
    for i in range(1, n):
        prev, cur = frames[i - 1], frames[i]
        if float(cur.std()) < 4.0 or float(prev.std()) < 4.0:           # gambar tanpa tekstur: estimasi gerak tidak bermakna
            raw_focus.append(None)
            continue
        dx, dy = global_motion(prev, cur, mask, window)
        shifted = cv2.warpAffine(prev, np.float32([[1, 0, dx], [0, 1, dy]]), (fw, fh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        energy = (np.abs(cur - shifted) * mask) > 24
        if float(energy.sum()) >= 10:
            cols = energy.sum(axis=0).astype(np.float64)
            raw_focus.append(float((cols * np.arange(fw)).sum() / cols.sum()) / fw)
        else:
            raw_focus.append(None)                                      # tidak ada gerakan yang jelas pada frame ini
    valid = [v for v in raw_focus if v is not None]
    if len(valid) < max(3, 0.2 * len(raw_focus)):
        return []                                                       # bukti terlalu sedikit: jangan mengarang jalur
    centers, last = [], valid[0]                                        # frame awal tanpa gerakan memakai fokus pertama
    for v in raw_focus:
        if v is not None:
            last = 0.6 * v + 0.4 * last
        centers.append(last)
    padded = np.pad(np.asarray(centers, dtype=np.float64), 2, mode="edge")      # median 5 titik: buang frame pencilan
    centers = [float(np.median(padded[i:i + 5])) for i in range(len(centers))]
    smooth, current = [], centers[0]
    for c in centers:
        target = center_bias * 0.5 + (1 - center_bias) * c
        current += float(np.clip(target - current, -0.18, 0.18)) * 0.5   # kecepatan jendela crop dibatasi
        smooth.append(current)
    return [((i + 1) / fps, v * src_w) for i, v in enumerate(smooth)]


# ------------------------------------------------------------------ match highlight (compilation 16:9)
GOAL_CATEGORIES = ("goal",)
FALLBACK_CATEGORIES = ("chance", "red_card")


def select_match_clips(events, max_clips=40, whistles=None, duration=None, shootout=None):
    """Rentang (mulai, akhir, kategori) untuk video highlight: semua gol; bila tidak ada gol, peluang emas/kartu merah.
    Replay dibuang dan rentang yang tumpang tindih digabung. Klip pembuka = peluit kick-off, klip penutup = peluit selesai babak 2.
    `shootout` = detik mulai adu penalti (bila pertandingan berakhir seri); bagian itu selalu ikut sampai akhir video."""
    usable = [e for e in events or [] if not e.get("is_replay") and e.get("start") is not None and e.get("end") is not None]
    chosen = [e for e in usable if e.get("category") in GOAL_CATEGORIES]
    if not chosen:
        chosen = [e for e in usable if e.get("category") in FALLBACK_CATEGORIES]
    if not chosen and shootout is None:
        return []
    chosen = sorted(chosen, key=lambda e: -float(e.get("highlight_score") or 0))[:max(1, int(max_clips))]
    clips = [(float(e["start"]), float(e["end"]), [e["category"]]) for e in chosen]
    limit = float(duration) if duration else None
    if shootout is not None:
        end = limit if limit is not None else float(shootout) + 600.0
        clips.append((float(shootout), end, ["penalty_shootout"]))
    for w in whistles or []:
        if w.get("time") is None:
            continue
        t = float(w["time"])
        category = w.get("category")
        if category == "kickoff":
            clips.append((max(0.0, t - 2.5), t + 9.0, ["kickoff"]))
        elif category == "fulltime":
            clips.append((max(0.0, t - 8.0), t + 16.0, ["fulltime"]))
    clips.sort(key=lambda c: c[0])
    ranges = []
    for s, t, cats in clips:
        if limit is not None:
            s, t = min(s, limit), min(t, limit)
        if t <= s:
            continue
        if ranges and s <= ranges[-1][1] + 1.0:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], t), ranges[-1][2] + cats)
        else:
            ranges.append((s, t, cats))
    return ranges


def build_compilation(source, out_path, ranges, has_audio, ffmpeg=None, crf=20, timeout=3600):
    """Gabung rentang (mulai, akhir, ...) menjadi satu MP4 16:9. Satu input per klip agar seek cepat."""
    if not ranges:
        raise RenderError("Tidak ada klip untuk digabung.")
    ffmpeg = ffmpeg or _sb.ffmpeg_path()
    n = len(ranges)
    cmd = [ffmpeg, "-y", "-v", "error"]
    for s, e, *_ in ranges:
        cmd += ["-ss", f"{float(s):.3f}", "-t", f"{float(e) - float(s):.3f}", "-i", str(source)]
    parts = []
    for i in range(n):
        parts.append(f"[{i}:v]scale={L_W}:{L_H}:force_original_aspect_ratio=decrease,pad={L_W}:{L_H}:(ow-iw)/2:(oh-ih)/2,"
                     f"setsar=1,fps=30,format=yuv420p[v{i}]")
        if has_audio:
            parts.append(f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
    if has_audio:
        pairs = "".join(f"[v{i}][a{i}]" for i in range(n))
        parts.append(f"{pairs}concat=n={n}:v=1:a=1[vout][aout]")
    else:
        parts.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]"]
    if has_audio:
        cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "128k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out_path)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RenderError("Penggabungan klip melebihi batas waktu.")
    if result.returncode != 0 or not Path(out_path).is_file():
        raise RenderError(f"FFmpeg gagal: {result.stderr[-800:]}")
    total = sum(float(e) - float(s) for s, e, *_ in ranges)
    return {"mode": "landscape", "width": L_W, "height": L_H, "clips": n, "duration": round(total, 2),
            "ranges": [{"start": round(float(s), 2), "end": round(float(e), 2), "categories": c} for s, e, c in ranges]}


# ------------------------------------------------------------------ render
def safe_name(text):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(text))[:60] or "clip"


def render(source, out_path, start, end, mode, size, duration, rect=None, pin=True, absent=None, focus_mode="center",
           ffmpeg=None, crf=20, timeout=1800):
    """Render satu klip. Mengembalikan info (mode, ukuran, apakah papan skor di-pin, catatan)."""
    if mode not in MODES:
        raise RenderError(f"Mode tidak dikenal: {mode}")
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        raise RenderError("Waktu mulai/akhir tidak valid.")
    start = max(0.0, start)
    end = min(float(duration), end)
    if not (end - start >= 1.0):
        raise RenderError("Rentang klip terlalu pendek atau di luar durasi video.")
    src_w, src_h = size
    notes = []
    focus = None
    if mode == "vertical_crop" and focus_mode == "follow":
        try:
            focus = focus_path(source, start, end, size, rect, ffmpeg)
            if not focus:
                notes.append("Smart crop tidak menemukan pergerakan yang jelas; memakai tengah.")
        except Exception as exc:
            notes.append(f"Smart crop gagal ({type(exc).__name__}); memakai tengah.")
    want_pin = bool(pin) and mode != "landscape"
    if want_pin and not rect:
        notes.append("Papan skor tidak diketahui, jadi tidak bisa di-pin. Atur areanya dulu.")
    graph, out_w, out_h, info = build_graph(mode, src_w, src_h, rect, want_pin, absent, start, end, focus)
    cmd = [ffmpeg or _sb.ffmpeg_path(), "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{end - start:.3f}",
           "-filter_complex", graph, "-map", "[vout]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out_path)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RenderError("Render melebihi batas waktu.")
    if result.returncode != 0 or not Path(out_path).is_file():
        raise RenderError(f"FFmpeg gagal: {result.stderr[-800:]}")
    return {"mode": mode, "width": out_w, "height": out_h, "start": round(start, 2), "end": round(end, 2),
            "duration": round(end - start, 2), "pinned": info["pin"], "pin_geometry": info["pin_geometry"],
            "focus_follow": bool(focus), "notes": notes}
