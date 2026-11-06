// Pilihan penyedia AI siap pakai untuk panel AI. Logika murni agar mudah diuji.

export const GEMINI_KEY_URL = "https://aistudio.google.com/apikey";

export const PROVIDER_PRESETS = [
  {
    id: "gemini",
    label: "Google Gemini",
    provider: "Gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
    model: "gemini-2.5-flash",
  },
  {
    id: "tokenharbor",
    label: "TokenHarbor",
    provider: "TokenHarbor",
    base_url: "https://tokenharbor.ai/v1",
    model: "deepseek-v4.1-flash:free",
  },
  {
    id: "custom",
    label: "Lainnya",
    provider: "Custom",
    base_url: "",
    model: "",
  },
];

function hostOf(url) {
  try {
    return new URL(String(url || "").trim()).hostname.toLowerCase();
  } catch {
    return "";
  }
}

// Penyedia yang cocok dengan Base URL saat ini ("custom" jika tidak dikenal).
export function detectPreset(baseUrl) {
  const host = hostOf(baseUrl);
  if (host === "generativelanguage.googleapis.com") return "gemini";
  if (host === "tokenharbor.ai") return "tokenharbor";
  return "custom";
}

// Nilai provider/base_url/model untuk preset terpilih. "Lainnya" mempertahankan isian saat ini.
export function applyPreset(id, current = {}) {
  const preset = PROVIDER_PRESETS.find((item) => item.id === id);
  if (!preset) return null;
  if (preset.id === "custom") {
    const keep = detectPreset(current.base_url) === "custom";
    return {
      provider: keep && current.provider ? current.provider : "Custom",
      base_url: keep ? current.base_url || "" : "",
      model: keep ? current.model || "" : "",
    };
  }
  return { provider: preset.provider, base_url: preset.base_url, model: preset.model };
}

// Kunci dari Google AI Studio berawalan "AIza". Hanya peringatan, bukan penolakan.
export function keyLooksWrong(presetId, key) {
  const value = String(key || "").trim();
  if (!value) return "";
  if (presetId === "gemini" && !/^AIza[0-9A-Za-z_-]{20,}$/.test(value)) {
    return "Key dari Google AI Studio biasanya berawalan “AIza” dan tanpa spasi. Pastikan yang ditempel adalah API key, bukan password akun Google.";
  }
  return "";
}

// Ringkasan alur untuk ditampilkan di panel.
export function pipelineNote(status) {
  if (!status) return "";
  if (!status.enabled) return "AI nonaktif. Analisis memakai formula lokal A–G.";
  if (!status.api_key_configured) return "API key belum diisi. Analisis memakai formula lokal A–G.";
  return (
    "AI aktif. Alur: koreksi transkrip AI → sinyal A–G (formula lokal) → skor viral 0–50 " +
    "(skor akhir = 70% lokal + 30% AI) → validasi cerita dan timestamp → metadata. " +
    "Jika AI gagal, hasil memakai skor lokal A–G dan alasannya tampil di halaman hasil."
  );
}

// Daftar model dari backend -> pilihan untuk <select>; model yang sedang dipakai selalu ikut.
export function modelOptions(models, current) {
  const list = Array.isArray(models) ? models.filter((m) => typeof m === "string" && m) : [];
  const set = new Set(list);
  if (current && !set.has(current)) list.unshift(current);
  return list;
}
