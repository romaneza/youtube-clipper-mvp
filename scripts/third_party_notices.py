"""Menulis THIRD-PARTY-NOTICES.txt (dan teks lisensi yang tersedia) ke dalam bundle.

Paket Python dibaca dari dist-info di venv bundle. Komponen lain (ffmpeg, ffprobe + dylib,
Python, Node) didaftarkan tetap karena tidak membawa metadata; hanya yang benar-benar ada di
bundle yang dituliskan. Teks lisensi lengkap paket Python tetap ada di <paket>.dist-info.

Pakai: python3 scripts/third_party_notices.py <Contents/Resources>
"""

import re
import subprocess
import sys
import urllib.request
from pathlib import Path

SITE_PACKAGES = "venv/lib/python3.11/site-packages"
LICENSE_TEXTS = [
    ("FFmpeg-GPL-3.0.txt", [
        "https://raw.githubusercontent.com/spdx/license-list-data/main/text/GPL-3.0-or-later.txt",
        "https://www.gnu.org/licenses/gpl-3.0.txt",
    ]),
]

# (pola file yang harus ada di bundle, nama, URL, lisensi, catatan)
NATIVE_LIBS = [
    ("bin/ffmpeg", "FFmpeg — ffmpeg", "https://ffmpeg.org", "GPL-3.0-or-later",
     "build evermeet.cx (https://evermeet.cx/ffmpeg/)"),
    ("bin/ffprobe", "FFmpeg — ffprobe", "https://ffmpeg.org", "GPL-3.0-or-later",
     "build Homebrew (https://formulae.brew.sh/formula/ffmpeg)"),
    ("bin/lib/libavcodec*.dylib", "FFmpeg — libavcodec, libavdevice, libavfilter, libavformat, "
     "libavutil, libswresample, libswscale", "https://ffmpeg.org", "GPL-3.0-or-later",
     "build Homebrew"),
    ("bin/lib/libx264*.dylib", "x264 — libx264", "https://www.videolan.org/developers/x264.html",
     "GPL-2.0-or-later", ""),
    ("bin/lib/libx265*.dylib", "x265 — libx265", "https://x265.org", "GPL-2.0-or-later", ""),
    ("bin/lib/libvpx*.dylib", "libvpx", "https://chromium.googlesource.com/webm/libvpx",
     "BSD-3-Clause", ""),
    ("bin/lib/libdav1d*.dylib", "dav1d — libdav1d", "https://code.videolan.org/videolan/dav1d",
     "BSD-2-Clause", ""),
    ("bin/lib/libSvtAv1Enc*.dylib", "SVT-AV1 — libSvtAv1Enc",
     "https://gitlab.com/AOMediaCodec/SVT-AV1", "BSD-3-Clause-Clear", ""),
    ("bin/lib/libopus*.dylib", "Opus — libopus", "https://opus-codec.org", "BSD-3-Clause", ""),
    ("bin/lib/libmp3lame*.dylib", "LAME — libmp3lame", "https://lame.sourceforge.io",
     "LGPL-2.0-or-later", ""),
    ("bin/lib/libvmaf*.dylib", "libvmaf", "https://github.com/Netflix/vmaf",
     "BSD-2-Clause-Patent", ""),
    ("bin/lib/libmpg123*.dylib", "mpg123 — libmpg123", "https://www.mpg123.org",
     "LGPL-2.1-or-later", ""),
    ("bin/lib/libssl*.dylib", "OpenSSL — libcrypto, libssl", "https://openssl-library.org",
     "Apache-2.0", ""),
    ("bin/lib/liblzma*.dylib", "XZ Utils — liblzma", "https://tukaani.org/xz", "0BSD", ""),
    ("bin/lib/libX11*.dylib", "X11 client libraries — libX11, libXau, libXdmcp, libxcb",
     "https://x.org", "MIT", ""),
]


def run(args):
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=30)
        return " ".join((out.stdout or out.stderr).strip().split())
    except (OSError, subprocess.SubprocessError):
        return ""


def fetch(urls, timeout=20):
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return response.read()
        except OSError:
            continue
    return None


def python_packages(site):
    rows = []
    for meta in sorted(site.glob("*.dist-info/METADATA")):
        name = version = license_ = ""
        for line in meta.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                break
            key, _, value = line.partition(":")
            value = value.strip()
            if key == "Name":
                name = value
            elif key == "Version":
                version = value
            elif key == "License-Expression" and not license_:
                license_ = value
            elif key == "Classifier" and value.startswith("License ::") and not license_:
                license_ = value.split("::")[-1].strip()
            elif key == "License" and not license_ and value and not value.startswith("UNKNOWN"):
                license_ = re.sub(r"\s+", " ", value)[:80]
        if name:
            rows.append((name, version, license_ or "lihat dist-info"))
    return rows


def write_license_texts(res, licenses_dir, node_version):
    written, missing = [], []
    texts = list(LICENSE_TEXTS)
    if node_version:
        major = node_version.lstrip("v").split(".")[0]
        texts.append(("node-LICENSE.txt", [f"https://raw.githubusercontent.com/nodejs/node/{node_version}/LICENSE",
                                           f"https://raw.githubusercontent.com/nodejs/node/{major}/LICENSE"]))
    for filename, urls in texts:
        data = fetch(urls)
        if data:
            (licenses_dir / filename).write_bytes(data)
            written.append(f"licenses/{filename}")
        else:
            missing.append(filename)
    return written, missing


def main():
    if len(sys.argv) != 2:
        raise SystemExit("pakai: third_party_notices.py <Contents/Resources>")
    res = Path(sys.argv[1]).resolve()
    rule = "-" * 48

    lines = ["Pemberitahuan lisensi pihak ketiga — MenoClipper", "=" * 48, "",
             "MenoClipper sendiri berlisensi MIT: https://github.com/romaneza/youtube-clipper-mvp",
             "App ini membawa komponen pihak ketiga di bawah. Setiap komponen tetap tunduk pada",
             "lisensinya masing-masing. Penulisannya mengikuti metadata yang tersedia; teks lisensi",
             "yang otoritatif ada di upstream masing-masing.", "", "KOMPONEN BAWAAN", rule]
    listed = 0
    for pattern, name, url, license_, note in NATIVE_LIBS:
        files = sorted(res.glob(pattern))
        if not files:
            continue
        listed += 1
        built = ""
        if pattern in ("bin/ffmpeg", "bin/ffprobe"):
            first = run([str(res / pattern), "-version"])
            version = re.split(r"\s{2,}|\s+Copyright", first)[0]
            built = f"; {version}" if version else ""
        extra = f" — {note}{built}" if (note or built) else ""
        lines.append(f"{name}{extra}\n    Lisensi: {license_}\n    {url}")
    py_version = run([str(res / "python/bin/python3.11"), "--version"]).removeprefix("Python ")
    lines.append(f"Python {py_version}\n    Lisensi: PSF-2.0 — https://www.python.org"
                 "\n    Teks lengkap: python/lib/python3.11/LICENSE.txt")
    node_version = run([str(res / "bin/node"), "-v"])
    if node_version:
        lines.append(f"Node.js {node_version}\n    Lisensi: MIT — https://nodejs.org"
                     "\n    Teks lengkap: licenses/node-LICENSE.txt")

    rows = python_packages(res / SITE_PACKAGES)
    lines += ["", "PAKET PYTHON", rule,
              f"Di {SITE_PACKAGES}/; teks lisensi tiap paket ada di folder <nama>-<versi>.dist-info/.", ""]
    lines += [f"{name} {version}\n    Lisensi: {license_}" for name, version, license_ in rows]
    lines += ["", "KODE SUMBER", rule,
              "FFmpeg:      https://ffmpeg.org/download.html",
              "Resep build ffprobe + pustaka (Homebrew): https://formulae.brew.sh/formula/ffmpeg",
              "Python:      https://www.python.org/downloads/source/",
              "Node.js:     https://nodejs.org/en/download/releases",
              "Paket Python: alamat proyek tercantum di tiap dist-info/METADATA.", ""]

    (res / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    licenses_dir = res / "licenses"
    licenses_dir.mkdir(exist_ok=True)
    written, missing = write_license_texts(res, licenses_dir, node_version)
    for path in written:
        print(f"teks lisensi: {path}")
    for filename in missing:
        print(f"PERINGATAN: teks lisensi {filename} tidak terunduh", file=sys.stderr)
    print(f"THIRD-PARTY-NOTICES.txt: {listed} kelompok komponen bawaan + {len(rows)} paket Python")
    if listed < len(NATIVE_LIBS):
        print(f"(catatan: {len(NATIVE_LIBS) - listed} pola tidak ada di bundle dan dilewati)")


if __name__ == "__main__":
    main()
