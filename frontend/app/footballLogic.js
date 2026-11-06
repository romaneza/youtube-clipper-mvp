// Logika murni Football Highlights (tanpa React) agar mudah diuji.

export const MODES = [
  { id: "strict", label: "Ketat", hint: "Hanya momen yang sangat meyakinkan. Klip lebih sedikit." },
  { id: "balanced", label: "Seimbang", hint: "Bukti kuat atau dua sumber bukti. Disarankan." },
  { id: "many", label: "Banyak", hint: "Termasuk kandidat yang lebih lemah. Tinjau sendiri." },
];

export const RENDER_MODES = [
  { id: "vertical_blur", label: "9:16 — Landscape + latar blur", hint: "Seluruh gambar tetap terlihat. Aman dan disarankan." },
  { id: "vertical_crop", label: "9:16 — Crop vertikal", hint: "Lebih besar dan lebih padat. Sudut gambar terpotong." },
  { id: "landscape", label: "16:9 — Asli", hint: "Untuk highlight landscape." },
];

export const CATEGORY_META = {
  goal: { label: "Gol", icon: "⚽", color: "#2ecc71" },
  penalty: { label: "Penalti", icon: "🎯", color: "#e67e22" },
  red_card: { label: "Kartu merah", icon: "🟥", color: "#e74c3c" },
  chance: { label: "Peluang emas", icon: "✨", color: "#f1c40f" },
  save: { label: "Penyelamatan kiper", icon: "🧤", color: "#3498db" },
  shot: { label: "Tembakan", icon: "💥", color: "#9b59b6" },
  skill: { label: "Skill / dribel", icon: "🪄", color: "#1abc9c" },
  counter: { label: "Serangan balik", icon: "⚡", color: "#e67e22" },
  foul: { label: "Pelanggaran / kartu", icon: "🟨", color: "#f39c12" },
  corner: { label: "Tendangan sudut", icon: "🚩", color: "#95a5a6" },
  offside: { label: "Offside", icon: "🏳️", color: "#95a5a6" },
  big_moment: { label: "Momen besar (belum terverifikasi)", icon: "📣", color: "#e84393" },
  action: { label: "Aksi menarik", icon: "🎬", color: "#7f8c8d" },
  manual: { label: "Klip manual", icon: "✂️", color: "#bdc3c7" },
};

export function categoryMeta(id) {
  return CATEGORY_META[id] || { label: String(id || "Lainnya"), icon: "•", color: "#7f8c8d" };
}

export const SENSITIVITIES = [
  { id: "low", label: "Rendah", hint: "Lebih sedikit kandidat." },
  { id: "normal", label: "Normal", hint: "Bawaan." },
  { id: "high", label: "Tinggi", hint: "Menangkap momen yang sorakannya lemah. Lebih banyak kandidat yang perlu ditinjau." },
  { id: "max", label: "Sangat tinggi", hint: "Hampir semua momen ramai jadi kandidat. Banyak yang perlu ditinjau." },
];

export const COMMENTARY_SCOPES = [
  { id: "peaks", label: "Momen penting (cepat)" },
  { id: "full", label: "Seluruh pertandingan (lebih akurat, lebih lambat)" },
];

export const LANGUAGES = [
  { id: "id", label: "Indonesia" },
  { id: "en", label: "English" },
  { id: "auto", label: "Otomatis" },
];

// ------------------------------------------------------------------ format
export function fmtTime(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

export function fmtDuration(seconds) {
  const s = Math.max(0, Number(seconds) || 0);
  return s >= 60 ? `${Math.floor(s / 60)} mnt ${Math.round(s % 60)} dtk` : `${Math.round(s)} dtk`;
}

export function confidenceLabel(value) {
  const v = Number(value) || 0;
  if (v >= 85) return "Sangat yakin";
  if (v >= 65) return "Yakin";
  if (v >= 45) return "Cukup";
  return "Rendah — tinjau";
}

export function bandLabel(band) {
  return { priority: "Prioritas utama", strong: "Kuat", extra: "Tambahan", weak: "Lemah" }[band] || "—";
}

// ------------------------------------------------------------------ pengaturan analisis
export function buildFootballSettings({ mode, maxClips, commentary, language, useScoreboard, sensitivity, commentaryScope } = {}) {
  const m = MODES.some((x) => x.id === mode) ? mode : "balanced";
  let n = Math.round(Number(maxClips));
  if (!Number.isFinite(n)) n = 12;
  n = Math.min(Math.max(n, 1), 30);
  return {
    mode: m,
    max_clips: n,
    commentary: commentary !== false,
    language: LANGUAGES.some((x) => x.id === language) ? language : "id",
    use_scoreboard: useScoreboard !== false,
    sensitivity: SENSITIVITIES.some((x) => x.id === sensitivity) ? sensitivity : "normal",
    commentary_scope: COMMENTARY_SCOPES.some((x) => x.id === commentaryScope) ? commentaryScope : "peaks",
  };
}

export function validateYoutubeUrl(url) {
  const value = String(url || "").trim();
  if (!value) return "Masukkan link YouTube pertandingan.";
  if (!/^https?:\/\//i.test(value)) return "Link harus diawali http:// atau https://";
  if (value.length > 500) return "Link terlalu panjang.";
  return "";
}

// Memulai analisis. `fetchImpl` / `uploadImpl` diinjeksi agar bisa diuji.
export async function startFootballAnalysis({ api, source, url, file, settings, fetchImpl, uploadImpl, onUploadProgress }) {
  if (source === "upload") {
    if (!file) throw new Error("Pilih file video terlebih dahulu.");
    const form = new FormData();
    form.append("file", file);
    Object.entries(settings).forEach(([key, value]) => form.append(key, String(value)));
    const json = await uploadImpl(`${api}/api/football/analyze-upload`, form, { onProgress: onUploadProgress });
    if (!json || !json.job_id) throw new Error("Respons server tidak valid.");
    return json.job_id;
  }
  const problem = validateYoutubeUrl(url);
  if (problem) throw new Error(problem);
  const res = await fetchImpl(`${api}/api/football/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url: String(url).trim(), ...settings }),
  });
  let json = null;
  try {
    json = await res.json();
  } catch {
    json = null;
  }
  if (!res.ok) throw new Error((json && (json.detail || json.message)) || `Gagal memulai analisis (HTTP ${res.status}).`);
  if (!json || !json.job_id) throw new Error("Respons server tidak valid.");
  return json.job_id;
}

// ------------------------------------------------------------------ status analisis
const STAGE_LABELS = {
  queued: "Menunggu giliran",
  download: "Mengunduh video",
  ingest: "Memeriksa video dan audio",
  scoreboard: "Mencari papan skor",
  audio: "Menganalisis sorakan penonton",
  video: "Memindai video",
  commentary: "Mendengarkan komentator",
  events: "Menilai kandidat event",
  save: "Menyimpan hasil",
  done: "Selesai",
};

export function stageLabel(stage) {
  return STAGE_LABELS[stage] || "Memproses";
}

export function isTerminal(status) {
  return Boolean(status) && (status.state === "done" || status.state === "error");
}

export function progressPercent(status) {
  const p = Number(status && status.progress);
  return Number.isFinite(p) ? Math.round(Math.min(Math.max(p, 0), 1) * 100) : 0;
}

// Jeda polling: cepat di awal, lebih santai untuk analisis panjang.
export function pollDelay(tries) {
  return tries < 10 ? 1000 : tries < 60 ? 2000 : 4000;
}

// ------------------------------------------------------------------ daftar event
export function initialSelection(events) {
  return new Set((events || []).filter((e) => e.selected).map((e) => e.id));
}

export function filterEvents(events, { minScore = 0, categories = null, onlyReview = false } = {}) {
  return (events || []).filter((e) => {
    if ((e.highlight_score ?? 0) < minScore) return false;
    if (categories && categories.size && !categories.has(e.category)) return false;
    if (onlyReview && !e.needs_review) return false;
    return true;
  });
}

export function sortEvents(events, key = "time") {
  const list = [...(events || [])];
  if (key === "score") list.sort((a, b) => b.highlight_score - a.highlight_score || a.time - b.time);
  else if (key === "confidence") list.sort((a, b) => b.confidence - a.confidence || a.time - b.time);
  else list.sort((a, b) => a.time - b.time);
  return list;
}

export function categoryCounts(events) {
  const counts = {};
  (events || []).forEach((e) => {
    counts[e.category] = (counts[e.category] || 0) + 1;
  });
  return counts;
}

export function toggleInSet(set, id) {
  const next = new Set(set);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

export function selectTop(events, count) {
  const ranked = sortEvents(events, "score").slice(0, Math.max(0, count));
  return new Set(ranked.map((e) => e.id));
}

// ------------------------------------------------------------------ batas klip
export const MIN_CLIP_SECONDS = 3;

// Geser mulai/akhir (detik) tanpa melewati durasi video; selalu menyisakan >= MIN_CLIP_SECONDS.
export function adjustBoundary(range, field, delta, duration) {
  let { start, end } = range;
  const d = Number(duration) || Infinity;
  if (field === "start") start = Math.min(Math.max(0, start + delta), end - MIN_CLIP_SECONDS);
  else end = Math.max(Math.min(d, end + delta), start + MIN_CLIP_SECONDS);
  return { start: round2(start), end: round2(end) };
}

export function setBoundary(range, field, value, duration) {
  const v = Number(value);
  if (!Number.isFinite(v)) return range;
  return adjustBoundary(range, field, v - (field === "start" ? range.start : range.end), duration);
}

function round2(x) {
  return Math.round(x * 100) / 100;
}

// Sertakan replay: perpanjang akhir klip sampai akhir replay bila replay dimulai dekat akhir klip.
export function withReplay(range, replays, duration, maxGap = 15) {
  const near = (replays || []).filter((r) => r.start >= range.end - 2 && r.start - range.end <= maxGap).sort((a, b) => a.start - b.start)[0];
  if (!near) return range;
  return { start: range.start, end: round2(Math.min(Number(duration) || near.end, near.end)) };
}

// ------------------------------------------------------------------ render
export function buildRenderPayload(jobId, event, range, options = {}) {
  return {
    job_id: jobId,
    start: range.start,
    end: range.end,
    mode: options.mode || "vertical_blur",
    pin_scoreboard: options.pinScoreboard !== false,
    focus: options.focus === "follow" ? "follow" : "center",
    label: `${categoryMeta(event.category).label} ${fmtTime(event.time)}`,
    output_name: `${categoryMeta(event.category).label}_${fmtTime(event.time).replace(":", "-")}`,
  };
}

export function renderSummary(items) {
  const done = items.filter((i) => i.status === "done").length;
  const failed = items.filter((i) => i.status === "error").length;
  return { total: items.length, done, failed, running: items.filter((i) => i.status === "running").length, pending: items.filter((i) => i.status === "pending").length };
}

// ------------------------------------------------------------------ papan skor
export function rectToPercent(rect) {
  if (!rect) return null;
  return { x: Math.round(rect.x * 1000) / 10, y: Math.round(rect.y * 1000) / 10, w: Math.round(rect.w * 1000) / 10, h: Math.round(rect.h * 1000) / 10 };
}

export function percentToRect(p) {
  const r = { x: Number(p.x) / 100, y: Number(p.y) / 100, w: Number(p.w) / 100, h: Number(p.h) / 100 };
  if (!Object.values(r).every(Number.isFinite)) return null;
  const w = Math.min(Math.max(r.w, 0.03), 0.7);
  const h = Math.min(Math.max(r.h, 0.02), 0.4);
  return { x: round4(Math.min(Math.max(r.x, 0), 1 - w)), y: round4(Math.min(Math.max(r.y, 0), 1 - h)), w: round4(w), h: round4(h) };
}

function round4(x) {
  return Math.round(x * 10000) / 10000;
}

export function frameUrl(api, jobId, t, width = 480, rect = null) {
  const base = `${api}/api/football/frame/${encodeURIComponent(jobId)}?t=${Math.max(0, Number(t) || 0).toFixed(1)}&w=${width}`;
  return rect ? `${base}&x=${rect.x}&y=${rect.y}&bw=${rect.w}&bh=${rect.h}` : base;
}

// Garis waktu kegembiraan -> titik SVG (0-100 x, 0-100 y).
export function timelinePoints(excitement, width = 100, height = 100) {
  const values = excitement || [];
  if (values.length < 2) return "";
  return values.map((v, i) => `${((i / (values.length - 1)) * width).toFixed(2)},${(height - Math.min(Math.max(v, 0), 1) * height).toFixed(2)}`).join(" ");
}

// ------------------------------------------------------------------ jaringan (fetch diinjeksi agar bisa diuji)
async function readJson(res) {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

function errorFrom(json, res, fallback) {
  const detail = json && (json.detail || json.message || json.error);
  return typeof detail === "string" && detail ? detail : `${fallback} (HTTP ${res.status}).`;
}

// Memantau status sampai selesai/galat. Galat jaringan sesaat ditoleransi (backend sibuk saat analisis berat).
export async function pollStatus({ api, jobId, fetchImpl, onStatus, sleep, cancelled = () => false, maxErrors = 6 }) {
  const wait = sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  let tries = 0;
  let failures = 0;
  for (;;) {
    if (cancelled()) return null;
    try {
      const res = await fetchImpl(`${api}/api/football/status/${encodeURIComponent(jobId)}`, { cache: "no-store" });
      const json = await readJson(res);
      if (!res.ok) throw new Error(errorFrom(json, res, "Gagal membaca status"));
      failures = 0;
      if (onStatus) onStatus(json);
      if (isTerminal(json)) return json;
    } catch (err) {
      failures += 1;
      if (failures >= maxErrors) throw new Error(err.message || "Tidak dapat terhubung ke backend.");
    }
    await wait(pollDelay(tries++));
  }
}

export async function fetchResult(api, jobId, fetchImpl) {
  const res = await fetchImpl(`${api}/api/football/result/${encodeURIComponent(jobId)}`, { cache: "no-store" });
  const json = await readJson(res);
  if (!res.ok) throw new Error(errorFrom(json, res, "Gagal memuat hasil"));
  return json;
}

export async function reanalyzeJob({ api, jobId, settings, fetchImpl }) {
  const res = await fetchImpl(`${api}/api/football/reanalyze/${encodeURIComponent(jobId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings || {}),
  });
  const json = await readJson(res);
  if (!res.ok) throw new Error(errorFrom(json, res, "Gagal memulai analisis ulang"));
  return json;
}

export async function saveScoreboard({ api, jobId, rect, redetect, fetchImpl }) {
  const res = await fetchImpl(`${api}/api/football/scoreboard/${encodeURIComponent(jobId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(redetect ? { redetect: true } : { rect }),
  });
  const json = await readJson(res);
  if (!res.ok) throw new Error(errorFrom(json, res, "Gagal menyimpan area papan skor"));
  return json;
}

// Render berurutan (satu per satu). Satu klip gagal tidak menghentikan yang lain.
// items: [{ key, payload }]; onUpdate(key, { status, ...info }).
export async function runRenderQueue({ api, items, fetchImpl, onUpdate, cancelled = () => false }) {
  for (const item of items) onUpdate(item.key, { status: "pending" });
  for (const item of items) {
    if (cancelled()) {
      onUpdate(item.key, { status: "error", error: "Dibatalkan." });
      continue;
    }
    onUpdate(item.key, { status: "running" });
    try {
      const res = await fetchImpl(`${api}/api/football/render`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.payload),
      });
      const json = await readJson(res);
      if (!res.ok) throw new Error(errorFrom(json, res, "Render gagal"));
      onUpdate(item.key, { status: "done", file: json.file, url: `${api}${json.file}`, info: json });
    } catch (err) {
      onUpdate(item.key, { status: "error", error: err.message || "Render gagal." });
    }
  }
}

// Ringkasan perubahan skor / replay untuk panel papan skor.
export function describeScoreboard(sb) {
  if (!sb) return { found: false, text: "Belum ada data papan skor." };
  if (!sb.found || !sb.rect) return { found: false, text: (sb.notes && sb.notes[0]) || "Papan skor tidak ditemukan." };
  const corner = { "top-left": "kiri atas", "top-right": "kanan atas", "bottom-left": "kiri bawah", "bottom-right": "kanan bawah" }[sb.corner] || "";
  const how = sb.manual ? "Diatur manual" : `Terdeteksi${corner ? ` di pojok ${corner}` : ""} (keyakinan ${Math.round((sb.confidence || 0) * 100)}%)`;
  const changes = (sb.score_changes || []).length;
  const hidden = (sb.absent || []).length;
  return { found: true, text: `${how}. ${changes} perubahan angka terdeteksi, hilang ${hidden}× (replay/iklan).` };
}


// ------------------------------------------------------------------ hitung ulang cepat, klip manual, diagnostik
export async function rescoreJob({ api, jobId, patch, fetchImpl }) {
  const res = await fetchImpl(`${api}/api/football/rescore/${encodeURIComponent(jobId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch || {}),
  });
  const json = await readJson(res);
  if (!res.ok) throw new Error(errorFrom(json, res, "Gagal menghitung ulang"));
  return json;
}

// "83" | "1:23" | "1:02:03" -> detik; NaN jika tidak valid.
export function parseTimeInput(text) {
  const value = String(text ?? "").trim();
  if (!value) return NaN;
  const parts = value.split(":");
  if (parts.length > 3 || parts.some((p) => !/^\d+(\.\d+)?$/.test(p))) return NaN;
  const nums = parts.map(Number);
  if (nums.slice(1).some((n) => n >= 60)) return NaN;
  return nums.reduce((acc, n) => acc * 60 + n, 0);
}

export function makeManualEvent(id, startText, endText, duration) {
  const start = parseTimeInput(startText);
  const end = parseTimeInput(endText);
  if (!Number.isFinite(start) || !Number.isFinite(end)) throw new Error("Isi waktu mulai dan akhir, mis. 12:30 atau 750.");
  if (end - start < MIN_CLIP_SECONDS) throw new Error(`Klip minimal ${MIN_CLIP_SECONDS} detik (akhir harus setelah mulai).`);
  const d = Number(duration);
  if (Number.isFinite(d) && d > 0 && start >= d) throw new Error(`Waktu mulai melewati durasi video (${fmtTime(d)}).`);
  const last = Number.isFinite(d) && d > 0 ? Math.min(end, d) : end;
  if (last - start < MIN_CLIP_SECONDS) throw new Error("Rentang klip terlalu pendek setelah disesuaikan dengan durasi video.");
  return {
    id, manual: true, category: "manual", time: round2(start), start: round2(start), end: round2(last), selected: true,
    highlight_score: 0, confidence: 0, band: "weak", needs_review: false, replays: [], components: {}, reasons: ["Klip ditambahkan manual."], evidence_data: {},
  };
}

export function mergeEvents(events, manual) {
  return [...(events || []), ...(manual || [])];
}

// Saran saat klip terpilih sedikit: menunjuk penyebab yang paling mungkin dari sinyal yang tersimpan.
export function fewClipsHint(result, minExpected = 3) {
  if (!result || !result.stats) return null;
  const selected = result.stats.selected ?? 0;
  if (selected >= minExpected) return null;
  const sig = result.stats.signals || {};
  const settings = result.settings || {};
  const tips = [];
  if (sig.audio_z_max !== undefined && sig.audio_surges_z5 === 0) {
    tips.push("Sorakan penonton di video ini tampak datar (kemungkinan audio sudah dinormalkan), jadi deteksi sulit mengandalkan suara.");
  }
  if (settings.sensitivity !== "high" && settings.sensitivity !== "max") tips.push("Coba sensitivitas Tinggi.");
  if (settings.mode !== "many") tips.push("Coba mode Banyak untuk melihat kandidat yang lebih lemah.");
  if (settings.commentary_scope !== "full") tips.push("Analisis ulang dengan komentator di seluruh pertandingan akan menangkap kata “gol”, “penalti”, “kartu merah” di momen yang sorakannya lemah.");
  if (!(result.scoreboard && result.scoreboard.found)) tips.push("Papan skor tidak terdeteksi; periksa areanya, karena perubahan skor adalah bukti gol terkuat.");
  tips.push("Jika masih meleset, tambahkan klip manual dari waktu yang kamu tahu.");
  return { selected, tips };
}

// Laporan ringkas (tanpa isi video) yang bisa ditempel ke chat untuk membantu kalibrasi.
export function buildDiagnosticReport(result) {
  if (!result) return "";
  const s = result.source || {};
  const events = (result.events || []).slice().sort((a, b) => b.highlight_score - a.highlight_score).slice(0, 25).map((e) => ({
    t: fmtTime(e.time), kategori: e.category, skor: e.highlight_score, keyakinan: e.confidence, terpilih: Boolean(e.selected), tinjau: Boolean(e.needs_review),
    bukti: (e.evidence || []).map((x) => `${x.type}:${x.weight}`), replay: (e.replays || []).length,
  }));
  const sb = result.scoreboard || {};
  const report = {
    versi: 1,
    video: { durasi: s.duration, lebar: s.width, tinggi: s.height, audio: s.has_audio, asal: s.origin },
    pengaturan: result.settings,
    sinyal: (result.stats || {}).signals,
    komentator: result.commentary,
    papan_skor: { ditemukan: Boolean(sb.found), pojok: sb.corner, keyakinan: sb.confidence, manual: Boolean(sb.manual), perubahan: (sb.score_changes || []).length, hilang: (sb.absent || []).length },
    waktu_tahap_detik: (result.stats || {}).stages,
    kandidat: (result.stats || {}).candidates,
    terpilih: (result.stats || {}).selected,
    catatan: result.notes || [],
    event_teratas: events,
  };
  return JSON.stringify(report, null, 1);
}
