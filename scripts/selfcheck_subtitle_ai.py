"""Self-check validasi koreksi subtitle AI (tanpa jaringan)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import subtitle_ai  # noqa: E402

SEGMENTS = [
    {"start": 0, "end": 1, "text": "halo dunia"},
    {"start": 1, "end": 2, "text": "apa kabar"},
]

texts, changed = subtitle_ai.apply_batch(SEGMENTS, '[{"id":0,"text":"Halo dunia."}]')
assert texts == ["Halo dunia.", "apa kabar"], texts
assert changed == 1, changed

texts, changed = subtitle_ai.apply_batch(SEGMENTS, '[{"id":0,"text":"   "}]')
assert texts[0] == "halo dunia" and changed == 0, (texts, changed)

texts, _ = subtitle_ai.apply_batch(SEGMENTS, '[{"id":9,"text":"x"}]')
assert texts == ["halo dunia", "apa kabar"], texts

texts, _ = subtitle_ai.apply_batch(SEGMENTS, '[{"id":0,"text":"' + "x" * 500 + '"}]')
assert texts[0] == "halo dunia", texts

for broken in ("bukan json", "{}", '{"id":0,"text":"x"}'):
    try:
        subtitle_ai.apply_batch(SEGMENTS, broken)
    except RuntimeError:
        continue
    raise AssertionError(f"jawaban rusak harus ditolak: {broken}")

print("OK")
