"""Deteksi papan skor (score bug) siaran sepak bola.

Papan skor adalah elemen yang DIAM di layar (stabil di banyak frame yang berjauhan) dan memiliki
tepi tajam (kotak + teks), sementara lapangan terus bergeser. Modul ini:

1. menemukan area papan skor (koordinat relatif 0-1),
2. melacak kapan papan skor HILANG (umumnya saat replay / iklan),
3. mendeteksi perubahan angka skor yang menetap (bukti gol), mengabaikan jam pertandingan,
4. membuat gambar pratinjau, dan
5. (opsional) membaca teks skor lewat tesseract bila terpasang.

Hanya memakai numpy + OpenCV. Ini heuristik: hasilnya perlu dikonfirmasi pengguna lewat pratinjau.
"""

import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

MIN_SAMPLES = 8


def _cv2():
    try:
        import cv2
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Deteksi papan skor membutuhkan opencv-python (pip install opencv-python).") from exc
    return cv2


def ffmpeg_path():
    env = os.environ.get("MENOCLIPPER_FFMPEG")
    if env and Path(env).is_file():
        return env
    custom = Path.home() / "bin" / "ffmpeg-ass" / "ffmpeg"
    if custom.is_file():
        return str(custom)
    return shutil.which("ffmpeg") or "ffmpeg"


# ------------------------------------------------------------------ pengambilan frame
def grab_frames(source, times, out_w, out_h, ffmpeg=None, timeout=60):
    """Frame RGB (out_h, out_w, 3) pada waktu-waktu tertentu. Frame yang gagal dilewati."""
    ffmpeg = ffmpeg or ffmpeg_path()
    frames = []
    for t in times:
        try:
            raw = subprocess.run(
                [ffmpeg, "-v", "error", "-ss", f"{max(0.0, float(t)):.3f}", "-i", str(source), "-frames:v", "1",
                 "-vf", f"scale={out_w}:{out_h}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                capture_output=True, timeout=timeout,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        if len(raw) == out_w * out_h * 3:
            frames.append(np.frombuffer(raw, dtype=np.uint8).reshape(out_h, out_w, 3))
    return frames


# ------------------------------------------------------------------ 1) area papan skor
def _empty(note, size=None):
    return {"found": False, "rect": None, "confidence": 0.0, "corner": None, "notes": [note], "size": size}


def _corner_name(cx, cy):
    return ("top" if cy < 0.5 else "bottom") + "-" + ("left" if cx < 0.5 else "right")


def detect_from_frames(frames):
    """Cari overlay yang stabil. frames: daftar array RGB berukuran sama, diambil dari waktu yang berjauhan."""
    cv2 = _cv2()
    if len(frames) < MIN_SAMPLES:
        return _empty(f"Frame contoh terlalu sedikit ({len(frames)}) untuk mendeteksi papan skor.")
    h, w = frames[0].shape[:2]
    gray = np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]).astype(np.float32)
    median = np.median(gray, axis=0)
    stable = (np.abs(gray - median[None]) < 12).mean(axis=0)            # bagian frame yang mirip median
    sx = cv2.Sobel(median, cv2.CV_32F, 1, 0, ksize=3)
    sy = cv2.Sobel(median, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(sx, sy)
    edge_thr = max(60.0, float(np.percentile(grad, 99.0)) * 0.35)
    cand = ((stable >= 0.72) & (grad >= edge_thr)).astype(np.uint8)

    roi = np.zeros_like(cand)                                          # pita atas dan bawah (lokasi lazim)
    roi[: int(h * 0.32), :] = 1
    roi[int(h * 0.70):, :] = 1
    cand &= roi

    # Buang garis panjang yang kebetulan stabil (garis lapangan, batas strip rumput): papan skor
    # tersusun dari tepi pendek, jadi komponen yang terlalu panjang pasti bukan bagiannya.
    n0, labels0, stats0, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    too_long = np.zeros(n0, bool)
    too_long[1:] = (stats0[1:, cv2.CC_STAT_HEIGHT] > h * 0.22) | (stats0[1:, cv2.CC_STAT_WIDTH] > w * 0.42)
    cand[too_long[labels0]] = 0

    # satukan teks + kotak menjadi blok utuh
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, w // 40), max(5, h // 45)))
    blob = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, kernel)
    blob = cv2.morphologyEx(blob, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(blob, connectivity=8)

    ranked = []
    diag = float(np.hypot(w, h))
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        if bw > w * 0.55 or bh > h * 0.28 or bw < w * 0.04 or bh < h * 0.018:
            continue                                                    # bar penuh / terlalu kecil
        inside = int(cand[y:y + bh, x:x + bw].sum())
        if inside < 25:
            continue
        density = inside / float(bw * bh)
        if density < 0.04:
            continue
        cx, cy = (x + bw / 2) / w, (y + bh / 2) / h
        corner_dist = min(np.hypot(cx * w - px, cy * h - py) for px in (0, w) for py in (0, h))
        proximity = 1.0 - min(corner_dist / (0.5 * diag), 1.0)
        ranked.append((inside * (0.6 + 0.4 * proximity), (x, y, bw, bh, inside, density)))
    if not ranked:
        return _empty("Tidak ditemukan overlay yang konsisten (papan skor mungkin tidak ada atau tidak terlihat).", [w, h])
    x, y, bw, bh, inside, density = max(ranked, key=lambda r: r[0])[1]
    ys, xs = np.nonzero(cand[y:y + bh, x:x + bw])                      # kotak rapat di sekitar piksel stabil
    x, y, bw, bh = x + int(xs.min()), y + int(ys.min()), int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1
    # Tepi kotak (border) bisa terpisah dari teks karena ada jarak; ikutkan tepi stabil yang berdekatan.
    for _ in range(2):
        m = max(6, int(0.5 * bh))
        xa, ya, xb, yb = max(0, x - m), max(0, y - m), min(w, x + bw + m), min(h, y + bh + m)
        gy_, gx_ = np.nonzero(cand[ya:yb, xa:xb])
        nx, ny = xa + int(gx_.min()), ya + int(gy_.min())
        nw, nh = int(gx_.max() - gx_.min()) + 1, int(gy_.max() - gy_.min()) + 1
        if nw > w * 0.55 or nh > h * 0.28 or (nx, ny, nw, nh) == (x, y, bw, bh):
            break
        x, y, bw, bh = nx, ny, nw, nh
    pad_x, pad_y = max(2, int(w * 0.004)), max(2, int(h * 0.006))
    x0, y0 = max(0, x - pad_x), max(0, y - pad_y)
    x1, y1 = min(w, x + bw + pad_x), min(h, y + bh + pad_y)
    stab_in = float(stable[y:y + bh, x:x + bw].mean())
    confidence = float(np.clip(stab_in * min(1.0, 0.4 + density * 3.0), 0.0, 1.0))
    rect = {"x": round(float(x0) / w, 4), "y": round(float(y0) / h, 4), "w": round(float(x1 - x0) / w, 4), "h": round(float(y1 - y0) / h, 4)}
    corner = _corner_name((x0 + x1) / 2 / w, (y0 + y1) / 2 / h)
    found = confidence >= 0.35
    notes = [] if found else ["Keyakinan rendah; periksa pratinjau dan atur area secara manual bila perlu."]
    return {"found": found, "rect": rect, "confidence": round(confidence, 3), "corner": corner, "notes": notes, "size": [w, h]}


def detect(source, duration, size, ffmpeg=None, samples=48, width=640):
    """Ambil `samples` frame yang tersebar di seluruh video lalu deteksi papan skor."""
    src_w, src_h = size
    out_h = int(round(width * src_h / float(src_w) / 2.0)) * 2
    margin = min(duration * 0.04, 30.0)
    usable = max(duration - 2 * margin, 1.0)
    times = [margin + usable * (i + 0.5) / samples for i in range(samples)]
    frames = grab_frames(source, times, width, out_h, ffmpeg)
    return detect_from_frames(frames)


# ------------------------------------------------------------------ util area
def clamp_rect(rect):
    """Rect relatif valid (dalam 0-1, ukuran minimal) atau None."""
    try:
        x, y, w, h = (float(rect[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    if not all(np.isfinite([x, y, w, h])):
        return None
    w, h = min(max(w, 0.03), 0.7), min(max(h, 0.02), 0.4)
    x, y = min(max(x, 0.0), 1.0 - w), min(max(y, 0.0), 1.0 - h)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def rect_px(rect, width, height):
    """Rect relatif -> piksel genap (x, y, w, h), aman untuk filter crop FFmpeg."""
    x = int(round(rect["x"] * width / 2.0)) * 2
    y = int(round(rect["y"] * height / 2.0)) * 2
    w = max(2, int(round(rect["w"] * width / 2.0)) * 2)
    h = max(2, int(round(rect["h"] * height / 2.0)) * 2)
    w, h = min(w, width - x), min(h, height - y)
    return x, y, max(2, w - w % 2), max(2, h - h % 2)


def iou(a, b):
    ax0, ay0, ax1, ay1 = a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
    bx0, by0, bx1, by1 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    iw, ih = max(0.0, min(ax1, bx1) - max(ax0, bx0)), max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def preview_jpeg(frame_rgb, rect=None, label=None):
    """JPEG pratinjau dengan kotak hijau di area papan skor."""
    cv2 = _cv2()
    img = cv2.cvtColor(np.ascontiguousarray(frame_rgb), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    rect = clamp_rect(rect) if rect else None
    if rect:
        x, y, bw, bh = rect_px(rect, w, h)
        cv2.rectangle(img, (x, y), (x + bw, y + bh), (60, 220, 60), max(2, w // 320))
        if label:
            cv2.putText(img, label, (x, max(14, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, max(0.5, w / 1400), (60, 220, 60), 2, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise RuntimeError("Gagal membuat gambar pratinjau.")
    return buf.tobytes()


# ------------------------------------------------------------------ 2) & 3) linimasa papan skor
def _runs(mask):
    runs, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i)); start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def _median_filter(values, k=3):
    if len(values) < k:
        return values
    pad = k // 2
    padded = np.pad(values.astype(np.float32), pad, mode="edge")
    return np.array([np.median(padded[i:i + k]) for i in range(len(values))]) > 0.5


def _edge_presence(frames, ref, thr=0.30):
    """Papan skor terlihat bila tepi-tepi teksnya masih sama dengan referensi.

    Perbandingan piksel mentah gagal karena papan skor semi-transparan di atas lapangan yang
    bergerak: hampir semua piksel berubah walau angkanya tetap. Tepi tajam teks justru stabil,
    jadi korelasi peta tepi (high-pass) jauh lebih tahan gerakan kamera.
    """
    cv2 = _cv2()
    hp_ref = ref - cv2.GaussianBlur(ref, (0, 0), 1.0)
    hp_ref = hp_ref - hp_ref.mean()
    norm_ref = float(np.sqrt((hp_ref * hp_ref).sum()))
    if norm_ref < 1e-3:                                                # crop kosong: jangan mengarang 'hilang'
        return np.ones(len(frames), bool)
    vals = np.empty(len(frames), np.float32)
    for i, frame in enumerate(frames):
        hp = frame - cv2.GaussianBlur(frame, (0, 0), 1.0)
        hp = hp - hp.mean()
        denom = float(np.sqrt((hp * hp).sum())) * norm_ref + 1e-6
        vals[i] = float((hp * hp_ref).sum() / denom)
    return vals > thr


def analyze_timeline(crops, dt=0.5, long_match_minutes=8.0, source=None, rect=None):
    """crops: array (T, h, w) grayscale dari area papan skor, satu per `dt` detik.

    Bila `source` dan `rect` diberikan, angka skor dibaca lewat OCR dari pass keyframe 1280 px
    (crop 640 px terlalu kecil untuk tesseract). `crops` tetap dipakai untuk kehadiran papan skor.

    Mengembalikan:
      present        - bool per sampel: papan skor terlihat
      absent         - daftar (mulai, selesai) detik saat papan skor hilang
      blocks         - blok teks dan apakah blok itu 'jam' (volatil)
      changes        - perubahan angka skor yang MENETAP: [{t, strength, block}]
      scores         - bacaan OCR mentah: [{t, score, text}]
    """
    crops = np.asarray(crops)
    if crops.ndim != 3 or crops.shape[0] < 6:
        return {"present": np.ones(0, bool), "absent": [], "blocks": [], "changes": [], "scores": []}
    cv2 = _cv2()
    T, h, w = crops.shape
    f = crops.astype(np.float32)
    ref = np.median(f, axis=0)

    # kehadiran: papan skor hilang -> tepi teks tidak lagi cocok dengan referensi
    present = _median_filter(_edge_presence(f, ref).astype(np.float32), 3)

    # volatilitas kolom (jam berubah tiap detik)
    both = present[1:] & present[:-1]
    col_vol = np.zeros(w, np.float32)
    if both.sum() >= 4:
        step = (np.abs(f[1:] - f[:-1]) > 40)[both].any(axis=1)         # (n, w): kolom berubah
        col_vol = step.mean(axis=0)

    # blok teks dari profil tinta referensi
    gx = np.abs(cv2.Sobel(ref, cv2.CV_32F, 1, 0, ksize=3)).mean(axis=0)
    gy = np.abs(cv2.Sobel(ref, cv2.CV_32F, 0, 1, ksize=3)).mean(axis=0)
    ink = (gx + gy) > max(8.0, 0.18 * float((gx + gy).max()))
    gap = max(2, int(round(0.18 * h)))
    blocks, current = [], None
    for x in range(w):
        if ink[x]:
            if current is None:
                current = [x, x]
            elif x - current[1] <= gap:
                current[1] = x
            else:
                blocks.append(tuple(current)); current = [x, x]
    if current is not None:
        blocks.append(tuple(current))
    blocks = [(a, b + 1) for a, b in blocks if b - a >= 1]
    block_info = []
    for a, b in blocks:
        volatile = bool(col_vol[a:b].max() > 0.12) if b > a else False
        block_info.append({"x0": int(a), "x1": int(b), "volatile": volatile, "changes": 0})

    # perubahan menetap pada blok yang bukan jam
    K, L = 6, 40
    changes = []
    minutes = T * dt / 60.0
    for info in block_info:
        if info["volatile"]:
            continue
        blk = f[:, :, info["x0"]:info["x1"]]
        found = []
        t = K
        while t < T - K:
            if not (present[t - K:t].mean() > 0.8 and present[t:t + K].mean() > 0.8):
                t += 1; continue
            before = np.median(blk[t - K:t], axis=0)
            after = np.median(blk[t:t + K], axis=0)
            metric = float(np.abs(after - before).mean())
            if metric > 14.0:
                later_slice = blk[t + K:t + K + L][present[t + K:t + K + L]]
                later = np.median(later_slice, axis=0) if len(later_slice) >= 4 else after
                sustained = float(np.abs(later - after).mean()) < 10.0 and float(np.abs(later - before).mean()) > 10.0
                if sustained:
                    found.append({"t": round(t * dt, 2), "strength": round(min(metric / 60.0, 1.0), 3), "block": [info["x0"], info["x1"]]})
                    t += 2 * K
                    continue
            t += 1
        info["changes"] = len(found)
        if minutes >= long_match_minutes and found and len(found) / minutes > 0.8:
            info["volatile"] = True                                    # berubah tiap menit = menit jam
            continue
        changes.extend(found)

    changes.sort(key=lambda c: c["t"])
    merged = []
    for c in changes:                                                  # beberapa blok berubah bersamaan = satu perubahan
        if merged and c["t"] - merged[-1]["t"] <= 6.0:
            merged[-1]["strength"] = max(merged[-1]["strength"], c["strength"])
        else:
            merged.append(dict(c))

    # OCR lebih andal daripada perbandingan piksel: latar lapangan di belakang overlay bergerak,
    # sehingga hampir semua kolom tampak "volatile" dan perubahan skor terlewat.
    readings = []
    if source is not None and rect is not None:
        sparse, times = sample_crops(source, rect)
        readings = read_scores(sparse, times=times, present=present, dt=dt)
    if not readings:
        readings = read_scores(crops, dt, present=present)
    if readings:
        readings = [r for r in readings if _present_at(present, r["t"], dt)]   # buang bacaan saat papan skor hilang
        merged = _score_changes(readings)
    absent = [(round(a * dt, 2), round(b * dt, 2)) for a, b in _runs(~present) if (b - a) * dt >= 2.0]
    return {"present": present, "absent": absent, "blocks": block_info, "changes": merged, "scores": readings}


# ------------------------------------------------------------------ 5) OCR opsional
def ocr_available():
    return shutil.which("tesseract") is not None


# Skor wajib punya pemisah ("-", "–", ":" atau "|"). Tanpa pemisah, teks seperti "200"
# (tracker adu penalti) atau "441" (potongan jam) bisa salah dibaca sebagai skor.
_SCORE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–:|]\s*(\d{1,2})(?!\d)")
MAX_SCORE = 15


def parse_score_text(text):
    """'ARS 1 - 0 CHE' -> (1, 0). None bila tidak terbaca. Pola jam (mm:ss) ditolak lebih dulu.

    Papan skor bisa menaruh jam SEBELUM skor (mis. '54:19 COM 2-2 INT'). Pola jam dibuang dulu supaya
    angka menit tidak dibaca sebagai skor, lalu kandidat pertama yang masuk akal dipakai.
    """
    cleaned = str(text or "")
    masked = re.sub(r"\d{1,3}\s*:\s*\d{2}", " ", cleaned)              # buang "54:19"/"02:57" (jam pertandingan)
    for match in _SCORE_RE.finditer(masked):
        a, b = int(match.group(1)), int(match.group(2))
        if a <= MAX_SCORE and b <= MAX_SCORE:
            return (a, b)
    return None


def sample_crops(source, rect, width=1280, height=720, timeout=1800):
    """Crop papan skor pada keyframe saja (jauh lebih cepat daripada mendekode semua frame).

    Mengembalikan (crops grayscale (N, h, w), waktu absolut tiap frame). Timestamp diambil dari
    `showinfo` karena keyframe tidak berjarak tetap. Jumlah frame dan timestamp HARUS sama;
    bila tidak, hasilnya dibuang karena frame bisa bergeser dari waktunya.
    """
    ffmpeg = ffmpeg_path()
    x, y, w, h = rect_px(rect, width, height)
    if w < 8 or h < 4:
        return np.zeros((0, 0, 0), np.uint8), np.zeros(0, np.float32)
    vf = f"scale={width}:{height},crop={w}:{h}:{x}:{y},format=gray,showinfo"
    head = [ffmpeg, "-v", "info", "-skip_frame", "nokey", "-i", str(source)]
    tail = ["-vf", vf, "-f", "rawvideo", "pipe:1"]
    # -fps_mode (dan -vsync lama) adalah opsi OUTPUT: harus setelah -i, kalau tidak frame dan
    # timestamp-nya bisa tidak sepadan. Tanpa opsi ini FFmpeg menyisipkan frame duplikat.
    attempts = (["-fps_mode", "passthrough"], ["-vsync", "0"], [])
    for extra in attempts:
        cmd = head + extra + tail
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode != 0 or not result.stdout:
            continue
        count = len(result.stdout) // (w * h)
        times = [float(m) for m in re.findall(rb"pts_time:([0-9.]+)", result.stderr)]
        if count <= 0 or count != len(times):                          # jangan pakai frame yang tidak sepadan
            continue
        crops = np.frombuffer(result.stdout[: count * w * h], np.uint8).reshape(count, h, w)
        return crops, np.array(times, np.float32)
    return np.zeros((0, 0, 0), np.uint8), np.zeros(0, np.float32)


def _ocr_once(img_gray, scale, psm, timeout, whitelist=None):
    cv2 = _cv2()
    up = cv2.resize(img_gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    with tempfile.TemporaryDirectory() as tmp:                          # tesseract tidak bisa membaca /tmp
        path = Path(tmp) / "score.png"
        cv2.imwrite(str(path), up)
        cmd = ["tesseract", str(path), "stdout", "--psm", str(psm)]
        if whitelist:
            cmd += ["-c", f"tessedit_char_whitelist={whitelist}"]
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return None
    return out.stdout.decode("utf-8", "replace").strip()


_SCORE_WHITELIST = "0123456789-–:|"
_MAX_SCORE = 15


def _plausible_score(previous, score):
    """Skor hanya boleh tetap atau naik satu gol. Lompatan/turun = salah baca."""
    if previous is None:
        return True
    a, b = previous
    c, d = score
    return (c, d) == (a, b) or (c == a and d == b + 1) or (c == a + 1 and d == b)


_SCORE_REGIONS = {
    # Skor biasanya di kotak tengah; ambil hanya baris angka (jam di bawahnya jangan ikut).
    "digits": lambda w, h: (int(w * 0.36), int(h * 0.03), int(w * 0.64), max(1, int(h * 0.52))),
    "wide": lambda w, h: (int(w * 0.30), int(h * 0.03), int(w * 0.70), max(1, int(h * 0.52))),
    # Papan skor yang menaruh angka di sisi kanan/kiri (mis. "89:19 COM 3-4 INT").
    "right": lambda w, h: (int(w * 0.50), 0, int(w * 0.88), max(1, int(h * 0.60))),
    "left": lambda w, h: (int(w * 0.10), 0, int(w * 0.48), max(1, int(h * 0.60))),
    "mid": lambda w, h: (int(w * 0.16), 0, int(w * 0.76), max(1, int(h * 0.60))),
    "full": lambda w, h: (0, 0, w, h),
}

# Percobaan diurutkan dari yang paling sering benar: angka putih di kotak berwarna.
# Ambang putih 140/160 dipakai bergantian karena frame yang sedikit berbeda (tepi huruf)
# bisa membuat "1" terbaca "7"; kalau hasil pertama tidak masuk akal, percobaan berikutnya dipakai.
# Entri: (region, praproses, psm, pakai_whitelist). Papan skor yang menampilkan teks tim/jam
# butuh OCR bebas (tanpa whitelist), sedangkan potongan angka butuh whitelist agar "O" jadi "0".
_SCORE_ATTEMPTS = (
    ("digits", "white160", 7, True),
    ("digits", "white140", 7, True),
    ("full", "raw", 11, False),
    ("full", "raw", 13, False),
    ("digits", "raw", 7, True),
    ("wide", "white160", 7, True),
    ("wide", "raw", 7, True),
    ("right", "raw", 7, True),
    ("left", "raw", 7, True),
    ("full", "raw", 6, False),
    ("mid", "otsu", 13, True),
)


def _prepare_score_crop(img, region, prep):
    """Potong area skor lalu siapkan gambar untuk tesseract (skala + ambang opsional)."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    x0, y0, x1, y1 = _SCORE_REGIONS[region](w, h)
    sub = img[y0:y1, x0:x1]
    if sub.size == 0:
        return None
    scale = 4 if region == "full" else 6                   # crop penuh sudah besar; 4x cukup & lebih cepat
    up = cv2.resize(sub, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if prep == "raw":
        return up
    if prep.startswith("white"):
        _, out = cv2.threshold(up, int(prep[5:]), 255, cv2.THRESH_BINARY)
        return out
    _, otsu = cv2.threshold(up, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return otsu if prep == "otsu" else 255 - otsu


def _ocr_score_details(crop_gray, timeout=8, preferred=None, previous=None):
    """Coba beberapa potongan/praproses/psm, kembalikan (skor, teks, indeks percobaan).

    `preferred` berisi indeks percobaan yang sebelumnya berhasil, dicoba lebih dulu agar
    pembacaan seluruh pertandingan cepat dan konsisten. `previous` adalah skor terakhir yang
    sudah dikunci; kandidat yang melompat/turun ditolak supaya salah baca tidak jadi "gol".
    """
    if not ocr_available():
        return None, "", None
    cv2 = _cv2()
    img = np.ascontiguousarray(crop_gray)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)

    preferred = list(preferred or [])
    order = preferred + [i for i in range(len(_SCORE_ATTEMPTS)) if i not in preferred]
    for index in order:
        region, prep, psm, use_whitelist = _SCORE_ATTEMPTS[index]
        prepared = _prepare_score_crop(img, region, prep)
        if prepared is None:
            continue
        text = _ocr_once(
            prepared, 1, psm, timeout,
            whitelist=_SCORE_WHITELIST if use_whitelist else None,
        )
        if not text:
            continue
        score = parse_score_text(text)
        if score is None:
            continue
        if not _plausible_score(previous, score):
            continue
        return score, text, index
    return None, "", None


def ocr_score_value(crop_gray, timeout=8):
    """Baca pasangan skor dari crop papan skor. Kembalikan (skor, teks mentah)."""
    score, text, _ = _ocr_score_details(crop_gray, timeout=timeout)
    return score, text


def read_scores(crops, dt=None, times=None, every_s=6.0, timeout=8, present=None):
    """Baca angka skor lewat tesseract pada sampel jarang. crops: (T, h, w) grayscale.

    `times` dipakai bila timestamp tidak seragam (pass keyframe). Bila tidak ada, waktu = i * dt.
    `present` (mask per dt detik) dipakai untuk melewati frame saat papan skor tidak terlihat,
    sehingga OCR tidak membuang waktu pada replay/iklan. Mengembalikan [{t, score, text}].
    Skor yang tidak terbaca dilewati, bukan ditebak.
    """
    if not ocr_available():
        return []
    crops = np.asarray(crops)
    if crops.ndim != 3 or crops.shape[0] == 0:
        return []
    times = np.asarray(times, np.float32) if times is not None and len(times) == crops.shape[0] else None
    if times is None:
        if not dt:
            return []
        times = (np.arange(crops.shape[0], dtype=np.float32) * float(dt))
    readings, last_t, preferred = [], -1e9, []
    previous, streak, locked = None, 0, False
    for i in range(crops.shape[0]):
        t = float(times[i])
        if t - last_t < every_s:
            continue
        if present is not None and dt is not None and not _present_at(present, t, dt):
            continue
        last_t = t
        score, text, index = _ocr_score_details(
            crops[i], timeout=timeout, preferred=preferred,
            previous=previous if locked else None,
        )
        if score is None:
            continue
        if index is not None:
            preferred = [index] + [j for j in preferred if j != index][:3]
        if previous is not None and score == previous:
            streak += 1
        else:
            previous, streak = score, 1
        if streak >= 3:
            locked = True                                     # skor awal dikunci setelah 3 bacaan sepakat
        readings.append({"t": round(t, 2), "score": list(score), "text": text[:60]})
    return readings


def _present_at(present, t, dt):
    i = int(round(float(t) / dt))
    return 0 <= i < len(present) and bool(present[i])


def _stable_scores(readings, window_s=90.0):
    """Mode skor dalam jendela waktu: membuang salah baca tunggal, menyisakan tahapan yang menetap."""
    times = [r["t"] for r in readings]
    scores = [r["score"] for r in readings]
    stable = []
    for t in times:
        vals = [s for tt, s in zip(times, scores) if abs(tt - t) <= window_s]
        stable.append(Counter(vals).most_common(1)[0][0] if vals else None)
    return stable


def _refine_transition(readings, prev, new, t_approx, span=320.0):
    """Perkirakan rentang waktu gol: bacaan lama terakhir dan bacaan baru pertama yang bertahan."""
    pool = [(i, r) for i, r in enumerate(readings) if abs(r["t"] - t_approx) <= span]
    if not pool:
        return None, None
    scores = [r["score"] for r in readings]
    t_new = None
    for i, r in pool:
        if r["score"] != new:
            continue
        nxt = scores[i:i + 4]
        if sum(1 for s in nxt if s == new) >= 2:              # nilai baru harus bertahan, bukan salah baca
            t_new = r["t"]
            break
    if t_new is None:
        return None, None
    t_old = None
    for r in reversed([r for _, r in pool if r["t"] < t_new]):
        if r["score"] == prev:
            t_old = r["t"]
            break
    return t_old, t_new


def _score_changes(readings, min_sustain=2, window_s=90.0):
    """Perubahan skor yang MENETAP dari bacaan OCR: skor baru harus bertahan beberapa bacaan.

    Skor sepak bola tidak pernah turun dan naik paling banyak satu per gol, jadi bacaan yang
    melompat jauh (mis. '1-2' terbaca '13-0') ditolak. Bacaan mentah dihaluskan lewat mode bergulir
    karena satu frame bisa salah baca (grafik, iklan, close-up). Tiap perubahan menyimpan `window`
    (bacaan lama terakhir, bacaan baru pertama) supaya klip gol bisa mencakup seluruh rentang itu.
    """
    readings = [{"t": float(r["t"]), "score": tuple(r["score"])} for r in readings if r.get("score")]
    if len(readings) < 3:
        return []
    stable = _stable_scores(readings, window_s)
    changes, prev = [], None
    for r, s in zip(readings, stable):
        if s is None:
            continue
        if prev is None:
            prev = s
            continue
        if s == prev:
            continue
        rose = all(b >= a for a, b in zip(prev, s))
        jump = sum(s) - sum(prev)
        if rose and jump in (1, 2):
            t_old, t_new = _refine_transition(readings, prev, s, r["t"])
            t = (t_old + t_new) / 2.0 if t_old is not None else (t_new if t_new is not None else r["t"])
            changes.append({"t": round(float(t), 2), "strength": 1.0, "block": None, "source": "ocr",
                            "score": list(s), "previous": list(prev),
                            "window": [round(float(t_old), 2) if t_old is not None else None,
                                       round(float(t_new), 2) if t_new is not None else None]})
            prev = s
    # satu langkah bisa terdeteksi dua kali bila mode bergoyang di batas: buang duplikat berdekatan
    dedup = []
    for c in changes:
        if dedup and c["score"] == dedup[-1]["score"] and abs(c["t"] - dedup[-1]["t"]) <= 120.0:
            continue
        dedup.append(c)
    dedup.sort(key=lambda c: c["t"])
    return dedup


def read_match_clock(crop_gray, timeout=8):
    """Baca jam pertandingan (mm:ss) dari baris bawah papan skor. Mengembalikan detik, atau None."""
    if not ocr_available():
        return None
    cv2 = _cv2()
    img = np.ascontiguousarray(crop_gray)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    h, w = img.shape[:2]
    sub = img[int(h * 0.55):h, int(w * 0.30):int(w * 0.75)]
    if sub.size == 0:
        return None
    up = cv2.resize(sub, None, fx=6, fy=6, interpolation=cv2.INTER_CUBIC)
    _, otsu = cv2.threshold(up, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for prepared in (otsu, 255 - otsu):
        text = _ocr_once(prepared, 1, 7, timeout, whitelist="0123456789:")
        match = re.search(r"(\d{1,3}):(\d{2})", text or "")
        if match:
            return int(match.group(1)) * 60 + int(match.group(2))
    return None


def kickoff_from_clock(source, rect, start_t, width=1280, height=720, samples=6, step_s=12.0):
    """Waktu kick-off = waktu video - jam pertandingan. Dihitung dari beberapa frame yang jamnya terbaca.

    Mengembalikan detik kick-off (median), atau None bila jam terbaca di terlalu sedikit frame.
    """
    x, y, w, h = rect_px(rect, width, height)
    if w < 8 or h < 4:
        return None
    times = [start_t + 2.0 + i * step_s for i in range(samples)]
    frames = grab_frames(source, times, width, height)
    offsets = []
    for t, frame in zip(times, frames):
        clock = read_match_clock(frame[y:y + h, x:x + w])
        if clock is not None:
            offsets.append(t - clock)
    if len(offsets) < 3:
        return None
    return float(np.median(offsets))


def ocr_crop(crop_rgb, mask_cols=None, timeout=15):
    """Baca teks dari crop papan skor memakai tesseract. Kolom 'jam' bisa ditutup lewat mask_cols [(x0,x1)]."""
    if not ocr_available():
        return None
    cv2 = _cv2()
    img = cv2.cvtColor(np.ascontiguousarray(crop_rgb), cv2.COLOR_RGB2GRAY)
    for x0, x1 in mask_cols or []:
        img[:, max(0, x0):max(0, x1)] = int(np.median(img))
    scale = max(1, int(round(70 / max(img.shape[0], 1))))
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if img.mean() < 128:
        img = 255 - img                                                # tesseract lebih baik teks gelap di latar terang
    _, img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    img = cv2.copyMakeBorder(img, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "score.png"
        cv2.imwrite(str(path), img)
        try:
            out = subprocess.run(["tesseract", str(path), "stdout", "--psm", "7"], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return None
    return out.stdout.strip() if out.returncode == 0 else None
