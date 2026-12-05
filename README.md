# MenoClipper ✂️

Aplikasi **pemotong klip video** yang jalan **lokal di Mac**. Tempel URL YouTube atau unggah video sendiri, Whisper membuat transkrip bergaris waktu, AI memilih momen yang paling layak dipotong, lalu FFmpeg merender video vertikal **9:16** dengan caption yang dibakar ke dalam video. Antarmukanya berupa halaman web lokal yang dibuka di browser — semua proses tetap berjalan di komputer sendiri.

> *Local-first clipping studio for podcasts, gameplay, streams and football matches on macOS — Python + Next.js. AI is optional; nothing is uploaded anywhere you did not configure.*

Output: MP4 **H.264 + AAC**, **1080×1920 (vertikal)**, CRF 20, `+faststart`.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-macOS%2013%2B-lightgrey.svg)
![Stack](https://img.shields.io/badge/stack-FastAPI%20%2B%20Next.js-2ea44f)

## Kenapa lokal?

- **Semua di komputer sendiri.** Video, transkrip, dan hasil render tidak diunggah ke mana pun. API hanya dipanggil kalau Anda menyiapkan AI sendiri.
- **AI opsional.** Tanpa API key aplikasi tetap jalan penuh memakai formula lokal, dan halaman hasil selalu memberi tahu mode mana yang dipakai.
- **Key disimpan lokal** — di `~/Library/Application Support/MenoClipper/` pada app bundle, atau di file yang diabaikan git saat dijalankan dari source — dan tidak pernah dikembalikan oleh API (yang tampil hanya `••••••` + 4 karakter terakhir).
- **Tanpa langganan, tanpa antrean render.**

## Unduh

Build siap pakai ada di halaman [Releases](https://github.com/romaneza/youtube-clipper-mvp/releases/latest) (DMG, macOS Intel). App-nya tidak ditandatangani dengan Developer ID, jadi buka dengan **klik kanan → Open**; di macOS 15 atau lebih baru lewat *System Settings → Privacy & Security → Open Anyway*. Di Apple Silicon berjalan lewat Rosetta 2 (belum diuji).

Setelah dibuka, MenoClipper hidup sebagai ikon **M** di menu bar dan UI-nya terbuka di browser (`http://127.0.0.1:3000`). Kalau lebih suka menjalankan dari source, lanjut ke Instalasi.

## Fitur

- 🎙 **Podcast Clips** — dari URL YouTube atau file lokal (`.mp4 .mov .mkv .webm .avi .m4v`, tanpa batas ukuran). Transkrip → kandidat klip → nilai → render.
- ⚽ **Football Highlights** — mencari momen penting dari suara penonton, peluit, kata kunci komentator, dan perubahan skor di papan skor. Rangkuman pertandingan 16:9 atau klip 9:16.
- 🖥 **Rekam layar** — rekam satu window langsung dari aplikasi (ScreenCaptureKit), atau pakai rekaman OBS yang sudah ada.
- 🎮 **Gaming (gameplay + facecam)** — gameplay di atas + facecam di bawah, gameplay penuh + facecam kecil di pojok, atau atur areanya sendiri lewat editor drag. Facecam dideteksi otomatis dari video, dan caption diletakkan di area gameplay supaya tidak menutupi facecam.
- 🧠 **Skor klip dari AI** — lima dimensi viral (hook, puncak emosi, kejelasan mandiri, pemicu share, nilai tonton ulang), skala 0–100. Tanpa AI: formula lokal A–G.
- ⚖️ **Juri lintas batch** — satu panggilan tambahan membandingkan para finalis secara langsung, supaya klip dari batch berbeda bisa diurutkan.
- ✂️ **Batas klip yang tuntas** — klip tidak boleh berakhir menggantung di tengah kalimat, awal yang terlanjur di tengah pikiran digeser mundur, dan akhir diperpanjang kalau klimaksnya tepat di depan.
- ✍️ **Caption Editor** — sunting, cari, tambah/hapus caption, **Perbaiki subtitle (AI)**, plus judul & hashtag dari AI untuk tiap klip.
- 🔤 **8 template caption + editor gaya lengkap** — font, ukuran, warna, outline, jumlah kata, posisi, animasi. Dirender dengan libass.
- 🖼 **8 layout 9:16** — termasuk editor area drag + resize, deteksi facecam otomatis, dan **Mediashare otomatis** yang melacak jendela PiP yang berpindah-pindah.
- 📁 **Simpan ke folder** — hasil render bisa disalin otomatis ke folder pilihan (dialog bawaan macOS).
- 🕘 **Recent Projects** — proyek podcast dan football bisa dibuka lagi dari beranda.
- 📦 **App `.app` (opsional)** — kalau tidak mau memakai terminal: hidup sebagai ikon di menu bar, UI tetap terbuka di browser.

## Alur kerja

| Langkah | Yang terjadi |
|---|---|
| 1. Sumber | URL YouTube (yt-dlp), file lokal, rekaman layar, atau video pertandingan |
| 2. Transkripsi | Whisper — lokal di Mac, atau Groq Whisper API. 20 pilihan bahasa, atau deteksi otomatis |
| 3. Kandidat | Jendela 10–90 detik; kumpulan kandidat = 3× jumlah klip yang diminta (12–60) |
| 4. Penilaian | AI (opsional) atau formula lokal A–G, lalu juri lintas batch |
| 5. Editor | Pilih klip, atur caption dan layout, buat klip manual |
| 6. Render | 1080×1920 MP4 → pratinjau → simpan ke folder |

## Instalasi

Butuh:

- macOS 13 atau lebih baru
- Python 3.11+
- Node.js 20+
- FFmpeg **dengan libass** (dipakai untuk caption). Cek: `ffmpeg -filters | grep " ass "`
- Xcode Command Line Tools (`xcode-select --install`) — untuk helper rekam layar dan build `.app`

```bash
git clone https://github.com/romaneza/youtube-clipper-mvp.git
cd youtube-clipper-mvp

brew install ffmpeg
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd frontend
npm install
cd ..
```

Model Whisper diunduh otomatis saat pertama dipakai ke `~/.cache/whisper`.

Kalau tidak memakai DMG di atas, ada dua cara memakai MenoClipper dari source: **jalankan lewat browser** (disarankan, paling ringan) atau **bangun app `.app`** sendiri (opsional).

### Jalankan lewat browser (disarankan)

UI MenoClipper adalah halaman web lokal. Cara ini paling ringan: tidak perlu membangun `.app` — cukup jalankan backend dan frontend, lalu buka di browser.

Terminal 1 — backend di `127.0.0.1:8000`:

```bash
source .venv/bin/activate
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend di `localhost:3000`:

```bash
cd frontend
npm run dev
```

Buka http://localhost:3000. Berhenti dengan `Ctrl+C` di kedua terminal. (Untuk pengembangan: `next dev` memuat ulang otomatis saat file JS/CSS berubah; kalau file Python berubah, restart uvicorn.)

### (Opsional) Bangun app macOS

Kalau ingin menjalankan MenoClipper tanpa terminal:

```bash
./scripts/build_app.sh        # ±9 menit → dist/MenoClipper.app
open dist/MenoClipper.app
```

Aplikasi menjalankan backend dan frontend sendiri lalu membuka UI di browser default (`http://127.0.0.1:3000`). Tidak ada jendela sendiri; aplikasi hidup sebagai ikon **M** di menu bar:

- **Buka MenoClipper** — buka UI lagi
- **Muat Ulang Server** — restart backend + frontend
- **Buka Folder Log** — `~/Library/Logs/MenoClipper/`
- **Buka saat login** — mulai otomatis saat login
- **Keluar MenoClipper** — matikan kedua server

Isi bundle: frontend Next.js standalone, backend FastAPI, runtime Python 3.11 + venv yang sudah dipangkas (`scripts/slim_venv.py`), Node, ffmpeg (libass), ffprobe + dylib-nya, dan ikon. Data pengguna tetap di luar bundle.

Catatan:

- File pengaturan — termasuk API key — **tidak ikut** ke dalam bundle. App menyimpannya di `~/Library/Application Support/MenoClipper/`, jadi pengaturan tetap ada setelah build ulang dan `.app` aman dibagikan.
- Membuat DMG untuk dibagikan: `./scripts/make_dmg.sh` (menolak berjalan kalau bundle masih memuat file pengaturan).
- Sebelum dibagikan, periksa hasilnya dengan dua skrip yang keluar dengan kode galat bila ada yang tidak benar:
  - `./scripts/verify_relocatable.sh` — salinan bundle dijalankan sebagai pengguna baru di sandbox yang tidak boleh membaca folder proyek maupun folder rumah Anda (memastikan app bisa dipindah ke Mac lain).
  - `python3 scripts/verify_dmg.py <berkas.dmg>` — memasang DMG baca-saja lalu memeriksa isinya: berkas terlarang, nilai API key dari file pengaturan di mesin Anda, dan path folder rumah.
- Build gagal kalau file pengaturan sempat ikut ke bundle, jadi `.app` hasil build tidak membawa API key.
- Bundle yang sedang dijalankan tidak perlu ditutup untuk membangun ulang: `MENOCLIPPER_APP_PATH=dist/MenoClipper-baru.app ./scripts/build_app.sh`, lalu ganti bundlenya setelah keluar dari app.
- Ditandatangani dengan sertifikat self-signed lokal (`scripts/make_signing_cert.sh`), **bukan** Developer ID, dan tidak di-notarize. Di Mac lain: klik kanan → Open.
- Dibangun untuk arsitektur mesin yang menjalankan build-nya.
- Memakai port 8000 dan 3000.

## Pemakaian

### 1. Podcast Clips

1. Di beranda pilih **🎙 Podcast Clips**, lalu tempel URL YouTube atau pilih **Upload Video Lokal**.
2. Atur preset, jumlah klip, durasi target, dan bahasa video.
3. Tekan analisis. Hasilnya terbuka di `/analyze`: daftar klip berurut, tiap klip lengkap dengan skor, topik, dan alasannya.
4. Ganti bahasa lalu **Analisis Ulang** kalau transkrip meleset.

Mode kerja di halaman hasil: **AI Clips** (klip pilihan AI) · **Manual Clip** (atur awal/akhir sendiri) · **Caption** (buka Caption Editor).

### 2. Menyiapkan AI (opsional)

Buka **Pengaturan AI** di beranda. Tab **AI Scoring**:

- Preset penyedia: **Google Gemini**, **TokenHarbor**, atau **Lainnya** (semua endpoint yang kompatibel dengan OpenAI `chat/completions`, wajib HTTPS).
- Isi API key, nyalakan **AI aktif**, tekan **Test**, lalu **Simpan**. Daftar model bisa dimuat dari penyedia.
- **Local fallback**: kalau AI gagal (kuota, jaringan, jawaban rusak), analisis tetap jalan memakai formula lokal dan alasannya tampil di halaman hasil.

Tab **Transkripsi**: **Lokal (di komputer)** dengan openai-whisper, atau **API (Groq)** dengan `whisper-large-v3-turbo` / `whisper-large-v3`. Audio panjang otomatis dipotong di bawah batas 25 MB Groq.

### 3. Caption Editor

- Sunting teks, cari, tambah atau hapus caption; timestamp dan jumlah segmen tetap terkendali.
- **Perbaiki subtitle (AI)**: memperbaiki ejaan, tanda baca, kapitalisasi, dan nama/istilah di seluruh transkrip per 40 segmen. Tidak menerjemahkan; jawaban AI yang tidak lolos validasi memakai teks asli.
- **Buat judul dan hashtag dengan AI** untuk satu klip.
- Panel gaya: pilih template, lalu ubah font, ukuran, warna, outline, bayangan, kotak highlight, jumlah kata per caption, spasi, dan posisi. Gaya buatan sendiri bisa disimpan sebagai template (maks. 20, di browser).

### 4. Rekaman layar (`/obs`)

1. Pilih window dari daftar lalu **rekam** (perlu izin Screen Recording), atau pilih rekaman yang sudah ada. Rekaman OBS di `~/Movies` dan hasil rekam aplikasi muncul di daftar yang sama.
2. Putar, lalu tandai **IN** / **OUT**.
3. Pilih layout, template caption, bahasa, dan watermark sumber (nama channel + ikon YouTube).
4. **Render klip** → pratinjau terbuka sebagai pop-up → **Simpan ke folder**.

Kalau audio bergeser secara tetap sepanjang rekaman, isi **Geser audio (detik)** lalu simpan.

### 5. Gaming (gameplay + facecam)

Untuk video gameplay yang ada facecam-nya. Di beranda pilih preset **Gaming** atau **Gaming — Gameplay Full**: halaman hasil langsung membuka layout gaming yang sesuai, dan layoutnya masih bisa diganti di sana (panel **Export Settings** → **Layout**):

| Layout | Hasil |
|---|---|
| **Gaming — Gameplay 70 / Facecam 30** | Gameplay di atas (70% tinggi video), facecam di bawah |
| **Gaming — Gameplay Penuh + Facecam Kecil** | Gameplay memenuhi bingkai 9:16, facecam kecil melayang di pojok kanan bawah |
| **Gaming — Custom (atur manual)** | Area gameplay dan facecam ditentukan sendiri, rasio 60:40 / 65:35 / 70:30 |

**Deteksi facecam** — dipakai dua layout pertama. Di **Lokasi facecam** pilih **Auto-detect (disarankan)**: saat render, MenoClipper mengambil beberapa frame dari klip dan mencari wajah yang diam di sudut yang sama — wajah di dalam game bergerak, wajah webcam tidak. Kalau tidak ketemu, dipakai perkiraan pojok kanan bawah.

- **Ukuran facecam** — Kecil / Normal / Besar / Sangat besar. Perbesar kalau kepala terpotong.
- **Deteksi Facecam** — memeriksa klip yang sedang dipilih dan menampilkan pratinjau dengan kotak hijau beserta tingkat kepercayaannya. Render tetap mendeteksi sendiri; tombol ini untuk memastikan.
- **Manual — pojok …** — kalau deteksi meleset, pilih sendiri pojok facecam.

**Editor Custom.** Pilih layout Custom — editor terbuka otomatis kalau areanya belum pernah diatur; kalau sudah pernah, tekan **Atur Posisi Facecam dan Gameplay**:

1. Geser penggeser waktu — atau **⏪ 5s** / **5s ⏩** — ke frame tempat facecam terlihat jelas.
2. Tekan **Deteksi Facecam Otomatis** untuk memasang kotak facecam, atau seret langsung kotak **hijau** (gameplay) dan **pink** (facecam).
3. Ubah ukurannya lewat titik `↘` di pojok kotak, atau lewat penggeser **Skala**.
4. Pilih rasio di **Preset Cepat**, lalu **Tukar** kalau mau facecam di atas; **Preview Output** menunjukkan susunannya.
5. Tekan **Selesai**. Aturan areanya diingat per proyek, jadi tidak perlu diatur ulang untuk klip lain di proyek yang sama.

Bentuk kotaknya dikunci mengikuti kotak tujuan di video 9:16, jadi gambar tidak pernah terdistorsi — isinya dipotong, bukan diregangkan.

Gameplay 16:9 tidak muat utuh di bingkai 9:16. Pada dua layout pertama, gameplay diambil sebagai jendela vertikal dari tengah video dan digeser otomatis kalau menabrak facecam; posisinya tidak bisa digeser manual — pakai **Gaming — Custom** untuk itu. Di `/obs`, editor yang sama tersedia sebagai layout **Reaction custom**.

### 6. Football Highlights

1. Di beranda pilih **⚽ Football Highlights**, masukkan URL atau unggah video pertandingan.
2. Pilih mode (**strict / balanced / many**), jumlah klip maksimal (sampai 40), sensitivitas, transkripsi komentator (puncak saja atau sepanjang pertandingan), bahasa (id / en / otomatis), dan area papan skor (otomatis atau manual).
3. Analisis berjalan di latar belakang dengan status per tahap — pertandingan penuh bisa makan belasan menit.
4. Di halaman hasil: daftar event (gol, penalti, kartu merah, peluang emas, penyelamatan kiper, …) yang bisa dipangkas, klip manual, koreksi area papan skor, diagnostik, dan render.
5. **Match highlight**: satu video 16:9 1920×1080 30 fps berisi gol, kick-off, peluit akhir, dan adu penalti bila skor imbang.

Membaca angka di papan skor memakai OCR — butuh `tesseract` (`brew install tesseract`); tanpa itu pencarian skor lewat papan skor dilewati.

### 7. Simpan hasil dan proyek

- **Simpan ke folder** menyalin file hasil render yang sedang ditampilkan ke folder pilihan. Foldernya harus absolut dan berada di dalam Home atau di `/Volumes`. Gagal menyalin tidak membatalkan render.
- **Recent Projects** menampilkan 50 proyek terbaru (podcast dan football). Menghapus proyek menghapus folder dan render-nya, tetapi tidak salinan yang sudah Anda simpan ke folder sendiri.

## Cara kerja pemilihan klip

### Skor

Kandidat dikirim ke AI per batch kecil. Tiap klip dinilai pada lima dimensi 0–10 — kekuatan hook, puncak emosi, kejelasan mandiri, pemicu share, nilai tonton ulang — dan totalnya (0–50) diskalakan ke 0–100. Promptnya dikalibrasi: model diberi tahu skornya akan dibandingkan dengan batch lain, dilarang menaikkan skor agar lolos ambang, dan diberi contoh skor yang ketat. Sebelum menilai, AI boleh mengoreksi kata yang salah dengar di transkrip — hanya saran dengan keyakinan ≥ 0,85 yang dipakai.

Setiap klip juga mendapat topik, alasan, judul viral, caption, dan hashtag (maks. 5).

### Juri lintas batch

Skor dari batch berbeda tidak sebanding, jadi satu panggilan tambahan bertindak sebagai juri: ia melihat durasi, topik, alasan, dan cuplikan awal/akhir para finalis sekaligus — **tanpa** skor lama — lalu mengembalikan urutan. Urutan itulah yang menentukan klip terpilih. Kalau panggilan juri gagal, urutan skor lama dipakai dan tidak ada yang hilang.

### Batas klip

- **Akhir tuntas**: skor *closure* (tanda baca, kata sambung/preposisi/modal yang menggantung, angka di akhir) menentukan apakah sebuah segmen boleh menjadi akhir klip. Kalau tidak ada yang lolos, aturan lama (tanda baca / jeda ≥ 0,6 s) dipakai supaya daftar tidak pernah kosong.
- **Awal**: klip yang terlanjur mulai di tengah pikiran ("Karena…", "Tapi…") digeser mundur sampai 3 segmen selama durasi masih muat.
- **Payoff**: akhir yang jatuh tepat sebelum klimaks ("ternyata…", "…juta") diperpanjang sampai kalimat tuntas, dalam batas durasi.
- **Energi audio**: tiap segmen membawa `nrg` (RMS ternormalisasi per video) sebagai pendukung emosi — tidak mengubah bobot skor.

### Kalau AI tidak tersedia

Formula lokal A–G tetap memilih klip, dan catatan di halaman hasil menyebut mode yang dipakai, termasuk kalau hanya sebagian batch yang dinilai AI. Video tanpa ucapan jatuh ke klip visual yang diurutkan dari gerak dan perubahan scene.

## Referensi

### Layout 9:16

| id | Label | Di mana | Catatan |
|---|---|---|---|
| `center` | Center Crop | `/analyze`, `/obs` | Crop vertikal, mengikuti wajah pada close-up |
| `talking_head` | Talking Head | `/analyze`, `/obs` | Satu orang; fokus bisa digeser kiri/kanan |
| `blur_landscape` | Landscape + Background Blur | `/analyze`, `/obs` | Video utuh di tengah, latar diburamkan |
| `multicam_auto` | Podcast — Multi-Kamera (otomatis) | `/analyze`, `/obs` | 1 orang: crop ke wajah; 2+ orang / shot lebar: landscape + blur |
| `split_two` | Podcast — Split 2 Speaker | `/analyze`, `/obs` | Dua orang atas/bawah, posisi tetap |
| `gaming_split` | Gaming — Gameplay 70 / Facecam 30 | `/analyze` | Gameplay di atas (70% tinggi), facecam di bawah; deteksi facecam otomatis |
| `gaming_overlay` | Gaming — Gameplay Penuh + Facecam Kecil | `/analyze` | Facecam kecil di pojok kanan bawah, atas gameplay penuh |
| `gaming_custom` | Gaming — Custom / Reaction custom | `/analyze`, `/obs` | Editor drag + resize, rasio 60:40 / 65:35 / 70:30, bisa ditukar (facecam di atas), deteksi facecam otomatis |
| `media_share` | Mediashare | `/obs` | Video yang ditonton utuh di atas, reaksi di bawah (rasio 30:70 – 60:40) |
| `media_share_auto` | Mediashare otomatis | `/obs` | Jendela PiP dilacak per segmen; cek tiap 1 / 2 / 3 detik |

### Template caption

| id | Nama | Karakter |
|---|---|---|
| `classic` | Classic | Caption biasa |
| `hormozi` | Alex Hormozi | Huruf besar, kata aktif menyala kuning |
| `typewriter` | Aesthetic Typewriter | Huruf muncul satu per satu |
| `karaoke` | Karaoke | Warna menyapu kata demi kata |
| `pop` | Pop Bounce | Satu kata membesar dengan hentakan |
| `minimal` | Minimal Fade | Halus, huruf kecil, naik pelan |
| `neon` | Neon Glow | Teks bercahaya |
| `box` | Box Highlight | Kotak pindah ke kata aktif |

Animasi: `static`, `hormozi`, `pop`, `karaoke`, `typewriter`, `fade`, `neon`, `box`.
Editor gaya lengkap hanya ada di `/analyze`; `/obs` memakai 8 template ini apa adanya. Caption dibatasi maksimal dua baris, dan timing per kata adalah perkiraan (bukan word-level).

### Pintasan keyboard

| Tombol | Fungsi |
|---|---|
| `Esc` | Tutup dialog |
| `Tab` / `Shift+Tab` | Fokus berpindah di dalam dialog saja |
| `←` / `→` | Geser pegangan klip manual |
| `Shift+←` / `Shift+→` | Geser 5× lebih jauh |

### Environment variable

| Variabel | Default | Fungsi |
|---|---|---|
| `WHISPER_MODEL` | `small` | Model Whisper lokal |
| `MAX_UPLOAD_MB` | `0` (tanpa batas) | Batas ukuran unggahan dalam MB |
| `OBS_RECORDINGS_DIR` | `~/Movies` | Folder rekaman yang dipindai |
| `MENOCLIPPER_FFMPEG` / `MENOCLIPPER_FFPROBE` | `~/bin/ffmpeg-ass/…` atau PATH | Lokasi binary ffmpeg/ffprobe |
| `MENOCLIPPER_DATA` | folder `data/` proyek | Folder data pengguna (bundle) |
| `MENOCLIPPER_SETTINGS` | `backend/output_settings.json` | File pengaturan folder simpan |
| `MENOCLIPPER_USER_SETTINGS` | folder `backend/` | Folder file pengaturan AI & transkripsi (API key). App bundle menyetelnya ke `~/Library/Application Support/MenoClipper` |

### Endpoint utama

```
Analisis      POST /api/analyze            YouTube URL → transkrip → klip → skor
              POST /api/analyze-upload     file lokal
              POST /api/reanalyze/{job_id} analisis ulang (mis. ganti bahasa)
              GET  /api/analysis/{job_id}  hasil tersimpan
AI            GET|POST /api/ai-settings    penyedia, key, fallback
              POST /api/ai-settings/test | /models
              POST /api/ai-title           judul + hashtag satu klip
              POST /api/correct-captions/{job_id}   koreksi subtitle per batch
Transkripsi   GET|POST /api/transcription-settings   lokal / Groq
Caption       GET  /api/caption-fonts | /api/caption-font-file/{filename}
Render        POST /api/render            klip 9:16 (layout + caption + badge)
              POST /api/renders/save      salin render ke folder output
              GET  /api/layout-preview/{job_id} · /api/source-frame/{job_id}
              POST /api/detect-facecam
Rekaman       GET  /api/capture/windows · POST /api/capture/start · /{id}/stop
              GET  /api/obs/recordings    rekaman OBS + aplikasi
              POST /api/obs/render | /api/obs/clip | /api/obs/shift-audio
              GET  /api/recording-info | /api/recording-frame | /api/recording-media-plan
Football      POST /api/football/analyze | /analyze-upload | /reanalyze/{id} | /rescore/{id}
              GET  /api/football/status/{id} | /result/{id} | /projects | /frame/{id}
              GET|POST /api/football/scoreboard/{id}
              POST /api/football/match-highlight | /api/football/render
Lainnya       GET  /api/projects · DELETE /api/projects/{job_id}
              GET|POST /api/output-settings · /api/output-settings/pick-folder | /open
              GET  /api/health · /api/upload-config
```

## Keterbatasan yang diketahui

- **"Skor 100% AI" berlaku bila AI aktif dan berhasil.** Kalau sebagian batch gagal, hasilnya campuran AI/lokal dan itu dinyatakan di halaman hasil.
- AI tidak dicoba ulang saat `401/403/404/429` — periksa key/kuota di Pengaturan AI.
- **Mediashare otomatis** bergantung pada tepi jendela PiP yang stabil; PiP tanpa tepi jelas atau sangat kecil bisa terlewat (UI menandainya, dan render jatuh ke area manual).
- **Deteksi wajah/facecam** bisa tertipu wajah di dalam video yang ditonton. Untuk kontrol penuh, pakai layout custom.
- **Layout Gaming** memotong gameplay ke jendela vertikal — gameplay 16:9 tidak muat utuh di 9:16, dan pada dua layout otomatis posisi jendelanya tidak bisa digeser manual. Pakai **Gaming — Custom** untuk mengaturnya sendiri.
- Editor **Reaction custom** di `/obs` baru diuji lewat API; menyeret area langsung di browser belum diuji end-to-end.
- **Football** tidak memakai model pengenalan aksi; bobot skornya belum dikalibrasi dan smart crop-nya bersifat eksperimental.
- ScreenCaptureKit hanya mengirim frame saat konten berubah, jadi frame rate rekaman mengikuti isi window. Sesi rekaman hilang kalau backend restart (file di disk aman).
- Pratinjau caption di browser adalah perkiraan; hasil sebenarnya dirender libass.
- Uji otomatis masih minim — hanya skrip `scripts/selfcheck_*` (koreksi subtitle, lokasi pengaturan, pemeriksa HTTP launcher). Selebihnya diuji manual.
- Halaman `/settings` baru menyimpan preferensi di browser dan belum diterapkan ke render.

## Struktur proyek

```
backend/            FastAPI
  main.py           endpoint, pipeline analisis & render podcast, plan_clips
  ai_scoring.py     koreksi transkrip, skor viral, juri lintas batch
  subtitle_ai.py    koreksi subtitle dengan AI
  transcription.py  Whisper lokal / Groq Whisper API
  captions.py       template caption → ASS
  layouts.py        filter graph 9:16 · mediashare.py pelacakan PiP · multicam.py, facecam.py
  screen_capture.py + window_capture.swift   rekam window (ScreenCaptureKit)
  obs_recordings.py daftar rekaman OBS, potong, geser audio
  football_*.py     pipeline Football Highlights
  savedir.py        folder output · appenv.py lokasi pengaturan milik pengguna
frontend/app/       Next.js 15 (React 19, JavaScript)
  page.js beranda · analyze/ hasil + caption editor · obs/ rekaman layar
  football/ · settings/ · useModal.js
scripts/            build_app.sh · make_dmg.sh · launcher.swift + launcher_http.swift + main.swift
                    slim_venv.py · bundle_ffprobe.py · make_signing_cert.sh · third_party_notices.py
                    verify_relocatable.sh · verify_dmg.py · selfcheck_*
docs/superpowers/   spec dan rencana implementasi fitur
PROGRESS.md         log kerja: yang selesai & teruji, yang tertunda, kendala
```

Uji cepat tanpa jaringan:

```bash
.venv/bin/python scripts/selfcheck_subtitle_ai.py          # → OK
.venv/bin/python scripts/selfcheck_settings_location.py    # → OK
./scripts/selfcheck_launcher_http.sh                       # → OK
./scripts/selfcheck_launcher_dirs.sh                       # → OK
```

Dua yang terakhir butuh Xcode Command Line Tools (mengompilasi kode launcher).
```

## Catatan pemakaian

Gunakan hanya video yang Anda miliki atau punya izin untuk mengunduh dan mengedit. Hormati Ketentuan YouTube dan hak cipta.

## Lisensi

MIT — lihat [LICENSE](LICENSE).

App `.app` dan DMG juga membawa komponen pihak ketiga dengan lisensinya masing-masing (FFmpeg/ffprobe berlisensi GPL, Python, Node.js, dan paket Python pendukung). Daftarnya ada di `MenoClipper.app/Contents/Resources/THIRD-PARTY-NOTICES.txt`, dibuat oleh `scripts/make_dmg.sh`.
