"""Deteksi facecam otomatis untuk video gaming.

Prinsip: wajah webcam berada di posisi TETAP di salah satu sudut layar sepanjang
video, sedangkan wajah di dalam game bergerak. Jadi:
1. ambil beberapa frame dari rentang clip,
2. cari wajah di empat jendela sudut,
3. wajah yang muncul di hampir semua frame dengan posisi stabil = facecam,
4. perkirakan kotak overlay-nya dari ukuran wajah, lalu rapikan memakai tepi statis
   (border facecam) bila ada, dan tempelkan ke tepi layar bila hampir menyentuhnya.

Hasilnya perkiraan. Selalu ada pratinjau agar bisa diperiksa, dan pengguna bisa
menyesuaikan ukuran / sudutnya.
"""

import base64
import subprocess

import cv2
import numpy as np

try:
    from .multicam import video_size
    from .layouts import LayoutError
except ImportError:  # dijalankan dari folder backend/
    from multicam import video_size
    from layouts import LayoutError

SAMPLE_WIDTH = 1280
N_FRAMES = 8
MIN_SCORE = 0.5          # minimal persentase frame dengan wajah stabil di satu sudut

# jendela pencarian tiap sudut (x0, y0, x1, y1) sebagai pecahan frame
CORNER_WINDOWS = {
    "top_left":     (0.00, 0.00, 0.45, 0.52),
    "top_right":    (0.55, 0.00, 1.00, 0.52),
    "bottom_left":  (0.00, 0.48, 0.45, 1.00),
    "bottom_right": (0.55, 0.48, 1.00, 1.00),
}

_cascades = {}


def _cascade(name):
    if name not in _cascades:
        _cascades[name] = cv2.CascadeClassifier(cv2.data.haarcascades + name)
    return _cascades[name]


def sample_frames(ffmpeg_bin, source, start, duration, n=N_FRAMES):
    w, h = video_size(source)
    sh = max(2, int(round(SAMPLE_WIDTH * h / w / 2)) * 2)
    fps = max(0.05, n / max(duration, 1.0))
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-ss", str(start), "-t", str(duration), "-i", str(source),
        "-an", "-vf", f"fps={fps:.4f},scale={SAMPLE_WIDTH}:{sh},format=gray",
        "-f", "rawvideo", "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError("Pengambilan frame gagal.")
    size = SAMPLE_WIDTH * sh
    count = len(result.stdout) // size
    if count < 3:
        raise RuntimeError("Frame terlalu sedikit untuk mendeteksi facecam.")
    return np.frombuffer(result.stdout[: count * size], dtype=np.uint8).reshape(count, sh, SAMPLE_WIDTH)


def _faces_in(gray_window, frame_w):
    equalized = cv2.equalizeHist(gray_window)
    min_px = max(24, int(0.02 * frame_w))
    max_px = int(0.30 * frame_w)
    for name in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
        found = _cascade(name).detectMultiScale(
            equalized, scaleFactor=1.1, minNeighbors=6,
            minSize=(min_px, min_px), maxSize=(max_px, max_px),
        )
        if len(found):
            return [tuple(int(v) for v in f) for f in found]
    return []


def _find_face_per_corner(frames):
    """Untuk tiap sudut: wajah terbesar per frame (koordinat pecahan frame) atau None."""
    n, H, W = frames.shape
    per_corner = {}
    for corner, (fx0, fy0, fx1, fy1) in CORNER_WINDOWS.items():
        x0, y0, x1, y1 = int(fx0 * W), int(fy0 * H), int(fx1 * W), int(fy1 * H)
        dets = []
        for frame in frames:
            faces = _faces_in(frame[y0:y1, x0:x1], W)
            if not faces:
                dets.append(None)
                continue
            fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
            dets.append(((x0 + fx + fw / 2) / W, (y0 + fy + fh / 2) / H, fw / W, fh / H))
        per_corner[corner] = dets
    return per_corner


def _stable_score(dets, n):
    """Skor 0..1 = porsi frame yang wajahnya berada dekat posisi median (stabil)."""
    present = [d for d in dets if d is not None]
    if len(present) < 3:
        return 0.0, None
    cx = float(np.median([d[0] for d in present]))
    cy = float(np.median([d[1] for d in present]))
    inliers = [d for d in present if abs(d[0] - cx) < 0.03 and abs(d[1] - cy) < 0.05]
    if len(inliers) < 3:
        return 0.0, None
    face = (
        float(np.median([d[0] for d in inliers])), float(np.median([d[1] for d in inliers])),
        float(np.median([d[2] for d in inliers])), float(np.median([d[3] for d in inliers])),
    )
    return len(inliers) / n, face


def _heuristic_rect(face, W, H):
    """Perkirakan kotak webcam 16:9 dari kotak wajah (piksel)."""
    cx, cy, fw, fh = face[0] * W, face[1] * H, face[2] * W, face[3] * H
    cam_h = fh * 2.4
    cam_w = cam_h * 16 / 9
    x0, y0 = cx - cam_w * 0.5, cy - cam_h * 0.45
    x1, y1 = x0 + cam_w, y0 + cam_h
    # geser agar tetap di dalam frame
    dx = max(0 - x0, 0) + min(W - x1, 0)
    dy = max(0 - y0, 0) + min(H - y1, 0)
    return [x0 + dx, y0 + dy, x1 + dx, y1 + dy]


def _refine_with_edges(frames, rect, W, H):
    """Rapikan sisi dalam kotak memakai tepi statis (mis. border facecam) bila ada."""
    x0, y0, x1, y1 = rect
    cw, ch = x1 - x0, y1 - y0
    med = np.median(frames, axis=0).astype(np.float32)
    med = cv2.GaussianBlur(med, (3, 3), 0)
    gx = np.abs(cv2.Sobel(med, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(med, cv2.CV_32F, 0, 1, ksize=3))

    rows = slice(max(0, int(y0 + 0.25 * ch)), min(H, int(y1 - 0.25 * ch)))
    cols = slice(max(0, int(x0 + 0.25 * cw)), min(W, int(x1 - 0.25 * cw)))
    col_profile = gx[rows, :].mean(axis=0)
    row_profile = gy[:, cols].mean(axis=1)

    def pick(profile, lo, hi, outermost_first):
        lo, hi = max(1, int(lo)), min(len(profile) - 2, int(hi))
        if hi <= lo:
            return None
        seg = profile[lo:hi + 1]
        peak = float(seg.max())
        if peak < max(6.0, 3.0 * float(np.median(profile)) + 1e-6):
            return None
        strong = np.where(seg >= 0.6 * peak)[0]
        return lo + int(strong.min() if outermost_first == "min" else strong.max())

    flush = 0.06
    out = [x0, y0, x1, y1]
    if x0 > flush * W:
        e = pick(col_profile, x0 - 0.6 * cw, x0 + 0.3 * cw, "min")
        if e is not None:
            out[0] = e
    if x1 < (1 - flush) * W:
        e = pick(col_profile, x1 - 0.3 * cw, x1 + 0.6 * cw, "max")
        if e is not None:
            out[2] = e
    if y0 > flush * H:
        e = pick(row_profile, y0 - 0.6 * ch, y0 + 0.3 * ch, "min")
        if e is not None:
            out[1] = e
    if y1 < (1 - flush) * H:
        e = pick(row_profile, y1 - 0.3 * ch, y1 + 0.6 * ch, "max")
        if e is not None:
            out[3] = e

    # sanity: ukuran hasil tidak boleh menyimpang jauh dari perkiraan awal
    nw, nh = out[2] - out[0], out[3] - out[1]
    if not (0.6 * cw <= nw <= 1.8 * cw):
        out[0], out[2] = x0, x1
    if not (0.6 * ch <= nh <= 1.8 * ch):
        out[1], out[3] = y0, y1
    return out


def _snap_flush(rect, W, H, margin=0.10):
    x0, y0, x1, y1 = rect
    if x0 < margin * W:
        x0 = 0
    if y0 < margin * H:
        y0 = 0
    if x1 > (1 - margin) * W:
        x1 = W
    if y1 > (1 - margin) * H:
        y1 = H
    return [x0, y0, x1, y1]


def detect(source, start, duration, ffmpeg_bin, min_score=MIN_SCORE):
    """Kembalikan {"found": bool, "region": {x,y,w,h}|None, "corner", "confidence", ...}."""
    frames = sample_frames(ffmpeg_bin, source, start, duration)
    n, H, W = frames.shape
    per_corner = _find_face_per_corner(frames)

    best = None
    for corner, dets in per_corner.items():
        score, face = _stable_score(dets, n)
        if face is None:
            continue
        if best is None or (score, face[2]) > (best["score"], best["face"][2]):
            best = {"corner": corner, "score": score, "face": face}

    if best is None or best["score"] < min_score:
        return {"found": False, "region": None, "corner": None,
                "confidence": round(best["score"], 2) if best else 0.0}

    rect = _heuristic_rect(best["face"], W, H)
    rect = _refine_with_edges(frames, rect, W, H)
    rect = _snap_flush(rect, W, H)
    x0, y0, x1, y1 = rect
    region = {
        "x": round(max(0.0, x0 / W), 4), "y": round(max(0.0, y0 / H), 4),
        "w": round(min(1.0, (x1 - x0) / W), 4), "h": round(min(1.0, (y1 - y0) / H), 4),
    }
    region["w"] = min(region["w"], round(1.0 - region["x"], 4))
    region["h"] = min(region["h"], round(1.0 - region["y"], 4))
    return {"found": True, "region": region, "corner": best["corner"],
            "confidence": round(best["score"], 2)}


def scale_region(region, factor):
    """Perbesar/perkecil kotak di sekitar pusatnya, tetap di dalam frame."""
    try:
        factor = float(factor)
    except (TypeError, ValueError):
        raise LayoutError("facecam_scale harus angka.")
    if not (0.5 <= factor <= 1.8):
        raise LayoutError("facecam_scale harus antara 0.5 dan 1.8.")
    cx, cy = region["x"] + region["w"] / 2, region["y"] + region["h"] / 2
    w, h = min(1.0, region["w"] * factor), min(1.0, region["h"] * factor)
    x = min(max(cx - w / 2, 0.0), 1.0 - w)
    y = min(max(cy - h / 2, 0.0), 1.0 - h)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def preview(ffmpeg_bin, source, start, duration, region):
    """Frame tengah clip dengan kotak facecam digambar, sebagai data URL JPEG kecil."""
    mid = start + duration / 2
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-ss", str(mid), "-i", str(source), "-frames:v", "1",
        "-f", "image2pipe", "-vcodec", "png", "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError("Gagal mengambil frame pratinjau.")
    img = cv2.imdecode(np.frombuffer(result.stdout, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError("Gagal membaca frame pratinjau.")
    h, w = img.shape[:2]
    scale = 640 / w
    img = cv2.resize(img, (640, int(h * scale)))
    H, W = img.shape[:2]
    if region:
        p0 = (int(region["x"] * W), int(region["y"] * H))
        p1 = (int((region["x"] + region["w"]) * W) - 1, int((region["y"] + region["h"]) * H) - 1)
        cv2.rectangle(img, p0, p1, (0, 255, 0), 3)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise RuntimeError("Gagal membuat pratinjau.")
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
