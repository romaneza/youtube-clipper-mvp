#!/bin/bash
# Membuat DMG MenoClipper dari dist/MenoClipper.app, untuk dibagikan ke orang lain.
#
# Pakai:  ./scripts/build_app.sh && ./scripts/make_dmg.sh
# Hasil:  dist/MenoClipper-<versi>-macos-<arsitektur>.dmg
# Bundle sumber mengikuti MENOCLIPPER_APP_PATH (sama dengan build_app.sh).
#
# Isi DMG adalah salinan bundle, bukan bundle aslinya, dan empat hal dibedakan:
# - defaults.json dikosongkan, jadi app selalu memakai folder data milik pemakai
#   (~/Library/Application Support/MenoClipper/data), bukan path dari mesin build;
# - ditambahkan THIRD-PARTY-NOTICES.txt + folder licenses/;
# - file .DS_Store buangan Finder dibuang;
# - ditandatangani ulang dengan identitas yang sama dengan build.
# Skrip menolak berjalan kalau bundle masih memuat file pengaturan (API key).

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${MENOCLIPPER_APP_PATH:-$ROOT/dist/MenoClipper.app}"
NAME="MenoClipper"
STAGING="$ROOT/.build-app/dmg"

log() { printf '\033[1m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -d "$APP" ] || fail "$APP tidak ada; jalankan scripts/build_app.sh dulu."
RES="$APP/Contents/Resources"

leaked="$(find "$RES/backend" -maxdepth 1 -name '*_settings.json')"
[ -z "$leaked" ] || fail "bundle masih memuat file pengaturan (API key): $leaked — build ulang dengan scripts/build_app.sh."

VERSION="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist")"
ARCH="$(lipo -archs "$RES/python/bin/python3.11" | awk '{print $1}')"
case "$ARCH" in
  x86_64) ARCH_LABEL="x64" ;;
  arm64) ARCH_LABEL="arm64" ;;
  *) ARCH_LABEL="$ARCH" ;;
esac
DMG="$ROOT/dist/$NAME-$VERSION-macos-$ARCH_LABEL.dmg"

log "Menyiapkan salinan bundle di $STAGING"
rm -rf "$STAGING"
mkdir -p "$STAGING"
cp -Rc "$APP" "$STAGING/$NAME.app" 2>/dev/null || cp -R "$APP" "$STAGING/$NAME.app"
# Finder bisa menambah .DS_Store ke dalam bundle kapan saja setelah build; jangan ikut ke DMG.
find "$STAGING" -name '.DS_Store' -type f -delete
ln -s /Applications "$STAGING/Applications"
STAGED_RES="$STAGING/$NAME.app/Contents/Resources"

log "Menulis ulang defaults.json (folder data milik pemakai)"
printf '{\n  "data_dir": ""\n}\n' > "$STAGED_RES/defaults.json"

log "Menulis pemberitahuan lisensi pihak ketiga"
python3 "$ROOT/scripts/third_party_notices.py" "$STAGED_RES"

log "Menulis panduan pemasangan"
cat > "$STAGING/Cara memasang.txt" <<EOF
MenoClipper $VERSION — macOS $ARCH_LABEL
==========================================

Memasang
1. Seret MenoClipper.app ke folder Applications.
2. Buka dengan klik kanan MenoClipper.app -> Open -> Open.
   App ini tidak ditandatangani dengan Developer ID dan tidak di-notarize, jadi macOS
   menampilkan peringatan. Di macOS 15 atau lebih baru, kalau klik kanan -> Open ditolak:
   buka System Settings -> Privacy & Security, gulir ke bawah sampai ada pilihan
   "Open Anyway" untuk MenoClipper.
3. MenoClipper hidup sebagai ikon "M" di menu bar dan membuka UI-nya di browser pada
   http://127.0.0.1:3000. Keluar lewat menu ikon itu.

Yang perlu diketahui
- Butuh macOS 13 atau lebih baru.
- AI bersifat opsional. Tanpa API key aplikasi tetap jalan memakai formula lokal.
  Kalau mau memakai AI, isi key milik sendiri di Pengaturan AI; key disimpan di
  ~/Library/Application Support/MenoClipper/, bukan di dalam app.
- Merekam window membutuhkan izin Screen Recording (System Settings -> Privacy & Security).
- Data proyek (video, transkrip, hasil render) disimpan di
  ~/Library/Application Support/MenoClipper/data.
- Lisensi pihak ketiga: MenoClipper.app/Contents/Resources/THIRD-PARTY-NOTICES.txt

Install (English)
Drag MenoClipper.app to Applications, then right-click it -> Open. The app is not signed
with a Developer ID; on macOS 15 or newer, allow it under System Settings -> Privacy &
Security -> "Open Anyway". MenoClipper lives in the menu bar and opens its UI in your
browser at http://127.0.0.1:3000. AI features are optional and use your own API key.
EOF

# Identitas penandatanganan yang sama dengan build_app.sh; tanpa sertifikat -> ad-hoc.
SIGN_ID="${MENOCLIPPER_SIGN_ID:-MenoClipper Local Signing}"
if security find-identity -v -p codesigning 2>/dev/null | grep -F "\"$SIGN_ID\"" >/dev/null; then
  log "Menandatangani ulang dengan identitas: $SIGN_ID"
else
  log "Sertifikat '$SIGN_ID' tidak ada; menandatangani ad-hoc"
  SIGN_ID="-"
fi
codesign --force --sign "$SIGN_ID" "$STAGING/$NAME.app" >/dev/null 2>&1 || \
  echo "PERINGATAN: codesign gagal; app tetap bisa dibuka dengan klik kanan > Open."
codesign --verify "$STAGING/$NAME.app" 2>/dev/null || echo "PERINGATAN: verifikasi tanda tangan bundle gagal."

log "Membuat DMG (kompresi bisa memakan beberapa menit)"
# Finder bisa saja menulis .DS_Store di folder staging selama skrip berjalan.
rm -f "$STAGING/.DS_Store"
rm -f "$DMG"
hdiutil create -volname "$NAME $VERSION" -srcfolder "$STAGING" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGING"

log "Selesai: $DMG"
ls -lh "$DMG" | awk '{print "Ukuran:   " $5}'
echo "SHA-256:  $(shasum -a 256 "$DMG" | awk '{print $1}')"
