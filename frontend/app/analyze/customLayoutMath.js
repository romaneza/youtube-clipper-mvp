// Perhitungan murni untuk editor "Gaming — Custom".
//
// Semua kotak (area gameplay / facecam) dinyatakan sebagai pecahan 0..1 dari video sumber:
// { x, y, w, h }. Bentuk kotak TERKUNCI: sama persis dengan bentuk kotak tujuannya di
// kanvas 1080x1920, sehingga tidak ada rasio bebas dan tidak ada distorsi.

export const CANVAS_W = 1080;
export const CANVAS_H = 1920;

// Rasio tinggi gameplay : facecam. Urutan sesuai referensi desain.
export const RATIO_OPTIONS = ["60:40", "65:35", "70:30"];
export const DEFAULT_RATIO = "70:30";
// Termasuk rasio untuk mode mediashare (bagian atas media, bawah reaksi).
const SHARE = { "70:30": 0.7, "65:35": 0.65, "60:40": 0.6, "50:50": 0.5, "40:60": 0.4, "35:65": 0.35, "30:70": 0.3 };

export const MIN_W = { gameplay: 0.15, facecam: 0.08 };

const clamp = (value, lo, hi) => Math.min(Math.max(value, lo), hi);

// Harus sama dengan backend (layouts.custom_heights).
export function sectionHeights(ratio) {
  const share = SHARE[ratio];
  if (!share) throw new Error(`Rasio tidak dikenal: ${ratio}`);
  const game = Math.round((CANVAS_H * share) / 2) * 2;
  return { game, face: CANVAS_H - game };
}

// Lebar / tinggi kotak tujuan di kanvas untuk area tertentu.
export function targetAspect(ratio, area) {
  const heights = sectionHeights(ratio);
  return CANVAS_W / (area === "gameplay" ? heights.game : heights.face);
}

// srcAspect = lebar video sumber / tinggi video sumber (piksel).
// Kotak berbentuk aspect (w/h piksel) => h_frac = w_frac * srcAspect / aspect.
export const heightFromWidth = (w, aspect, srcAspect) => (w * srcAspect) / aspect;
export const widthFromHeight = (h, aspect, srcAspect) => (h * aspect) / srcAspect;

// Lebar terbesar yang masih muat jika pojok kiri-atas kotak di (x, y).
export function maxWidthAt(x, y, aspect, srcAspect) {
  return Math.min(1 - x, widthFromHeight(1 - y, aspect, srcAspect));
}

// Paksa kotak: bentuk terkunci, ukuran dalam batas, posisi di dalam video.
export function fitRect(rect, aspect, srcAspect, minW) {
  const maxFull = Math.min(1, widthFromHeight(1, aspect, srcAspect));
  const w = clamp(rect.w, Math.min(minW, maxFull), maxFull);
  const h = heightFromWidth(w, aspect, srcAspect);
  return {
    x: clamp(rect.x, 0, 1 - w),
    y: clamp(rect.y, 0, 1 - h),
    w,
    h,
  };
}

export function moveRect(rect, dx, dy, aspect, srcAspect, minW) {
  return fitRect({ ...rect, x: rect.x + dx, y: rect.y + dy }, aspect, srcAspect, minW);
}

// Ubah ukuran dengan pojok kiri-atas tetap (pegangan di pojok kanan-bawah).
export function resizeRect(rect, newW, aspect, srcAspect, minW) {
  const maxW = Math.max(maxWidthAt(rect.x, rect.y, aspect, srcAspect), 0);
  const w = clamp(newW, Math.min(minW, maxW), maxW);
  return { x: rect.x, y: rect.y, w, h: heightFromWidth(w, aspect, srcAspect) };
}

// Ubah ukuran dengan titik tengah tetap (slider skala).
export function scaleRectToWidth(rect, newW, aspect, srcAspect, minW) {
  const cx = rect.x + rect.w / 2;
  const cy = rect.y + rect.h / 2;
  const h = heightFromWidth(newW, aspect, srcAspect);
  return fitRect({ x: cx - newW / 2, y: cy - h / 2, w: newW, h }, aspect, srcAspect, minW);
}

export function defaultGameplay(ratio, srcAspect) {
  const aspect = targetAspect(ratio, "gameplay");
  const w = Math.min(1, widthFromHeight(1, aspect, srcAspect));
  return fitRect({ x: (1 - w) / 2, y: 0, w, h: 1 }, aspect, srcAspect, MIN_W.gameplay);
}

// Facecam awal: pojok kanan-bawah, lebar 25%.
export function defaultFacecam(ratio, srcAspect) {
  const aspect = targetAspect(ratio, "facecam");
  const w = 0.25;
  const h = heightFromWidth(w, aspect, srcAspect);
  return fitRect({ x: 1 - w, y: 1 - h, w, h }, aspect, srcAspect, MIN_W.facecam);
}

// Nilai awal mode mediashare, diukur dari live reaction pada umumnya:
// PiP media di kiri-bawah, pembawa acara di tengah (chat kanan sengaja tidak ikut).
export function defaultMediaShare(ratio, srcAspect) {
  const mediaAspect = targetAspect(ratio, "gameplay");
  const mediaW = Math.min(0.30, Math.max(0.18, widthFromHeight(0.32, mediaAspect, srcAspect)));
  const mediaH = heightFromWidth(mediaW, mediaAspect, srcAspect);
  const media = fitRect(
    { x: 0.015, y: Math.max(0, 1 - mediaH - 0.135), w: mediaW, h: mediaH },
    mediaAspect, srcAspect, MIN_W.gameplay
  );
  const faceAspect = targetAspect(ratio, "facecam");
  const faceW = Math.min(0.46, widthFromHeight(0.88, faceAspect, srcAspect));
  const faceH = heightFromWidth(faceW, faceAspect, srcAspect);
  const face = fitRect(
    { x: 0.47 - faceW / 2, y: 0.10, w: faceW, h: faceH },
    faceAspect, srcAspect, MIN_W.facecam
  );
  return { ratio, swap: false, gameplay: media, facecam: face };
}

export function defaultValue(ratio, srcAspect) {
  return {
    ratio,
    swap: false,
    gameplay: defaultGameplay(ratio, srcAspect),
    facecam: defaultFacecam(ratio, srcAspect),
  };
}

// Ganti rasio: tiap kotak mempertahankan titik tengah dan lebarnya, bentuknya mengikuti rasio baru.
export function changeRatio(value, newRatio, srcAspect) {
  const adapt = (rect, area) => {
    const aspect = targetAspect(newRatio, area);
    return scaleRectToWidth(rect, rect.w, aspect, srcAspect, MIN_W[area]);
  };
  return { ...value, ratio: newRatio, gameplay: adapt(value.gameplay, "gameplay"), facecam: adapt(value.facecam, "facecam") };
}

// Pasang kotak facecam ke hasil deteksi otomatis (pusat dan lebar mengikuti deteksi, bentuk tetap terkunci).
export function fitFacecamToRegion(region, ratio, srcAspect) {
  const aspect = targetAspect(ratio, "facecam");
  const w = Math.max(region.w, MIN_W.facecam);
  const h = heightFromWidth(w, aspect, srcAspect);
  const cx = region.x + region.w / 2;
  const cy = region.y + region.h / 2;
  return fitRect({ x: cx - w / 2, y: cy - h / 2, w, h }, aspect, srcAspect, MIN_W.facecam);
}

const round4 = (n) => Math.round(n * 10000) / 10000;

// Nilai yang dikirim ke backend: dibulatkan dan dijamin tidak keluar frame karena pembulatan.
export function serializeRect(rect) {
  const x = clamp(round4(rect.x), 0, 1);
  const y = clamp(round4(rect.y), 0, 1);
  return {
    x,
    y,
    w: Math.min(round4(rect.w), round4(1 - x)),
    h: Math.min(round4(rect.h), round4(1 - y)),
  };
}

export function serializeValue(value) {
  return {
    ratio: value.ratio,
    swap: Boolean(value.swap),
    gameplay: serializeRect(value.gameplay),
    facecam: serializeRect(value.facecam),
  };
}

// Bentuk (w/h piksel di video sumber) sebuah kotak. Harus sama dengan targetAspect.
export function pixelAspect(rect, srcAspect) {
  return (rect.w * srcAspect) / rect.h;
}

export function describeRect(rect) {
  const pct = (n) => `${Math.round(n * 100)}%`;
  return { size: `${pct(rect.w)} × ${pct(rect.h)}`, position: `${pct(rect.x)}, ${pct(rect.y)}` };
}

export function formatTime(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const m = Math.floor(total / 60);
  const s = String(total % 60).padStart(2, "0");
  return `${m}:${s}`;
}
