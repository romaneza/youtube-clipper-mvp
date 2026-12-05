#!/bin/bash
# Memastikan MenoClipper.app bisa dipindah ke komputer lain: salinan bundle dijalankan
# sebagai "pengguna baru" di sandbox yang MENOLAK membaca folder proyek dan folder rumah asli.
#
# Yang ikut teruji:
# - venv Python: pyvenv.cfg `home` ditunjuk ke path yang tidak ada (seperti path mesin build
#   di komputer orang), interpreter tetap memakai python + site-packages dari dalam bundle;
# - ffmpeg, ffprobe, node dari dalam bundle;
# - backend FastAPI dan frontend Next.js — hasil build Next menanam path absolut mesin build,
#   jadi perlu dipastikan tidak dipakai saat runtime.
# Data, pengaturan, dan HOME diarahkan ke folder sementara; data asli tidak disentuh.
#
# Pakai:  scripts/verify_relocatable.sh [MenoClipper.app]     (default: dist/MenoClipper.app)
# Butuh:  /usr/bin/sandbox-exec, port 8055 & 3055 bebas.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:-$ROOT/dist/MenoClipper.app}"
[ -d "$SRC" ] || { echo "ERROR: $SRC tidak ada" >&2; exit 1; }
[ -x /usr/bin/sandbox-exec ] || { echo "ERROR: sandbox-exec tidak ada" >&2; exit 1; }

S=/tmp/menoclipper-relocatable
BP=8055; FP=3055
BACKEND=""; FRONTEND=""; FAILED=0
cleanup() {
  [ -n "$BACKEND" ] && kill "$BACKEND" 2>/dev/null
  [ -n "$FRONTEND" ] && kill "$FRONTEND" 2>/dev/null
  wait 2>/dev/null
  rm -rf "$S"
}
trap cleanup EXIT

for p in $BP $FP; do
  lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { echo "ERROR: port $p dipakai" >&2; exit 1; }
done

rm -rf "$S"
mkdir -p "$S/data/videos" "$S/data/renders" "$S/data/captures" "$S/settings" "$S/home" || exit 1
# Kloning bila sumber di volume yang sama (sekejap); kalau tidak, salinan biasa.
if ! cp -Rc "$SRC" "$S/MenoClipper.app" 2>/dev/null; then
  rm -rf "$S/MenoClipper.app"; cp -R "$SRC" "$S/MenoClipper.app"
fi
RES="$S/MenoClipper.app/Contents/Resources"
[ -f "$RES/venv/pyvenv.cfg" ] || { echo "ERROR: salinan bundle tidak lengkap" >&2; exit 1; }
sed -i '' 's|^home = .*|home = /nonexistent/mesin-build/python/bin|' "$RES/venv/pyvenv.cfg"

# Proses uji tidak boleh membaca folder proyek maupun folder rumah asli.
SB='(version 1)(allow default)(deny file-read* (subpath "'"$ROOT"'")(subpath "'"$HOME"'"))'
BASE_ENV=(HOME="$S/home" PATH="$RES/bin:/usr/bin:/bin:/usr/sbin:/sbin" PYTHONDONTWRITEBYTECODE=1)
PY_ENV=(PYTHONHOME="$RES/python" PYTHONUNBUFFERED=1 MENOCLIPPER_DATA="$S/data"
        MENOCLIPPER_SETTINGS="$S/data/output_settings.json" MENOCLIPPER_USER_SETTINGS="$S/settings"
        MENOCLIPPER_FFMPEG="$RES/bin/ffmpeg" MENOCLIPPER_FFPROBE="$RES/bin/ffprobe")
check() {  # check <label> <perintah...> — perintah harus berhasil (exit 0)
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then echo "  OK    $label"; else echo "  GAGAL $label"; FAILED=1; fi
}
http() { curl -s -m 8 -o /dev/null -w '%{http_code}' "$1"; }
wait_http() {  # wait_http <url> <pid> <percobaan>
  for _ in $(seq 1 "$3"); do
    [ "$(http "$1")" = "200" ] && return 0
    sleep 0.5; kill -0 "$2" 2>/dev/null || return 1
  done
  return 1
}
url_checks() {  # url_checks <url-dasar> <jalur...>
  local base="$1"; shift
  for p in "$@"; do
    if [ "$(http "$base$p")" = "200" ]; then echo "  OK    $p"; else echo "  GAGAL $p"; FAILED=1; fi
  done
}
log_errors() {  # log_errors <label> <file> <pola>
  if grep -q -i -E "$3" "$2"; then
    echo "  GAGAL error di log $1:"; grep -i -E "$3" "$2" | head -5 | sed "s|$S|<salinan>|g"; FAILED=1
  fi
}

echo "sandbox"
if sandbox-exec -p "$SB" /bin/cat "$ROOT/README.md" >/dev/null 2>&1; then
  echo "  GAGAL sandbox tidak memblokir folder proyek"; FAILED=1
else
  echo "  OK    folder proyek & rumah asli tak terbaca oleh proses uji"
fi

echo "interpreter + pustaka berat"
cd "$RES" || exit 1
out="$(sandbox-exec -p "$SB" env -i "${BASE_ENV[@]}" "${PY_ENV[@]}" "$RES/venv/bin/python" \
  -c "import uvicorn, fastapi, cv2, numpy, PIL, torch, backend.main" 2>&1)"
if [ $? = 0 ]; then
  echo "  OK    uvicorn, fastapi, cv2, numpy, PIL, torch, backend.main terimpor"
else
  echo "  GAGAL ${out:0:300}"; FAILED=1
fi
check "ffmpeg -version" "$RES/bin/ffmpeg" -version
check "ffprobe -version" "$RES/bin/ffprobe" -version
check "node -v" "$RES/bin/node" -v

echo "backend (port $BP, pengguna baru)"
sandbox-exec -p "$SB" env -i "${BASE_ENV[@]}" "${PY_ENV[@]}" \
  "$RES/venv/bin/python" -m uvicorn backend.main:app --host 127.0.0.1 --port $BP > "$S/backend.log" 2>&1 &
BACKEND=$!
if wait_http "http://127.0.0.1:$BP/api/projects" "$BACKEND" 80; then echo "  OK    menyala"; else echo "  GAGAL tidak menyambung"; FAILED=1; fi
url_checks "http://127.0.0.1:$BP" /api/projects /openapi.json /api/ai-settings /api/transcription-settings /api/output-settings
log_errors backend "$S/backend.log" 'traceback|exception|permission denied|operation not permitted'

echo "frontend (port $FP)"
cd "$RES/frontend" || exit 1
sandbox-exec -p "$SB" env -i HOME="$S/home" PATH="$RES/bin:/usr/bin:/bin" PORT=$FP HOSTNAME=127.0.0.1 \
  NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 MENOCLIPPER_DATA="$S/data" \
  "$RES/bin/node" server.js > "$S/frontend.log" 2>&1 &
FRONTEND=$!
if wait_http "http://127.0.0.1:$FP/" "$FRONTEND" 80; then echo "  OK    menyala"; else echo "  GAGAL tidak menyambung"; FAILED=1; fi
url_checks "http://127.0.0.1:$FP" / /analyze /football /obs /settings
log_errors frontend "$S/frontend.log" 'error|ENOENT|cannot find|EACCES|EPERM'

[ "$FAILED" = 0 ] || exit 1
echo "OK"
