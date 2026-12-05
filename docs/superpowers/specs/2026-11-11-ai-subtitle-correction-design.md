# AI Subtitle Correction — Design

**Intent:** Caption Editor bisa memperbaiki subtitle hasil Whisper dengan AI kapan saja,
bukan hanya kata ber-confidence tinggi di dalam jendela klip.

**Goals**
- Tombol "Perbaiki subtitle (AI)" di Caption Editor.
- Koreksi seluruh transkrip per batch (40 segmen) dengan progres.
- Perbaiki ejaan/typo, tanda baca, kapitalisasi, nama/istilah.
- Timestamp dan jumlah segmen tidak berubah.
- Hasil disimpan ke `analysis.json` supaya bertahan setelah reload.

**Non-goals**
- Tidak menerjemahkan atau menulis ulang gaya bahasa.
- Tidak menambah/menghapus/menggabung segmen.
- Tidak berjalan otomatis saat analisis.
- Tidak ada undo server-side; subtitle tetap bisa diedit manual.

**Approaches considered**
- Otomatis saat analisis: menambah waktu dan biaya token setiap analisis, tidak bisa dibatalkan.
- Tombol AI per klip: UI berulang, hasil sama.
- **Dipilih:** tombol manual di Caption Editor, backend memproses per batch.

**How it works**
- `POST /api/correct-captions/{job_id}` menerima `{segments, offset, batch_size}`.
- Batch dikirim ke penyedia AI yang sudah dikonfigurasi (`ai_scoring.request_ai`).
- Jawaban `[{id, text}]` divalidasi: id valid, teks tidak kosong, panjang ≤ 3× asli.
- Segmen yang tidak lolos validasi memakai teks asli.
- Frontend memanggil berulang sampai `next_offset >= total`, memperbarui caption tiap batch.
- AI nonaktif / tanpa API key → HTTP 503 dengan pesan jelas.

**Risks**
- Koreksi AI bisa salah; pengguna bisa mengedit ulang sebelum render.
- Biaya token sebanding panjang transkrip.
- `clip.transcript` (teks tampilan per klip) tidak ikut diperbarui; caption render memakai
  `segments` yang dikirim frontend.
