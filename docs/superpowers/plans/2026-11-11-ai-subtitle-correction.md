# AI Subtitle Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tombol di Caption Editor yang memperbaiki ejaan, tanda baca, kapitalisasi, dan nama pada subtitle memakai AI yang sudah dikonfigurasi.

**Architecture:** Endpoint baru memproses 40 segmen per panggilan, memvalidasi jawaban AI, lalu menyimpan seluruh `segments` ke `analysis.json`. Frontend memanggil endpoint berulang dengan progres dan memperbarui caption tiap batch.

**Tech Stack:** FastAPI + Pydantic (backend), Next.js/React (frontend), `ai_scoring.request_ai` sebagai klien LLM.

**Spec:** `docs/superpowers/specs/2026-11-11-ai-subtitle-correction-design.md`

## Global Constraints

- Timestamp (`start`, `end`) dan jumlah segmen tidak boleh berubah.
- Jangan menerjemahkan, menambah, menghapus, atau menggabungkan isi segmen.
- Teks yang tidak lolos validasi memakai teks asli.
- AI nonaktif atau API key kosong → HTTP 503.

## Review Focus

- Jawaban AI terpotong / bukan JSON → batch ditolak dengan pesan, data lama utuh.
- Jawaban AI menghilangkan id → segmen itu memakai teks asli, bukan kosong.
- Jawaban AI menggelembungkan teks (halusinasi) → ditolak oleh batas 3× panjang asli.
- Offset tidak maju (batch kosong) → loop frontend berhenti, bukan berputar selamanya.
- AI mati di tengah proses → batch yang sudah tersimpan tetap ada; pengguna melihat error.

---

### Task 1: Backend koreksi subtitle

**Files:**
- Create: `backend/subtitle_ai.py`
- Create: `scripts/selfcheck_subtitle_ai.py`
- Modify: `backend/main.py` (model request + endpoint setelah `/api/ai-title`)

**Interfaces:**
- Produces: `subtitle_ai.correct_batch(segments: list[dict], settings: dict | None = None) -> tuple[list[str], int]`
- Produces: `POST /api/correct-captions/{job_id}` with body `{segments, offset, batch_size}` returning `{segments, offset, next_offset, total, changed, done}`.

- [ ] **Step 1: Tulis self-check yang gagal**

```python
from backend import subtitle_ai
segs = [{"start": 0, "end": 1, "text": "halo dunia"}, {"start": 1, "end": 2, "text": "apa kabar"}]
texts, changed = subtitle_ai.apply_batch(segs, '[{"id":0,"text":"Halo dunia."}]')
assert texts == ["Halo dunia.", "apa kabar"] and changed == 1
```

- [ ] **Step 2: Jalankan dan pastikan gagal**

Run: `.venv/bin/python scripts/selfcheck_subtitle_ai.py`
Expected: `ModuleNotFoundError`/`AttributeError`.

- [ ] **Step 3: Implementasikan `apply_batch` dan `correct_batch`**

`apply_batch` memetakan `id` → teks tervalidasi; `correct_batch` memanggil `ai_scoring.request_ai` dengan prompt editor subtitle.

- [ ] **Step 4: Tambahkan endpoint dan model request**

Endpoint membaca/menulis `analysis.json` secara atomik, memproses satu batch, dan mengembalikan daftar segmen penuh.

- [ ] **Step 5: Jalankan self-check**

Run: `.venv/bin/python scripts/selfcheck_subtitle_ai.py`
Expected: `OK`.

- [ ] **Step 6: Commit**

```bash
git add backend/subtitle_ai.py scripts/selfcheck_subtitle_ai.py backend/main.py
git commit -m "feat(subtitle): AI subtitle correction endpoint"
```

### Task 2: Tombol dan progres di Caption Editor

**Files:**
- Modify: `frontend/app/analyze/page.js`

**Interfaces:**
- Consumes: `POST /api/correct-captions/{job_id}` dari Task 1.

- [ ] **Step 1: Tambahkan state `captionAiBusy` dan `captionAiStatus`**

- [ ] **Step 2: Tambahkan `correctCaptionsWithAi()` yang memanggil endpoint per batch**

Berhenti bila `next_offset <= offset`; perbarui `captions` dan `data.segments` tiap respons.

- [ ] **Step 3: Tambahkan tombol di header Caption Editor + baris status**

Tombol disabled saat proses berjalan atau caption kosong.

- [ ] **Step 4: Verifikasi build**

Run: `cd frontend && npx next build`
Expected: build sukses tanpa error.

- [ ] **Step 5: Commit**

```bash
git add frontend/app/analyze/page.js
git commit -m "feat(subtitle): tombol perbaiki subtitle dengan AI"
```
