# PROGRESS — MenoClipper / YouTube Clipper MVP

Terakhir diperbarui: 5 Desember 2026 (rilis v1.0.0; key & pengaturan keluar dari bundle di 2.22; pemeriksa kesiapan launcher di 2.23)
Repo: `/Applications/youtube-clipper-mvp` — branch `main`; riwayat lengkap perubahan ada di `git log`

---

## 1. Cara menjalankan

**Cara termudah — app bundle:**
```bash
cd /Applications/youtube-clipper-mvp
./scripts/build_app.sh          # ~9 menit, hasil: dist/MenoClipper.app (~1.4 GB)
open dist/MenoClipper.app
```
App menjalankan backend + frontend sendiri (port 8000 & 3000), lalu membuka UI di
browser default pada `http://127.0.0.1:3000`. Tidak ada jendela WKWebView; app hidup
sebagai ikon menu bar dan mematikan kedua server saat keluar.

**Mode pengembangan** (backend port 8000):
```bash
cd /Applications/youtube-clipper-mvp
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Wajib restart setiap kali file Python diubah.

**Frontend** (port 3000):
```bash
cd /Applications/youtube-clipper-mvp/frontend
npx next build && npx next start -p 3000
```
Wajib `next build` setiap kali file JS/CSS diubah.

**Halaman:**
- `/` — beranda (Podcast Clips, Football Highlights, Screen Record, Recent Projects)
- `/obs` — Rekaman Layar (rekam window, tandai IN/OUT, render 9:16)
- `/analyze?job_id=...` — hasil analisa klip podcast
- `/football?job_id=...` — Football Highlights
- `/settings` — pengaturan
- `/live` — **sudah dihapus** (404)

**Catatan lingkungan:** macOS 13.7.8 x86_64, Swift 5.8.1, Whisper lokal, ffmpeg libass di `~/bin/ffmpeg-ass/ffmpeg`.

---

## 2. Status: sudah selesai & teruji

### 2.1 Football Highlights (pekerjaan lama, stabil)
- OCR skor & jam pertandingan, `3-read lock`, progresi skor masuk akal, kickoff dari jam scoreboard.
- Opening + highlight + adu penalti (bila skor imbang) ikut dirender.
- Rescoring 3 job selesai; hasil Liverpool–Chelsea tersimpan di `data/videos/e96f82ce5c19/football.json`.

### 2.2 Recent Projects
- Menggabungkan proyek backend + localStorage, label **⚽ Football Highlight** dan **🎙 Podcast Konten**.
- Kartu diringkas (124px → 80px). Tombol Hapus muncul saat hover di posisi status "Analyzed", status/panah memudar agar tidak bertumpuk.
- Tombol aksi tidak tampil permanen; pada perangkat sentuh (`@media (hover: none)`) tetap tampil.

### 2.3 Rekam layar in-app (tanpa OBS)
- `backend/window_capture.swift` → binary `backend/bin/window_capture` (ScreenCaptureKit).
- Fitur: daftar window, mulai/stop, H.264 + AAC, PTS dinormalisasi ke sample pertama.
- Endpoint: `GET /api/capture/windows`, `POST /api/capture/start`, `GET /api/capture/{id}`, `POST /api/capture/{id}/stop`.
- Rekaman disimpan di `data/captures/capture_YYYYMMDD_HHMMSS.mp4`, otomatis ikut daftar rekaman.
- Teruji: window beranimasi 126 frame / ~4 s (~30 fps); window statis throttle ~5 fps.

### 2.4 Halaman Rekaman Layar (`/obs`)
- Tata letak 3 kolom: daftar rekaman | pemutar + penanda | pengaturan render.
- Tombol putar besar di atas (lingkaran), timecode besar, tombol IN/OUT sejajar.
- Layout tersedia: **Landscape + blur**, **Center 9:16**, **Talking head**, **Multicam otomatis**, **2 speaker**, **Mediashare**, **Mediashare otomatis**, **Reaction custom**.
- Pilihan bahasa audio (20 opsi, termasuk English/Indonesia) — diteruskan ke Whisper.
- Watermark sumber (nama channel + ikon YouTube) di tengah atas.
- Preview hasil render berupa **pop up** (otomatis terbuka setelah render, bisa dibuka ulang lewat "Lihat preview").
- Tombol "Simpan ke folder" **menyalin file hasil render** lewat endpoint baru (bukan render ulang). Terukur 24 ms.
- Checkbox "Simpan ke folder output" **default mati**.

### 2.5 Layout Mediashare (baru)
- Backend: `layouts.media_share` + `_contain()` (media utuh, latar blur, tidak dipotong).
- Rasio: 30:70 / 35:65 / 40:60 / 50:50 / 60:40, plus opsi `swap`.
- Editor dengan label **Area mediashare** / **Area reaksi** (memakai ulang `GamingCustomEditor`).
- Default mengikuti pola live: PiP media di kiri, reaksi di tengah, chat kanan tidak ikut.
- Teruji render 1080×1920 + subtitle pada video contoh DEANKT.

### 2.6 Perbaikan UI halaman analisa & beranda
- Baris bahasa di `/analyze` dibuat sejajar (select + tombol "Analisis Ulang" tinggi sama 34px, center sama).
- Toolbar mode kerja: **AI Clips** | **Manual Clip** | tombol **Caption** — ketiganya sejajar (tinggi 56px, center sama).
- Pengaturan Caption jadi **pop up** (sebelumnya juga pop up tapi tanpa focus trap/tombol tutup yang jelas) — sekarang dengan header, tombol ✕, dan focus trap.
- Pengaturan AI di beranda jadi **pop up** — sebelumnya berupa kartu inline yang mendorong konten ke bawah.
- Hook dialog bersama: `frontend/app/useModal.js` (Escape, kunci scroll, focus trap, kembalikan fokus).
- Dialog Pengaturan AI dirapikan (skill `ui-styling`): dua tab **AI Scoring** / **Transkripsi** (tidak lagi
  satu halaman panjang dengan `<hr>`), chip penyedia berbentuk pil, field grid 2 kolom yang menjadi
  1 kolom di layar sempit, toggle "AI aktif"/"Local fallback" jadi switch, tombol **Test** / **Simpan**
  sejajar, panduan Gemini dilipat dalam `<details>`. CSS baru berawalan `.ai*` di `globals.css`.
- **"Lainnya" tidak lagi mengisi nilai bawaan.** Sebelumnya `applyPreset("custom")` mempertahankan
  base URL/model lama (dan `applyAIStatus` memakai `https://tokenharbor.ai/v1` sebagai cadangan),
  sehingga memilih "Lainnya" bisa diam-diam memakai penyedia lain. Sekarang provider/base URL/model
  dikosongkan dan field **Nama penyedia** muncul. Validasi klien (`aiFormProblem`) menolak base URL
  kosong/non-HTTPS atau model kosong sebelum request dikirim; backend juga memberi pesan yang lebih
  jelas ("Base URL wajib diisi…", "Model ID wajib diisi.").
- **Keterangan API key mengikuti base URL.** Sebelumnya kolom key selalu menulis "key tersimpan
  (kosongkan untuk mempertahankan)" walaupun base URL sudah diganti — padahal backend justru
  menghapus key lama saat base URL berubah tanpa key baru. Sekarang keterangan itu hanya muncul bila
  base URL saat ini sama dengan yang tersimpan; kalau berbeda, UI menulis "Key lama milik penyedia
  lain dan tidak dipakai di sini".

### 2.7 Versi & label bahasa
- Tombol beranda berbahasa Inggris: **🎙 Podcast Clips**, **⚽ Football Highlights**, **Screen Record**.
- Label: **SOURCE VIDEO**, **VIDEO LANGUAGE**.
- Tombol rekam tanpa highlight merah; hanya satu titik merah (tidak dobel titik).
- Tombol "← Beranda" di kanan atas halaman `/obs`.

### 2.8 Pelacakan mediashare otomatis (`media_share_auto`)
- Modul baru `backend/mediashare.py`: deteksi area jendela PiP per ~2 detik, lalu render memakai segmen area (`layouts.build_segmented`).
- Cara kerja: tepi yang **stabil antar frame** (border jendela tidak ikut bergerak) + gerakan di dalam kotak; kotak dirapikan ke garis tepi terdekat, loncatan sesaat dibuang, celah memakai area terakhir, segmen < 3 dtk digabung ke tetangga.
- Frame diambil per potongan 36 dtk → klip 5 menit terdeteksi dalam ~5 dtk tanpa memakan banyak RAM.
- Layout baru di `/obs`: **Mediashare otomatis** (+ pilihan "cek tiap 1/2/3 detik").
- UI menampilkan jumlah segmen, rentang waktu (detik rekaman, bukan relatif klip), dan 4 frame contoh dengan kotak area supaya hasil bisa diperiksa sebelum render.
- Hasil deteksi yang sudah tampil ikut dikirim ke backend (`layout_params.segments`), jadi render tidak menganalisis ulang.
- Bila jendela tidak ditemukan: jatuh ke area mediashare manual bila ada; kalau tidak ada juga, error 400 dengan pesan jelas.
- Endpoint baru: `GET /api/recording-media-plan?name=&start=&end=&step=&previews=`.
- Teruji pada video uji sintetis (PiP pindah dari kiri-bawah ke kanan-atas di detik 8): 2 segmen, batas tepat, render 9:16 ikut berpindah. Juga diuji lewat UI (deteksi + render + pop up preview) dan lewat `layout_params.segments` manual.

### 2.9 Penanda IN/OUT membaca waktu video langsung
- `markIn`/`markOut` sekarang membaca `video.currentTime`, bukan state `now` yang bisa tertinggal saat seek (sebelumnya IN/OUT bisa terpakai nilai lama bila diklik langsung setelah menggeser pemutar).

### 2.10 App bundle `.app`
- `scripts/build_app.sh` → `dist/MenoClipper.app`. Isi bundle: launcher Swift (menu bar, tanpa WebKit), frontend Next.js standalone, backend FastAPI, runtime Node + Python 3.11, ffmpeg (libass), ffprobe + 23 library-nya, ikon dari `ICON M.png`.
- **Mode pakai: browser lokal, tanpa setup.** Launcher menjalankan backend (8000) & frontend (3000), menunggu keduanya sehat, lalu membuka `http://127.0.0.1:3000` di browser default. Tidak ada jendela WKWebView lagi. App hidup sebagai ikon menu bar (**M**): Buka MenoClipper, Muat Ulang Server, Buka Folder Log, Buka saat login, Keluar. Keluar atau force-quit = kedua server dimatikan.
- **Buka saat login** memakai `SMAppService.mainApp` (macOS 13+). Status centang dibaca ulang setiap menu dibuka, jadi perubahan dari System Settings → Login Items ikut terlihat. Bisa diaktifkan/nonaktifkan dari menu.
- **Izin Screen Recording terikat ke tanda tangan launcher.** Build memakai sertifikat self-signed tetap **MenoClipper Local Signing** (`scripts/make_signing_cert.sh`), sehingga designated requirement-nya `identifier "app.menoclipper.local" and certificate root = H"…"` dan izin macOS bertahan antar build. Kalau sertifikat tidak ada, build jatuh ke ad-hoc dan izin harus dicentang ulang setiap build. Helper rekam layar tetap ditandatangani dengan identifier `app.menoclipper.capture`.
- Launcher berjalan sebagai `.accessory` (tanpa ikon Dock).
- Path dibuat relatif terhadap `Contents/Resources`, jadi `.app` bisa dipindah/di-rename (diuji dengan menyalin ke folder lain).
- Data pengguna **tidak** ikut ke dalam bundle: `defaults.json` mencatat folder data proyek (`/Applications/youtube-clipper-mvp/data`). Bisa dioverride lewat env `MENOCLIPPER_DATA`. Kalau `data_dir` kosong atau foldernya tidak ada (DMG rilis), app memakai `~/Library/Application Support/MenoClipper/data`.
- Pengaturan + API key juga di luar bundle: `~/Library/Application Support/MenoClipper/` (lihat 2.22).
- Variabel lingkungan baru (dipakai bundle, semua opsional): `MENOCLIPPER_DATA`, `MENOCLIPPER_SETTINGS`, `MENOCLIPPER_USER_SETTINGS`, `MENOCLIPPER_FFMPEG`, `MENOCLIPPER_FFPROBE`.
- CORS backend sekarang menerima `http://localhost:3000` **dan** `http://127.0.0.1:3000` (bundle memuat UI dari 127.0.0.1). Sebelumnya API gagal dengan "Load failed".
- Ukuran: 2.8 GB → **±1.4 GB** setelah `scripts/slim_venv.py` membuang 48 paket yang tidak dipakai (jax, jaxlib, mediapipe, onnxruntime, matplotlib, scipy, faster-whisper, google-genai, …), plus pemangkasan stdlib `test` (125 MB), header C++ torch, dan Node di-*thin* + di-*strip*.
- `whisper` sekarang diimpor saat pertama dibutuhkan (`whisper_lib()`), jadi backend menyala cepat dan torch baru dimuat saat transkripsi.
- Log app: `~/Library/Logs/MenoClipper/` (`app.log`, `backend.log`, `frontend.log`).

### 2.11 Skor klip 100% AI (fallback 100% lokal)
- Sebelumnya skor akhir = 70% formula lokal A–G + 30% skor AI. Sekarang:
  - AI aktif dan berhasil → `score` = skor AI (0–50 → 0–100), `scoring_mode = "ai"`.
  - AI tidak aktif / tanpa API key / batch gagal → `score` = skor lokal A–G, `scoring_mode = "local"`.
- Perubahan ada di `backend/ai_scoring.py` (`score_candidates`), `backend/main.py`
  (penyesuaian batas AI dan `_refresh_clip_local_scores`).
- `local_score`, `ai_score`, dan `ai_metrics` tetap disimpan untuk transparansi/debug.
- Catatan di UI Pengaturan AI: "Skor klip 100% dari AI. Kalau AI tidak tersedia, otomatis memakai skor lokal (A–G)."

### 2.12 Kalibrasi skor + rerank lintas batch (Tier 1)
Masalah: tiap batch 6 kandidat dinilai panggilan terpisah, jadi skornya tidak terkalibrasi. Pada
proyek nyata (`data/videos/079eb4a7ad`, 6 klip) rentang skor hanya 84–90 dari 100, sehingga
urutan klip praktis acak. Dua penambahan:
- **Kalibrasi prompt** (`_score_batch`): AI diberi tahu skornya akan dibandingkan dengan kelompok
  lain, dilarang menaikkan skor agar lolos, dan diberi contoh skor keras
  (`9/7/9/8/6 = 39/50`, bukan 48).
- **Rerank lintas batch** (`ai_scoring.rerank_candidates`): satu panggilan "juri" melihat
  `top_n = clip_count × 2` kandidat sekaligus (durasi, topik, alasan, 220 karakter awal/akhir)
  dan mengembalikan urutan index. Skor lama **tidak** dikirim agar tidak jadi jangkar.
  Hasilnya disimpan sebagai `judge_rank` pada tiap kandidat.
- `main._rank_order()` dipakai `_select_ranked_clips` dan pengurutan akhir: kandidat ber-`judge_rank`
  didahulukan menurut urutan juri, sisanya menurut skor. Tanpa `judge_rank` perilakunya identik
  dengan pengurutan skor lama, jadi fallback tidak berubah.
- Rerank hanya berjalan bila ada kandidat `scoring_mode == "ai"`, dan kegagalan apa pun
  (timeout, JSON rusak, tanpa key) hanya menulis log lalu memakai urutan skor lama.
- `score` dan `ai_score` tetap disimpan apa adanya untuk tampilan; juri hanya mengubah urutan.
- Uji: pada data `079eb4a7ad` urutan skor mentah `[90,88,88,86,86,84]` berubah menjadi
  `[88,90,86,86,88,84]` menurut juri (clip-2 naik di atas clip-1).
- Uji fallback: AI nonaktif / tanpa API key / kandidat <2 → `None` tanpa `judge_rank`, seleksi
  kembali urut skor. `_run_ai_stages` dengan AI dimatikan: 12 kandidat, semua `scoring_mode=local`,
  tanpa error.
- **Uji AI hidup (6 November 2026, sesi lanjutan):** koneksi pulih sebagian. `rerank_candidates`
  berhasil pada 6 kandidat nyata (`[ai_scoring] rerank lintas batch: 6 kandidat → urutan …`) dan
  `judge_rank` terisi. Namun analisis penuh masih terputus: pada 18 kandidat, kelompok 2 dan 3
  gagal `HTTP 429` sehingga hanya kelompok 1 yang benar-benar dinilai AI. Karena itu skor campuran
  AI/lokal kini dilaporkan ke pengguna (lihat 2.13), bukan didiamkan. Setelah kuota penuh pulih,
  jalankan "Analisis ulang" pada satu proyek dan pastikan tidak ada catatan skor campuran.

### 2.13 Batas klip benar-benar selesai (Tier 2)
Masalah nyata (`079eb4a7ad`): 6 klip dengan skor 84–90, tetapi clip-6 berakhir "…anak-anak Indonesia
**juga**" (menggantung) dan clip-1/clip-3 dibuka di tengah pikiran. Sekarang batas klip diperiksa
secara deterministik, tanpa biaya API.
- `_closure_score(text)` di `backend/main.py` (~80 baris): tanda baca (`.` +10, `!`/`?` +9, `:` −8, `,` +2), preposisi/konjungsi/modal/
  determinan di akhir (−12…−15), verba transitif ber-`-kan`/`-i` (−12), angka di akhir (−8),
  penanda penutup (`intinya`, `sih`, `banget`, `aja` +4…+5), fragmen pendek (−3).
- `_is_boundary()` sekarang `_closure_score >= 5`. `_clip_windows()` mencoba dulu semua akhir
  yang tuntas; bila satu pun tidak ada (transkrip tanpa tanda baca), ia mengulang dengan
  `_legacy_boundary()` (tanda baca/jeda ≥0,6 s). Jadi daftar klip tidak pernah kosong.
- `_apply_ai_suggested_boundaries()` memanggil `_snap_ai_end()`: saran `suggested_end` AI hanya
  dipakai bila segmen terakhirnya tuntas. Bila belum, dicari segmen berikutnya dalam 8 detik yang
  tuntas dan masih ≤ `max_allowed`; kalau tidak ada, batas AI dipertahankan (tidak dipotong paksa).
- `context_segments` di `plan_clips` diperluas dari `i-3…j+3` ke maks. 8 segmen / ±10 detik di
  kedua sisi (tetap dibatasi jumlah segmen agar prompt tidak membengkak; `_score_batch` hanya
  mengirim segmen di luar klip).
- Start check: `_starts_mid_thought()` + `_shift_start_back()` menggeser awal klip maks. 3 segmen
  ke belakang bila kata pertamanya `karena/tapi/dan/yang/jadi/terus/kalau/so/and/but/…` dan durasi
  masih muat. Jarak antar segmen dibatasi 1,5 s agar tidak menyeret jeda panjang.
- Payoff look-ahead: `_extend_to_payoff()` memindai sampai 22 detik ke depan untuk pola
  `ternyata|akhirnya|intinya|gila|luar biasa|…|\\d+%|juta|miliar`; akhir digeser hanya bila skor
  payoff ≥ 6, mendarat di kalimat tuntas, dan durasi masih ≤ `max_duration`.
- Uji pada 5 proyek nyata (`079eb4a7ad`, `3482a81358`, `46fd435671`, `7edac97662`, `9bb1d846a5`):
  akhir klip menggantung turun dari 6/57, 2/30, 2/26, 9/45 menjadi **0** di semua proyek. Jumlah
  klip yang didapat sama, kecuali `079eb4a7ad` 57 → 53 (permintaan 60; kandidat yang tidak punya
  akhir tuntas kini dilewati alih-alih dipotong menggantung).
- Uji `_apply_ai_suggested_boundaries`: saran berakhir "…Ini menggantung karena" digeser ke segmen
  tuntas berikutnya; bila tidak ada batas tuntas dalam 8 detik, batas AI tidak diubah.
- Uji AI hidup pada `079eb4a7ad` (18 kandidat): kelompok 1 dinilai AI dan mengembalikan batas yang
  memang sudah tuntas (`ai_suggested_end` = `end`), jadi snapping tidak perlu bergerak; kelompok 2–3
  gagal `HTTP 429`. Temuan sampingan: skor campuran AI/lokal sebelumnya tidak dilaporkan. Sekarang
  `_run_ai_stages` menambahkan catatan "Penilaian AI hanya untuk X dari Y kandidat; sisanya memakai
  skor lokal A–G." Hanya catatan — skor dan urutan tidak diubah.
- Catatan: durasi klip sedikit bertambah (rata-rata 49,9 → 50,5 detik pada rentang 40–60), masih
  jauh di bawah `MAX_CLIP_SECONDS` = 90.

### 2.14 Energi audio `nrg` (Tier 3)
Prompt `_score_batch` sejak dulu menyebut `nrg`, tetapi nilainya tidak pernah dihitung sehingga
cabang itu mati.
- `_enrich_energy(audio, segments)` menghitung RMS dan puncak absolut per segmen dari audio
  16 kHz mono yang sudah dimuat Whisper (numpy saja; librosa/scipy tidak dipakai). Nilai
  dinormalisasi min–max seluruh video → `nrg` (rata-rata) dan `nrg_peak` (maks) dalam 0–1.
  Segmen < 0,2 detik atau di luar audio tidak diberi nilai.
- Dipanggil di `transcribe_video()` (jalur Whisper lokal) dan `_transcribe_api()` (audio yang sudah
  dimuat diteruskan, jadi tidak ada decode kedua).
- `plan_clips` meneruskan `nrg`/`nrg_peak` ke `transcript_segments` dan `context_segments`;
  `_score_batch` mengirimkannya ke AI. Prompt diperjelas: nilainya relatif terhadap video yang sama,
  hanya pendukung emosi, tidak boleh diklaim sebagai pengukuran absolut.
- Batasan: RMS terpengaruh jarak mic, musik, dan kompresi — bobot dimensi tidak diubah dan skor
  tetap 100% dari AI/lokal seperti sebelumnya. `nrg` hanya ada pada transkripsi **baru**; proyek
  lama perlu transkripsi ulang (bukan sekadar analisis ulang).
- Uji sintetis: audio 2 s pelan + 2 s keras + 2 s sunyi menghasilkan `nrg` 0,02 / 1,0 / 0,0 dan
  segmen di luar audio tanpa nilai; `audio=None` tidak mengubah segmen.

### 2.16 Perbaikan PTS rekaman otomatis saat daftar dibuka — DIBATALKAN (lihat 2.17)

### 2.17 Rekaman patah-patah: `repair()` melinierkan timestamp yang sudah benar
Gejala: hasil rekam layar terasa patah-patah dan audio bergeser makin lama.
Penyebab (terukur): `needs_repair()` membaca PTS packet dalam urutan decode. Dengan B-frame
urutan itu memang tidak naik, jadi **semua** rekaman sehat ikut ditandai, lalu `repair()`
menstempel ulang video ke grid 1/30 detik (`setts`). Akibatnya durasi video ≠ waktu nyata:
- rekam 15,5 s: video 14,73 s + audio 14,63 s (benar) → setelah repair video 13,90 s (5% cepat);
- `capture_20261106_223437.mp4`: 23,1 fps nyata tapi distempel 30 fps → video 379,6 s vs audio 489,5 s.

Perbaikan:
- `needs_repair()`, `repair()`, `repair_pending()`, `_repair_worker()` dan pemanggilannya dihapus.
  Timestamp asli dari SCK (commit 6497998) sudah monotonik dan memang yang dibutuhkan; repair
  tidak punya detektor yang sah lagi (window statis pun durasi videonya bisa lebih pendek dari audio).
- Rekaman kini diambil di **60 fps** (`screen_capture.start`): SCK hanya mengirim frame saat konten
  berubah, dan sampling 30 fps melewatkan ~4% frame sumber (gap 68 ms tiap ~1 s). Pada 60 fps semua
  frame sumber tertangkap (31,8 fps tersimpan, gap maksimum 55 ms). Konsekuensi: file ~2x lebih besar
  (bitrate 11,9 Mbps pada 1920x1032).
- Uji: rekam 15 s → video 14,33 s, audio 14,14 s, 411 frame, A/V selisih 0,19 s; rekam 12 s @60fps →
  video 11,52 s, audio 11,37 s, 366 frame. Tidak ada lagi penyuntingan setelah stop.
- **Tidak bisa dipulihkan:** 12 rekaman lama di `data/captures` sudah telanjur distempel 30 fps.
  Bisa diretime (stretch video ke durasi audio) kalau perlu, tapi frame yang hilang tidak kembali.

### 2.18 Upload tanpa batas ukuran
- `MAX_UPLOAD_MB` default `0` (tanpa batas); masih bisa dibatasi lewat environment variable
  (`MAX_UPLOAD_MB=4096`). `receive_upload` melewati pemeriksaan ukuran saat 0.
- Frontend mengikuti: `validateVideoFile` melewati pemeriksaan ukuran saat `max_mb` 0, dan teks
  "Maksimal N MB" hanya tampil bila ada batas.
- Pemakaian nyata: `POST /api/analyze-upload` pernah gagal 500 satu kali di log (penyebab tidak
  tercatat, belum didiagnosis); dua panggilan lain berhasil.

### 2.19 Koreksi subtitle dengan AI di Caption Editor
- Tombol **"Perbaiki subtitle (AI)"** di header Caption Editor (`/analyze`), dengan baris status
  progres. Tidak berjalan otomatis saat analisis.
- `backend/subtitle_ai.py`: `correct_batch()` mengirim satu batch (40 segmen) ke
  `ai_scoring.request_ai`; `apply_batch()` memvalidasi jawaban. Hanya ejaan, tanda baca,
  kapitalisasi, dan nama/istilah yang diperbaiki — tidak menerjemahkan.
- `POST /api/correct-captions/{job_id}`: membaca/menulis `analysis.json` secara atomik, mengembalikan
  daftar segmen penuh + `next_offset`. AI nonaktif atau tanpa key → 503; jawaban AI rusak → 502.
- Jaminan: timestamp dan jumlah segmen tidak berubah. Jawaban yang tidak lolos validasi (id tidak
  dikenal, teks kosong, membengkak > 3× panjang asli, bukan JSON) memakai teks asli.
- Uji: `scripts/selfcheck_subtitle_ai.py` → OK (tanpa jaringan). Di log app: 3 batch 200 lalu 1 batch
  502 (jawaban AI tidak valid atau penyedia gagal; data lama utuh). Belum ada bukti satu putaran penuh
  selesai sampai `done`.
- Spec dan rencana: `docs/superpowers/` (checklist di file rencana belum dicentang, meski kodenya selesai).
- Catatan: `clip.transcript` (teks tampilan per klip) tidak ikut diperbarui; caption render memakai
  `segments` yang dikirim frontend. Segmen tersimpan kembali hanya dengan `start`, `end`, `text`
  (`nrg`/`nrg_peak` di `analysis.json` hilang setelah tombol dipakai — tidak berpengaruh karena
  analisis selalu mentranskripsi ulang).

### 2.20 Repo dibersihkan sebelum dipublikasikan (5 Desember 2026)
- Riwayat git ditulis ulang: email commit diganti ke alamat noreply GitHub, dan file berikut dibuang
  dari **semua** commit: `backend/output_settings.json`, `data/output_settings.json`,
  `backend/bin/window_capture` (hasil compile), `frontend/app/analyze/page.js.source-position-backup`,
  `requirements.backup.txt`. Riwayat lama tersimpan lokal di `refs/backup/pre-public-20261205`
  (jangan di-push).
- Itu semua kini diabaikan lewat `.gitignore`. Backend memakai nilai bawaan (`output_dir` kosong)
  bila `output_settings.json` tidak ada, dan helper rekam layar dibangun ulang otomatis saat
  pertama dipakai (`screen_capture.ensure_binary`), jadi clone baru tetap jalan.
- Dua file backup yang dibuang dari git disimpan di `backups/dari-git-20261205/`.
- Ditambahkan `LICENSE` (MIT); README ditulis ulang.
- `requirements.txt` dilengkapi `opencv-python-headless` dan `pillow` (sebelumnya tidak tercantum
  padahal diimpor `main.py`, jadi clone baru gagal import).

### 2.22 Key & pengaturan keluar dari bundle (5 Desember 2026)
Masalah: `build_app.sh` menyalin `backend/` tanpa mengecualikan `ai_settings.json` dan
`transcription_settings.json`, jadi setiap build `.app` membawa API key asli. Pengaturan yang diisi
lewat UI app juga tersimpan di dalam bundle, sehingga hilang tiap build ulang.
- `backend/appenv.py` (baru): `user_settings_dir()` — folder dari `MENOCLIPPER_USER_SETTINGS` bila
  diisi, jika tidak folder `backend/`. `ai_scoring.SETTINGS_FILE` dan `transcription.SETTINGS_FILE`
  memakainya; penyimpanan membuat foldernya bila belum ada (hak akses file tetap 600).
- `launcher.swift`: `resolveSettingsDir()` → `~/Library/Application Support/MenoClipper` (atau env
  yang sama); foldernya dibuat saat backend dijalankan dan path-nya diteruskan lewat env.
- `build_app.sh`: mengecualikan `ai_settings.json`, `transcription_settings.json`,
  `output_settings.json`, `.DS_Store`, `*.bak-*`, `*.source-position-backup`; build **gagal** bila
  `*_settings.json` tetap ada di `Resources/backend` (dicek setelah rsync dan sebelum signing).
- `scripts/make_dmg.sh` (baru): DMG dari **salinan** bundle — `defaults.json` dikosongkan (app
  memakai folder data pemakai), ditambah `THIRD-PARTY-NOTICES.txt` + `licenses/`
  (`scripts/third_party_notices.py`), ditandatangani ulang dengan identitas build. Menolak berjalan
  bila bundle memuat file pengaturan. Hasil: `dist/MenoClipper-<versi>-macos-<arsitektur>.dmg`.
- `scripts/selfcheck_settings_location.py` (baru): lokasi file pengaturan di kedua mode, simpan +
  baca ulang ke folder sementara, hak akses 600, dan key uji tidak bocor ke file asli.
- Migrasi di mesin ini: key yang tadinya hanya ada di dalam bundle lama disalin ke
  `~/Library/Application Support/MenoClipper/` (hak akses 600, checksum cocok) sebelum build ulang.
  Mode pengembangan tetap memakai `backend/ai_settings.json` dan
  `backend/transcription_settings.json` — dua salinan terpisah seperti sebelumnya (app bundle dan
  source tidak berbagi pengaturan).
- Catatan lisensi: bundle membawa ffmpeg/ffprobe (GPL-3.0-or-later), libx264/x265 (GPL-2.0-or-later)
  dan pustaka lain; teks GPLv3 + lisensi Node disertakan di `Resources/licenses/`, teks lisensi
  paket Python ada di tiap `*.dist-info` di dalam venv bundle.

### 2.23 Launcher: pemeriksaan kesiapan lewat socket (5 Desember 2026)
Masalah: sejak 10 November hampir setiap peluncuran app berakhir
`GAGAL: Port 3000 dipakai aplikasi lain, atau frontend gagal start.` (atau `Server tidak siap dalam 3 menit.`)
setelah menunggu 3 menit, padahal kedua server sudah sehat — UI hanya bisa dibuka manual di browser
dan status app menulis "Gagal". Dari `app.log`: gagal pada 10, 13, 17, 23 November dan 1 Desember;
berhasil hanya sekali (11 November).
- Penyebab aslinya **tidak berhasil direproduksi**: `httpOK` lama memakai `URLSession`, dan pola
  pemanggilan yang sama dari CLI selalu menjawab. Jadi yang diganti mekanismenya, bukan menebak
  penyebab. Kalau "GAGAL" muncul lagi, log sekarang sudah mencantumkan status HTTP dan status port.
- `scripts/launcher_http.swift` (baru): `httpStatus(_:)` membuka socket ke `127.0.0.1:<port>`
  (connect non-blocking + `poll`), mengirim `GET <path> HTTP/1.0`, lalu membaca baris status;
  `httpOK` = kode di bawah 500. Tanpa URLSession, jadi tidak ikut proxy sistem/kebijakan transport.
  Launcher memeriksa `http://127.0.0.1:8000/api/projects` dan `http://127.0.0.1:3000/`.
- Swift hanya mengizinkan pernyataan tingkat-atas di `main.swift`: kode utama dibungkus
  `runLauncher()` di `launcher.swift`, dan `scripts/main.swift` hanya memanggilnya.
- `scripts/selfcheck_launcher_http.sh`: mengompilasi `launcher_http.swift` bersama server HTTP
  lokal → menjawab 200, 404, dan `nil` untuk port tertutup.
- Hasil: dua peluncuran dengan launcher baru (5 Desember 17:55 dan 18:21) → `Server siap.` dalam
  11 dan 7 detik, UI terbuka otomatis. `app.log` tetap tempat pertama untuk mengecek.

### 2.24 Rilis v1.0.0 (5 Desember 2026)
- **Bundle:** `dist/MenoClipper.app` dibangun dari commit `ea18a54` dengan `MENOCLIPPER_APP_PATH`
  (app lama tetap jalan selama build, lalu ditukar). Saat diverifikasi: 9 file backend di bundle
  identik dengan sumber, frontend dari build yang sama, launcher identik dengan kompilasi ulang dari
  sumber, tanpa file pengaturan dan tanpa `.DS_Store`.
- **DMG:** `dist/MenoClipper-1.0.0-macos-x64.dmg` — 476 MB, SHA-256
  `178000bd7a08ac8b7122e6446a475cc61a9cd9ab72b4f3ed291401e9ed076cfc`, diterbitkan sebagai GitHub
  Release `v1.0.0`. Isi volume: `MenoClipper.app`, pintasan `Applications`, `Cara memasang.txt`.
- **Yang berubah menjelang rilis:** judul tab browser & API docs memakai nama MenoClipper (masih
  tertinggal nama lama di `layout.js` dan `main.py`), `.DS_Store` dibuang dari bundle dan DMG,
  `make_dmg.sh` diperbaiki (variabel `STAGED` belum didefinisikan — skripnya gagal tepat sebelum
  DMG dibuat; pelajaran: jalankan skrip build **utuh**, bukan per bagian).
- **Verifikasi sebelum terbit** (ulangi urutan ini untuk rilis berikutnya):
  1. `scripts/verify_relocatable.sh dist/MenoClipper.app` → OK. Salinan bundle dijalankan sebagai
     pengguna baru di sandbox yang menolak membaca folder proyek dan folder rumah asli; `home` di
     `pyvenv.cfg` ditunjuk ke path yang tidak ada seperti di komputer orang.
  2. `./scripts/make_dmg.sh` lalu `python3 scripts/verify_dmg.py dist/<berkas>.dmg` → OK: isi volume,
     `defaults.json` kosong, notis lisensi, tanda tangan, tanpa berkas terlarang, nilai key → 0
     berkas, path folder rumah → 0 berkas.
  3. App dari bundle baru: `Server siap.` 7 detik, judul tab "MenoClipper", key AI & transkripsi
     terbaca dari Application Support.
  4. Empat `scripts/selfcheck_*` → OK.
- **Belum teruji:** Apple Silicon (Rosetta 2), pemasangan di Mac lain sungguhan (baru simulasi
  sandbox), klik kanan → Open / *Open Anyway* di Mac tanpa sertifikat lokal.

### 2.25 Preset Gaming memilih layout, dan gaming masuk README (6 Desember 2026)
Sebelumnya preset beranda (termasuk **Gaming**) hanya jadi label proyek: backend tidak pernah
membacanya, dan halaman `/analyze` selalu mulai dari layout `center`. Jadi memilih Gaming tidak
mengubah apa pun.
- `analyzeOptions.js`: `PRESET_LAYOUTS` (`gaming` → `gaming_split`, `gaming-full` → `gaming_overlay`),
  `presetLayout()` (aman terhadap nilai tak dikenal maupun kunci prototipe seperti `__proto__`), dan
  `initialLayout(search)`.
- Beranda (`page.js`): `analyzeHref()` menambahkan `&preset=…` **hanya** kalau preset itu punya layout
  awal — dipakai saat analisis selesai, membuka proyek dari Recent, dan setelah "Analisis ulang".
- Halaman hasil (`analyze/page.js`): satu `useEffect` membaca `?preset=` sekali saat dibuka dan
  menyetel layout awalnya. Setelah itu pilihan layout tetap milik pengguna; proyek lama (tanpa
  `?preset=`) tetap mulai dari `center` seperti sebelumnya.
- Diuji: 15 kasus fungsi murni (`presetLayout`/`initialLayout`, termasuk nilai kosong dan kunci
  prototipe) → OK; `next build` → OK tanpa peringatan lint. Lalu diuji nyata di browser terhadap app
  yang sudah dibangun ulang, memakai proyek `7edac97662` (20 klip):
  - `/analyze?job_id=…&preset=gaming` → layout terpilih **gaming_split**;
  - `…&preset=gaming-full` → **gaming_overlay**;
  - tanpa `preset` atau `preset=podcast` → **center** (perilaku lama);
  - dari beranda, klik proyek ber-preset `gaming` → URL `/analyze?job_id=…&preset=gaming`; proyek
    ber-preset `podcast` → tanpa parameter `preset`.
  Data proyek uji disisipkan ke `localStorage` hanya selama pengujian dan sudah dibersihkan lagi.
- README: bagian **5. Gaming** (Pemakaian), butir Fitur, catatan di tabel layout, dan dua keterbatasan
  (jendela vertikal gameplay; editor Reaction custom `/obs` baru diuji lewat API). Bagian setelahnya
  bergeser ke 6 & 7.
- **Catatan:** perubahan ini sudah masuk ke bundle dan DMG rilis v1.0.1 — lihat 2.26.


### 2.26 Rilis v1.0.1 (6 Desember 2026)
- Versi app kini dari satu tempat: `VERSION`/`BUILD` di `scripts/build_app.sh` (dulu angka `1.0.0`
  tertanam di blok Info.plist). Naikkan keduanya tiap rilis; `make_dmg.sh` membaca versinya dari
  Info.plist untuk nama berkas DMG.
- Bundle dibangun ulang dengan versi **1.0.1** dan ditukar saat app idle (`Server siap.` 24 detik,
  endpoint 200). Saat diverifikasi: berkas backend di bundle identik dengan sumber, chunk beranda
  memuat peta preset, tanpa file pengaturan, tanpa `.DS_Store`, tanda tangan valid, dan
  `verify_relocatable.sh` → OK.
- DMG: `dist/MenoClipper-1.0.1-macos-x64.dmg` — 480 MB (503.751.760 byte), SHA-256
  `f3dc11a9838a7ed893720e737ef6116362db4377ed1cde0bd55dd6d7fb06e969`. `verify_dmg.py` → OK (isi
  volume, `defaults.json` kosong, notis lisensi, tanda tangan, tanpa berkas terlarang, nilai key → 0,
  path folder rumah → 0). Versi di dalam DMG 1.0.1 (build 2), `Cara memasang.txt` menyebut 1.0.1.
- Diterbitkan sebagai GitHub Release **v1.0.1** (tag di `fb462ad`). Rilis v1.0.0 tetap ada.
- DMG 1.0.0 lama masih ada di `dist/`; boleh dihapus kapan saja — yang dibagikan sudah 1.0.1.


---

## 3. Yang belum selesai / perlu dilanjutkan

Prioritas dari atas.

### P1 — Drift audio/video karena frame hilang — SELESAI (lihat 2.17)
Penyebabnya ternyata `repair()` sendiri: ia distempel untuk semua rekaman dan membuat video lebih
pendek dari audio. Setelah 2.17, timestamp SCK dipakai apa adanya dan A/V berselisih <0,2 s.
Sisa: rekaman lama yang sudah telanjur distempel tidak bisa dikembalikan timing aslinya.
Untuk geser **tetap** (offset konstan), pakai tombol "Simpan audio tergeser" di `/obs` (2.5).

### P0 — Tier 2 & Tier 3 sudah dikerjakan (lihat 2.13 & 2.14)
Sisa pekerjaan, bukan rencana:
- **Uji end-to-end dengan AI hidup** untuk Tier 2: jalur `_apply_ai_suggested_boundaries` +
  penyelesaian batas sudah teruji dengan saran batas buatan dan dengan AI dimatikan, dan sebagian
  dengan AI hidup (kelompok 1 `079eb4a7ad`), tetapi belum lewat satu analisis penuh karena kuota
  `HTTP 429` masih menghalangi kelompok lain. Setelah kuota pulih, jalankan "Analisis ulang" pada
  satu proyek dan pastikan catatan "skor campuran" tidak muncul.
- **`nrg` pada proyek lama**: hanya transkripsi baru yang punya `nrg`. Untuk melihat efeknya,
  transkripsi ulang satu proyek (bukan hanya analisis ulang), lalu bandingkan skor AI.
- Bila hasil klip terasa terlalu "aman" (banyak akhir datar), naikkan ambang `_is_boundary` dari 5
  ke 6–7. Jangan turunkan di bawah 5: clip-6 ("…Indonesia juga", skor 4) akan lolos lagi.
- `_extend_to_payoff` masih konservatif (butuh skor payoff ≥ 6 dan akhir tuntas). Kalau klip masih
  terpotong sebelum klimaks, perlebar `limit` (22 detik) atau tambah pola payoff khas podcast.

### P1 — Uji end-to-end `/obs` setelah semua perubahan
Sudah diuji sebagian (render mediashare, mediashare otomatis, watermark, simpan, pop up), tapi belum dilakukan satu putaran penuh yang mencakup:
- semua 8 layout dirender dari UI (bukan API),
- editor Reaction custom lewat drag/resize/ganti rasio di browser (baru diuji lewat API),
- watermark tanpa ikon,
- rekaman panjang (10–30 menit).

### P1 — Akurasi pelacakan mediashare pada rekaman asli
Pelacakan `media_share_auto` baru diuji pada video sintetis dan rekaman pendek. Yang belum:
- rekaman live mediashare asli (mis. `DEANKT LIVE MEDIASHARE`) — file contohnya tidak ada di disk saat sesi ini,
- jendela PiP yang berubah ukuran bertahap (bukan pindah posisi),
- PiP tanpa border/tepi jelas (mis. PiP menyatu dengan background).

Kalau hasil meleset: naikkan "cek tiap 1 detik" (lebih rapat) atau pakai Mediashare manual. Penanda segmen "area ditahan" berarti tidak ada deteksi baru di rentang itu.

### P2 — Pilihan bahasa di halaman analisa masih memakai daftar terpisah
`/analyze` memakai `LANGUAGE_OPTIONS` dari `app/analyzeOptions.js`; `/obs` mengimpor daftar yang sama. Kalau menambah bahasa, ubah satu sumber itu saja.

### P2 — Gaya caption di `/obs` masih terbatas
Hanya 8 template bawaan. Belum ada pengaturan font/ukuran/posisi/animasi seperti di `/analyze` (`CaptionStylePanel`). Bisa dipakai ulang komponen itu di `/obs`.

### P3 — Kebersihan repo
- Ada **86 file cadangan** (`*.bak`, `*.backup`, `*.removed-*`) tersebar (backend & frontend). Belum dihapus karena mungkin masih dipakai sebagai rujukan.
- `data/renders/` berisi render lama podcast (~6.3 GB, file `46fd435671_*` dan `7edac97662_*`). **Sengaja belum dihapus** — bukan artefak test saya.
- Belum ada automated test untuk endpoint baru (`/api/obs/render`, `/api/renders/save`, `/api/recording-info`, `/api/recording-frame`, `/api/recording-media-plan`, `/api/capture/*`). Semua pengujian manual.

### P2 — Komponen GPL di DMG rilis (keputusan pemilik repo)
Rilis publik membawa ffmpeg/ffprobe (GPL-3.0-or-later) dan libx264/x265 (GPL-2.0-or-later). Sudah
disertakan: `THIRD-PARTY-NOTICES.txt`, teks GPLv3, dan tautan sumber upstream. **Belum diputuskan:**
perlu atau tidaknya menawarkan salinan sumber (*written offer*) di halaman rilis, atau cukup
menunjuk ke sumber resmi build yang dipakai (evermeet.cx untuk ffmpeg, Homebrew untuk ffprobe).
Bukan keputusan teknis — tanyakan ke pemilik repo sebelum rilis berikutnya.

### P3 — Aksesibilitas tambahan
Focus trap, Escape, dan kunci scroll sudah ada. Belum: `aria-live` untuk status render, dan focus ring khusus pada beberapa tombol lama di `/analyze`.

---

## 4. Struktur file penting

### Backend
| File | Isi |
|---|---|
| `backend/main.py` | Semua endpoint, pipeline render, transkripsi (+`_enrich_energy`), `plan_clips`, `_closure_score`/`_is_boundary`/`_extend_to_payoff`, `_select_ranked_clips`, `_rank_order`, `_run_ai_stages`, `_render_recording_range`, `save_render` |
| `backend/ai_scoring.py` | Skor AI per batch (`_score_batch`, `score_candidates`), kalibrasi prompt, `nrg` di prompt, `rerank_candidates` (juri lintas batch → `judge_rank`), koreksi transkrip, metadata viral |
| `backend/subtitle_ai.py` | Koreksi subtitle dengan AI: prompt editor, `correct_batch`, `apply_batch` (validasi jawaban) |
| `backend/layouts.py` | Filter graph 9:16: `talking_head`, `blur_landscape`, `split_two`, `gaming_*`, `media_share`, `_contain` |
| `backend/mediashare.py` | Pelacakan jendela PiP mediashare (`track`, `plan`, `preview`) |
| `backend/obs_recordings.py` | Daftar rekaman OBS + app, resolve, cut |
| `backend/screen_capture.py` | Rekam window (build binary, session, status, stop) |
| `backend/window_capture.swift` | Sumber helper ScreenCaptureKit |
| `backend/appenv.py` | `user_settings_dir()` — lokasi file pengaturan (lihat 2.22) |
| `backend/captions.py` | Template & gaya caption, ASS |
| `backend/savedir.py` | Folder output, `copy_render`, `unique_path` |
| `backend/football_api.py` | Endpoint Football Highlights |
| `backend/football_scoreboard.py` | OCR skor, jam, kickoff |
| `backend/football_render.py` | Pemilihan & kompilasi klip football |
| `backend/live_recorder.py` | **DIHAPUS** |

### Frontend
| File | Isi |
|---|---|
| `frontend/app/page.js` | Beranda + pop up Pengaturan AI |
| `frontend/app/obs/page.js` | Halaman Rekaman Layar + pop up preview |
| `frontend/app/analyze/page.js` | Hasil analisa + pop up Caption |
| `frontend/app/useModal.js` | Hook dialog (Escape, focus trap, kunci scroll) |
| `frontend/app/recording/GamingLayoutPanel.js` | Panel layout gaming & mediashare |
| `frontend/app/recording/recording-ui.module.css` | Semua gaya `/obs` |
| `frontend/app/analyze/GamingCustomEditor.js` | Editor area (dipakai gaming & mediashare) |
| `frontend/app/analyze/customLayoutMath.js` | Matematika area + `defaultMediaShare` |
| `frontend/app/globals.css` | Gaya beranda/analisa + `languageBar`, `workspaceBar`, `dialogCard` |
| `frontend/app/live/` | **DIHAPUS** |

### Bundling `.app`
| File | Isi |
|---|---|
| `scripts/build_app.sh` | Build `dist/MenoClipper.app` (frontend, backend, runtime, ikon, signing); gagal bila file pengaturan ikut ke bundle |
| `scripts/launcher.swift` | Launcher menu bar: orkestrasi backend/frontend, login item, log (tanpa WebKit; UI dibuka di browser) |
| `scripts/launcher_http.swift` | `httpStatus`/`httpOK` lewat socket (pemeriksaan kesiapan, lihat 2.23) |
| `scripts/main.swift` | Titik masuk launcher (hanya memanggil `runLauncher()`) |
| `scripts/bundle_ffprobe.py` | Salin ffprobe + library, tulis ulang load command, sign |
| `scripts/slim_venv.py` | Buang paket Python yang tidak dipakai dari venv bundle |
| `scripts/make_signing_cert.sh` | Sertifikat self-signed "MenoClipper Local Signing" |
| `scripts/make_dmg.sh` | DMG rilis dari salinan bundle (lihat 2.22) |
| `scripts/third_party_notices.py` | Menulis `THIRD-PARTY-NOTICES.txt` + `licenses/` |
| `scripts/verify_relocatable.sh` | Salinan bundle dijalankan sebagai pengguna baru di sandbox (bisa pindah Mac?) |
| `scripts/verify_dmg.py` | Memasang DMG baca-saja: isi, berkas terlarang, nilai key, path rumah |
| `scripts/selfcheck_*.sh/.py` | Uji mandiri tanpa jaringan: socket HTTP, folder data/pengaturan launcher, lokasi pengaturan, koreksi subtitle |
| `frontend/next.config.mjs` | `output: "standalone"` (wajib untuk bundle) |

### Endpoint baru (ringkas)
```
GET  /api/recording-info?name=            → lebar, tinggi, durasi rekaman
GET  /api/recording-frame?name=&t=&w=     → JPEG frame untuk editor
GET  /api/recording-media-plan?name=&start=&end=&step=&previews=
                                          → segmen area PiP + frame contoh berkotak
POST /api/obs/render                      → render 9:16 dari rekaman
POST /api/renders/save                    → salin file render ke folder output
GET  /api/capture/windows                 → daftar window
POST /api/capture/start | /{id}/stop      → mulai/stop rekam
POST /api/correct-captions/{job_id}        → koreksi subtitle satu batch dengan AI (2.19)
```

`POST /api/obs/render` menerima: `name, start, end, caption, caption_template, layout, layout_params, language, save_copy, source_label, source_icon`.

`layout` yang didukung: `center`, `blur_landscape`, `talking_head`, `gaming_custom`, `multicam_auto`, `split_two`, `media_share`, `media_share_auto`.

`layout_params` untuk `media_share_auto`: `ratio, swap, fit, face, media?, step?, segments?`.
`segments` = `[{start, end, region:{x,y,w,h}, detected?}]` (detik relatif awal klip). Tanpa `segments`, backend mendeteksi sendiri.

---

## 5. Kendala teknis yang diketahui

1. **ScreenCaptureKit**: hanya mengirim frame saat konten berubah — window statis ~5 fps, window beranimasi ~30-32 fps. Rekaman diambil di 60 fps agar tidak ada frame sumber yang terlewat (file ~2x lebih besar). Durasi rekaman bisa melebihi waktu stop ~0.5 s. Sesi rekaman hilang bila backend restart (file di disk aman). Window yang benar-benar statis bisa berakhir dengan track video sangat pendek (frame terakhir di awal) walau audio tetap panjang.
2. **Deteksi wajah** untuk multicam/2 speaker bisa tertipu wajah di dalam video yang ditonton. Untuk kontrol penuh, pakai Reaction custom atau Mediashare.
3. **Whisper**: transkripsi 6 detik klip ≈ 5 detik proses. Klip panjang = menunggu lebih lama.
4. **"Simpan ke folder"** menyalin file yang sedang tampil. Kalau layout/subtitle diubah setelah render, klik "Render klip" lagi untuk versi baru.
5. **Live sudah dihapus** — jangan mengembalikan endpoint `/api/live/*` kecuali memang diminta.
6. **Mediashare otomatis** bergantung pada border jendela yang stabil. PiP tanpa tepi jelas atau yang menyatu dengan background bisa tidak terdeteksi (UI menandainya, dan render jatuh ke area manual). Resolusi sampel 480px; PiP sangat kecil (< ~10% lebar frame) bisa terlewat.
7. **Target macOS: 13.0 ke atas (keputusan).** Launcher, Python, dan ffprobe dibangun dengan `minos` 13.0 (node 13.5). Rekam window in-app memakai ScreenCaptureKit (12.3+), jadi macOS 10.15 tidak didukung dan tidak akan dikerjakan kecuali diminta ulang.
8. **App bundle terikat arsitektur mesin build** (Python framework-nya x86_64 di mesin ini). Node di-*thin* mengikuti arsitektur Python. Membangun ulang di Apple Silicon menghasilkan bundle arm64 — jangan dicampur.
9. **Bundle belum di-notarize.** Ditandatangani dengan sertifikat self-signed lokal (`MenoClipper Local Signing`, dibuat oleh `scripts/make_signing_cert.sh`), bukan Developer ID. Di komputer ini aman; kalau dipindah ke Mac lain, buka dengan klik kanan → Open, atau `xattr -dr com.apple.quarantine`. DMG rilis sama saja: ditandatangani ulang dengan sertifikat yang sama, dan `Cara memasang.txt` di dalamnya menjelaskan langkahnya (termasuk "Open Anyway" di macOS 15+).
10. **Bundle memakai port 8000 & 3000.** Kalau port sedang dipakai proses lain, app memakai proses yang sudah jalan (kalau sehat) atau menampilkan pesan gagal di menu ikon + log.
11. **Ukuran ±1.4 GB** — mayoritas torch (551 MB, wajib untuk openai-whisper) dan runtime Python/Node. Model Whisper tidak ikut; diunduh ke `~/.cache/whisper`.
12. **Kuota AI (per 6 November 2026): `HTTP 429`.** Penyedia `Google (Gemini API)` /
    `gemini-3.5-flash` membalas `HTTP 429: terlalu banyak request atau kuota habis` untuk semua
    panggilan, termasuk `request_ai` satu baris. Ini **bukan** bug kode: ketika terjadi,
    `_run_ai_stages` mencatat "AI tidak dipakai, memakai skor lokal A–G" dan seluruh pipeline
    tetap jalan dengan `scoring_mode=local`. Untuk menguji jalur AI, tunggu kuota pulih atau ganti
    provider/model di Pengaturan AI. Jangan "memperbaiki" dengan retry tanpa batas atau menaikkan
    frekuensi batch. Pada sesi lanjutan koneksi sempat pulih (satu panggilan uji + rerank berhasil),
    lalu 429 kembali saat menilai 3 kelompok — jadi batasnya per menit, bukan permanen.
13. **Hasil build menanam path absolut mesin build.** Next.js menulis `/Applications/youtube-clipper-mvp/frontend/…`
    di `outputFileTracingRoot` dan manifes modul; `venv/pyvenv.cfg` berisi `home = <path bundle saat build>`;
    skrip di `venv/bin` memakai shebang proyek. Tidak satu pun dipakai saat runtime — dibuktikan oleh
    `scripts/verify_relocatable.sh` (sandbox menolak membaca folder proyek). Jangan "memperbaiki" dengan
    mengganti path di dalam hasil build.

---

## 6. Checklist untuk sesi baru

1. Jalankan backend + frontend (bagian 1), pastikan `curl http://127.0.0.1:8000/api/projects` → 200.
2. Kalau menyentuh Python: restart uvicorn. Kalau menyentuh JS/CSS: `next build` + restart `next start`.
3. Kalau menyentuh Python/JS/CSS dan ingin memperbarui `.app`: jalankan `./scripts/build_app.sh` (~9 menit). Bundle **tidak** memakai file proyek secara langsung — semuanya disalin.
4. Sebelum menghapus file di `data/renders/` atau folder output, **tanya dulu** — keduanya berisi data pengguna.
5. Kalau menambah dependency Python, pastikan diimpor langsung oleh `backend/*.py`; kalau tidak, `scripts/slim_venv.py` akan membuangnya dari bundle.
6. **Jangan pakai `python3` sistem untuk menguji backend.** `cv2`/`torch` tidak ada di sana. Pakai
   `cd /Applications/youtube-clipper-mvp && .venv/bin/python -c "from backend import main"`.
   Untuk uji cepat tanpa import penuh, `cd backend && python3 -c "import ai_scoring"` cukup
   (ai_scoring tidak butuh cv2).
7. **`timeout` tidak tersedia di zsh mesin ini** (`command not found: timeout`). Batasi waktu dengan
   parameter `timeout` pada tool shell, bukan perintah `timeout`.
8. **Bundle yang sedang berjalan tidak otomatis memakai kode baru.** Setelah `build_app.sh`, proses
   lama tetap hidup (cek `ps aux | grep MenoClipper`). Tutup lewat menu **Keluar MenoClipper** lalu
   buka lagi — jangan `pkill` node/uvicorn saat render atau build berjalan.
9. **Status build terakhir (5 Desember 2026 18:17):** `dist/MenoClipper.app` dibangun dari commit
   `ea18a54` dan saat diverifikasi identik dengan sumber (lihat 2.24). Rilis `v1.0.0` dibuat dari
   bundle ini. Setelah mengubah kode, bangun ulang — bundle yang sedang dijalankan **tidak** perlu
   ditutup selama build: `MENOCLIPPER_APP_PATH=dist/.staging/MenoClipper.app ./scripts/build_app.sh`,
   lalu keluar lewat menu **Keluar MenoClipper**, ganti bundlenya, dan buka lagi. Jangan `pkill`
   saat render/build berjalan.
10. **Uji analisis memakai proyek nyata, bukan video baru.** `data/videos/079eb4a7ad/analysis.json`
    (6 klip, skor 84–90) adalah bukti masalah kalibrasi; `46fd435671` (skor AI 22–32) dan
    `7edac97662` (20 klip) berguna sebagai pembanding distribusi skor. Jangan hapus `analysis.json`
    proyek lama — beberapa masih menyimpan skor formula 70/30.
11. **Repo sekarang publik.** Jangan pernah memasukkan key, path pribadi, atau file pengaturan
    runtime (`ai_settings.json`, `transcription_settings.json`, `output_settings.json`) ke git —
    semuanya sudah diabaikan `.gitignore`, jadi jangan memaksa dengan `git add -f`. Commit memakai
    alamat noreply GitHub (`git config --local user.email` di repo ini).
12. **Membagikan app:** pakai `./scripts/make_dmg.sh`. Jangan meng-zip `dist/MenoClipper.app`
    secara manual. Sebelum menerbitkan jalankan `scripts/verify_relocatable.sh` dan
    `scripts/verify_dmg.py` (daftar lengkapnya di 2.24); keduanya keluar dengan kode 1 bila ada
    yang tidak benar.
13. **Nama modul Swift mengikuti nama file keluaran.** Untuk membandingkan launcher di bundle
    dengan kompilasi ulang dari sumber, pakai `-o …/MenoClipper` (nama lain membuat isi
    `__text`/`__cstring` berbeda walau sumbernya sama). Bandingkan isi seksi dengan
    `otool -s __TEXT __text` setelah `codesign --remove-signature` pada salinan binari.

