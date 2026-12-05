#!/bin/bash
# Self-check folder data & pengaturan launcher (resolveDataDir / resolveSettingsDir di
# scripts/launcher.swift), tanpa menjalankan app: kode launcher dikompilasi bersama probe kecil
# di dalam bundle contoh, lalu dijalankan dengan folder rumah palsu (CFFIXED_USER_HOME).
# Yang diuji: defaults.json kosong (DMG rilis → folder milik pemakai), tanpa kunci data_dir,
# path yang ada, path yang tidak ada, dan override MENOCLIPPER_DATA.
# Pakai: scripts/selfcheck_launcher_dirs.sh   (perlu Xcode Command Line Tools)

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
APP="$T/Probe.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$T/home" "$T/data-lama"

cat > "$T/main.swift" <<'EOF'
import AppKit
import Foundation
let delegate = AppDelegate()
let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
    .appendingPathComponent(appName, isDirectory: true)
print("\(delegate.resolveDataDir().path)\t\(delegate.resolveSettingsDir().path)\t\(support.path)")
EOF
xcrun swiftc -o "$APP/Contents/MacOS/probe" "$T/main.swift" \
  "$ROOT/scripts/launcher.swift" "$ROOT/scripts/launcher_http.swift" -framework Cocoa -framework ServiceManagement

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>probe</string>
<key>CFBundleIdentifier</key><string>local.menoclipper.probe</string>
<key>CFBundleName</key><string>probe</string>
<key>CFBundlePackageType</key><string>BNDL</string>
</dict></plist>
EOF

FAILED=0
run() {  # run <label> <isi defaults.json> [VAR=nilai ...]
  local label="$1" body="$2"; shift 2
  printf '%s' "$body" > "$APP/Contents/Resources/defaults.json"
  local data settings support want
  IFS=$'\t' read -r data settings support <<<"$(CFFIXED_USER_HOME="$T/home" env "$@" "$APP/Contents/MacOS/probe")"
  case "$label" in
    path-ada) want="$T/data-lama" ;;
    env)      want="$T/dari-env" ;;
    *)        want="$support/data" ;;
  esac
  if [ "$data" = "$want" ] && [ "$settings" = "$support" ]; then
    echo "  [$label] OK"
  else
    echo "  [$label] GAGAL: data=$data pengaturan=$settings (seharusnya $want / $support)"
    FAILED=1
  fi
}

run kosong '{"data_dir": ""}'
run tanpa-kunci '{}'
run path-ada "{\"data_dir\": \"$T/data-lama\"}"
run path-tidak-ada '{"data_dir": "/nonexistent/mesin-build/data"}'
run env '{"data_dir": ""}' MENOCLIPPER_DATA="$T/dari-env"

# Kedua fungsi hanya menghitung path dan tidak boleh membuat folder.
if [ -e "$T/home/Library/Application Support/MenoClipper/data" ]; then
  echo "  folder data dibuat padahal tidak seharusnya"; FAILED=1
fi
[ "$FAILED" = 0 ] || exit 1
echo "OK"
