"""Koreksi subtitle dengan AI: ejaan, tanda baca, kapitalisasi, nama/istilah.

Timestamp dan jumlah segmen tidak pernah berubah. Teks yang tidak lolos validasi
dikembalikan apa adanya, jadi jawaban AI yang aneh tidak bisa merusak transkrip.
"""

import json
import re

try:
    from . import ai_scoring
except ImportError:  # dijalankan dari folder backend/
    import ai_scoring

BATCH_SIZE = 40
AI_TIMEOUT = 100
MAX_TEXT_GROWTH = 3.0


def _prompt(items):
    return (
        "Kamu editor subtitle. Perbaiki teks setiap segmen: ejaan/typo, tanda baca, "
        "kapitalisasi, dan nama orang/merek/tempat/istilah yang jelas. Pertahankan bahasa "
        "asli (jangan menerjemahkan), slang yang disengaja, dan makna kalimat. Jangan "
        "menambah, menghapus, menggabungkan, atau memecah isi. Jangan mengubah timestamp. "
        "Jika segmen sudah benar, kembalikan teks apa adanya.\n\n"
        "Balas hanya array JSON untuk SETIAP id: "
        '[{"id": 0, "text": "..."}]. Tanpa prosa di luar JSON.\n\n'
        + json.dumps(items, ensure_ascii=False)
    )


def _extract_json_list(content):
    match = re.search(r"\[[\s\S]*\]", content or "")
    if not match:
        raise RuntimeError("AI tidak mengembalikan daftar koreksi.")
    try:
        data = json.loads(match.group(0))
    except ValueError:
        raise RuntimeError("Jawaban AI bukan JSON yang valid.") from None
    if not isinstance(data, list):
        raise RuntimeError("Jawaban AI bukan daftar.")
    return data


def apply_batch(segments, raw_reply):
    """Terapkan jawaban AI ke satu batch. Mengembalikan (daftar teks, jumlah berubah)."""
    by_id = {}
    for item in _extract_json_list(raw_reply):
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if not 0 <= index < len(segments):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        original = str(segments[index].get("text", ""))
        if len(text) > max(120, int(len(original) * MAX_TEXT_GROWTH)):
            continue
        by_id[index] = text

    texts = [
        by_id.get(index, str(segment.get("text", "")))
        for index, segment in enumerate(segments)
    ]
    changed = sum(
        1 for index, segment in enumerate(segments)
        if texts[index] != str(segment.get("text", ""))
    )
    return texts, changed


def correct_batch(segments, settings=None):
    """Kirim satu batch ke AI. Mengembalikan (daftar teks, jumlah berubah)."""
    settings = settings or ai_scoring.load_settings()
    items = [
        {"id": index, "text": str(segment.get("text", ""))[:600]}
        for index, segment in enumerate(segments)
    ]
    raw = ai_scoring.request_ai(
        [
            {
                "role": "system",
                "content": "Balas hanya JSON valid. Jangan menerjemahkan isi subtitle.",
            },
            {"role": "user", "content": _prompt(items)},
        ],
        settings=settings,
        max_tokens=min(8000, max(1200, 120 * len(items))),
        timeout=AI_TIMEOUT,
    )
    return apply_batch(segments, raw)
