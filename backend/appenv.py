"""Lokasi pengaturan milik pengguna (penyedia AI, API key, mode transkripsi).

Saat dijalankan sebagai app bundle, launcher menyetel MENOCLIPPER_USER_SETTINGS ke folder di luar
bundle (~/Library/Application Support/MenoClipper). Dengan itu API key tidak pernah ikut ke hasil
build dan tetap ada setelah app dibangun ulang. Tanpa environment variable (mode pengembangan),
pengaturan tetap di folder backend/ seperti biasa.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
SETTINGS_ENV = "MENOCLIPPER_USER_SETTINGS"


def user_settings_dir():
    """Folder pengaturan milik pengguna: environment variable bila diisi, jika tidak folder backend/."""
    raw = (os.environ.get(SETTINGS_ENV) or "").strip()
    return Path(raw).expanduser() if raw else BACKEND_DIR
