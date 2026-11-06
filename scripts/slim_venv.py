#!/usr/bin/env python3
"""Buang paket Python yang tidak dipakai dari venv di dalam app bundle.

Venv pengembangan berisi paket eksperimen (jax, mediapipe, onnxruntime,
matplotlib, scipy, ...) yang tidak pernah diimpor backend. Paket itu membuat
bundle membengkak beberapa ratus MB.

Cara kerja:
1. kumpulkan modul pihak ketiga yang benar-benar diimpor backend/*.py,
2. telusuri dependency (metadata pip) dari modul itu,
3. hapus file milik distribusi yang tidak termasuk hasil penelusuran,
4. modul milik distribusi yang dipertahankan tidak pernah dihapus
   (mis. beberapa paket opencv berbagi folder cv2/).

Dipakai oleh scripts/build_app.sh; aman dijalankan berulang.
"""

import ast
import importlib.metadata as md
import re
import shutil
import sys
from pathlib import Path

# Modul yang dipakai saat runtime tetapi tidak muncul sebagai import statis
# (uvicorn dipanggil lewat `python -m uvicorn`, dsb).
RUNTIME_MODULES = {
    "uvicorn", "h11", "click", "typing_extensions", "multipart", "dotenv",
    "yaml", "uvloop", "watchfiles", "websockets", "httptools", "regex",
    "httptools",
}

SKIP_SUFFIXES = (".dist-info", ".egg-info", ".egg-link", ".pth")


def norm(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def imported_modules(backend_dir):
    """Modul top-level pihak ketiga yang diimpor file Python backend."""
    import sys as _sys
    stdlib = set(_sys.stdlib_module_names)
    found = set()
    for path in Path(backend_dir).glob("*.py"):
        if path.name.endswith(".bak") or ".before" in path.name or ".backup" in path.name:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib:
                        found.add(top)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in stdlib:
                        found.add(top)
    return found


def requirement_names(dist_name):
    out = []
    for raw in md.requires(dist_name) or []:
        marker = raw.split(";", 1)[1] if ";" in raw else ""
        if "extra" in marker:  # dependency hanya untuk extra opsional
            continue
        dep = re.split(r"[<>=!~\[; ]", raw)[0].strip()
        if dep:
            out.append(dep)
    return out


def main():
    if len(sys.argv) != 3:
        raise SystemExit("pakai: slim_venv.py <venv_dir> <backend_src_dir>")
    venv = Path(sys.argv[1]).resolve()
    backend = Path(sys.argv[2]).resolve()
    site = venv / "lib" / "python3.11" / "site-packages"
    if not site.is_dir():
        raise SystemExit(f"site-packages tidak ditemukan: {site}")

    # Metadata harus dibaca dari site-packages venv ini, bukan milik mesin build.
    sys.path.insert(0, str(site))
    distributions = {}
    for dist in md.distributions(path=[str(site)]):
        name = dist.metadata["Name"]
        if name:
            distributions[norm(name)] = dist

    by_top = {}
    for key, dist in distributions.items():
        for file in dist.files or []:
            parts = file.parts
            if not parts:
                continue
            top = parts[0]
            if top == ".." or top.endswith(SKIP_SUFFIXES):
                continue
            by_top.setdefault(norm(top), set()).add(key)

    seeds = imported_modules(backend) | RUNTIME_MODULES
    queue = []
    for module in seeds:
        queue.extend(by_top.get(norm(module), ()))
        if norm(module) in distributions:
            queue.append(norm(module))

    keep = set()
    while queue:
        key = queue.pop()
        if key in keep or key not in distributions:
            continue
        keep.add(key)
        for dep in requirement_names(distributions[key].metadata["Name"]):
            dep_key = norm(dep)
            if dep_key in distributions:
                queue.append(dep_key)
            else:
                queue.extend(by_top.get(dep_key, ()))

    prune = [key for key in distributions if key not in keep]
    if not prune:
        print("tidak ada paket yang perlu dibuang")
        return

    # Folder milik paket yang dipertahankan tidak boleh ikut terhapus
    protected = set()
    for key in keep:
        for file in distributions[key].files or []:
            parts = file.parts
            if parts and not parts[0].endswith(SKIP_SUFFIXES):
                protected.add(parts[0])

    removed_files = 0
    removed_bytes = 0
    for key in prune:
        dist = distributions[key]
        for file in dist.files or []:
            parts = file.parts
            if not parts or parts[0] in protected:
                continue
            target = site.joinpath(*parts)
            try:
                if target.is_file() and not target.is_symlink():
                    size = target.stat().st_size
                    target.unlink()
                    removed_files += 1
                    removed_bytes += size
                elif target.is_symlink():
                    target.unlink()
                    removed_files += 1
            except OSError:
                continue

    # Bersihkan sisa folder kosong, cache, dan folder dist-info paket terbuang.
    for key in prune:
        for candidate in site.glob(f"{key.replace('-', '_')}*"):
            if candidate.is_dir() and candidate.name.endswith((".dist-info", ".egg-info")):
                shutil.rmtree(candidate, ignore_errors=True)

    for cache in site.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    for pyc in site.rglob("*.pyc"):
        try:
            removed_bytes += pyc.stat().st_size
            pyc.unlink()
        except OSError:
            pass

    # Buang folder kosong berulang.
    for _ in range(6):
        empties = [d for d in site.rglob("*") if d.is_dir() and not any(d.iterdir())]
        if not empties:
            break
        for folder in empties:
            try:
                folder.rmdir()
            except OSError:
                pass

    print(
        f"venv dirapikan: {len(prune)} paket dibuang, "
        f"{removed_files} file, ~{removed_bytes / 1e6:.0f} MB"
    )
    print("dibuang: " + ", ".join(sorted(prune)))


if __name__ == "__main__":
    main()
