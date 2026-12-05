#!/bin/bash
# Membangun MenoClipper.app (macOS, Intel/Apple Silicon sesuai mesin build).
#
# Hasil: dist/MenoClipper.app — berisi frontend Next.js, backend FastAPI,
# runtime Node + Python, ffmpeg/ffprobe, dan launcher menu bar (UI dibuka di browser).
#
# Pakai:  ./scripts/build_app.sh
# Lokasi hasil bisa diganti lewat MENOCLIPPER_APP_PATH, mis. kalau bundle bawaan sedang
# dijalankan dan tidak ingin ditutup selama build (make_dmg.sh mengikuti variabel yang sama).
# Data pengguna TIDAK disalin ke dalam bundle; app memakai folder data proyek
# yang dicatat saat build (lihat defaults.json), atau MENOCLIPPER_DATA.
# Pengaturan + API key juga tidak ikut; pada app bundle keduanya disimpan di
# ~/Library/Application Support/MenoClipper (lihat backend/appenv.py).
# DMG untuk dibagikan: ./scripts/make_dmg.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${MENOCLIPPER_APP_PATH:-$ROOT/dist/MenoClipper.app}"
NAME="MenoClipper"
# Versi rilis. Naikkan VERSION dan BUILD setiap kali menerbitkan rilis baru; keduanya ditulis ke
# Info.plist dan dipakai make_dmg.sh untuk nama berkas DMG.
VERSION="1.0.1"
BUILD="2"
BUILD_TMP="$ROOT/.build-app"
PY_VERSION="3.11.17"
PY_SRC="/usr/local/Cellar/python@3.11/$PY_VERSION/Frameworks/Python.framework/Versions/3.11"
PY_LINK="/usr/local/opt/python@3.11"
FFMPEG_SRC="$HOME/bin/ffmpeg-ass/ffmpeg"
FFPROBE_SRC="$(command -v ffprobe || true)"
NODE_SRC="$(command -v node || true)"

log() { printf '\033[1m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -d "$ROOT/.venv" ] || fail "venv tidak ada di $ROOT/.venv"
[ -d "$PY_SRC" ] || PY_SRC="$(cd "$PY_LINK" 2>/dev/null && pwd)/Frameworks/Python.framework/Versions/3.11"
[ -d "$PY_SRC" ] || fail "Python framework 3.11 tidak ditemukan"
[ -f "$FFMPEG_SRC" ] || fail "ffmpeg libass tidak ditemukan di $FFMPEG_SRC"
[ -n "$FFPROBE_SRC" ] || fail "ffprobe tidak ditemukan (brew install ffmpeg)"
[ -n "$NODE_SRC" ] || fail "node tidak ditemukan"

copy_tree() {  # copy_tree <src> <dst>
  local src="$1" dst="$2"
  mkdir -p "$dst"
  if ! cp -Rc "$src"/. "$dst"/ 2>/dev/null; then
    cp -R "$src"/. "$dst"/
  fi
}

log "Membersihkan dist"
rm -rf "$APP" "$BUILD_TMP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$BUILD_TMP"

log "Build frontend (Next.js standalone)"
cd "$ROOT/frontend"
NEXT_TELEMETRY_DISABLED=1 npx next build >"$BUILD_TMP/next-build.log" 2>&1 || {
  tail -40 "$BUILD_TMP/next-build.log"; fail "next build gagal"; }
[ -f "$ROOT/frontend/.next/standalone/server.js" ] || fail "standalone/server.js tidak ada"

RES="$APP/Contents/Resources"
mkdir -p "$RES/frontend" "$RES/backend" "$RES/bin" "$RES/python" "$RES/venv"

log "Menyalin frontend"
copy_tree "$ROOT/frontend/.next/standalone" "$RES/frontend"
mkdir -p "$RES/frontend/.next"
copy_tree "$ROOT/frontend/.next/static" "$RES/frontend/.next/static"
if [ -d "$ROOT/frontend/public" ]; then
  copy_tree "$ROOT/frontend/public" "$RES/frontend/public"
fi

log "Menyalin backend (tanpa file cadangan)"
rsync -a \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '*.bak' \
  --exclude '*.bak-*' \
  --exclude '*.backup*' \
  --exclude '*.before-*' \
  --exclude '*.source-position-backup' \
  --exclude '.DS_Store' \
  --exclude 'ai_settings.json' \
  --exclude 'transcription_settings.json' \
  --exclude 'output_settings.json' \
  --exclude 'bin/window_capture' \
  "$ROOT/backend/" "$RES/backend/"

# Jangan bawa pengaturan: file ini memuat API key milik si pemakai. Pada app bundle
# pengaturan hidup di luar bundle (MENOCLIPPER_USER_SETTINGS, lihat backend/appenv.py).
for name in ai_settings.json transcription_settings.json output_settings.json; do
  if [ -e "$RES/backend/$name" ]; then
    fail "$name tidak boleh ikut ke bundle"
  fi
done

log "Membangun helper rekam layar"
( cd "$ROOT" && .venv/bin/python -c "from backend import screen_capture; print(screen_capture.ensure_binary())" )
mkdir -p "$RES/backend/bin"
cp "$ROOT/backend/bin/window_capture" "$RES/backend/bin/window_capture"
chmod 755 "$RES/backend/bin/window_capture"
touch "$RES/backend/bin/window_capture"

log "Menyalin Python framework"
copy_tree "$PY_SRC" "$RES/python"

log "Menyalin virtualenv"
copy_tree "$ROOT/.venv" "$RES/venv"

log "Merapikan venv agar portabel"
rm -f "$RES/venv/bin/python" "$RES/venv/bin/python3" "$RES/venv/bin/python3.11"
ln -s ../../python/bin/python3.11 "$RES/venv/bin/python3.11"
ln -s python3.11 "$RES/venv/bin/python3"
ln -s python3.11 "$RES/venv/bin/python"
cat > "$RES/venv/pyvenv.cfg" <<EOF
home = $RES/python/bin
include-system-site-packages = false
version = $PY_VERSION
EOF

PY_BIN="$RES/python/bin/python3.11"
install_name_tool -change \
  "/usr/local/Cellar/python@3.11/$PY_VERSION/Frameworks/Python.framework/Versions/3.11/Python" \
  "@executable_path/../Python" "$PY_BIN" 2>/dev/null || true
codesign --force --sign - "$PY_BIN" >/dev/null 2>&1 || true

log "Membuang paket Python yang tidak dipakai"
"$ROOT/.venv/bin/python" "$ROOT/scripts/slim_venv.py" "$RES/venv" "$RES/backend"

log "Membuang bagian stdlib yang tidak dipakai"
STDLIB="$RES/python/lib/python3.11"
rm -rf "$STDLIB/test" "$STDLIB/idlelib" "$STDLIB/turtledemo" \
       "$STDLIB/lib2to3" "$STDLIB/ensurepip" "$STDLIB/pydoc_data" "$STDLIB/distutils" \
       "$STDLIB/site-packages" "$RES/python/share/doc" "$RES/python/share/man"
# Header C++ torch tidak dipakai saat runtime (hanya untuk build extension).
rm -rf "$RES/venv/lib/python3.11/site-packages/torch/include"
find "$RES" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

log "Menyalin Node"
cp "$NODE_SRC" "$RES/bin/node"
chmod 755 "$RES/bin/node"
# Node dari Homebrew bersifat universal (x86_64 + arm64) dan masih membawa simbol.
# Sisakan hanya arsitektur Python yang ikut dibundel agar ukurannya wajar.
BUILD_ARCH="$(lipo -archs "$PY_BIN" 2>/dev/null | awk '{print $1}')"
if [ -n "$BUILD_ARCH" ]; then
  if lipo -thin "$BUILD_ARCH" "$RES/bin/node" -output "$RES/bin/node.thin" 2>/dev/null; then
    mv "$RES/bin/node.thin" "$RES/bin/node"
    chmod 755 "$RES/bin/node"
  fi
fi
strip -x "$RES/bin/node" 2>/dev/null || true
codesign --force --sign - "$RES/bin/node" >/dev/null 2>&1 || true
"$RES/bin/node" -v >/dev/null || fail "node hasil bundle tidak bisa dijalankan"

log "Menyalin ffmpeg (libass)"
cp "$FFMPEG_SRC" "$RES/bin/ffmpeg"
chmod 755 "$RES/bin/ffmpeg"

log "Membundel ffprobe + library"
"$ROOT/.venv/bin/python" "$ROOT/scripts/bundle_ffprobe.py" "$FFPROBE_SRC" "$RES/bin"

log "Menulis defaults.json"
python3 - "$RES/defaults.json" "$ROOT/data" <<'PY'
import json, sys
path, data_dir = sys.argv[1], sys.argv[2]
with open(path, "w", encoding="utf-8") as handle:
    json.dump({"data_dir": data_dir}, handle, indent=2)
PY

# Pengaturan folder output lama ikut dipindah ke folder data (sekali saja).
if [ -f "$ROOT/backend/output_settings.json" ] && [ ! -f "$ROOT/data/output_settings.json" ]; then
  cp "$ROOT/backend/output_settings.json" "$ROOT/data/output_settings.json"
  log "output_settings.json disalin ke folder data"
fi

log "Membuat ikon"
ICONSET="$BUILD_TMP/$NAME.iconset"
mkdir -p "$ICONSET"
SRC_ICON="$ROOT/ICON M.png"
if [ ! -f "$SRC_ICON" ]; then
  SRC_ICON="$(ls "$ROOT"/*.png 2>/dev/null | head -1 || true)"
fi
if [ -n "$SRC_ICON" ] && [ -f "$SRC_ICON" ]; then
  for size in 16 32 64 128 256 512; do
    sips -z $size $size "$SRC_ICON" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    double=$((size * 2))
    sips -z $double $double "$SRC_ICON" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$RES/$NAME.icns" || true
fi

log "Mengompilasi launcher"
swiftc -O -o "$APP/Contents/MacOS/$NAME" \
  "$ROOT/scripts/main.swift" "$ROOT/scripts/launcher.swift" "$ROOT/scripts/launcher_http.swift" \
  -framework Cocoa

log "Menulis Info.plist"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>id</string>
  <key>CFBundleExecutable</key><string>$NAME</string>
  <key>CFBundleIconFile</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>app.menoclipper.local</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$BUILD</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>NSAppTransportSecurity</key>
  <dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>NSAppleEventsUsageDescription</key>
  <string>MenoClipper memakai dialog macOS untuk memilih folder penyimpanan hasil render.</string>
  <key>NSScreenCaptureUsageDescription</key>
  <string>MenoClipper merekam jendela yang kamu pilih untuk membuat klip.</string>
</dict>
</plist>
EOF
printf 'APPL????' > "$APP/Contents/PkgInfo"

log "Memeriksa bundle tidak membawa pengaturan"
leaked="$(find "$RES/backend" -maxdepth 1 -name '*_settings.json')"
[ -z "$leaked" ] || fail "Bundle membawa file pengaturan (berisi API key): $leaked"

# Finder menambah .DS_Store kapan saja, termasuk di dalam .venv proyek yang disalin utuh.
# Buang semuanya sebelum signing supaya tidak ikut ke hasil build.
find "$APP" -name '.DS_Store' -type f -delete

# Identitas penandatanganan.
# Sertifikat self-signed "MenoClipper Local Signing" membuat izin macOS
# (Screen Recording, dll.) tetap berlaku antar build: TCC mengikat izin ke
# identifier + sertifikat, bukan ke hash binary seperti pada tanda tangan ad-hoc.
# Kalau sertifikat tidak ada, build tetap jalan dengan ad-hoc dan izin perlu
# diberikan ulang setiap build.
SIGN_ID="${MENOCLIPPER_SIGN_ID:-MenoClipper Local Signing}"
if security find-identity -v -p codesigning 2>/dev/null | grep -F "\"$SIGN_ID\"" >/dev/null; then
  log "Menandatangani dengan identitas: $SIGN_ID"
else
  log "Sertifikat '$SIGN_ID' tidak ada; menandatangani ad-hoc (izin akan reset tiap build)"
  SIGN_ID="-"
fi
# Deep sign seluruh bundle sangat lambat (~2.8 GB) dan tidak perlu untuk app lokal.
# Yang penting: bundle, executable utama, dan helper rekam layar ditandatangani.
codesign --force --sign "$SIGN_ID" "$APP/Contents/MacOS/$NAME" >/dev/null 2>&1 || \
  echo "PERINGATAN: codesign launcher gagal; app tetap bisa dibuka dengan klik kanan > Open."
# Identifier tetap: izin Screen Recording macOS mengikat ke identifier ini.
codesign --force --sign "$SIGN_ID" --identifier app.menoclipper.capture "$RES/backend/bin/window_capture" >/dev/null 2>&1 || true
# Tanda tangan bundle (bukan --deep) supaya designated requirement memakai sertifikat.
codesign --force --sign "$SIGN_ID" "$APP" >/dev/null 2>&1 || true
rm -rf "$BUILD_TMP"

log "Selesai: $APP"
du -sh "$APP"
echo
echo "Buka dengan:  open \"$APP\""
echo "Log:          ~/Library/Logs/MenoClipper/"
