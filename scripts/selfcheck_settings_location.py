"""Self-check lokasi file pengaturan (tanpa jaringan, tanpa menyentuh key asli).

Mode pengembangan: pengaturan tetap di folder backend/.
Mode app bundle (MENOCLIPPER_USER_SETTINGS diisi): pengaturan di folder itu, folder dibuat
otomatis saat menyimpan, dan filenya hanya bisa dibaca oleh pemilik.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_NAME = "MENOCLIPPER_USER_SETTINGS"
SHOW = (
    "from backend import ai_scoring, transcription; "
    "print(ai_scoring.SETTINGS_FILE); print(transcription.SETTINGS_FILE)"
)


def run(code, extra_env):
    base = {k: v for k, v in os.environ.items() if k != ENV_NAME}
    return subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env={**base, **extra_env},
        capture_output=True, text=True,
    )


def where(extra_env):
    result = run(SHOW, extra_env)
    assert result.returncode == 0, result.stderr
    return [Path(line) for line in result.stdout.splitlines()]


# Tanpa environment variable -> folder backend/ (mode pengembangan).
default = where({})
assert len(default) == 2 and all(path.parent == ROOT / "backend" for path in default), default

# Environment variable diisi -> folder itu, walaupun belum ada.
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp) / "Application Support" / "MenoClipper"
    placed = where({ENV_NAME: str(target)})
    assert all(path.parent == target for path in placed), placed

    save_and_reload = (
        "from backend import ai_scoring, transcription\n"
        "ai_scoring.save_settings({'api_key': 'uji-bukan-key-sungguhan'})\n"
        "transcription.save_settings({'mode': 'api', 'api_key': 'uji-bukan-key-sungguhan'})\n"
        "assert ai_scoring.public_settings()['api_key_configured']\n"
        "assert transcription.public_settings()['api_key_configured']\n"
        "assert ai_scoring.public_settings()['api_key_masked'].endswith('han')\n"
    )
    result = run(save_and_reload, {ENV_NAME: str(target)})
    assert result.returncode == 0, result.stderr

    for name in ("ai_settings.json", "transcription_settings.json"):
        saved = target / name
        assert saved.is_file(), saved
        assert saved.stat().st_mode & 0o777 == 0o600, (name, oct(saved.stat().st_mode))
        assert json.loads(saved.read_text(encoding="utf-8"))["api_key"] == "uji-bukan-key-sungguhan"

# Key yang barusan disimpan ke folder sementara tidak boleh bocor ke file pengaturan asli.
for path in default:
    assert not path.exists() or "uji-bukan-key-sungguhan" not in path.read_text(encoding="utf-8"), path

print("OK")
