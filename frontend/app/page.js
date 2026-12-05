"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import LocalUploadPanel from "./LocalUploadPanel";
import FootballStartPanel from "./FootballStartPanel";
import useModal from "./useModal";
import {
  GEMINI_KEY_URL,
  PROVIDER_PRESETS,
  applyPreset,
  detectPreset,
  keyLooksWrong,
  modelOptions,
  pipelineNote,
} from "./aiProviders";
import {
  CLIP_COUNTS,
  DEFAULT_UPLOAD_CONFIG,
  DURATIONS,
  LANGUAGE_OPTIONS,
  MAX_CLIP_SECONDS,
  MIN_CLIP_SECONDS,
  buildAnalyzeSettings,
  extractErrorMessage,
  presetLayout,
  uploadWithProgress,
  validateVideoFile,
} from "./analyzeOptions";

const API = String.fromCharCode(
  104,116,116,112,58,47,47,49,50,55,46,48,46,48,46,49,58,56,48,48,48
);

const PRESETS = [
  {
    id: "podcast",
    name: "Podcast / Interview",
    description: "Best for talking-head and podcast videos",
  },
  {
    id: "talking-head",
    name: "Talking Head",
    description: "Single speaker with smart framing",
  },
  {
    id: "gaming",
    name: "Gaming",
    description: "Gameplay + Facecam workflow",
  },
  {
    id: "gaming-full",
    name: "Gaming — Gameplay Full",
    description: "Full gameplay vertical crop",
  },
  {
    id: "custom",
    name: "Custom",
    description: "Use your own preset settings",
  },
];

// Tautan ke halaman hasil. Preset yang punya layout awal (Gaming) dibawa lewat ?preset=
// supaya halaman itu langsung membuka layoutnya.
function analyzeHref(jobId, preset, extra = "") {
  const query = `job_id=${encodeURIComponent(jobId)}`;
  const mapped = presetLayout(preset);
  return `/analyze?${query}${mapped ? `&preset=${encodeURIComponent(preset)}` : ""}${extra}`;
}

export default function Home() {
  const router = useRouter();

  const [url, setUrl] = useState("");
  const [preset, setPreset] = useState("podcast");
  const [clipCount, setClipCount] = useState(10);
  const [duration, setDuration] = useState("40-60");
  const [customMin, setCustomMin] = useState(40);
  const [customMax, setCustomMax] = useState(60);
  const [language, setLanguage] = useState("auto");

  const [sourceMode, setSourceMode] = useState("youtube"); // "youtube" | "upload"
  const [videoFile, setVideoFile] = useState(null);
  const [fileError, setFileError] = useState("");
  const [uploadConfig, setUploadConfig] = useState(null);

  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  const [recentProjects, setRecentProjects] = useState([]);
  const [reanalyzingId, setReanalyzingId] = useState(null);
  const [reanalyzeErrors, setReanalyzeErrors] = useState({});
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [deleteError, setDeleteError] = useState("");

  // Settings API (AI scoring)
  const [showAI, setShowAI] = useState(false);
  const [aiTab, setAiTab] = useState("ai"); // "ai" | "transcription"
  const aiDialogRef = useModal(showAI, () => setShowAI(false));
  const [aiStatus, setAiStatus] = useState(null);
  const [aiProvider, setAiProvider] = useState("TokenHarbor");
  const [aiBaseUrl, setAiBaseUrl] = useState("https://tokenharbor.ai/v1");
  const [aiModel, setAiModel] = useState("deepseek-v4.1-flash:free");
  const [aiEnabled, setAiEnabled] = useState(true);
  const [aiFallback, setAiFallback] = useState(true);
  const [aiKey, setAiKey] = useState("");
  const [aiTesting, setAiTesting] = useState(false);
  const [aiSaving, setAiSaving] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [featureMode, setFeatureMode] = useState("podcast");
  const [aiModels, setAiModels] = useState([]);
  const [aiModelsLoading, setAiModelsLoading] = useState(false);
  const [aiModelsNote, setAiModelsNote] = useState("");
  const [trStatus, setTrStatus] = useState(null);
  const [trMode, setTrMode] = useState("local");
  const [trModel, setTrModel] = useState("whisper-large-v3-turbo");
  const [trKey, setTrKey] = useState("");
  const [trSaving, setTrSaving] = useState(false);
  const [trResult, setTrResult] = useState(null);

  useEffect(() => {
    let cancelled = false;

    async function loadProjects() {
      let saved = [];

      try {
        const parsed = JSON.parse(
          localStorage.getItem("menoclipper_projects") || "[]"
        );
        if (Array.isArray(parsed)) saved = parsed;
      } catch {
        saved = [];
      }

      let backendProjects = [];
      try {
        const response = await fetch(`${API}/api/projects`, {
          cache: "no-store",
        });
        if (response.ok) {
          const result = await response.json();
          if (Array.isArray(result.projects)) {
            backendProjects = result.projects;
          }
        }
      } catch {
        // Project lokal tetap ditampilkan jika backend tidak tersedia.
      }

      const byId = new Map();

      for (const item of backendProjects) {
        if (item.job_id) {
          byId.set(item.job_id, {
            ...item,
            preset: item.preset || "Legacy project",
            clipCount: item.clipCount ?? 0,
          });
        }
      }

      // Data lokal menang jika job_id sama, agar preset dan preferensi tetap ada.
      for (const item of saved) {
        if (item.job_id) {
          byId.set(item.job_id, {
            ...byId.get(item.job_id),
            ...item,
          });
        }
      }

      const merged = [...byId.values()]
        .map((item) => ({
          ...item,
          kind: item.kind === "football" ? "football" : "podcast",
        }))
        .sort((a, b) => {
          const timeA = Number(a.createdAt || Number(a.updatedAt || 0) * 1000);
          const timeB = Number(b.createdAt || Number(b.updatedAt || 0) * 1000);
          return timeB - timeA;
        })
        .slice(0, 50);

      if (!cancelled) setRecentProjects(merged);
    }

    loadProjects();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API}/api/upload-config`, { cache: "no-store" });
        if (!res.ok) return;
        const cfg = await res.json();
        if (!cancelled && Array.isArray(cfg.extensions)) setUploadConfig(cfg);
      } catch {
        // Tanpa backend: validasi memakai nilai bawaan.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Tutup dialog konfirmasi hapus dengan tombol Escape.
  useEffect(() => {
    if (!deleteTarget) return undefined;
    function onKey(event) {
      if (event.key === "Escape" && !deletingId) setDeleteTarget(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [deleteTarget, deletingId]);

  function saveProject(project) {
    try {
      const current = JSON.parse(
        localStorage.getItem("menoclipper_projects") || "[]"
      );

      const next = [
        project,
        ...current.filter((item) => item.job_id !== project.job_id),
      ].slice(0, 20);

      localStorage.setItem(
        "menoclipper_projects",
        JSON.stringify(next)
      );

      // Pertahankan proyek lain yang hanya ada di backend (mis. Football).
      setRecentProjects((previous) =>
        [
          { kind: "podcast", ...project },
          ...previous.filter((item) => item.job_id !== project.job_id),
        ].slice(0, 50)
      );
    } catch {
      // Ignore localStorage errors.
    }
  }

  function chooseVideoFile(file) {
    const problem = validateVideoFile(file, uploadConfig || DEFAULT_UPLOAD_CONFIG);
    setError("");
    if (problem) {
      setVideoFile(null);
      setFileError(problem);
      return;
    }
    setFileError("");
    setVideoFile(file);
  }

  function clearVideoFile() {
    setVideoFile(null);
    setFileError("");
  }

  async function analyze() {
    if (loading) return;

    const built = buildAnalyzeSettings({ clipCount, duration, customMin, customMax, language });
    if (!built.ok) {
      setError(built.error);
      return;
    }
    const settings = built.settings;

    const isUpload = sourceMode === "upload";
    const cleanUrl = url.trim();

    if (isUpload) {
      const problem = validateVideoFile(videoFile, uploadConfig || DEFAULT_UPLOAD_CONFIG);
      if (problem) {
        setFileError(problem);
        setError(problem);
        return;
      }
    } else if (!cleanUrl) {
      setError("Paste a YouTube URL first.");
      return;
    }

    setLoading(true);
    setError("");
    setFileError("");
    setProgress(isUpload ? 3 : 8);
    setStatus(isUpload ? "Mengunggah video..." : "Preparing video...");

    let progressTimer = null;
    const startProgressTimer = () => {
      if (progressTimer) return;
      progressTimer = setInterval(() => {
        setProgress((current) => {
          if (current >= 88) return current;
          return current + Math.floor(Math.random() * 8) + 2;
        });
      }, 900);
    };
    if (!isUpload) startProgressTimer();

    try {
      let json;

      if (isUpload) {
        const form = new FormData();
        form.append("file", videoFile);
        form.append("clip_count", String(settings.clip_count));
        form.append("min_duration", String(settings.min_duration));
        form.append("max_duration", String(settings.max_duration));
        form.append("language", settings.language);

        json = await uploadWithProgress(`${API}/api/analyze-upload`, form, {
          onProgress: (pct) => {
            setStatus(`Mengunggah video... ${pct}%`);
            setProgress(Math.max(3, Math.min(55, Math.round(pct * 0.55))));
          },
          onUploaded: () => {
            setStatus("Analyzing highlights...");
            setProgress((current) => Math.max(current, 56));
            startProgressTimer();
          },
        });
      } else {
        setStatus("Downloading video...");

        const res = await fetch(`${API}/api/analyze`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            url: cleanUrl,
            ...settings,
          }),
        });

        setStatus("Analyzing highlights...");

        const body = await res.json().catch(() => ({}));

        if (!res.ok) {
          throw new Error(extractErrorMessage(body, "Analyze failed"));
        }
        json = body;
      }

      setProgress(100);
      setStatus("Analysis complete");

      const project = {
        job_id: json.job_id,
        title: json.title || (isUpload && videoFile ? videoFile.name : "Untitled Video"),
        duration: json.duration || 0,
        url: isUpload ? "" : cleanUrl,
        source: isUpload ? "upload" : "youtube",
        fileName: isUpload && videoFile ? videoFile.name : "",
        preset,
        clipCount: settings.clip_count,
        targetDuration:
          duration === "custom"
            ? `${settings.min_duration}-${settings.max_duration}`
            : duration,
        createdAt: Date.now(),
      };

      try {
        localStorage.setItem(
          `menoclipper_analysis_${json.job_id}`,
          JSON.stringify(json)
        );
      } catch {
        // Kuota localStorage penuh: halaman analisis akan memuat dari backend.
      }

      saveProject(project);

      setTimeout(() => {
        router.push(analyzeHref(json.job_id, preset));
      }, 450);
    } catch (err) {
      setError(err.message || "Analyze failed");
      setProgress(0);
      setStatus("");
    } finally {
      if (progressTimer) clearInterval(progressTimer);
      setLoading(false);
    }
  }

  function applyAIStatus(data) {
    setAiStatus(data);
    setAiProvider(data.provider || "");
    setAiBaseUrl(data.base_url || "");
    setAiModel(data.model || "");
    setAiEnabled(Boolean(data.enabled));
    setAiFallback(Boolean(data.local_fallback));
  }

  async function loadAISettings() {
    try {
      const res = await fetch(`${API}/api/ai-settings`, { cache: "no-store" });
      if (!res.ok) throw new Error("Gagal memuat pengaturan AI");
      applyAIStatus(await res.json());
    } catch (err) {
      setAiResult({ ok: false, message: err.message || "Gagal memuat pengaturan AI" });
    }
  }

  function toggleAIPanel() {
    const next = !showAI;
    setShowAI(next);
    if (next) {
      loadAISettings();
      loadTranscriptionSettings();
    }
  }

  function applyTranscriptionStatus(data) {
    setTrStatus(data);
    setTrMode(data.mode || "local");
    setTrModel(data.model || "whisper-large-v3-turbo");
  }

  async function loadTranscriptionSettings() {
    try {
      const res = await fetch(`${API}/api/transcription-settings`, { cache: "no-store" });
      if (res.ok) applyTranscriptionStatus(await res.json());
    } catch {
      // Backend belum aktif: pengaturan dimuat ulang saat panel dibuka lagi.
    }
  }

  async function saveTranscription() {
    setTrSaving(true);
    setTrResult(null);
    try {
      const body = { mode: trMode, model: trModel };
      if (trKey.trim()) body.api_key = trKey.trim();
      const res = await fetch(`${API}/api/transcription-settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Gagal menyimpan transkripsi");
      setTrKey("");
      applyTranscriptionStatus(json);
      setTrResult({ ok: true, message: "Pengaturan transkripsi tersimpan." });
    } catch (err) {
      setTrResult({ ok: false, message: err.message || "Gagal menyimpan transkripsi" });
    } finally {
      setTrSaving(false);
    }
  }

  // Validasi ringkas sebelum mengirim: kolom "Lainnya" yang kosong tidak boleh
  // dikirim lalu gagal dengan pesan backend yang tidak spesifik.
  function aiFormProblem() {
    if (!aiBaseUrl.trim()) return "Base URL belum diisi.";
    if (!/^https:\/\//i.test(aiBaseUrl.trim())) return "Base URL harus diawali https://";
    if (!aiModel.trim()) return "Model belum diisi.";
    return "";
  }

  function aiPayload() {
    const body = {
      provider: aiProvider.trim() || "Custom",
      base_url: aiBaseUrl.trim(),
      model: aiModel.trim(),
      enabled: aiEnabled,
      local_fallback: aiFallback,
    };
    // Key hanya dikirim jika user mengetik key baru.
    if (aiKey.trim()) body.api_key = aiKey.trim();
    return body;
  }

  async function testAI() {
    const problem = aiFormProblem();
    if (problem) {
      setAiResult({ ok: false, message: problem });
      return;
    }
    setAiTesting(true);
    setAiResult(null);
    try {
      const res = await fetch(`${API}/api/ai-settings/test`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(aiPayload()),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Test connection gagal");
      setAiResult(json);
    } catch (err) {
      setAiResult({ ok: false, message: err.message || "Test connection gagal" });
    } finally {
      setAiTesting(false);
    }
  }

  async function saveAI() {
    const problem = aiFormProblem();
    if (problem) {
      setAiResult({ ok: false, message: problem });
      return;
    }
    setAiSaving(true);
    setAiResult(null);
    try {
      const res = await fetch(`${API}/api/ai-settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(aiPayload()),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Save gagal");
      setAiKey("");
      applyAIStatus(json);
      setAiResult({ ok: true, message: "Settings tersimpan." });
    } catch (err) {
      setAiResult({ ok: false, message: err.message || "Save gagal" });
    } finally {
      setAiSaving(false);
    }
  }

  function aiEffectiveNote() {
    return pipelineNote(aiStatus);
  }

  // "Lainnya": semua kolom diisi manual, tanpa nilai bawaan.
  const isCustomAi = detectPreset(aiBaseUrl) === "custom";

  // Key tersimpan hanya berlaku untuk base URL yang sama: backend menghapus key lama
  // saat base URL diganti tanpa key baru, jadi jangan menawarkan "kosongkan untuk
  // mempertahankan" pada penyedia yang berbeda.
  const savedBaseUrl = String(aiStatus?.base_url || "").trim().replace(/\/+$/, "");
  const keyMatchesBaseUrl =
    Boolean(aiStatus?.api_key_configured) && savedBaseUrl === aiBaseUrl.trim().replace(/\/+$/, "");

  async function clearAIKey() {
    if (!window.confirm("Hapus API key AI yang tersimpan?")) return;
    setAiSaving(true);
    setAiResult(null);
    try {
      const res = await fetch(`${API}/api/ai-settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...aiPayload(), api_key: "", clear_api_key: true }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Gagal menghapus key");
      setAiKey("");
      applyAIStatus(json);
      setAiResult({ ok: true, message: "API key dihapus." });
    } catch (err) {
      setAiResult({ ok: false, message: err.message || "Gagal menghapus key" });
    } finally {
      setAiSaving(false);
    }
  }

  function choosePreset(id) {
    const next = applyPreset(id, { provider: aiProvider, base_url: aiBaseUrl, model: aiModel });
    if (!next) return;
    setAiProvider(next.provider);
    setAiBaseUrl(next.base_url);
    setAiModel(next.model);
    setAiKey(""); // key yang diketik untuk penyedia lain tidak ikut terkirim
    setAiModels([]);
    setAiModelsNote("");
    setAiResult(null);
  }

  async function loadAIModels() {
    setAiModelsLoading(true);
    setAiModelsNote("");
    try {
      const res = await fetch(`${API}/api/ai-settings/models`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(aiPayload()),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Gagal memuat daftar model");
      setAiModels(json.ok && Array.isArray(json.models) ? json.models : []);
      setAiModelsNote(json.message || "");
    } catch (err) {
      setAiModels([]);
      setAiModelsNote(err.message || "Gagal memuat daftar model");
    } finally {
      setAiModelsLoading(false);
    }
  }

  function openProject(project) {
    const jobId = encodeURIComponent(project.job_id);
    if (project.kind === "football") {
      router.push(`/football?job_id=${jobId}`);
      return;
    }
    router.push(analyzeHref(project.job_id, project.preset));
  }

  async function reanalyzeProject(project) {
    const id = project.job_id;
    if (!id || reanalyzingId) return;

    setReanalyzingId(id);
    setReanalyzeErrors((prev) => ({ ...prev, [id]: "" }));

    try {
      const response = await fetch(
        `${API}/api/reanalyze/${encodeURIComponent(id)}`,
        { method: "POST", cache: "no-store" }
      );

      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || "Analisis ulang gagal.");
      }

      // Perbarui cache analisis agar halaman berikutnya memakai hasil baru.
      localStorage.setItem(`menoclipper_analysis_${id}`, JSON.stringify(result));

      // Pertahankan metadata proyek yang sudah tersimpan.
      try {
        const saved = JSON.parse(
          localStorage.getItem("menoclipper_projects") || "[]"
        );
        const current = Array.isArray(saved) ? saved : [];
        const updated = {
          ...project,
          title: result.title || project.title,
          duration: result.duration ?? project.duration,
          clipCount: Array.isArray(result.clips) ? result.clips.length : 0,
          updatedAt: Math.floor(Date.now() / 1000),
        };
        localStorage.setItem(
          "menoclipper_projects",
          JSON.stringify([
            updated,
            ...current.filter((item) => item.job_id !== id),
          ].slice(0, 20))
        );
      } catch (storageError) {
        console.warn("Metadata proyek lokal tidak dapat diperbarui.");
      }

      setRecentProjects((prev) =>
        prev.map((item) =>
          item.job_id === id
            ? {
                ...item,
                title: result.title || item.title,
                duration: result.duration ?? item.duration,
                clipCount: Array.isArray(result.clips)
                  ? result.clips.length
                  : item.clipCount,
                updatedAt: Math.floor(Date.now() / 1000),
              }
            : item
        )
      );

      router.push(analyzeHref(id, project.preset, "&refresh=1"));
    } catch (err) {
      setReanalyzeErrors((prev) => ({
        ...prev,
        [id]: err.message || "Analisis ulang gagal.",
      }));
    } finally {
      setReanalyzingId(null);
    }
  }

  function requestDelete(project) {
    setDeleteError("");
    setDeleteTarget(project);
  }

  function cancelDelete() {
    if (deletingId) return;
    setDeleteTarget(null);
    setDeleteError("");
  }

  async function confirmDelete() {
    const target = deleteTarget;
    if (!target || deletingId) return;

    const id = target.job_id;
    if (!id) return;

    setDeletingId(id);
    setDeleteError("");

    try {
      const response = await fetch(
        `${API}/api/projects/${encodeURIComponent(id)}`,
        { method: "DELETE", cache: "no-store" }
      );
      const json = await response.json().catch(() => ({}));
      // 404 = folder sudah tidak ada; entri lokal tetap dibersihkan.
      if (!response.ok && response.status !== 404) {
        throw new Error(json.detail || "Gagal menghapus proyek.");
      }

      try {
        const saved = JSON.parse(
          localStorage.getItem("menoclipper_projects") || "[]"
        );
        localStorage.setItem(
          "menoclipper_projects",
          JSON.stringify(
            (Array.isArray(saved) ? saved : []).filter(
              (item) => item.job_id !== id
            )
          )
        );
      } catch {
        // Penyimpanan lokal tidak tersedia; daftar di layar tetap diperbarui.
      }

      for (const prefix of [
        "menoclipper_analysis_",
        "menoclipper_source_",
        "menoclipper_custom_",
      ]) {
        try {
          localStorage.removeItem(`${prefix}${id}`);
        } catch {
          // Abaikan.
        }
      }

      setRecentProjects((prev) => prev.filter((p) => p.job_id !== id));
      setDeleteTarget(null);
    } catch (err) {
      setDeleteError(err.message || "Gagal menghapus proyek.");
    } finally {
      setDeletingId(null);
    }
  }

  function formatDuration(seconds) {
    if (!seconds) return "--:--";

    const total = Math.floor(Number(seconds));
    const minutes = Math.floor(total / 60);
    const secs = total % 60;

    return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(
      2,
      "0"
    )}`;
  }

  const selectedPreset =
    PRESETS.find((item) => item.id === preset) || PRESETS[0];

  return (
    <main className="appShell">
      <section className="mainPage">

        <header className="topBar">
          <div className="brand">
            <div className="brandMark">M</div>

            <div>
              <div className="brandName">
                MenoClipper
              </div>

              <div className="brandMeta">
                AI Video Clipping Studio
              </div>
            </div>
          </div>

          <div className="topActions">
            <span className="version">
              v0.1.0
            </span>

            <button
              className="iconButton"
              onClick={toggleAIPanel}
              title="AI Scoring (API Settings)"
              style={{ fontSize: 12, fontWeight: 700 }}
            >
              AI
            </button>
          </div>
        </header>

        {showAI && (
          <div
            className="dialogOverlay"
            role="presentation"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) setShowAI(false);
            }}
          >
          <section
            className="dialogCard aiDialog"
            ref={aiDialogRef}
            role="dialog"
            aria-modal="true"
            aria-label="Pengaturan AI"
          >
            <div className="dialogHeader">
              <div>
                <strong>Pengaturan AI</strong>
                <small className="dialogSubtitle">Transkripsi dan AI Scoring</small>
              </div>
              <button
                type="button"
                className="dialogClose"
                aria-label="Tutup pengaturan AI"
                onClick={() => setShowAI(false)}
              >
                ✕
              </button>
            </div>

            <div className="aiTabs" role="tablist" aria-label="Pengaturan AI">
              {[
                ["ai", "AI Scoring"],
                ["transcription", "Transkripsi"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={aiTab === id}
                  className="aiTab"
                  onClick={() => setAiTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>

            {aiTab === "transcription" ? (
              <>
                <div className="aiPresetRow" role="tablist" aria-label="Mode transkripsi">
                  {[
                    ["local", "Lokal (di komputer)"],
                    ["api", "API (Groq)"],
                  ].map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={trMode === id}
                      className="aiChip"
                      onClick={() => setTrMode(id)}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {trMode === "api" ? (
                  <div className="aiFields">
                    <div className="aiField aiField--wide">
                      <label className="aiLabel" htmlFor="tr-model">Model Whisper</label>
                      <select
                        id="tr-model"
                        value={trModel}
                        onChange={(e) => setTrModel(e.target.value)}
                      >
                        <option value="whisper-large-v3-turbo">whisper-large-v3-turbo (cepat, murah)</option>
                        <option value="whisper-large-v3">whisper-large-v3 (akurasi lebih tinggi)</option>
                      </select>
                    </div>

                    <div className="aiField aiField--wide">
                      <label className="aiLabel" htmlFor="tr-key">Groq API key</label>
                      <input
                        id="tr-key"
                        type="password"
                        autoComplete="off"
                        value={trKey}
                        onChange={(e) => setTrKey(e.target.value)}
                        placeholder={
                          trStatus?.api_key_configured
                            ? `${trStatus.api_key_masked} (kosongkan untuk mempertahankan)`
                            : "gsk_..."
                        }
                      />
                      <small>Disimpan di backend. Batas 25 MB per permintaan; audio panjang dipotong otomatis lalu digabung kembali.</small>
                    </div>
                  </div>
                ) : (
                  <p className="aiHint">
                    Whisper berjalan di komputer ini. Tidak butuh API key; klip panjang butuh waktu lebih lama.
                  </p>
                )}

                {trResult && (
                  <div className={trResult.ok ? "aiStatus aiStatus--ok" : "aiStatus aiStatus--err"}>
                    {trResult.message}
                  </div>
                )}

                <div className="aiActions">
                  <button className="aiPrimary" onClick={saveTranscription} disabled={trSaving}>
                    {trSaving ? "Menyimpan..." : "Simpan Transkripsi"}
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="aiPresetRow" role="tablist" aria-label="Penyedia AI">
                  {PROVIDER_PRESETS.map((preset) => {
                    const active = detectPreset(aiBaseUrl) === preset.id;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        className="aiChip"
                        onClick={() => choosePreset(preset.id)}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>

                <p className="aiHint">
                  Skor klip 100% dari AI. Kalau AI tidak tersedia, otomatis memakai skor lokal (A–G).
                </p>

                {isCustomAi && (
                  <p className="aiHint">
                    Penyedia lain: isi sendiri base URL dan modelnya. Kolom sengaja dikosongkan.
                  </p>
                )}

                {detectPreset(aiBaseUrl) === "gemini" && (
                  <details className="aiNote">
                    <summary>Cara memakai Gemini (cukup akun Google)</summary>
                    <ol>
                      <li>
                        Buka{" "}
                        <a href={GEMINI_KEY_URL} target="_blank" rel="noreferrer">
                          Google AI Studio
                        </a>{" "}
                        dan login dengan akun Google.
                      </li>
                      <li>Klik <b>Create API key</b>, lalu salin key-nya.</li>
                      <li>Tempel di kolom API key, klik <b>Test</b>, lalu <b>Simpan</b>.</li>
                    </ol>
                    <small>
                      Ada kuota gratis, tetapi batasnya bisa berubah. Cek di AI Studio.
                    </small>
                  </details>
                )}

                <div className="aiFields">
                  {isCustomAi && (
                    <div className="aiField">
                      <label className="aiLabel" htmlFor="ai-provider">Nama penyedia</label>
                      <input
                        id="ai-provider"
                        value={aiProvider}
                        onChange={(e) => setAiProvider(e.target.value)}
                        placeholder="cth. OpenRouter"
                        autoComplete="off"
                      />
                    </div>
                  )}

                  <div className={isCustomAi ? "aiField" : "aiField aiField--wide"}>
                    <label className="aiLabel" htmlFor="ai-base-url">Base URL</label>
                    <input
                      id="ai-base-url"
                      value={aiBaseUrl}
                      onChange={(e) => setAiBaseUrl(e.target.value)}
                      placeholder="https://contoh.com/v1"
                      spellCheck={false}
                    />
                  </div>

                  <div className="aiField aiField--wide">
                    <label className="aiLabel" htmlFor="ai-model">Model</label>
                    <input
                      id="ai-model"
                      value={aiModel}
                      onChange={(e) => setAiModel(e.target.value)}
                      placeholder="nama-model"
                      spellCheck={false}
                    />
                    <div className="aiModelRow">
                      <button
                        type="button"
                        className="aiSecondary aiSecondary--small"
                        onClick={loadAIModels}
                        disabled={aiModelsLoading}
                      >
                        {aiModelsLoading ? "Memuat..." : "Muat daftar model"}
                      </button>
                      {aiModels.length > 0 && (
                        <select value={aiModel} onChange={(e) => setAiModel(e.target.value)}>
                          {modelOptions(aiModels, aiModel).map((name) => (
                            <option key={name} value={name}>
                              {name}
                            </option>
                          ))}
                        </select>
                      )}
                    </div>
                    {aiModelsNote && <small>{aiModelsNote}</small>}
                  </div>

                  <div className="aiField aiField--wide">
                    <label className="aiLabel" htmlFor="ai-key">API key</label>
                    <input
                      id="ai-key"
                      type="password"
                      autoComplete="off"
                      value={aiKey}
                      onChange={(e) => setAiKey(e.target.value)}
                      placeholder={
                        keyMatchesBaseUrl
                          ? `${aiStatus.api_key_masked} (kosongkan untuk mempertahankan)`
                          : "Tempel API key..."
                      }
                    />
                    {keyMatchesBaseUrl ? (
                      <small>
                        Key tersimpan: {aiStatus.api_key_masked}{" "}
                        <button
                          type="button"
                          className="aiLink"
                          onClick={clearAIKey}
                          disabled={aiTesting || aiSaving}
                        >
                          Hapus
                        </button>
                      </small>
                    ) : aiStatus?.api_key_configured ? (
                      <small>
                        Key lama milik penyedia lain dan tidak dipakai di sini; isi key untuk base URL ini.
                      </small>
                    ) : (
                      <small>Disimpan di backend, tidak pernah ditampilkan kembali.</small>
                    )}
                    {keyLooksWrong(detectPreset(aiBaseUrl), aiKey) && (
                      <small className="aiWarn">{keyLooksWrong(detectPreset(aiBaseUrl), aiKey)}</small>
                    )}
                  </div>
                </div>

                <div className="aiSwitchRow">
                  <label className="aiSwitch">
                    <input
                      type="checkbox"
                      checked={aiEnabled}
                      onChange={(e) => setAiEnabled(e.target.checked)}
                    />
                    <span>AI aktif</span>
                  </label>
                  <label className="aiSwitch">
                    <input
                      type="checkbox"
                      checked={aiFallback}
                      onChange={(e) => setAiFallback(e.target.checked)}
                    />
                    <span>Local fallback</span>
                  </label>
                </div>

                {aiStatus && <p className="aiHint">{aiEffectiveNote()}</p>}

                {aiResult && (
                  <div className={aiResult.ok ? "aiStatus aiStatus--ok" : "aiStatus aiStatus--err"}>
                    {aiResult.message}
                    {aiResult.ok && aiResult.latency_ms != null && ` (${aiResult.latency_ms} ms)`}
                  </div>
                )}

                <div className="aiActions">
                  <button
                    className="aiSecondary"
                    onClick={testAI}
                    disabled={aiTesting || aiSaving}
                  >
                    {aiTesting ? "Testing..." : "Test"}
                  </button>
                  <button
                    className="aiPrimary"
                    onClick={saveAI}
                    disabled={aiTesting || aiSaving}
                  >
                    {aiSaving ? "Menyimpan..." : "Simpan"}
                  </button>
                </div>
              </>
            )}

          </section>
          </div>
        )}

        <section className="heroPanel">

          <div className="heroCopy">
            <span className="eyebrow">
              AI VIDEO CLIPPER
            </span>

            <h1>
              Turn long videos into
              <span> short-form content.</span>
            </h1>

            <p>
              Find the strongest moments, create vertical clips,
              and prepare them for Shorts, Reels and TikTok.
            </p>
          </div>

          <div className="analyzeCard">
            <div role="tablist" style={{ display: "flex", gap: 8, marginBottom: 16 }}>
              {[
                ["podcast", "🎙 Podcast Clips"],
                ["football", "⚽ Football Highlights"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={featureMode === id}
                  disabled={loading}
                  onClick={() => setFeatureMode(id)}
                  className="iconButton"
                  style={{
                    flex: 1,
                    width: "auto",
                    padding: "10px 8px",
                    fontSize: 12.5,
                    fontWeight: 700,
                    whiteSpace: "nowrap",
                    borderColor: featureMode === id ? "#e0554f" : undefined,
                    background: featureMode === id ? "rgba(224,85,79,0.14)" : undefined,
                  }}
                >
                  {label}
                </button>
              ))}
              <a
                href="/obs"
                className="iconButton"
                style={{
                  flex: 1,
                  width: "auto",
                  padding: "10px 8px",
                  fontSize: 12.5,
                  fontWeight: 700,
                  whiteSpace: "nowrap",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 7,
                  textDecoration: "none",
                  color: "#cfcfcf",
                }}
                title="Record a window and turn it into a clip"
              >
                <span
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: 999,
                    background: "#ff5a5a",
                    display: "inline-block",
                    flex: "none",
                  }}
                />
                Screen Record
              </a>
            </div>

            {featureMode === "football" ? (
              <FootballStartPanel
                api={API}
                onStarted={(jobId) => router.push(`/football?job_id=${encodeURIComponent(jobId)}`)}
              />
            ) : (
              <>

            <label className="fieldLabel">
              SOURCE VIDEO
            </label>

            <div role="tablist" style={{ display: "flex", gap: 8, marginBottom: 14 }}>
              {[
                ["youtube", "▶ YouTube Link"],
                ["upload", "⬆ Upload Video Lokal"],
              ].map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  role="tab"
                  aria-selected={sourceMode === mode}
                  disabled={loading}
                  onClick={() => {
                    setSourceMode(mode);
                    setError("");
                  }}
                  style={{
                    flex: 1,
                    padding: "10px 12px",
                    borderRadius: 10,
                    border: sourceMode === mode ? "1px solid #8f9bb8" : "1px solid #353a48",
                    background: sourceMode === mode ? "#262d3d" : "#11141c",
                    color: "#e8eaf0",
                    fontWeight: 700,
                    cursor: loading ? "not-allowed" : "pointer",
                    opacity: loading && sourceMode !== mode ? 0.55 : 1,
                  }}
                >
                  {label}
                </button>
              ))}
            </div>

            {sourceMode === "youtube" && (
              <>
                <label className="fieldLabel">
                  YOUTUBE URL
                </label>

                <div className="urlInput">
                  <span className="urlIcon">
                    ▶
                  </span>

                  <input
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !loading) {
                        analyze();
                      }
                    }}
                    placeholder="Paste YouTube URL..."
                    disabled={loading}
                  />
                </div>
              </>
            )}

            {sourceMode === "upload" && (
              <>
                <label className="fieldLabel">
                  VIDEO LOKAL
                </label>

                <LocalUploadPanel
                  file={videoFile}
                  error={fileError}
                  config={uploadConfig || DEFAULT_UPLOAD_CONFIG}
                  disabled={loading}
                  onSelect={chooseVideoFile}
                  onClear={clearVideoFile}
                />
              </>
            )}

            <div className="settingsGrid">

              <div className="settingField">
                <label className="fieldLabel">
                  PRESET
                </label>

                <select
                  value={preset}
                  onChange={(e) => setPreset(e.target.value)}
                  disabled={loading}
                >
                  {PRESETS.map((item) => (
                    <option
                      key={item.id}
                      value={item.id}
                    >
                      {item.name}
                    </option>
                  ))}
                </select>

                <small>
                  {selectedPreset.description}
                </small>
              </div>

              <div className="settingField">
                <label className="fieldLabel">
                  CLIPS
                </label>

                <select
                  value={clipCount}
                  onChange={(e) =>
                    setClipCount(Number(e.target.value))
                  }
                  disabled={loading}
                >
                  {CLIP_COUNTS.map((count) => (
                    <option
                      key={count}
                      value={count}
                    >
                      {count} clips
                    </option>
                  ))}
                </select>

                <small>
                  Number of highlights
                </small>
              </div>

              <div className="settingField">
                <label className="fieldLabel">
                  TARGET DURATION
                </label>

                <select
                  value={duration}
                  onChange={(e) =>
                    setDuration(e.target.value)
                  }
                  disabled={loading}
                >
                  {DURATIONS.map((item) => (
                    <option
                      key={item.value}
                      value={item.value}
                    >
                      {item.label}
                    </option>
                  ))}
                </select>

                <small>
                  Preferred clip length
                </small>
              </div>

            </div>

            {duration === "custom" && (
              <div className="settingField" style={{ marginTop: 12 }}>
                <label className="fieldLabel">
                  DURASI CUSTOM (DETIK)
                </label>

                <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
                  <input
                    type="number"
                    min={MIN_CLIP_SECONDS}
                    max={MAX_CLIP_SECONDS}
                    value={customMin}
                    onChange={(e) => setCustomMin(e.target.value)}
                    disabled={loading}
                    style={{ width: 90 }}
                  />
                  <span>sampai</span>
                  <input
                    type="number"
                    min={MIN_CLIP_SECONDS}
                    max={MAX_CLIP_SECONDS}
                    value={customMax}
                    onChange={(e) => setCustomMax(e.target.value)}
                    disabled={loading}
                    style={{ width: 90 }}
                  />
                </div>

                <small>
                  Minimum {MIN_CLIP_SECONDS} dan maksimum {MAX_CLIP_SECONDS} detik
                </small>
              </div>
            )}

            <div className="settingField" style={{ marginTop: 12 }}>
              <label className="fieldLabel">
                VIDEO LANGUAGE
              </label>

              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={loading}
              >
                {LANGUAGE_OPTIONS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>

              <small>
                Auto-detect samples several points in the video. Pick a language manually if detection is often wrong.
              </small>
            </div>

            {loading && (
              <div className="analysisProgress">

                <div className="progressHeader">
                  <span>{status}</span>
                  <strong>{progress}%</strong>
                </div>

                <div className="progressTrack">
                  <div
                    className="progressBar"
                    style={{
                      width: `${progress}%`,
                    }}
                  />
                </div>

              </div>
            )}

            {error && (
              <div className="errorMessage">
                {error}
              </div>
            )}

            <button
              className="analyzeButton"
              onClick={analyze}
              disabled={loading}
            >
              <span>
                {loading
                  ? "Analyzing Video..."
                  : "Analyze Video"}
              </span>

              {!loading && (
                <span className="buttonArrow">
                  →
                </span>
              )}
            </button>

              </>
            )}
          </div>
        </section>

        <section className="recentSection">

          <div className="sectionHeader">
            <div>
              <span className="eyebrow">
                WORKSPACE
              </span>

              <h2>
                Recent Projects
              </h2>
            </div>

            <span className="projectCount">
              {recentProjects.length} projects
            </span>
          </div>

          {recentProjects.length === 0 ? (
            <div className="emptyProjects">
              <div className="emptyIcon">
                ◇
              </div>

              <h3>
                No projects yet
              </h3>

              <p>
                Analyze your first YouTube video to
                start building clips.
              </p>
            </div>
          ) : (
            <div className="projectList">

              {recentProjects.map((project, index) => (
                <div className="projectCard" key={project.job_id}>
                  <button
                    type="button"
                    className="projectCardMain"
                    onClick={() => openProject(project)}
                  >
                    <div className="projectNumber">
                      #{String(index + 1).padStart(2, "0")}
                    </div>

                    <div className="projectThumbnail">
                      <img
                        className="projectThumbnailImage"
                        src={`${API}/api/thumbnail/${encodeURIComponent(project.job_id)}`}
                        alt=""
                        loading="lazy"
                        onLoad={(event) => {
                          event.currentTarget.parentElement?.classList.add("hasThumbnail");
                        }}
                        onError={(event) => {
                          event.currentTarget.style.display = "none";
                        }}
                      />
                      <div className="thumbnailPlaceholder">▶</div>
                    </div>

                    <div className="projectInfo">
                      <strong>{project.title}</strong>
                      <div className="projectMeta">
                        <span
                          className={
                            project.kind === "football"
                              ? "projectKind projectKindFootball"
                              : "projectKind projectKindPodcast"
                          }
                        >
                          {project.kind === "football"
                            ? "⚽ Football Highlight"
                            : "🎙 Podcast Konten"}
                        </span>
                        <span>{formatDuration(project.duration)}</span>
                        <span>•</span>
                        <span>{project.clipCount ?? 0} klip</span>
                      </div>
                    </div>

                    <div className="projectStatus">
                      <span className="statusDot" />
                      Analyzed
                    </div>

                    <span className="projectArrow">→</span>
                  </button>

                  <div className="projectActions">
                    {project.kind !== "football" && (
                      <button
                        type="button"
                        className="reanalyzeButton"
                        disabled={Boolean(reanalyzingId) || Boolean(deletingId)}
                        onClick={() => reanalyzeProject(project)}
                      >
                        {reanalyzingId === project.job_id
                          ? "Analyzing…"
                          : "↻ Analyze Again"}
                      </button>
                    )}

                    <button
                      type="button"
                      className="deleteProjectButton"
                      disabled={Boolean(deletingId) || Boolean(reanalyzingId)}
                      onClick={() => requestDelete(project)}
                    >
                      {deletingId === project.job_id ? "Menghapus…" : "🗑 Hapus"}
                    </button>
                  </div>

                  {reanalyzeErrors[project.job_id] ? (
                    <p className="reanalyzeError" role="alert">
                      {reanalyzeErrors[project.job_id]}
                    </p>
                  ) : null}
                </div>
              ))}

            </div>
          )}

        </section>

      </section>

      {deleteTarget && (
        <div
          className="dialogOverlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) cancelDelete();
          }}
        >
          <div
            className="dialogCard"
            role="dialog"
            aria-modal="true"
            aria-labelledby="deleteProjectTitle"
          >
            <span className="eyebrow">KONFIRMASI</span>
            <h3 id="deleteProjectTitle">Hapus proyek ini?</h3>

            <p className="dialogSubject">
              {deleteTarget.title || deleteTarget.job_id}
            </p>

            <p className="dialogNote">
              Yang dihapus permanen: video sumber, transkrip, hasil analisis,
              thumbnail, dan semua hasil render proyek ini.
            </p>
            <p className="dialogNote">
              Salinan yang sudah tersimpan di folder pilihanmu tidak dihapus.
            </p>

            {deleteError && <div className="dialogError">{deleteError}</div>}

            <div className="dialogActions">
              <button
                type="button"
                className="resultButton"
                onClick={cancelDelete}
                disabled={Boolean(deletingId)}
              >
                Batal
              </button>
              <button
                type="button"
                className="dialogDanger"
                onClick={confirmDelete}
                disabled={Boolean(deletingId)}
              >
                {deletingId ? "Menghapus…" : "Ya, hapus permanen"}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
