import os
import re
import json
import time
import uuid
import shutil
import subprocess
import tempfile
import importlib.util
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import yt_dlp
import cv2

try:
    from . import ai_scoring
    from . import layouts
    from . import multicam
    from . import facecam
    from . import mediashare
    from . import badge
    from . import captions
    from . import savedir
    from . import subtitle_ai
    from . import transcription
except ImportError:  # dijalankan dari folder backend/
    import ai_scoring
    import layouts
    import multicam
    import facecam
    import mediashare
    import badge
    import captions
    import savedir
    import subtitle_ai
    import transcription

ROOT = Path(__file__).resolve().parent.parent
# Folder data bisa dipindah (mis. saat backend dibungkus jadi .app).
DATA = Path(os.environ.get("MENOCLIPPER_DATA") or (ROOT / "data"))
VIDEOS = DATA / "videos"
RENDERS = DATA / "renders"
for p in (VIDEOS, RENDERS):
    p.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="YouTube Clipper MVP")
app.add_middleware(
    CORSMiddleware,
    # localhost dan 127.0.0.1 diperlakukan sama: dev server memakai localhost,
    # sedangkan app bundle memuat UI dari 127.0.0.1.
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_whisper = None

class AnalyzeRequest(BaseModel):
    url: str
    # Opsional. Tanpa field ini nilai bawaan dipakai (15 klip, 40-60 detik, bahasa otomatis).
    clip_count: int | None = None
    min_duration: float | None = None
    max_duration: float | None = None
    language: str | None = None

class ReanalyzeRequest(BaseModel):
    # Semua opsional: yang tidak diisi memakai pengaturan tersimpan proyek.
    clip_count: int | None = None
    min_duration: float | None = None
    max_duration: float | None = None
    language: str | None = None

class AITitleRequest(BaseModel):
    job_id: str
    clip_index: int

class AISettingsRequest(BaseModel):
    provider: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None
    enabled: Optional[bool] = None
    local_fallback: Optional[bool] = None
    api_key: Optional[str] = None  # kosong/None = pertahankan key lama
    clear_api_key: Optional[bool] = None  # True = hapus key yang tersimpan

class OutputSettingsRequest(BaseModel):
    output_dir: Optional[str] = None   # "" = kosongkan folder simpan
    save_copy: Optional[bool] = None

class FacecamRequest(BaseModel):
    job_id: str
    start: float
    end: float

class RenderRequest(BaseModel):
    job_id: str
    start: float
    end: float
    caption: bool = True
    captions: list[dict] | None = None
    # Opsional. "center" = perilaku render lama (tidak berubah).
    layout: str = "center"
    layout_params: dict | None = None
    # Opsional. save_copy=None -> ikuti pengaturan folder simpan.
    save_copy: bool | None = None
    output_name: str | None = None
    # Badge "Source video" (ikon YouTube + teks) di tengah atas. Kosong = tanpa badge.
    source_label: str | None = None
    source_icon: bool = True
    # Gaya caption (font, warna, animasi). Kosong = caption lama (Classic) persis seperti sebelumnya.
    caption_style: dict | None = None

_whisper_lib = None


def whisper_lib():
    """Impor whisper saat pertama dibutuhkan.

    Whisper menarik torch (~3 detik), jadi backend tetap bisa menyala cepat
    (mis. saat app bundle dibuka) dan hanya membayar biaya itu ketika transkripsi.
    """
    global _whisper_lib
    if _whisper_lib is None:
        import whisper as module
        _whisper_lib = module
    return _whisper_lib


def get_whisper():
    global _whisper
    if _whisper is None:
        model_name = os.getenv("WHISPER_MODEL", "small")
        _whisper = whisper_lib().load_model(model_name)
    return _whisper

def safe_name(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", s)[:80]

# ---------------------------------------------------------------------------
# Pengaturan klip, bahasa, dan upload video lokal
# ---------------------------------------------------------------------------
MAX_CLIPS = 30
MAX_CLIP_SECONDS = 90
MIN_CLIP_SECONDS = 10
DEFAULT_CLIP_COUNT = 15
DEFAULT_MIN_SECONDS = 40
DEFAULT_MAX_SECONDS = 60

# Batas tumpang tindih antar klip. Klip adalah momen yang BERBEDA: dua klip dengan
# konten sebagian besar sama (mis. wawancara yang sama, digeser beberapa detik) hanya
# membuang jatah klip. Ambang utama dibuat ketat; ambang longgar hanya dipakai bila
# jumlah klip yang diminta belum tercapai.
MAX_CLIP_OVERLAP = 0.30
MAX_CLIP_OVERLAP_RELAXED = 0.55

ALLOWED_UPLOAD_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
UPLOAD_CHUNK_BYTES = 1024 * 1024
try:
    # Batas ukuran upload (MB). 0 = tanpa batas. Setel lagi lewat env bila perlu: MAX_UPLOAD_MB=4096
    MAX_UPLOAD_MB = max(0, int(os.getenv("MAX_UPLOAD_MB", "0")))
except ValueError:
    MAX_UPLOAD_MB = 0

SILENCE_RMS = 0.005          # di bawah ini sebuah jendela dianggap sunyi saat mendeteksi bahasa
NO_AUDIO_RMS = 0.0005        # seluruh audio di bawah ini = tidak ada suara


def clip_settings(clip_count=None, min_duration=None, max_duration=None):
    """Validasi pengaturan klip dari klien. Tanpa input -> nilai bawaan."""
    try:
        count = DEFAULT_CLIP_COUNT if clip_count is None else int(clip_count)
        if min_duration is None and max_duration is None:
            low, high = float(DEFAULT_MIN_SECONDS), float(DEFAULT_MAX_SECONDS)
        elif min_duration is None:
            low = high = float(max_duration)
        elif max_duration is None:
            low = high = float(min_duration)
        else:
            low, high = float(min_duration), float(max_duration)
    except (TypeError, ValueError):
        raise HTTPException(400, "Jumlah klip dan durasi harus berupa angka.")

    if not (1 <= count <= MAX_CLIPS):
        raise HTTPException(400, f"Jumlah klip harus antara 1 dan {MAX_CLIPS}.")
    if not (MIN_CLIP_SECONDS <= low <= high <= MAX_CLIP_SECONDS):
        raise HTTPException(
            400,
            f"Durasi klip harus antara {MIN_CLIP_SECONDS} dan {MAX_CLIP_SECONDS} detik "
            "(minimum tidak boleh lebih besar dari maksimum).",
        )
    return {"clip_count": count, "min_duration": low, "max_duration": high}


def _whisper_languages():
    try:
        from whisper.tokenizer import LANGUAGES
        return LANGUAGES
    except Exception:
        return None


def resolve_language(code):
    """None = deteksi otomatis; selain itu kode bahasa Whisper yang valid (mis. 'id', 'en')."""
    code = (code or "").strip().lower()
    if code in ("", "auto"):
        return None
    languages = _whisper_languages()
    if languages is not None:
        if code not in languages:
            raise HTTPException(400, f"Kode bahasa '{code}' tidak dikenal.")
    elif not re.fullmatch(r"[a-z]{2,3}", code):
        raise HTTPException(400, f"Kode bahasa '{code}' tidak valid.")
    return code


def language_name(code):
    languages = _whisper_languages() or {}
    return str(languages.get(code, code or "")).title() if code else ""


def _load_audio(video):
    """Audio 16 kHz mono, atau None jika video tidak punya audio / tidak bisa didekode."""
    try:
        return whisper_lib().load_audio(str(video))
    except Exception as exc:
        print(f"[audio] tidak bisa memuat audio: {type(exc).__name__}")
        return None


def _enrich_energy(audio, segments):
    """Isi `nrg`/`nrg_peak` tiap segmen dari energi RMS audio (0–1).

    Nilai dinormalisasi min–max seluruh video, jadi 0 = bagian paling pelan dan
    1 = paling keras DI VIDEO ITU (bukan skala absolut). RMS ikut terpengaruh jarak
    mic, musik, dan kompresi — ini hanya sinyal pendukung, bukan skor utama.
    Tidak butuh librosa/scipy; numpy sudah dipakai Whisper.
    """
    import numpy as np

    if audio is None or not segments:
        return segments

    sample_rate = 16000
    samples = np.asarray(audio, dtype="float32")
    if samples.size == 0:
        return segments

    means, peaks = [], []
    for seg in segments:
        try:
            start = max(0, int(float(seg["start"]) * sample_rate))
            end = min(samples.size, int(float(seg["end"]) * sample_rate))
        except (KeyError, TypeError, ValueError):
            means.append(None)
            peaks.append(None)
            continue
        if end - start < sample_rate // 5:  # segmen < 0,2 detik: tidak bermakna
            means.append(None)
            peaks.append(None)
            continue
        chunk = samples[start:end]
        means.append(float(np.sqrt(np.mean(np.square(chunk)))))
        peaks.append(float(np.max(np.abs(chunk))))

    def normalize(values):
        present = [value for value in values if value is not None]
        if not present:
            return {}
        low, high = min(present), max(present)
        span = high - low
        if span <= 1e-9:
            return {index: 0.5 for index, value in enumerate(values) if value is not None}
        return {
            index: round((value - low) / span, 3)
            for index, value in enumerate(values)
            if value is not None
        }

    normalized_mean = normalize(means)
    normalized_peak = normalize(peaks)
    for index, seg in enumerate(segments):
        if index in normalized_mean:
            seg["nrg"] = normalized_mean[index]
        if index in normalized_peak:
            seg["nrg_peak"] = normalized_peak[index]
    return segments


def _log_mel(model, chunk):
    lib = whisper_lib()
    audio = lib.pad_or_trim(chunk)
    n_mels = getattr(getattr(model, "dims", None), "n_mels", None)
    if n_mels:
        try:
            mel = lib.log_mel_spectrogram(audio, n_mels)
        except TypeError:  # versi Whisper yang tidak menerima parameter n_mels
            mel = lib.log_mel_spectrogram(audio)
    else:  # Whisper lama: dims tidak punya n_mels (selalu 80)
        mel = lib.log_mel_spectrogram(audio)
    return mel.to(model.device)


def detect_language(model, audio, max_windows=5, window_seconds=30):
    """Deteksi bahasa dengan voting dari beberapa titik video.

    Whisper bawaan hanya mendengar 30 detik PERTAMA, sehingga intro musik atau bahasa
    lain bisa menyesatkan. Di sini beberapa jendela tersebar dari awal sampai akhir
    diperiksa, jendela sunyi dilewati, dan probabilitas bahasa dijumlahkan.
    Mengembalikan (kode | None, keyakinan 0..1, rincian per jendela).
    """
    import numpy as np

    sample_rate = 16000
    total = len(audio) / sample_rate
    if total <= 0:
        return None, 0.0, []
    if total <= window_seconds * 1.5:
        starts = [0.0]
    else:
        n = min(max_windows, max(2, int(total // 45)))
        span = total - window_seconds
        starts = [span * k / (n - 1) for k in range(n)]

    votes = {}
    detail = []
    for start in starts:
        chunk = audio[int(start * sample_rate): int((start + window_seconds) * sample_rate)]
        if len(chunk) < sample_rate * 3:
            continue
        if float(np.sqrt(np.mean(np.square(chunk)))) < SILENCE_RMS:
            continue
        _, probs = model.detect_language(_log_mel(model, chunk))
        for lang, p in probs.items():
            votes[lang] = votes.get(lang, 0.0) + float(p)
        top = max(probs, key=probs.get)
        detail.append({"start": round(start, 1), "language": top, "confidence": round(float(probs[top]), 3)})

    if not votes:
        return None, 0.0, detail
    mass = sum(votes.values())
    best = max(votes, key=votes.get)
    return best, (votes[best] / mass if mass else 0.0), detail


def transcribe_video(video, language_opt=None):
    """Transkripsi dengan bahasa manual atau hasil voting. Video tanpa suara -> segmen kosong."""
    result = {"segments": [], "language": None, "language_source": "none",
              "language_confidence": 0.0, "language_votes": []}
    audio = _load_audio(video)
    if audio is None or len(audio) < 16000:
        return result

    import numpy as np
    if float(np.sqrt(np.mean(np.square(audio)))) < NO_AUDIO_RMS:
        return result  # audio ada tetapi praktis sunyi -> pakai analisis visual

    settings = transcription.load_settings()
    if settings["mode"] == "api":
        return _transcribe_api(video, settings, language_opt, result, audio)

    model = get_whisper()
    lang, confidence, votes, source = language_opt, 1.0, [], "manual"
    if not language_opt:
        try:
            lang, confidence, votes = detect_language(model, audio)
        except Exception as exc:
            print(f"[bahasa] deteksi gagal, memakai deteksi bawaan Whisper: {type(exc).__name__}: {exc}")
            lang, confidence, votes = None, 0.0, []
        source = "auto" if lang else "whisper"

    transcript = model.transcribe(audio, language=lang, fp16=False, verbose=False)
    result["segments"] = _enrich_energy(audio, transcript["segments"])
    result["language"] = transcript.get("language") or lang
    result["language_source"] = source
    result["language_confidence"] = round(float(confidence), 3)
    result["language_votes"] = votes
    return result


def _language_code(name):
    """Groq mengembalikan nama bahasa ("indonesian"); ubah ke kode Whisper ("id")."""
    text = str(name or "").strip().lower()
    if not text:
        return None
    languages = _whisper_languages() or {}
    if text in languages:
        return text
    for code, label in languages.items():
        if str(label).lower() == text:
            return code
    return None


def _transcribe_api(video, settings, language_opt, result, audio=None):
    with tempfile.TemporaryDirectory(prefix="whisper_api_") as tmp:
        flac = Path(tmp) / "audio.flac"
        if not transcription.extract_flac(video, flac):
            return result
        try:
            segments, detected = transcription.groq_transcribe_auto(
                flac, settings["api_key"], settings["model"], language_opt
            )
        except RuntimeError:
            raise

    lang = language_opt or _language_code(detected)
    result["segments"] = _enrich_energy(audio, segments)
    result["language"] = lang
    result["language_source"] = "manual" if language_opt else ("whisper" if lang else "none")
    result["language_confidence"] = 1.0 if language_opt else 0.0
    return result


def _find_source(job_dir):
    """File video sumber sebuah job (source.mp4, atau source.<ekstensi lain> untuk upload)."""
    mp4 = Path(job_dir) / "source.mp4"
    if mp4.is_file():
        return mp4
    for candidate in sorted(Path(job_dir).glob("source.*")):
        if candidate.is_file() and candidate.suffix.lower() not in {".part", ".ytdl", ".tmp"}:
            return candidate
    return None


def _ffprobe_bin():
    env = os.environ.get("MENOCLIPPER_FFPROBE")
    if env and Path(env).is_file():
        return env
    sibling = Path.home() / "bin" / "ffmpeg-ass" / "ffprobe"
    if sibling.exists():
        return str(sibling)
    return shutil.which("ffprobe")


def probe_video(path):
    """Periksa ISI file (bukan nama/content-type): harus punya stream video yang valid."""
    ffprobe = _ffprobe_bin()
    if ffprobe:
        try:
            raw = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries",
                 "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError("pemeriksaan file gagal")
        if raw.returncode != 0:
            raise ValueError("file rusak atau bukan video")
        try:
            data = json.loads(raw.stdout or "{}")
        except ValueError:
            raise ValueError("file rusak atau bukan video")
        streams = data.get("streams") or []
        video = next((s for s in streams if s.get("codec_type") == "video"
                      and int(s.get("width") or 0) > 0 and int(s.get("height") or 0) > 0), None)
        if video is None:
            raise ValueError("tidak ada stream video")
        try:
            duration = float((data.get("format") or {}).get("duration") or 0)
        except (TypeError, ValueError):
            duration = 0.0
        if not (duration > 0):
            raise ValueError("durasi video tidak terbaca")
        return {"duration": duration, "width": int(video["width"]), "height": int(video["height"]),
                "has_audio": any(s.get("codec_type") == "audio" for s in streams)}

    # Cadangan bila ffprobe tidak ada: OpenCV
    cap = cv2.VideoCapture(str(path))
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    if width <= 0 or height <= 0:
        raise ValueError("file rusak atau bukan video")
    duration = frames / fps if fps > 0 and frames > 0 else 0.0
    if not (duration > 0):
        raise ValueError("durasi video tidak terbaca")
    return {"duration": duration, "width": width, "height": height, "has_audio": None}


def receive_upload(upload, job_dir):
    """Simpan upload ke job_dir secara bertahap (tidak seluruhnya di memori) lalu validasi."""
    raw_name = (getattr(upload, "filename", "") or "").strip()
    if not raw_name:
        raise HTTPException(400, "Nama file tidak ada.")
    if len(raw_name) > 255 or any(ord(ch) < 32 for ch in raw_name):
        raise HTTPException(400, "Nama file tidak valid.")

    # Jangan percaya path dari klien: ambil nama dasarnya saja.
    base_name = Path(raw_name.replace("\\", "/")).name
    extension = Path(base_name).suffix.lower()
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            415,
            f"Format {extension or '(tanpa ekstensi)'} tidak didukung. "
            f"Gunakan: {', '.join(ALLOWED_UPLOAD_EXTENSIONS)}.",
        )

    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    part_path = Path(job_dir) / "source.part"
    final_path = Path(job_dir) / f"source{extension}"
    size = 0
    try:
        with open(part_path, "wb") as out:
            while True:
                chunk = upload.file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                size += len(chunk)
                if max_bytes and size > max_bytes:
                    raise HTTPException(413, f"File melebihi batas {MAX_UPLOAD_MB} MB.")
                out.write(chunk)
    except HTTPException:
        part_path.unlink(missing_ok=True)
        raise
    except OSError:
        part_path.unlink(missing_ok=True)
        raise HTTPException(500, "Gagal menyimpan file upload (disk penuh atau tidak bisa ditulis).")

    if size == 0:
        part_path.unlink(missing_ok=True)
        raise HTTPException(400, "File kosong (0 byte).")

    part_path.replace(final_path)
    try:
        probe = probe_video(final_path)
    except ValueError as exc:
        final_path.unlink(missing_ok=True)
        raise HTTPException(422, f"File tidak bisa dibaca sebagai video ({exc}). Mungkin rusak atau bukan video.")

    title = (Path(base_name).stem.strip() or "Video lokal")[:120]
    return final_path, {"title": title, "duration": probe["duration"], "channel": ""}, base_name



def download_video(url: str, job_dir: Path):
    out = str(job_dir / "source.%(ext)s")

    opts = {
        "outtmpl": out,
        "format": "bv*+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "retries": 3,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/154.0.0.0 Safari/537.36",
        },
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

        candidates = list(job_dir.glob("source.*"))
        candidates = [
            p for p in candidates
            if p.suffix.lower() not in {".part", ".ytdl"}
        ]

        if not candidates:
            raise RuntimeError("Downloaded file not found")

        path = next(
            (p for p in candidates if p.suffix.lower() == ".mp4"),
            candidates[0],
        )

        return path, info

def score_segment(text: str) -> float:
    t = text.lower()
    score = 0.0
    hooks = [
        "tapi", "ternyata", "rahasia", "kenapa", "cara", "jangan",
        "kesalahan", "paling", "pertama", "penting", "masalah",
        "you", "but", "why", "how", "secret", "mistake", "important"
    ]
    score += sum(1 for x in hooks if x in t) * 7
    score += min(len(text.split()) / 10, 8)
    if "?" in text:
        score += 6
    if "!" in text:
        score += 4
    return min(100, round(score, 1))

def _phrase_hits(lower, phrases):
    """Jumlah frasa BERBEDA yang muncul. Cocok utuh kata (hindari salah substring),
    dan setiap frasa dihitung sekali agar pengulangan tidak menaikkan skor."""
    import re

    hits = 0
    for phrase in phrases:
        phrase = (phrase or "").strip()
        if not phrase:
            continue
        pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
        if re.search(pattern, lower):
            hits += 1
    return hits


def _viral_signal_score(text, phrases, word_count, per_100=3.5):
    """Skor sinyal 0-100 dari kepadatan frasa berbeda per 100 kata.

    Kepadatan (bukan hitungan mentah) membuat klip panjang yang bertele-tele tidak
    otomatis jenuh, sehingga sinyal benar-benar membedakan kandidat.
    """
    hits = _phrase_hits(text, phrases)
    if hits == 0 or word_count <= 0:
        return 0.0
    density = hits / max(1.0, word_count / 100.0) / max(0.5, float(per_100))
    return round(min(1.0, density) * 100.0, 1)


_FILLER_WORDS = {
    "iya", "ya", "yah", "gitu", "kayak", "kan", "sih", "nih", "dong",
    "bang", "mas", "mbak", "eh", "hmm", "apa", "itu", "ini", "jadi", "tapi",
    "terus", "nah", "kok", "mah", "deh", "lah", "oke", "okay", "emang",
    "gimana", "nggak", "gak", "ga", "ngga", "tidak", "yaudah", "yaudahlah",
}


def _text_quality(text, words):
    """Faktor 0,5-1,0 dari keragaman kata dan kepadatan kata pengisi.

    Transkrip yang didominasi pengulangan/pengisi ("iya iya iya", "mie nya mie nya")
    turun peringkat meski berdurasi panjang.
    """
    if not words:
        return 0.5
    unique_ratio = len(set(words)) / len(words)
    variety = min(1.0, unique_ratio / 0.62)
    filler_ratio = sum(1 for w in words if w in _FILLER_WORDS) / len(words)
    filler_factor = max(0.55, 1.0 - max(0.0, filler_ratio - 0.22) * 1.4)
    return round(max(0.5, min(1.0, 0.5 + 0.5 * variety * filler_factor)), 3)


def _score_viral_candidate(text):
    import re

    words = re.findall(r"\b[\w'-]+\b", text.lower())
    word_count = len(words)
    lower = text.lower()
    stripped = text.strip()

    # A: Pattern interrupt / hook. Sinyal di seperempat awal klip dan tanda tanya/seru
    # menambah bobot karena uji tiga detik bergantung pada pembukaan.
    a = _viral_signal_score(lower, [
        "ternyata", "tapi", "justru", "bayangkan", "faktanya",
        "jangan", "tidak pernah", "gak pernah", "nggak pernah",
        "rahasia", "mengejutkan", "masalahnya", "the truth",
        "what if", "never", "secret", "nobody", "most people",
        "the problem", "here is why", "here's why"
    ], word_count, per_100=3.0)
    head = lower[: max(1, len(lower) // 4)]
    if _phrase_hits(head, ["ternyata", "tapi", "justru", "jangan", "rahasia", "masalahnya"]):
        a = min(100.0, a + 15.0)
    a = min(100.0, a + min(12.0, text.count("?") * 4 + text.count("!") * 3))

    # B: Emotional spike. Teks hanya proksi; energi audio tidak diukur di sini.
    b = _viral_signal_score(lower, [
        "marah", "takut", "sedih", "menangis", "tertawa", "gila",
        "kaget", "benci", "cinta", "trauma", "bangga", "bahagia",
        "shocked", "angry", "cry", "laugh", "love", "fear",
        "unbelievable", "insane", "furious", "amazing"
    ], word_count, per_100=3.5)

    # C: Knowledge / useful insight
    c = _viral_signal_score(lower, [
        "karena", "sebab", "caranya", "langkah", "prinsip",
        "artinya", "contohnya", "pelajaran", "data", "riset",
        "faktanya", "berarti", "kuncinya", "how to", "because",
        "the reason", "for example", "the key", "research",
        "learned", "the lesson", "here is how", "here's how"
    ], word_count, per_100=3.5)

    # D: Tension, conflict, curiosity, unresolved question
    d = _viral_signal_score(lower, [
        "kenapa", "mengapa", "bagaimana kalau", "ternyata",
        "konflik", "masalah", "risikonya", "akibatnya",
        "rahasianya", "tunggu", "sampai akhirnya", "what happened",
        "why", "how could", "what if", "until", "but then",
        "the catch", "the risk", "the consequence"
    ], word_count, per_100=3.5)
    d = min(100.0, d + min(12.0, text.count("?") * 4))

    # E: A self-contained explanation / story arc proxy
    has_setup = any(p in lower for p in [
        "dulu", "awalnya", "suatu hari", "waktu itu", "ketika",
        "awal cerita", "at first", "one day", "when i", "when we",
        "in the beginning"
    ])
    has_turn = any(p in lower for p in [
        "tapi", "namun", "ternyata", "akhirnya", "sehingga",
        "hasilnya", "because", "but then", "however", "eventually",
        "as a result", "that is why", "that's why"
    ])
    has_payoff = any(p in lower for p in [
        "jadi", "kesimpulannya", "intinya", "akhirnya", "pelajaran",
        "makanya", "therefore", "in the end", "the lesson",
        "what i learned", "so now"
    ])
    e = 15.0 + 20.0 * has_setup + 25.0 * has_turn + 25.0 * has_payoff
    if re.search(r"[.!?…]\s*$", stripped):
        e += 10.0  # berakhir pada batas kalimat, bukan terpotong
    e = min(100.0, e)

    # F: Relatable everyday pain / joy
    f = _viral_signal_score(lower, [
        "pernah gak", "pernah nggak", "kalian pernah", "kita semua",
        "gue juga", "aku juga", "capek", "gagal", "ditolak",
        "sendirian", "keluarga", "teman", "kerja", "uang",
        "everyone", "we all", "have you ever", "i also",
        "we've all", "rejected", "lonely", "family", "money",
        "work", "burned out"
    ], word_count, per_100=3.5)

    # G: Quotable / memorable phrasing proxy. Dihitung dari kalimat tunggal pendek
    # yang berdiri sendiri, bukan dari panjang total klip.
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", stripped) if s.strip()]
    cues = [
        "ingat", "jangan pernah", "kuncinya", "hidup itu",
        "masalahnya bukan", "yang penting", "you have to",
        "never forget", "the truth is", "the point is",
        "life is", "remember this",
    ]
    g = 10.0
    for sentence in sentences:
        sentence_words = len(re.findall(r"\b[\w'-]+\b", sentence.lower()))
        if not 3 <= sentence_words <= 16:
            continue
        cue = any(p in sentence.lower() for p in cues)
        candidate_g = 40.0 + (35.0 if cue else 0.0) + max(0.0, 15.0 - abs(sentence_words - 9) * 1.5)
        g = max(g, candidate_g)
    g = min(100.0, g)

    breakdown = {
        "A": round(a, 1),
        "B": round(b, 1),
        "C": round(c, 1),
        "D": round(d, 1),
        "E": round(e, 1),
        "F": round(f, 1),
        "G": round(g, 1),
    }
    weights = {
        "A": 0.25, "B": 0.18, "C": 0.15, "D": 0.14,
        "E": 0.12, "F": 0.08, "G": 0.08,
    }
    score = sum(breakdown[k] * weights[k] for k in weights)
    score *= _text_quality(text, words)
    # Formula menyarankan sedikitnya dua sinyal, utamakan A + sinyal lain:
    # beri dorongan kecil untuk keragaman sinyal yang kuat.
    strong_signals = sum(1 for value in breakdown.values() if value >= 40)
    score *= 0.94 + 0.06 * min(1.0, strong_signals / 3.0)

    labels = {
        "A": "Hook / pattern interrupt",
        "B": "Emotional language",
        "C": "Insight / useful information",
        "D": "Tension / curiosity",
        "E": "Story structure",
        "F": "Relatable experience",
        "G": "Quotable phrasing",
    }
    strongest = sorted(
        breakdown, key=lambda k: breakdown[k], reverse=True
    )[:3]
    why = [labels[k] for k in strongest if breakdown[k] >= 45]
    if not why:
        why = ["Kandidat dengan sinyal heuristik paling kuat relatif terhadap kandidat lain"]

    return round(max(0, min(100, score))), breakdown, why


def _word_count(text):
    """Jumlah kata; teks CJK (tanpa spasi antar kata) dihitung dari jumlah karakternya."""
    words = len(text.split())
    cjk = sum(
        1 for ch in text
        if "\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af"
    )
    return words + cjk // 2


# ---------------------------------------------------------------------------
# Skor kelengkapan kalimat (closure).
# Tujuannya hanya satu: menolak akhir klip yang menggantung di tengah pikiran.
# ---------------------------------------------------------------------------
_CLOSURE_HANGING = r"^(ada|punya|jadi|bikin|buat|sama|terus|kayak|seperti|merupakan|adalah|yaitu|yakni|bahwa|agar|supaya)$"
_CLOSURE_PREPOSITION = (
    r"^(di|ke|dari|pada|untuk|oleh|bagi|atas|bawah|dalam|luar|antara|sejak|hingga"
    r"|sampai|tentang|mengenai)$"
)
_CLOSURE_CONJUNCTION = (
    r"^(dan|atau|tapi|tetapi|namun|sedangkan|melainkan|bahwa|karena|sebab|sehingga"
    r"|supaya|agar|jika|kalau|bila|apabila|meski|walaupun|meskipun|ketika|saat"
    r"|setelah|sebelum|selama|sejak|hingga|sampai|kecuali|selain|padahal|walau"
    r"|maupun|yang|begitu|lalu|kemudian|lantas|so|and|but|or|because|when|while"
    r"|although|though|if|that|which|after|before|since|until|unless|however"
    r"|therefore|moreover|furthermore)$"
)
_CLOSURE_MODAL = (
    r"^(harus|mesti|perlu|wajib|boleh|bisa|dapat|mampu|sanggup|mau|ingin|hendak"
    r"|sempat|suka|sering|biasa|pernah|belum|tidak|tak|sudah|telah|sedang|lagi"
    r"|masih|akan|bakal|mulai|coba|harap|tolong|mohon|silakan|must|should|would"
    r"|could|might|shall|will|need)$"
)
_CLOSURE_DETERMINER = (
    r"^(ini|itu|tersebut|tadi|si|sang|para|kaum|semua|setiap|masing|tiap|beberapa"
    r"|banyak|sedikit|the|a|an|this|that|these|those|each|every|some|any)$"
)
_CLOSURE_FINISHER = (
    r"^(loh|dong|doang|sih|nih|deh|kok|nah|yah|tuh|dah|lah|wah|gitu|gini|begitu"
    r"|begini|aja|saja|dulu|banget|sekali|pula|juga|memang)$"
)
_CLOSURE_SUMMARY = (
    r"^(intinya|pokoknya|akhirnya|kesimpulannya|pendeknya|singkatnya|basically"
    r"|ultimately|finally|overall)$"
)
# Kata pertama yang menandakan klip mulai di tengah pikiran (Tier 2 langkah 5).
_CLIP_OPENERS = {
    "karena", "tapi", "tetapi", "dan", "yang", "jadi", "terus", "kalau", "lalu",
    "kemudian", "so", "and", "but", "because", "which", "that",
}
# Pola payoff/klimaks untuk look-ahead (Tier 2 langkah 6).
_PAYOFF_PATTERNS = (
    r"\b(ternyata|akhirnya|itulah|makanya|intinya|simpelnya|singkatnya|dasarnya)\b",
    r"\b(karena itulah|dan itulah|oleh karena itu|dengan demikian)\b",
    r"\b(ini dia|inilah|beginilah)\b",
    r"\b(wow|gila|luar biasa|menakjubkan|fantastis)\b",
    r"\b(turns out|actually|finally|that's why|because of this|plot twist)\b",
    r"[!！]",
    r"\b\d{2,}%",
    r"\b\d+(?:[.,]\d+)?\s*(juta|miliar|ribu|billion|million|trillion)\b",
)


def _closure_score(text):
    """Seberapa selesai sebuah potongan ucapan.

    >= 5  : layak jadi akhir klip (kalimat terasa tuntas).
    0-4   : ambigu, sebaiknya cari akhir lain.
    < 0   : jelas menggantung (preposisi/konjungsi/modal/verba transitif di akhir).
    """
    text = (text or "").strip()
    if not text:
        return 0
    words = text.lower().split()
    if not words:
        return 0

    # Lapis 1 — tanda baca: sinyal paling kuat dan universal.
    score = 0
    if text.endswith((".", "。")):
        score += 10
    elif text.endswith(("!", "！", "?", "？")):
        score += 9
    elif text.endswith((":", "：")):
        score -= 8
    elif text.endswith((",", "，")):
        score += 2
    elif re.search(r"[.!?。！？]\s+\S", text):
        score -= 5
    if score >= 9:
        return score

    last = words[-1].strip(".,!?:;，。！？")
    if not last:
        return score

    # Lapis 2 — morfologi kata terakhir.
    nominalizer = last.endswith(("nya", "lah", "kah", "tah"))
    if (
        not nominalizer
        and len(last) > 5
        and re.search(r"(kan|i)$", last)
        and re.match(r"^(me|mem|men|meng|meny|ber|di|ter|ke)", last)
    ):
        score -= 12
    if re.match(_CLOSURE_HANGING, last):
        score -= 15
    elif len(last) <= 5 and re.match(_CLOSURE_PREPOSITION, last):
        score -= 15
    if re.match(_CLOSURE_CONJUNCTION, last):
        score -= 15
    if re.match(_CLOSURE_MODAL, last):
        score -= 14
    if re.match(_CLOSURE_DETERMINER, last):
        if last in ("ini", "itu", "tersebut"):
            previous = words[-2].strip(".,!?:;") if len(words) >= 2 else ""
            if re.match(r"^(di|ke|dari|pada|untuk|oleh|bagi|yang|dan|atau|tapi)", previous):
                score -= 8
            else:
                score += 1
        else:
            score -= 12

    # Lapis 3 — pola 2-3 kata terakhir sebagai satu unit.
    if len(words) >= 2:
        last_2 = [w.strip(".,!?:;") for w in words[-2:]]
        if re.match(_CLOSURE_MODAL, last_2[0]):
            score -= 10
        if re.match(_CLOSURE_PREPOSITION, last_2[0]):
            score -= 10
        if re.match(r"^(apa|siapa|kapan|dimana|mengapa|kenapa|bagaimana|gimana|berapa)$", last_2[0]):
            score -= 6
    if len(words) >= 3 and re.match(_CLOSURE_MODAL, words[-3].strip(".,!?:;")):
        score -= 5

    # Lapis 4 — penanda penutup (positif).
    if re.match(_CLOSURE_FINISHER, last):
        score += 4
    if re.match(_CLOSURE_SUMMARY, last):
        score += 5
    if (
        re.search(r"\b(pertama|kedua|yang pertama|yang kedua|poin\s+\d)\b", text.lower())
        and not text.endswith((".", "!", "?"))
    ):
        score -= 8

    # Lapis 5 — fragmen dan angka yang belum tuntas.
    if len(words) < 3 and score <= 2:
        score -= 3
    if len(words) > 8 and score == 0:
        score -= 1
    if re.match(r"^\d+([.,]\d+)?$", last) and score <= 2:
        score -= 8
    return score


def _is_boundary(segs, j):
    """Akhir segmen j layak jadi akhir klip bila kalimatnya benar-benar selesai.

    Menggantikan cek tanda baca/jeda lama: tanda baca hanya salah satu sinyal, dan
    klip yang berakhir "…anak-anak Indonesia juga" tetap lolos pada versi lama.
    Pemanggil (`_clip_windows`) tetap punya fallback ke perilaku lama bila tidak ada
    satu pun akhir yang lolos, jadi hasil tidak pernah kosong.
    """
    return _closure_score(segs[j].get("text", "")) >= 5


def _starts_mid_thought(text):
    """True bila kata pertama klip adalah penyambung yang menggantung."""
    words = (text or "").strip().lower().split()
    if not words:
        return False
    first = words[0].strip(".,!?:;\"'“”‘’()[]")
    return first in _CLIP_OPENERS


def _shift_start_back(segs, i, j, max_d):
    """Geser awal klip ke belakang (maks. 3 segmen) bila ia mulai di tengah pikiran."""
    shifted = 0
    while (
        i > 0
        and shifted < 3
        and _starts_mid_thought(segs[i].get("text", ""))
        and segs[j]["end"] - segs[i - 1]["start"] <= max_d
        and segs[i]["start"] - segs[i - 1]["end"] <= 1.5
    ):
        i -= 1
        shifted += 1
    return i


def _extend_to_payoff(segs, i, j, max_d):
    """Perpanjang akhir klip bila payoff kuat muncul tak lama setelah batas.

    Memotong tepat sebelum "ternyata/akhirnya/gila/…" membunuh klip. Perpanjangan
    hanya dilakukan bila (a) sinyalnya cukup kuat, (b) mendarat di akhir kalimat
    yang tuntas, dan (c) durasi masih ≤ max_d. Selain itu batas lama dipertahankan.
    """
    start = segs[i]["start"]
    limit = segs[j]["end"] + 22.0
    payoff_score = 0
    payoff_index = j
    for k in range(j + 1, len(segs)):
        if segs[k]["start"] > limit:
            break
        text = segs[k].get("text", "")
        hits = sum(1 for pattern in _PAYOFF_PATTERNS if re.search(pattern, text, re.IGNORECASE))
        if hits:
            payoff_score += 3 * hits
            payoff_index = k
        elif payoff_score and len(text.split()) <= 5:
            # Kalimat pendek tepat setelah build-up biasanya punchline.
            payoff_score += 2
            payoff_index = k
        if payoff_index > j and segs[payoff_index]["end"] - start > max_d:
            return j

    if payoff_score < 6 or payoff_index <= j:
        return j

    for m in range(payoff_index, len(segs)):
        if segs[m]["end"] - start > max_d:
            return j
        if segs[m]["start"] > segs[payoff_index]["end"] + 6.0:
            return j
        if _is_boundary(segs, m):
            return m
    return j


def _legacy_boundary(segs, j):
    """Batas versi lama (tanda baca/jeda) — hanya dipakai sebagai fallback."""
    text = str(segs[j].get("text", "")).rstrip()
    if text and text[-1] in ".!?…。！？":
        return True
    if j + 1 >= len(segs):
        return True
    return segs[j + 1]["start"] - segs[j]["end"] >= 0.6


def _windows_for(segs, min_d, max_d, step, strict):
    """Kumpulkan jendela; `strict` hanya menerima akhir yang kalimatnya selesai."""
    mid = (min_d + max_d) / 2.0
    windows = []
    last_start = None
    for i, seg in enumerate(segs):
        if last_start is not None and seg["start"] - last_start < step:
            continue
        valid = []
        for j in range(i, len(segs)):
            duration = segs[j]["end"] - seg["start"]
            if duration > max_d:
                break
            if duration >= min_d:
                ok = _is_boundary(segs, j) if strict else _legacy_boundary(segs, j)
                valid.append((j, duration, ok))
        pool = [v for v in valid if v[2]]
        if not pool:
            continue
        j, _, _ = min(pool, key=lambda v: (abs(v[1] - mid), v[1]))
        windows.append((i, j))
        last_start = seg["start"]
    return windows


def _clip_windows(segs, min_d, max_d, step=5.0):
    """Jendela (indeks awal, indeks akhir) yang durasinya DI DALAM [min_d, max_d].

    Awal dan akhir klip mengikuti batas segmen transkrip (tidak memotong di tengah
    kalimat). Dari beberapa akhir yang valid dipilih yang paling dekat dengan titik
    tengah rentang, dengan preferensi akhir yang kalimatnya benar-benar selesai
    (`_closure_score >= 5`). Bila sama sekali tidak ada akhir yang selesai (mis.
    transkrip tanpa tanda baca), perilaku lama (tanda baca/jeda) dipakai lagi supaya
    daftar tidak pernah kosong.
    """
    return (
        _windows_for(segs, min_d, max_d, step, strict=True)
        or _windows_for(segs, min_d, max_d, step, strict=False)
    )


def _iou(a, b):
    intersection = max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
    union = max(a["end"], b["end"]) - min(a["start"], b["start"])
    return intersection / union if union > 0 else 0.0


def _rank_order(candidate):
    """Urutan seleksi: hasil juri lintas batch didahulukan, sisanya menurut skor.

    `judge_rank` hanya diisi bila rerank AI berhasil. Tanpa itu fungsi ini identik
    dengan pengurutan skor lama, jadi perilaku fallback tidak berubah.
    """
    rank = candidate.get("judge_rank")
    try:
        score = -float(candidate.get("score", 0) or 0)
    except (TypeError, ValueError):
        score = 0.0
    if rank is None:
        return (1, 0.0, score)
    return (0, float(rank), score)


def _select_ranked_clips(candidates, clip_count):
    """Pilih kandidat terbaik setelah penilaian AI, tanpa memaksa klip lemah."""
    if not candidates or clip_count <= 0:
        return [], 0

    ranked = sorted(candidates, key=_rank_order)

    # Jika ada kandidat yang dinilai bisa berdiri sendiri, dahulukan kandidat itu.
    self_contained = [
        c for c in ranked
        if c.get("standalone_clarity") is not None
        and float(c.get("standalone_clarity", 0)) > 0
    ]
    if self_contained:
        ranked = self_contained

    selected = []
    relaxed_count = 0
    for threshold in (MAX_CLIP_OVERLAP, MAX_CLIP_OVERLAP_RELAXED):
        for candidate in ranked:
            if len(selected) >= clip_count:
                break
            if any(candidate is item for item in selected):
                continue
            if all(_iou(candidate, item) <= threshold for item in selected):
                selected.append(candidate)
                if threshold > MAX_CLIP_OVERLAP:
                    relaxed_count += 1
        if len(selected) >= clip_count:
            break

    selected.sort(key=_rank_order)
    for index, clip in enumerate(selected, start=1):
        clip["id"] = f"clip-{index}"
    return selected, relaxed_count


def plan_clips(segments, clip_count=DEFAULT_CLIP_COUNT,
               min_duration=DEFAULT_MIN_SECONDS, max_duration=DEFAULT_MAX_SECONDS):
    """Pilih klip dari transkrip memakai skor viral A-G yang sama (rumus tidak diubah).

    Mengembalikan (klip, info). `info` mencatat jumlah yang diminta vs didapat.
    """
    info = {
        "requested": clip_count, "returned": 0, "min_duration": min_duration,
        "max_duration": max_duration, "relaxed_overlap": 0, "speech_seconds": 0.0,
    }
    if not segments:
        return [], info

    clean_segments = []
    for seg in segments:
        try:
            start = float(seg["start"])
            end = float(seg["end"])
            text = str(seg.get("text", "")).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if end > start and text:
            cleaned = {"start": start, "end": end, "text": text}
            for key in ("nrg", "nrg_peak"):
                try:
                    cleaned[key] = float(seg.get(key))
                except (AttributeError, TypeError, ValueError):
                    pass
            clean_segments.append(cleaned)

    if not clean_segments:
        return [], info

    clean_segments.sort(key=lambda s: s["start"])
    first_start = max(0.0, clean_segments[0]["start"])
    last_end = max(s["end"] for s in clean_segments)
    info["speech_seconds"] = round(max(0.0, last_end - first_start), 1)

    # Batas klip mengikuti batas kalimat, jadi durasi hampir tidak pernah tepat. Rentang
    # yang lebih sempit dari 6 detik diperlebar ke bawah (batas maksimum tidak dilewati).
    effective_min = max(5.0, min(float(min_duration), float(max_duration) - 6.0))
    info["effective_min_duration"] = effective_min

    windows = _clip_windows(clean_segments, effective_min, float(max_duration))
    if not windows and MIN_CLIP_SECONDS <= last_end - first_start <= max_duration:
        # Video lebih pendek dari durasi minimum: pakai seluruh rentang bicara (satu klip).
        windows = [(0, len(clean_segments) - 1)]

    candidates = []
    seen_text = set()
    for i, j in windows:
        # Mulai di tengah pikiran ("Karena…", "ini udah bukan…") diperbaiki tanpa API,
        # lalu akhir yang jatuh tepat sebelum payoff ikut digeser bila aman.
        i = _shift_start_back(clean_segments, i, j, float(max_duration))
        j = _extend_to_payoff(clean_segments, i, j, float(max_duration))
        window = clean_segments[i:j + 1]
        text = " ".join(seg["text"] for seg in window).strip()
        if _word_count(text) < 25:
            continue

        normalized = " ".join(text.lower().split())
        if normalized in seen_text:
            continue
        seen_text.add(normalized)

        score, breakdown, why = _score_viral_candidate(text)
        start, end = window[0]["start"], window[-1]["end"]

        # Konteks ±10 detik (maks. 8 segmen per sisi) supaya AI punya ruang menggeser
        # batas. Dibatasi jumlah segmen agar prompt tidak membengkak.
        context_from = i
        while (
            context_from > 0
            and i - context_from < 8
            and clean_segments[context_from - 1]["start"] >= start - 10.0
        ):
            context_from -= 1
        context_to = j + 1
        while (
            context_to < len(clean_segments)
            and context_to - j <= 8
            and clean_segments[context_to]["end"] <= end + 10.0
        ):
            context_to += 1
        context_segments = []
        for context_index in range(context_from, context_to):
            seg_context = clean_segments[context_index]
            context_item = {
                "start": round(seg_context["start"], 2),
                "end": round(seg_context["end"], 2),
                "text": seg_context["text"],
                "inside_clip": i <= context_index <= j,
            }
            for key in ("nrg", "nrg_peak"):
                if key in seg_context:
                    context_item[key] = seg_context[key]
            context_segments.append(context_item)

        transcript_segments = []
        for seg in window:
            item = {
                "start": round(seg["start"], 2),
                "end": round(seg["end"], 2),
                "text": seg["text"],
            }
            for key in ("nrg", "nrg_peak"):
                if key in seg:
                    item[key] = seg[key]
            transcript_segments.append(item)

        candidates.append({
            "id": f"clip-candidate-{len(candidates) + 1}",
            "start": round(start, 2),
            "end": round(end, 2),
            "score": score,
            "title": text[:90] + ("..." if len(text) > 90 else ""),
            "transcript": text,
            "transcript_segments": transcript_segments,
            "context_segments": context_segments,
            "viral_breakdown": breakdown,
            "why": why,
        })

    candidates.sort(key=lambda c: c["score"], reverse=True)

    # Pass 1: klip harus benar-benar berbeda (IoU <= MAX_CLIP_OVERLAP). Pass 2 hanya
    # jika jumlah belum tercapai: izinkan tumpang tindih sedang dan catat jumlahnya.
    selected = []
    for threshold in (MAX_CLIP_OVERLAP, MAX_CLIP_OVERLAP_RELAXED):
        for candidate in candidates:
            if len(selected) >= clip_count:
                break
            if any(candidate is existing for existing in selected):
                continue
            if all(_iou(candidate, existing) <= threshold for existing in selected):
                selected.append(candidate)
                if threshold > MAX_CLIP_OVERLAP:
                    info["relaxed_overlap"] += 1
        if len(selected) >= clip_count:
            break

    selected.sort(key=lambda c: c["score"], reverse=True)
    for index, clip in enumerate(selected, start=1):
        clip["id"] = f"clip-{index}"
    info["returned"] = len(selected)
    return selected, info


def rank_clips(segments, clip_count=DEFAULT_CLIP_COUNT,
               min_duration=DEFAULT_MIN_SECONDS, max_duration=DEFAULT_MAX_SECONDS):
    """Rank transcript windows using the A-G viral-score heuristic."""
    return plan_clips(segments, clip_count, min_duration, max_duration)[0]


def rank_visual_clips(video: Path, duration: float, clip_count: int = 6,
                      min_duration=None, max_duration=None):
    import cv2
    import numpy as np

    duration = float(duration or 0)

    if duration <= 0:
        return []

    cap = cv2.VideoCapture(str(video))

    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0

    if frame_count <= 0:
        cap.release()
        return []

    actual_duration = frame_count / fps
    duration = min(duration, actual_duration)

    # Sample 1 frame per second
    sample_times = np.arange(0, duration, 1.0)

    frames = []

    for t in sample_times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t * 1000))
        ok, frame = cap.read()

        if not ok:
            continue

        frame = cv2.resize(frame, (160, 90))

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        frames.append({
            "time": float(t),
            "gray": gray,
            "frame": frame
        })

    cap.release()

    if len(frames) < 5:
        return []

    # ---------------------------------------------------------
    # 1. MOTION SCORE
    # ---------------------------------------------------------

    changes = []

    for i in range(1, len(frames)):
        previous = frames[i - 1]["gray"]
        current = frames[i]["gray"]

        diff = cv2.absdiff(previous, current)

        motion = float(np.mean(diff))

        changes.append({
            "time": frames[i]["time"],
            "motion": motion
        })

    motion_values = np.array(
        [x["motion"] for x in changes],
        dtype=np.float32
    )

    # ---------------------------------------------------------
    # 2. NORMALIZE MOTION
    # ---------------------------------------------------------

    motion_low = float(np.percentile(motion_values, 10))
    motion_high = float(np.percentile(motion_values, 90))

    if motion_high <= motion_low:
        motion_scores = np.zeros_like(motion_values)
    else:
        motion_scores = np.clip(
            (motion_values - motion_low)
            / (motion_high - motion_low),
            0,
            1
        )

    for i, item in enumerate(changes):
        item["motion_score"] = float(
            motion_scores[i] * 100
        )

    # ---------------------------------------------------------
    # 3. SCENE CHANGE SCORE
    # ---------------------------------------------------------

    scene_changes = []

    for i in range(1, len(frames)):
        a = frames[i - 1]["gray"]
        b = frames[i]["gray"]

        diff = cv2.absdiff(a, b)

        scene_score = float(
            np.mean(diff)
        )

        scene_changes.append({
            "time": frames[i]["time"],
            "scene": scene_score
        })

    scene_values = np.array(
        [x["scene"] for x in scene_changes],
        dtype=np.float32
    )

    scene_low = float(np.percentile(scene_values, 10))
    scene_high = float(np.percentile(scene_values, 90))

    if scene_high <= scene_low:
        scene_scores = np.zeros_like(scene_values)
    else:
        scene_scores = np.clip(
            (scene_values - scene_low)
            / (scene_high - scene_low),
            0,
            1
        )

    for i, item in enumerate(scene_changes):
        item["scene_score"] = float(
            scene_scores[i] * 100
        )

    # ---------------------------------------------------------
    # 4. COMBINE VISUAL SIGNALS
    # ---------------------------------------------------------

    combined = []

    for i in range(len(changes)):

        motion_score = changes[i]["motion_score"]
        scene_score = scene_changes[i]["scene_score"]

        # Motion is more important than sudden scene changes.
        score = (
            motion_score * 0.70
            + scene_score * 0.30
        )

        combined.append({
            "time": changes[i]["time"],
            "motion": motion_score,
            "scene": scene_score,
            "score": score
        })

    # ---------------------------------------------------------
    # 5. SMOOTH SCORE
    # ---------------------------------------------------------

    raw_scores = np.array(
        [x["score"] for x in combined],
        dtype=np.float32
    )

    if len(raw_scores) >= 5:
        smoothed = np.convolve(
            raw_scores,
            np.ones(5) / 5,
            mode="same"
        )
    else:
        smoothed = raw_scores

    for i, item in enumerate(combined):
        item["score"] = float(smoothed[i])

    # ---------------------------------------------------------
    # 6. FIND LOCAL PEAKS
    # ---------------------------------------------------------

    peaks = []

    for i in range(2, len(combined) - 2):

        current = combined[i]["score"]

        left = combined[i - 1]["score"]
        right = combined[i + 1]["score"]

        if current >= left and current >= right:
            peaks.append(combined[i])

    if not peaks:
        peaks = combined

    peaks.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    # ---------------------------------------------------------
    # 7. CREATE SHORTER CLIPS
    # ---------------------------------------------------------

    if min_duration and max_duration:
        clip_length = min(
            duration,
            max(float(MIN_CLIP_SECONDS), (float(min_duration) + float(max_duration)) / 2.0),
        )
    else:
        clip_length = min(
            30.0,
            max(15.0, duration)
        )

    candidates = []

    for peak in peaks:

        center = peak["time"]

        start = max(
            0.0,
            center - clip_length / 2
        )

        end = min(
            duration,
            start + clip_length
        )

        start = max(
            0.0,
            end - clip_length
        )

        # -----------------------------------------------------
        # Reject clips that overlap too much
        # -----------------------------------------------------

        overlap = False

        for existing in candidates:

            overlap_start = max(
                start,
                existing["start"]
            )

            overlap_end = min(
                end,
                existing["end"]
            )

            if overlap_end > overlap_start:

                overlap_ratio = (
                    overlap_end - overlap_start
                ) / min(
                    end - start,
                    existing["end"] - existing["start"]
                )

                if overlap_ratio > 0.25:
                    overlap = True
                    break

        if overlap:
            continue

        candidates.append({
            "id": f"visual-{len(candidates) + 1}",
            "start": round(start, 2),
            "end": round(end, 2),
            "score": round(peak["score"], 1),
            "title": "Visual highlight",
            "transcript": "",
            "type": "visual",
            "motion_score": round(
                peak["motion"],
                1
            ),
            "scene_score": round(
                peak["scene"],
                1
            )
        })

        if len(candidates) >= clip_count:
            break

    return candidates

@app.get("/api/projects")
def list_projects():
    projects = {}

    def add(entry, updated_at):
        previous = projects.get(entry["job_id"])
        if previous is None or updated_at >= previous["updatedAt"]:
            projects[entry["job_id"]] = entry

    for analysis_file in VIDEOS.glob("*/analysis.json"):
        try:
            data = json.loads(analysis_file.read_text())
            job_id = data.get("job_id") or analysis_file.parent.name
            updated_at = analysis_file.stat().st_mtime

            add({
                "job_id": job_id,
                "kind": "podcast",
                "title": data.get("title") or "Untitled Video",
                "duration": data.get("duration") or 0,
                "clipCount": len(data.get("clips") or []),
                "updatedAt": updated_at,
            }, updated_at)
        except (OSError, json.JSONDecodeError):
            continue

    # Proyek Football menyimpan hasilnya di football.json, bukan analysis.json.
    for football_file in VIDEOS.glob("*/football.json"):
        try:
            data = json.loads(football_file.read_text())
            job_id = data.get("job_id") or football_file.parent.name
            source = data.get("source") or {}
            stats = data.get("stats") or {}
            selected = stats.get("selected")
            if selected is None:
                selected = sum(
                    1 for event in data.get("events") or [] if event.get("selected")
                )
            updated_at = football_file.stat().st_mtime

            add({
                "job_id": job_id,
                "kind": "football",
                "title": source.get("title") or "Football Highlights",
                "duration": source.get("duration") or 0,
                "clipCount": int(selected or 0),
                "mode": (data.get("settings") or {}).get("mode"),
                "updatedAt": updated_at,
            }, updated_at)
        except (OSError, json.JSONDecodeError):
            continue

    ordered = sorted(
        projects.values(), key=lambda project: project["updatedAt"], reverse=True
    )
    return {"projects": ordered[:50]}


@app.delete("/api/projects/{job_id}")
def delete_project(job_id: str):
    """Hapus proyek beserta seluruh filenya (video sumber, analisis, render).

    Salinan yang sudah disimpan ke folder pilihan pengguna TIDAK dihapus.
    """
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Job ID tidak valid.")

    job_dir = VIDEOS / job_id
    if not job_dir.is_dir():
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan.")

    size = 0
    try:
        for item in job_dir.rglob("*"):
            if item.is_file():
                size += item.stat().st_size
    except OSError:
        size = 0

    renders = [path for path in RENDERS.glob(f"{job_id}_*") if path.is_file()]

    try:
        shutil.rmtree(job_dir)
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"Gagal menghapus folder proyek: {exc}"
        ) from exc

    removed_renders = 0
    for path in renders:
        try:
            path.unlink()
            removed_renders += 1
        except OSError:
            pass

    # Buang cache tracking agar tidak menyimpan referensi ke file yang sudah hilang.
    try:
        multicam.drop_cache_for(job_id)
    except AttributeError:
        pass

    return {
        "ok": True,
        "job_id": job_id,
        "freed_bytes": size,
        "removed_renders": removed_renders,
    }


@app.get("/api/source-video/{job_id}")
def source_video(job_id: str):
    """Video sumber penuh untuk pemutar di mode Manual Clip.

    FileResponse Starlette mendukung HTTP Range, jadi pemutar bisa seek tanpa
    mengunduh seluruh berkas.
    """
    source = _checked_job_source(job_id)
    media = {
        ".mp4": "video/mp4",
        ".m4v": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".mkv": "video/x-matroska",
    }.get(source.suffix.lower(), "application/octet-stream")
    return FileResponse(
        source, media_type=media, headers={"Cache-Control": "no-store"}
    )



@app.post("/api/ai-title")
def generate_clip_ai_title(req: AITitleRequest):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", req.job_id):
        raise HTTPException(status_code=400, detail="Job ID tidak valid.")

    if req.clip_index < 0:
        raise HTTPException(status_code=400, detail="Indeks klip tidak valid.")

    analysis_file = VIDEOS / req.job_id / "analysis.json"
    if not analysis_file.is_file():
        raise HTTPException(status_code=404, detail="Data analisis tidak ditemukan.")

    try:
        meta = json.loads(analysis_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Data analisis tidak dapat dibaca.")

    clips = meta.get("clips", [])
    if req.clip_index >= len(clips):
        raise HTTPException(status_code=404, detail="Klip tidak ditemukan.")

    clip = clips[req.clip_index]
    transcript = str(clip.get("transcript", "") or "").strip()
    if not transcript:
        raise HTTPException(
            status_code=422,
            detail="AI Title memerlukan transkrip. Klip ini belum memiliki transkrip.",
        )

    settings = ai_scoring.load_settings()
    if not settings.get("enabled") or not settings.get("api_key"):
        raise HTTPException(
            status_code=503,
            detail="AI belum aktif atau API key belum dikonfigurasi.",
        )

    prompt = (
        "Buat metadata konten video pendek berdasarkan transkrip berikut. "
        "Jangan menambah fakta yang tidak disebutkan. "
        "Buat satu judul viral yang menarik, natural, dan relevan dalam bahasa "
        "yang sama dengan transkrip, maksimal 100 karakter. "
        "Buat 3 sampai 5 hashtag relevan. "
        "Balas HANYA JSON valid dengan format "
        '{"title":"judul","hashtags":["#tag1","#tag2"]}.\n\n'
        f"Judul sumber: {str(clip.get('title', '') or '')[:200]}\n"
        f"Transkrip:\n{transcript[:6000]}"
    )

    try:
        raw = ai_scoring.request_ai(
            [
                {
                    "role": "system",
                    "content": (
                        "Kamu ahli judul video pendek. Gunakan hanya informasi "
                        "yang didukung transkrip. Output JSON saja."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            settings=settings,
            timeout=45,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    try:
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not match:
            raise ValueError("JSON tidak ditemukan")
        result = json.loads(match.group(0))
        title = str(result.get("title", "")).strip()
        raw_tags = result.get("hashtags", [])
        if isinstance(raw_tags, str):
            raw_tags = raw_tags.split()
        if not title or not isinstance(raw_tags, list):
            raise ValueError("Metadata tidak lengkap")
        title = title[:150]
        tags = []
        for value in raw_tags:
            tag = "#" + re.sub(
                r"[^\w]", "", str(value).strip().lstrip("#"), flags=re.UNICODE
            )
            if tag != "#" and tag.lower() not in [x.lower() for x in tags]:
                tags.append(tag)
            if len(tags) == 5:
                break
        if not tags:
            raise ValueError("Hashtag kosong")
    except (ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=502,
            detail="Respons AI tidak berisi judul dan hashtag yang valid.",
        )

    # Ubah metadata saja. Skor dan breakdown A–G tidak disentuh.
    clip["viral_title"] = title
    clip["hashtags"] = tags
    try:
        analysis_file.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        raise HTTPException(status_code=500, detail="Gagal menyimpan judul AI.")

    return {
        "clip_index": req.clip_index,
        "title": title,
        "hashtags": tags,
    }


class CorrectCaptionsRequest(BaseModel):
    segments: list[dict]
    offset: int = 0
    batch_size: int = subtitle_ai.BATCH_SIZE


@app.post("/api/correct-captions/{job_id}")
def correct_captions(job_id: str, req: CorrectCaptionsRequest):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Job ID tidak valid.")

    analysis_file = VIDEOS / job_id / "analysis.json"
    if not analysis_file.is_file():
        raise HTTPException(status_code=404, detail="Data analisis tidak ditemukan.")
    try:
        meta = json.loads(analysis_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Data analisis tidak dapat dibaca.")

    segments = []
    for item in req.segments:
        try:
            start = float(item.get("start"))
            end = float(item.get("end"))
        except (TypeError, ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="Segmen subtitle tidak valid.")
        segments.append({"start": start, "end": end, "text": str(item.get("text", ""))})
    if not segments:
        raise HTTPException(status_code=422, detail="Belum ada subtitle untuk diperbaiki.")

    settings = ai_scoring.load_settings()
    if not settings.get("enabled") or not settings.get("api_key"):
        raise HTTPException(
            status_code=503,
            detail="AI belum aktif atau API key belum dikonfigurasi.",
        )

    total = len(segments)
    offset = max(0, min(int(req.offset), total))
    batch_size = max(1, min(int(req.batch_size), 80))
    batch = segments[offset:offset + batch_size]
    try:
        texts, changed = subtitle_ai.correct_batch(batch, settings)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    for segment, text in zip(batch, texts):
        segment["text"] = text

    meta["segments"] = segments
    temp_file = analysis_file.with_suffix(".json.tmp")
    try:
        temp_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_file.replace(analysis_file)
    except OSError:
        raise HTTPException(status_code=500, detail="Gagal menyimpan subtitle yang sudah diperbaiki.")

    next_offset = offset + len(batch)
    return {
        "segments": segments,
        "offset": offset,
        "next_offset": next_offset,
        "total": total,
        "changed": changed,
        "done": next_offset >= total,
    }

@app.get("/api/analysis/{job_id}")
def get_saved_analysis(job_id: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID")

    analysis_file = VIDEOS / job_id / "analysis.json"
    if not analysis_file.is_file():
        raise HTTPException(status_code=404, detail="Analysis not found")

    try:
        return json.loads(analysis_file.read_text())
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Could not read analysis")


@app.get("/api/thumbnail/{job_id}")
def get_project_thumbnail(job_id: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")

    video_file = _find_source(VIDEOS / job_id)
    thumbnail_file = VIDEOS / job_id / "thumbnail.jpg"

    if video_file is None or not video_file.is_file():
        raise HTTPException(status_code=404, detail="Source video not found")

    if not thumbnail_file.is_file():
        try:
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", "1", "-i", str(video_file),
                    "-frames:v", "1", "-vf", "scale=480:-2",
                    "-q:v", "4", str(thumbnail_file),
                ],
                check=True, capture_output=True, text=True, timeout=60,
            )
        except (subprocess.SubprocessError, OSError):
            thumbnail_file.unlink(missing_ok=True)
            try:
                subprocess.run(
                    [
                        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(video_file),
                        "-frames:v", "1", "-vf", "scale=480:-2",
                        "-q:v", "4", str(thumbnail_file),
                    ],
                    check=True, capture_output=True, text=True, timeout=60,
                )
            except (subprocess.SubprocessError, OSError) as exc:
                thumbnail_file.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=500, detail="Could not generate thumbnail"
                ) from exc

    if not thumbnail_file.is_file():
        raise HTTPException(status_code=500, detail="Thumbnail was not created")

    return FileResponse(
        thumbnail_file,
        media_type="image/jpeg",
        filename=f"{job_id}.jpg",
    )



@app.get("/api/clip-thumbnail/{job_id}")
def get_clip_thumbnail(job_id: str, time: float = 0.0):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")

    if not (0 <= time <= 86400):
        raise HTTPException(status_code=400, detail="Invalid thumbnail time")

    video_file = _find_source(VIDEOS / job_id)
    if video_file is None or not video_file.is_file():
        raise HTTPException(status_code=404, detail="Source video not found")

    thumbnail_dir = VIDEOS / job_id / "clip_thumbnails"
    thumbnail_dir.mkdir(parents=True, exist_ok=True)
    thumbnail_file = thumbnail_dir / f"t{int(round(time * 10)):08d}.jpg"

    if not thumbnail_file.is_file():
        try:
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", f"{time:.2f}", "-i", str(video_file),
                    "-frames:v", "1", "-vf", "scale=480:-2",
                    "-q:v", "4", str(thumbnail_file),
                ],
                check=True, capture_output=True, text=True, timeout=60,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            thumbnail_file.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500, detail="Could not generate clip thumbnail"
            ) from exc

    if not thumbnail_file.is_file():
        raise HTTPException(status_code=500, detail="Thumbnail was not created")

    return FileResponse(thumbnail_file, media_type="image/jpeg")


@app.get("/api/health")
def health():
    return {"ok": True}


def _ai_status():
    data = ai_scoring.public_settings()
    data["ai_active"] = bool(data["enabled"] and data["api_key_configured"])
    return data


@app.get("/api/ai-settings")
def get_ai_settings():
    return _ai_status()


@app.post("/api/ai-settings")
def save_ai_settings(req: AISettingsRequest):
    payload = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    try:
        ai_scoring.save_settings(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError:
        raise HTTPException(500, "Gagal menyimpan pengaturan.")
    return _ai_status()


@app.post("/api/ai-settings/models")
def list_ai_models(req: AISettingsRequest):
    payload = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    return ai_scoring.list_models(payload)


@app.post("/api/ai-settings/test")
def test_ai_settings(req: AISettingsRequest):
    payload = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    return ai_scoring.test_connection(payload)


class TranscriptionSettingsRequest(BaseModel):
    mode: Optional[str] = None      # "local" | "api"
    model: Optional[str] = None     # model Groq Whisper
    api_key: Optional[str] = None   # kosong/None = pertahankan key lama


@app.get("/api/transcription-settings")
def get_transcription_settings():
    return transcription.public_settings()


@app.post("/api/transcription-settings")
def save_transcription_settings(req: TranscriptionSettingsRequest):
    payload = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    try:
        return transcription.save_settings(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError:
        raise HTTPException(500, "Gagal menyimpan pengaturan transkripsi.")

def _clip_notice(requested, returned, settings, mode, relaxed, speech_seconds):
    """Pesan jujur bila jumlah klip yang didapat kurang dari yang diminta."""
    low, high = int(settings["min_duration"]), int(settings["max_duration"])
    if returned >= requested:
        if relaxed:
            return (f"{returned} klip dibuat. {relaxed} di antaranya sedikit tumpang tindih "
                    "dengan klip lain agar jumlahnya tercapai.")
        return None
    if returned == 0:
        return (f"Tidak ada klip yang bisa dibuat dengan durasi {low}–{high} detik. "
                "Coba durasi yang lebih pendek atau periksa bahasa video.")
    if mode == "visual":
        reason = "video ini tidak memiliki ucapan yang bisa ditranskripsi, jadi klip dipilih dari momen visual"
    elif speech_seconds and speech_seconds < high * requested * 0.5:
        reason = f"bagian yang berisi ucapan hanya sekitar {int(speech_seconds // 60)} menit {int(speech_seconds % 60)} detik"
    else:
        reason = "transkrip tidak punya cukup bagian bermakna yang berbeda satu sama lain"
    message = (f"Hanya {returned} dari {requested} klip yang memenuhi syarat (durasi {low}–{high} detik) "
               f"karena {reason}. Coba durasi lebih pendek atau jumlah klip lebih sedikit.")
    if relaxed:
        message += f" {relaxed} klip sedikit tumpang tindih dengan klip lain."
    return message



def _snap_ai_end(context, start_index, end_index, max_allowed):
    """Pastikan akhir saran AI jatuh di kalimat yang selesai.

    Bila `_closure_score` segmen terakhir < 5, cari segmen berikutnya yang selesai
    dalam 8 detik dan masih muat durasi. Kalau tidak ada, batas AI dipertahankan
    apa adanya — memotong paksa ke tempat lain lebih buruk daripada saran AI.
    """
    try:
        if _closure_score(str(context[end_index].get("text", ""))) >= 5:
            return end_index
        anchor_end = float(context[end_index]["end"])
        clip_start = float(context[start_index]["start"])
    except (IndexError, KeyError, TypeError, ValueError):
        return end_index

    for k in range(end_index + 1, len(context)):
        try:
            if float(context[k]["start"]) - anchor_end > 8.0:
                break
            if _closure_score(str(context[k].get("text", ""))) < 5:
                continue
            if float(context[k]["end"]) - clip_start > max_allowed:
                break
        except (KeyError, TypeError, ValueError):
            continue
        return k
    return end_index


def _apply_ai_suggested_boundaries(clips, min_duration, max_duration):
    """Terapkan batas yang disarankan AI hanya jika tervalidasi terhadap segmen."""
    import re as _re

    min_allowed = max(5.0, min(float(min_duration), float(max_duration) - 6.0))
    max_allowed = min(float(max_duration), 90.0)

    for clip in clips:
        context = clip.get("context_segments") or []
        suggested_start = clip.get("suggested_start")
        suggested_end = clip.get("suggested_end")

        if suggested_start is not None and suggested_end is not None and context:
            try:
                suggested_start = float(suggested_start)
                suggested_end = float(suggested_end)

                starts = [
                    (i, abs(float(seg["start"]) - suggested_start))
                    for i, seg in enumerate(context)
                ]
                ends = [
                    (i, abs(float(seg["end"]) - suggested_end))
                    for i, seg in enumerate(context)
                ]
                start_index, start_error = min(starts, key=lambda x: x[1])
                end_index, end_error = min(ends, key=lambda x: x[1])

                if start_error <= 0.06 and end_error <= 0.06 and start_index <= end_index:
                    # Akhir dari AI hanya diterima bila kalimatnya tuntas.
                    end_index = _snap_ai_end(
                        context, start_index, end_index, max_allowed
                    )
                    selected_segments = context[start_index:end_index + 1]
                    new_start = float(selected_segments[0]["start"])
                    new_end = float(selected_segments[-1]["end"])
                    new_duration = new_end - new_start
                    new_transcript = " ".join(
                        str(seg.get("text", "")).strip()
                        for seg in selected_segments
                        if str(seg.get("text", "")).strip()
                    ).strip()

                    if (
                        min_allowed <= new_duration <= max_allowed
                        and len(new_transcript.split()) >= 25
                    ):
                        clip["ai_suggested_start"] = round(new_start, 2)
                        clip["ai_suggested_end"] = round(new_end, 2)
                        clip["start"] = round(new_start, 2)
                        clip["end"] = round(new_end, 2)
                        clip["transcript"] = new_transcript
                        clip["title"] = (
                            new_transcript[:90]
                            + ("..." if len(new_transcript) > 90 else "")
                        )

                        local_score, breakdown, why = _score_viral_candidate(new_transcript)
                        clip["local_score_before_boundary_adjustment"] = clip.get(
                            "local_score", clip.get("score", local_score)
                        )
                        clip["local_score"] = local_score
                        clip["viral_breakdown"] = breakdown
                        clip["why"] = why

                        ai_score = clip.get("ai_score")
                        if ai_score is not None:
                            # AI tersedia: skor akhir murni dari AI.
                            clip["score"] = round(float(ai_score), 1)
                        else:
                            clip["score"] = local_score

                        clip["transcript_segments"] = [
                            {
                                "start": round(float(seg["start"]), 2),
                                "end": round(float(seg["end"]), 2),
                                "text": str(seg.get("text", "")),
                            }
                            for seg in selected_segments
                        ]
            except (TypeError, ValueError, KeyError):
                pass

        # emoji_map wajib memakai kata yang memang muncul dalam klip final.
        transcript_lower = str(clip.get("transcript", "")).lower()
        raw_emoji_map = clip.get("emoji_map")
        if isinstance(raw_emoji_map, dict):
            valid_map = {}
            for raw_key, raw_emoji in raw_emoji_map.items():
                key = str(raw_key).strip().lower()
                emoji = str(raw_emoji).strip()
                if not key or not emoji:
                    continue
                if _re.search(r"(?<!\w)" + _re.escape(key) + r"(?!\w)", transcript_lower):
                    valid_map[key] = emoji
                if len(valid_map) >= 6:
                    break
            clip["emoji_map"] = valid_map

        # context_segments/transcript_segments sengaja DIPERTAHANKAN di sini: dibutuhkan
        # _merge_clip_text_corrections untuk menyalin teks koreksi ke transkrip global
        # (sumber caption). Fungsi itu yang membersihkannya di akhir.

    return clips




def _refresh_clip_local_scores(clips):
    """Hitung ulang sinyal lokal setelah koreksi teks (fallback bila AI tidak ada)."""
    for clip in clips:
        transcript = str(clip.get("transcript", "") or "")
        if not transcript:
            continue
        local, breakdown, why = _score_viral_candidate(transcript)
        clip["local_score"] = local
        clip["viral_breakdown"] = breakdown
        clip["why"] = why
        clip["score"] = (
            round(float(clip["ai_score"]), 1)
            if clip.get("ai_score") is not None else local
        )
    clips.sort(key=lambda c: c.get("score", 0), reverse=True)
    return clips



def _merge_clip_text_corrections(segments, clips):
    """Salin koreksi teks ke transkrip global tanpa mengubah timestamp."""
    updates = {}
    conflicts = set()
    for clip in clips:
        for corrected in clip.get("transcript_segments") or []:
            try:
                key = (round(float(corrected["start"]), 2),
                       round(float(corrected["end"]), 2))
                text = str(corrected.get("text", ""))
            except (KeyError, TypeError, ValueError):
                continue
            if key in updates and updates[key] != text:
                conflicts.add(key)
            else:
                updates[key] = text
    for key in conflicts:
        updates.pop(key, None)

    for original in segments or []:
        try:
            start, end = float(original["start"]), float(original["end"])
        except (KeyError, TypeError, ValueError):
            continue
        for (c_start, c_end), text in updates.items():
            if abs(start - c_start) <= 0.08 and abs(end - c_end) <= 0.08:
                original["text"] = text
                break

    for clip in clips:
        clip.pop("context_segments", None)
        clip.pop("transcript_segments", None)
        clip.pop("suggested_start", None)
        clip.pop("suggested_end", None)
    return segments


def _sync_context_text(clips):
    """Salin teks hasil koreksi ke context_segments (salinan terpisah), agar batas klip
    yang digeser AI tetap memakai teks yang sudah dikoreksi."""
    for clip in clips:
        corrected = clip.get("transcript_segments") or []
        for context in clip.get("context_segments") or []:
            try:
                c_start, c_end = float(context["start"]), float(context["end"])
            except (KeyError, TypeError, ValueError):
                continue
            for seg in corrected:
                try:
                    if abs(float(seg["start"]) - c_start) <= 0.08 and abs(float(seg["end"]) - c_end) <= 0.08:
                        context["text"] = str(seg.get("text", ""))
                        break
                except (KeyError, TypeError, ValueError):
                    continue
    return clips


_AI_FATAL_HINTS = ("HTTP 401", "HTTP 403", "HTTP 404", "HTTP 429", "Tidak dapat terhubung")


def _run_ai_stages(clips, settings):
    """Alur AI bersama (analisis dan analisis ulang):
    Koreksi Transkrip AI -> Deteksi Sinyal A–G -> Penilaian Viral 0–50 -> Validasi Cerita dan
    Timestamp -> Rerank lintas batch.
    Skor akhir 100% dari AI saat penilaian AI tersedia; formula lokal A–G hanya
    fallback (100% lokal) bila AI tidak aktif atau gagal.
    Mengembalikan (clips, catatan untuk ditampilkan ke pengguna)."""
    notes = []
    if not clips:
        return clips, notes

    # 1. Koreksi Transkrip AI (hanya mencatat saran; yang diterapkan hanya confidence >= 0.85)
    correction_error = None
    try:
        clips = ai_scoring.correct_candidates(clips)
    except Exception as error:
        correction_error = str(error)
        print(f"[ai_scoring] koreksi transkrip dilewati: {type(error).__name__}: {error}")
    clips = ai_scoring.apply_transcript_corrections(clips)
    _sync_context_text(clips)

    # 2. Deteksi Sinyal A–G (formula lokal, kini pada teks yang sudah dikoreksi)
    _refresh_clip_local_scores(clips)

    # 3. Penilaian Viral 0–50. Dilewati jika tahap 1 gagal karena key/koneksi (penyebabnya sama).
    scoring_error = None
    if correction_error and any(h in correction_error for h in _AI_FATAL_HINTS):
        scoring_error = correction_error
    else:
        try:
            clips = ai_scoring.score_candidates(
                clips,
                min_duration=settings["min_duration"],
                max_duration=settings["max_duration"],
            )
        except Exception as error:
            scoring_error = str(error)
            print(f"[ai_scoring] penilaian AI dilewati: {type(error).__name__}: {error}")

    # 4. Validasi Cerita dan Timestamp: saran batas AI hanya dipakai jika cocok dengan segmen asli
    clips = _apply_ai_suggested_boundaries(
        clips, settings["min_duration"], settings["max_duration"]
    )

    # Sebagian batch bisa gagal (mis. kuota) sementara batch lain berhasil. Skor campuran
    # AI/lokal tidak sebanding, jadi pengguna harus tahu alih-alih mengira semuanya AI.
    ai_scored = sum(1 for clip in clips if clip.get("scoring_mode") == "ai")
    if not scoring_error and 0 < ai_scored < len(clips):
        notes.append(
            f"Penilaian AI hanya untuk {ai_scored} dari {len(clips)} kandidat; "
            "sisanya memakai skor lokal A–G."
        )

    # 5. Rerank lintas batch: skor tiap kelompok dinilai terpisah dan tidak terkalibrasi,
    #    jadi satu "juri" melihat semua kandidat sekaligus dan menentukan urutan akhir.
    #    Hanya berjalan bila ada kandidat yang benar-benar dinilai AI.
    if any(clip.get("scoring_mode") == "ai" for clip in clips):
        try:
            top_n = max(4, int(settings.get("clip_count", 6)) * 2)
            ai_scoring.rerank_candidates(clips, top_n=top_n)
        except Exception as error:
            print(f"[ai_scoring] rerank lintas batch dilewati: {type(error).__name__}: {error}")

    if scoring_error and correction_error == scoring_error:
        notes.append(f"AI tidak dipakai, memakai skor lokal A–G: {scoring_error}")
    else:
        if correction_error:
            notes.append(f"Koreksi transkrip AI dilewati: {correction_error}")
        if scoring_error:
            notes.append(f"Penilaian AI dilewati, memakai skor lokal A–G: {scoring_error}")
    return clips, notes


def _with_ai_notes(notice, notes):
    """Gabungkan pesan jumlah klip dengan catatan AI (None jika keduanya kosong)."""
    parts = [text for text in [notice] + list(notes or []) if text]
    return " ".join(parts) if parts else None


def _analyze_video(job_id, job_dir, video, info, settings, language_opt, extra=None):
    """Pipeline analisis bersama (YouTube dan upload lokal): transkripsi -> klip -> skor -> simpan."""
    transcript = transcribe_video(video, language_opt)
    segments = transcript["segments"]

    target_count = int(settings["clip_count"])
    candidate_count = min(60, max(12, target_count * 3))
    clips, plan = plan_clips(
        segments, candidate_count, settings["min_duration"], settings["max_duration"]
    )
    plan["requested"] = target_count
    plan["candidate_pool_size"] = len(clips)
    mode = "transcript"

    clips, ai_notes = _run_ai_stages(clips, settings)

    if not clips:
        clips = rank_visual_clips(
            video,
            float(info.get("duration", 0)),
            target_count,
            settings["min_duration"],
            settings["max_duration"],
        )
        mode = "visual"

    clips, final_relaxed = _select_ranked_clips(clips, target_count)
    plan["returned"] = len(clips)
    plan["relaxed_overlap"] = final_relaxed
    _merge_clip_text_corrections(segments, clips)
    clips = ai_scoring.ensure_viral_metadata(clips)

    meta = {
        "job_id": job_id,
        "title": info.get("title", "Untitled"),
        "channel": (info.get("channel") or info.get("uploader") or "").strip(),
        "duration": info.get("duration", 0),
        "video_path": str(video),
        "segments": segments,
        "clips": clips,
        "language": transcript["language"],
        "language_name": language_name(transcript["language"]),
        "language_source": transcript["language_source"],
        "language_confidence": transcript["language_confidence"],
        "language_votes": transcript["language_votes"],
        "settings": {**settings, "language": language_opt or "auto"},
        "clip_notice": _with_ai_notes(
            _clip_notice(
                settings["clip_count"], len(clips), settings, mode,
                plan["relaxed_overlap"] if mode == "transcript" else 0, plan["speech_seconds"],
            ),
            ai_notes,
        ),
        "source_type": "youtube",
    }
    if extra:
        meta.update(extra)

    temp_file = job_dir / "analysis.json.tmp"
    temp_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_file.replace(job_dir / "analysis.json")

    return {
        "job_id": job_id,
        "title": meta["title"],
        "channel": meta["channel"],
        "duration": meta["duration"],
        "segments": segments,
        "clips": clips,
        "language": meta["language"],
        "language_name": meta["language_name"],
        "language_source": meta["language_source"],
        "language_confidence": meta["language_confidence"],
        "settings": meta["settings"],
        "clip_notice": meta["clip_notice"],
        "source_type": meta["source_type"],
    }


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    if "youtube.com" not in req.url and "youtu.be" not in req.url:
        raise HTTPException(400, "Please enter a valid YouTube URL")

    settings = clip_settings(req.clip_count, req.min_duration, req.max_duration)
    language_opt = resolve_language(req.language)

    job_id = uuid.uuid4().hex[:10]
    job_dir = VIDEOS / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        video, info = download_video(req.url, job_dir)
        return _analyze_video(job_id, job_dir, video, info, settings, language_opt)
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/upload-config")
def upload_config():
    return {
        "max_mb": MAX_UPLOAD_MB,
        "extensions": list(ALLOWED_UPLOAD_EXTENSIONS),
        "max_clips": MAX_CLIPS,
        "max_clip_seconds": MAX_CLIP_SECONDS,
    }


def _analyze_upload(file, clip_count, min_duration, max_duration, language):
    settings = clip_settings(clip_count, min_duration, max_duration)
    language_opt = resolve_language(language)

    job_id = uuid.uuid4().hex[:10]
    job_dir = VIDEOS / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    try:
        video, info, original_name = receive_upload(file, job_dir)
        return _analyze_video(
            job_id, job_dir, video, info, settings, language_opt,
            extra={"source_type": "upload", "original_filename": original_name},
        )
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)  # tidak meninggalkan file sementara
        raise
    except Exception as e:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(500, str(e))
    finally:
        try:
            file.file.close()
        except Exception:
            pass


if importlib.util.find_spec("python_multipart") or importlib.util.find_spec("multipart"):
    @app.post("/api/analyze-upload")
    def analyze_upload(
        file: UploadFile = File(...),
        clip_count: int | None = Form(None),
        min_duration: float | None = Form(None),
        max_duration: float | None = Form(None),
        language: str | None = Form(None),
    ):
        return _analyze_upload(file, clip_count, min_duration, max_duration, language)
else:
    @app.post("/api/analyze-upload")
    def analyze_upload_unavailable():
        raise HTTPException(
            501,
            "Upload video lokal membutuhkan paket python-multipart. "
            "Jalankan: pip install python-multipart, lalu restart backend.",
        )


@app.post("/api/reanalyze/{job_id}")
def reanalyze_project(job_id: str, req: ReanalyzeRequest | None = None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID")

    job_dir = VIDEOS / job_id
    video = _find_source(job_dir)
    analysis_file = job_dir / "analysis.json"

    if video is None:
        raise HTTPException(status_code=404, detail="Video lokal tidak ditemukan")

    try:
        old = {}
        if analysis_file.is_file():
            try:
                old = json.loads(analysis_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                old = {}

        saved_settings = old.get("settings") or {}

        def pick(name):
            value = getattr(req, name, None) if req is not None else None
            return value if value is not None else saved_settings.get(name)

        # Pengaturan baru dari klien divalidasi ketat (400 jika salah).
        settings = clip_settings(pick("clip_count"), pick("min_duration"), pick("max_duration"))
        if req is not None and req.language is not None:
            language_opt = resolve_language(req.language)
        else:
            try:
                language_opt = resolve_language(saved_settings.get("language"))
            except HTTPException:
                language_opt = None

        transcript = transcribe_video(video, language_opt)
        segments = transcript["segments"]
        target_count = int(settings["clip_count"])
        candidate_count = min(60, max(12, target_count * 3))
        clips, plan = plan_clips(
            segments, candidate_count, settings["min_duration"], settings["max_duration"]
        )
        plan["requested"] = target_count
        plan["candidate_pool_size"] = len(clips)
        mode = "transcript"

        clips, ai_notes = _run_ai_stages(clips, settings)

        if not clips:
            duration = float(old.get("duration", 0))
            clips = rank_visual_clips(
                video, duration, target_count,
                settings["min_duration"], settings["max_duration"],
            )
            mode = "visual"

        clips, final_relaxed = _select_ranked_clips(clips, target_count)
        plan["returned"] = len(clips)
        plan["relaxed_overlap"] = final_relaxed
        _merge_clip_text_corrections(segments, clips)
        clips = ai_scoring.ensure_viral_metadata(clips)

        meta = {
            **old,
            "job_id": job_id,
            "title": old.get("title") or "Untitled Video",
            "duration": old.get("duration", 0),
            "video_path": str(video),
            "segments": segments,
            "clips": clips,
            "language": transcript["language"],
            "language_name": language_name(transcript["language"]),
            "language_source": transcript["language_source"],
            "language_confidence": transcript["language_confidence"],
            "language_votes": transcript["language_votes"],
            "settings": {**settings, "language": language_opt or "auto"},
            "clip_notice": _with_ai_notes(
                _clip_notice(
                    settings["clip_count"], len(clips), settings, mode,
                    plan["relaxed_overlap"] if mode == "transcript" else 0, plan["speech_seconds"],
                ),
                ai_notes,
            ),
        }

        temp_file = job_dir / "analysis.json.tmp"
        temp_file.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_file.replace(analysis_file)

        return {
            "job_id": job_id,
            "title": meta["title"],
            "channel": meta.get("channel", ""),
            "duration": meta["duration"],
            "segments": segments,
            "clips": clips,
            "language": meta["language"],
            "language_name": meta["language_name"],
            "language_source": meta["language_source"],
            "language_confidence": meta["language_confidence"],
            "settings": meta["settings"],
            "clip_notice": meta["clip_notice"],
            "source_type": meta.get("source_type", "youtube"),
        }
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as exc:
        print(f"[reanalyze] {type(exc).__name__}: {exc}")
        message = str(exc).strip() or "Analisis ulang gagal."
        raise HTTPException(
            status_code=400,
            detail=f"Analisis ulang gagal: {message[:240]}",
        ) from None
    except Exception as exc:
        print(f"[reanalyze] {type(exc).__name__}")
        raise HTTPException(
            status_code=500,
            detail="Analisis ulang gagal. Hasil analisis lama dipertahankan.",
        ) from None


@app.get("/api/output-settings")
def get_output_settings():
    return savedir.public_settings()


@app.post("/api/output-settings")
def save_output_settings(req: OutputSettingsRequest):
    payload = req.model_dump(exclude_none=True) if hasattr(req, "model_dump") else req.dict(exclude_none=True)
    try:
        return savedir.save_settings(payload)
    except savedir.OutputError as e:
        raise HTTPException(400, str(e))
    except OSError:
        raise HTTPException(500, "Gagal menyimpan pengaturan.")


@app.post("/api/output-settings/pick-folder")
def pick_output_folder():
    try:
        picked = savedir.pick_folder()
        if picked is None:
            return {"cancelled": True, **savedir.public_settings()}
        return {"cancelled": False, **savedir.save_settings({"output_dir": picked})}
    except savedir.OutputError as e:
        raise HTTPException(400, str(e))


@app.post("/api/output-settings/open")
def open_output_folder():
    try:
        return {"opened": savedir.open_folder()}
    except savedir.OutputError as e:
        raise HTTPException(400, str(e))


def _ffmpeg_for_analysis():
    env = os.environ.get("MENOCLIPPER_FFMPEG")
    if env and Path(env).is_file():
        return env
    candidate = str(Path.home() / "bin" / "ffmpeg-ass" / "ffmpeg")
    return candidate if Path(candidate).exists() else "ffmpeg"


def _job_source(job_id):
    job_dir = VIDEOS / job_id
    source = job_dir / "source.mp4"
    if source.exists():
        return source
    matches = list(job_dir.glob("source.*"))
    if not matches:
        raise HTTPException(404, "Source video not found")
    return matches[0]


FONTS_DIR = Path(__file__).resolve().parent / "fonts"
_SAFE_FONT_FILE = re.compile(r"^[\w .()\-]{1,100}\.(ttf|otf)$", re.IGNORECASE)


@app.get("/api/caption-fonts")
def caption_fonts():
    """Font khusus dari folder backend/fonts + daftar template & animasi yang didukung."""
    return {
        "custom": captions.list_custom_fonts(FONTS_DIR),
        "templates": {key: value["label"] for key, value in captions.TEMPLATES.items()},
        "animations": list(captions.ANIMATIONS),
    }


@app.get("/api/caption-font-file/{filename}")
def caption_font_file(filename: str):
    """Mengirim file font khusus agar pratinjau di browser memakai font yang sama."""
    if not _SAFE_FONT_FILE.match(filename or ""):
        raise HTTPException(400, "Nama file font tidak valid.")
    path = FONTS_DIR / filename
    if not path.is_file():
        raise HTTPException(404, "Font tidak ditemukan.")
    return FileResponse(path, media_type="font/ttf" if path.suffix.lower() == ".ttf" else "font/otf")


_SAFE_JOB_ID = re.compile(r"[a-zA-Z0-9_-]{1,80}")


def _checked_job_source(job_id):
    if not _SAFE_JOB_ID.fullmatch(job_id or ""):
        raise HTTPException(400, "Job ID tidak valid.")
    return _job_source(job_id)


def _source_size(source, fallback_duration=0.0):
    """(lebar, tinggi, durasi) video sumber untuk editor posisi gameplay/facecam."""
    cap = cv2.VideoCapture(str(source))
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    if width <= 0 or height <= 0:
        raise HTTPException(500, "Tidak bisa membaca ukuran video sumber.")
    duration = frames / fps if fps > 0 and frames > 0 else 0.0
    if duration <= 0:
        duration = float(fallback_duration or 0)
    return {"width": width, "height": height, "duration": round(duration, 2)}


def _grab_jpeg(source, t, w):
    """Satu frame JPEG dari video pada detik ke-t. Jika gagal (t lewat akhir), pakai frame pertama."""
    t = max(0.0, min(float(t), 86400.0))
    w = max(320, min(int(w), 1600))
    ffmpeg_for_frame = _ffmpeg_for_analysis()

    def grab(at):
        cmd = [
            ffmpeg_for_frame, "-hide_banner", "-loglevel", "error",
            "-ss", f"{at:.2f}", "-i", str(source), "-frames:v", "1",
            "-vf", f"scale={w}:-2", "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return b""
        return result.stdout if result.returncode == 0 else b""

    data = grab(t) or grab(0.0)
    if not data:
        raise HTTPException(500, "Gagal mengambil frame video.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/source-info/{job_id}")
def source_info(job_id: str):
    """Ukuran dan durasi video sumber, untuk editor posisi gameplay/facecam."""
    source = _checked_job_source(job_id)
    fallback = 0.0
    try:
        saved = json.loads((VIDEOS / job_id / "analysis.json").read_text(encoding="utf-8"))
        fallback = float(saved.get("duration") or 0)
    except (OSError, ValueError, TypeError):
        pass
    return _source_size(source, fallback)


@app.get("/api/source-frame/{job_id}")
def source_frame(job_id: str, t: float = 0.0, w: int = 960):
    """Satu frame JPEG dari video sumber pada detik ke-t (untuk pratinjau editor)."""
    return _grab_jpeg(_checked_job_source(job_id), t, w)


@app.get("/api/layout-preview/{job_id}")
def layout_preview(job_id: str, start: float = 0.0, end: float = 1.0,
                   layout: str = "center", layout_params: str | None = None,
                   w: int = 306):
    """Frame sumber yang sudah dipotong sesuai layout render (JPEG 9:16 kecil).

    Dipakai preview panel OUTPUT agar posisi video sama persis dengan hasil render.
    """
    source = _checked_job_source(job_id)
    start = max(0.0, float(start))
    end = max(start + 0.1, float(end))
    w = max(180, min(int(w), 540))
    params = None
    if layout_params:
        try:
            params = json.loads(layout_params)
        except (TypeError, ValueError):
            params = None
    prep = _build_layout_graph(layout, params, source, start, end)
    if prep["graph"] is not None:
        graph = prep["graph"]
    else:
        vf, _focus = _center_crop_vf(source, start, end)
        graph = f"[0:v]{vf}[vout]"
    graph += f";[vout]scale={w}:-2[vp]"
    ffmpeg_bin = _ffmpeg_for_analysis()
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.2f}", "-i", str(source),
        "-frames:v", "1", "-filter_complex", graph, "-map", "[vp]",
        "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(500, "Gagal membuat pratinjau layout.")
    if result.returncode != 0 or not result.stdout:
        print(f"[layout-preview] ffmpeg gagal: {result.stderr[-500:]}")
        raise HTTPException(500, "Gagal membuat pratinjau layout.")
    return Response(
        content=result.stdout,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.post("/api/detect-facecam")
def detect_facecam(req: FacecamRequest):
    source = _job_source(req.job_id)
    duration = min(max(1.0, req.end - req.start), 180.0)
    ffmpeg_for_analysis = _ffmpeg_for_analysis()
    try:
        result = facecam.detect(source, req.start, duration, ffmpeg_for_analysis)
        result["preview"] = facecam.preview(
            ffmpeg_for_analysis, source, req.start, duration, result["region"]
        )
    except Exception as e:
        print(f"[facecam] deteksi gagal: {type(e).__name__}: {e}")
        raise HTTPException(500, "Deteksi facecam gagal. Pilih lokasi facecam secara manual.")
    return result


def _center_crop_vf(source, start, end):
    """Filter vf layout Center: crop 9:16 mengikuti wajah pada shot close-up 1 orang.

    Kembalikan (vf, fokus_awal). fokus_awal None = crop tengah biasa.
    """
    base = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    try:
        # Batasi sampel agar klip sangat panjang tetap cepat dianalisis.
        track = multicam.center_track(
            source, start, min(max(1.0, end - start), 120.0), _ffmpeg_for_analysis()
        )
    except Exception as e:
        print(f"[center] tracking wajah gagal: {type(e).__name__}: {e}")
        return base, None

    points = track.get("points") or []
    if not points or all(abs(f - 0.5) < 0.004 for _, f in points):
        return base, None

    # fokus(t) = rantai if + lerp antar titik tracking; di luar titik terakhir konstan.
    expr = f"{points[-1][1]:.4f}"
    for i in range(len(points) - 1, 0, -1):
        t0, f0 = points[i - 1]
        t1, f1 = points[i]
        if abs(f1 - f0) < 1e-4 or t1 - t0 < 1e-3:
            segment = f"{f0:.4f}"
        else:
            segment = f"lerp({f0:.4f},{f1:.4f},(t-{t0:.3f})/{t1 - t0:.3f})"
        expr = f"if(lt(t,{t1:.3f}),{segment},{expr})"

    x = f"min(max(iw*({expr})-540,0),iw-1080)"
    return (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920:'{x}':0",
        points[0][1],
    )


def _build_layout_graph(layout, layout_params, source, start, end):
    """Siapkan filter_complex 9:16 untuk layout selain Center.

    Dipakai bersama oleh render dan pratinjau layout agar posisinya identik.
    graph None berarti layout Center (memakai jalur vf lama di render).
    """
    layout_graph = None
    layout_plan = None
    facecam_info = None
    resolved_params = dict(layout_params or {})
    caption_y = 1420
    if layout == "multicam_auto":
        # Podcast multi-kamera: layout dipilih otomatis per shot.
        plan_ffmpeg = _ffmpeg_for_analysis()
        clip_duration = max(1, end - start)
        try:
            planned = multicam.plan(source, start, clip_duration, plan_ffmpeg, layout_params)
            segments = planned["segments"]
        except layouts.LayoutError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            # Gagal menganalisis -> aman: seluruh clip landscape + background blur.
            print(f"[multicam] fallback blur_landscape: {type(e).__name__}: {e}")
            segments = [{"start": 0.0, "end": clip_duration, "layout": "blur_landscape",
                         "params": {}, "info": {"reason": "analisis gagal, fallback"}}]
        try:
            layout_graph = layouts.build_segmented(segments)
        except layouts.LayoutError as e:
            raise HTTPException(400, str(e))
        layout_plan = [
            {"start": round(sg["start"], 2), "end": round(sg["end"], 2),
             "layout": sg["layout"], "reason": sg.get("info", {}).get("reason", "")}
            for sg in segments
        ]
        print(f"[multicam] {len(layout_plan)} segmen: " + ", ".join(
            f"{sg['layout']}@{sg['start']:.1f}-{sg['end']:.1f}" for sg in layout_plan))
    elif layout == "media_share_auto":
        # Mediashare: area jendela PiP dilacak otomatis sepanjang klip.
        plan_ffmpeg = _ffmpeg_for_analysis()
        clip_duration = max(1.0, float(end) - float(start))
        try:
            planned = mediashare.plan(
                source, start, clip_duration, plan_ffmpeg, layout_params
            )
            segments = planned["segments"]
            layout_graph = layouts.build_segmented(segments)
        except layouts.LayoutError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            # Deteksi gagal -> tetap render dengan area yang diatur pengguna.
            print(f"[mediashare] fallback area manual: {type(e).__name__}: {e}")
            try:
                layout_graph = layouts.build_layout("media_share", resolved_params)
                caption_y = layouts.caption_y("media_share", resolved_params)
            except layouts.LayoutError as layout_error:
                raise HTTPException(400, str(layout_error))
            layout_plan = [{
                "start": 0.0, "end": round(clip_duration, 2),
                "layout": "media_share", "reason": "deteksi gagal, area manual",
            }]
        else:
            caption_y = layouts.caption_y("media_share", segments[0]["params"])
            layout_plan = [
                {"start": round(sg["start"], 2), "end": round(sg["end"], 2),
                 "layout": sg["layout"], "media": sg["info"]["region"],
                 "reason": "terdeteksi" if sg["info"]["detected"] else "area ditahan"}
                for sg in segments
            ]
            # Ikut dicatat agar nama file render mengikuti hasil deteksi.
            resolved_params["segments"] = [
                [sg["start"], sg["end"], sg["params"]["media"]] for sg in segments
            ]
            if segments:
                resolved_params["media"] = segments[0]["params"]["media"]
            print(f"[mediashare] {len(layout_plan)} segmen: " + ", ".join(
                f"{sg['start']:.1f}-{sg['end']:.1f}" for sg in layout_plan))
    elif layout != "center":
        try:
            if layout in ("gaming_split", "gaming_overlay"):
                if "facecam" not in resolved_params and resolved_params.get("facecam_auto"):
                    found = facecam.detect(
                        source, start, min(max(1.0, end - start), 180.0),
                        _ffmpeg_for_analysis(),
                    )
                    if found["found"]:
                        resolved_params["facecam"] = found["region"]
                        facecam_info = {"found": True, "corner": found["corner"],
                                        "confidence": found["confidence"]}
                    else:
                        # tidak terdeteksi -> pakai tebakan sudut (facecam_corner)
                        facecam_info = {"found": False,
                                        "fallback_corner": resolved_params.get("facecam_corner", "bottom_right")}
                    print(f"[facecam] auto: {facecam_info}")
                if "facecam" in resolved_params and "facecam_scale" in resolved_params:
                    resolved_params["facecam"] = facecam.scale_region(
                        resolved_params["facecam"], resolved_params["facecam_scale"]
                    )
            layout_graph = layouts.build_layout(layout, resolved_params)
            caption_y = layouts.caption_y(layout, resolved_params)
        except layouts.LayoutError as e:
            raise HTTPException(400, str(e))
        except HTTPException:
            raise
        except Exception as e:
            print(f"[facecam] gagal: {type(e).__name__}: {e}")
            raise HTTPException(500, "Render layout gagal.")
    return {
        "graph": layout_graph,
        "plan": layout_plan,
        "facecam": facecam_info,
        "params": resolved_params,
        "caption_y": caption_y,
    }


@app.post("/api/render")
def render(req: RenderRequest):
    job_dir = VIDEOS / req.job_id

    source = job_dir / "source.mp4"

    if not source.exists():
        matches = list(job_dir.glob("source.*"))

        if not matches:
            raise HTTPException(
                404,
                "Source video not found"
            )

        source = matches[0]

    prep = _build_layout_graph(req.layout, req.layout_params, source, req.start, req.end)
    layout_graph = prep["graph"]
    layout_plan = prep["plan"]
    facecam_info = prep["facecam"]
    resolved_params = prep["params"]
    caption_y = prep["caption_y"]

    if layout_graph is None:
        suffix = ""
    else:
        # Kode singkat dari parameter agar render dengan pengaturan berbeda
        # tidak memakai nama file (dan cache browser) yang sama.
        params_key = __import__("hashlib").md5(
            json.dumps(
                [resolved_params, int(req.end)], sort_keys=True
            ).encode("utf-8")
        ).hexdigest()[:6]
        suffix = f"_{req.layout}_{params_key}"
    out = RENDERS / f"{req.job_id}_{int(req.start)}{suffix}.mp4"

    duration = max(
        1,
        req.end - req.start
    )

    # Vertical 9:16. Layout Center: bila frame berisi 1 orang, wajah dibuat di tengah.
    if req.layout == "center":
        vf, _center_focus = _center_crop_vf(source, req.start, req.end)
    else:
        vf = (
            "scale=1080:1920:"
            "force_original_aspect_ratio=increase,"
            "crop=1080:1920"
        )

    # ---------------------------------------------------------
    caption_style_obj = None
    if req.caption_style:
        try:
            caption_style_obj = captions.normalize_style(req.caption_style)
        except ValueError as e:
            raise HTTPException(400, str(e))

    # CAPTIONS — one ASS file rendered through libass
    ass_path = None

    if req.caption:
        analysis_path = job_dir / "analysis.json"

        if analysis_path.exists():
            analysis = json.loads(
                analysis_path.read_text(encoding="utf-8")
            )
            segments = (
                req.captions
                if req.captions is not None
                else analysis.get("segments", [])
            )

            events = []

            if caption_style_obj is not None:
                ass_text, event_count = captions.build_ass(
                    segments, caption_style_obj, req.start, req.end, duration, caption_y
                )
                if event_count:
                    ass_path = job_dir / (
                        f"captions_{out.stem}_{__import__('uuid').uuid4().hex[:8]}.ass"
                    )
                    ass_path.write_text(ass_text, encoding="utf-8")
                    print(f"ASS captions ({caption_style_obj['animation']}): {ass_path} ({event_count} events)")
                segments = []  # jalur caption lama di bawah tidak dipakai

            def ass_timestamp(seconds):
                centiseconds = max(0, round(float(seconds) * 100))
                hours, remainder = divmod(centiseconds, 360000)
                minutes, remainder = divmod(remainder, 6000)
                secs, cs = divmod(remainder, 100)
                return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"

            legacy_style = captions.template_style("classic")
            for segment in segments:
                original_start = float(segment.get("start", 0))
                original_end = float(segment.get("end", 0))

                if original_end <= req.start:
                    continue
                if original_start >= req.end:
                    continue

                caption_start = max(0, original_start - req.start)
                caption_end = min(duration, original_end - req.start)

                text = captions._clean(segment.get("text", ""), "none")
                if not text or caption_end <= caption_start:
                    continue

                # Pecah per kata agar caption jalur lama pun maksimal dua baris.
                timed = captions._word_times(text.split(" "), caption_start, caption_end)
                for chunk in captions._chunks(timed, 9999, legacy_style):
                    body = captions._wrap(" ".join(word for word, _, _ in chunk), legacy_style)
                    events.append(
                        "Dialogue: 0,"
                        f"{ass_timestamp(chunk[0][1])},"
                        f"{ass_timestamp(chunk[-1][2])},"
                        "Default,,0,0,0,,"
                        "{\\pos(540," + str(caption_y) + ")}"
                        + body
                    )

            if events:
                ass_path = job_dir / (
                    f"captions_{out.stem}_{__import__('uuid').uuid4().hex[:8]}.ass"
                )

                ass_content = "\n".join([
                    "[Script Info]",
                    "ScriptType: v4.00+",
                    "PlayResX: 1080",
                    "PlayResY: 1920",
                    "WrapStyle: 2",
                    "ScaledBorderAndShadow: yes",
                    "",
                    "[V4+ Styles]",
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                    "Angle, BorderStyle, Outline, Shadow, Alignment, "
                    "MarginL, MarginR, MarginV, Encoding",
                    "Style: Default,Arial,64,&H00FFFFFF,&H000000FF,"
                    "&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,0,"
                    "5,90,90,0,1",
                    "",
                    "[Events]",
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text",
                    *events,
                    "",
                ])

                ass_path.write_text(ass_content, encoding="utf-8")
                print(f"ASS captions: {ass_path} ({len(events)} events)")

    # Use the libass-enabled FFmpeg binary without changing system FFmpeg.
    ffmpeg_bin = _ffmpeg_for_analysis()

    # Badge "Source video" (opsional; kegagalan tidak membatalkan render).
    badge_info = None
    badge_warning = None
    source_text = (req.source_label or "").strip()
    if source_text:
        try:
            badge_info = badge.make_badge(source_text, req.source_icon, job_dir)
            if badge_info is None:
                badge_warning = "Teks source tidak bisa ditampilkan (karakter tidak didukung font)."
        except Exception as e:
            print(f"[badge] gagal: {type(e).__name__}: {e}")
            badge_warning = "Badge source gagal dibuat; video dirender tanpa badge."

    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss", str(req.start),
        "-i", str(source),
    ]
    if badge_info is not None:
        cmd.extend(["-i", badge_info[0]])

    ass_filter_path = None
    if ass_path is not None:
        ass_filter_path = str(ass_path)
        for char in ("\\", ":", "'", ",", "[", "]"):
            ass_filter_path = ass_filter_path.replace(char, "\\" + char)
        # Font yang diletakkan pengguna di backend/fonts ikut dipakai libass.
        if captions.list_custom_fonts(FONTS_DIR):
            escaped_fonts_dir = str(FONTS_DIR)
            for char in ("\\", ":", "'", ",", "[", "]"):
                escaped_fonts_dir = escaped_fonts_dir.replace(char, "\\" + char)
            ass_filter_path += f"':fontsdir='{escaped_fonts_dir}"

    if layout_graph is None and badge_info is None:
        # Jalur lama, tidak diubah.
        if ass_filter_path is not None:
            filter_vf = f"{vf},ass=filename='{ass_filter_path}'"
        else:
            filter_vf = vf

        cmd.extend([
            "-vf", filter_vf,
            "-map", "0:v:0",
            "-map", "0:a?",
        ])
    else:
        graph = layout_graph if layout_graph is not None else f"[0:v]{vf}[vout]"
        video_label = "[vout]"
        if badge_info is not None:
            # Badge di bawah caption; posisi tengah atas dalam area aman TikTok/Reels/Shorts.
            graph += f";{video_label}[1:v]overlay=(W-w)/2:{badge_info[1]}[vbadge]"
            video_label = "[vbadge]"
        if ass_filter_path is not None:
            graph += f";{video_label}ass=filename='{ass_filter_path}'[vfinal]"
            video_label = "[vfinal]"

        cmd.extend([
            "-filter_complex", graph,
            "-map", video_label,
            "-map", "0:a?",
        ])

    cmd.extend([
        "-t",
        str(duration),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(out),
    ])

    try:
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True
        )

    except subprocess.CalledProcessError as e:
        print("FFMPEG ERROR:")
        print(e.stderr)

        raise HTTPException(
            500,
            f"FFmpeg failed: {e.stderr[-2000:]}"
        )

    response = {
        "file": f"/files/{out.name}"
    }
    if caption_style_obj is not None and ass_path is not None:
        font_warning = captions.check_font_fallback(result.stderr, caption_style_obj["font"])
        if font_warning:
            response["caption_warning"] = font_warning
    if layout_plan is not None:
        response["layout_plan"] = layout_plan
    if facecam_info is not None:
        response["facecam"] = facecam_info
    if badge_warning:
        response["badge_warning"] = badge_warning

    # Salinan ke folder simpan (kegagalan di sini tidak membatalkan render).
    try:
        output_settings = savedir.load_settings()
        want_copy = req.save_copy if req.save_copy is not None else output_settings["save_copy"]
        if want_copy:
            if not output_settings["output_dir"]:
                raise savedir.OutputError("Folder simpan belum diatur.")
            saved = savedir.copy_render(
                out, output_settings["output_dir"], req.output_name or out.stem
            )
            response["saved_path"] = str(saved)
    except savedir.OutputError as e:
        response["save_error"] = str(e)
    except Exception as e:
        print(f"[savedir] gagal menyimpan salinan: {type(e).__name__}: {e}")
        response["save_error"] = "Gagal menyimpan salinan ke folder simpan."
    return response

from fastapi.staticfiles import StaticFiles
from . import obs_recordings, screen_capture
# Football Highlights (fitur terpisah). Kegagalan memuatnya tidak boleh mengganggu fitur podcast.
try:
    try:
        from . import football_api
    except ImportError:
        import football_api
    football_api.configure(
        app,
        videos_dir=VIDEOS,
        renders_dir=RENDERS,
        download_video=download_video,
        receive_upload=receive_upload,
        probe_video=probe_video,
        transcribe_video=transcribe_video,
        find_source=_find_source,
        savedir=savedir,
    )
except Exception as football_error:  # pragma: no cover
    print(f"[football] fitur Football Highlights tidak dimuat: {type(football_error).__name__}: {football_error}")

@app.get("/api/obs/recordings")
def obs_list():
    return {
        "dir": str(obs_recordings.recordings_dir()),
        "captures_dir": str(obs_recordings.CAPTURES),
        "items": obs_recordings.list_recordings(),
    }


class CaptureStartRequest(BaseModel):
    window_id: int
    title: str = ""
    app: str = ""


@app.get("/api/capture/windows")
def capture_windows():
    try:
        return {"items": screen_capture.list_windows()}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/capture/start")
def capture_start(req: CaptureStartRequest):
    if not 0 < req.window_id < 2**32:
        raise HTTPException(status_code=400, detail="Window tidak valid.")
    try:
        return screen_capture.start(req.window_id, req.title, req.app)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/capture/{capture_id}")
def capture_status(capture_id: str):
    if not re.fullmatch(r"capture_\d{8}_\d{6}", capture_id):
        raise HTTPException(status_code=400, detail="ID rekaman tidak valid.")
    info = screen_capture.status(capture_id)
    if info is None:
        raise HTTPException(status_code=404, detail="Rekaman tidak ditemukan.")
    return info


@app.post("/api/capture/{capture_id}/stop")
def capture_stop(capture_id: str):
    if not re.fullmatch(r"capture_\d{8}_\d{6}", capture_id):
        raise HTTPException(status_code=400, detail="ID rekaman tidak valid.")
    info = screen_capture.stop(capture_id)
    if info is None:
        raise HTTPException(status_code=404, detail="Rekaman tidak ditemukan.")
    return info


@app.get("/api/obs/recordings/{name}/media")
def obs_media(name: str):
    try:
        path = obs_recordings.resolve(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return FileResponse(path)


class ObsClipRequest(BaseModel):
    name: str
    start: float
    end: float
    audio_offset: float = 0.0


@app.post("/api/obs/clip")
def obs_clip(req: ObsClipRequest):
    RENDERS.mkdir(parents=True, exist_ok=True)
    out = RENDERS / f"obs_{obs_recordings.safe_stem(req.name)}_{int(time.time())}.mp4"
    try:
        info = obs_recordings.cut(req.name, req.start, req.end, out, audio_offset=req.audio_offset)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=str(exc))
    return {"file": f"/files/{out.name}", **info}


class ShiftAudioRequest(BaseModel):
    name: str
    offset: float


@app.post("/api/obs/shift-audio")
def obs_shift_audio(req: ShiftAudioRequest):
    if req.offset == 0:
        raise HTTPException(status_code=400, detail="Geser audio tidak boleh nol.")
    RENDERS.mkdir(parents=True, exist_ok=True)
    base = obs_recordings.safe_stem(req.name)
    sign = "maju" if req.offset < 0 else "tunda"
    out = RENDERS / f"{base}_audio_{sign}{abs(req.offset):.2f}s.mp4"
    try:
        info = obs_recordings.shift_audio(req.name, req.offset, out)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        out.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=str(exc))
    return {"file": f"/files/{out.name}", "name": out.name, **info}


class RecordingRenderRequest(BaseModel):
    name: str
    start: float
    end: float
    caption: bool = True
    caption_template: str = "classic"
    layout: str = "blur_landscape"
    layout_params: dict | None = None
    output_name: str | None = None
    save_copy: bool | None = None
    # Kode bahasa Whisper ("id", "en", ...). None/"auto" = deteksi otomatis.
    language: str | None = None
    # Watermark "Source video" (ikon YouTube + teks) di tengah atas. Kosong = tanpa badge.
    source_label: str | None = None
    source_icon: bool = True


def _render_recording_range(cut, req):
    """Potong rentang rekaman, transkrip, lalu jalankan pipeline render yang sama dengan klip biasa."""
    if req.start < 0 or req.end <= req.start:
        raise HTTPException(400, "Rentang klip tidak valid.")
    if req.end - req.start > 3600:
        raise HTTPException(400, "Klip maksimal 60 menit.")
    if req.layout not in {"center", "blur_landscape", "talking_head", "gaming_custom",
                          "multicam_auto", "split_two", "media_share",
                          "media_share_auto"}:
        raise HTTPException(400, "Layout tidak didukung untuk rekaman.")
    if req.layout == "gaming_custom":
        try:
            layouts.custom_heights((req.layout_params or {}).get("ratio"))
            for key in ("gameplay", "facecam"):
                layouts._region(req.layout_params or {}, key, None)
        except layouts.LayoutError as exc:
            raise HTTPException(400, str(exc))
    if req.layout == "media_share":
        try:
            layouts.media_heights((req.layout_params or {}).get("ratio"))
            for key in ("media", "face"):
                layouts._region(req.layout_params or {}, key, None)
        except layouts.LayoutError as exc:
            raise HTTPException(400, str(exc))
    if req.layout == "media_share_auto":
        try:
            layouts.media_heights((req.layout_params or {}).get("ratio"))
            layouts._region(req.layout_params or {}, "face", None)
            media = (req.layout_params or {}).get("media")
            if media is not None:
                layouts._region(req.layout_params or {}, "media", None)
        except layouts.LayoutError as exc:
            raise HTTPException(400, str(exc))
    try:
        style = captions.template_style(req.caption_template or "classic") if req.caption else None
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    job_id = f"rec_{uuid.uuid4().hex[:10]}"
    job_dir = VIDEOS / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    source = job_dir / "source.mp4"
    try:
        try:
            cut(source)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc))
        try:
            info = probe_video(source)
        except ValueError as exc:
            raise HTTPException(400, f"Rekaman tidak bisa dibaca: {exc}")
        duration = info["duration"]

        try:
            transcript = transcribe_video(source, resolve_language(req.language))
        except HTTPException:
            raise
        except Exception as exc:  # transkripsi gagal tidak membatalkan render
            print(f"[rec-render] transkripsi gagal: {type(exc).__name__}: {exc}")
            transcript = {"segments": [], "language": None, "language_source": "none",
                          "language_confidence": 0.0, "language_votes": []}

        (job_dir / "analysis.json").write_text(
            json.dumps({
                "segments": transcript.get("segments") or [],
                "language": transcript.get("language"),
                "language_source": transcript.get("language_source"),
                "language_confidence": transcript.get("language_confidence"),
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        payload = RenderRequest(
            job_id=job_id,
            start=0.0,
            end=duration,
            caption=req.caption,
            layout=req.layout,
            layout_params=req.layout_params,
            caption_style=style,
            save_copy=req.save_copy,
            output_name=req.output_name,
            source_label=(req.source_label or "").strip() or None,
            source_icon=req.source_icon,
        )
        result = render(payload)
        result.update({
            "duration": round(duration, 2),
            "language": transcript.get("language"),
            "segment_count": len(transcript.get("segments") or []),
        })
        return result
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


@app.post("/api/obs/render")
def obs_render(req: RecordingRenderRequest):
    try:
        obs_recordings.resolve(req.name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    def cut(out):
        obs_recordings.cut(req.name, req.start, req.end, out)

    return _render_recording_range(cut, req)


class SaveRenderRequest(BaseModel):
    file: str
    name: str | None = None


@app.post("/api/renders/save")
def save_render(req: SaveRenderRequest):
    """Salin file hasil render yang sudah ada ke folder output (tanpa render ulang)."""
    raw = (req.file or "").strip()
    if raw.startswith("/files/"):
        raw = raw[len("/files/"):]
    name = Path(raw).name
    if not name or name != raw or not name.lower().endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Nama file hasil render tidak valid.")
    root = RENDERS.resolve()
    candidate = (root / name).resolve()
    if candidate.parent != root or not candidate.is_file():
        raise HTTPException(status_code=404, detail="File hasil render tidak ditemukan.")

    settings = savedir.load_settings()
    if not settings["output_dir"]:
        raise HTTPException(status_code=400, detail="Folder simpan belum diatur.")
    try:
        saved = savedir.copy_render(candidate, settings["output_dir"], req.name or candidate.stem)
    except savedir.OutputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"file": f"/files/{candidate.name}", "saved_path": str(saved)}

@app.get("/api/recording-info")
def recording_info(name: str):
    try:
        path = obs_recordings.resolve(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return _source_size(path, obs_recordings.duration_of(name) or 0)


@app.get("/api/recording-frame")
def recording_frame(name: str, t: float = 0.0, w: int = 960):
    try:
        path = obs_recordings.resolve(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return _grab_jpeg(path, t, w)


@app.get("/api/recording-media-plan")
def recording_media_plan(name: str, start: float = 0.0, end: float = 0.0,
                         step: float = 2.0, min_segment: float = 3.0,
                         previews: int = 4):
    """Deteksi area jendela mediashare sepanjang rentang (untuk pratinjau di UI).

    Tidak merender apa pun; hanya mengembalikan segmen area + beberapa frame
    contoh yang kotaknya sudah digambar supaya hasil deteksi bisa diperiksa.
    """
    try:
        path = obs_recordings.resolve(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    start = max(0.0, float(start))
    total = obs_recordings.duration_of(name) or 0.0
    end = float(end) if end and end > start else total
    if total:
        end = min(end, total)
    if end <= start:
        raise HTTPException(status_code=400, detail="Rentang klip tidak valid.")
    if end - start > 3600:
        raise HTTPException(status_code=400, detail="Klip maksimal 60 menit.")

    params = {"step": step, "min_segment": min_segment}
    try:
        segments = mediashare.track(
            path, start, end - start, _ffmpeg_for_analysis(), params
        )
    except layouts.LayoutError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        print(f"[mediashare] deteksi gagal: {type(exc).__name__}: {exc}")
        raise HTTPException(status_code=500, detail="Deteksi area mediashare gagal.")

    result = {
        "start": round(start, 2),
        "end": round(end, 2),
        "tracked": bool(segments),
        "segments": [
            {
                "start": seg["start"],
                "end": seg["end"],
                "duration": round(seg["end"] - seg["start"], 2),
                "region": seg["region"],
                "detected": bool(seg.get("detected")),
            }
            for seg in segments
        ],
        "previews": [],
    }

    limit = max(1, min(int(previews or 1), 6))
    if segments and limit:
        picked = segments if len(segments) <= limit else [
            segments[int(round(i * (len(segments) - 1) / (limit - 1)))]
            for i in range(limit)
        ]
        items = [
            {"t": (seg["start"] + seg["end"]) / 2, "region": seg["region"]}
            for seg in picked
        ]
        try:
            result["previews"] = mediashare.preview(
                _ffmpeg_for_analysis(), path, start, end - start, items
            )
        except Exception as exc:
            print(f"[mediashare] pratinjau gagal: {type(exc).__name__}: {exc}")
    return result


app.mount("/files", StaticFiles(directory=str(RENDERS)), name="files")
