"use client";

// Panel "Football Highlights" di halaman utama. Memulai analisis lalu mengarahkan ke halaman /football.
// Ditulis tanpa JSX (createElement) agar logikanya bisa diuji di luar Next.js.

import { createElement as h, useEffect, useState } from "react";
import LocalUploadPanel from "./LocalUploadPanel.js";
import { DEFAULT_UPLOAD_CONFIG, uploadWithProgress, validateVideoFile } from "./analyzeOptions.js";
import { COMMENTARY_SCOPES, LANGUAGES, MODES, SENSITIVITIES, buildFootballSettings, startFootballAnalysis } from "./footballLogic.js";

const INK = "#e8eaf0";
const MUTED = "#9aa3b5";
const inputStyle = {
  width: "100%", boxSizing: "border-box", background: "#0e121b", color: INK,
  border: "1px solid #353a48", borderRadius: 8, padding: "8px 10px", fontSize: 13,
};

function tabButton(label, active, onClick, disabled) {
  return h(
    "button",
    {
      type: "button", role: "tab", "aria-selected": active, disabled, onClick, "data-fb": `tab-${label}`,
      style: {
        flex: 1, padding: "9px 10px", borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: disabled ? "default" : "pointer",
        color: INK, border: active ? "1px solid #8f9bb8" : "1px solid #353a48", background: active ? "#262d3d" : "#11141c",
        opacity: disabled && !active ? 0.55 : 1,
      },
    },
    label
  );
}

export default function FootballStartPanel(props) {
  const { api, onStarted, fetchImpl, uploadImpl } = props;
  const doFetch = fetchImpl || ((...args) => fetch(...args));
  const doUpload = uploadImpl || uploadWithProgress;

  const [source, setSource] = useState("youtube");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState("");
  const [config, setConfig] = useState(null);
  const [mode, setMode] = useState("balanced");
  const [maxClips, setMaxClips] = useState(12);
  const [commentary, setCommentary] = useState(true);
  const [language, setLanguage] = useState("id");
  const [sensitivity, setSensitivity] = useState("normal");
  const [scope, setScope] = useState("peaks");
  const [useScoreboard, setUseScoreboard] = useState(true);
  const [loading, setLoading] = useState(false);
  const [uploadPct, setUploadPct] = useState(0);
  const [error, setError] = useState("");

  // Konfigurasi upload (ukuran & ekstensi).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await doFetch(`${api}/api/upload-config`, { cache: "no-store" });
        if (res.ok) {
          const cfg = await res.json();
          if (!cancelled && Array.isArray(cfg.extensions) && cfg.max_mb) setConfig(cfg);
        }
      } catch {
        // Tanpa backend: validasi memakai nilai bawaan.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api]);

  function chooseFile(selected) {
    const problem = validateVideoFile(selected, config || DEFAULT_UPLOAD_CONFIG);
    setError("");
    if (problem) {
      setFile(null);
      setFileError(problem);
      return;
    }
    setFileError("");
    setFile(selected);
  }

  async function start() {
    if (loading) return;
    setError("");
    setUploadPct(0);
    setLoading(true);
    try {
      const jobId = await startFootballAnalysis({
        api, source, url, file,
        settings: buildFootballSettings({ mode, maxClips, commentary, language, useScoreboard, sensitivity, commentaryScope: scope }),
        fetchImpl: doFetch, uploadImpl: doUpload, onUploadProgress: setUploadPct,
      });
      if (onStarted) onStarted(jobId);
    } catch (err) {
      setError(err.message || "Gagal memulai analisis.");
      setLoading(false);
    }
  }

  const modeInfo = MODES.find((m) => m.id === mode);
  const sensInfo = SENSITIVITIES.find((x) => x.id === sensitivity);

  return h(
    "div",
    { "data-fb": "panel", style: { display: "flex", flexDirection: "column", gap: 14 } },
    h(
      "div",
      null,
      h("div", { style: { fontSize: 15, fontWeight: 800, color: INK } }, "⚽ Football Highlights"),
      h("div", { style: { fontSize: 12.5, color: MUTED, lineHeight: 1.5, marginTop: 4 } },
        "Cari momen penting dari pertandingan penuh: gol, penalti, penyelamatan, peluang, kartu merah. Papan skor dideteksi dan tetap terlihat di video 9:16.")
    ),
    h("div", { role: "tablist", style: { display: "flex", gap: 8 } },
      tabButton("▶ YouTube Link", source === "youtube", () => { setSource("youtube"); setError(""); }, loading),
      tabButton("⬆ Upload Video Lokal", source === "upload", () => { setSource("upload"); setError(""); }, loading)),
    source === "youtube"
      ? h("div", { className: "urlInput" },
          h("span", { className: "urlIcon" }, "▶"),
          h("input", {
            "data-fb": "url", value: url, disabled: loading, placeholder: "Paste link pertandingan (YouTube)…",
            onChange: (event) => setUrl(event.target.value),
            onKeyDown: (event) => { if (event.key === "Enter" && !loading) start(); },
          }))
      : h(LocalUploadPanel, { file, error: fileError, config: config || DEFAULT_UPLOAD_CONFIG, disabled: loading, onSelect: chooseFile, onClear: () => { setFile(null); setFileError(""); } }),
    h("div", null,
      h("label", { className: "fieldLabel" }, "MODE SELEKSI"),
      h("div", { style: { display: "flex", gap: 8, marginTop: 6 } },
        ...MODES.map((m) =>
          tabButton(m.label, mode === m.id, () => setMode(m.id), loading))),
      h("div", { "data-fb": "mode-hint", style: { fontSize: 12, color: MUTED, marginTop: 6 } }, modeInfo ? modeInfo.hint : "")),
    h("div", null,
      h("label", { className: "fieldLabel" }, "SENSITIVITAS DETEKSI"),
      h("div", { style: { display: "flex", gap: 8, marginTop: 6, flexWrap: "wrap" } },
        ...SENSITIVITIES.map((x) => tabButton(x.label, sensitivity === x.id, () => setSensitivity(x.id), loading))),
      h("div", { "data-fb": "sens-hint", style: { fontSize: 12, color: MUTED, marginTop: 6 } },
        `${sensInfo ? sensInfo.hint : ""} Bisa diubah lagi setelah analisis tanpa memindai ulang video.`)),
    h("div", null,
      h("label", { className: "fieldLabel" }, `JUMLAH KLIP MAKSIMAL: ${maxClips}`),
      h("input", { "data-fb": "max", type: "range", min: 1, max: 30, step: 1, value: maxClips, disabled: loading, onChange: (event) => setMaxClips(Number(event.target.value)), style: { width: "100%", accentColor: "#e0554f" } }),
      h("div", { style: { fontSize: 12, color: MUTED } }, "Ini batas atas. Jika kandidat berkualitas lebih sedikit, jumlah klip tidak dipaksa memenuhi kuota.")),
    h("label", { style: { display: "flex", gap: 8, alignItems: "center", fontSize: 13, color: INK } },
      h("input", { "data-fb": "scoreboard", type: "checkbox", checked: useScoreboard, disabled: loading, onChange: (event) => setUseScoreboard(event.target.checked) }),
      "Deteksi papan skor (bukti gol + tetap terlihat di 9:16)"),
    h("div", { style: { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" } },
      h("label", { style: { display: "flex", gap: 8, alignItems: "center", fontSize: 13, color: INK } },
        h("input", { "data-fb": "commentary", type: "checkbox", checked: commentary, disabled: loading, onChange: (event) => setCommentary(event.target.checked) }),
        "Dengarkan komentator (Whisper, lebih lambat)"),
      commentary && h("select", { "data-fb": "language", value: language, disabled: loading, onChange: (event) => setLanguage(event.target.value), style: { ...inputStyle, width: "auto" } },
        ...LANGUAGES.map((l) => h("option", { key: l.id, value: l.id }, l.label))),
      commentary && h("select", { "data-fb": "scope", value: scope, disabled: loading, onChange: (event) => setScope(event.target.value), style: { ...inputStyle, width: "auto" } },
        ...COMMENTARY_SCOPES.map((c) => h("option", { key: c.id, value: c.id }, c.label)))),
    h("div", { style: { fontSize: 12, color: MUTED, lineHeight: 1.5 } },
      "Analisis berjalan di latar belakang dan bisa memakan waktu belasan menit untuk pertandingan penuh, tergantung komputer. Proyek tersimpan dan bisa dibuka lagi."),
    error && h("div", { "data-fb": "error", className: "errorMessage" }, error),
    loading && source === "upload" && uploadPct > 0 && uploadPct < 100 && h("div", { "data-fb": "upload-progress", style: { fontSize: 12, color: MUTED } }, `Mengunggah… ${uploadPct}%`),
    h("button", { "data-fb": "start", type: "button", className: "analyzeButton", disabled: loading, onClick: start },
      h("span", null, loading ? "Memulai analisis…" : "Mulai Analisis Football"),
      !loading && h("span", { className: "buttonArrow" }, "→"))
  );
}
