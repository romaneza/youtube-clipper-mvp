"""Folder simpan hasil render.

Backend berjalan di komputer pengguna sendiri, jadi setelah render ia bisa menyalin
video ke folder pilihan pengguna. Pengaturan disimpan di backend/output_settings.json.

Keamanan: folder tujuan harus absolut dan berada di dalam folder Home pengguna atau di
drive eksternal (/Volumes). Path dengan "..", symlink keluar area itu, atau folder sistem
ditolak. Salinan ditulis ke file sementara lalu di-rename, sehingga tidak ada file
setengah jadi.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = Path(os.environ.get("MENOCLIPPER_SETTINGS") or (ROOT / "output_settings.json"))

DEFAULTS = {"output_dir": "", "save_copy": False}


class OutputError(ValueError):
    """Pesan aman untuk ditampilkan ke pengguna."""


def _allowed_roots():
    return [Path.home().resolve(), Path("/Volumes")]


def resolve_dir(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise OutputError("Folder tidak boleh kosong.")
    path = Path(raw.strip()).expanduser()
    if not path.is_absolute():
        raise OutputError("Gunakan path lengkap, mis. /Users/nama/Movies/MenoClipper.")
    path = path.resolve()
    if not any(path == root or root in path.parents for root in _allowed_roots()):
        raise OutputError(
            "Folder harus berada di dalam folder Home kamu atau di drive eksternal (/Volumes)."
        )
    return path


def ensure_writable(path):
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise OutputError("Folder tidak bisa dibuat. Periksa izin akses.")
    if not path.is_dir():
        raise OutputError("Path tersebut bukan folder.")
    try:
        fd, tmp = tempfile.mkstemp(prefix=".menoclipper_test_", dir=str(path))
        os.close(fd)
        os.unlink(tmp)
    except OSError:
        raise OutputError("Folder tidak bisa ditulis. Periksa izin akses.")


def load_settings():
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        merged = {**DEFAULTS, **{k: saved[k] for k in DEFAULTS if k in saved}}
    except (OSError, ValueError, TypeError):
        merged = DEFAULTS.copy()
    merged["output_dir"] = str(merged["output_dir"] or "")
    merged["save_copy"] = bool(merged["save_copy"]) and bool(merged["output_dir"])
    return merged


def save_settings(data):
    current = load_settings()

    if "output_dir" in data:
        raw = data["output_dir"]
        if raw is None or str(raw).strip() == "":
            current["output_dir"] = ""
        else:
            path = resolve_dir(str(raw))
            ensure_writable(path)
            current["output_dir"] = str(path)
    if "save_copy" in data:
        current["save_copy"] = bool(data["save_copy"])

    if not current["output_dir"]:
        current["save_copy"] = False
    elif "save_copy" not in data and "output_dir" in data:
        # memilih folder baru berarti pengguna ingin menyimpan ke sana
        current["save_copy"] = True

    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".output_settings_", dir=str(SETTINGS_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2)
        os.replace(temp_path, SETTINGS_FILE)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
    return public_settings()


def public_settings():
    s = load_settings()
    return {
        "output_dir": s["output_dir"],
        "save_copy": s["save_copy"],
        "suggested_dir": str(Path.home() / "Movies" / "MenoClipper"),
    }


def sanitize_name(text, fallback="clip"):
    text = re.sub(r'[\x00-\x1f/\\:*?"<>|]', "_", str(text or ""))
    text = re.sub(r"\s+", " ", text).strip(" .")
    text = text[:100].strip(" .")
    return text or fallback


def unique_path(directory, name, extension=".mp4"):
    base = sanitize_name(name)
    candidate = directory / f"{base}{extension}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{base} ({counter}){extension}"
        counter += 1
        if counter > 999:
            raise OutputError("Terlalu banyak file bernama sama di folder tujuan.")
    return candidate


def copy_render(source, directory, name):
    """Salin video hasil render ke folder tujuan. Mengembalikan path file akhir."""
    target_dir = resolve_dir(directory)
    ensure_writable(target_dir)
    final = unique_path(target_dir, name, Path(source).suffix or ".mp4")
    part = final.with_name("." + final.name + ".part")
    try:
        shutil.copyfile(source, part)
        os.replace(part, final)
    except OSError:
        raise OutputError("Gagal menyalin file ke folder tujuan.")
    finally:
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass
    return final


def pick_folder():
    """Dialog pilih folder bawaan macOS. Mengembalikan path, atau None bila dibatalkan."""
    if sys.platform != "darwin":
        raise OutputError("Dialog pilih folder hanya tersedia di macOS. Ketik path folder secara manual.")
    script = 'POSIX path of (choose folder with prompt "Pilih folder penyimpanan MenoClipper")'
    try:
        result = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=300
        )
    except (OSError, subprocess.TimeoutExpired):
        raise OutputError("Dialog pilih folder gagal dibuka. Ketik path folder secara manual.")
    if result.returncode != 0:
        return None  # pengguna menekan Cancel
    return result.stdout.strip() or None


def open_folder():
    path = load_settings()["output_dir"]
    if not path or not Path(path).is_dir():
        raise OutputError("Folder simpan belum diatur atau tidak ditemukan.")
    command = ["open", path] if sys.platform == "darwin" else ["xdg-open", path]
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise OutputError("Tidak bisa membuka folder di komputer ini.")
    return path
