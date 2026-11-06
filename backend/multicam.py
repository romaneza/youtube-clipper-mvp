"""Perencana layout otomatis untuk podcast multi-kamera.

Ide: video multi-kamera sudah "dipotong" per kamera, jadi cukup
1. cari titik pergantian shot (filter scene FFmpeg),
2. hitung jumlah wajah di tiap shot,
3. pilih layout per shot:
   - tepat 1 wajah yang cukup besar  -> talking_head (crop statis ke wajah itu)
   - 2+ wajah, shot lebar, atau tidak yakin -> blur_landscape (tetap 9:16)

Aturan emasnya: kalau ragu, pakai blur_landscape. Hasilnya selalu enak ditonton,
walau tidak sepintar crop wajah.
"""

import os
import re
import subprocess

import cv2
import numpy as np

try:
    from .layouts import LayoutError
except ImportError:  # dijalankan dari folder backend/
    from layouts import LayoutError

DEFAULTS = {
    "cut_threshold": 0.30,   # sensitivitas deteksi pergantian shot (0.1-0.9)
    "min_face_frac": 0.06,   # lebar wajah minimum (pecahan lebar frame) agar dianggap shot 1 orang
    "min_shot": 1.0,         # shot lebih pendek dari ini digabung ke tetangganya (detik)
}

SAMPLE_FPS = 3
SAMPLE_WIDTH = 480
TRACK_WIDTH = 400        # cukup besar agar wajah menoleh tetap terdeteksi
TRACK_MIN_FACE_FRAC = 0.13  # wajah harus selebar ini agar dianggap close-up 1 orang
INHERIT_MAX = 4.0        # celah tanpa wajah <= ini dianggap orang yang sama, tetap di-track
MAX_FRAMES_PER_SHOT = 6   # cukup untuk menentukan jumlah orang; menjaga proses tetap cepat


def _opt(params, key, lo, hi):
    value = (params or {}).get(key, DEFAULTS[key])
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise LayoutError(f"Parameter '{key}' harus angka.")
    if not (lo <= value <= hi):
        raise LayoutError(f"Parameter '{key}' harus antara {lo} dan {hi}.")
    return value


def video_size(source):
    cap = cv2.VideoCapture(str(source))
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        cap.release()
    if w <= 0 or h <= 0:
        raise RuntimeError("Tidak bisa membaca ukuran video.")
    return w, h


def detect_cuts(ffmpeg_bin, source, start, duration, threshold):
    """Waktu pergantian shot (detik, relatif ke awal clip)."""
    cmd = [
        ffmpeg_bin, "-hide_banner", "-nostats",
        "-ss", str(start), "-t", str(duration), "-i", str(source),
        "-an", "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError("Deteksi pergantian shot gagal.")
    times = sorted({round(float(t), 3) for t in re.findall(r"pts_time:([0-9.]+)", result.stderr)})
    return [t for t in times if 0.05 < t < duration - 0.05]


def sample_frames(ffmpeg_bin, source, start, duration):
    """Frame grayscale kecil pada SAMPLE_FPS, dibaca sekali berurutan lewat pipe."""
    w, h = video_size(source)
    sh = max(2, int(round(SAMPLE_WIDTH * h / w / 2)) * 2)
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-ss", str(start), "-t", str(duration), "-i", str(source),
        "-an", "-vf", f"fps={SAMPLE_FPS},scale={SAMPLE_WIDTH}:{sh},format=gray",
        "-f", "rawvideo", "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError("Pengambilan frame gagal.")
    size = SAMPLE_WIDTH * sh
    n = len(result.stdout) // size
    if n == 0:
        raise RuntimeError("Tidak ada frame yang terbaca.")
    frames = np.frombuffer(result.stdout[: n * size], dtype=np.uint8).reshape(n, sh, SAMPLE_WIDTH)
    return frames


_classifier = None


def _faces(frame):
    global _classifier
    if _classifier is None:
        _classifier = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
    found = _classifier.detectMultiScale(
        cv2.equalizeHist(frame), scaleFactor=1.1, minNeighbors=5, minSize=(16, 16)
    )
    return [tuple(int(v) for v in f) for f in found]


def _median(values, default=0.0):
    return float(np.median(values)) if len(values) else default


def classify_shot(frames_faces, frame_width, min_face_frac):
    """frames_faces: daftar daftar-wajah per frame dalam satu shot."""
    total = len(frames_faces)
    if total == 0:
        return {"layout": "blur_landscape", "reason": "tidak ada sampel", "faces": 0}

    counts = [len(f) for f in frames_faces]
    multi = sum(1 for c in counts if c >= 2) / total
    single = sum(1 for c in counts if c == 1) / total

    if multi >= 0.34:
        return {"layout": "blur_landscape", "reason": "2+ orang", "faces": int(round(_median(counts)))}

    if single >= 0.5:
        biggest = [max(f, key=lambda r: r[2] * r[3]) for f in frames_faces if len(f) == 1]
        face_frac = _median([r[2] / frame_width for r in biggest])
        focus_x = _median([(r[0] + r[2] / 2) / frame_width for r in biggest], 0.5)
        if face_frac >= min_face_frac:
            return {
                "layout": "talking_head",
                "params": {"focus_x": round(min(max(focus_x, 0.0), 1.0), 3)},
                "reason": "1 orang",
                "faces": 1,
                "face_frac": round(face_frac, 3),
            }
        return {"layout": "blur_landscape", "reason": "wajah terlalu kecil (shot lebar)", "faces": 1,
                "face_frac": round(face_frac, 3)}

    return {"layout": "blur_landscape", "reason": "wajah tidak terdeteksi", "faces": 0}


_profile_classifier = None


def _profile_faces(frame):
    """Wajah profil (kiri/kanan) untuk melengkapi deteksi frontal."""
    global _profile_classifier
    if _profile_classifier is None:
        _profile_classifier = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_profileface.xml"
        )
    image = cv2.equalizeHist(frame)
    out = [tuple(int(v) for v in f) for f in _profile_classifier.detectMultiScale(
        image, scaleFactor=1.1, minNeighbors=5, minSize=(16, 16)
    )]
    width = frame.shape[1]
    flipped = cv2.flip(image, 1)
    for (x, y, w, h) in _profile_classifier.detectMultiScale(
        flipped, scaleFactor=1.1, minNeighbors=5, minSize=(16, 16)
    ):
        out.append((int(width - x - w), int(y), int(w), int(h)))
    return out


def _any_faces(frame):
    """Deteksi frontal; jika kosong coba profil (lebih lambat, hanya saat perlu)."""
    frontal = _faces(frame)
    if frontal:
        return frontal
    return _profile_faces(frame)


_relaxed_frontal = None
_relaxed_profile = None


def _relaxed_faces(frame):
    """Deteksi wajah dengan ambang longgar untuk close-up yang sedang menoleh.

    Dipakai hanya saat sebuah shot pendek sama sekali tidak punya deteksi frontal.
    Mengembalikan daftar (x_tengah 0..1, lebar 0..1).
    """
    global _relaxed_frontal, _relaxed_profile
    if _relaxed_frontal is None:
        _relaxed_frontal = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        _relaxed_profile = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_profileface.xml"
        )
    image = cv2.equalizeHist(frame)
    width = frame.shape[1]
    found = []
    for cascade, flip in (
        (_relaxed_frontal, False),
        (_relaxed_profile, False),
        (_relaxed_profile, True),
    ):
        source = cv2.flip(image, 1) if flip else image
        for x, y, w, h in cascade.detectMultiScale(
            source, scaleFactor=1.05, minNeighbors=4, minSize=(20, 20)
        ):
            centre = width - x - w / 2 if flip else x + w / 2
            found.append((centre / width, w / width))
    return found


def _smooth_track(raw, window=3):
    """Isi celah deteksi, buang loncatan sesaat, lalu haluskan dengan median bergerak."""
    times = [t for t, _ in raw]
    values = [f for _, f in raw]
    if not any(f is not None for f in values):
        return [(t, 0.5) for t in times]

    def fill(vals):
        known = [(i, f) for i, f in enumerate(vals) if f is not None]
        out = list(vals)
        if not known:
            return out
        for i in range(len(out)):
            if out[i] is not None:
                continue
            left = next(((j, f) for j, f in reversed(known) if j < i), None)
            right = next(((j, f) for j, f in known if j > i), None)
            if left and right:
                out[i] = left[1] + (right[1] - left[1]) * (i - left[0]) / (right[0] - left[0])
            elif left:
                out[i] = left[1]
            else:
                out[i] = right[1]
        return out

    # Deteksi wajah kadang salah bidik 1-2 frame (mis. 0.11 padahal subjek di 0.55).
    # Nilai yang menyimpang jauh dari median tetangga dibuang, lalu celahnya diisi.
    known = [(i, f) for i, f in enumerate(values) if f is not None]
    sequence = [f for _, f in known]
    cleaned = list(values)
    for k, (i, f) in enumerate(known):
        # Jendela 9 sampel, digeser agar tetap di dalam data di awal/akhir klip.
        lo = max(0, min(k - 4, len(sequence) - 9))
        hi = min(len(sequence), lo + 9)
        if abs(f - float(np.median(sequence[lo:hi]))) > 0.22:
            cleaned[i] = None

    filled = fill(cleaned)

    count = len(filled)
    half = max(0, window // 2)
    smoothed = []
    for i in range(count):
        lo, hi = max(0, i - half), min(count, i + half + 1)
        smoothed.append(float(np.median(filled[lo:hi])))
    return [(times[i], min(max(smoothed[i], 0.0), 1.0)) for i in range(count)]


def _simplify_track(points, tolerance=0.006):
    """Buang titik yang masih terwakili garis lurus antar tetangganya."""
    if len(points) <= 2:
        return points
    kept = [points[0]]
    for i in range(1, len(points) - 1):
        t0, f0 = kept[-1]
        t1, f1 = points[i]
        t2, f2 = points[i + 1]
        if t2 <= t0:
            continue
        predicted = f0 + (f2 - f0) * (t1 - t0) / (t2 - t0)
        if abs(f1 - predicted) > tolerance:
            kept.append(points[i])
    kept.append(points[-1])
    return kept


_TRACK_CACHE = {}


def drop_cache_for(job_id):
    """Hapus cache tracking milik satu job (dipakai saat proyek dihapus)."""
    for key in list(_TRACK_CACHE):
        if job_id in str(key[0]):
            _TRACK_CACHE.pop(key, None)


def center_track(source, start, duration, ffmpeg_bin, params=None):
    """Trajektori fokus horizontal untuk layout Center.

    Mengembalikan {"points": [(detik, fokus 0..1), ...], "tracked": bool}.
    Fokus 0.5 = crop tengah biasa. Untuk shot close-up satu orang, fokus mengikuti
    wajah dari waktu ke waktu sehingga orang selalu di tengah.
    """
    params = params or {}
    duration = float(duration)
    cut_threshold = _opt(params, "cut_threshold", 0.1, 0.9)
    min_shot = _opt(params, "min_shot", 0.3, 5.0)
    # Wajah harus cukup besar agar dianggap close-up satu orang. Shot medium dengan
    # 2 orang (wajah ~0.10 lebar frame) tidak di-track supaya crop tidak meloncat.
    min_face_frac = max(_opt(params, "min_face_frac", 0.02, 0.4), TRACK_MIN_FACE_FRAC)

    try:
        mtime = os.path.getmtime(source)
    except OSError:
        mtime = 0
    key = (str(source), round(start, 2), round(duration, 2), mtime,
           cut_threshold, min_face_frac, min_shot)
    cached = _TRACK_CACHE.get(key)
    if cached is not None:
        return cached

    cuts = detect_cuts(ffmpeg_bin, source, start, duration, cut_threshold)
    frames = sample_frames(ffmpeg_bin, source, start, duration)
    frame_width = TRACK_WIDTH
    frontal_cache = {}
    profile_cache = {}

    def small(i):
        frame = frames[i]
        height = max(2, int(round(frame.shape[0] * TRACK_WIDTH / frame.shape[1])))
        return cv2.resize(frame, (TRACK_WIDTH, height))

    def frontal(i):
        if i not in frontal_cache:
            frontal_cache[i] = _faces(small(i))
        return frontal_cache[i]

    def profile(i):
        if i not in profile_cache:
            profile_cache[i] = _profile_faces(small(i))
        return profile_cache[i]

    def relaxed_subject(a, b):
        """Fokus subjek untuk shot pendek yang wajahnya gagal dideteksi (menoleh)."""
        lo, hi = (a + 0.05, b - 0.05) if b - a > 0.4 else (a, b)
        detections = []
        for i in range(len(frames)):
            if lo <= i / SAMPLE_FPS < hi:
                detections.extend(
                    (x, w) for x, w in _relaxed_faces(frames[i]) if w >= 0.10
                )
        if not detections:
            return None, False
        detections.sort()
        clusters = []
        for x, w in detections:
            if clusters and x - clusters[-1][-1][0] <= 0.12:
                clusters[-1].append((x, w))
            else:
                clusters.append([(x, w)])
        clusters.sort(
            key=lambda cluster: float(np.median([w for _, w in cluster])),
            reverse=True,
        )
        best = clusters[0]
        best_width = float(np.median([w for _, w in best]))
        if len(clusters) > 1:
            second_width = float(np.median([w for _, w in clusters[1]]))
            # Dua wajah yang ukurannya mirip = shot 2 orang; jangan crop ke salah satu.
            if second_width >= best_width * 0.8:
                return None, True
        return float(np.median([x for x, _ in best])), False

    bounds = [0.0] + cuts + [duration]
    shots = []
    for a, b in zip(bounds, bounds[1:]):
        lo, hi = (a + 0.15, b - 0.15) if b - a > 0.6 else (a, b)
        idx = [i for i in range(len(frames)) if lo <= i / SAMPLE_FPS < hi]
        if not idx:
            mid = int(round(((a + b) / 2) * SAMPLE_FPS))
            idx = [min(max(mid, 0), len(frames) - 1)]

        # Frontal dulu (cepat). Profil hanya dipakai bila mayoritas frame gagal
        # dideteksi, dan hanya setelah dicek lewat beberapa frame contoh.
        faces = [frontal(i) for i in idx]
        if sum(1 for f in faces if len(f) == 1) < len(idx) * 0.5:
            probe = idx[::max(1, len(idx) // 5)][:5]
            probe_faces = [frontal(i) or profile(i) for i in probe]
            if sum(1 for f in probe_faces if len(f) == 1) >= max(2, int(0.6 * len(probe_faces))):
                faces = [f or profile(i) for i, f in zip(idx, faces)]

        counts = [len(f) for f in faces]
        total = len(counts)
        multi = sum(1 for c in counts if c >= 2) / total
        singles = [f[0] for f in faces if len(f) == 1]
        face_frac = _median([r[2] / frame_width for r in singles]) if singles else 0.0
        # Shot close-up satu orang: hampir tidak ada frame 2+ wajah, mayoritas frame
        # berisi satu wajah yang cukup besar.
        tracked = (
            total > 0
            and multi < 0.20
            and len(singles) / total >= 0.50
            and face_frac >= min_face_frac
        )
        if not tracked:
            shots.append(
                {"start": a, "end": b, "tracked": False, "points": [], "multi": multi}
            )
            continue

        raw = []
        for i, found in zip(idx, faces):
            if len(found) != 1:
                # Frontal gagal (orang menoleh): profil masih bisa mengikuti wajah
                # yang sama, jadi pakai bila tepat satu dan ukurannya close-up.
                relaxed = [
                    r for r in profile(i) if r[2] / frame_width >= min_face_frac * 0.7
                ]
                found = relaxed if len(relaxed) == 1 else found
            if len(found) == 1:
                r = found[0]
                raw.append((i / SAMPLE_FPS, (r[0] + r[2] / 2) / frame_width))
            else:
                raw.append((i / SAMPLE_FPS, None))
        simplified = [
            (max(a, min(b, t)), min(max(f, 0.0), 1.0))
            for t, f in _simplify_track(_smooth_track(raw))
        ]
        shots.append({"start": a, "end": b, "tracked": True, "points": simplified})

    # Shot tanpa wajah yang SINGKAT biasanya cuma celah deteksi pada close-up yang
    # sama (orang menoleh / membelakangi kamera): ikut fokus close-up terdekat agar
    # tidak meloncat ke tengah. Shot panjang tanpa wajah (mis. shot lebar 2-3 orang)
    # tetap crop tengah.
    for i, shot in enumerate(shots):
        if shot["tracked"] or shot["end"] - shot["start"] > INHERIT_MAX:
            continue
        # Shot yang jelas berisi 2+ orang jangan dipaksa crop ke satu wajah.
        if shot.get("multi", 0.0) >= 0.15:
            continue
        focus, ambiguous = relaxed_subject(shot["start"], shot["end"])
        if ambiguous:
            continue
        if focus is None:
            before = next(
                (shots[j] for j in range(i - 1, -1, -1) if shots[j]["tracked"]), None
            )
            after = next(
                (shots[j] for j in range(i + 1, len(shots)) if shots[j]["tracked"]), None
            )
            neighbor = before or after
            if neighbor is None:
                continue
            focus = (
                neighbor["points"][-1][1]
                if neighbor is before
                else neighbor["points"][0][1]
            )
        shot["tracked"] = True
        shot["points"] = [(shot["start"], focus), (shot["end"], focus)]

    tracked_any = any(shot["tracked"] for shot in shots)
    points = []
    for shot in shots:
        if shot["tracked"]:
            points.extend(shot["points"])
        else:
            points.append((shot["start"], 0.5))
            points.append((shot["end"], 0.5))

    points.sort(key=lambda p: p[0])
    # Buang titik berurutan yang praktis sama, dan pastikan mulai dari 0.
    deduped = []
    for t, f in points:
        if deduped and abs(deduped[-1][0] - t) < 1e-4:
            deduped[-1] = (t, f)
        elif deduped and abs(deduped[-1][1] - f) < 1e-4 and abs(deduped[-1][0] - t) < 0.5:
            continue
        else:
            deduped.append((t, f))
    if not deduped or deduped[0][0] > 0:
        deduped.insert(0, (0.0, deduped[0][1] if deduped else 0.5))
    result = {"points": deduped, "tracked": tracked_any}
    _TRACK_CACHE[key] = result
    if len(_TRACK_CACHE) > 64:
        _TRACK_CACHE.pop(next(iter(_TRACK_CACHE)))
    return result


def center_focus(source, start, duration, ffmpeg_bin, params=None):
    """Fokus dominan (0..1) untuk clip satu orang; None jika crop tengah biasa."""
    track = center_track(source, start, duration, ffmpeg_bin, params)
    values = [f for _, f in track["points"] if abs(f - 0.5) > 0.005]
    if not values:
        return None
    return round(_median(values), 4)


def _merge(segments, min_shot):
    """Gabungkan shot terlalu pendek, lalu segmen bertetangga yang layout-nya sama."""
    segs = [dict(s) for s in segments]

    # 1) shot pendek ikut tetangga (sebelumnya; kalau di awal, berikutnya)
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for i, s in enumerate(segs):
            if s["end"] - s["start"] < min_shot:
                if i > 0:
                    segs[i - 1]["end"] = s["end"]
                else:
                    segs[1]["start"] = s["start"]
                del segs[i]
                changed = True
                break

    # 2) gabung segmen sama (talking_head hanya jika fokusnya berdekatan)
    merged = [segs[0]]
    for s in segs[1:]:
        last = merged[-1]
        same = last["layout"] == s["layout"]
        if same and s["layout"] == "talking_head":
            same = abs(last["params"]["focus_x"] - s["params"]["focus_x"]) < 0.06
        if same:
            if s["layout"] == "talking_head":
                d1 = last["end"] - last["start"]
                d2 = s["end"] - s["start"]
                last["params"]["focus_x"] = round(
                    (last["params"]["focus_x"] * d1 + s["params"]["focus_x"] * d2) / (d1 + d2), 3
                )
            last["end"] = s["end"]
        else:
            merged.append(s)
    return merged


def plan(source, start, duration, ffmpeg_bin, params=None):
    """Kembalikan {"segments": [...], "shots": jumlah shot asli} untuk satu clip."""
    cut_threshold = _opt(params, "cut_threshold", 0.1, 0.9)
    min_face_frac = _opt(params, "min_face_frac", 0.02, 0.4)
    min_shot = _opt(params, "min_shot", 0.3, 5.0)

    duration = float(duration)
    cuts = detect_cuts(ffmpeg_bin, source, start, duration, cut_threshold)
    frames = sample_frames(ffmpeg_bin, source, start, duration)
    frame_width = frames.shape[2]
    cache = {}
    profile_cache = {}

    def detect(i):
        if i not in cache:
            cache[i] = _faces(frames[i])
        return cache[i]

    def profile(i):
        if i not in profile_cache:
            profile_cache[i] = _profile_faces(frames[i])
        return profile_cache[i]

    def refine_focus(idx, focus_x):
        """Pusat wajah yang paling konsisten sepanjang satu shot.

        Detektor frontal per frame bisa menandai tekstur latar sebagai wajah,
        sementara wajah asli hanya tertangkap detektor profil (atau di frame
        lain). Karena itu semua deteksi digabung, kotak yang jauh lebih kecil
        dari wajah terbesar di frame yang sama dibuang, lalu cluster pusat yang
        total lebarnya paling besar dipakai. Nilai lama dipertahankan kecuali
        cluster terbaik memang berbeda posisi.
        """
        detections = []
        for i in idx:
            faces = list(detect(i)) + list(profile(i))
            if not faces:
                continue
            widest = max(f[2] for f in faces)
            for x, _, w, _ in faces:
                if w >= widest * 0.6:
                    detections.append(((x + w / 2) / frame_width, w / frame_width))
        if not detections:
            return focus_x

        detections.sort()
        clusters = []
        for centre, width in detections:
            if clusters and centre - clusters[-1][-1][0] <= 0.08:
                clusters[-1].append((centre, width))
            else:
                clusters.append([(centre, width)])
        best = max(clusters, key=lambda c: sum(w * w for _, w in c))
        total = sum(w for _, w in best)
        centre = sum(c * w for c, w in best) / total
        if abs(centre - focus_x) > 0.08:
            return round(min(max(centre, 0.0), 1.0), 3)
        return focus_x

    bounds = [0.0] + cuts + [duration]
    segments = []
    for a, b in zip(bounds, bounds[1:]):
        # buang 0,25 dtk di tepi shot agar frame transisi tidak ikut dihitung
        lo, hi = (a + 0.25, b - 0.25) if b - a > 0.8 else (a, b)
        idx = [i for i in range(len(frames)) if lo <= i / SAMPLE_FPS < hi]
        if len(idx) > MAX_FRAMES_PER_SHOT:
            pick = np.linspace(0, len(idx) - 1, MAX_FRAMES_PER_SHOT).round().astype(int)
            idx = [idx[k] for k in pick]
        info = classify_shot([detect(i) for i in idx], frame_width, min_face_frac)
        if info["layout"] == "talking_head":
            info["params"]["focus_x"] = refine_focus(idx, info["params"]["focus_x"])
        seg = {"start": a, "end": b, "layout": info["layout"],
               "params": info.get("params", {}), "info": info}
        segments.append(seg)

    shots = len(segments)
    segments = _merge(segments, min_shot)
    segments[0]["start"] = 0.0
    segments[-1]["end"] = duration
    return {"segments": segments, "shots": shots}
