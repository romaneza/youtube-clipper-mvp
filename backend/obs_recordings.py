"""Rekaman layar: hasil rekam OBS dan rekam window bawaan app.

Folder OBS default adalah ~/Movies (bisa diganti lewat OBS_RECORDINGS_DIR).
Rekaman bawaan app disimpan di data/captures. Kedua folder hanya dibaca di sini;
klip hasil potong ditulis ke folder render aplikasi.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

EXTENSIONS = (".mkv", ".mp4", ".mov", ".flv", ".ts")
MAX_CLIP_SECONDS = 3600
_DATA = Path(os.environ.get("MENOCLIPPER_DATA") or (Path(__file__).resolve().parent.parent / "data"))
CAPTURES = _DATA / "captures"


def recordings_dir():
    return Path(os.environ.get("OBS_RECORDINGS_DIR") or Path.home() / "Movies")


def roots():
    return [recordings_dir(), CAPTURES]


def _safe_path(name):
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("Nama file tidak valid.")
    for root in roots():
        resolved_root = root.resolve()
        path = (resolved_root / name).resolve()
        if path.parent == resolved_root and path.is_file():
            if path.suffix.lower() not in EXTENSIONS:
                raise ValueError("Format file tidak didukung.")
            return path
    raise ValueError("File rekaman tidak ditemukan.")


def list_recordings(limit=100):
    items = []
    for root in roots():
        if not root.is_dir():
            continue
        source = "app" if root == CAPTURES else "obs"
        for path in root.iterdir():
            if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
                continue
            stat = path.stat()
            items.append({
                "name": path.name,
                "size": stat.st_size,
                "modified": stat.st_mtime,
                "source": source,
            })
    items.sort(key=lambda item: item["modified"], reverse=True)
    return items[:limit]


def duration_of(name):
    path = _safe_path(name)
    ffprobe = os.environ.get("MENOCLIPPER_FFPROBE") or shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


def resolve(name):
    return _safe_path(name)


def cut(name, start, end, out_path, audio_offset=0.0):
    """Potong rentang dari file rekaman. Di-encode ulang agar potongan tepat di detik yang ditandai
    (copy hanya berhenti di keyframe, sehingga IN bisa meleset).

    ``audio_offset`` (detik) menggeser audio terhadap video: nilai positif menunda
    audio (audio yang dulu terdengar mendahului video), nilai negatif memajukannya.
    """
    path = _safe_path(name)
    if start < 0 or end <= start:
        raise ValueError("Rentang klip tidak valid.")
    if end - start > MAX_CLIP_SECONDS:
        raise ValueError("Klip maksimal 60 menit.")
    ffmpeg = os.environ.get("MENOCLIPPER_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{start:.3f}", "-i", str(path), "-t", f"{end - start:.3f}"]
    if audio_offset:
        cmd += ["-itsoffset", f"{audio_offset:.3f}", "-i", str(path)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out_path)]
    if audio_offset:
        cmd += ["-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0 or not Path(out_path).is_file():
        raise RuntimeError(f"Gagal memotong rekaman: {result.stderr[-300:]}")
    return {"start": round(start, 2), "end": round(end, 2), "duration": round(end - start, 2)}


def shift_audio(name, offset, out_path):
    """Geser audio rekaman terhadap video tanpa mengubah video (stream copy video).

    ``offset`` positif menunda audio, negatif memajukannya. Dipakai untuk
    mengoreksi geser konstan audio/video hasil rekam.
    """
    path = _safe_path(name)
    if not offset:
        raise ValueError("Geser audio tidak boleh nol.")
    ffmpeg = os.environ.get("MENOCLIPPER_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(path), "-itsoffset", f"{offset:.3f}", "-i", str(path),
           "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-shortest",
           "-movflags", "+faststart", str(out_path)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0 or not Path(out_path).is_file():
        Path(out_path).unlink(missing_ok=True)
        raise RuntimeError(f"Gagal menggeser audio: {result.stderr[-300:]}")
    return {"offset": round(offset, 3)}


def safe_stem(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem)[:60]
