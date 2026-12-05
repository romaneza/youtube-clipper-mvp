"""Memindai DMG rilis sebelum dibagikan.

DMG dipasang baca-saja, lalu diperiksa: isi volume, defaults.json, pemberitahuan lisensi,
tanda tangan bundle, berkas yang tidak boleh ikut (file pengaturan/API key, .DS_Store, cadangan,
__pycache__), dan seluruh berkasnya dipindai untuk nilai rahasia serta path folder rumah.

Nilai rahasia diambil dari file pengaturan di mesin ini (folder Application Support dan
backend/) dan tidak pernah dicetak — hanya jumlah berkas yang memuatnya.

Pakai: python3 scripts/verify_dmg.py dist/MenoClipper-<versi>-macos-<arsitektur>.dmg
Keluar: 0 bila bersih, 1 bila ada yang gagal.
"""

import getpass
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = "MenoClipper.app"
VOLUME_ENTRIES = {APP, "Applications", "Cara memasang.txt"}
SETTINGS_FILES = [
    Path.home() / "Library/Application Support/MenoClipper/ai_settings.json",
    Path.home() / "Library/Application Support/MenoClipper/transcription_settings.json",
    ROOT / "backend/ai_settings.json",
    ROOT / "backend/transcription_settings.json",
]
SECRET_KEY_WORDS = ("key", "token", "secret", "password")
# (pola nama, hanya di Resources/backend?)
FORBIDDEN = [
    ("*_settings.json", True),
    ("*.bak", False), ("*.bak-*", False), ("*.before-*", False), ("*.backup*", False),
    ("__pycache__", False), ("*.pyc", False), (".DS_Store", False),
]
NOTICES = ["THIRD-PARTY-NOTICES.txt", "licenses/FFmpeg-GPL-3.0.txt", "licenses/node-LICENSE.txt"]


def harvest_secrets(value, found):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str) and len(item) >= 8 and any(w in key.lower() for w in SECRET_KEY_WORDS):
                found.add(item.strip())
            else:
                harvest_secrets(item, found)
    elif isinstance(value, list):
        for item in value:
            harvest_secrets(item, found)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("pakai: verify_dmg.py <berkas.dmg>")
    dmg = Path(sys.argv[1]).resolve()
    failed = []

    def check(ok, label, detail=""):
        suffix = f": {detail}" if not ok and detail else ""
        print(f"  {'OK   ' if ok else 'GAGAL'} {label}{suffix}")
        if not ok:
            failed.append(label)

    secrets, sources = set(), 0
    for path in SETTINGS_FILES:
        if path.is_file():
            sources += 1
            harvest_secrets(json.loads(path.read_text(encoding="utf-8")), secrets)

    mount = Path(tempfile.mkdtemp(prefix="menoclipper-dmg-"))
    try:
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-quiet",
                        "-mountpoint", str(mount), str(dmg)], check=True)
        app = mount / APP
        res = app / "Contents/Resources"

        print("volume")
        entries = {p.name for p in mount.iterdir()}
        check(entries == VOLUME_ENTRIES, "isi volume", f"ada/tidaknya: {sorted(entries ^ VOLUME_ENTRIES)}")
        check((mount / "Applications").is_symlink() and os.readlink(mount / "Applications") == "/Applications",
              "pintasan Applications")
        print("bundle")
        check((res / "defaults.json").is_file() and
              json.loads((res / "defaults.json").read_text(encoding="utf-8")) == {"data_dir": ""},
              "defaults.json kosong (folder data milik pemakai)")
        for name in NOTICES:
            check((res / name).is_file(), name)
        sign = subprocess.run(["codesign", "--verify", str(app)], capture_output=True, text=True)
        check(sign.returncode == 0, "tanda tangan bundle", sign.stderr.strip()[:200])

        stray = []
        for pattern, backend_only in FORBIDDEN:
            folder = res / "backend" if backend_only else app
            for path in folder.rglob(pattern):
                stray.append(str(path.relative_to(app)))
        check(not stray, "berkas terlarang", ", ".join(stray[:5]))

        print(f"pindai isi ({len(secrets)} nilai rahasia dari {sources} file pengaturan)")
        needles = [(f"secret #{i + 1}", value.encode("utf-8")) for i, value in enumerate(sorted(secrets))]
        home = str(Path.home())
        needles.append(("path folder rumah", home.encode("utf-8")))
        user = getpass.getuser()
        hits = {label: [] for label, _ in needles}
        user_hits = []
        count = total = 0
        for dirpath, _, filenames in os.walk(app):
            for name in filenames:
                path = os.path.join(dirpath, name)
                try:
                    if os.path.islink(path):
                        continue
                    with open(path, "rb") as handle:
                        data = handle.read()
                except OSError:
                    continue
                count += 1
                total += len(data)
                for label, needle in needles:
                    if data.find(needle) >= 0:
                        hits[label].append(os.path.relpath(path, app))
                if len(user) >= 4 and data.find(user.encode("utf-8")) >= 0:
                    user_hits.append(os.path.relpath(path, app))
        print(f"  {count} berkas, {total / 1e9:.2f} GB")
        for label, found in hits.items():
            check(not found, label, f"{len(found)} berkas, mis. {found[:3]}")
        # Nama pengguna saja bisa muncul kebetulan di konten pihak ketiga: cukup dilaporkan.
        if user_hits:
            print(f"  CATATAN nama pengguna muncul di {len(user_hits)} berkas (periksa manual), mis. {user_hits[:3]}")
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-quiet"], capture_output=True)
        try:
            os.rmdir(mount)
        except OSError:
            pass

    if failed:
        raise SystemExit(f"\n{len(failed)} pemeriksaan gagal: {', '.join(failed)}")
    print("\nOK")


if __name__ == "__main__":
    main()
