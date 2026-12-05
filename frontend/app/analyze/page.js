"use client";

import { useEffect, useRef, useState } from "react";
import GamingCustomEditor from "./GamingCustomEditor";
import CaptionStylePanel from "./CaptionStylePanel";
import ManualClipPanel from "./ManualClipPanel";
import useModal from "../useModal";
import PreviewDialog from "./PreviewDialog";
import {
  TEMPLATES as CAPTION_TEMPLATES,
  activeTemplateId,
  deleteCustomTemplate,
  loadCustomTemplates,
  loadSavedStyle,
  positionY,
  saveCustomTemplate,
  saveStyle,
  stylePayload,
  templateStyle,
} from "./captionStyles";
import {
  LANGUAGE_OPTIONS,
  describeLanguage,
  extractErrorMessage,
  initialLayout,
  languageLooksUncertain,
} from "../analyzeOptions";
import { describeRect, serializeValue } from "./customLayoutMath";

const API = String.fromCharCode(
  104,116,116,112,58,47,47,49,50,55,46,48,46,48,46,49,58,56,48,48,48
);


const LAYOUTS = [
  { id: "center", label: "Center Crop (standar)", hint: "Crop 9:16 di tengah, seperti sebelumnya" },
  { id: "talking_head", label: "Talking Head", hint: "Satu orang; geser fokus ke kiri/kanan" },
  { id: "blur_landscape", label: "Landscape + Background Blur", hint: "Video utuh di tengah, latar diburamkan" },
  { id: "multicam_auto", label: "Podcast — Multi-Kamera (otomatis)", hint: "1 orang: crop ke wajah. 2+ orang / shot lebar: landscape + blur. Dipilih otomatis per shot" },
  { id: "split_two", label: "Podcast — Split 2 Speaker", hint: "Dua orang atas/bawah, posisi tetap (tanpa tracking)" },
  { id: "gaming_split", label: "Gaming — Gameplay 70 / Facecam 30", hint: "Gameplay di atas, facecam di bawah" },
  { id: "gaming_overlay", label: "Gaming — Gameplay Penuh + Facecam Kecil", hint: "Facecam kecil di atas gameplay" },
  { id: "gaming_custom", label: "Gaming — Custom (atur manual)", hint: "Atur area gameplay & facecam sendiri (drag + skala). Rasio 70:30 / 65:35 / 60:40" },
];

const FACECAM_CORNERS = [
  { id: "bottom_right", label: "Pojok kanan bawah" },
  { id: "bottom_left", label: "Pojok kiri bawah" },
  { id: "top_right", label: "Pojok kanan atas" },
  { id: "top_left", label: "Pojok kiri atas" },
];

function formatTimestamp(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  return [hours, minutes, secs]
    .map((value) => String(value).padStart(2, "0"))
    .join(":");
}

function parseTimestamp(value) {
  const input = String(value).trim();
  const match = input.match(/^(\d+):([0-5]\d):([0-5]\d)$/);

  if (match) {
    return Number(match[1]) * 3600
      + Number(match[2]) * 60
      + Number(match[3]);
  }

  if (/^\d+(\.\d+)?$/.test(input)) {
    return Number(input);
  }

  return NaN;
}

function formatTime(seconds) {
  const s = Math.floor(Number(seconds) || 0);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function hashtagsForClip(clip) {
  const supplied = clip.hashtags;
  if (Array.isArray(supplied) && supplied.length) {
    return supplied.map((tag) => String(tag).startsWith("#") ? String(tag) : `#${tag}`).join(" ");
  }
  if (typeof supplied === "string" && supplied.trim()) return supplied;

  const text = `${clip.viral_title || ""} ${clip.title || ""} ${clip.transcript || ""}`;
  const stop = new Set([
    "yang", "dan", "atau", "untuk", "dari", "dengan", "ini", "itu",
    "karena", "kalau", "jadi", "ada", "aku", "kamu", "dia", "kita",
    "the", "and", "for", "with", "this", "that", "you", "your", "are",
    "was", "were", "have", "has", "what", "when", "how", "why", "then",
  ]);
  const words = text.toLowerCase().match(/[a-z0-9\u00C0-\u024F]+/g) || [];
  const tags = [];
  for (const word of words) {
    if (word.length < 4 || stop.has(word) || /^\d+$/.test(word)) continue;
    const tag = `#${word}`;
    if (!tags.includes(tag)) tags.push(tag);
    if (tags.length >= 4) break;
  }
  return [...tags, "#Shorts"].join(" ");
}

export default function AnalyzePage() {
  const [jobId, setJobId] = useState("");
  const [data, setData] = useState(null);
  const [project, setProject] = useState(null);
  const [selected, setSelected] = useState([]);
  const [captions, setCaptions] = useState([]);
  const [useCaption, setUseCaption] = useState(true);
  const [layout, setLayout] = useState("center");
  const [focusX, setFocusX] = useState(50);
  const [splitSwap, setSplitSwap] = useState(false);
  const [outputSettings, setOutputSettings] = useState({ output_dir: "", save_copy: false, suggested_dir: "" });
  const [outputDirInput, setOutputDirInput] = useState("");
  const [outputBusy, setOutputBusy] = useState(false);
  const [outputMessage, setOutputMessage] = useState({ ok: true, text: "" });
  const [batch, setBatch] = useState({ running: false, stopping: false, current: 0, total: 0, results: [] });
  const cancelRef = useRef(false);
  const [facecamMode, setFacecamMode] = useState("auto");
  const [facecamScale, setFacecamScale] = useState(1);
  const [customLayout, setCustomLayout] = useState(null); // { ratio, swap, gameplay, facecam }
  const [customEditorOpen, setCustomEditorOpen] = useState(false);
  const [customReady, setCustomReady] = useState(false);
  const [captionStyle, setCaptionStyle] = useState(() => templateStyle("classic"));
  const [captionTemplates, setCaptionTemplates] = useState([]);
  const [captionFonts, setCaptionFonts] = useState([]);
  const [captionStyleReady, setCaptionStyleReady] = useState(false);
  const [captionPanelOpen, setCaptionPanelOpen] = useState(false);
  const captionDialogRef = useModal(captionPanelOpen, () => setCaptionPanelOpen(false));
  const [sourceLabel, setSourceLabel] = useState("");
  const [sourceIcon, setSourceIcon] = useState(true);
  const [sourceCustom, setSourceCustom] = useState(false); // true = diubah/dikosongkan sendiri oleh pengguna
  const [sourceReady, setSourceReady] = useState(false);
  const sourceInitRef = useRef("");
  const [facecamDetect, setFacecamDetect] = useState({ loading: false, result: null, error: "" });
  const [rendered, setRendered] = useState({});
  const [rendering, setRendering] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reanalyzeLanguage, setReanalyzeLanguage] = useState(null); // null = ikut pengaturan tersimpan
  const [reanalyzing, setReanalyzing] = useState(false);
  const [reanalyzeError, setReanalyzeError] = useState("");
  const [captionSearch, setCaptionSearch] = useState("");
  const [activeCaptionClipIndex, setActiveCaptionClipIndex] = useState(0);
  const [captionAiBusy, setCaptionAiBusy] = useState(false);
  const [captionAiStatus, setCaptionAiStatus] = useState("");
  const [aiTitleBusyIndex, setAiTitleBusyIndex] = useState(null);
  const [layoutPreviewSrc, setLayoutPreviewSrc] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");

  // Mode kerja: klip AI hasil analisis, atau potong manual dari transkrip.
  const [workspaceMode, setWorkspaceMode] = useState("ai");
  const [manualStart, setManualStart] = useState(0);
  const [manualEnd, setManualEnd] = useState(60);
  const [manualReady, setManualReady] = useState(false);
  const [manualRenderError, setManualRenderError] = useState("");

  function applyOutputSettings(json) {
    setOutputSettings(json);
    setOutputDirInput(json.output_dir || "");
  }

  async function loadOutputSettings() {
    try {
      const res = await fetch(`${API}/api/output-settings`, { cache: "no-store" });
      if (res.ok) applyOutputSettings(await res.json());
    } catch {
      // Backend belum aktif: pengaturan folder dimuat ulang saat halaman dibuka lagi.
    }
  }

  useEffect(() => {
    loadOutputSettings();
  }, []);

  async function callOutputApi(path, body) {
    setOutputBusy(true);
    setOutputMessage({ ok: true, text: "" });
    try {
      const res = await fetch(`${API}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Permintaan gagal.");
      return json;
    } catch (err) {
      setOutputMessage({ ok: false, text: err.message || "Permintaan gagal." });
      return null;
    } finally {
      setOutputBusy(false);
    }
  }

  async function saveOutputDir() {
    const json = await callOutputApi("/api/output-settings", { output_dir: outputDirInput.trim() });
    if (json) {
      applyOutputSettings(json);
      setOutputMessage({
        ok: true,
        text: json.output_dir ? "Folder simpan diperbarui." : "Folder simpan dikosongkan.",
      });
    }
  }

  async function pickOutputFolder() {
    const json = await callOutputApi("/api/output-settings/pick-folder");
    if (json && !json.cancelled) {
      applyOutputSettings(json);
      setOutputMessage({ ok: true, text: "Folder dipilih." });
    }
  }

  async function toggleSaveCopy() {
    if (!outputSettings.output_dir) {
      setOutputMessage({ ok: false, text: "Atur folder simpan dulu." });
      return;
    }
    const json = await callOutputApi("/api/output-settings", { save_copy: !outputSettings.save_copy });
    if (json) applyOutputSettings(json);
  }

  async function openOutputFolder() {
    const json = await callOutputApi("/api/output-settings/open");
    if (json) setOutputMessage({ ok: true, text: "Folder dibuka." });
  }

  // Source video: isi otomatis dari nama channel saat analisis, kecuali pengguna sudah menulis sendiri.
  useEffect(() => {
    if (!data || !jobId || sourceInitRef.current === jobId) return;
    sourceInitRef.current = jobId;
    let stored = null;
    try {
      stored = JSON.parse(localStorage.getItem(`menoclipper_source_${jobId}`) || "null");
    } catch {
      stored = null;
    }
    if (stored && stored.custom) {
      setSourceLabel(String(stored.label || ""));
      setSourceCustom(true);
    } else {
      setSourceLabel(String(data.channel || ""));
      setSourceCustom(false);
    }
    setSourceIcon(stored ? stored.icon !== false : true);
    setSourceReady(true);
  }, [data, jobId]);

  useEffect(() => {
    if (!sourceReady || !jobId) return;
    try {
      localStorage.setItem(
        `menoclipper_source_${jobId}`,
        JSON.stringify({ label: sourceLabel, icon: sourceIcon, custom: sourceCustom })
      );
    } catch {
      // Tidak masalah jika penyimpanan lokal tidak tersedia.
    }
  }, [sourceReady, jobId, sourceLabel, sourceIcon, sourceCustom]);

  // Layout Custom: dimuat dan disimpan per proyek.
  useEffect(() => {
    if (!jobId) return;
    try {
      const stored = JSON.parse(localStorage.getItem(`menoclipper_custom_${jobId}`) || "null");
      if (stored && stored.gameplay && stored.facecam && stored.ratio) setCustomLayout(stored);
    } catch {
      // Simpanan rusak diabaikan; pengguna cukup mengatur ulang.
    }
    setCustomReady(true);
  }, [jobId]);

  useEffect(() => {
    if (!customReady || !jobId || !customLayout) return;
    try {
      localStorage.setItem(`menoclipper_custom_${jobId}`, JSON.stringify(serializeValue(customLayout)));
    } catch {
      // Tidak masalah jika penyimpanan lokal tidak tersedia.
    }
  }, [customReady, jobId, customLayout]);

  useEffect(() => {
    if (layout === "gaming_custom" && customReady && !customLayout) setCustomEditorOpen(true);
  }, [layout, customReady, customLayout]);

  // Preset Gaming di beranda membawa ?preset=… ke halaman ini; pakai layout awalnya sekali
  // saat halaman dibuka. Pilihan layout setelah itu tetap milik pengguna.
  useEffect(() => {
    const presetLayoutId = initialLayout(window.location.search);
    if (presetLayoutId) setLayout(presetLayoutId);
  }, []);

  // Caption Style: gaya terakhir & template buatan pengguna diingat di browser.
  useEffect(() => {
    setCaptionStyle(loadSavedStyle(localStorage));
    setCaptionTemplates(loadCustomTemplates(localStorage));
    setCaptionStyleReady(true);

    let cancelled = false;
    (async () => {
      try {
        const response = await fetch(`${API}/api/caption-fonts`, { cache: "no-store" });
        if (!response.ok) return;
        const json = await response.json();
        if (!cancelled && Array.isArray(json.custom)) setCaptionFonts(json.custom);
      } catch {
        // Tanpa daftar font khusus, pilihan font Mac tetap tersedia.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (captionStyleReady) saveStyle(localStorage, captionStyle);
  }, [captionStyleReady, captionStyle]);

  // Rentang awal mode klip manual: 60 detik pertama (atau seluruh video bila lebih pendek).
  useEffect(() => {
    const total = Number(data?.duration) || 0;
    if (total <= 0) return;
    setManualStart(0);
    setManualEnd(Math.min(total, 60));
    setManualReady(false);
    setManualRenderError("");
  }, [jobId, data?.duration]);

  // Preview panel OUTPUT memakai frame nyata yang dipotong persis seperti render.
  useEffect(() => {
    const clip = workspaceMode === "manual"
      ? { start: manualStart, end: manualEnd }
      : ((Array.isArray(data?.clips) ? data.clips : [])[activeCaptionClipIndex]
        || (Array.isArray(data?.clips) ? data.clips[0] : null));
    if (!clip || !jobId) {
      setLayoutPreviewSrc("");
      return undefined;
    }
    const timer = setTimeout(() => {
      let params;
      try {
        params = JSON.stringify(buildLayoutParams());
      } catch {
        return; // pengaturan layout belum lengkap (mis. Gaming Custom belum diatur)
      }
      const query = new URLSearchParams({
        start: String(Number(clip.start) || 0),
        end: String(Number(clip.end) || 0),
        layout,
        layout_params: params,
        w: "306",
      });
      setLayoutPreviewSrc(
        `${API}/api/layout-preview/${encodeURIComponent(jobId)}?${query.toString()}`
      );
    }, 350);
    return () => clearTimeout(timer);
  }, [
    jobId, data, activeCaptionClipIndex, layout, focusX, splitSwap,
    facecamMode, facecamScale, customLayout, facecamDetect.result,
    workspaceMode, manualStart, manualEnd,
  ]);

  function saveCaptionTemplate(name, style) {
    const result = saveCustomTemplate(localStorage, name, style);
    setCaptionTemplates(result.templates);
    return result;
  }

  function removeCaptionTemplate(id) {
    setCaptionTemplates(deleteCustomTemplate(localStorage, id));
  }

  function customLayoutProblem() {
    if (layout !== "gaming_custom") return "";
    if (customLayout && customLayout.gameplay && customLayout.facecam) return "";
    return "Atur posisi facecam dan gameplay dulu (tombol “Atur Posisi Facecam dan Gameplay” di Export Settings).";
  }

  // Dipakai editor: deteksi facecam untuk klip yang sedang aktif.
  async function autoDetectFacecamForEditor() {
    const clip = clips[activeCaptionClipIndex] || clips[0];
    if (!clip || !jobId) return { found: false, message: "Belum ada klip untuk dianalisis." };
    const response = await fetch(`${API}/api/detect-facecam`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: jobId, start: Number(clip.start), end: Number(clip.end) }),
    });
    const json = await response.json();
    if (!response.ok) throw new Error(json.detail || "Deteksi facecam gagal.");
    return json;
  }

  // Koreksi bahasa (atau ulang analisis) tanpa mengunduh ulang video.
  async function reanalyze() {
    if (!jobId || reanalyzing) return;
    const chosen = reanalyzeLanguage ?? ((data && data.settings && data.settings.language) || "auto");
    const ok = window.confirm(
      "Analisis ulang akan membuat ulang transkrip dan daftar klip, lalu menggantikan klip yang sekarang. Lanjutkan?"
    );
    if (!ok) return;

    setReanalyzing(true);
    setReanalyzeError("");
    try {
      const response = await fetch(`${API}/api/reanalyze/${encodeURIComponent(jobId)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: chosen }),
      });
      const json = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(extractErrorMessage(json, "Analisis ulang gagal."));
      try {
        localStorage.setItem(`menoclipper_analysis_${jobId}`, JSON.stringify(json));
      } catch {
        localStorage.removeItem(`menoclipper_analysis_${jobId}`); // halaman akan memuat dari backend
      }
      window.location.reload();
    } catch (err) {
      setReanalyzeError(err.message || "Analisis ulang gagal.");
      setReanalyzing(false);
    }
  }

  function buildLayoutParams() {
    if (layout === "gaming_custom") return serializeValue(customLayout);
    if (layout === "talking_head") return { focus_x: focusX / 100 };
    if (layout === "split_two") return { swap: splitSwap };
    if (layout === "gaming_split" || layout === "gaming_overlay") {
      if (facecamMode === "auto") {
        const params = {
          facecam_auto: true,
          facecam_scale: facecamScale,
          facecam_corner: "bottom_right", // dipakai hanya jika facecam tidak terdeteksi
        };
        const detected = facecamDetect.result;
        if (detected?.found && detected.region) params.facecam = detected.region;
        return params;
      }
      return { facecam_corner: facecamMode };
    }
    return {};
  }

  async function detectFacecam() {
    const clip = clips[activeCaptionClipIndex] || clips[0];
    if (!clip || !jobId) {
      setFacecamDetect({ loading: false, result: null, error: "Belum ada klip untuk dianalisis." });
      return;
    }
    setFacecamDetect({ loading: true, result: null, error: "" });
    try {
      const response = await fetch(`${API}/api/detect-facecam`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: jobId,
          start: Number(clip.start),
          end: Number(clip.end),
        }),
      });
      const json = await response.json();
      if (!response.ok) throw new Error(json.detail || "Deteksi facecam gagal.");
      setFacecamDetect({ loading: false, result: json, error: "" });
    } catch (err) {
      setFacecamDetect({ loading: false, result: null, error: err.message || "Deteksi facecam gagal." });
    }
  }

  function facecamStatusText() {
    const result = facecamDetect.result;
    if (!result) return "Belum dicek. Render tetap mendeteksi otomatis.";
    if (!result.found) {
      return "Facecam tidak terdeteksi. Render memakai perkiraan pojok kanan bawah; pilih lokasi manual jika perlu.";
    }
    const corner = (FACECAM_CORNERS.find((c) => c.id === result.corner) || {}).label || result.corner;
    return `Terdeteksi: ${corner} (kepercayaan ${Math.round(result.confidence * 100)}%). Kotak hijau = area yang dipakai.`;
  }

  useEffect(() => {
    let cancelled = false;

    async function loadAnalysis() {
      const id = new URLSearchParams(window.location.search).get("job_id");
      if (!id) {
        setError("Job ID tidak ditemukan. Kembali ke Main Page dan pilih proyek.");
        return;
      }

      setJobId(id);

      // Backend selalu menjadi sumber kebenaran agar hasil analisis terbaru (mis. setelah
      // "Hitung ulang") langsung tampil, bukan salinan lama di localStorage. Salinan lokal
      // hanya dipakai sebagai cadangan bila backend tidak bisa dihubungi.
      let analysis = null;
      let loadError = null;
      try {
        const response = await fetch(
          `${API}/api/analysis/${encodeURIComponent(id)}`,
          { cache: "no-store" }
        );
        const result = await response.json();
        if (!response.ok) {
          throw new Error(result.detail || "Data analisis tidak ditemukan.");
        }
        analysis = result;

        try {
          localStorage.setItem(
            `menoclipper_analysis_${id}`,
            JSON.stringify(analysis)
          );
        } catch {
          // Tidak masalah jika browser tidak mengizinkan penyimpanan lokal.
        }
      } catch (err) {
        loadError = err;
        try {
          const saved = localStorage.getItem(`menoclipper_analysis_${id}`);
          if (saved) analysis = JSON.parse(saved);
        } catch {
          // Salinan lokal tidak bisa dibaca; galat backend yang ditampilkan.
        }
      }

      if (!analysis) {
        if (!cancelled) {
          setError(
            (loadError && loadError.message) ||
            "Data analisis tidak ditemukan. Coba kembali ke Main Page."
          );
        }
        return;
      }

      if (cancelled) return;

      setData(analysis);
      setCaptions(
        Array.isArray(analysis.segments)
          ? analysis.segments.map((s) => ({
              start: Number(s.start || 0),
              end: Number(s.end || 0),
              text: s.text || "",
            }))
          : []
      );

      try {
        const projects = JSON.parse(
          localStorage.getItem("menoclipper_projects") || "[]"
        );
        const localProject = Array.isArray(projects)
          ? projects.find((p) => p.job_id === id)
          : null;

        if (localProject) {
          setProject(localProject);
        } else {
          const response = await fetch(`${API}/api/projects`, {
            cache: "no-store",
          });
          if (response.ok) {
            const result = await response.json();
            const backendProject = (result.projects || []).find(
              (p) => p.job_id === id
            );
            if (!cancelled && backendProject) {
              setProject({
                ...backendProject,
                preset: backendProject.preset || "Legacy project",
              });
            }
          }
        }
      } catch {
        // Data analisis tetap dapat dibuka walau metadata project gagal dimuat.
      }
    }

    loadAnalysis();
    return () => {
      cancelled = true;
    };
  }, []);

  function toggleSelect(clip) {
    setSelected((current) =>
      current.some((item) => item.id === clip.id)
        ? current.filter((item) => item.id !== clip.id)
        : [...current, clip]
    );
  }

  function updateCaption(index, field, value) {
    setCaptions((current) =>
      current.map((caption, i) =>
        i !== index
          ? caption
          : { ...caption, [field]: field === "text" ? value : Number(value) }
      )
    );
  }

  function addCaption() {
    setCaptions((current) => {
      const start = current.length
        ? Number(current[current.length - 1].end || 0)
        : 0;
      return [...current, { start, end: start + 2, text: "New caption" }];
    });
  }

  function deleteCaption(index) {
    setCaptions((current) => current.filter((_, i) => i !== index));
  }

  // Koreksi AI per batch; timestamp dan jumlah segmen tidak berubah.
  async function correctCaptionsWithAi() {
    if (captionAiBusy || !jobId || captions.length === 0) return;
    setCaptionAiBusy(true);
    setCaptionAiStatus("Menyiapkan koreksi…");
    let segments = captions;
    let offset = 0;
    let total = captions.length;
    let changed = 0;
    try {
      while (offset < total) {
        setCaptionAiStatus(`Memperbaiki subtitle… ${offset}/${total}`);
        const response = await fetch(
          `${API}/api/correct-captions/${encodeURIComponent(jobId)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ segments, offset }),
          }
        );
        const json = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(json.detail || "Gagal memperbaiki subtitle.");
        if (!Array.isArray(json.segments)) {
          throw new Error("Respons koreksi subtitle tidak valid.");
        }
        segments = json.segments;
        total = Number(json.total) || segments.length;
        changed += Number(json.changed) || 0;
        const next = Number(json.next_offset) || 0;
        if (next <= offset) break;
        offset = next;
        setCaptions(
          segments.map((segment) => ({
            start: Number(segment.start || 0),
            end: Number(segment.end || 0),
            text: segment.text || "",
          }))
        );
      }
      setData((current) => (current ? { ...current, segments } : current));
      setCaptionAiStatus(
        changed > 0
          ? `${changed} subtitle diperbaiki.`
          : "Tidak ada subtitle yang perlu diperbaiki."
      );
    } catch (err) {
      setCaptionAiStatus(err.message || "Gagal memperbaiki subtitle.");
    } finally {
      setCaptionAiBusy(false);
    }
  }

  function clipOutputName(clip) {
    const title = data?.title || project?.title || "Video";

    if (clip.id === "manual") {
      const range = `manual ${Math.round(Number(clip.start) || 0)}s-${Math.round(Number(clip.end) || 0)}s`;
      return `${range} - ${title}`;
    }

    const index = clips.findIndex((item) => item.id === clip.id);
    const number = String(index >= 0 ? index + 1 : 0).padStart(2, "0");
    return `${title} - ${number} ${clip.title || "Clip"}`;
  }

  function saveNote(json) {
    const badge =
      (json.badge_warning ? ` ⚠ ${json.badge_warning}` : "") +
      (json.caption_warning ? ` ⚠ ${json.caption_warning}` : "");
    if (json.saved_path) return ` Disimpan: ${json.saved_path}${badge}`;
    if (json.save_error) return ` (Salinan ke folder gagal: ${json.save_error})${badge}`;
    return badge;
  }

  // Render satu klip. Melempar error bila gagal; mengembalikan respons backend bila berhasil.
  async function renderOne(clip) {
    const problem = customLayoutProblem();
    if (problem) throw new Error(problem);

    const clipCaptions = useCaption
      ? captions
          .filter((caption) => {
            const start = Number(caption.start || 0);
            const end = Number(caption.end || 0);
            return end > clip.start && start < clip.end && caption.text.trim();
          })
          .map((caption) => ({
            start: Number(caption.start),
            end: Number(caption.end),
            text: caption.text,
          }))
      : [];

    const response = await fetch(`${API}/api/render`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_id: data.job_id,
        start: clip.start,
        end: clip.end,
        caption: useCaption,
        captions: clipCaptions,
        layout,
        layout_params: buildLayoutParams(),
        output_name: clipOutputName(clip),
        source_label: sourceLabel.trim(),
        source_icon: sourceIcon,
        caption_style: stylePayload(captionStyle),
      }),
    });

    const json = await response.json();
    if (!response.ok) throw new Error(json.detail || "Render gagal.");

    setRendered((current) => ({
      ...current,
      [clip.id]: `${API}${json.file}`,
    }));
    return json;
  }

  async function renderClip(clip) {
    if (!data || rendering !== null || batch.running) return;

    setRendering(clip.id);
    setError("");
    setNotice("");

    try {
      const json = await renderOne(clip);
      let planNote = "";
      if (Array.isArray(json.layout_plan)) {
        const blur = json.layout_plan.filter((p) => p.layout === "blur_landscape").length;
        const focus = json.layout_plan.length - blur;
        planNote = ` Layout otomatis: ${focus} segmen fokus wajah, ${blur} segmen landscape blur.`;
      }
      setNotice(`Klip "${clip.title || "Untitled"}" berhasil dirender.${planNote}${saveNote(json)}`);
    } catch (err) {
      setError(err.message || "Render gagal.");
    } finally {
      setRendering(null);
    }
  }

  // Render klip dari rentang manual (mode "Manual Clip").
  async function renderManualClip() {
    if (!data || rendering !== null || batch.running) return;

    setRendering("manual");
    setError("");
    setNotice("");
    setManualRenderError("");

    try {
      const json = await renderOne({
        id: "manual",
        start: manualStart,
        end: manualEnd,
        title: "Manual clip",
      });
      setManualReady(true);
      setNotice(
        `Klip manual ${formatTime(manualEnd - manualStart)} berhasil dirender.${saveNote(json)}`
      );
    } catch (err) {
      setManualRenderError(err.message || "Render gagal.");
    } finally {
      setRendering(null);
    }
  }

  async function renderSelected() {
    if (!data || rendering !== null || batch.running || selected.length === 0) return;

    const problem = customLayoutProblem();
    if (problem) {
      setError(problem);
      setCustomEditorOpen(true);
      return;
    }

    const queue = [...selected];
    const results = [];
    cancelRef.current = false;
    setError("");
    setNotice("");
    setBatch({ running: true, stopping: false, current: 0, total: queue.length, results: [] });

    for (let i = 0; i < queue.length; i += 1) {
      if (cancelRef.current) break;
      const clip = queue[i];
      setRendering(clip.id);
      setBatch({ running: true, stopping: cancelRef.current, current: i + 1, total: queue.length, results: [...results] });
      try {
        const json = await renderOne(clip);
        results.push({
          id: clip.id,
          title: clip.title || "Untitled",
          ok: true,
          saved_path: json.saved_path || "",
          save_error: json.save_error || "",
          badge_warning: json.badge_warning || "",
        });
      } catch (err) {
        results.push({
          id: clip.id,
          title: clip.title || "Untitled",
          ok: false,
          message: err.message || "Render gagal.",
        });
      }
    }

    setRendering(null);
    const done = results.filter((item) => item.ok).length;
    const failed = results.length - done;
    const skipped = queue.length - results.length;
    setBatch({ running: false, stopping: false, current: results.length, total: queue.length, results });
    setNotice(
      `Batch ${skipped > 0 ? "dihentikan" : "selesai"}: ${done} berhasil` +
        `${failed ? `, ${failed} gagal` : ""}${skipped > 0 ? `, ${skipped} dilewati` : ""}.`
    );
  }

  function stopBatch() {
    cancelRef.current = true;
    setBatch((current) => ({ ...current, stopping: true }));
  }

  const clips = Array.isArray(data?.clips) ? data.clips : [];

  // Klip yang sedang dipratinjau di panel OUTPUT (AI = klip terpilih, manual = rentang manual).
  const previewClip = workspaceMode === "manual"
    ? { id: "manual", start: manualStart, end: manualEnd, title: "Manual clip" }
    : (clips[activeCaptionClipIndex] || clips[0] || null);

  const activeCaptionId = activeTemplateId(captionStyle, captionTemplates);
  const activeCaptionLabel =
    (CAPTION_TEMPLATES.find((item) => item.id === activeCaptionId) || {}).label ||
    (captionTemplates.find((item) => item.id === activeCaptionId) || {}).name ||
    "Custom";

  async function copyClipText(value, label) {
    const text = String(value || "").trim();
    if (!text) {
      setNotice(`Belum ada ${label} untuk disalin.`);
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`${label} berhasil disalin.`);
    } catch {
      const field = document.createElement("textarea");
      field.value = text;
      field.style.position = "fixed";
      field.style.opacity = "0";
      document.body.appendChild(field);
      field.select();
      const copied = document.execCommand("copy");
      field.remove();
      setNotice(copied ? `${label} berhasil disalin.` : `Gagal menyalin ${label}.`);
    }
  }

  async function generateAiTitle(clip, clipIndex) {
    if (!String(clip.transcript || "").trim()) {
      setNotice("AI Title memerlukan transkrip. Klip ini belum memiliki transkrip.");
      return;
    }
    if (!jobId || aiTitleBusyIndex !== null) return;

    setAiTitleBusyIndex(clipIndex);
    setNotice("");
    try {
      const response = await fetch(`${API}/api/ai-title`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: jobId, clip_index: clipIndex }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.detail || "Gagal membuat AI Title.");
      }

      setData((previous) => {
        if (!previous || !Array.isArray(previous.clips)) return previous;
        return {
          ...previous,
          clips: previous.clips.map((item, index) =>
            index === clipIndex
              ? { ...item, viral_title: result.title, hashtags: result.hashtags }
              : item
          ),
        };
      });
      setNotice("AI Title dan hashtag berhasil dibuat.");
    } catch (error) {
      setNotice(error.message || "Gagal menghubungi TokenHarbor.");
    } finally {
      setAiTitleBusyIndex(null);
    }
  }

  function navigateToCaptureEditor(clipIndex) {
    setActiveCaptionClipIndex(clipIndex);
    document
      .getElementById(`caption-group-${clipIndex}`)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <main className="resultPage">
      <header className="resultTopbar">
        <div className="resultBrand">
          <span className="brandMark">M</span>
          <div>
            <strong>MenoClipper</strong>
            <small>ANALYZE RESULT</small>
          </div>
        </div>
        <button className="resultButton" onClick={() => (window.location.href = "/")}>
          ← Main Page
        </button>
      </header>

      {error && <div className="resultAlert">{error}</div>}
      {notice && !error && <div className="resultNotice">{notice}</div>}

      {data && (
        <>
          <section className="resultHeading">
            <div>
              <span className="resultEyebrow">PROJECT ANALYSIS</span>
              <h1>{data.title || project?.title || "Video Analysis"}</h1>
              <p>
                {formatTime(data.duration)} total duration
                <span className="resultDot">•</span>
                {clips.length} clips found
              </p>

              {describeLanguage(data) && (
                <p style={{ marginTop: 6 }}>
                  Bahasa: {describeLanguage(data)}
                  {languageLooksUncertain(data) && (
                    <span style={{ color: "#ffd666" }}>
                      {" "}— kurang yakin, periksa bahasanya di bawah.
                    </span>
                  )}
                </p>
              )}

              {data.clip_notice && (
                <div
                  role="status"
                  style={{
                    marginTop: 10,
                    padding: "10px 12px",
                    borderRadius: 10,
                    background: "rgba(255,193,7,0.12)",
                    border: "1px solid rgba(255,193,7,0.45)",
                    color: "#ffd666",
                    fontSize: 13,
                    maxWidth: 720,
                  }}
                >
                  {data.clip_notice}
                </div>
              )}

              <div className="languageBar">
                <div className="languageBarControls">
                  <label className="languageBarLabel" htmlFor="reanalyze-language">
                    Bahasa
                  </label>
                  <select
                    id="reanalyze-language"
                    className="languageBarSelect"
                    value={reanalyzeLanguage ?? ((data.settings && data.settings.language) || "auto")}
                    onChange={(event) => setReanalyzeLanguage(event.target.value)}
                    disabled={reanalyzing}
                  >
                    {LANGUAGE_OPTIONS.map((item) => (
                      <option key={item.value} value={item.value}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="resultButton languageBarAction"
                    onClick={reanalyze}
                    disabled={reanalyzing}
                  >
                    {reanalyzing ? "Menganalisis ulang..." : "Analisis Ulang"}
                  </button>
                </div>
                <small className="languageBarHint">
                  Bahasa salah? Pilih yang benar lalu analisis ulang (tanpa unduh ulang).
                </small>
              </div>

              {reanalyzeError && <div className="errorMessage">{reanalyzeError}</div>}
            </div>
            <div className="jobTag">JOB {jobId}</div>
          </section>

          <section className="workspaceBar">
            <div className="workspaceSwitch" role="tablist" aria-label="Mode kerja">
              <button
                type="button"
                role="tab"
                aria-selected={workspaceMode === "ai"}
                className={`workspaceSwitchItem ${workspaceMode === "ai" ? "isActive" : ""}`}
                onClick={() => setWorkspaceMode("ai")}
              >
                <strong>AI Clips</strong>
                <small>{clips.length} klip dari hasil analisis</small>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={workspaceMode === "manual"}
                className={`workspaceSwitchItem ${workspaceMode === "manual" ? "isActive" : ""}`}
                onClick={() => setWorkspaceMode("manual")}
              >
                <strong>Manual Clip</strong>
                <small>Potong sendiri dari transkrip</small>
              </button>
            </div>

            <button
              type="button"
              className="captionTrigger"
              aria-haspopup="dialog"
              onClick={() => setCaptionPanelOpen(true)}
            >
              <span className="captionTriggerIcon" aria-hidden="true">🎨</span>
              <span>
                <strong>Caption</strong>
                <small>{activeCaptionLabel}</small>
              </span>
              <span className="captionTriggerArrow" aria-hidden="true">→</span>
            </button>
          </section>

          {captionPanelOpen && (
            <div
              className="previewOverlay"
              role="presentation"
              onMouseDown={(event) => {
                if (event.target === event.currentTarget) setCaptionPanelOpen(false);
              }}
            >
              <div
                ref={captionDialogRef}
                className="previewCard captionDialog"
                role="dialog"
                aria-modal="true"
                aria-label="Pengaturan caption"
              >
                <div className="previewHeader">
                  <div>
                    <strong>Pengaturan Caption</strong>
                    <small className="dialogSubtitle">Gaya, posisi, dan animasi subtitle</small>
                  </div>
                  <button
                    type="button"
                    className="dialogClose"
                    aria-label="Tutup pengaturan caption"
                    onClick={() => setCaptionPanelOpen(false)}
                  >
                    ✕
                  </button>
                </div>
                <CaptionStylePanel
                  style={captionStyle}
                  onChange={setCaptionStyle}
                  customTemplates={captionTemplates}
                  onSaveTemplate={saveCaptionTemplate}
                  onDeleteTemplate={removeCaptionTemplate}
                  fonts={captionFonts}
                  api={API}
                />
              </div>
            </div>
          )}

          <section className={`resultWorkspace ${workspaceMode === "manual" ? "isManual" : ""}`}>
            {workspaceMode === "manual" ? (
              <div className="resultPanel manualPanel">
                <div className="resultPanelHeader">
                  <div>
                    <span className="resultEyebrow">01 / MANUAL</span>
                    <h2>Potong Klip Sendiri</h2>
                  </div>
                  <span className="resultCount">
                    {formatTime(manualEnd - manualStart)}
                  </span>
                </div>

                <ManualClipPanel
                  api={API}
                  jobId={jobId}
                  duration={Number(data.duration) || 0}
                  segments={Array.isArray(data.segments) ? data.segments : []}
                  start={manualStart}
                  end={manualEnd}
                  onChange={({ start, end }) => {
                    setManualStart(start);
                    setManualEnd(end);
                  }}
                  onRender={renderManualClip}
                  rendering={rendering === "manual"}
                  resultUrl={rendered.manual || ""}
                  renderError={manualRenderError}
                />
              </div>
            ) : (
              <>
            <div className="resultPanel clipPanel">
              <div className="resultPanelHeader">
                <div>
                  <span className="resultEyebrow">01 / SELECT</span>
                  <h2>AI Clip Selection</h2>
                </div>
                <span className="resultCount">{selected.length} selected</span>
              </div>

              <div className="clipList">
                {clips.map((clip, clipIndex) => {
                  const isSelected = selected.some((item) => item.id === clip.id);
                  const output = rendered[clip.id];

                  return (
                    <article id={`result-clip-${clipIndex}`} key={clip.id} className={`resultClip ${isSelected ? "isSelected" : ""} ${activeCaptionClipIndex === clipIndex ? "isActive" : ""}`}>
                      <button
                        type="button"
                        className="resultClipNumber"
                        aria-label={`Buka klip ${clipIndex + 1} di Capture Editor`}
                        title="Buka klip ini di Capture Editor"
                        onClick={() => navigateToCaptureEditor(clipIndex)}
                      >
                        {String(clipIndex + 1).padStart(2, "0")}
                      </button>
                      <div className="resultClipThumbnail">
                        <img
                          src={`${API}/api/clip-thumbnail/${encodeURIComponent(jobId)}?time=${encodeURIComponent(Number(clip.start) || 0)}`}
                          alt={`Thumbnail ${clip.title || "klip"}`}
                          loading="lazy"
                          onError={(event) => {
                            event.currentTarget.style.display = "none";
                            event.currentTarget.parentElement?.classList.add("thumbnailFailed");
                          }}
                        />
                        <span className="resultClipThumbnailTime">{formatTime(clip.start)}</span>
                        <div className="resultClipThumbnailFallback">CLIP PREVIEW</div>
                      </div>

                      <div className="resultClipTop">
                        <div>
                          <span className="resultClipType">
                            {clip.type === "visual" ? "VISUAL HIGHLIGHT" : "SPEECH HIGHLIGHT"}
                          </span>
                          <h3>{clip.title || "Untitled clip"}</h3>
                        </div>
                        <div className="resultScore">
                          <strong>{clip.score ?? "—"}</strong>
                          <small>SCORE</small>
                        </div>
                      </div>

                      <div className="viralHookCard">
                        <div className="viralHookHeading">
                          <span className="resultClipType">VIRAL HOOK / JUDUL</span>
                          <div className="viralHookButtons">
                            <button
                              type="button"
                              className="viralCopyButton"
                              disabled={aiTitleBusyIndex !== null || !String(clip.transcript || "").trim()}
                              title={!String(clip.transcript || "").trim()
                                ? "AI Title memerlukan transkrip"
                                : "Buat judul dan hashtag dengan TokenHarbor"}
                              onClick={() => generateAiTitle(clip, clipIndex)}
                            >
                              {aiTitleBusyIndex === clipIndex ? "Generating…" : "AI Title"}
                            </button>
                            <button
                              type="button"
                              className="viralCopyButton"
                              onClick={() => copyClipText(
                                `${clip.viral_title || clip.hook_title || clip.title || ""}
${hashtagsForClip(clip)}`,
                                "judul dan hashtag"
                              )}
                            >
                              Copy
                            </button>
                          </div>
                        </div>
                        <p className="viralHookTitle">
                          {clip.viral_title || clip.hook_title || clip.title || "Momen Menarik"}
                        </p>
                        <div className="viralHashtagHeading">
                          <span className="resultClipType">HASHTAG</span>
                        </div>
                        <p className="viralHashtags">{hashtagsForClip(clip)}</p>
                      </div>

                      <div className="resultClipMeta">
                        <span>{formatTime(clip.start)}</span> → <span>{formatTime(clip.end)}</span>
                        {clip.type === "visual" && clip.motion_score != null && (
                          <span>Motion {clip.motion_score}</span>
                        )}
                      </div>

                      {clip.transcript && <p className="resultTranscript">{clip.transcript}</p>}

                      {output && (
                        <button
                          type="button"
                          className="manualPreviewButton"
                          onClick={() => setPreviewUrl(output)}
                        >
                          ▶ Preview hasil render
                        </button>
                      )}

                      <div className="resultClipActions">
                        <button
                          className={isSelected ? "resultButton selectedAction" : "resultButton"}
                          onClick={() => toggleSelect(clip)}
                        >
                          {isSelected ? "✓ Selected" : "Select"}
                        </button>
                        <button
                          className="resultButton resultPrimary"
                          onClick={() => renderClip(clip)}
                          disabled={rendering !== null}
                        >
                          {rendering === clip.id ? "Rendering…" : output ? "Render Again" : "Render"}
                        </button>
                      </div>
                    </article>
                  );
                })}
                {clips.length === 0 && <p className="resultEmpty">Tidak ada klip di hasil analisis ini.</p>}
              </div>

              {batch.total > 0 && (
                <div style={{ padding: "10px 13px", fontSize: 11 }}>
                  <div style={{ height: 6, background: "#343a47", borderRadius: 3, overflow: "hidden" }}>
                    <div
                      style={{
                        width: `${(batch.results.length / batch.total) * 100}%`,
                        height: "100%",
                        background: "#7c9cff",
                      }}
                    />
                  </div>
                  <ul style={{ listStyle: "none", margin: "10px 0 0", padding: 0, display: "grid", gap: 4 }}>
                    {batch.results.map((item) => (
                      <li key={item.id} style={{ color: item.ok ? "#7bd88f" : "#ff8a8a", wordBreak: "break-word" }}>
                        {item.ok
                          ? `✓ ${item.title}${item.saved_path ? ` → ${item.saved_path}` : ""}${item.save_error ? ` (salinan gagal: ${item.save_error})` : ""}${item.badge_warning ? ` ⚠ ${item.badge_warning}` : ""}`
                          : `✗ ${item.title} — ${item.message}`}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {clips.length > 0 && (
                <div className="resultBatch">
                  <span>
                    {batch.running
                      ? `Rendering ${batch.current}/${batch.total}…`
                      : `${selected.length} klip dipilih`}
                  </span>
                  <div style={{ display: "flex", gap: 8 }}>
                    <button
                      className="resultButton"
                      onClick={() => setSelected([...clips])}
                      disabled={batch.running || rendering !== null}
                    >
                      Select All
                    </button>
                    <button
                      className="resultButton"
                      onClick={() => setSelected([])}
                      disabled={batch.running || selected.length === 0}
                    >
                      Clear
                    </button>
                    {batch.running ? (
                      <button className="resultButton" onClick={stopBatch} disabled={batch.stopping}>
                        {batch.stopping ? "Berhenti setelah klip ini…" : "Stop"}
                      </button>
                    ) : (
                      <button
                        className="resultButton resultPrimary"
                        onClick={renderSelected}
                        disabled={rendering !== null || selected.length === 0}
                      >
                        {`Batch Render (${selected.length})`}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="resultPanel captionPanel">
              <div className="resultPanelHeader">
                <div>
                  <span className="resultEyebrow">02 / EDIT</span>
                  <h2>Caption Editor</h2>
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    className="resultButton"
                    onClick={correctCaptionsWithAi}
                    disabled={captionAiBusy || captions.length === 0}
                  >
                    {captionAiBusy ? "Memperbaiki…" : "Perbaiki subtitle (AI)"}
                  </button>
                  <button className="resultButton" onClick={addCaption}>
                    + Add caption
                  </button>
                </div>
              </div>

              <div className="captionEditorToolbar">
                <label className="captionSearchBox">
                  <span aria-hidden="true">⌕</span>
                  <input
                    type="search"
                    value={captionSearch}
                    onChange={(event) => setCaptionSearch(event.target.value)}
                    placeholder="Search subtitles..."
                    aria-label="Search subtitles"
                  />
                  {captionSearch && (
                    <button
                      type="button"
                      onClick={() => setCaptionSearch("")}
                      aria-label="Clear search"
                    >
                      ×
                    </button>
                  )}
                </label>
                <span className="captionEditorCount">
                  {captions.length} subtitles
                </span>
              </div>

              {captionAiStatus && (
                <p role="status" style={{ margin: "8px 0 0", fontSize: 12, color: "#9aa3b5" }}>
                  {captionAiStatus}
                </p>
              )}

              <div className="captionEditorWorkspace">
                <nav className="captionClipNav" aria-label="Video clips">
                  <div className="captionNavHeading">ANALYZED CLIPS</div>
                  {clips.map((clip, clipIndex) => {
                    const clipCaptionCount = captions.filter(
                      (caption) =>
                        Number(caption.end) > Number(clip.start) &&
                        Number(caption.start) < Number(clip.end) &&
                        (!captionSearch.trim() ||
                          String(caption.text || "").toLowerCase()
                            .includes(captionSearch.trim().toLowerCase()))
                    ).length;

                    return (
                      <button
                        type="button"
                        key={clip.id || clipIndex}
                        className={`captionClipNavItem ${
                          activeCaptionClipIndex === clipIndex ? "isActive" : ""
                        }`}
                        onClick={() => {
                          setActiveCaptionClipIndex(clipIndex);
                          document
                            .getElementById(`caption-group-${clipIndex}`)
                            ?.scrollIntoView({ behavior: "smooth", block: "start" });
                          document
                            .getElementById(`result-clip-${clipIndex}`)
                            ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                        }}
                      >
                        <span className="captionClipNavNumber">
                          {String(clipIndex + 1).padStart(2, "0")}
                        </span>
                        <span className="captionClipNavText">
                          <strong>{clip.title || `Video ${clipIndex + 1}`}</strong>
                          <small>
                            {formatTime(clip.start)} – {formatTime(clip.end)}
                          </small>
                        </span>
                        <span className="captionClipNavCount">{clipCaptionCount}</span>
                      </button>
                    );
                  })}
                  {clips.length === 0 && (
                    <p className="captionNavEmpty">Belum ada klip analisis.</p>
                  )}
                </nav>

                <div className="captionTranscriptPane">
                  {clips.length > 0 ? (
                    clips.map((clip, clipIndex) => {
                      const clipCaptions = captions
                        .map((caption, index) => ({ caption, index }))
                        .filter(({ caption }) =>
                          Number(caption.end) > Number(clip.start) &&
                          Number(caption.start) < Number(clip.end) &&
                          (!captionSearch.trim() ||
                            String(caption.text || "").toLowerCase()
                              .includes(captionSearch.trim().toLowerCase()))
                        );

                      return (
                        <section
                          className="captionTranscriptGroup"
                          id={`caption-group-${clipIndex}`}
                          key={clip.id || clipIndex}
                        >
                          <div className="captionTranscriptGroupHeader">
                            <div>
                              <span>VIDEO {String(clipIndex + 1).padStart(2, "0")}</span>
                              <strong>{clip.title || `Video ${clipIndex + 1}`}</strong>
                            </div>
                            <small>
                              {formatTime(clip.start)} – {formatTime(clip.end)}
                            </small>
                          </div>

                          {clipCaptions.length > 0 ? (
                            clipCaptions.map(({ caption, index }) => (
                              <div className="captionTranscriptRow" key={index}>
                                <div className="captionTranscriptTiming">
                                  <label>
                                    <span>IN</span>
                                    <input
                                      key={`start-${index}-${caption.start}`}
                                      type="text"
                                      inputMode="numeric"
                                      aria-label={`Caption ${index + 1} start time`}
                                      defaultValue={formatTimestamp(caption.start)}
                                      onBlur={(event) => {
                                        const parsed = parseTimestamp(event.currentTarget.value);
                                        if (Number.isFinite(parsed)) {
                                          updateCaption(index, "start", parsed);
                                        } else {
                                          event.currentTarget.value = formatTimestamp(caption.start);
                                        }
                                      }}
                                    />
                                  </label>
                                  <span className="captionTimingArrow">→</span>
                                  <label>
                                    <span>OUT</span>
                                    <input
                                      key={`end-${index}-${caption.end}`}
                                      type="text"
                                      inputMode="numeric"
                                      aria-label={`Caption ${index + 1} end time`}
                                      defaultValue={formatTimestamp(caption.end)}
                                      onBlur={(event) => {
                                        const parsed = parseTimestamp(event.currentTarget.value);
                                        if (Number.isFinite(parsed)) {
                                          updateCaption(index, "end", parsed);
                                        } else {
                                          event.currentTarget.value = formatTimestamp(caption.end);
                                        }
                                      }}
                                    />
                                  </label>
                                </div>

                                <textarea
                                  className="captionTranscriptText"
                                  aria-label={`Edit caption ${index + 1}`}
                                  value={caption.text}
                                  onChange={(event) =>
                                    updateCaption(index, "text", event.target.value)
                                  }
                                  rows={2}
                                  placeholder="Tulis subtitle..."
                                />

                                <button
                                  type="button"
                                  className="captionDeleteButton"
                                  onClick={() => deleteCaption(index)}
                                  aria-label={`Delete caption ${index + 1}`}
                                  title="Delete caption"
                                >
                                  ×
                                </button>
                              </div>
                            ))
                          ) : (
                            <p className="captionGroupEmpty">
                              {captionSearch
                                ? "Tidak ada subtitle yang cocok dengan pencarian."
                                : "Belum ada subtitle di rentang klip ini."}
                            </p>
                          )}
                        </section>
                      );
                    })
                  ) : (
                    <section className="captionTranscriptGroup">
                      <div className="captionTranscriptGroupHeader">
                        <div>
                          <span>TRANSCRIPT</span>
                          <strong>Manual captions</strong>
                        </div>
                      </div>
                      {captions
                        .map((caption, index) => ({ caption, index }))
                        .filter(({ caption }) =>
                          !captionSearch.trim() ||
                          String(caption.text || "").toLowerCase()
                            .includes(captionSearch.trim().toLowerCase())
                        )
                        .map(({ caption, index }) => (
                          <div className="captionTranscriptRow" key={index}>
                            <div className="captionTranscriptTiming">
                              <label>
                                <span>IN</span>
                                <input
                                  key={`manual-start-${index}-${caption.start}`}
                                  type="text"
                                  defaultValue={formatTimestamp(caption.start)}
                                  onBlur={(event) => {
                                    const parsed = parseTimestamp(event.currentTarget.value);
                                    if (Number.isFinite(parsed)) updateCaption(index, "start", parsed);
                                    else event.currentTarget.value = formatTimestamp(caption.start);
                                  }}
                                />
                              </label>
                              <span className="captionTimingArrow">→</span>
                              <label>
                                <span>OUT</span>
                                <input
                                  key={`manual-end-${index}-${caption.end}`}
                                  type="text"
                                  defaultValue={formatTimestamp(caption.end)}
                                  onBlur={(event) => {
                                    const parsed = parseTimestamp(event.currentTarget.value);
                                    if (Number.isFinite(parsed)) updateCaption(index, "end", parsed);
                                    else event.currentTarget.value = formatTimestamp(caption.end);
                                  }}
                                />
                              </label>
                            </div>
                            <textarea
                              className="captionTranscriptText"
                              value={caption.text}
                              onChange={(event) => updateCaption(index, "text", event.target.value)}
                              rows={2}
                              placeholder="Tulis subtitle..."
                            />
                            <button
                              type="button"
                              className="captionDeleteButton"
                              onClick={() => deleteCaption(index)}
                              aria-label={`Delete caption ${index + 1}`}
                            >
                              ×
                            </button>
                          </div>
                        ))}
                      {captions.length === 0 && (
                        <p className="captionGroupEmpty">
                          Belum ada subtitle. Klik “Add caption” untuk membuat subtitle manual.
                        </p>
                      )}
                    </section>
                  )}
                </div>
              </div>
              <div className="captionEditorFooter">
                Timing ditampilkan sebagai HH:MM:SS. Perubahan berlaku pada render berikutnya.
              </div>
            </div>
              </>
            )}

            <aside className="resultPanel outputPanel">
              <span className="resultEyebrow">03 / OUTPUT</span>
              <h2>Export Settings</h2>

              <div className="outputPreview">
                <div
                  className="outputPhone"
                  style={{
                    position: "relative",
                    overflow: "hidden",
                    boxSizing: "border-box",
                  }}
                >
                  {layoutPreviewSrc && (
                    <img
                      className="outputPhoneFrame"
                      src={layoutPreviewSrc}
                      alt=""
                      onLoad={(event) => {
                        event.currentTarget.style.opacity = "1";
                      }}
                      onError={(event) => {
                        event.currentTarget.style.opacity = "0";
                      }}
                    />
                  )}
                  {sourceLabel.trim() && (
                    <div
                      title="Preview badge source video"
                      style={{
                        position: "absolute",
                        top: "2.08%",
                        left: "50%",
                        transform: "translateX(-50%)",
                        width: "max-content",
                        maxWidth: "77.8%",
                        boxSizing: "border-box",
                        display: "flex",
                        alignItems: "center",
                        gap: 1,
                        padding: "1px 2px",
                        borderRadius: 999,
                        background: "rgba(0,0,0,0.47)",
                        color: "#fff",
                        fontFamily: "Arial, sans-serif",
                        fontSize: 2,
                        fontWeight: 700,
                        lineHeight: 1.15,
                        whiteSpace: "nowrap",
                        overflow: "hidden",
                      }}
                    >
                      {sourceIcon && (
                        <span
                          style={{
                            width: 5,
                            height: 3.5,
                            borderRadius: 1,
                            background: "#f00",
                            display: "inline-flex",
                            alignItems: "center",
                            justifyContent: "center",
                            flex: "none",
                          }}
                        >
                          <span
                            style={{
                              width: 0,
                              height: 0,
                              borderTop: "1px solid transparent",
                              borderBottom: "1px solid transparent",
                              borderLeft: "1.5px solid white",
                              marginLeft: 0.3,
                            }}
                          />
                        </span>
                      )}
                      <span
                        className="sourceBadgeLabel"
                        style={{
                          minWidth: 0,
                          fontSize: 5,
                          letterSpacing: 0,
                          lineHeight: 1.15,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                        }}
                      >
                        {sourceLabel.trim()}
                      </span>
                    </div>
                  )}

                  {useCaption && (() => {
                    if (!previewClip) return null;

                    const previewCaption = captions.find((caption) => {
                      const start = Number(caption.start || 0);
                      const end = Number(caption.end || 0);
                      return (
                        end > Number(previewClip.start) &&
                        start < Number(previewClip.end) &&
                        String(caption.text || "").trim()
                      );
                    });

                    if (!previewCaption) return null;

                    const captionTop =
                      layout === "split_two"
                        ? "50%"
                        : layout === "gaming_overlay"
                          ? "61.46%"
                          : layout === "gaming_split"
                            ? "65.3%"
                            : "73.96%";

                    return (
                      <div
                        title="Preview caption dari klip terpilih"
                        style={{
                          position: "absolute",
                          top:
                            captionStyle.position === "auto"
                              ? `${parseFloat(captionTop) + (captionStyle.offset_y / 1920) * 100}%`
                              : `${(positionY(captionStyle) / 1920) * 100}%`,
                          left: "5%",
                          width: "90%",
                          transform: "translateY(-50%)",
                          boxSizing: "border-box",
                          color: captionStyle.color,
                          fontFamily: `"${captionStyle.font}", Arial, sans-serif`,
                          fontSize: 6.4 * (captionStyle.size / 64),
                          fontWeight: captionStyle.bold ? 700 : 400,
                          fontStyle: captionStyle.italic ? "italic" : "normal",
                          textTransform:
                            captionStyle.case === "upper"
                              ? "uppercase"
                              : captionStyle.case === "lower"
                                ? "lowercase"
                                : "none",
                          lineHeight: 1.15,
                          textAlign: "center",
                          whiteSpace: "pre-wrap",
                          overflowWrap: "anywhere",
                          textShadow:
                            "-0.5px -0.5px 0 #000, 0.5px -0.5px 0 #000, -0.5px 0.5px 0 #000, 0.5px 0.5px 0 #000, 0 1px 1px #000",
                          pointerEvents: "none",
                        }}
                      >
                        {String(previewCaption.text).trim()}
                      </div>
                    );
                  })()}
                </div>
              </div>

              <div className="outputSetting">
                <div>
                  <strong>Layout</strong>
                  <small>
                    {(LAYOUTS.find((item) => item.id === layout) || LAYOUTS[0]).hint}
                  </small>
                </div>
                <select
                  value={layout}
                  onChange={(event) => setLayout(event.target.value)}
                  className="outputSelect"
                >
                  {LAYOUTS.map((item) => (
                    <option key={item.id} value={item.id}>{item.label}</option>
                  ))}
                </select>
              </div>

              {layout === "talking_head" && (
                <div className="outputSetting">
                  <div>
                    <strong>Posisi fokus</strong>
                    <small>{focusX}% dari kiri</small>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={focusX}
                    onChange={(event) => setFocusX(Number(event.target.value))}
                  />
                </div>
              )}

              {layout === "split_two" && (
                <div className="outputSetting">
                  <div>
                    <strong>Urutan</strong>
                    <small>Siapa yang tampil di atas</small>
                  </div>
                  <select
                    value={splitSwap ? "right" : "left"}
                    onChange={(event) => setSplitSwap(event.target.value === "right")}
                    className="outputSelect"
                  >
                    <option value="left">Orang kiri di atas</option>
                    <option value="right">Orang kanan di atas</option>
                  </select>
                </div>
              )}

              {(layout === "gaming_split" || layout === "gaming_overlay") && (
                <>
                  <div className="outputSetting">
                    <div>
                      <strong>Lokasi facecam</strong>
                      <small>
                        {facecamMode === "auto"
                          ? "Dideteksi otomatis dari video"
                          : "Dipilih manual (perkiraan)"}
                      </small>
                    </div>
                    <select
                      value={facecamMode}
                      onChange={(event) => setFacecamMode(event.target.value)}
                      className="outputSelect"
                    >
                      <option value="auto">Auto-detect (disarankan)</option>
                      {FACECAM_CORNERS.map((item) => (
                        <option key={item.id} value={item.id}>{`Manual — ${item.label}`}</option>
                      ))}
                    </select>
                  </div>

                  {facecamMode === "auto" && (
                    <>
                      <div className="outputSetting">
                        <div>
                          <strong>Ukuran facecam</strong>
                          <small>Perbesar jika kepala terpotong</small>
                        </div>
                        <select
                          value={facecamScale}
                          onChange={(event) => setFacecamScale(Number(event.target.value))}
                          className="outputSelect"
                        >
                          <option value={0.85}>Kecil</option>
                          <option value={1}>Normal</option>
                          <option value={1.2}>Besar</option>
                          <option value={1.45}>Sangat besar</option>
                        </select>
                      </div>

                      <div className="outputSetting">
                        <div>
                          <strong>Cek deteksi</strong>
                          <small>{facecamStatusText()}</small>
                        </div>
                        <button
                          type="button"
                          className="resultButton"
                          onClick={detectFacecam}
                          disabled={facecamDetect.loading}
                        >
                          {facecamDetect.loading ? "Mendeteksi..." : "Deteksi Facecam"}
                        </button>
                      </div>

                      {facecamDetect.result?.preview && (
                        <img
                          src={facecamDetect.result.preview}
                          alt="Pratinjau deteksi facecam"
                          style={{ width: "100%", borderRadius: 8, marginBottom: 12 }}
                        />
                      )}

                      {facecamDetect.error && (
                        <div className="errorMessage">{facecamDetect.error}</div>
                      )}
                    </>
                  )}
                </>
              )}

              {layout === "gaming_custom" && (
                <div className="outputSetting" style={{ flexDirection: "column", alignItems: "stretch" }}>
                  <div>
                    <strong>Posisi Facecam & Gameplay</strong>
                    <small>
                      {customLayout
                        ? `Rasio ${customLayout.ratio}${customLayout.swap ? " (facecam di atas)" : ""}. Bentuk area terkunci mengikuti rasio.`
                        : "Belum diatur. Buka editor untuk menentukan area gameplay dan facecam."}
                    </small>
                  </div>
                  {customLayout && customLayout.gameplay && customLayout.facecam && (
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: 12 }}>
                      <div>
                        <strong style={{ color: "#5ec26a" }}>● Gameplay</strong>
                        <div>Ukuran: {describeRect(customLayout.gameplay).size}</div>
                        <div>Posisi: {describeRect(customLayout.gameplay).position}</div>
                      </div>
                      <div>
                        <strong style={{ color: "#e0559f" }}>● Facecam</strong>
                        <div>Ukuran: {describeRect(customLayout.facecam).size}</div>
                        <div>Posisi: {describeRect(customLayout.facecam).position}</div>
                      </div>
                    </div>
                  )}
                  <button
                    type="button"
                    className="resultButton"
                    onClick={() => setCustomEditorOpen(true)}
                  >
                    Atur Posisi Facecam dan Gameplay
                  </button>
                </div>
              )}

              <div className="outputSetting" style={{ flexDirection: "column", alignItems: "stretch" }}>
                <div>
                  <strong>Source video</strong>
                  <small>
                    Tampil di tengah atas (area aman TikTok/Reels/Shorts). Kosongkan untuk tanpa badge.
                  </small>
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  <input
                    type="text"
                    value={sourceLabel}
                    maxLength={60}
                    onChange={(event) => {
                      setSourceLabel(event.target.value);
                      setSourceCustom(true);
                    }}
                    placeholder="Nama channel / sumber video"
                    style={{ flex: 1, minWidth: 0 }}
                  />
                  <button
                    type="button"
                    className="resultButton"
                    title="Hapus teks source"
                    onClick={() => {
                      setSourceLabel("");
                      setSourceCustom(true);
                    }}
                    disabled={!sourceLabel}
                  >
                    ✕
                  </button>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between" }}>
                  <small>
                    {data?.channel
                      ? sourceCustom
                        ? `Teks custom (channel asli: ${data.channel})`
                        : "Diisi otomatis dari nama channel"
                      : "Nama channel tidak tersedia — ketik manual"}
                  </small>
                  <button
                    type="button"
                    className="resultButton"
                    onClick={() => {
                      setSourceLabel(data.channel);
                      setSourceCustom(false);
                    }}
                    disabled={!data?.channel || (!sourceCustom && sourceLabel === data.channel)}
                  >
                    Isi otomatis
                  </button>
                </div>
              </div>

              <div className="outputSetting">
                <div>
                  <strong>Ikon YouTube</strong>
                  <small>{sourceIcon ? "Ikon tampil di kiri teks" : "Hanya teks"}</small>
                </div>
                <button
                  className={`resultToggle ${sourceIcon ? "toggleOn" : ""}`}
                  onClick={() => setSourceIcon((current) => !current)}
                  aria-pressed={sourceIcon}
                >
                  <span />
                  {sourceIcon ? "ON" : "OFF"}
                </button>
              </div>

              <div className="outputSetting">
                <div>
                  <strong>Captions</strong>
                  <small>{useCaption ? "Caption akan ikut dirender" : "Video tanpa caption"}</small>
                </div>
                <button
                  className={`resultToggle ${useCaption ? "toggleOn" : ""}`}
                  onClick={() => setUseCaption((current) => !current)}
                  aria-pressed={useCaption}
                >
                  <span />
                  {useCaption ? "ON" : "OFF"}
                </button>
              </div>

              <div className="outputSetting">
                <div>
                  <strong>Simpan ke folder</strong>
                  <small>
                    {outputSettings.output_dir
                      ? outputSettings.save_copy
                        ? "Salinan otomatis disimpan setelah render"
                        : "Folder diatur, simpan otomatis mati"
                      : "Belum diatur — hasil hanya tampil di browser"}
                  </small>
                </div>
                <button
                  className={`resultToggle ${outputSettings.save_copy ? "toggleOn" : ""}`}
                  onClick={toggleSaveCopy}
                  disabled={outputBusy}
                  aria-pressed={outputSettings.save_copy}
                >
                  <span />
                  {outputSettings.save_copy ? "ON" : "OFF"}
                </button>
              </div>

              <div style={{ display: "grid", gap: 8, marginBottom: 14 }}>
                <input
                  value={outputDirInput}
                  onChange={(event) => setOutputDirInput(event.target.value)}
                  placeholder={outputSettings.suggested_dir || "/Users/nama/Movies/MenoClipper"}
                  spellCheck={false}
                  style={{ width: "100%" }}
                />
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button className="resultButton" onClick={pickOutputFolder} disabled={outputBusy}>
                    Pilih Folder…
                  </button>
                  <button
                    className="resultButton"
                    onClick={saveOutputDir}
                    disabled={outputBusy || outputDirInput.trim() === (outputSettings.output_dir || "")}
                  >
                    Simpan Path
                  </button>
                  <button
                    className="resultButton"
                    onClick={openOutputFolder}
                    disabled={outputBusy || !outputSettings.output_dir}
                  >
                    Buka Folder
                  </button>
                </div>
                {outputMessage.text && (
                  <small style={{ color: outputMessage.ok ? "#7bd88f" : "#ff8a8a" }}>
                    {outputMessage.text}
                  </small>
                )}
              </div>

              <div className="outputInfo">
                <span>Format</span><strong>MP4 · H.264</strong>
                <span>Aspect ratio</span><strong>9:16 Vertical</strong>
                <span>Resolution</span><strong>1080 × 1920</strong>
              </div>

              <p className="outputFootnote">
                Render 9:16 dijalankan melalui backend sesuai layout yang dipilih. Multi-Kamera
                menentukan layout per shot; layout Gaming dapat mendeteksi facecam otomatis.
              </p>

              {rendering !== null && (
                <div className="renderStatus">Sedang merender klip…</div>
              )}
            </aside>
          </section>
        </>
      )}

      <PreviewDialog url={previewUrl} onClose={() => setPreviewUrl("")} />

      <GamingCustomEditor
        open={customEditorOpen && layout === "gaming_custom"}
        onClose={() => setCustomEditorOpen(false)}
        api={API}
        jobId={jobId}
        duration={Number(data?.duration) || 0}
        startTime={Number((clips[activeCaptionClipIndex] || clips[0] || {}).start) || 0}
        value={customLayout}
        onChange={setCustomLayout}
        onAutoDetectFacecam={autoDetectFacecamForEditor}
      />
    </main>
  );
}
