"""Football Highlights — generator kandidat event.

Tidak ada model pengenal aksi di MVP ini (butuh model riset + lisensi terpisah, lihat spesifikasi bagian 12).
Kandidat dibuat dari beberapa sinyal sekaligus dan TIDAK bergantung pada satu sinyal:
  audio penonton, komentator (Whisper, pendukung), gerakan kamera, rasio lapangan, pergantian kamera,
  serta papan skor (angka berubah = bukti gol terkuat).
Antarmuka `detect(signals, cfg, duration)` sengaja sederhana agar detektor berbasis model bisa
menggantikannya tanpa menulis ulang pipeline.
"""

import numpy as np


def mmss(t):
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def _fit(arr, n, fill=0.0):
    arr = np.asarray(arr)
    if len(arr) >= n:
        return arr[:n]
    return np.concatenate([arr, np.full(n - len(arr), fill, dtype=arr.dtype if arr.dtype != bool else float)])


def _smooth(x, k=3):
    if len(x) < k:
        return x
    return np.convolve(x, np.ones(k) / k, mode="same")


def timeline_length(sig):
    lens = [len(sig[k]) for k in ("audio_z", "motion_z", "green", "cut") if sig.get(k) is not None and len(sig[k])]
    return min(lens) if lens else 0


def excitement(sig, cfg, n):
    """Kurva 0-1 gabungan audio + gerakan + komentator."""
    d = cfg["detect"]["excite_weights"]
    step = sig["step"]
    audio = sig.get("audio_z")
    a = np.zeros(n)
    if audio is not None and len(audio):
        flat = _fit(sig["flatness"], n) if sig.get("flatness") is not None else np.full(n, 0.5)
        a = np.clip(_fit(audio, n) / 8.0, 0.0, 1.0) * (0.8 + 0.2 * np.clip(flat, 0, 1))
    v = np.clip(_fit(sig["motion_z"], n) / 3.0, 0.0, 1.0) if sig.get("motion_z") is not None else np.zeros(n)
    c = np.zeros(n)
    xs = np.arange(n) * step
    for hit in sig.get("commentary") or []:
        if hit["weight"] >= 1.5:
            c = np.maximum(c, min(hit["weight"] / 4.0, 1.0) * np.exp(-0.5 * ((xs - hit["t"]) / 3.0) ** 2))
    wa = d["audio"] if audio is not None and len(audio) else 0.0
    total = wa + d["visual"] + d["commentary"]
    return _smooth((wa * a + d["visual"] * v + d["commentary"] * c) / total), a, v, c


def _peaks(ex, step, cfg):
    d = cfg["detect"]
    w = max(1, int(d["peak_distance_s"] / step))
    peaks = []
    for i in range(len(ex)):
        if ex[i] < d["peak_min"]:
            continue
        lo, hi = max(0, i - w), min(len(ex), i + w + 1)
        if ex[i] >= ex[lo:hi].max() and (not peaks or i - peaks[-1] > w):
            peaks.append(i)
    return peaks


def _onset_offset(z, i, step, cfg):
    d = cfg["detect"]
    zs = _smooth(z.astype(float), 3)
    lo = i
    cap = int(20 / step)
    while lo > 0 and i - lo < cap and zs[lo - 1] >= d["onset_z"]:
        lo -= 1
    hi, last, gap = i, i, 0
    cap = int(30 / step)
    while hi < len(zs) - 1 and hi - i < cap:
        hi += 1
        if zs[hi] >= d["offset_z"]:
            last, gap = hi, 0
        else:
            gap += 1
            if gap > int(1.5 / step):
                break
    return lo * step, last * step


def effective_config(cfg):
    """Salinan konfigurasi dengan ambang deteksi disesuaikan oleh d['sensitivity'] (1.0 = normal)."""
    import copy
    eff = copy.deepcopy(cfg)
    d = eff["detect"]
    s = min(max(float(d.get("sensitivity", 1.0) or 1.0), 0.5), 3.0)
    d["peak_min"] = d["peak_min"] / s
    d["roar_min_z"] = max(1.6, d["roar_min_z"] / s)
    d["onset_z"] = max(1.0, d["onset_z"] / s ** 0.5)
    d["offset_z"] = max(0.8, d["offset_z"] / s ** 0.5)
    return eff


def detect(sig, cfg, duration):
    """Daftar event kandidat (belum dinilai). Setiap event punya bukti yang bisa diperiksa."""
    step = sig["step"]
    n = timeline_length(sig)
    if n < 8:
        return []
    cfg = effective_config(cfg)
    d = cfg["detect"]
    ex, a_curve, v_curve, c_curve = excitement(sig, cfg, n)
    audio_z = _fit(sig["audio_z"], n) if sig.get("audio_z") is not None and len(sig["audio_z"]) else None
    comm = sig.get("commentary") or []
    changes = list(sig.get("score_changes") or [])

    # ---- 1) benih: puncak kegembiraan + perubahan skor + komentar kuat ----
    clusters = [{"i": i, "ex": float(ex[i]), "seed": "excitement"} for i in _peaks(ex, step, cfg)]
    for hit in comm:
        if hit["category"] in ("goal", "penalty", "red_card") and hit["weight"] >= 3.0:
            if not any(abs(c["i"] * step - hit["t"]) <= d["merge_gap_s"] for c in clusters):
                i = min(n - 1, int(hit["t"] / step))
                clusters.append({"i": i, "ex": float(ex[i]), "seed": "commentary"})
    # perubahan skor ditautkan ke puncak terdekat sebelum perubahan (gol -> papan skor baru berubah beberapa detik kemudian)
    def goal_compatible(cl, change=None):
        """Hanya cluster yang masuk akal sebagai gol yang boleh 'memiliki' perubahan skor (bukan kartu merah, save, dll)."""
        if change is not None and change.get("source") == "ocr":
            return True                                                # angka skor dibaca langsung: bukti pasti
        tc = cl["i"] * step
        a_, b_ = max(0, int((tc - 6.0) / step)), min(n, int((tc + 16.0) / step))
        loud = audio_z is not None and b_ > a_ and float(audio_z[a_:b_].max()) >= d["roar_min_z"]
        said = any(h["category"] in ("goal", "penalty") and tc - 14.0 <= h["t"] <= tc + 12.0 for h in comm)
        return loud or said

    assigned = {}
    for ch in changes:
        t = ch["t"]
        pool = [c for c in clusters if c["i"] * step <= t + 3.0 and t - c["i"] * step <= d["board_window_after_s"] and goal_compatible(c, ch)]
        if pool:
            best = max(pool, key=lambda c: (c["ex"], -abs(t - c["i"] * step)))
            assigned.setdefault(id(best), []).append(ch)
        else:
            i = min(n - 1, max(0, int((t - 12.0) / step)))
            cl = {"i": i, "ex": float(ex[i]), "seed": "scoreboard"}
            clusters.append(cl)
            assigned.setdefault(id(cl), []).append(ch)
    clusters.sort(key=lambda c: c["i"])
    merged = []
    for c in clusters:                                                  # gabungkan benih berdekatan (satu rangkaian aksi)
        if merged and (c["i"] - merged[-1]["i"]) * step <= d["merge_gap_s"]:
            keep = c if c["ex"] > merged[-1]["ex"] else merged[-1]
            other = merged[-1] if keep is c else c
            assigned[id(keep)] = assigned.get(id(keep), []) + assigned.get(id(other), [])
            merged[-1] = keep
        else:
            merged.append(c)

    # ---- 2) bukti & kategori per kandidat ----
    present = sig.get("present")
    absent = sig.get("absent") or []
    green = sig.get("green")
    cut = sig.get("cut")
    events = []
    for c in merged:
        i = c["i"]
        t_peak = i * step
        if audio_z is not None:
            onset, offset = _onset_offset(audio_z, i, step, cfg)
        else:
            onset, offset = t_peak - 3.0, t_peak + 8.0
        if offset - onset < 1.0:
            onset, offset = min(onset, t_peak - 2.0), max(offset, t_peak + 6.0)
        a, b = max(0, int(onset / step)), min(n, max(int(offset / step) + 1, int(onset / step) + 2))
        z_peak = float(audio_z[a:b].max()) if audio_z is not None and b > a else 0.0
        roar_s = float((audio_z[a:b] >= d["onset_z"]).sum() * step) if audio_z is not None and b > a else 0.0

        kw = {}
        kw_text = {}
        for hit in comm:
            if onset - 14.0 <= hit["t"] <= offset + 10.0:
                if hit["weight"] > kw.get(hit["category"], 0.0):
                    kw[hit["category"]] = hit["weight"]; kw_text[hit["category"]] = hit["text"]

        board = None
        for ch in assigned.get(id(c), []):
            if board is None or ch["t"] < board["t"]:
                board = ch

        reaction = False
        if green is not None and len(green):
            before = green[max(0, int((onset - 40) / step)):max(1, int((onset - 3) / step))]
            after = green[int((onset + 1) / step):max(int((onset + 1) / step) + 1, int((onset + 10) / step))]
            if len(before) and len(after) and float(np.median(before)) > 0.3 and float(after.mean()) < 0.4 * float(np.median(before)):
                reaction = True
        cuts_after = int(cut[int(onset / step): int((onset + 12) / step)].sum()) if cut is not None and len(cut) else 0

        is_replay = False
        if board is None and present is not None and len(present):     # angka skor berubah = aksi asli, bukan replay
            for ra, rb in absent:
                overlap = max(0.0, min(rb, onset + 10.0) - max(ra, onset - 2.0))
                if overlap / 12.0 >= 0.6:
                    is_replay = True

        strong_roar = roar_s >= 3.0 and z_peak >= d["roar_min_z"]
        category, review, notes = _decide(kw, board, strong_roar, roar_s, z_peak, reaction)
        if category is None:
            continue

        conf, evidence = _confidence(category, kw, kw_text, board, strong_roar, roar_s, z_peak, reaction, cuts_after, review)
        if conf < 15:
            continue
        events.append({
            "time": round(t_peak, 2), "onset": round(onset, 2), "offset": round(offset, 2), "category": category,
            "confidence": int(conf), "evidence": evidence, "needs_review": review, "notes": notes, "is_replay": is_replay,
            "replays": [], "seed": c["seed"],
            "evidence_data": {"z_peak": round(z_peak, 2), "roar_s": round(roar_s, 1), "keywords": kw, "reaction": reaction,
                              "scoreboard_change": board["t"] if board else None,
                              "scoreboard_window": (board.get("window") if board else None),
                              "verified_goal": bool(board and category == "goal")},
        })
    return _drop_replay_duplicates(events, cfg)


def _decide(kw, board, strong_roar, roar_s, z_peak, reaction):
    """(kategori, perlu_ditinjau, catatan). None bila bukti terlalu lemah."""
    if board is not None and (strong_roar or kw.get("goal", 0) > 0 or reaction or board.get("source") == "ocr"):
        return "goal", False, []
    if kw.get("penalty", 0) >= 3.0:
        return "penalty", False, []
    if kw.get("red_card", 0) >= 3.0:
        return "red_card", False, []
    if kw.get("goal", 0) >= 2.5 and strong_roar:
        return "goal", True, ["Gol disebut komentator dan penonton bersorak, tetapi angka papan skor tidak terlihat berubah. Mohon tinjau."]
    for cat in ("save", "chance", "skill", "counter", "shot", "foul", "corner", "offside"):
        if kw.get(cat, 0) >= 1.5:
            return cat, False, []
    if board is not None:
        return "goal", True, ["Hanya perubahan di area papan skor yang terdeteksi (tanpa sorakan/komentar). Bisa gol, bisa juga perubahan lain. Mohon tinjau."]
    if strong_roar and roar_s >= 6.0 and z_peak >= 5.0:
        return "big_moment", True, ["Sorakan besar tanpa bukti visual atau komentar yang cukup; belum tentu gol."]
    if strong_roar:
        return "action", True, []
    return None, False, []


def _confidence(category, kw, kw_text, board, strong_roar, roar_s, z_peak, reaction, cuts_after, review):
    """Keyakinan 0-100 bahwa event benar-benar terjadi: bukti independen digabung (noisy-OR).

    Tiap bukti punya peluang sendiri; bukti tambahan menaikkan keyakinan tetapi tidak pernah melewati 100.
    Ini BUKAN skor daya tarik klip (Highlight Score) dan dihitung terpisah.
    """
    ev, miss = [], 1.0

    def add(kind, detail, p):
        nonlocal miss
        miss *= (1.0 - p)
        ev.append({"type": kind, "detail": detail, "weight": round(p * 100.0)})

    if board is not None:
        add("scoreboard", f"Angka di area papan skor berubah dan menetap pada {mmss(board['t'])}", 0.75 if category == "goal" and not review else 0.45)
    primary = kw.get(category, 0.0)
    if primary:
        add("commentary", f"Komentator menyebut “{kw_text.get(category, '')[:60]}”", min(0.60, 0.18 * primary))
    if strong_roar:
        add("audio", f"Sorakan penonton {roar_s:.0f} dtk (lonjakan {z_peak:.1f}× di atas normal)",
            0.35 + (0.10 if z_peak >= 5.0 else 0.0) + (0.05 if roar_s >= 8.0 else 0.0))
    elif z_peak >= 2.0:
        add("audio", f"Lonjakan audio ringan ({z_peak:.1f}×)", 0.10)
    if reaction:
        add("reaction", "Kamera beralih ke close-up/reaksi setelah aksi", 0.20)
    elif cuts_after >= 2:
        add("cuts", "Beberapa pergantian kamera setelah aksi", 0.10)
    conf = 100.0 * (1.0 - miss)
    cap = 100.0
    if review:
        cap = 72.0 if category == "goal" else 55.0
    if not primary and board is None:
        cap = min(cap, 55.0)               # hanya audio/visual: tidak pernah dianggap pasti
    return int(round(max(min(conf, cap), 10.0))), ev


def _drop_replay_duplicates(events, cfg):
    """Kandidat yang tampak replay dan punya event asli sebelumnya dibuang; yang tak punya asal ditandai."""
    keep = []
    originals = [e for e in events if not e["is_replay"]]
    for e in events:
        if e["is_replay"]:
            parent = [o for o in originals if o["offset"] <= e["onset"] + 2.0 and e["onset"] - o["offset"] <= 150.0]
            if parent:
                continue
            e["notes"].append("Tampaknya replay, tetapi aksi aslinya tidak terdeteksi.")
            e["confidence"] = int(max(10, e["confidence"] - 15))
        keep.append(e)
    return keep


def describe(ev):
    """Alasan deteksi dalam bahasa Indonesia, untuk ditampilkan dan untuk debugging."""
    lines = [f"{e['detail']} (kekuatan bukti {e['weight']:g}%)" for e in ev["evidence"]]
    lines.extend(ev.get("notes", []))
    return lines
