#!/bin/bash
# Self-check pemeriksaan HTTP launcher (lihat launcher_http.swift), tanpa jaringan luar:
# satu server HTTP lokal dan satu port tertutup.
# Pakai: scripts/selfcheck_launcher_http.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="8765"
TMP="$(mktemp -d)"
SERVER=""
cleanup() {
  if [ -n "$SERVER" ]; then kill "$SERVER" 2>/dev/null || true; wait "$SERVER" 2>/dev/null || true; fi
  rm -rf "$TMP"
}
trap cleanup EXIT

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "port $PORT sedang dipakai; self-check dibatalkan" >&2; exit 1
fi

cat > "$TMP/main.swift" <<'EOF'
import Foundation
let status = httpStatus(URL(string: CommandLine.arguments[1])!)
print(status.map(String.init) ?? "nil")
EOF
xcrun swiftc -O -o "$TMP/probe" "$ROOT/scripts/launcher_http.swift" "$TMP/main.swift"

python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$TMP" >/dev/null 2>&1 &
SERVER=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do
  curl -s -m 1 -o /dev/null "http://127.0.0.1:$PORT/" && break
  sleep 0.3
done

expect() {  # expect <hasil-berharap> <url>
  local got
  got="$("$TMP/probe" "$2")"
  [ "$got" = "$1" ] || { echo "gagal: $2 -> ${got:-kosong} (seharusnya $1)" >&2; exit 1; }
}
expect 200 "http://127.0.0.1:$PORT/"
expect 404 "http://127.0.0.1:$PORT/tidak-ada"
expect nil "http://127.0.0.1:1/"
echo "OK"
