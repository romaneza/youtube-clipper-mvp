"""Football Highlights — endpoint FastAPI (terpisah dari endpoint podcast).

Didaftarkan lewat configure(app, ...) dari main.py supaya perubahan di main.py hanya beberapa baris
dan fitur podcast/caption yang sudah berfungsi tidak tersentuh. Analisis berjalan di thread latar dengan
status per tahap, karena pertandingan penuh bisa memakan waktu belasan menit.
"""

import importlib.util
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

try:
    from . import football_pipeline as pipeline
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_pipeline as pipeline
try:
    from . import football_render as render_mod
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_render as render_mod
try:
    from . import football_scoreboard as scoreboard
except ImportError:  # dijalankan sebagai skrip/tes tanpa paket
    import football_scoreboard as scoreboard

router = APIRouter()
_deps = {}
_JOBS = {}
_LOCK = threading.Lock()
_RUN_SLOT = threading.Semaphore(1)          # satu analisis berat pada satu waktu
_SAFE_ID = re.compile(r"[a-zA-Z0-9_-]{1,80}")
STATUS_FILE = "football_status.json"


# ------------------------------------------------------------------ model request
class FootballAnalyzeRequest(BaseModel):
    url: str
    mode: Optional[str] = None
    max_clips: Optional[int] = None
    commentary: Optional[bool] = None
    language: Optional[str] = None
    use_scoreboard: Optional[bool] = None
    scoreboard_rect: Optional[dict] = None
    sensitivity: Optional[str] = None
    commentary_scope: Optional[str] = None


class FootballReanalyzeRequest(BaseModel):
    mode: Optional[str] = None
    max_clips: Optional[int] = None
    commentary: Optional[bool] = None
    language: Optional[str] = None
    use_scoreboard: Optional[bool] = None
    scoreboard_rect: Optional[dict] = None
    sensitivity: Optional[str] = None
    commentary_scope: Optional[str] = None


class FootballRescoreRequest(BaseModel):
    mode: Optional[str] = None
    max_clips: Optional[int] = None
    sensitivity: Optional[str] = None


class FootballRenderRequest(BaseModel):
    job_id: str
    start: float
    end: float
    mode: str = "vertical_blur"
    pin_scoreboard: bool = True
    focus: str = "center"
    label: Optional[str] = None
    scoreboard_rect: Optional[dict] = None
    save_copy: Optional[bool] = None
    output_name: Optional[str] = None


class FootballScoreboardRequest(BaseModel):
    rect: Optional[dict] = None
    redetect: bool = False


def configure(app, **deps):
    """deps: videos_dir, renders_dir, download_video, receive_upload, probe_video, transcribe_video, find_source, savedir."""
    _deps.update(deps)
    app.include_router(router)


def _dep(name):
    if name not in _deps:
        raise HTTPException(500, f"Football Highlights belum dikonfigurasi ({name}).")
    return _deps[name]


# ------------------------------------------------------------------ status job
def _job_dir(job_id, must_exist=True):
    if not _SAFE_ID.fullmatch(job_id or ""):
        raise HTTPException(400, "Job ID tidak valid.")
    path = Path(_dep("videos_dir")) / job_id
    if must_exist and not path.is_dir():
        raise HTTPException(404, "Proyek tidak ditemukan.")
    return path


def _set_status(job_id, job_dir=None, force=False, **fields):
    with _LOCK:
        st = _JOBS.setdefault(job_id, {"job_id": job_id, "state": "queued", "stage": "queued", "progress": 0.0, "message": "", "error": None, "_t": 0.0})
        changed = any(st.get(k) != v for k, v in fields.items() if k in ("state", "stage"))
        st.update(fields)
        st["updated"] = round(time.time(), 1)
        snapshot = {k: v for k, v in st.items() if not k.startswith("_")}
        write = force or changed or time.time() - st["_t"] > 2.0
        if write:
            st["_t"] = time.time()
    if write and job_dir is not None:
        try:
            pipeline.write_json_atomic(Path(job_dir) / STATUS_FILE, snapshot)
        except OSError:
            pass
    return snapshot


def get_status(job_id):
    job_dir = _job_dir(job_id)
    with _LOCK:
        live = _JOBS.get(job_id)
        if live:
            return {k: v for k, v in live.items() if not k.startswith("_")}
    result = job_dir / "football.json"
    saved = job_dir / STATUS_FILE
    if result.is_file():
        return {"job_id": job_id, "state": "done", "stage": "done", "progress": 1.0, "message": "Selesai", "error": None}
    if saved.is_file():
        try:
            data = json.loads(saved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if data.get("state") in ("queued", "running"):                 # thread-nya hilang (backend dimulai ulang)
            data.update({"state": "error", "error": "Analisis terhenti karena backend dimulai ulang. Mulai analisis lagi."})
        data.setdefault("job_id", job_id)
        return data
    raise HTTPException(404, "Status proyek tidak ditemukan.")


def _settings_from(req):
    raw = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    raw.pop("url", None)
    return pipeline.normalize_settings(raw)


def run_job(job_id, settings, url=None, source_path=None, source_info=None):
    """Isi thread analisis. Bisa dipanggil sinkron (untuk tes)."""
    job_dir = _job_dir(job_id)
    try:
        _set_status(job_id, job_dir, force=True, state="queued", stage="queued", message="Menunggu giliran…", error=None)
        with _RUN_SLOT:
            _set_status(job_id, job_dir, force=True, state="running", stage="ingest", progress=0.01, message="Memulai…")
            info = dict(source_info or {})
            if url:
                _set_status(job_id, job_dir, stage="download", progress=0.01, message="Mengunduh video…", force=True)
                source_path, dl = _dep("download_video")(url, job_dir)
                info = {"title": dl.get("title", ""), "channel": dl.get("channel", ""), "origin": "youtube", "url": url}
            if source_path is None:
                source_path = _dep("find_source")(job_dir)
            if source_path is None:
                raise RuntimeError("Video sumber tidak ditemukan.")
            transcribe = _dep("transcribe_video")

            def progress(stage, frac, message):
                _set_status(job_id, job_dir, stage=stage, progress=round(frac, 3), message=message)

            def probe(path):
                return _dep("probe_video")(path)

            pipeline.run(job_dir, source_path, probe, transcribe, settings, progress=progress, source_extra=info)
        _set_status(job_id, job_dir, force=True, state="done", stage="done", progress=1.0, message="Selesai", error=None)
    except HTTPException as exc:
        _set_status(job_id, job_dir, force=True, state="error", message="Gagal", error=str(exc.detail))
    except Exception as exc:
        print(f"[football] job {job_id} gagal: {type(exc).__name__}: {exc}")
        _set_status(job_id, job_dir, force=True, state="error", message="Gagal", error=f"{type(exc).__name__}: {exc}"[:400])


def _start(job_id, settings, **kw):
    thread = threading.Thread(target=run_job, args=(job_id, settings), kwargs=kw, daemon=True)
    thread.start()
    return thread


def _new_job():
    job_id = uuid.uuid4().hex[:12]
    job_dir = Path(_dep("videos_dir")) / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    return job_id, job_dir


# ------------------------------------------------------------------ endpoint analisis
@router.post("/api/football/analyze")
def football_analyze(req: FootballAnalyzeRequest):
    url = (req.url or "").strip()
    if not re.match(r"^https?://", url) or len(url) > 500:
        raise HTTPException(400, "Masukkan URL YouTube yang valid (diawali http:// atau https://).")
    settings = _settings_from(req)
    job_id, job_dir = _new_job()
    _set_status(job_id, job_dir, force=True, state="queued", message="Menunggu giliran…")
    _start(job_id, settings, url=url)
    return {"job_id": job_id, "settings": settings}


def _football_upload(file, mode, max_clips, commentary, language, use_scoreboard, sensitivity=None, commentary_scope=None):
    raw = {"mode": mode, "max_clips": max_clips, "commentary": commentary, "language": language, "use_scoreboard": use_scoreboard,
           "sensitivity": sensitivity, "commentary_scope": commentary_scope}
    settings = pipeline.normalize_settings({k: v for k, v in raw.items() if v is not None})
    job_id, job_dir = _new_job()
    try:
        path, info, name = _dep("receive_upload")(file, job_dir)
    except Exception:
        import shutil
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    source_info = {"title": info.get("title", name), "channel": "", "origin": "upload", "filename": name}
    _set_status(job_id, job_dir, force=True, state="queued", message="Menunggu giliran…")
    _start(job_id, settings, source_path=path, source_info=source_info)
    return {"job_id": job_id, "settings": settings}


if importlib.util.find_spec("python_multipart") or importlib.util.find_spec("multipart"):
    @router.post("/api/football/analyze-upload")
    def football_analyze_upload(
        file: UploadFile = File(...),
        mode: Optional[str] = Form(None),
        max_clips: Optional[int] = Form(None),
        commentary: Optional[bool] = Form(None),
        language: Optional[str] = Form(None),
        use_scoreboard: Optional[bool] = Form(None),
        sensitivity: Optional[str] = Form(None),
        commentary_scope: Optional[str] = Form(None),
    ):
        return _football_upload(file, mode, max_clips, commentary, language, use_scoreboard, sensitivity, commentary_scope)
else:
    @router.post("/api/football/analyze-upload")
    def football_analyze_upload_unavailable():
        raise HTTPException(501, "Upload video lokal membutuhkan paket python-multipart. Jalankan: pip install python-multipart, lalu restart backend.")


@router.post("/api/football/reanalyze/{job_id}")
def football_reanalyze(job_id: str, req: FootballReanalyzeRequest | None = None):
    job_dir = _job_dir(job_id)
    with _LOCK:
        live = _JOBS.get(job_id)
        if live and live.get("state") in ("queued", "running"):
            raise HTTPException(409, "Analisis untuk proyek ini masih berjalan.")
    source = _dep("find_source")(job_dir)
    if source is None:
        raise HTTPException(404, "Video sumber tidak ditemukan.")
    old = _read_result(job_dir, required=False) or {}
    merged = dict(old.get("settings") or {})
    if req is not None:
        merged.update(req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True))
    settings = pipeline.normalize_settings(merged)
    info = {k: v for k, v in (old.get("source") or {}).items() if k in ("title", "channel", "origin", "url", "filename")}
    _set_status(job_id, job_dir, force=True, state="queued", stage="queued", progress=0.0, message="Menunggu giliran…", error=None)
    _start(job_id, settings, source_path=source, source_info=info)
    return {"job_id": job_id, "settings": settings}


@router.post("/api/football/rescore/{job_id}")
def football_rescore(job_id: str, req: FootballRescoreRequest | None = None):
    """Hitung ulang seleksi (mode, jumlah klip, sensitivitas) dari sinyal tersimpan: instan, tanpa memindai video."""
    job_dir = _job_dir(job_id)
    with _LOCK:
        live = _JOBS.get(job_id)
        if live and live.get("state") in ("queued", "running"):
            raise HTTPException(409, "Analisis untuk proyek ini masih berjalan.")
    if not (job_dir / "football.json").is_file():
        raise HTTPException(404, "Hasil analisis belum tersedia.")
    patch = {}
    if req is not None:
        patch = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    try:
        return pipeline.rescore(job_dir, patch)
    except FileNotFoundError:
        raise HTTPException(409, "Proyek ini dibuat sebelum hitung ulang cepat tersedia. Jalankan analisis ulang satu kali.")


@router.get("/api/football/status/{job_id}")
def football_status(job_id: str):
    return get_status(job_id)


def _read_result(job_dir, required=True):
    path = Path(job_dir) / "football.json"
    if not path.is_file():
        if required:
            raise HTTPException(404, "Hasil analisis belum tersedia.")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if required:
            raise HTTPException(500, "File hasil analisis rusak.")
        return None


@router.get("/api/football/result/{job_id}")
def football_result(job_id: str):
    return _read_result(_job_dir(job_id))


@router.get("/api/football/projects")
def football_projects():
    root = Path(_dep("videos_dir"))
    items = []
    for d in root.glob("*") if root.is_dir() else []:
        f = d / "football.json"
        if not f.is_file() or not _SAFE_ID.fullmatch(d.name):
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items.append({"job_id": d.name, "title": (r.get("source") or {}).get("title") or d.name, "duration": (r.get("source") or {}).get("duration"),
                      "candidates": (r.get("stats") or {}).get("candidates", 0), "selected": (r.get("stats") or {}).get("selected", 0),
                      "mode": (r.get("settings") or {}).get("mode"), "modified": round(f.stat().st_mtime)})
    items.sort(key=lambda x: -x["modified"])
    return {"projects": items[:50]}


# ------------------------------------------------------------------ frame, sumber, papan skor
@router.get("/api/football/frame/{job_id}")
def football_frame(job_id: str, t: float = 0.0, w: int = 640, x: Optional[float] = None, y: Optional[float] = None, bw: Optional[float] = None, bh: Optional[float] = None):
    """Frame JPEG pada detik t; bila x,y,bw,bh (0-1) diberikan, digambar kotak hijau (pratinjau papan skor)."""
    job_dir = _job_dir(job_id)
    source = _dep("find_source")(job_dir)
    if source is None:
        raise HTTPException(404, "Video sumber tidak ditemukan.")
    result = _read_result(job_dir, required=False) or {}
    size = (result.get("source") or {})
    sw, sh = size.get("width"), size.get("height")
    if not sw or not sh:
        info = _dep("probe_video")(source)
        sw, sh = info["width"], info["height"]
    duration = float((result.get("source") or {}).get("duration") or 86400)
    t = max(0.0, min(float(t), duration - 0.1 if duration > 0.2 else 0.0))
    w = max(160, min(int(w), 1920)); w -= w % 2
    h = max(2, int(round(w * sh / float(sw) / 2.0)) * 2)
    frames = scoreboard.grab_frames(source, [t], w, h)
    if not frames:
        frames = scoreboard.grab_frames(source, [0.0], w, h)
    if not frames:
        raise HTTPException(500, "Gagal mengambil frame video.")
    rect = scoreboard.clamp_rect({"x": x, "y": y, "w": bw, "h": bh}) if None not in (x, y, bw, bh) else None
    return Response(content=scoreboard.preview_jpeg(frames[0], rect, "papan skor" if rect else None), media_type="image/jpeg")


@router.get("/api/football/source/{job_id}")
def football_source(job_id: str):
    job_dir = _job_dir(job_id)
    source = _dep("find_source")(job_dir)
    if source is None:
        raise HTTPException(404, "Video sumber tidak ditemukan.")
    return FileResponse(source)


@router.get("/api/football/scoreboard/{job_id}")
def football_scoreboard_get(job_id: str):
    return (_read_result(_job_dir(job_id)).get("scoreboard")) or {}


@router.post("/api/football/scoreboard/{job_id}")
def football_scoreboard_set(job_id: str, req: FootballScoreboardRequest):
    """Atur area papan skor secara manual, atau deteksi ulang. Mengubah area untuk render (pin 9:16)."""
    job_dir = _job_dir(job_id)
    result = _read_result(job_dir)
    sb = dict(result.get("scoreboard") or {})
    if req.redetect:
        source = _dep("find_source")(job_dir)
        if source is None:
            raise HTTPException(404, "Video sumber tidak ditemukan.")
        src = result.get("source") or {}
        found = scoreboard.detect(source, float(src.get("duration") or 0), (int(src["width"]), int(src["height"])))
        sb.update({"found": found["found"], "rect": found["rect"], "confidence": found["confidence"], "corner": found["corner"], "manual": False, "notes": found["notes"]})
    elif req.rect is not None:
        rect = scoreboard.clamp_rect(req.rect)
        if rect is None:
            raise HTTPException(400, "Area papan skor tidak valid.")
        sb.update({"found": True, "rect": rect, "confidence": 1.0, "manual": True, "notes": ["Area diatur manual."]})
    else:
        raise HTTPException(400, "Kirim 'rect' atau 'redetect'.")
    result["scoreboard"] = sb
    pipeline.write_json_atomic(job_dir / "football.json", result)
    return sb


# ------------------------------------------------------------------ match highlight
class FootballMatchHighlightRequest(BaseModel):
    job_id: str
    max_clips: int = 40
    save_copy: Optional[bool] = None


def _opening_whistles(job_dir, whistles, source=None, rect=None):
    """Kick-off perkiraan (synthetic) diganti kick-off yang dihitung dari jam papan skor (waktu video - jam pertandingan).
    Bila jam tidak terbaca, peluit perkiraan dibiarkan apa adanya."""
    if source is None or rect is None:
        return whistles
    index = next((i for i, w in enumerate(whistles) if w.get("category") == "kickoff" and w.get("synthetic")), None)
    if index is None:
        return whistles
    guess = float(whistles[index].get("time") or 0.0)
    kickoff = scoreboard.kickoff_from_clock(source, rect, start_t=max(0.0, guess - 6.0))
    if kickoff is None:
        return whistles
    out = [dict(w) for w in whistles]
    out[index].update(time=kickoff, synthetic=False, label="Kick-off (dari jam papan skor)")
    return out


SHOOTOUT_MIN_SECONDS = 240.0    # sisa video setelah peluit akhir minimal ini agar dianggap adu penalti
SHOOTOUT_DELAY_SECONDS = 60.0   # adu penalti dimulai 60 detik setelah peluit akhir (ditinjau di Liverpool–Chelsea: ~56 detik)


def _shootout_start(result, duration):
    """Adu penalti: pertandingan berakhir seri (skor terakhir terbaca sama) dan masih ada sisa durasi
    setelah peluit selesai babak 2. Mengembalikan detik mulai adu penalti, atau None.
    Aturan: mulai = peluit akhir + SHOOTOUT_DELAY_SECONDS, selesai = akhir video."""
    fulltime = [w for w in result.get("whistles") or [] if w.get("category") == "fulltime" and w.get("time") is not None]
    changes = (result.get("scoreboard") or {}).get("score_changes") or []
    if not fulltime or not changes:
        return None
    final = changes[-1].get("score") or []
    if len(final) != 2 or final[0] != final[1]:
        return None
    t = float(fulltime[0]["time"])
    if duration - t < SHOOTOUT_MIN_SECONDS:
        return None
    return t + SHOOTOUT_DELAY_SECONDS


@router.post("/api/football/match-highlight")
def football_match_highlight(req: FootballMatchHighlightRequest):
    """Video highlight pertandingan 16:9: semua gol (atau peluang/kartu bila tidak ada gol), tanpa replay."""
    job_dir = _job_dir(req.job_id)
    result = _read_result(job_dir)
    source = _dep("find_source")(job_dir)
    if source is None:
        raise HTTPException(404, "Video sumber tidak ditemukan.")
    src = result.get("source") or {}
    duration = float(src.get("duration") or 0)
    sb_rect = (result.get("scoreboard") or {}).get("rect") if (result.get("scoreboard") or {}).get("found") else None
    whistles = _opening_whistles(job_dir, result.get("whistles") or [], source=source, rect=sb_rect)
    ranges = render_mod.select_match_clips(result.get("events") or [], req.max_clips,
                                           whistles, duration, shootout=_shootout_start(result, duration))
    if not ranges:
        raise HTTPException(400, "Tidak ada gol, peluang emas, atau kartu yang bisa dipakai. Analisis atau pilih klip manual.")
    renders = Path(_dep("renders_dir"))
    renders.mkdir(parents=True, exist_ok=True)
    stamp = f"{int(time.time())}{uuid.uuid4().hex[:4]}"
    out = renders / f"match_{render_mod.safe_name(req.job_id)}_{stamp}.mp4"
    try:
        info = render_mod.build_compilation(source, out, ranges, bool(src.get("has_audio", True)))
    except render_mod.RenderError as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(400, str(exc))
    response = {"file": f"/files/{out.name}", **info}
    return response


# ------------------------------------------------------------------ render
@router.post("/api/football/render")
def football_render(req: FootballRenderRequest):
    job_dir = _job_dir(req.job_id)
    result = _read_result(job_dir)
    source = _dep("find_source")(job_dir)
    if source is None:
        raise HTTPException(404, "Video sumber tidak ditemukan.")
    if req.mode not in render_mod.MODES:
        raise HTTPException(400, f"Mode harus salah satu dari: {', '.join(render_mod.MODES)}.")
    if req.focus not in ("center", "follow"):
        raise HTTPException(400, "Focus harus 'center' atau 'follow'.")
    src = result.get("source") or {}
    sb = result.get("scoreboard") or {}
    rect = scoreboard.clamp_rect(req.scoreboard_rect) if req.scoreboard_rect else (sb.get("rect") if sb.get("found") else None)
    renders = Path(_dep("renders_dir"))
    renders.mkdir(parents=True, exist_ok=True)
    stamp = f"{int(time.time())}{uuid.uuid4().hex[:4]}"
    out = renders / f"football_{render_mod.safe_name(req.job_id)}_{render_mod.safe_name(req.mode)}_{stamp}.mp4"
    try:
        info = render_mod.render(source, out, req.start, req.end, req.mode, (int(src["width"]), int(src["height"])), float(src["duration"]),
                                 rect=rect, pin=req.pin_scoreboard, absent=sb.get("absent"), focus_mode=req.focus)
    except render_mod.RenderError as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(400, str(exc))
    response = {"file": f"/files/{out.name}", **info}
    savedir = _deps.get("savedir")
    if savedir is not None:
        try:
            settings = savedir.load_settings()
            want = req.save_copy if req.save_copy is not None else settings["save_copy"]
            if want:
                if not settings["output_dir"]:
                    raise savedir.OutputError("Folder simpan belum diatur.")
                name = req.output_name or req.label or out.stem
                response["saved_path"] = str(savedir.copy_render(out, settings["output_dir"], name))
        except savedir.OutputError as exc:
            response["save_error"] = str(exc)
    return response
