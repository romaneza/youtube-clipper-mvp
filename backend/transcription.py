"""Mode transkripsi: Whisper lokal atau Groq Whisper API.

Pengaturan disimpan di folder pengaturan pengguna (backend/transcription_settings.json saat
dijalankan dari source, atau folder MENOCLIPPER_USER_SETTINGS pada app bundle), tanpa API key di respons.
Audio diekstrak dengan ffmpeg ke FLAC 16 kHz mono; untuk Groq, audio panjang dipotong
otomatis menjadi beberapa bagian di bawah batas 25 MB lalu timestamp-nya digabung.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

try:
    from .appenv import user_settings_dir
except ImportError:  # dijalankan dari folder backend/
    from appenv import user_settings_dir
# Pada app bundle pengaturan hidup di luar bundle (lihat appenv.py).
SETTINGS_FILE = user_settings_dir() / "transcription_settings.json"

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_MODELS = ("whisper-large-v3-turbo", "whisper-large-v3")
GROQ_MAX_BYTES = 25 * 1024 * 1024
API_TIMEOUT = 300

DEFAULTS = {"mode": "local", "model": "whisper-large-v3-turbo", "api_key": ""}


def load_settings():
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        merged = {**DEFAULTS, **{k: saved[k] for k in DEFAULTS if k in saved}}
    except (OSError, ValueError, TypeError):
        merged = DEFAULTS.copy()
    if merged["mode"] not in ("local", "api"):
        merged["mode"] = "local"
    if merged["model"] not in GROQ_MODELS:
        merged["model"] = DEFAULTS["model"]
    return merged


def save_settings(data):
    current = load_settings()
    if data.get("mode") is not None:
        if data["mode"] not in ("local", "api"):
            raise ValueError("Mode transkripsi harus 'local' atau 'api'.")
        current["mode"] = data["mode"]
    if data.get("model") is not None:
        if data["model"] not in GROQ_MODELS:
            raise ValueError("Model Whisper API tidak dikenal.")
        current["model"] = data["model"]
    new_key = str(data.get("api_key") or "").strip()
    if new_key:
        current["api_key"] = new_key

    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".transcription_settings_", dir=str(SETTINGS_FILE.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2)
        os.replace(temp_path, SETTINGS_FILE)
        os.chmod(SETTINGS_FILE, 0o600)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
    return public_settings(current)


def public_settings(settings=None):
    s = settings or load_settings()
    key = s.get("api_key", "")
    return {
        "mode": s["mode"],
        "model": s["model"],
        "models": list(GROQ_MODELS),
        "api_key_configured": bool(key),
        "api_key_masked": ("••••••" + key[-4:]) if len(key) >= 4 else "",
    }


def _ffmpeg_bin():
    env = os.environ.get("MENOCLIPPER_FFMPEG")
    if env and Path(env).is_file():
        return env
    sibling = Path.home() / "bin" / "ffmpeg-ass" / "ffmpeg"
    return str(sibling) if sibling.exists() else (shutil.which("ffmpeg") or "ffmpeg")


def extract_flac(video, out_path):
    """Audio mono 16 kHz FLAC. Mengembalikan False jika video tidak punya audio."""
    result = subprocess.run(
        [_ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
         "-map", "0:a:0", "-ar", "16000", "-ac", "1", "-c:a", "flac", str(out_path)],
        capture_output=True, text=True, timeout=1800,
    )
    return result.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0


def _multipart(fields, file_field, file_name, file_bytes):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
        f'filename="{file_name}"\r\nContent-Type: audio/flac\r\n\r\n'.encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def groq_transcribe(audio_path, api_key, model, language=None):
    """Panggil Groq Whisper; mengembalikan (segments, bahasa)."""
    if not api_key:
        raise RuntimeError("API key Groq belum diisi di pengaturan transkripsi.")
    size = Path(audio_path).stat().st_size
    if size > GROQ_MAX_BYTES:
        raise RuntimeError("Audio terlalu besar untuk Groq (lebih dari 25 MB). Pakai transkripsi lokal.")

    fields = [("model", model), ("response_format", "verbose_json"),
              ("timestamp_granularities[]", "segment"), ("temperature", "0")]
    if language:
        fields.append(("language", language))
    body, content_type = _multipart(fields, "file", Path(audio_path).name, Path(audio_path).read_bytes())

    request = urllib.request.Request(
        GROQ_BASE_URL + "/audio/transcriptions",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": content_type,
                 "User-Agent": "MenoClipper/1.0"},
        method="POST",
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Groq mengembalikan HTTP {exc.code}: API key salah, kuota habis, atau model tidak tersedia.")
    except urllib.error.URLError:
        raise RuntimeError("Tidak bisa terhubung ke Groq. Periksa koneksi internet.")
    print(f"[groq] transkripsi selesai dalam {round(time.time() - started, 1)} detik")

    segments = [
        {"start": float(s["start"]), "end": float(s["end"]), "text": str(s.get("text", ""))}
        for s in (data.get("segments") or [])
    ]
    return segments, data.get("language")


# Groq membatasi unggahan 25 MB per permintaan. Audio panjang dipecah menjadi
# beberapa potongan (FLAC, tanpa re-encode) lalu timestamp tiap potongan
# digeser ke posisi aslinya. Target ukuran di bawah batas memberi ruang aman.
CHUNK_TARGET_BYTES = int(GROQ_MAX_BYTES * 0.8)
CHUNK_SECONDS = 480.0
MIN_CHUNK_SECONDS = 45.0


def _ffprobe_bin():
    env = os.environ.get("MENOCLIPPER_FFPROBE")
    if env and Path(env).is_file():
        return env
    sibling = Path.home() / "bin" / "ffmpeg-ass" / "ffprobe"
    if sibling.exists():
        return str(sibling)
    return shutil.which("ffprobe") or "ffprobe"


def _probe_duration(path):
    try:
        result = subprocess.run(
            [_ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return float(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def _cut_flac(source, start, duration, out_path):
    """Potong FLAC tanpa re-encode (stream copy) agar cepat dan tanpa kehilangan kualitas."""
    result = subprocess.run(
        [_ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y",
         "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, duration):.3f}",
         "-i", str(source), "-c", "copy", str(out_path)],
        capture_output=True, text=True, timeout=600,
    )
    return result.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0


def _transcribe_range(audio_path, start, duration, api_key, model, language, depth=0):
    """Transkripsi satu rentang; pecah lagi bila hasil potongan masih melebihi batas Groq."""
    with tempfile.TemporaryDirectory(prefix="whisper_api_") as tmp:
        part = Path(tmp) / f"part_{depth}_{int(start)}.flac"
        if not _cut_flac(audio_path, start, duration, part):
            return [], None
        if part.stat().st_size > GROQ_MAX_BYTES:
            if duration <= MIN_CHUNK_SECONDS or depth >= 4:
                raise RuntimeError(
                    "Potongan audio masih melebihi batas Groq. Pakai transkripsi lokal."
                )
            half = duration / 2.0
            first_segments, first_lang = _transcribe_range(
                audio_path, start, half, api_key, model, language, depth + 1
            )
            second_segments, second_lang = _transcribe_range(
                audio_path, start + half, duration - half, api_key, model, language, depth + 1
            )
            return first_segments + second_segments, first_lang or second_lang
        segments, detected = groq_transcribe(part, api_key, model, language)
        return [
            {"start": float(s["start"]) + start, "end": float(s["end"]) + start,
             "text": str(s.get("text", ""))}
            for s in segments
        ], detected


def groq_transcribe_auto(audio_path, api_key, model, language=None):
    """Transkripsi Groq untuk audio pendek maupun panjang (dipotong otomatis)."""
    if not api_key:
        raise RuntimeError("API key Groq belum diisi di pengaturan transkripsi.")
    audio = Path(audio_path)
    size = audio.stat().st_size
    if size <= GROQ_MAX_BYTES:
        return groq_transcribe(audio, api_key, model, language)

    duration = _probe_duration(audio)
    if duration <= 0:
        raise RuntimeError("Audio terlalu besar untuk Groq dan durasinya tidak terbaca. Pakai transkripsi lokal.")

    ratio = size / max(1.0, duration)  # byte per detik
    seconds = CHUNK_SECONDS
    if ratio > 0:
        # Batasi durasi tiap potongan agar perkiraan ukurannya di bawah target.
        seconds = min(seconds, CHUNK_TARGET_BYTES / ratio)
    seconds = max(MIN_CHUNK_SECONDS, seconds)

    merged = []
    detected_lang = None
    offset = 0.0
    while offset < duration:
        span = min(seconds, duration - offset)
        segments, chunk_lang = _transcribe_range(
            audio, offset, span, api_key, model, language
        )
        merged.extend(segments)
        detected_lang = detected_lang or chunk_lang
        offset += span
    return merged, detected_lang
