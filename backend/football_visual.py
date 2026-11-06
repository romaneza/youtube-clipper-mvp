"""Football Highlights — pemindaian visual kasar (coarse scan) satu kali jalan.

Satu proses FFmpeg menghasilkan frame 640 px pada 2 fps; dari tiap frame dihitung:
  motion  - perubahan antarframe (kamera bergeser cepat / aksi)
  green   - rasio piksel hijau lapangan (turun saat close-up / selebrasi / iklan)
  cut     - perpindahan kamera (perubahan histogram besar)
  crop    - potongan area papan skor (untuk mendeteksi hilang/berubahnya papan skor)
Tidak ada model berat; hanya numpy + OpenCV.
"""

import subprocess

import numpy as np

try:
    from . import football_scoreboard as _sb
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoreboard as _sb

FPS = 2.0
WIDTH = 640


def scan(source, duration, size, rect=None, ffmpeg=None, progress=None, fps=FPS, width=WIDTH):
    cv2 = _sb._cv2()
    src_w, src_h = size
    height = int(round(width * src_h / float(src_w) / 2.0)) * 2
    frame_bytes = width * height * 3
    crop = _sb.rect_px(rect, width, height) if rect else None
    cmd = [ffmpeg or _sb.ffmpeg_path(), "-v", "error", "-i", str(source), "-an", "-vf", f"fps={fps},scale={width}:{height}",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    motion, green, cuts, crops = [], [], [], []
    prev_gray, prev_hist = None, None
    expected = max(1, int(duration * fps))
    try:
        while True:
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
            small = cv2.resize(frame, (160, int(round(160 * height / width))), interpolation=cv2.INTER_AREA)
            gray_small = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
            is_green = (hsv[..., 0] >= 35) & (hsv[..., 0] <= 85) & (hsv[..., 1] > 60) & (hsv[..., 2] > 50)
            green.append(float(is_green.mean()))
            hist = cv2.calcHist([gray_small], [0], None, [32], [0, 256]).ravel()
            hist = hist / max(hist.sum(), 1.0)
            if prev_gray is None:
                motion.append(0.0); cuts.append(False)
            else:
                motion.append(float(np.abs(gray_small.astype(np.int16) - prev_gray.astype(np.int16)).mean()))
                cuts.append(bool(0.5 * np.abs(hist - prev_hist).sum() > 0.35))
            prev_gray, prev_hist = gray_small, hist
            if crop:
                x, y, w, h = crop
                crops.append(cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_RGB2GRAY))
            if progress and len(motion) % 120 == 0:
                progress(min(0.99, len(motion) / expected))
    finally:
        proc.stdout.close()
        proc.terminate() if proc.poll() is None else None
        proc.wait()
    return {
        "step": 1.0 / fps,
        "motion": np.array(motion, np.float32), "green": np.array(green, np.float32), "cut": np.array(cuts, bool),
        "crops": np.stack(crops) if crops else None, "size": [width, height],
    }
