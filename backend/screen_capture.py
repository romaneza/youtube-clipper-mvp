"""Rekam satu window langsung dari app memakai ScreenCaptureKit (tanpa OBS).

Helper Swift `window_capture.swift` dibangun otomatis saat pertama dipakai.
Rekaman disimpan ke data/captures agar ikut muncul di daftar rekaman.
"""

import json
import os
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = Path(__file__).resolve().parent / "window_capture.swift"
BIN = Path(__file__).resolve().parent / "bin" / "window_capture"
DATA_ROOT = Path(os.environ.get("MENOCLIPPER_DATA") or (ROOT / "data"))
CAPTURES = DATA_ROOT / "captures"

def _ffmpeg():
    return os.environ.get("MENOCLIPPER_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe():
    return os.environ.get("MENOCLIPPER_FFPROBE") or shutil.which("ffprobe") or "ffprobe"

_LOCK = threading.Lock()
_BUILD_LOCK = threading.Lock()
_SESSIONS = {}

FRAMEWORKS = ["ScreenCaptureKit", "AVFoundation", "CoreMedia", "AppKit", "CoreGraphics"]


def ensure_binary():
    """Bangun helper bila belum ada atau sumbernya berubah. Mengembalikan path binary."""
    with _BUILD_LOCK:
        if BIN.is_file() and SOURCE.is_file() and BIN.stat().st_mtime >= SOURCE.stat().st_mtime:
            return BIN
        swiftc = shutil.which("swiftc")
        if not swiftc:
            raise RuntimeError("swiftc tidak ditemukan. Pasang Xcode Command Line Tools untuk merekam window.")
        BIN.parent.mkdir(parents=True, exist_ok=True)
        cmd = [swiftc, "-O", "-o", str(BIN), str(SOURCE)]
        for framework in FRAMEWORKS:
            cmd += ["-framework", framework]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0 or not BIN.is_file():
            detail = (result.stderr or "tidak ada detail").strip().splitlines()[-1:]
            raise RuntimeError("Gagal membangun perekam window: " + " ".join(detail))
        return BIN


def _last_json(text):
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


def _friendly(error):
    if "declined" in (error or "").lower() or "code -3801" in (error or ""):
        return (
            "Izin Screen Recording belum diberikan. Buka System Settings → Privacy & Security → "
            "Screen & System Audio Recording, centang MenoClipper (atau Terminal/OpenCode saat "
            "menjalankan dari kode), lalu coba lagi."
        )
    return error or "Gagal merekam window."


def list_windows():
    ensure_binary()
    result = subprocess.run([str(BIN), "list"], capture_output=True, text=True, timeout=90)
    data = _last_json(result.stdout)
    if not data or not data.get("ok"):
        raise RuntimeError(_friendly((data or {}).get("error") or result.stderr.strip()))
    return data.get("windows") or []


def repair(path, fps):
    """Tulis ulang timestamp video lama yang tidak berurutan.

    Rekaman lama dibuat tanpa penomoran frame, sehingga PTS video bisa mundur
    dan pemutar menampilkan video lebih cepat dari audio. Transcode ulang video
    dengan PTS linier; audio tetap disalin.
    """
    path = Path(path)
    if path.stat().st_size < 100_000:
        return False
    tmp = path.with_name(path.stem + ".fix.mp4")
    cmd = [
        _ffmpeg(), "-v", "error", "-y", "-i", str(path),
        "-map", "0:v:0", "-c", "copy", "-bsf:v", f"setts=ts=N/{int(fps)}/TB",
        "-map", "0:a:0", "-c", "copy",
        "-map_metadata", "0", str(tmp),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        return False
    path.unlink()
    tmp.rename(path)
    return True


def _probe_duration(path):
    try:
        out = subprocess.run(
            [_ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return round(float(out.stdout.strip()), 2)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _log_error(path):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        return None
    for line in reversed(text.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if data.get("error"):
            return data["error"]
    return None


def start(window_id, title="", app=""):
    ensure_binary()
    CAPTURES.mkdir(parents=True, exist_ok=True)
    capture_id = "capture_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    path = CAPTURES / f"{capture_id}.mp4"
    log_path = CAPTURES / f"{capture_id}.log"
    log = open(log_path, "w", encoding="utf-8")
    command = [str(BIN), "record", "--window-id", str(int(window_id)), "--out", str(path), "--fps", "30"]
    process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, text=True)
    session = {
        "id": capture_id,
        "title": title or "Window capture",
        "app": app,
        "window_id": int(window_id),
        "path": path,
        "log": log_path,
        "fps": 30,
        "proc": process,
        "started_at": time.time(),
        "ended_at": None,
        "duration": None,
        "state": "recording",
        "error": None,
    }
    with _LOCK:
        _SESSIONS[capture_id] = session
    return status(capture_id)


def _state_of(session, now):
    process = session["proc"]
    running = process.poll() is None
    if running:
        return "recording", round(now - session["started_at"], 2)
    if session["ended_at"] is None:
        session["ended_at"] = now
        session["duration"] = _probe_duration(session["path"])
        error = _log_error(session["log"])
        size = session["path"].stat().st_size if session["path"].is_file() else 0
        if error or size == 0:
            session["state"] = "error"
            session["error"] = error or "Rekaman gagal: file kosong."
    if session["state"] == "error":
        return "error", round((session["ended_at"] or now) - session["started_at"], 2)
    return "stopped", round((session["ended_at"] or now) - session["started_at"], 2)


def status(capture_id):
    with _LOCK:
        session = _SESSIONS.get(capture_id)
        if session is None:
            return None
        state, elapsed = _state_of(session, time.time())
        duration = session["duration"]
        if duration is None and state != "recording":
            duration = _probe_duration(session["path"])
            session["duration"] = duration
        name = session["path"].name
        return {
            "id": session["id"],
            "title": session["title"],
            "app": session["app"],
            "window_id": session["window_id"],
            "state": state,
            "elapsed": elapsed,
            "duration": duration,
            "name": name,
            "media": f"/api/obs/recordings/{name}/media",
            "error": session["error"],
        }


def stop(capture_id):
    with _LOCK:
        session = _SESSIONS.get(capture_id)
        if session is None:
            return None
        process = session["proc"]
    if process.poll() is None:
        try:
            process.send_signal(signal.SIGINT)
            process.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
    time.sleep(0.3)
    # Rekaman lama bisa punya timestamp video berantakan; rapikan sebelum dipakai.
    fps = session.get("fps") or 30
    if session["path"].is_file():
        repair(session["path"], fps)
    return status(capture_id)
