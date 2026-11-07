"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import GamingLayoutPanel, { mediaShareToLayoutParams } from "../recording/GamingLayoutPanel";
import { serializeValue } from "../analyze/customLayoutMath.js";
import { LANGUAGE_OPTIONS } from "../analyzeOptions";
import s from "../recording/recording-ui.module.css";

const API = String.fromCharCode(
  104,116,116,112,58,47,47,49,50,55,46,48,46,48,46,49,58,56,48,48,48
);

function fmt(sec) {
  const v = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(v / 3600);
  const m = Math.floor((v % 3600) / 60);
  const r = v % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${m}:${String(r).padStart(2, "0")}`;
}

function size(bytes) {
  if (!bytes) return "0 MB";
  return bytes > 1024 * 1024 * 1024
    ? `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const LAYOUTS = [
  { id: "blur_landscape", label: "Landscape + blur", hint: "Video utuh di tengah, latar diburamkan" },
  { id: "center", label: "Center 9:16", hint: "Crop vertikal mengikuti wajah" },
  { id: "talking_head", label: "Talking head", hint: "Crop vertikal statis" },
  { id: "multicam_auto", label: "Multicam otomatis", hint: "Podcast: crop dipilih per shot" },
  { id: "split_two", label: "2 speaker", hint: "Dua orang atas-bawah" },
  { id: "media_share", label: "Mediashare", hint: "Video yang ditonton utuh di atas, reaksi di bawah" },
  { id: "media_share_auto", label: "Mediashare otomatis", hint: "Area jendela video dilacak per segmen" },
  { id: "gaming_custom", label: "Reaction custom", hint: "Atur area mediashare & facecam" },
];

const CAPTION_TEMPLATES = [
  { id: "classic", label: "Classic" },
  { id: "hormozi", label: "Alex Hormozi" },
  { id: "typewriter", label: "Aesthetic Typewriter" },
  { id: "karaoke", label: "Karaoke" },
  { id: "pop", label: "Pop Bounce" },
  { id: "minimal", label: "Minimal Fade" },
  { id: "neon", label: "Neon Glow" },
  { id: "box", label: "Box Highlight" },
];

export default function ObsPage() {
  const videoRef = useRef(null);
  const modalRef = useRef(null);
  const [saving, setSaving] = useState(false);
  const [items, setItems] = useState([]);
  const [selected, setSelected] = useState(null);
  const [listError, setListError] = useState("");
  const [now, setNow] = useState(0);
  const [duration, setDuration] = useState(0);
  const [inPoint, setInPoint] = useState(null);
  const [outPoint, setOutPoint] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [clip, setClip] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [rendered, setRendered] = useState(null);
  const [renderBusy, setRenderBusy] = useState(false);
  const [layout, setLayout] = useState("blur_landscape");
  const [gaming, setGaming] = useState(null);
  const [mediaAreas, setMediaAreas] = useState(null);
  const [planStep, setPlanStep] = useState(2);
  const [mediaPlan, setMediaPlan] = useState(null);
  const [planBusy, setPlanBusy] = useState(false);
  const [planError, setPlanError] = useState("");
  const [sourceAspect, setSourceAspect] = useState(null);
  const [captionOn, setCaptionOn] = useState(true);
  const [captionTemplate, setCaptionTemplate] = useState("classic");
  const [language, setLanguage] = useState("auto");
  const [saveCopy, setSaveCopy] = useState(false);
  const [sourceLabel, setSourceLabel] = useState("");
  const [sourceIcon, setSourceIcon] = useState(true);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [audioOffset, setAudioOffset] = useState(0);
  const [shiftBusy, setShiftBusy] = useState(false);
  const [shiftResult, setShiftResult] = useState(null);

  const [windows, setWindows] = useState([]);
  const [windowsBusy, setWindowsBusy] = useState(false);
  const [windowError, setWindowError] = useState("");
  const [selectedWindow, setSelectedWindow] = useState(null);
  const [capture, setCapture] = useState(null);
  const [captureBusy, setCaptureBusy] = useState(false);
  const [captureError, setCaptureError] = useState("");

  const loadList = useCallback(async () => {
    setListError("");
    try {
      const res = await fetch(`${API}/api/obs/recordings`, { cache: "no-store" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal membaca folder rekaman.");
      setItems(data.items || []);
      return data.items || [];
    } catch (err) {
      setListError(err.message || "Gagal membaca folder rekaman.");
      return [];
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  // Source video otomatis: pakai rekaman terbaru supaya panel pemutar tidak kosong.
  useEffect(() => {
    if (!selected && items.length > 0) choose(items[0]);
  }, [items, selected]);

  function choose(item) {
    setSelected(item);
    setGaming(null);
    setMediaAreas(null);
    setMediaPlan(null);
    setPlanError("");
    setSourceAspect(null);
    setPlaying(false);
    fetch(`${API}/api/recording-info?name=${encodeURIComponent(item.name)}`, { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((info) => { if (info) setSourceAspect(info.width / info.height); })
      .catch(() => {});
    setNow(0);
    setDuration(0);
    setInPoint(null);
    setOutPoint(null);
    setClip(null);
    setRendered(null);
    setError("");
    setAudioOffset(0);
    setShiftResult(null);
  }

  async function loadWindows() {
    setWindowError("");
    setWindowsBusy(true);
    try {
      const res = await fetch(`${API}/api/capture/windows`, { cache: "no-store" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal membaca daftar window.");
      setWindows(data.items || []);
      if (!selectedWindow && data.items?.length) setSelectedWindow(data.items[0]);
    } catch (err) {
      setWindowError(err.message || "Gagal membaca daftar window.");
    } finally {
      setWindowsBusy(false);
    }
  }

  async function startCapture() {
    if (!selectedWindow) return;
    setCaptureError("");
    setCaptureBusy(true);
    if (videoRef.current) videoRef.current.pause();
    try {
      const res = await fetch(`${API}/api/capture/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          window_id: selectedWindow.id,
          title: selectedWindow.title,
          app: selectedWindow.app,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal memulai rekaman.");
      setCapture(data);
    } catch (err) {
      setCaptureError(err.message || "Gagal memulai rekaman.");
    } finally {
      setCaptureBusy(false);
    }
  }

  async function stopCapture() {
    if (!capture) return;
    setCaptureBusy(true);
    try {
      const res = await fetch(`${API}/api/capture/${capture.id}/stop`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal menghentikan rekaman.");
      setCapture(data);
      const list = await loadList();
      const found = list.find((item) => item.name === data.name);
      if (found) choose(found);
    } catch (err) {
      setCaptureError(err.message || "Gagal menghentikan rekaman.");
    } finally {
      setCaptureBusy(false);
    }
  }

  useEffect(() => {
    if (!capture || capture.state !== "recording") return;
    const timer = setInterval(async () => {
      try {
        const res = await fetch(`${API}/api/capture/${capture.id}`, { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        setCapture(data);
        if (data.state !== "recording") {
          const list = await loadList();
          const found = list.find((item) => item.name === data.name);
          if (found) choose(found);
          if (data.state === "error") setCaptureError(data.error || "Rekaman gagal.");
        }
      } catch {
        // Status hanya penyegar; kegagalan sesaat tidak perlu ditampilkan.
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [capture?.id, capture?.state, loadList]);

  useEffect(() => {
    if (!previewOpen) return undefined;
    const node = modalRef.current;
    const previousFocus = document.activeElement;

    // Fokus masuk ke dialog, lalu Tab berputar di dalam dialog saja.
    const focusables = () =>
      Array.from(
        node?.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), video[controls], [tabindex]:not([tabindex="-1"])'
        ) || []
      ).filter((el) => el.offsetParent !== null);

    const first = focusables()[0];
    if (first) first.focus();

    const onKey = (e) => {
      if (e.key === "Escape") {
        setPreviewOpen(false);
        return;
      }
      if (e.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) {
        e.preventDefault();
        return;
      }
      const firstEl = items[0];
      const lastEl = items[items.length - 1];
      if (e.shiftKey && document.activeElement === firstEl) {
        e.preventDefault();
        lastEl.focus();
      } else if (!e.shiftKey && document.activeElement === lastEl) {
        e.preventDefault();
        firstEl.focus();
      }
    };

    window.addEventListener("keydown", onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      if (previousFocus && typeof previousFocus.focus === "function") previousFocus.focus();
    };
  }, [previewOpen]);

  function onLoadedMetadata() {
    const video = videoRef.current;
    if (!video) return;
    setDuration(Number.isFinite(video.duration) ? video.duration : 0);
  }

  function seekTo(sec) {
    const video = videoRef.current;
    if (video) video.currentTime = Math.max(0, sec);
  }

  function togglePlay() {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      video.play().then(() => setPlaying(true)).catch(() => {});
    } else {
      video.pause();
    }
  }

  function markIn() {
    // Baca langsung dari video: state `now` bisa tertinggal sesaat setelah seek.
    const at = videoRef.current ? videoRef.current.currentTime : now;
    setNow(at);
    setInPoint(at);
    if (outPoint !== null && outPoint <= at) setOutPoint(null);
  }

  function markOut() {
    const at = videoRef.current ? videoRef.current.currentTime : now;
    setNow(at);
    setOutPoint(at);
    if (inPoint !== null && inPoint >= at) setInPoint(null);
  }

  async function renderClip() {
    if (!selected || inPoint === null || outPoint === null || outPoint <= inPoint) {
      setError("Tandai IN dan OUT dulu, OUT harus setelah IN.");
      return;
    }
    setError("");
    setBusy(true);
    setClip(null);
    try {
      const res = await fetch(`${API}/api/obs/clip`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: selected.name, start: inPoint, end: outPoint, audio_offset: audioOffset }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal membuat klip.");
      setClip(data);
    } catch (err) {
      setError(err.message || "Gagal membuat klip.");
    } finally {
      setBusy(false);
    }
  }

  async function shiftAudio() {
    if (!selected || !audioOffset) return;
    setError("");
    setShiftBusy(true);
    setShiftResult(null);
    try {
      const res = await fetch(`${API}/api/obs/shift-audio`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: selected.name, offset: audioOffset }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal menggeser audio.");
      setShiftResult(data);
      await loadList();
    } catch (err) {
      setError(err.message || "Gagal menggeser audio.");
    } finally {
      setShiftBusy(false);
    }
  }

  const needsAreas =
    layout === "gaming_custom"
      ? !(gaming && gaming.gameplay && gaming.facecam)
      : layout === "media_share" || layout === "media_share_auto"
        ? !(mediaAreas && mediaAreas.gameplay && mediaAreas.facecam)
        : false;

  // Kunci rentang untuk hasil deteksi: hasil hanya dipakai bila IN/OUT tidak berubah.
  const planKey = selected
    ? `${selected.name}|${inPoint}|${outPoint}|${planStep}`
    : "";
  const planFresh = Boolean(mediaPlan && mediaPlan.key === planKey);

  async function detectMediaAreas() {
    if (!selected) return;
    if (inPoint === null || outPoint === null || outPoint <= inPoint) {
      setPlanError("Tandai IN dan OUT dulu supaya deteksi hanya di rentang klip.");
      return;
    }
    setPlanError("");
    setPlanBusy(true);
    try {
      const query = new URLSearchParams({
        name: selected.name,
        start: String(inPoint),
        end: String(outPoint),
        step: String(planStep),
        previews: "4",
      });
      const res = await fetch(`${API}/api/recording-media-plan?${query}`, { cache: "no-store" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Deteksi area mediashare gagal.");
      setMediaPlan({
        key: planKey,
        tracked: Boolean(data.tracked),
        segments: data.segments || [],
        previews: data.previews || [],
      });
      if (!data.tracked) {
        setPlanError("Jendela mediashare tidak terdeteksi. Pakai Mediashare biasa dan atur area manual.");
      }
    } catch (err) {
      setMediaPlan(null);
      setPlanError(err.message || "Deteksi area mediashare gagal.");
    } finally {
      setPlanBusy(false);
    }
  }

  function mediaLayoutParams() {
    const base = mediaShareToLayoutParams(mediaAreas);
    if (!base) return undefined;
    if (layout !== "media_share_auto") return base;
    return {
      ...base,
      step: planStep,
      // Hasil deteksi yang sudah tampil di UI ikut dikirim agar render tidak
      // menganalisis ulang dan hasilnya sama dengan yang diperiksa.
      segments: planFresh
        ? mediaPlan.segments.map((item) => ({
            start: item.start,
            end: item.end,
            region: item.region,
            detected: item.detected,
          }))
        : undefined,
    };
  }

  async function renderStyled() {
    if (!selected || inPoint === null || outPoint === null || outPoint <= inPoint) {
      setError("Tandai IN dan OUT dulu, OUT harus setelah IN.");
      return;
    }
    if (needsAreas) {
      setError(
        layout === "media_share" || layout === "media_share_auto"
          ? "Atur posisi area mediashare dan reaksi dulu."
          : "Atur posisi area mediashare dan facecam dulu."
      );
      return;
    }
    setError("");
    setRenderBusy(true);
    setRendered(null);
    try {
      const res = await fetch(`${API}/api/obs/render`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: selected.name,
          start: inPoint,
          end: outPoint,
          caption: captionOn,
          caption_template: captionTemplate,
          language: language === "auto" ? null : language,
          layout,
          layout_params:
            layout === "gaming_custom"
              ? serializeValue(gaming)
              : layout === "media_share" || layout === "media_share_auto"
                ? mediaLayoutParams()
                : undefined,
          save_copy: saveCopy,
          source_label: sourceLabel.trim() || null,
          source_icon: sourceIcon,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal merender klip.");
      setRendered(data);
      setPreviewOpen(true);
    } catch (err) {
      setError(err.message || "Gagal merender klip.");
    } finally {
      setRenderBusy(false);
    }
  }

  async function saveExisting() {
    if (!rendered) return;
    setError("");
    setSaving(true);
    try {
      const res = await fetch(`${API}/api/renders/save`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file: rendered.file }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gagal menyimpan file.");
      setRendered((prev) => (prev ? { ...prev, saved_path: data.saved_path } : prev));
      setSaveCopy(true);
    } catch (err) {
      setError(err.message || "Gagal menyimpan file.");
    } finally {
      setSaving(false);
    }
  }

  const mediaUrl = selected
    ? `${API}/api/obs/recordings/${encodeURIComponent(selected.name)}/media`
    : null;
  const rangeReady = inPoint !== null && outPoint !== null && outPoint > inPoint;
  const rangeLabel = rangeReady
    ? `${fmt(inPoint)} → ${fmt(outPoint)} · ${(outPoint - inPoint).toFixed(1)} s`
    : "Belum ditandai";
  const recording = capture?.state === "recording";
  const activeLayout = LAYOUTS.find((item) => item.id === layout) || LAYOUTS[0];

  return (
    <main className={s.page}>
      <header className={s.header}>
        <div>
          <span className={s.eyebrow}>
            <span className={s.eyebrowDot} />
            Studio klip
          </span>
          <h1 className={s.title}>Rekaman Layar</h1>
          <p className={s.subtitle}>
            Rekam window browser langsung dari app, tandai bagian yang menarik, lalu render jadi klip
            9:16 dengan subtitle.
          </p>
        </div>
        <div className={s.headerRight}>
          <a className={s.backLink} href="/">
            <span aria-hidden="true">←</span> Beranda
          </a>
          <div className={s.headerMeta}>
            <span className={s.pill}>{items.length} rekaman</span>
            <span className={`${s.pill} ${s.pillStrong}`}>
              <span style={{ color: "#7fbd7f" }}>●</span>
              {recording ? `Merekam ${fmt(capture.elapsed)}` : "Siap merekam"}
            </span>
          </div>
        </div>
      </header>

      <section className={s.card}>
        <div className={s.cardPad}>
          <div className={s.capture}>
            <div className={s.captureLead}>
              <div className={s.captureIcon} aria-hidden="true">◉</div>
              <div>
                <div className={s.captureTitle}>Rekam window</div>
                <div className={s.captureText}>
                  Window tetap terekam walau tertutup window lain. Rekaman disimpan otomatis ke daftar
                  di bawah.
                </div>
              </div>
            </div>

            <div className={s.captureActions}>
              <button
                type="button"
                className={`${s.btn} ${s.btnSmall}`}
                onClick={loadWindows}
                disabled={windowsBusy || recording}
              >
                {windowsBusy ? "Membaca window…" : "Pilih window"}
              </button>

              {!recording && (
                <button
                  type="button"
                  className={`${s.btn} ${s.btnRecord}`}
                  onClick={startCapture}
                  disabled={!selectedWindow || captureBusy}
                >
                  {captureBusy ? (
                    "Memulai…"
                  ) : (
                    <>
                      <span className={s.btnDot} aria-hidden="true" />
                      Mulai rekam
                    </>
                  )}
                </button>
              )}

              {recording && (
                <>
                  <span className={s.recordingLine}>
                    <span className={s.recordDot} />
                    {capture.app ? `${capture.app} · ` : ""}
                    {capture.title} · {fmt(capture.elapsed)}
                  </span>
                  <button
                    type="button"
                    className={s.btn}
                    onClick={stopCapture}
                    disabled={captureBusy}
                  >
                    {captureBusy ? "Menyimpan…" : "Stop & simpan"}
                  </button>
                </>
              )}
            </div>

            {windows.length > 0 && (
              <div className={s.windowList}>
                {windows.map((item) => {
                  const active = selectedWindow?.id === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className={`${s.windowRow} ${active ? s.windowRowActive : ""}`}
                      onClick={() => setSelectedWindow(item)}
                      disabled={recording}
                    >
                      <span className={s.windowApp}>{item.app || "App"}</span>
                      <span className={s.windowName}>{item.title || "(tanpa judul)"}</span>
                      <span className={s.windowSize}>{item.width}×{item.height}</span>
                    </button>
                  );
                })}
              </div>
            )}

            {windowError && <div className={s.error}>{windowError}</div>}
            {captureError && <div className={s.error}>{captureError}</div>}
            {capture && !recording && capture.state === "stopped" && (
              <div className={s.cardHint}>
                Rekaman selesai · {capture.duration ? `${capture.duration} detik` : fmt(capture.elapsed)}
              </div>
            )}
          </div>
        </div>
      </section>

      {listError && <div className={s.error}>{listError}</div>}

      <div className={s.grid}>
        {/* daftar rekaman */}
        <section className={s.card}>
          <div className={s.cardHead}>
            <span className={s.cardTitle}>Rekaman</span>
            <button type="button" className={`${s.btn} ${s.btnSmall}`} onClick={loadList}>
              Muat ulang
            </button>
          </div>
          <div className={s.listScroll}>
            {items.length === 0 && !listError && (
              <div className={s.empty}>
                <span className={s.emptyIcon} aria-hidden="true">▢</span>
                Belum ada rekaman.
              </div>
            )}
            {items.map((item) => {
              const active = selected?.name === item.name;
              return (
                <button
                  key={item.name}
                  type="button"
                  className={`${s.item} ${active ? s.itemActive : ""}`}
                  onClick={() => choose(item)}
                >
                  <span className={s.itemTop}>
                    <span className={`${s.badge} ${item.source === "app" ? s.badgeApp : s.badgeObs}`}>
                      {item.source === "app" ? "App" : "Obs"}
                    </span>
                    <span className={s.itemName}>{item.name}</span>
                  </span>
                  <span className={s.itemMeta}>
                    {size(item.size)} · {new Date(item.modified * 1000).toLocaleString("id-ID")}
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        {/* pemutar + penanda */}
        <section className={s.card}>
          {!selected ? (
            <div className={s.empty} style={{ margin: 16 }}>
              <span className={s.emptyIcon} aria-hidden="true">▶</span>
              Pilih satu rekaman di kiri untuk mulai menandai klip.
            </div>
          ) : (
            <>
              <div className={s.playerHead}>
                <span className={s.playerName}>{selected.name}</span>
                <span className={s.cardHint}>{activeLayout.label}</span>
              </div>

              <div className={s.transport}>
                <button
                  type="button"
                  className={`${s.playButton} ${playing ? s.playButtonPlaying : ""}`}
                  onClick={togglePlay}
                  aria-label={playing ? "Jeda" : "Putar"}
                  title={playing ? "Jeda" : "Putar"}
                >
                  {playing ? "❚❚" : "▶"}
                </button>
                <div>
                  <div className={s.timecode}>{fmt(now)}</div>
                  <div className={s.timecodeSub}>dari {fmt(duration)}</div>
                </div>
                <div className={s.transportRight}>
                  <button type="button" className={s.btn} onClick={markIn}>IN</button>
                  <button type="button" className={s.btn} onClick={markOut}>OUT</button>
                </div>
              </div>

              <div className={s.videoWrap}>
                <video
                  key={selected.name}
                  ref={videoRef}
                  className={s.video}
                  src={mediaUrl}
                  controls
                  playsInline
                  onLoadedMetadata={onLoadedMetadata}
                  onPlay={() => setPlaying(true)}
                  onPause={() => setPlaying(false)}
                  onTimeUpdate={() => setNow(videoRef.current?.currentTime || 0)}
                />
              </div>

              <div className={s.scrubArea}>
                <input
                  className={s.scrub}
                  type="range"
                  min={0}
                  max={Math.max(duration, 1)}
                  step={0.1}
                  value={Math.min(now, duration)}
                  onChange={(e) => seekTo(Number(e.target.value))}
                />
                <div className={s.scrubLabels}>
                  <span>0:00</span>
                  <span>{fmt(duration)}</span>
                </div>

                <div className={s.markRow}>
                  <span className={`${s.rangeChip} ${rangeReady ? s.rangeChipSet : ""}`}>
                    {rangeReady ? "✓" : "—"} {rangeLabel}
                  </span>
                  <button
                    type="button"
                    className={s.btn}
                    onClick={renderClip}
                    disabled={busy || renderBusy || !rangeReady}
                  >
                    {busy ? "Memotong…" : "Potong mentah"}
                  </button>
                </div>

                <div className={s.markRow}>
                  <label className={s.audioShiftLabel}>
                    Geser audio (detik)
                    <input
                      className={s.audioShiftInput}
                      type="number"
                      step={0.05}
                      value={audioOffset}
                      onChange={(e) => setAudioOffset(Number(e.target.value) || 0)}
                    />
                  </label>
                  <button
                    type="button"
                    className={s.btn}
                    onClick={shiftAudio}
                    disabled={shiftBusy || !audioOffset}
                    title="Nilai positif menunda audio, negatif memajukannya. File baru dibuat di daftar rekaman."
                  >
                    {shiftBusy ? "Menggeser…" : "Simpan audio tergeser"}
                  </button>
                </div>

                {shiftResult && (
                  <div className={s.cardHint}>
                    Tersimpan · {shiftResult.name} (audio {shiftResult.offset > 0 ? "+" : ""}{shiftResult.offset}s)
                  </div>
                )}

                {error && <div className={s.error}>{error}</div>}

                {clip && (
                  <div style={{ marginTop: 14 }}>
                    <div className={s.cardHint}>Klip mentah siap · {clip.duration} detik</div>
                    <video
                      src={`${API}${clip.file}`}
                      controls
                      className={s.previewFrame}
                      style={{ marginTop: 8, maxHeight: 300 }}
                    />
                    <a
                      className={s.link}
                      href={`${API}${clip.file}`}
                      target="_blank"
                      rel="noreferrer"
                      style={{ display: "inline-block", marginTop: 8 }}
                    >
                      Buka file klip
                    </a>
                  </div>
                )}
              </div>
            </>
          )}
        </section>

        {/* pengaturan render + preview */}
        <div className={s.sideCol}>
          <section className={s.card}>
            <div className={s.cardHead}>
              <span className={s.cardTitle}>Render</span>
              <span className={s.cardHint}>9:16 · 1080×1920</span>
            </div>
            <div className={s.cardPad}>
              <div className={s.panel}>
                <div>
                  <div className={s.sectionLabel}>Layout</div>
                  <div className={s.layoutGrid}>
                    {LAYOUTS.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        className={`${s.layoutOption} ${layout === item.id ? s.layoutOptionActive : ""}`}
                        onClick={() => setLayout(item.id)}
                      >
                        <div className={s.layoutLabel}>{item.label}</div>
                        <div className={s.layoutHint}>{item.hint}</div>
                      </button>
                    ))}
                  </div>
                  {(layout === "media_share" || layout === "media_share_auto") && (
                    <div className={s.row} style={{ marginTop: 10 }}>
                      <GamingLayoutPanel
                        api={API}
                        mode="media"
                        sourceInfoUrl={
                          selected
                            ? `${API}/api/recording-info?name=${encodeURIComponent(selected.name)}`
                            : null
                        }
                        sourceFrameUrl={(t) =>
                          `${API}/api/recording-frame?name=${encodeURIComponent(selected.name)}&t=${t}&w=960`
                        }
                        duration={duration}
                        startTime={inPoint || 0}
                        srcAspect={sourceAspect}
                        value={mediaAreas}
                        onChange={setMediaAreas}
                      />
                      {layout === "media_share_auto" ? (
                        <>
                          <select
                            className={s.select}
                            value={planStep}
                            onChange={(e) => setPlanStep(Number(e.target.value))}
                            title="Seberapa sering posisi jendela diperiksa"
                          >
                            <option value={1}>Cek tiap 1 detik</option>
                            <option value={2}>Cek tiap 2 detik</option>
                            <option value={3}>Cek tiap 3 detik</option>
                          </select>
                          <button
                            type="button"
                            className={s.btn}
                            onClick={detectMediaAreas}
                            disabled={planBusy || !selected || !rangeReady || !mediaAreas}
                          >
                            {planBusy ? "Mendeteksi…" : "Deteksi area otomatis"}
                          </button>
                        </>
                      ) : null}
                      <div className={s.muted} style={{ flexBasis: "100%" }}>
                        {layout === "media_share_auto"
                          ? "Deteksi mengikuti rentang IN–OUT. Area reaksi tetap dipakai untuk semua segmen; area mediashare dipakai sebagai cadangan bila jendela tidak ditemukan."
                          : "Posisi jendela mediashare bisa berpindah selama live. Tandai IN/OUT pada rentang yang posisinya tetap, lalu atur areanya."}
                      </div>
                      {layout === "media_share_auto" && planBusy ? (
                        <div className={`${s.progressLine} ${s.muted}`} style={{ flexBasis: "100%" }}>
                          <span className={s.spinner} />
                          Menganalisis gerakan dan tepi jendela video…
                        </div>
                      ) : null}
                      {layout === "media_share_auto" && planFresh ? (
                        <div style={{ flexBasis: "100%", marginTop: 4 }}>
                          <div className={s.sectionLabel}>
                            {mediaPlan.segments.length} segmen area terdeteksi
                          </div>
                          <div className={s.muted}>
                            {mediaPlan.segments
                              .map(
                                (item) =>
                                  `${fmt(item.start + (inPoint || 0))}–${fmt(
                                    item.end + (inPoint || 0)
                                  )}${item.detected ? "" : " (area ditahan)"}`
                              )
                              .join(" · ")}
                          </div>
                          <div className={s.mediaPlanGrid}>
                            {mediaPlan.previews.map((item) => (
                              <figure key={item.t} className={s.mediaPlanFrame}>
                                <img src={item.image} alt={`Pratinjau area pada ${fmt(item.t)}`} />
                                <figcaption>{fmt(item.t + (inPoint || 0))}</figcaption>
                              </figure>
                            ))}
                          </div>
                        </div>
                      ) : null}
                      {layout === "media_share_auto" && planError ? (
                        <div className={s.error} style={{ flexBasis: "100%" }}>{planError}</div>
                      ) : null}
                      {layout === "media_share_auto" && !planFresh && !planBusy && !planError ? (
                        <div className={s.muted} style={{ flexBasis: "100%" }}>
                          Belum dideteksi. Render tetap bisa dijalankan; backend akan mendeteksi area
                          saat render.
                        </div>
                      ) : null}
                    </div>
                  )}
                  {layout === "gaming_custom" && (
                    <div className={s.row} style={{ marginTop: 10 }}>
                      <GamingLayoutPanel
                        api={API}
                        sourceInfoUrl={
                          selected
                            ? `${API}/api/recording-info?name=${encodeURIComponent(selected.name)}`
                            : null
                        }
                        sourceFrameUrl={(t) =>
                          `${API}/api/recording-frame?name=${encodeURIComponent(selected.name)}&t=${t}&w=960`
                        }
                        duration={duration}
                        startTime={inPoint || 0}
                        srcAspect={sourceAspect}
                        value={gaming}
                        onChange={setGaming}
                      />
                    </div>
                  )}
                </div>

                <div>
                  <div className={s.sectionLabel}>Subtitle</div>
                  <div className={s.row}>
                    <label className={`${s.check} ${captionOn ? s.checkOn : ""}`}>
                      <input
                        type="checkbox"
                        checked={captionOn}
                        onChange={(e) => setCaptionOn(e.target.checked)}
                      />
                      Aktif
                    </label>
                    <select
                      className={s.select}
                      value={captionTemplate}
                      onChange={(e) => setCaptionTemplate(e.target.value)}
                      disabled={!captionOn}
                    >
                      {CAPTION_TEMPLATES.map((item) => (
                        <option key={item.id} value={item.id}>{item.label}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <div className={s.sectionLabel}>Bahasa audio</div>
                  <select
                    className={s.select}
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                    style={{ width: "100%" }}
                  >
                    {LANGUAGE_OPTIONS.map((item) => (
                      <option key={item.value} value={item.value}>{item.label}</option>
                    ))}
                  </select>
                  <div className={s.muted} style={{ marginTop: 6 }}>
                    Pilih manual kalau hasil deteksi otomatis sering salah.
                  </div>
                </div>

                <div>
                  <div className={s.sectionLabel}>Watermark sumber</div>
                  <div className={s.row}>
                    <input
                      className={s.input}
                      type="text"
                      value={sourceLabel}
                      maxLength={60}
                      placeholder="Nama channel / sumber video"
                      onChange={(e) => setSourceLabel(e.target.value)}
                      style={{ flex: 1, minWidth: 0 }}
                    />
                    <label className={`${s.check} ${sourceIcon ? s.checkOn : ""}`}>
                      <input
                        type="checkbox"
                        checked={sourceIcon}
                        onChange={(e) => setSourceIcon(e.target.checked)}
                        disabled={!sourceLabel.trim()}
                      />
                      Ikon
                    </label>
                  </div>
                  <div className={s.muted} style={{ marginTop: 6 }}>
                    Tampil di tengah atas. Kosongkan untuk tanpa watermark.
                  </div>
                </div>

                <div>
                  <div className={s.sectionLabel}>Output</div>
                  <label className={`${s.check} ${saveCopy ? s.checkOn : ""}`}>
                    <input
                      type="checkbox"
                      checked={saveCopy}
                      onChange={(e) => setSaveCopy(e.target.checked)}
                    />
                    Simpan ke folder output
                  </label>
                  <div className={s.muted} style={{ marginTop: 6 }}>
                    Tanpa centang, klip hanya tersimpan di folder render aplikasi.
                  </div>
                </div>

                <div className={s.renderRow}>
                  <button
                    type="button"
                    className={`${s.btn} ${s.btnPrimary}`}
                    onClick={renderStyled}
                    disabled={renderBusy || busy || !selected || !rangeReady}
                  >
                    {renderBusy ? "Merender…" : "Render klip"}
                  </button>
                  <button
                    type="button"
                    className={s.btn}
                    onClick={() => setPreviewOpen(true)}
                    disabled={!rendered}
                  >
                    Lihat preview
                  </button>
                  {renderBusy ? (
                    <span className={s.progressLine}>
                      <span className={s.spinner} />
                      Memotong, transkripsi, merender…
                    </span>
                  ) : (
                    <span className={s.cardHint}>Bisa beberapa menit untuk klip panjang.</span>
                  )}
                </div>
              </div>
            </div>
          </section>

        </div>
      </div>

      {previewOpen && rendered && (
        <div
          className={s.modalOverlay}
          role="dialog"
          aria-modal="true"
          aria-label="Preview hasil render"
          onClick={(e) => {
            if (e.target === e.currentTarget) setPreviewOpen(false);
          }}
        >
          <div className={s.modal} ref={modalRef}>
            <div className={s.modalHead}>
              <div>
                <div className={s.cardTitle}>Preview render</div>
                <div className={s.cardHint}>
                  {rendered.duration} detik · 1080×1920
                  {rendered.language ? ` · bahasa ${rendered.language}` : ""}
                  {rendered.segment_count ? ` · ${rendered.segment_count} segmen` : ""}
                </div>
              </div>
              <button
                type="button"
                className={s.modalClose}
                onClick={() => setPreviewOpen(false)}
                aria-label="Tutup preview"
              >
                ✕
              </button>
            </div>

            <div className={s.modalBody}>
              <video
                className={s.modalVideo}
                src={`${API}${rendered.file}`}
                controls
                playsInline
              />
            </div>

            <div className={s.modalFoot}>
              {error ? <div className={s.error} style={{ marginTop: 0, flexBasis: "100%" }}>{error}</div> : null}
              {rendered.saved_path ? (
                <div className={s.savedPath} style={{ marginTop: 0 }}>
                  Tersimpan · {rendered.saved_path}
                </div>
              ) : (
                <div className={s.muted}>Belum disalin ke folder output.</div>
              )}
              <div className={s.row}>
                <a
                  className={s.btn}
                  href={`${API}${rendered.file}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  Buka file
                </a>
                <button
                  type="button"
                  className={s.btn}
                  onClick={saveExisting}
                  disabled={saving || Boolean(rendered.saved_path)}
                >
                  {rendered.saved_path
                    ? "Sudah tersimpan"
                    : saving
                      ? "Menyimpan…"
                      : "Simpan ke folder"}
                </button>
                <button
                  type="button"
                  className={`${s.btn} ${s.btnPrimary}`}
                  onClick={() => setPreviewOpen(false)}
                >
                  Tutup
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
