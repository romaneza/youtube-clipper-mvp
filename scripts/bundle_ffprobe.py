#!/usr/bin/env python3
"""Salin ffprobe + library non-sistemnya ke dalam app bundle.

Homebrew memasang load command dengan path absolut (mis. /usr/local/Cellar/...),
sehingga ffprobe tidak bisa dipindah begitu saja. Skrip ini:
1. menelusuri semua dependency non-sistem secara rekursif,
2. menyalinnya ke <dest>/lib dengan nama file asli,
3. menulis ulang load command ke @executable_path/lib/... (ffprobe)
   dan @loader_path/... (antar dylib),
4. menandatangani ulang secara ad-hoc.

Dipakai oleh scripts/build_app.sh.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

SYSTEM_PREFIXES = ("/usr/lib/", "/System/", "/Library/Apple/")


def deps(path):
    out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"otool gagal untuk {path}: {out.stderr.strip()}")
    result = []
    for line in out.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        result.append(line.split(" ")[0])
    return result


def is_system(path):
    return path.startswith(SYSTEM_PREFIXES)


def copy_closure(binary, libdir):
    libdir.mkdir(parents=True, exist_ok=True)
    copied = {}
    queue = [os.path.realpath(binary)]
    while queue:
        current = queue.pop()
        for dep in deps(current):
            if is_system(dep) or dep.startswith("@") or dep.startswith("/usr/local/bin"):
                continue
            if not Path(dep).exists():
                continue
            name = Path(dep).name
            if name in copied:
                continue
            source = os.path.realpath(dep)
            target = libdir / name
            shutil.copy2(source, target)
            os.chmod(target, 0o755)
            copied[name] = target
            queue.append(source)
    return copied


def rewrite(binary, libdir, copied, executable):
    prefix = "@executable_path/lib" if executable else "@loader_path"
    for dep in deps(binary):
        name = Path(dep).name
        if name not in copied:
            continue
        subprocess.run(
            ["install_name_tool", "-change", dep, f"{prefix}/{name}", str(binary)],
            check=True,
        )
    if not executable:
        subprocess.run(
            ["install_name_tool", "-id", f"@loader_path/{Path(binary).name}", str(binary)],
            check=True,
        )


def sign(path):
    subprocess.run(["codesign", "--force", "--sign", "-", str(path)],
                   capture_output=True, text=True)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("pakai: bundle_ffprobe.py <ffprobe> <dest_dir>")
    source = Path(sys.argv[1]).resolve()
    dest = Path(sys.argv[2]).resolve()
    if not source.is_file():
        raise SystemExit(f"ffprobe tidak ditemukan: {source}")

    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "ffprobe"
    shutil.copy2(source, target)
    os.chmod(target, 0o755)

    libdir = dest / "lib"
    copied = copy_closure(target, libdir)

    # Dylib dulu, baru executable.
    for name, path in sorted(copied.items()):
        rewrite(path, libdir, copied, executable=False)
        sign(path)
    rewrite(target, libdir, copied, executable=True)
    sign(target)

    result = subprocess.run([str(target), "-version"], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit("ffprobe hasil bundle tidak bisa dijalankan:\n" + result.stderr[:800])
    print(f"ffprobe dibundel: {target} ({len(copied)} library)")


if __name__ == "__main__":
    main()
