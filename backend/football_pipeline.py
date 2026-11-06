"""Football Highlights — orkestrasi pipeline analisis (tanpa FastAPI, mudah diuji).

Urutan (coarse-to-fine): ingest -> papan skor -> audio -> pindai video -> komentator (pendukung)
-> kandidat event -> skor + batas klip -> simpan.
"""

import copy
import json
import os
import time
from pathlib import Path

import numpy as np

try:
    from . import football_audio_analyzer as audio
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_audio_analyzer as audio
try:
    from . import football_event_detector as detector
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_event_detector as detector
try:
    from . import football_ingest as ingest
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_ingest as ingest
try:
    from . import football_scoreboard as scoreboard
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoreboard as scoreboard
try:
    from . import football_scoring as scoring
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoring as scoring
try:
    from . import football_visual as visual
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_visual as visual

MODES = ("strict", "balanced", "many")
MAX_CLIPS_LIMIT = 40


def normalize_settings(raw, cfg=None):
    """Pengaturan analisis yang divalidasi. Nilai asing jatuh ke bawaan; tidak pernah melempar."""
    cfg = cfg or scoring.load_config()
    raw = raw if isinstance(raw, dict) else {}
    mode = raw.get("mode") if raw.get("mode") in cfg["modes"] else cfg["default_mode"]
    try:
        max_clips = int(raw.get("max_clips", 12))
    except (TypeError, ValueError):
        max_clips = 12
    rect = scoreboard.clamp_rect(raw["scoreboard_rect"]) if raw.get("scoreboard_rect") else None
    language = str(raw.get("language") or "id")[:8]
    sensitivity = raw.get("sensitivity") if raw.get("sensitivity") in scoring.SENSITIVITY_LEVELS else "normal"
    scope = raw.get("commentary_scope") if raw.get("commentary_scope") in ("peaks", "full") else "peaks"
    return {
        "mode": mode, "sensitivity": sensitivity, "commentary_scope": scope, "max_clips": min(max(max_clips, 1), MAX_CLIPS_LIMIT),
        "commentary": bool(raw.get("commentary", True)), "language": language if language.isalpha() else "id",
        "scoreboard_rect": rect, "use_scoreboard": bool(raw.get("use_scoreboard", True)),
    }


def to_jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def write_json_atomic(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(to_jsonable(data), ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


SIGNAL_ARRAYS = ("audio_z", "flatness", "motion_z", "green", "cut", "present")


def save_signals(job_dir, sig):
    """Simpan sinyal mentah agar seleksi bisa dihitung ulang (sensitivitas/mode) tanpa memindai video lagi."""
    job_dir = Path(job_dir)
    arrays = {k: np.asarray(sig[k]) for k in SIGNAL_ARRAYS if sig.get(k) is not None and len(sig[k])}
    tmp = job_dir / "football_signals.tmp.npz"
    np.savez_compressed(tmp, **arrays)
    os.replace(tmp, job_dir / "football_signals.npz")
    write_json_atomic(job_dir / "football_signals.json", {
        "step": sig["step"], "duration": sig.get("duration"), "absent": sig.get("absent") or [],
        "score_changes": sig.get("score_changes") or [], "commentary": sig.get("commentary") or [],
        "whistles": sig.get("whistles") or [], "whistle_candidates": sig.get("whistle_candidates") or [],
    })


def load_signals(job_dir):
    job_dir = Path(job_dir)
    npz, meta = job_dir / "football_signals.npz", job_dir / "football_signals.json"
    if not npz.is_file() or not meta.is_file():
        raise FileNotFoundError("Sinyal analisis belum tersimpan untuk proyek ini.")
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        sig = {"step": info["step"], "duration": info.get("duration"), "absent": [tuple(x) for x in info.get("absent", [])],
               "score_changes": info.get("score_changes", []), "commentary": info.get("commentary", []),
               "whistles": info.get("whistles", []), "whistle_candidates": info.get("whistle_candidates", [])}
        with np.load(npz, allow_pickle=False) as data:
            for key in data.files:
                sig[key] = data[key]
    except (OSError, ValueError, KeyError, EOFError) as exc:
        raise FileNotFoundError(f"File sinyal rusak: {exc}") from None
    return sig


def _count_runs(values, threshold):
    mask = np.asarray(values) >= threshold
    return int(((mask[1:] & ~mask[:-1]).sum()) + (1 if len(mask) and mask[0] else 0))


def summarize_signals(sig):
    """Ringkasan sinyal untuk diagnostik: menjawab 'kenapa hanya sedikit klip?' tanpa harus melihat video."""
    out = {}
    z = sig.get("audio_z")
    if z is not None and len(z):
        out.update({"audio_z_max": round(float(np.max(z)), 2), "audio_z_p95": round(float(np.percentile(z, 95)), 2),
                    "audio_surges_z2": _count_runs(z, 2.0), "audio_surges_z3": _count_runs(z, 3.0), "audio_surges_z5": _count_runs(z, 5.0)})
    mz = sig.get("motion_z")
    if mz is not None and len(mz):
        out["motion_z_max"] = round(float(np.max(mz)), 2)
    if sig.get("cut") is not None and len(sig["cut"]):
        out["camera_cuts"] = int(np.sum(sig["cut"]))
    if sig.get("green") is not None and len(sig["green"]):
        out["pitch_visible_share"] = round(float(np.mean(np.asarray(sig["green"]) >= 0.25)), 2)
    hits = {}
    for hit in sig.get("commentary") or []:
        hits[hit["category"]] = hits.get(hit["category"], 0) + 1
    out["commentary_hits"] = hits
    out["score_changes"] = len(sig.get("score_changes") or [])
    out["scoreboard_hidden_intervals"] = len(sig.get("absent") or [])
    out["whistles"] = [w.get("category") for w in sig.get("whistles") or []]
    return out


def _with_sensitivity(cfg, settings):
    cfg = copy.deepcopy(cfg or scoring.load_config())
    cfg["detect"]["sensitivity"] = scoring.SENSITIVITY_LEVELS[settings["sensitivity"]]
    return cfg


def _notice(selected, total, settings):
    if len(selected) < settings["max_clips"]:
        return (f"{len(selected)} dari {total} kandidat memenuhi ambang mode “{settings['mode']}”. "
                f"Kuota {settings['max_clips']} klip tidak dipenuhi dengan klip lemah.")
    return f"{len(selected)} klip terpilih dari {total} kandidat."


def rescore(job_dir, patch=None, cfg=None):
    """Hitung ulang kandidat dan seleksi dari sinyal tersimpan (detik, tanpa memindai video).

    patch: {mode, max_clips, sensitivity}. Hasil ditulis kembali ke football.json.
    """
    job_dir = Path(job_dir)
    result = json.loads((job_dir / "football.json").read_text(encoding="utf-8"))
    sig = load_signals(job_dir)
    settings = normalize_settings({**(result.get("settings") or {}), **{k: v for k, v in (patch or {}).items() if v is not None}}, cfg)
    cfg = _with_sensitivity(cfg, settings)
    duration = float((result.get("source") or {}).get("duration") or sig.get("duration") or 0)
    sig["whistles"] = audio.match_whistles(sig.get("whistle_candidates") or [], sig.get("present"),
                                           step=sig["step"], duration=duration)
    events = detector.detect(sig, cfg, duration)
    events, mode = scoring.finalize(events, sig, cfg, duration, mode=settings["mode"], max_clips=settings["max_clips"])
    for ev in events:
        ev["reasons"] = detector.describe(ev)
        ev.pop("seed", None)
    selected = [e for e in events if e["selected"]]
    result["events"] = events
    result["whistles"] = sig["whistles"]
    result["scoreboard"] = {**(result.get("scoreboard") or {}), "score_changes": sig.get("score_changes") or [],
                            "absent": sig.get("absent") or []}
    result["settings"] = {**(result.get("settings") or {}), **settings, "mode": mode}
    result["notice"] = _notice(selected, len(events), settings)
    result["stats"] = {**(result.get("stats") or {}), "candidates": len(events), "selected": len(selected),
                       "rescored": True, "signals": summarize_signals(sig)}
    write_json_atomic(job_dir / "football.json", result)
    return to_jsonable(result)


def run(job_dir, source, probe, transcribe=None, settings=None, progress=None, ffmpeg=None, cfg=None, source_extra=None):
    """Jalankan analisis penuh dan kembalikan dict hasil (juga disimpan ke football.json)."""
    cfg = cfg or scoring.load_config()
    settings = normalize_settings(settings, cfg)
    cfg = _with_sensitivity(cfg, settings)
    job_dir = Path(job_dir)
    stages = {}
    t_start = time.time()

    def report(stage, frac, message):
        if progress:
            progress(stage, max(0.0, min(frac, 1.0)), message)

    # 1) ingest
    report("ingest", 0.02, "Memeriksa video dan mengekstrak audio…")
    t0 = time.time()
    meta = ingest.prepare(source, job_dir, probe, ffmpeg)
    stages["ingest"] = round(time.time() - t0, 1)
    duration, width, height = meta["duration"], meta["width"], meta["height"]
    notes = list(meta["notes"])

    # 2) papan skor
    rect, sb_info = None, {"found": False, "rect": None, "confidence": 0.0, "corner": None, "notes": [], "manual": False}
    if settings["use_scoreboard"]:
        report("scoreboard", 0.08, "Mencari papan skor…")
        t0 = time.time()
        if settings["scoreboard_rect"]:
            rect = settings["scoreboard_rect"]
            sb_info = {"found": True, "rect": rect, "confidence": 1.0, "corner": None, "notes": ["Area diatur manual."], "manual": True}
        else:
            try:
                sb_info = scoreboard.detect(source, duration, (width, height), ffmpeg)
                sb_info["manual"] = False
                rect = sb_info["rect"] if sb_info["found"] else None
            except Exception as exc:
                notes.append(f"Deteksi papan skor gagal: {exc}")
        stages["scoreboard"] = round(time.time() - t0, 1)
        if not rect:
            notes.append("Papan skor tidak ditemukan; bukti perubahan skor dan penanda replay dilewati.")

    # 3) audio
    sig = {"step": audio.HOP, "duration": duration}
    prof = None
    if meta["pcm"]:
        report("audio", 0.15, "Menganalisis audio penonton…")
        t0 = time.time()
        prof = audio.energy_profile(meta["pcm"])
        z, flat = audio.crowd_signal(prof)
        sig["audio_z"], sig["flatness"] = z, flat
        sig["whistle_candidates"] = audio.whistle_candidates(audio.whistle_profile(meta["pcm"]))
        stages["audio"] = round(time.time() - t0, 1)

    # 4) pindai video (satu kali jalan)
    report("video", 0.20, "Memindai video (gerakan, kamera, papan skor)…")
    t0 = time.time()
    scan = visual.scan(source, duration, (width, height), rect=rect, ffmpeg=ffmpeg,
                       progress=lambda f: report("video", 0.20 + 0.50 * f, "Memindai video (gerakan, kamera, papan skor)…"))
    stages["video"] = round(time.time() - t0, 1)
    sig["motion_z"] = audio.robust_z(scan["motion"], floor=1.0)
    sig["green"], sig["cut"] = scan["green"], scan["cut"]
    sb_changes, sb_absent = [], []
    if rect is not None and scan["crops"] is not None:
        tl = scoreboard.analyze_timeline(scan["crops"], dt=scan["step"], source=source, rect=rect)
        sig["present"], sb_absent, sb_changes = tl["present"], tl["absent"], tl["changes"]
        sb_info["blocks"] = len(tl["blocks"])
    sig["absent"], sig["score_changes"] = sb_absent, sb_changes
    sig["whistles"] = audio.match_whistles(sig.get("whistle_candidates") or [], sig.get("present") if rect is not None else None,
                                           step=audio.HOP, duration=duration)

    # 5) komentator (hanya pendukung; hanya pada jendela di sekitar lonjakan audio)
    comm_info = {"used": False, "windows": 0, "segments": 0, "failures": 0}
    sig["commentary"] = []
    if settings["commentary"] and transcribe and meta["pcm"] is not None and "audio_z" in sig:
        if settings["commentary_scope"] == "full":
            windows = audio.full_windows(duration)                       # seluruh pertandingan: lebih akurat, lebih lambat
        else:
            windows = audio.commentary_windows(sig["audio_z"], audio.HOP, duration, extra_times=[c["t"] for c in sb_changes])
        if windows:
            report("commentary", 0.72, "Mendengarkan komentator (Whisper)…")
            t0 = time.time()
            lang = None if settings["language"] == "auto" else settings["language"]       # "auto" = deteksi otomatis oleh Whisper
            segs, failures = audio.transcribe_windows(
                meta["pcm"], windows, lang, transcribe, job_dir, ingest.write_wav,
                progress=lambda f: report("commentary", 0.72 + 0.13 * f, "Mendengarkan komentator (Whisper)…"))
            sig["commentary"] = audio.analyze_commentary(segs)
            comm_info = {"used": True, "windows": len(windows), "segments": len(segs), "failures": failures}
            stages["commentary"] = round(time.time() - t0, 1)
            if failures and not segs:
                notes.append("Transkrip komentator gagal; deteksi memakai audio dan visual saja.")
    elif settings["commentary"] and not transcribe:
        notes.append("Whisper tidak tersedia; komentator dilewati.")

    # 6) kandidat + skor
    try:
        save_signals(job_dir, sig)                                       # memungkinkan hitung ulang cepat (sensitivitas/mode)
    except OSError as exc:
        notes.append(f"Sinyal tidak tersimpan; hitung ulang cepat tidak tersedia ({exc}).")
    report("events", 0.88, "Mencari dan menilai event…")
    t0 = time.time()
    events = detector.detect(sig, cfg, duration)
    events, mode = scoring.finalize(events, sig, cfg, duration, mode=settings["mode"], max_clips=settings["max_clips"])
    for ev in events:
        ev["reasons"] = detector.describe(ev)
        ev.pop("seed", None)
    stages["events"] = round(time.time() - t0, 1)
    selected = [e for e in events if e["selected"]]
    notice = _notice(selected, len(events), {**settings, "mode": mode})

    ex_curve, _, _, _ = detector.excitement(sig, cfg, detector.timeline_length(sig)) if detector.timeline_length(sig) else (np.zeros(0), 0, 0, 0)
    result = {
        "job_id": job_dir.name, "kind": "football", "status": "done",
        "source": {"duration": duration, "width": width, "height": height, "has_audio": bool(meta["pcm"]), **(source_extra or {})},
        "settings": {**settings, "mode": mode},
        "scoreboard": {**sb_info, "score_changes": sb_changes, "absent": sb_absent},
        "commentary": comm_info, "events": events, "notice": notice, "notes": notes,
        "whistles": sig.get("whistles") or [],
        "timeline": {"step": audio.HOP * 4, "excitement": [round(float(v), 3) for v in ex_curve[::4]]},
        "stats": {"seconds": round(time.time() - t_start, 1), "stages": stages, "candidates": len(events), "selected": len(selected),
                  "signals": summarize_signals(sig), "commentary_windows": comm_info.get("windows", 0)},
        "config": {"weights": cfg["weights"], "modes": cfg["modes"]},
    }
    report("save", 0.97, "Menyimpan hasil…")
    write_json_atomic(job_dir / "football.json", result)
    report("done", 1.0, "Selesai")
    return to_jsonable(result)
