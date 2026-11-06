"""Football Highlights — analisis audio: lonjakan penonton + petunjuk dari komentator (Whisper).

Whisper hanyalah sinyal pendukung: kata "gol" atau sorakan saja tidak membuktikan bahwa gol terjadi.
"""

import re
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
HOP = 0.5                         # detik per sampel linimasa


# ------------------------------------------------------------------ energi & karakter suara
def energy_profile(pcm_path, hop=HOP, sample_rate=SAMPLE_RATE):
    """RMS (dB) dan spectral flatness per `hop` detik dari PCM mentah int16 mono."""
    data = np.memmap(pcm_path, dtype=np.int16, mode="r")
    size = int(hop * sample_rate)
    frames = len(data) // size
    if frames < 4:
        return {"rms_db": np.zeros(0), "flatness": np.zeros(0), "hop": hop}
    rms_db = np.empty(frames, np.float32)
    flat = np.empty(frames, np.float32)
    window = np.hanning(size).astype(np.float32)
    lo, hi = int(100 * size / sample_rate), int(7000 * size / sample_rate)
    block = 1500
    for start in range(0, frames, block):
        stop = min(frames, start + block)
        chunk = np.asarray(data[start * size: stop * size], dtype=np.float32).reshape(stop - start, size) / 32768.0
        rms = np.sqrt(np.mean(chunk ** 2, axis=1))
        rms_db[start:stop] = 20.0 * np.log10(rms + 1e-6)
        mag = np.abs(np.fft.rfft(chunk * window, axis=1))[:, lo:hi] + 1e-9
        flat[start:stop] = np.exp(np.mean(np.log(mag), axis=1)) / np.mean(mag, axis=1)
    return {"rms_db": rms_db, "flatness": flat, "hop": hop}


def _rolling_median(values, window):
    n = len(values)
    if n == 0:
        return values.copy()
    window = max(3, min(window, n | 1))
    pad = window // 2
    padded = np.pad(values.astype(np.float32), pad, mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, window)
    return np.median(view, axis=1)[:n]


def robust_z(values, window_s=90.0, hop=HOP, floor=2.5):
    """Skor-z terhadap median bergulir (tahan lonjakan). `floor` mencegah pembagian oleh derau sangat kecil."""
    values = np.asarray(values, dtype=np.float32)
    if len(values) == 0:
        return values
    window = int(window_s / hop) | 1
    base = _rolling_median(values, window)
    mad = _rolling_median(np.abs(values - base), window) * 1.4826
    return (values - base) / np.maximum(mad, floor)


def crowd_signal(profile):
    """audio_z (lonjakan relatif) dan flatness ternormalisasi (sorak penonton = bising lebar, bukan ucapan)."""
    z = robust_z(profile["rms_db"], floor=2.5)
    flat = np.clip((np.asarray(profile["flatness"]) - 0.08) / 0.45, 0.0, 1.0)
    return z, flat


# ------------------------------------------------------------------ peluit wasit
WHISTLE_BAND = (2700.0, 4600.0)   # nada peluit: sempit dan stabil, di atas suara komentator
WHISTLE_MIN_CREST = 12.0
WHISTLE_MIN_RMS = 0.03
WHISTLE_MIN_DURATION = 0.20


def whistle_profile(pcm_path, sample_rate=SAMPLE_RATE, n_fft=2048, hop_samples=160):
    """Frekuensi puncak, ketajaman nada (crest) dan RMS tiap 10 ms pada pita peluit."""
    data = np.memmap(pcm_path, dtype=np.int16, mode="r")
    frames = (len(data) - n_fft) // hop_samples
    if frames < 4:
        return None
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
    band = np.nonzero((freqs >= WHISTLE_BAND[0]) & (freqs <= WHISTLE_BAND[1]))[0]
    if len(band) < 4:
        return None
    band_freqs = freqs[band]
    window = np.hanning(n_fft).astype(np.float32)
    peak = np.empty(frames, np.float32)
    crest = np.empty(frames, np.float32)
    rms = np.empty(frames, np.float32)
    block = 3000
    for start in range(0, frames, block):
        stop = min(frames, start + block)
        idx = (np.arange(start, stop)[:, None] * hop_samples) + np.arange(n_fft)[None, :]
        chunk = np.asarray(data[idx], dtype=np.float32) / 32768.0
        rms[start:stop] = np.sqrt(np.mean(chunk ** 2, axis=1))
        mag = np.abs(np.fft.rfft(chunk * window, axis=1))[:, band]
        peak[start:stop] = band_freqs[np.argmax(mag, axis=1)]
        crest[start:stop] = mag.max(axis=1) / (mag.mean(axis=1) + 1e-9)
    return {"peak": peak, "crest": crest, "rms": rms, "hop": hop_samples / sample_rate}


def whistle_candidates(profile, min_crest=WHISTLE_MIN_CREST, min_rms=WHISTLE_MIN_RMS,
                       min_duration=WHISTLE_MIN_DURATION, max_drift=120.0, gap=0.12):
    """Segmen nada sempit yang bertahan >= 0,2 dtk: ciri peluit wasit (bukan sorak/komentator)."""
    if not profile:
        return []
    hop = float(profile["hop"])
    peak, crest, rms = profile["peak"], profile["crest"], profile["rms"]
    idx = np.nonzero((crest > min_crest) & (rms > min_rms))[0]
    out = []
    if not len(idx):
        return out

    def flush(a, b):
        if (b - a + 1) * hop < min_duration:
            return
        out.append({"time": round(float(a) * hop, 2), "end": round(float(b + 1) * hop, 2),
                    "freq": int(round(float(np.median(peak[a:b + 1])))),
                    "crest": round(float(crest[a:b + 1].max()), 1),
                    "rms": round(float(rms[a:b + 1].max()), 3)})

    start = prev = int(idx[0])
    ref = float(peak[start])
    for i in idx[1:]:
        i = int(i)
        if (i - prev) * hop <= gap and abs(float(peak[i]) - ref) <= max_drift:
            prev = i
            ref = 0.7 * ref + 0.3 * float(peak[i])
        else:
            flush(start, prev)
            start = prev = i
            ref = float(peak[i])
    flush(start, prev)
    for seg in out:
        dur = max(0.05, seg["end"] - seg["time"])
        seg["confidence"] = round(min(1.0, (seg["crest"] / 24.0) * min(1.0, dur / 0.3)), 2)
    return out


def _presence_runs(mask, step):
    """Rentang (aktif, mulai, selesai) dari array boolean."""
    runs, start = [], 0
    for i in range(1, len(mask) + 1):
        if i == len(mask) or bool(mask[i]) != bool(mask[start]):
            runs.append((bool(mask[start]), start * step, i * step))
            start = i
    return runs


def match_whistles(candidates, present=None, step=HOP, duration=None):
    """Peluit kick-off (awal pertandingan) dan peluit selesai babak 2 (akhir pertandingan).

    Penanda waktu diambil dari papan skor: kemunculan pertama = dekat kick-off, hilang terakhir = dekat
    peluit panjang. Tanpa papan skor dipakai awal/akhir durasi video.
    """
    cands = sorted(candidates or [], key=lambda c: float(c["time"]))
    if not cands:
        return []
    anchor_start = anchor_end = None
    from_presence = False
    if present is not None and len(present):
        runs = _presence_runs(np.asarray(present, dtype=bool), float(step))
        long_runs = [(a, b) for on, a, b in runs if on and (b - a) >= 3.0]
        if long_runs:
            anchor_start, anchor_end = long_runs[0][0], long_runs[-1][1]
            from_presence = True
    if anchor_start is None:
        anchor_start = min(120.0, cands[0]["time"]) if duration is None else min(120.0, float(duration) * 0.05)
    if anchor_end is None:
        anchor_end = cands[-1]["time"] if duration is None else float(duration) - 20.0

    kick_pool = [c for c in cands if anchor_start - 60.0 <= float(c["time"]) <= anchor_start + 20.0]
    kick = max(kick_pool, key=lambda c: float(c.get("confidence", 0)) - 0.03 * abs(float(c["time"]) - anchor_start)) if kick_pool else None

    full_pool = [c for c in cands if anchor_end - 90.0 <= float(c["time"]) <= anchor_end + 30.0]
    full = None
    if full_pool:
        best = max(float(c.get("confidence", 0)) for c in full_pool)
        strong = [c for c in full_pool if float(c.get("confidence", 0)) >= 0.6 * best]
        full = max(strong, key=lambda c: float(c["time"]))                    # peluit panjang = yang terakhir terdengar

    # Peluit bisa tenggelam oleh sorakan. Kalau tidak terdengar tetapi papan skor jelas, pakai
    # batas kemunculannya sebagai perkiraan awal/akhir pertandingan supaya highlight tetap lengkap.
    if kick is None and from_presence:
        kick = {"time": round(float(anchor_start), 2), "end": round(float(anchor_start), 2), "freq": None,
                "crest": 0.0, "rms": 0.0, "confidence": 0.0}
    if full is None and from_presence:
        full = {"time": round(float(anchor_end), 2), "end": round(float(anchor_end), 2), "freq": None,
                "crest": 0.0, "rms": 0.0, "confidence": 0.0}

    out = []
    if kick:
        synthetic = kick.get("crest", 0.0) <= 0.0
        out.append({**kick, "category": "kickoff", "synthetic": synthetic,
                    "label": "Kick-off (perkiraan)" if synthetic else "Pluit kick-off"})
    if full and (not kick or abs(float(full["time"]) - float(kick["time"])) > 1.0):
        synthetic = full.get("crest", 0.0) <= 0.0
        out.append({**full, "category": "fulltime", "synthetic": synthetic,
                    "label": "Akhir pertandingan (perkiraan)" if synthetic else "Pluit selesai babak 2"})
    return out


# ------------------------------------------------------------------ komentator
KEYWORDS = {
    "goal": [(r"\bg+o{2,}l+\b", 3.0), (r"\bgol\b", 2.0), (r"\bgoal\b", 2.0), (r"mencetak gol", 3.0), (r"membobol", 3.0),
             (r"menyamakan kedudukan", 2.0), (r"\bunggul\b", 1.0), (r"gawang (?:lawan )?bergetar", 3.0)],
    "penalty": [(r"\bpenalti\b", 3.0), (r"\bpinalti\b", 3.0), (r"\bpenalty\b", 3.0), (r"titik putih", 3.0)],
    "red_card": [(r"kartu merah", 3.0), (r"red card", 3.0), (r"\bdiusir\b", 3.0)],
    "foul": [(r"kartu kuning", 2.0), (r"yellow card", 2.0), (r"pelanggaran", 1.5), (r"dilanggar", 1.5), (r"handball", 1.5)],
    "save": [(r"penyelamatan", 2.5), (r"menyelamatkan", 2.5), (r"diselamatkan", 2.5), (r"\bditepis\b", 2.5), (r"\bmenepis\b", 2.5),
             (r"\btepis\b", 2.5), (r"\bsave\b", 2.0), (r"\bkiper\b", 1.0)],
    "chance": [(r"peluang", 2.0), (r"\bnyaris\b", 2.5), (r"\bhampir\b", 1.5), (r"\bmelebar\b", 2.0), (r"mistar", 2.5),
               (r"\btiang\b", 2.5), (r"membentur", 2.0), (r"\btipis\b", 1.5), (r"sedikit lagi", 2.0)],
    "shot": [(r"tendangan", 1.5), (r"tembakan", 1.5), (r"sepakan", 1.5), (r"\bmenembak\b", 1.5), (r"\bshot\b", 1.5)],
    "skill": [(r"dribel", 2.0), (r"dribbling", 2.0), (r"menggocek", 2.0), (r"gocekan", 2.0), (r"tipuan", 2.0), (r"\bskill\b", 2.0), (r"nutmeg", 2.0)],
    "counter": [(r"serangan balik", 2.5), (r"counter", 2.0)],
    "corner": [(r"\bkorner\b", 1.5), (r"tendangan sudut", 1.5), (r"\bcorner\b", 1.5)],
    "offside": [(r"\boffside\b", 2.0), (r"off side", 2.0), (r"\bofsaid\b", 2.0)],
}
# "gol" yang dinegasikan atau hanya kemungkinan bukan bukti gol
_NEGATED_GOAL = re.compile(
    r"(?:nyaris|hampir|belum|bukan|gagal|batal|tanpa|tidak jadi|hampir saja|nyaris saja|peluang|kans|dianulir|dibatalkan)\s+(?:\w+\s+){0,2}(?:gol|goal)"
    r"|(?:gol|goal)\s+(?:itu\s+)?(?:dianulir|dibatalkan|tidak sah|ditolak)"
)
_COMPILED = {cat: [(re.compile(pat), weight) for pat, weight in items] for cat, items in KEYWORDS.items()}


def analyze_commentary(segments):
    """Petunjuk dari transkrip: daftar {t, end, category, weight, text}. Satu segmen bisa menghasilkan beberapa kategori."""
    hits = []
    for seg in segments or []:
        try:
            start, end = float(seg["start"]), float(seg["end"])
        except (KeyError, TypeError, ValueError):
            continue
        text = str(seg.get("text", ""))
        low = re.sub(r"[^\w\s]", " ", text.lower())
        excited = 0.5 if "!" in text else 0.0
        near_miss = bool(_NEGATED_GOAL.search(low))
        for category, patterns in _COMPILED.items():
            if category == "goal" and near_miss:
                continue                                           # "hampir gol", "gol dianulir", "peluang gol": bukan gol
            best = 0.0
            for pattern, weight in patterns:
                if pattern.search(low):
                    best = max(best, weight)
            if best > 0:
                hits.append({"t": round(start, 2), "end": round(end, 2), "category": category,
                             "weight": round(best + excited, 2), "text": text.strip()[:140]})
    return hits


def commentary_windows(audio_z, hop, duration, max_windows=45, before=16.0, after=10.0, min_z=3.0, extra_times=(), relative_min_z=1.5):
    """Jendela [mulai, selesai] yang dikirim ke Whisper.

    Dipilih secara RELATIF: selalu mencakup N momen teratas (N ~ durasi/90 dtk, 6..max_windows) selama
    cukup menonjol, ditambah semua lonjakan kuat (z >= min_z). Dengan begitu audio yang sudah dinormalkan
    (sorakan datar, mis. banyak video YouTube) tetap didengarkan di momen terbaiknya, bukan dilewati
    karena ambang mutlak. extra_times: waktu pasti (mis. perubahan skor) yang ikut didengarkan.
    """
    z = np.asarray(audio_z)
    chosen = []
    target = int(min(max(duration / 90.0, 6), max_windows))
    if len(z):
        for idx in np.argsort(-z):
            if len(chosen) >= max_windows or z[idx] < relative_min_z:
                break
            if len(chosen) >= target and z[idx] < min_z:
                break
            t = idx * hop
            if all(abs(t - c) > 15.0 for c in chosen):
                chosen.append(t)
    windows = sorted((max(0.0, t - before), min(duration, t + after)) for t in chosen)
    for t in extra_times or []:                                        # perubahan skor: dengarkan komentar sebelum/sesudahnya
        windows.append((max(0.0, t - 28.0), min(duration, t + 6.0)))
    windows.sort()
    merged = []
    for a_, b_ in windows:
        if merged and a_ <= merged[-1][1] + 1.0:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b_))
        else:
            merged.append((a_, b_))
    return merged


def full_windows(duration, chunk=300.0, overlap=3.0):
    """Seluruh pertandingan dalam potongan ~5 menit (tumpang tindih tipis agar kalimat di batas tidak terpotong)."""
    windows, start = [], 0.0
    while start < duration - 1.0:
        end = min(duration, start + chunk)
        windows.append((max(0.0, start - (overlap if start else 0.0)), end))
        start = end
    return windows


def transcribe_windows(pcm_path, windows, language, transcribe, workdir, write_wav, progress=None):
    """Whisper hanya pada jendela terpilih. transcribe(path, language) -> {'segments': [...]}. Gagal per jendela dilewati."""
    segments, failures = [], 0
    workdir = Path(workdir)
    for i, (start, end) in enumerate(windows):
        wav = workdir / f"football_win_{i}.wav"
        try:
            write_wav(pcm_path, start, end, wav)
            result = transcribe(str(wav), language)
            for seg in result.get("segments", []):
                segments.append({"start": float(seg["start"]) + start, "end": float(seg["end"]) + start, "text": str(seg.get("text", ""))})
        except Exception as exc:  # satu jendela gagal tidak membatalkan yang lain
            failures += 1
            print(f"[football] komentar jendela {i} dilewati: {type(exc).__name__}: {exc}")
        finally:
            wav.unlink(missing_ok=True)
        if progress:
            progress((i + 1) / max(len(windows), 1))
    return segments, failures
