"""Football Highlights — ingest: validasi video, metadata, dan ekstraksi audio."""

import subprocess
from pathlib import Path

import numpy as np

try:
    from . import football_scoreboard as _sb
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoreboard as _sb

SAMPLE_RATE = 16000
MIN_DURATION = 60.0           # di bawah ini bukan pertandingan; tetap diproses tetapi diberi catatan


def ffmpeg_path():
    return _sb.ffmpeg_path()


def prepare(source, job_dir, probe, ffmpeg=None):
    """Validasi file dan ekstrak audio mono 16 kHz mentah (s16le) ke job_dir/football_audio.pcm.

    probe: fungsi(path) -> {duration, width, height, has_audio} (probe_video milik main.py).
    """
    info = probe(source)
    notes = []
    if info["duration"] < MIN_DURATION:
        notes.append("Video kurang dari 1 menit; fitur ini dirancang untuk pertandingan penuh.")
    pcm = None
    if info.get("has_audio") is not False:
        pcm = Path(job_dir) / "football_audio.pcm"
        cmd = [ffmpeg or ffmpeg_path(), "-y", "-v", "error", "-i", str(source), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
               "-f", "s16le", str(pcm)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not pcm.is_file() or pcm.stat().st_size < SAMPLE_RATE * 2:
            pcm = None
            notes.append("Audio tidak bisa diekstrak; analisis memakai sinyal visual saja.")
    else:
        notes.append("Video tidak memiliki audio; analisis memakai sinyal visual saja.")
    return {
        "duration": float(info["duration"]), "width": int(info["width"]), "height": int(info["height"]),
        "pcm": str(pcm) if pcm else None, "notes": notes,
    }


def write_wav(pcm_path, start, end, wav_path):
    """Potong [start, end] detik dari PCM mentah menjadi WAV (untuk Whisper)."""
    import wave

    data = np.memmap(pcm_path, dtype=np.int16, mode="r")
    a, b = int(max(0.0, start) * SAMPLE_RATE), int(max(start, end) * SAMPLE_RATE)
    chunk = np.asarray(data[a:b])
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(chunk.tobytes())
    return len(chunk) / SAMPLE_RATE
