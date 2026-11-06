"""Football Highlights — scoring, deduplikasi replay, batas klip, dan pemilihan.

PENTING: bobot dan ambang di bawah adalah nilai awal yang BELUM dikalibrasi pada pertandingan nyata.
Ubah lewat backend/football_config.json (hanya kunci yang ingin diganti) setelah diuji.

Event Confidence (keyakinan event benar-benar terjadi) dan Highlight Score (daya tarik klip)
sengaja dihitung terpisah: skor tinggi BUKAN bukti bahwa event terjadi.
"""

import copy
import json
from pathlib import Path

import numpy as np

CATEGORY_LABELS = {
    "goal": "Gol", "penalty": "Penalti", "red_card": "Kartu merah", "chance": "Peluang emas",
    "save": "Penyelamatan kiper", "shot": "Tembakan", "skill": "Skill / dribel", "counter": "Serangan balik",
    "foul": "Pelanggaran / kartu", "corner": "Tendangan sudut", "offside": "Offside",
    "big_moment": "Momen besar (belum terverifikasi)", "action": "Aksi menarik",
}

DEFAULT_CONFIG = {
    # H = 0.35E + 0.20A + 0.15C + 0.15V + 0.10R + 0.05Q   (semua komponen 0-100)
    "weights": {"E": 0.35, "A": 0.20, "C": 0.15, "V": 0.15, "R": 0.10, "Q": 0.05},
    # E: pentingnya jenis event
    "importance": {"goal": 100, "penalty": 90, "red_card": 88, "chance": 75, "save": 72, "counter": 55,
                   "shot": 50, "skill": 50, "big_moment": 60, "foul": 35, "corner": 30, "offside": 25, "action": 40},
    "bands": {"priority": 85, "strong": 70, "extra": 50},
    # mode pemilihan: ambang Highlight Score & Event Confidence minimum
    "modes": {"strict": {"min_h": 70, "min_conf": 60}, "balanced": {"min_h": 58, "min_conf": 45}, "many": {"min_h": 50, "min_conf": 35}},
    "default_mode": "balanced",
    # aksi langsung di lapangan: ambang confidence diturunkan sedikit (gol/penalti/kartu tidak terpengaruh)
    "live_action": {"categories": ["shot", "chance", "save", "skill", "counter"], "min_conf_drop": 10},
    "verified_goal_floor": 85,            # gol terverifikasi papan skor: H minimal ini walau audio buruk
    # batas klip per kategori: pre (detik sebelum awal sorak), post (min/maks setelah), min/maks durasi
    "boundaries": {
        "goal": {"pre": 14, "post_min": 10, "post_max": 20, "min": 15, "max": 35},
        "penalty": {"pre": 12, "post_min": 10, "post_max": 18, "min": 15, "max": 40},
        "red_card": {"pre": 8, "post_min": 8, "post_max": 16, "min": 10, "max": 30},
        "foul": {"pre": 7, "post_min": 6, "post_max": 12, "min": 10, "max": 30},
        "chance": {"pre": 9, "post_min": 5, "post_max": 10, "min": 10, "max": 25},
        "save": {"pre": 8, "post_min": 4, "post_max": 9, "min": 10, "max": 25},
        "shot": {"pre": 7, "post_min": 4, "post_max": 8, "min": 8, "max": 20},
        "skill": {"pre": 6, "post_min": 4, "post_max": 8, "min": 8, "max": 20},
        "counter": {"pre": 12, "post_min": 5, "post_max": 10, "min": 12, "max": 30},
        "corner": {"pre": 6, "post_min": 5, "post_max": 9, "min": 8, "max": 20},
        "offside": {"pre": 6, "post_min": 4, "post_max": 8, "min": 8, "max": 18},
        "big_moment": {"pre": 12, "post_min": 8, "post_max": 18, "min": 15, "max": 35},
        "action": {"pre": 7, "post_min": 4, "post_max": 8, "min": 8, "max": 20},
    },
    "detect": {
        "peak_min": 0.28, "peak_distance_s": 10.0, "merge_gap_s": 15.0, "onset_z": 1.5, "offset_z": 1.2,
        "roar_min_z": 3.0, "board_window_after_s": 75.0, "excite_weights": {"audio": 0.60, "visual": 0.15, "commentary": 0.25},
        "sensitivity": 1.0,
    },
}

# Sensitivitas deteksi: pengali untuk ambang puncak/sorakan. Lebih tinggi = lebih banyak kandidat (lebih banyak yang perlu ditinjau).
SENSITIVITY_LEVELS = {"low": 0.8, "normal": 1.0, "high": 1.5, "max": 2.2}
SENSITIVITY_LABELS = {"low": "Rendah", "normal": "Normal", "high": "Tinggi", "max": "Sangat tinggi"}

CONFIG_FILE = Path(__file__).resolve().parent / "football_config.json"


def _merge(base, override):
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        elif key in base:
            base[key] = value
    return base


def load_config(path=None):
    """DEFAULT_CONFIG + (opsional) football_config.json. Kunci tak dikenal/rusak diabaikan."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    file = Path(path) if path else CONFIG_FILE
    try:
        override = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(override, dict):
            _merge(cfg, override)
    except (OSError, ValueError):
        pass
    return cfg


def _clip01(x):
    return float(min(max(x, 0.0), 1.0))


def _slice(arr, a, b, step):
    if arr is None or len(arr) == 0:
        return np.zeros(0)
    i, j = max(0, int(a / step)), max(0, int(np.ceil(b / step)))
    return np.asarray(arr[i:j])


# ------------------------------------------------------------------ komponen skor
def components(ev, sig, cfg):
    """E, A, C, V, R, Q (0-100) untuk satu event."""
    step = sig["step"]
    onset, peak, offset = ev["onset"], ev["time"], ev["offset"]
    cat = ev["category"]
    E = float(cfg["importance"].get(cat, 40))

    mz = _slice(sig.get("motion_z"), onset - 8, onset + 3, step)
    cuts = _slice(sig.get("cut"), onset - 8, onset + 12, step)
    motion_part = _clip01((float(mz.mean()) if len(mz) else 0.0) / 3.0)
    cut_part = _clip01((float(cuts.sum()) if len(cuts) else 0.0) / 3.0)
    A = 100.0 * (0.7 * motion_part + 0.3 * cut_part)

    z_peak = float(ev["evidence_data"].get("z_peak", 0.0))
    kw = max([w for w in ev["evidence_data"].get("keywords", {}).values()] or [0.0])
    C = 100.0 * (0.65 * _clip01(z_peak / 8.0) + 0.35 * _clip01(kw / 4.0))

    green = _slice(sig.get("green"), onset - 6, onset + 2, step)
    present = _slice(sig.get("present"), onset - 6, onset + 2, step)
    pitch_share = float((green >= 0.25).mean()) if len(green) else 0.0
    live_share = float(present.mean()) if len(present) else 0.5
    V = 100.0 * (0.7 * pitch_share + 0.3 * live_share)

    roar_s = max(offset - onset, 0.0)
    cuts_after = _slice(sig.get("cut"), onset, onset + 14, step)
    R = 100.0 * (0.4 * (1.0 if ev["evidence_data"].get("reaction") else 0.0) + 0.3 * _clip01(roar_s / 10.0)
                 + 0.3 * _clip01((float(cuts_after.sum()) if len(cuts_after) else 0.0) / 3.0))

    lead = _slice(sig.get("green"), ev["start"], onset, step)
    lead_ok = float((lead >= 0.25).mean()) if len(lead) else 0.0
    payoff = 1.0 if ev["end"] >= offset - 0.01 else 0.0
    Q = 100.0 * (0.35 * lead_ok + 0.50 * payoff + 0.15 * (1.0 if ev.get("snapped") else 0.0))
    return {k: round(v, 1) for k, v in (("E", E), ("A", A), ("C", C), ("V", V), ("R", R), ("Q", Q))}


def highlight_score(comp, cfg, category=None, verified_goal=False):
    w = cfg["weights"]
    h = sum(w[k] * comp[k] for k in ("E", "A", "C", "V", "R", "Q"))
    if verified_goal:
        h = max(h, float(cfg["verified_goal_floor"]))
    return round(min(h, 100.0), 1)


def band(h, cfg):
    b = cfg["bands"]
    return "priority" if h >= b["priority"] else "strong" if h >= b["strong"] else "extra" if h >= b["extra"] else "weak"


# ------------------------------------------------------------------ batas klip
def boundaries(ev, sig, cfg, duration):
    """Mulai/akhir mengikuti konteks aksi (awal sorak, selebrasi), lalu menempel ke pergantian kamera terdekat."""
    spec = cfg["boundaries"].get(ev["category"], cfg["boundaries"]["action"])
    step = sig["step"]
    onset, offset = ev["onset"], ev["offset"]
    start = onset - spec["pre"]
    end = max(onset + spec["post_min"], min(offset + 2.0, onset + spec["post_max"]))
    cut = sig.get("cut")
    cut_times = (np.nonzero(cut)[0] * step) if cut is not None and len(cut) else np.zeros(0)
    snapped = False
    if len(cut_times):
        near = cut_times[(cut_times >= start - 3.0) & (cut_times <= start + 1.5)]
        if len(near):
            start = float(near[np.argmin(np.abs(near - start))]); snapped = True
        near = cut_times[(cut_times >= end - 1.5) & (cut_times <= end + 3.0)]
        if len(near):
            cand = float(near[np.argmin(np.abs(near - end))])
            if cand >= offset - 0.5:                                    # jangan memotong payoff
                end = cand; snapped = True
    start, end = max(0.0, start), min(float(duration), end)
    if end - start < spec["min"]:                                      # perpanjang ke akhir (payoff), lalu ke awal
        end = min(float(duration), start + spec["min"])
        if end - start < spec["min"]:
            start = max(0.0, end - spec["min"])
    if end - start > spec["max"]:                                      # pangkas awal (build-up), payoff dipertahankan
        start = end - spec["max"]
    return round(start, 2), round(end, 2), snapped


# ------------------------------------------------------------------ replay, skor, seleksi
def attach_replays(events, absent, max_after=120.0, min_len=4.0):
    """Interval papan skor hilang SETELAH sebuah event = kandidat replay; dilampirkan ke event itu."""
    for a, b in absent:
        if b - a < min_len:
            continue
        parents = [e for e in events if e["offset"] - 2.0 <= a <= e["offset"] + max_after and not e.get("is_replay")]
        if parents:
            parent = max(parents, key=lambda e: e["offset"])
            parent.setdefault("replays", []).append({"start": round(a, 2), "end": round(b, 2)})
    return events


STRICT_CATEGORIES = ("goal", "penalty", "red_card")


def _has_independent_proof(ev):
    """Kejadian penting harus didukung sumber selain kata komentator: perubahan papan skor atau sorakan."""
    if ev["category"] not in STRICT_CATEGORIES:
        return True
    data = ev.get("evidence_data") or {}
    return data.get("scoreboard_change") is not None or float(data.get("roar_s", 0.0)) >= 3.0


def _min_conf(ev, th, cfg):
    live = cfg.get("live_action", {})
    if ev["category"] in live.get("categories", []):
        return max(th["min_conf"] - live.get("min_conf_drop", 0), 25)
    return th["min_conf"]


def _anchor_proven_goal(ev, cfg, duration):
    """Gol yang terbukti dari perubahan skor: pastikan klip memuat momen skor berubah.

    Papan skor biasanya berubah beberapa detik SETELAH gol. Bila puncak audio meleset (sorakan
    datar), jendela bisa jatuh sebelum gol; di sini akhir jendela dipaksa melewati perubahan skor.
    """
    data = ev.get("evidence_data") or {}
    change = data.get("scoreboard_change")
    if ev.get("category") != "goal" or change is None:
        return
    change = float(change)
    spec = cfg["boundaries"].get("goal", cfg["boundaries"]["action"])
    win = data.get("scoreboard_window")
    wide = None
    if win and len(win) == 2 and all(x is not None for x in win) and (float(win[1]) - float(win[0])) > 15.0:
        wide = (float(win[0]), float(win[1]))                          # rentang tak pasti: pastikan seluruhnya masuk klip
    if wide is not None:
        start = min(float(ev["start"]), wide[0] - 4.0)
        end = max(float(ev["end"]), wide[1] + 6.0)
        if end - start > 60.0:
            start = end - 60.0
    else:
        end = max(float(ev["end"]), change + 4.0)
        start = min(float(ev["start"]), change - 26.0)
        if end - start > 45.0:
            start = end - 45.0
    start, end = max(0.0, start), min(float(duration), end)
    if end - start < spec["min"]:
        start = max(0.0, end - spec["min"])
    ev["start"], ev["end"] = round(start, 2), round(end, 2)


def finalize(events, sig, cfg, duration, mode=None, max_clips=None):
    """Hitung batas, skor, band, dan penandaan 'selected'. Tidak memaksa memenuhi kuota klip."""
    mode = mode if mode in cfg["modes"] else cfg["default_mode"]
    th = cfg["modes"][mode]
    for ev in events:
        ev["start"], ev["end"], ev["snapped"] = boundaries(ev, sig, cfg, duration)
        _anchor_proven_goal(ev, cfg, duration)
    attach_replays(events, sig.get("absent", []))
    for ev in events:
        if ev.get("replays"):
            ev.setdefault("notes", []).append("Ada replay setelah aksi ini. Replay tidak menambah skor; aksi aslinya yang dinilai.")
        comp = components(ev, sig, cfg)
        ev["components"] = comp
        ev["highlight_score"] = highlight_score(comp, cfg, ev["category"], ev["evidence_data"].get("verified_goal", False))
        ev["band"] = band(ev["highlight_score"], cfg)
        ev["category_label"] = CATEGORY_LABELS.get(ev["category"], ev["category"])
        ev["selected"] = ev["highlight_score"] >= th["min_h"] and ev["confidence"] >= _min_conf(ev, th, cfg) and not ev.get("is_replay")
        if ev["selected"] and not _has_independent_proof(ev):
            ev["selected"] = False
            ev["needs_review"] = True
            ev.setdefault("notes", []).append("Hanya kata komentator yang menyebut kejadian ini (tanpa sorakan atau perubahan skor). Mohon tinjau sebelum dipilih.")
    chosen = sorted((e for e in events if e["selected"]), key=lambda e: -e["highlight_score"])
    if max_clips is not None and len(chosen) > max_clips:
        for e in chosen[max_clips:]:
            e["selected"] = False
            e.setdefault("notes", []).append("Di luar batas jumlah klip; tetap bisa dipilih manual.")
    events.sort(key=lambda e: e["time"])
    for i, ev in enumerate(events):
        ev["id"] = f"ev{i + 1:03d}"
    return events, mode
