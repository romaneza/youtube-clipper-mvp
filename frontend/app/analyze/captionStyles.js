// Gaya caption: template, normalisasi, template buatan pengguna, dan mesin pratinjau animasi.
// Aturan waktu kata / pengelompokan sama dengan backend (captions.py). Pratinjau di sini hanya
// perkiraan cepat; hasil render sebenarnya memakai libass di backend.

export const ANIMATIONS = [
  { id: "static", label: "Statis (biasa)" },
  { id: "hormozi", label: "Hormozi — kata menyala" },
  { id: "pop", label: "Pop per kata" },
  { id: "karaoke", label: "Karaoke" },
  { id: "typewriter", label: "Typewriter" },
  { id: "fade", label: "Fade halus" },
  { id: "neon", label: "Neon glow" },
  { id: "box", label: "Kotak highlight" },
];

export const DEFAULT_STYLE = {
  animation: "static", font: "Arial", size: 64, bold: true, italic: false, case: "none",
  color: "#FFFFFF", highlight: "#FFE600", outline_color: "#000000", outline: 6, shadow: 0,
  box_color: "#000000", box_opacity: 70, words: 4, spacing: 0, position: "auto", offset_y: 0,
};

// Sama dengan captions.TEMPLATES di backend (dicek oleh tes).
export const TEMPLATES = [
  { id: "classic", label: "Classic", note: "Caption biasa seperti sebelumnya", style: {} },
  { id: "hormozi", label: "Alex Hormozi", note: "Huruf besar, kata aktif menyala kuning", style: {
    animation: "hormozi", font: "Arial Black", size: 88, bold: false, case: "upper", color: "#FFFFFF",
    highlight: "#FFE600", outline: 9, words: 3, position: "middle" } },
  { id: "typewriter", label: "Aesthetic Typewriter", note: "Huruf muncul satu per satu", style: {
    animation: "typewriter", font: "American Typewriter", size: 62, bold: false, case: "lower", color: "#F5F0E6",
    outline: 3, shadow: 3, words: 6, spacing: 1 } },
  { id: "karaoke", label: "Karaoke", note: "Warna menyapu kata demi kata", style: {
    animation: "karaoke", font: "Arial Rounded MT Bold", size: 70, bold: false, color: "#FFFFFF",
    highlight: "#00E5FF", outline: 7, words: 4 } },
  { id: "pop", label: "Pop Bounce", note: "Satu kata membesar dengan hentakan", style: {
    animation: "pop", font: "Impact", size: 120, bold: false, case: "upper", color: "#FFFFFF",
    highlight: "#FF3D71", outline: 10, words: 1, position: "middle" } },
  { id: "minimal", label: "Minimal Fade", note: "Halus, huruf kecil, naik pelan", style: {
    animation: "fade", font: "Helvetica Neue", size: 58, bold: false, case: "lower", color: "#FFFFFF",
    outline: 2, shadow: 4, words: 5, spacing: 2 } },
  { id: "neon", label: "Neon Glow", note: "Teks bercahaya", style: {
    animation: "neon", font: "Futura", size: 74, bold: true, case: "upper", color: "#FFFFFF",
    highlight: "#FF2BD6", outline: 4, words: 3 } },
  { id: "box", label: "Box Highlight", note: "Kotak pindah ke kata aktif", style: {
    animation: "box", font: "Arial", size: 66, bold: true, case: "none", color: "#FFFFFF", highlight: "#FFE600",
    box_color: "#000000", box_opacity: 75, outline: 14, words: 3 } },
];

// Font yang umumnya ada di macOS. Font lain: taruh file .ttf/.otf di backend/fonts.
export const FONT_CHOICES = [
  "Arial", "Arial Black", "Arial Rounded MT Bold", "Helvetica Neue", "Impact", "American Typewriter",
  "Futura", "Avenir Next", "Georgia", "Courier New", "Verdana", "Trebuchet MS", "Menlo", "Marker Felt",
  "Chalkduster", "Comic Sans MS",
];

export const CASE_OPTIONS = [
  { id: "none", label: "Apa adanya" },
  { id: "upper", label: "HURUF BESAR" },
  { id: "lower", label: "huruf kecil" },
];

export const POSITION_OPTIONS = [
  { id: "auto", label: "Otomatis (ikuti layout)" },
  { id: "top", label: "Atas" },
  { id: "middle", label: "Tengah" },
  { id: "bottom", label: "Bawah" },
];
export const POSITION_Y = { top: 420, middle: 960, bottom: 1420 };
export const AUTO_Y = 1420;

const HEX = /^#[0-9a-fA-F]{6}$/;
const FONT_NAME = /^[\p{L}\p{N}_ .'()\-]{1,60}$/u;
const clamp = (value, lo, hi) => Math.min(Math.max(value, lo), hi);

export function isValidFontName(name) {
  return typeof name === "string" && FONT_NAME.test(name.trim());
}

function num(value, lo, hi, fallback) {
  const n = Number(value);
  return Number.isFinite(n) ? Math.round(clamp(n, lo, hi)) : fallback;
}

function hex(value, fallback) {
  return typeof value === "string" && HEX.test(value) ? value.toUpperCase() : fallback;
}

// Selalu menghasilkan gaya yang diterima backend (nilai salah dikembalikan ke bawaan / dijepit).
export function normalizeStyle(raw) {
  const s = { ...DEFAULT_STYLE, ...(raw && typeof raw === "object" ? raw : {}) };
  return {
    animation: ANIMATIONS.some((a) => a.id === s.animation) ? s.animation : DEFAULT_STYLE.animation,
    font: isValidFontName(s.font) ? s.font.trim() : DEFAULT_STYLE.font,
    size: num(s.size, 24, 160, DEFAULT_STYLE.size),
    bold: Boolean(s.bold),
    italic: Boolean(s.italic),
    case: CASE_OPTIONS.some((c) => c.id === s.case) ? s.case : DEFAULT_STYLE.case,
    color: hex(s.color, DEFAULT_STYLE.color),
    highlight: hex(s.highlight, DEFAULT_STYLE.highlight),
    outline_color: hex(s.outline_color, DEFAULT_STYLE.outline_color),
    outline: num(s.outline, 0, 20, DEFAULT_STYLE.outline),
    shadow: num(s.shadow, 0, 12, DEFAULT_STYLE.shadow),
    box_color: hex(s.box_color, DEFAULT_STYLE.box_color),
    box_opacity: num(s.box_opacity, 0, 100, DEFAULT_STYLE.box_opacity),
    words: num(s.words, 1, 8, DEFAULT_STYLE.words),
    spacing: num(s.spacing, 0, 12, DEFAULT_STYLE.spacing),
    position: POSITION_OPTIONS.some((p) => p.id === s.position) ? s.position : DEFAULT_STYLE.position,
    offset_y: num(s.offset_y, -400, 400, DEFAULT_STYLE.offset_y),
  };
}

export function templateStyle(id) {
  const template = TEMPLATES.find((t) => t.id === id);
  return normalizeStyle({ ...DEFAULT_STYLE, ...(template ? template.style : {}) });
}

export function sameStyle(a, b) {
  const x = normalizeStyle(a);
  const y = normalizeStyle(b);
  return Object.keys(x).every((key) => x[key] === y[key]);
}

// Gaya yang sama dengan Classic bawaan = kirim null, supaya render memakai jalur lama persis.
export function stylePayload(style) {
  return sameStyle(style, templateStyle("classic")) ? null : normalizeStyle(style);
}

// Template yang cocok dengan gaya saat ini (bawaan atau buatan pengguna), atau null.
export function activeTemplateId(style, customTemplates = []) {
  const builtIn = TEMPLATES.find((t) => sameStyle(style, templateStyle(t.id)));
  if (builtIn) return builtIn.id;
  const custom = customTemplates.find((t) => sameStyle(style, t.style));
  return custom ? custom.id : null;
}

// ------------------------------------------------------------ template buatan pengguna
export const CUSTOM_KEY = "menoclipper_caption_templates";
export const STYLE_KEY = "menoclipper_caption_style";
export const MAX_CUSTOM_TEMPLATES = 20;

export function loadCustomTemplates(storage) {
  try {
    const parsed = JSON.parse(storage.getItem(CUSTOM_KEY) || "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((t) => t && typeof t.id === "string" && typeof t.name === "string" && t.style)
      .map((t) => ({ id: t.id, name: t.name.slice(0, 30), style: normalizeStyle(t.style) }))
      .slice(0, MAX_CUSTOM_TEMPLATES);
  } catch {
    return [];
  }
}

// ID unik: waktu + acak, dan dijamin tidak sama dengan template yang sudah ada.
function uniqueTemplateId(existing) {
  const used = new Set(existing.map((t) => t.id));
  let id;
  do {
    id = `custom-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  } while (used.has(id));
  return id;
}

// Mengembalikan { ok, error, templates }. Nama sama = menimpa template lama.
export function saveCustomTemplate(storage, name, style) {
  const clean = String(name || "").replace(/\s+/g, " ").trim().slice(0, 30);
  if (!clean) return { ok: false, error: "Beri nama template dulu.", templates: loadCustomTemplates(storage) };
  const templates = loadCustomTemplates(storage);
  const existing = templates.findIndex((t) => t.name.toLowerCase() === clean.toLowerCase());
  const entry = { id: existing >= 0 ? templates[existing].id : uniqueTemplateId(templates), name: clean, style: normalizeStyle(style) };
  if (existing >= 0) templates[existing] = entry;
  else if (templates.length >= MAX_CUSTOM_TEMPLATES) {
    return { ok: false, error: `Maksimal ${MAX_CUSTOM_TEMPLATES} template. Hapus salah satu dulu.`, templates };
  } else templates.push(entry);
  try {
    storage.setItem(CUSTOM_KEY, JSON.stringify(templates));
  } catch {
    return { ok: false, error: "Penyimpanan browser penuh atau tidak tersedia.", templates };
  }
  return { ok: true, error: "", templates };
}

export function deleteCustomTemplate(storage, id) {
  const templates = loadCustomTemplates(storage).filter((t) => t.id !== id);
  try {
    storage.setItem(CUSTOM_KEY, JSON.stringify(templates));
  } catch {
    // Biarkan daftar di memori tetap benar walau penyimpanan gagal.
  }
  return templates;
}

export function loadSavedStyle(storage) {
  try {
    const raw = JSON.parse(storage.getItem(STYLE_KEY) || "null");
    return raw ? normalizeStyle(raw) : templateStyle("classic");
  } catch {
    return templateStyle("classic");
  }
}

export function saveStyle(storage, style) {
  try {
    storage.setItem(STYLE_KEY, JSON.stringify(normalizeStyle(style)));
  } catch {
    // Tidak masalah jika tidak tersimpan.
  }
}

// ------------------------------------------------------ waktu kata & pengelompokan (sama dengan backend)
export function cleanText(text, caseMode) {
  let out = String(text || "").replace(/[{}\\]/g, "").replace(/\s+/g, " ").trim();
  if (caseMode === "upper") out = out.toUpperCase();
  else if (caseMode === "lower") out = out.toLowerCase();
  return out;
}

export function wordTimes(words, start, end) {
  const weights = words.map((word) => {
    let weight = Math.max(word.replace(/\W/g, "").length, 2) + 0.6;
    if (word && ".,!?;:…".includes(word[word.length - 1])) weight += 1.5;
    return weight;
  });
  const total = weights.reduce((a, b) => a + b, 0) || 1;
  const span = Math.max(end - start, 0.05);
  const out = [];
  let cursor = start;
  words.forEach((word, i) => {
    const slot = (span * weights[i]) / total;
    out.push({ word, start: cursor, end: cursor + slot });
    cursor += slot;
  });
  if (out.length) out[out.length - 1].end = end;
  return out;
}

export function chunkWords(timed, size) {
  const result = [];
  let current = [];
  for (const item of timed) {
    current.push(item);
    const endsSentence = item.word && ".!?…".includes(item.word[item.word.length - 1]);
    if (current.length >= size || endsSentence) {
      result.push(current);
      current = [];
    }
  }
  if (current.length) result.push(current);
  return result;
}

// ------------------------------------------------------------------ pratinjau animasi
export const SAMPLE_TEXT = "Jadi begini, rahasia pertama yang jarang orang tahu adalah konsistensi.";
export const SAMPLE_DURATION = 4.4;

export function positionY(style) {
  const base = style.position === "auto" ? AUTO_Y : POSITION_Y[style.position];
  return clamp(base + style.offset_y, 200, 1720);
}

// Kondisi tampilan pada waktu t (detik) untuk satu segmen teks [0, duration].
// Mengembalikan { visible, parts:[{text, color, scale, hidden, boxed, progress}], opacity, translateY, glow }.
export function previewFrame(rawStyle, text, t, duration = SAMPLE_DURATION) {
  const style = normalizeStyle(rawStyle);
  const words = cleanText(text, style.case).split(" ").filter(Boolean);
  const hidden = { visible: false, parts: [], opacity: 1, translateY: 0, glow: false };
  if (!words.length) return hidden;

  const timed = wordTimes(words, 0, duration);
  const size = style.animation === "static" ? 9999 : style.words;
  const chunks = chunkWords(timed, size);
  const index = chunks.findIndex((c, i) => {
    const start = c[0].start;
    const end = c[c.length - 1].end;
    // Animasi per kata: tiap kata punya jendelanya sendiri; sisanya per kelompok.
    return t >= start && t < end && i >= 0;
  });
  if (index < 0) return hidden;
  const chunk = chunks[index];
  const cStart = chunk[0].start;
  const cEnd = chunk[chunk.length - 1].end;
  const plain = (extra = {}) => chunk.map((w) => ({ text: w.word, color: style.color, scale: 1, hidden: false, boxed: false, progress: 0, ...extra }));
  const base = { visible: true, parts: plain(), opacity: 1, translateY: 0, glow: false, chunkIndex: index };

  switch (style.animation) {
    case "hormozi":
    case "box": {
      const active = chunk.findIndex((w, i) => t >= w.start && (i === chunk.length - 1 ? t < w.end : t < chunk[i + 1].start));
      base.activeIndex = active;
      base.parts = chunk.map((w, i) => {
        if (i !== active) return { text: w.word, color: style.color, scale: 1, hidden: false, boxed: false, progress: 0 };
        const age = (t - w.start) * 1000;
        const scale = style.animation === "hormozi" ? (age < 70 ? 1 + (0.18 * age) / 70 : age < 150 ? 1.18 - (0.18 * (age - 70)) / 80 : 1) : 1;
        return {
          text: w.word, color: style.animation === "box" ? "#000000" : style.highlight, scale, hidden: false,
          boxed: style.animation === "box", progress: 0,
        };
      });
      return base;
    }
    case "pop": {
      const age = (t - cStart) * 1000;
      const scale = age < 110 ? 0.35 + (0.85 * age) / 110 : age < 200 ? 1.2 - (0.2 * (age - 110)) / 90 : 1;
      base.parts = plain({ color: index % 2 ? style.highlight : style.color });
      base.parts.forEach((p) => { p.scale = scale; });
      base.opacity = age < 40 ? age / 40 : 1;
      return base;
    }
    case "karaoke": {
      base.parts = chunk.map((w) => ({
        text: w.word, color: style.color, scale: 1, hidden: false, boxed: false,
        progress: clamp((t - w.start) / Math.max(w.end - w.start, 0.001), 0, 1),
      }));
      base.highlight = style.highlight;
      return base;
    }
    case "typewriter": {
      const joined = chunk.map((w) => w.word).join(" ");
      const letters = [...joined].filter((ch) => ch !== " ").length;
      const span = Math.max(0.2, Math.min((cEnd - cStart) * 0.7, letters * 0.09));
      const step = span / letters;
      const typed = clamp(Math.floor((t - cStart) / step) + 1, 0, letters);
      let seen = 0;
      let cut = joined.length;
      for (let i = 0; i < joined.length; i++) {
        if (joined[i] !== " ") seen++;
        if (seen === typed) { cut = i + 1; break; }
      }
      base.typed = typed;
      base.letters = letters;
      base.parts = [
        { text: joined.slice(0, typed ? cut : 0), color: style.color, scale: 1, hidden: false, boxed: false, progress: 0 },
        { text: joined.slice(typed ? cut : 0), color: style.color, scale: 1, hidden: true, boxed: false, progress: 0 },
      ];
      if (typed === letters && cEnd - t < 0.18) base.opacity = clamp((cEnd - t) / 0.18, 0, 1);
      return base;
    }
    case "fade": {
      const inP = clamp((t - cStart) / 0.2, 0, 1);
      const outP = clamp((cEnd - t) / 0.2, 0, 1);
      base.opacity = Math.min(inP, outP);
      base.translateY = 16 * (1 - clamp((t - cStart) / 0.22, 0, 1));
      return base;
    }
    case "neon": {
      base.glow = true;
      base.opacity = Math.min(clamp((t - cStart) / 0.12, 0, 1), clamp((cEnd - t) / 0.12, 0, 1));
      return base;
    }
    default:
      return base;
  }
}
