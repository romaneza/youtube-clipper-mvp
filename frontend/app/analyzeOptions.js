// Pembantu murni untuk halaman utama: pilihan klip/durasi/bahasa, validasi file upload,
// dan pengunggahan dengan indikator progres. Dipisahkan dari JSX agar bisa diuji.

export const MAX_CLIPS = 30;
export const MAX_CLIP_SECONDS = 90;
export const MIN_CLIP_SECONDS = 10;

export const CLIP_COUNTS = [3, 5, 10, 15, 20, 25, 30];

export const DURATIONS = [
  { value: "20-30", label: "20–30 sec" },
  { value: "30-45", label: "30–45 sec" },
  { value: "40-60", label: "40–60 sec" },
  { value: "60-90", label: "60–90 sec" },
  { value: "custom", label: "Custom" },
];

// Kode bahasa Whisper. "auto" = deteksi otomatis dari beberapa titik video.
export const LANGUAGE_OPTIONS = [
  { value: "auto", label: "Auto-detect (disarankan)" },
  { value: "id", label: "Indonesia" },
  { value: "en", label: "English" },
  { value: "ms", label: "Melayu" },
  { value: "jw", label: "Jawa" },
  { value: "su", label: "Sunda" },
  { value: "ja", label: "日本語 (Jepang)" },
  { value: "ko", label: "한국어 (Korea)" },
  { value: "zh", label: "中文 (Mandarin)" },
  { value: "ar", label: "العربية (Arab)" },
  { value: "hi", label: "हिन्दी (Hindi)" },
  { value: "th", label: "ไทย (Thailand)" },
  { value: "vi", label: "Tiếng Việt (Vietnam)" },
  { value: "tl", label: "Tagalog (Filipina)" },
  { value: "es", label: "Español" },
  { value: "fr", label: "Français" },
  { value: "de", label: "Deutsch" },
  { value: "pt", label: "Português" },
  { value: "ru", label: "Русский" },
  { value: "tr", label: "Türkçe" },
];

export const DEFAULT_UPLOAD_CONFIG = {
  max_mb: 0, // 0 = tanpa batas
  extensions: [".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"],
};

// Durasi: "40-60" atau "custom" dengan dua angka. Batas sama dengan backend.
export function parseDuration(value, customMin, customMax) {
  let low;
  let high;
  if (value === "custom") {
    if (String(customMin).trim() === "" || String(customMax).trim() === "") {
      return { ok: false, error: "Isi durasi minimum dan maksimum." };
    }
    low = Number(customMin);
    high = Number(customMax);
  } else {
    const parts = String(value).split("-");
    low = Number(parts[0]);
    high = Number(parts[1]);
  }
  if (!Number.isFinite(low) || !Number.isFinite(high)) {
    return { ok: false, error: "Durasi harus berupa angka." };
  }
  if (low < MIN_CLIP_SECONDS || high > MAX_CLIP_SECONDS) {
    return { ok: false, error: `Durasi klip harus antara ${MIN_CLIP_SECONDS} dan ${MAX_CLIP_SECONDS} detik.` };
  }
  if (low > high) {
    return { ok: false, error: "Durasi minimum tidak boleh lebih besar dari maksimum." };
  }
  return { ok: true, min: low, max: high };
}

// Hasilnya dikirim apa adanya ke backend (field sama dengan backend).
export function buildAnalyzeSettings({ clipCount, duration, customMin, customMax, language }) {
  const count = Number(clipCount);
  if (!Number.isInteger(count) || count < 1 || count > MAX_CLIPS) {
    return { ok: false, error: `Jumlah klip harus antara 1 dan ${MAX_CLIPS}.` };
  }
  const parsed = parseDuration(duration, customMin, customMax);
  if (!parsed.ok) return parsed;
  return {
    ok: true,
    settings: {
      clip_count: count,
      min_duration: parsed.min,
      max_duration: parsed.max,
      language: language || "auto",
    },
  };
}

// Preset beranda yang menentukan layout awal di halaman hasil; preset lain memakai layout
// bawaan ("center"). Nilainya = id layout di halaman /analyze (lihat LAYOUTS di analyze/page.js).
export const PRESET_LAYOUTS = {
  gaming: "gaming_split", // Gaming → Gameplay 70 / Facecam 30
  "gaming-full": "gaming_overlay", // Gaming — Gameplay Full → Gameplay Penuh + Facecam Kecil
};

// Layout awal untuk sebuah preset beranda, atau "" bila presetnya tidak dikenal.
export function presetLayout(preset) {
  if (typeof preset !== "string" || !Object.prototype.hasOwnProperty.call(PRESET_LAYOUTS, preset)) {
    return "";
  }
  return PRESET_LAYOUTS[preset];
}

// Layout awal halaman hasil dari query string-nya (?preset=…), atau "" bila tidak ada.
export function initialLayout(search) {
  return presetLayout(new URLSearchParams(search).get("preset"));
}

export function formatFileSize(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n < 0) return "-";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

// Validasi di sisi klien sebelum upload. Backend tetap memeriksa ulang (isi file, ukuran).
// Sengaja TIDAK memakai file.type: nilainya berasal dari sistem operasi dan tidak bisa dipercaya.
export function validateVideoFile(file, config) {
  const cfg = config || DEFAULT_UPLOAD_CONFIG;
  if (!file) return "Pilih file video terlebih dahulu.";
  const name = String(file.name || "");
  const dot = name.lastIndexOf(".");
  const extension = dot >= 0 ? name.slice(dot).toLowerCase() : "";
  if (!cfg.extensions.includes(extension)) {
    return `Format ${extension || "(tanpa ekstensi)"} tidak didukung. Gunakan: ${cfg.extensions.join(", ")}.`;
  }
  if (!file.size) return "File kosong (0 byte).";
  if (cfg.max_mb > 0 && file.size > cfg.max_mb * 1024 * 1024) {
    return `File ${formatFileSize(file.size)} melebihi batas ${cfg.max_mb} MB.`;
  }
  return "";
}

// FastAPI bisa mengirim `detail` berupa teks atau daftar galat validasi.
export function extractErrorMessage(json, fallback) {
  const detail = json && json.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => (item && item.msg) || String(item)).join("; ");
  }
  return fallback;
}

// Upload multipart dengan progres (fetch belum punya progres upload). Mengembalikan JSON
// respons, atau melempar Error dengan pesan yang jelas. `handle.abort()` membatalkan.
export function uploadWithProgress(url, formData, { onProgress, onUploaded, handle } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    if (handle) handle.abort = () => xhr.abort();
    xhr.open("POST", url);
    xhr.upload.onprogress = (event) => {
      if (onProgress && event.lengthComputable && event.total > 0) {
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      }
    };
    xhr.upload.onload = () => {
      if (onUploaded) onUploaded();
    };
    xhr.onerror = () => reject(new Error("Tidak dapat terhubung ke backend. Pastikan backend berjalan."));
    xhr.onabort = () => reject(new Error("Upload dibatalkan."));
    xhr.onload = () => {
      let json = null;
      try {
        json = JSON.parse(xhr.responseText);
      } catch {
        json = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        if (json) resolve(json);
        else reject(new Error("Respons server tidak valid."));
        return;
      }
      reject(new Error(extractErrorMessage(json, `Upload gagal (HTTP ${xhr.status}).`)));
    };
    xhr.send(formData);
  });
}

// Ringkasan bahasa untuk halaman analisis. Teks kosong = proyek lama tanpa info bahasa.
export function describeLanguage(data) {
  if (!data) return "";
  if (data.language_source === "none") return "tidak ada ucapan yang bisa ditranskripsi";
  if (!data.language_name) return "";
  const name = data.language_name;
  if (data.language_source === "manual") return `${name} (dipilih manual)`;
  if (data.language_source === "auto") {
    const percent = Math.round((Number(data.language_confidence) || 0) * 100);
    return `${name} (otomatis${percent ? `, ${percent}%` : ""})`;
  }
  return `${name} (deteksi bawaan Whisper)`;
}

// Deteksi otomatis yang kurang yakin: sarankan pengguna memeriksa bahasanya.
export function languageLooksUncertain(data) {
  return Boolean(data) && data.language_source === "auto" && Number(data.language_confidence) < 0.6;
}
