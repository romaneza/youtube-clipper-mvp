"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  MIN_CLIP_SECONDS,
  MODES,
  RENDER_MODES,
  SENSITIVITIES,
  adjustBoundary,
  bandLabel,
  buildDiagnosticReport,
  buildRenderPayload,
  categoryCounts,
  categoryMeta,
  confidenceLabel,
  describeScoreboard,
  fewClipsHint,
  fetchResult,
  filterEvents,
  fmtDuration,
  fmtTime,
  frameUrl,
  initialSelection,
  makeManualEvent,
  mergeEvents,
  parseTimeInput,
  percentToRect,
  pollStatus,
  progressPercent,
  reanalyzeJob,
  rescoreJob,
  rectToPercent,
  renderSummary,
  runRenderQueue,
  saveScoreboard,
  selectTop,
  setBoundary,
  sortEvents,
  stageLabel,
  timelinePoints,
  toggleInSet,
  withReplay,
} from "../footballLogic";

const API = String.fromCharCode(
  104,116,116,112,58,47,47,49,50,55,46,48,46,48,46,49,58,56,48,48,48
);

const INK = "#e8eaf0";
const MUTED = "#9aa3b5";
const LINE = "#272b37";
const card = { background: "#12151d", border: `1px solid ${LINE}`, borderRadius: 14, padding: 18, marginBottom: 16 };
const btn = {
  background: "#1b1f29", color: INK, border: "1px solid #353a48", borderRadius: 8,
  padding: "7px 12px", fontSize: 12.5, fontWeight: 650, cursor: "pointer",
};
const primaryBtn = {
  background: "#e0554f", color: "#fff", border: "1px solid #e0554f", borderRadius: 10,
  padding: "11px 16px", fontSize: 14, fontWeight: 800, cursor: "pointer", width: "100%",
};
const input = { background: "#0e121b", color: INK, border: "1px solid #353a48", borderRadius: 8, padding: "6px 8px", fontSize: 13 };
const COMPONENT_LABELS = { E: "Penting", A: "Aksi", C: "Sorak/komentar", V: "Terlihat jelas", R: "Reaksi", Q: "Konteks" };

function Bar({ value, color = "#e0554f" }) {
  return (
    <div style={{ background: "#0e121b", borderRadius: 4, height: 6, width: "100%" }}>
      <div style={{ width: `${Math.min(Math.max(value, 0), 100)}%`, background: color, height: 6, borderRadius: 4 }} />
    </div>
  );
}

// Penggeser rentang klip di atas durasi penuh video: geser kedua ujung atau seluruh rentang.
function ClipScrubber({ duration, start, end, onChange, previewT, onPreview, marks = [] }) {
  const trackRef = useRef(null);
  const dragRef = useRef(null);
  const [dragging, setDragging] = useState("");
  const total = Math.max(1, Number(duration) || 1);
  const s = Math.min(Math.max(Number(start) || 0, 0), Math.max(0, total - MIN_CLIP_SECONDS));
  const e = Math.max(Math.min(Number(end) || 0, total), s + MIN_CLIP_SECONDS);
  const pct = (t) => Math.min(100, Math.max(0, ((Number(t) || 0) / total) * 100));
  const closeHandles = pct(e) - pct(s) < 2.2;   // rentang sempit: ujung mulai & akhir ditumpuk atas-bawah

  function timeAt(clientX) {
    const el = trackRef.current;
    if (!el) return 0;
    const box = el.getBoundingClientRect();
    return Math.min(total, Math.max(0, ((clientX - box.left) / Math.max(1, box.width)) * total));
  }

  function begin(mode, event) {
    event.preventDefault();
    event.stopPropagation();
    dragRef.current = { mode, grab: timeAt(event.clientX) - (mode === "move" ? s : 0) };
    setDragging(mode);
    try { event.currentTarget.setPointerCapture?.(event.pointerId); } catch { /* pointer sudah lepas */ }
  }

  function move(event) {
    const drag = dragRef.current;
    if (!drag) return;
    const t = timeAt(event.clientX);
    if (drag.mode === "start") onChange({ start: Math.min(t, e - MIN_CLIP_SECONDS), end: e });
    else if (drag.mode === "end") onChange({ start: s, end: Math.max(t, s + MIN_CLIP_SECONDS) });
    else {
      const width = e - s;
      const next = Math.min(Math.max(0, t - drag.grab), Math.max(0, total - width));
      onChange({ start: next, end: next + width });
    }
  }

  function finish(event) {
    dragRef.current = null;
    setDragging("");
    try { event.currentTarget.releasePointerCapture?.(event.pointerId); } catch { /* pointer sudah lepas */ }
  }

  const ticks = Array.from({ length: 6 }, (_, i) => (total * i) / 5);
  return (
    <div>
      <div
        ref={trackRef}
        role="group"
        aria-label="Penggeser rentang klip pada seluruh video"
        onPointerDown={(event) => onPreview?.(timeAt(event.clientX))}
        style={{
          position: "relative", height: 58, borderRadius: 9, cursor: "crosshair", touchAction: "none",
          background: "repeating-linear-gradient(90deg,#0e121b 0 9px,#111624 9px 10px)",
          border: `1px solid ${LINE}`, overflow: "hidden", userSelect: "none",
        }}
      >
        {ticks.map((t) => (
          <div key={t} style={{ position: "absolute", left: `${pct(t)}%`, top: 0, bottom: 0, borderLeft: "1px solid rgba(255,255,255,0.06)" }} />
        ))}

        {marks.map((ev) => {
          const meta = categoryMeta(ev.category);
          return (
            <button
              key={ev.id}
              type="button"
              title={`${meta.label} ${fmtTime(ev.time)} — klik untuk memindahkan rentang ke momen ini`}
              onPointerDown={(event) => {
                event.stopPropagation();
                onPreview?.(ev.time);
                const width = Math.max(MIN_CLIP_SECONDS, e - s);       // pertahankan lebar rentang, geser ke momen
                const lead = Math.min(width * 0.3, Math.max(0, ev.time));
                const next = Math.min(Math.max(0, ev.time - lead), Math.max(0, total - width));
                onChange({ start: next, end: next + width });
              }}
              style={{
                position: "absolute", left: `${pct(ev.time)}%`, top: 3, bottom: 3, width: 3, padding: 0,
                transform: "translateX(-50%)", background: meta.color, border: 0, borderRadius: 2, cursor: "pointer", zIndex: 3,
              }}
            />
          );
        })}

        <div
          onPointerDown={(event) => begin("move", event)}
          onPointerMove={move}
          onPointerUp={finish}
          onPointerCancel={finish}
          title="Geser untuk memindahkan seluruh rentang"
          style={{
            position: "absolute", left: `${pct(s)}%`, width: `${Math.max(0.5, pct(e) - pct(s))}%`, top: 0, bottom: 0,
            background: "rgba(224,85,79,0.22)", borderLeft: "1px solid #e0554f", borderRight: "1px solid #e0554f",
            cursor: dragging === "move" ? "grabbing" : "grab", zIndex: 2,
          }}
        />

        <div style={{ position: "absolute", left: `${pct(previewT)}%`, top: 0, bottom: 0, width: 1, background: "#ffffff", opacity: 0.75, zIndex: 4, pointerEvents: "none" }} />

        {["start", "end"].map((mode) => {
          const t = mode === "start" ? s : e;
          return (
            <button
              key={mode}
              type="button"
              aria-label={mode === "start" ? "Geser waktu mulai" : "Geser waktu akhir"}
              onPointerDown={(event) => begin(mode, event)}
              onPointerMove={move}
              onPointerUp={finish}
              onPointerCancel={finish}
              style={{
                position: "absolute", left: `${pct(t)}%`,
                top: closeHandles ? (mode === "start" ? 0 : "50%") : 0,
                height: closeHandles ? "50%" : "100%",
                width: 13, transform: "translateX(-50%)",
                background: "#e0554f", border: 0, borderRadius: 4, padding: 0, zIndex: 5,
                cursor: "ew-resize", touchAction: "none", boxShadow: "0 0 0 1px rgba(0,0,0,0.4)",
              }}
            >
              <span style={{ display: "block", width: 2, height: closeHandles ? 8 : 18, margin: "0 auto", background: "rgba(0,0,0,0.35)", borderRadius: 1 }} />
            </button>
          );
        })}
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", color: MUTED, fontSize: 11, marginTop: 4 }}>
        {ticks.map((t) => <span key={t}>{fmtTime(t)}</span>)}
      </div>
    </div>
  );
}

export default function FootballPage() {
  const [jobId, setJobId] = useState("");
  const [status, setStatus] = useState(null);
  const [result, setResult] = useState(null);
  const [fatal, setFatal] = useState("");

  const [selected, setSelected] = useState(new Set());
  const [ranges, setRanges] = useState({});
  const [minScore, setMinScore] = useState(0);
  const [categories, setCategories] = useState(new Set());
  const [onlyReview, setOnlyReview] = useState(false);
  const [sortKey, setSortKey] = useState("time");
  const [previewId, setPreviewId] = useState(null);
  const [openDetail, setOpenDetail] = useState(new Set());

  const [renderMode, setRenderMode] = useState("vertical_blur");
  const [pin, setPin] = useState(true);
  const [focus, setFocus] = useState("center");
  const [copyChoice, setCopyChoice] = useState("default");
  const [queue, setQueue] = useState({});
  const [rendering, setRendering] = useState(false);
  const [highlightBusy, setHighlightBusy] = useState(false);
  const [highlightResult, setHighlightResult] = useState(null);

  const [sbPct, setSbPct] = useState(null);
  const [sbApplied, setSbApplied] = useState(null);
  const [sbMsg, setSbMsg] = useState("");
  const [sbBusy, setSbBusy] = useState(false);
  const [previewT, setPreviewT] = useState(60);

  const [manual, setManual] = useState([]);
  const [manualRange, setManualRange] = useState({ start: 0, end: 30 });
  const [manualText, setManualText] = useState({ start: "0:00", end: "0:30" });
  const [manualPreview, setManualPreview] = useState(0);
  const [manualVideo, setManualVideo] = useState(false);
  const manualVideoRef = useRef(null);
  const [adj, setAdj] = useState({ sensitivity: "normal", mode: "balanced", maxClips: 12 });
  const [adjBusy, setAdjBusy] = useState(false);
  const [adjMsg, setAdjMsg] = useState("");
  const [manualMsg, setManualMsg] = useState("");
  const [copied, setCopied] = useState("");
  const [outputSettings, setOutputSettings] = useState({ output_dir: "", save_copy: false, suggested_dir: "" });
  const [outputDirInput, setOutputDirInput] = useState("");
  const [outputBusy, setOutputBusy] = useState(false);
  const [outputMsg, setOutputMsg] = useState({ ok: true, text: "" });

  const cancelRef = useRef(false);
  const manualCounter = useRef(0);

  function applyResult(data) {
    setResult(data);
    setSelected(initialSelection(data.events));
    setRanges(Object.fromEntries((data.events || []).map((e) => [e.id, { start: e.start, end: e.end }])));
    const pct = rectToPercent(data.scoreboard && data.scoreboard.rect);
    setSbPct(pct);
    setSbApplied(pct);
    setPreviewT(data.events && data.events.length ? Math.round(data.events[0].time) : 60);
    setQueue({});
    setManual([]);
    const total = Number((data.source || {}).duration) || 0;
    const pool = data.events || [];
    const anchor = pool.find((e) => e.selected && e.category === "goal") || pool.find((e) => e.selected) || pool[0];
    const anchorTime = anchor ? Number(anchor.time) || 0 : 0;
    const width = Math.min(120, total || 120);
    const start = Math.max(0, Math.min(anchorTime - 30, Math.max(0, (total || width) - width)));
    const end = Math.min(total || start + width, start + width);
    setManualRange({ start, end });
    setManualText({ start: fmtTime(start), end: fmtTime(end) });
    setManualPreview(anchorTime);
    const st = data.settings || {};
    setAdj({ sensitivity: st.sensitivity || "normal", mode: st.mode || "balanced", maxClips: st.max_clips || 12 });
  }

  // Jaga teks mm:ss dan detik tetap sinkron saat penggeser digeser.
  function setManualWindow(next) {
    const total = duration || 0;
    let start = Math.max(0, Number(next.start) || 0);
    let end = Math.max(start + MIN_CLIP_SECONDS, Number(next.end) || 0);
    if (total) {
      start = Math.min(start, Math.max(0, total - MIN_CLIP_SECONDS));
      end = Math.min(end, total);
    }
    const range = { start: Math.round(start * 100) / 100, end: Math.round(end * 100) / 100 };
    setManualRange(range);
    setManualText({ start: fmtTime(range.start), end: fmtTime(range.end) });
  }

  function updateManualText(field, value) {
    setManualText((t) => ({ ...t, [field]: value }));
    const v = parseTimeInput(value);
    if (Number.isFinite(v)) setManualWindow(setBoundary(manualRange, field, v, duration));
  }

  async function follow(id) {
    cancelRef.current = false;
    setFatal("");
    setResult(null);
    try {
      const final = await pollStatus({
        api: API, jobId: id, fetchImpl: (...a) => fetch(...a), onStatus: setStatus, cancelled: () => cancelRef.current,
      });
      if (!final || cancelRef.current) return;
      if (final.state === "done") applyResult(await fetchResult(API, id, (...a) => fetch(...a)));
    } catch (err) {
      setFatal(err.message || "Tidak dapat terhubung ke backend.");
    }
  }

  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("job_id");
    if (!id) {
      setFatal("Tidak ada proyek yang dipilih. Mulai analisis dari halaman utama.");
      return undefined;
    }
    setJobId(id);
    follow(id);
    return () => {
      cancelRef.current = true;
    };
  }, []);

  // pratinjau papan skor: tunggu sebentar setelah pengguna selesai mengetik
  useEffect(() => {
    if (!sbPct) return undefined;
    const timer = setTimeout(() => setSbApplied(sbPct), 450);
    return () => clearTimeout(timer);
  }, [sbPct]);

  // folder simpan (dipakai backend saat menyalin hasil render)
  useEffect(() => {
    let alive = true;
    fetch(`${API}/api/output-settings`, { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((json) => {
        if (!alive || !json) return;
        setOutputSettings(json);
        setOutputDirInput(json.output_dir || "");
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  async function callOutputApi(path, body) {
    setOutputBusy(true);
    setOutputMsg({ ok: true, text: "" });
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
      setOutputMsg({ ok: false, text: err.message || "Permintaan gagal." });
      return null;
    } finally {
      setOutputBusy(false);
    }
  }

  function applyOutputSettings(json) {
    setOutputSettings(json);
    setOutputDirInput(json.output_dir || "");
  }

  async function saveOutputDir() {
    const json = await callOutputApi("/api/output-settings", { output_dir: outputDirInput.trim() });
    if (json) {
      applyOutputSettings(json);
      setOutputMsg({ ok: true, text: json.output_dir ? "Folder simpan diperbarui." : "Folder simpan dikosongkan." });
    }
  }

  async function pickOutputFolder() {
    const json = await callOutputApi("/api/output-settings/pick-folder");
    if (json && !json.cancelled) {
      applyOutputSettings(json);
      setOutputMsg({ ok: true, text: "Folder dipilih." });
    }
  }

  async function toggleSaveCopy() {
    if (!outputSettings.output_dir) {
      setOutputMsg({ ok: false, text: "Atur folder simpan dulu." });
      return;
    }
    const json = await callOutputApi("/api/output-settings", { save_copy: !outputSettings.save_copy });
    if (json) applyOutputSettings(json);
  }

  async function openOutputFolder() {
    const json = await callOutputApi("/api/output-settings/open");
    if (json) setOutputMsg({ ok: true, text: "Folder dibuka." });
  }

  async function reanalyze(patch) {
    try {
      setFatal("");
      await reanalyzeJob({ api: API, jobId, settings: patch || {}, fetchImpl: (...a) => fetch(...a) });
      setStatus({ state: "queued", stage: "queued", progress: 0, message: "Menunggu giliran…" });
      follow(jobId);
    } catch (err) {
      setFatal(err.message);
    }
  }

  async function updateScoreboard(redetect) {
    setSbBusy(true);
    setSbMsg("");
    try {
      const rect = redetect ? null : percentToRect(sbPct || {});
      if (!redetect && !rect) throw new Error("Isi X, Y, lebar, dan tinggi dengan angka.");
      const sb = await saveScoreboard({ api: API, jobId, rect, redetect, fetchImpl: (...a) => fetch(...a) });
      setResult((r) => ({ ...r, scoreboard: { ...(r.scoreboard || {}), ...sb } }));
      const pct = rectToPercent(sb.rect);
      setSbPct(pct);
      setSbApplied(pct);
      setSbMsg(redetect ? (sb.found ? "Papan skor terdeteksi ulang." : "Papan skor tidak ditemukan.") : "Area papan skor disimpan.");
    } catch (err) {
      setSbMsg(err.message);
    } finally {
      setSbBusy(false);
    }
  }

  // Hitung ulang seleksi dari sinyal tersimpan (instan, tanpa memindai video). Klip manual dipertahankan.
  async function applyAdjust(patch) {
    setAdjBusy(true);
    setAdjMsg("");
    try {
      const data = await rescoreJob({ api: API, jobId, patch, fetchImpl: (...a) => fetch(...a) });
      setResult(data);
      setSelected((prev) => new Set([...initialSelection(data.events), ...manual.filter((m) => prev.has(m.id)).map((m) => m.id)]));
      setRanges((prev) => ({
        ...Object.fromEntries(manual.map((m) => [m.id, prev[m.id] || { start: m.start, end: m.end }])),
        ...Object.fromEntries((data.events || []).map((e) => [e.id, { start: e.start, end: e.end }])),
      }));
      setQueue({});
      const st = data.settings || {};
      setAdj({ sensitivity: st.sensitivity || "normal", mode: st.mode || "balanced", maxClips: st.max_clips || 12 });
      setAdjMsg(`${data.stats.selected} klip terpilih dari ${data.stats.candidates} kandidat.`);
    } catch (err) {
      setAdjMsg(err.message);
    } finally {
      setAdjBusy(false);
    }
  }

  function addManual() {
    try {
      const { start, end } = manualRange;
      if (!(end - start >= MIN_CLIP_SECONDS)) throw new Error(`Klip minimal ${MIN_CLIP_SECONDS} detik (akhir harus setelah mulai).`);
      manualCounter.current += 1;
      const ev = makeManualEvent(`manual-${manualCounter.current}`, String(start), String(end), duration);
      setManual((list) => [...list, ev]);
      setSelected((sel) => new Set([...sel, ev.id]));
      setRanges((r) => ({ ...r, [ev.id]: { start: ev.start, end: ev.end } }));
      setManualMsg(`Klip manual ditambahkan (${fmtTime(ev.start)}–${fmtTime(ev.end)}).`);
    } catch (err) {
      setManualMsg(err.message);
    }
  }

  function removeManual(id) {
    setManual((list) => list.filter((m) => m.id !== id));
    setSelected((sel) => { const next = new Set(sel); next.delete(id); return next; });
  }

  async function copyReport() {
    const text = buildDiagnosticReport(result);
    try {
      await navigator.clipboard.writeText(text);
      setCopied("Laporan disalin. Tempel ke chat.");
    } catch {
      setCopied("Tidak bisa menyalin otomatis. Pilih semua teks di kotak lalu salin manual.");
    }
  }

  async function renderSelected() {
    const chosen = sortEvents(events.filter((e) => selected.has(e.id)), "time");
    if (!chosen.length) return;
    setRendering(true);
    const items = chosen.map((ev) => ({
      key: ev.id,
      payload: {
        ...buildRenderPayload(jobId, ev, ranges[ev.id] || { start: ev.start, end: ev.end }, { mode: renderMode, pinScoreboard: pin, focus }),
        ...(copyChoice === "default" ? {} : { save_copy: copyChoice === "yes" }),
      },
    }));
    await runRenderQueue({
      api: API, items, fetchImpl: (...a) => fetch(...a),
      onUpdate: (key, value) => setQueue((q) => ({ ...q, [key]: { ...(q[key] || {}), ...value } })),
    });
    setRendering(false);
  }

  async function renderMatchHighlight() {
    setHighlightBusy(true);
    setHighlightResult(null);
    try {
      const res = await fetch(`${API}/api/football/match-highlight`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: jobId, max_clips: 40 }),
      });
      const json = await res.json().catch(() => null);
      if (!res.ok) throw new Error((json && (json.detail || json.message)) || `Gagal membuat highlight (HTTP ${res.status}).`);
      setHighlightResult({ url: `${API}${json.file}`, clips: json.clips, duration: json.duration,
        hasGoals: json.ranges.some((r) => (r.categories || []).includes("goal")),
        whistles: (json.ranges || []).flatMap((r) => r.categories || []).filter((c) => c === "kickoff" || c === "fulltime") });
    } catch (err) {
      setHighlightResult({ error: err.message || "Gagal membuat highlight." });
    } finally {
      setHighlightBusy(false);
    }
  }

  const events = result ? mergeEvents(result.events, manual) : [];
  const visible = useMemo(
    () => sortEvents(filterEvents(events, { minScore, categories, onlyReview }), sortKey),
    [result, manual, minScore, categories, onlyReview, sortKey]
  );
  const counts = useMemo(() => categoryCounts(events), [result, manual]);
  const hint = fewClipsHint(result);
  const duration = result ? result.source.duration : 0;
  const sbInfo = describeScoreboard(result && result.scoreboard);
  const queueItems = Object.entries(queue).map(([key, v]) => ({ key, ...v }));
  const summary = renderSummary(queueItems);
  const selectedCount = events.filter((e) => selected.has(e.id)).length;

  function move(ev, field, delta) {
    setRanges((r) => ({ ...r, [ev.id]: adjustBoundary(r[ev.id] || { start: ev.start, end: ev.end }, field, delta, duration) }));
  }

  // ------------------------------------------------------------------ layar progres / galat
  const running = status && !(status.state === "done" || status.state === "error");
  if (!result) {
    return (
      <main style={{ maxWidth: 760, margin: "0 auto", padding: "48px 20px", color: INK }}>
        <a href="/" className="footballBack" aria-label="Kembali ke beranda">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M19 12H5" /><path d="m12 19-7-7 7-7" />
          </svg>
          Beranda
        </a>
        <h1 style={{ fontSize: 26, margin: "18px 0 6px" }}>⚽ Football Highlights</h1>
        {fatal && (
          <div className="errorMessage" role="alert" style={{ marginTop: 16 }}>
            {fatal}
            {jobId && (
              <div style={{ marginTop: 10 }}>
                <button type="button" style={btn} onClick={() => follow(jobId)}>Coba muat lagi</button>
              </div>
            )}
          </div>
        )}
        {status && status.state === "error" && (
          <div className="errorMessage" role="alert" style={{ marginTop: 16 }}>
            <strong>Analisis gagal.</strong> {status.error}
            <div style={{ marginTop: 10 }}>
              <button type="button" style={btn} onClick={() => reanalyze({})}>↻ Coba analisis ulang</button>
            </div>
          </div>
        )}
        {running && (
          <div style={{ ...card, marginTop: 24 }}>
            <div style={{ fontSize: 15, fontWeight: 700 }}>{stageLabel(status.stage)}…</div>
            <div style={{ color: MUTED, fontSize: 12.5, margin: "4px 0 12px" }}>{status.message}</div>
            <div className="progressTrack"><div className="progressBar" style={{ width: `${progressPercent(status)}%` }} /></div>
            <div style={{ color: MUTED, fontSize: 12.5, marginTop: 10, lineHeight: 1.55 }}>
              {progressPercent(status)}% · Analisis berjalan di backend. Kamu boleh menutup halaman ini lalu membukanya lagi dari
              “Proyek football sebelumnya” di halaman utama. Pertandingan penuh bisa memakan waktu belasan menit.
            </div>
          </div>
        )}
        {!status && !fatal && <div style={{ color: MUTED, marginTop: 24 }}>Memuat…</div>}
      </main>
    );
  }

  // ------------------------------------------------------------------ hasil
  const hasBoard = Boolean(result.scoreboard && result.scoreboard.found && result.scoreboard.rect);
  const rectForPreview = sbApplied ? percentToRect(sbApplied) : null;
  return (
    <main className="footballShell" style={{ color: INK }}>
      <header className="footballHead">
        <div className="footballHeadBar">
          <span className="footballEyebrow">Football highlights</span>
          <a href="/" className="footballBack" aria-label="Kembali ke beranda">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M19 12H5" /><path d="m12 19-7-7 7-7" />
            </svg>
            Beranda
          </a>
        </div>
        <div className="footballTitleRow">
          <span className="footballBall" aria-hidden="true">⚽</span>
          <div style={{ minWidth: 0 }}>
            <h1 className="footballTitle">{result.source.title || "Football Highlights"}</h1>
            <div className="footballMeta">
              {fmtDuration(result.source.duration)} · {result.stats.candidates} kandidat · {result.stats.selected} terpilih otomatis · mode “{result.settings.mode}” · diproses {fmtDuration(result.stats.seconds)}
            </div>
          </div>
        </div>
      </header>

      <div className="footballCols">
        <div className="footballCol" aria-label="Hasil analisis dan pengaturan deteksi">
      {result.notice && <div style={{ ...card, padding: 12, fontSize: 13 }}>{result.notice}</div>}
      {(result.notes || []).map((note) => (
        <div key={note} role="status" style={{ background: "rgba(255,193,7,0.12)", border: "1px solid rgba(255,193,7,0.45)", borderRadius: 10, padding: "8px 12px", fontSize: 12.5, marginBottom: 8 }}>⚠ {note}</div>
      ))}
      {fatal && <div className="errorMessage" role="alert">{fatal}</div>}

      {hint && (
        <section role="status" style={{ ...card, borderColor: "rgba(255,193,7,0.5)" }}>
          <div style={{ fontWeight: 700 }}>Hanya {hint.selected} klip terpilih. Beberapa hal yang bisa dicoba:</div>
          <ul style={{ margin: "8px 0 12px", paddingLeft: 18, color: MUTED, fontSize: 13, lineHeight: 1.6 }}>
            {hint.tips.map((tip) => <li key={tip}>{tip}</li>)}
          </ul>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" style={btn} disabled={adjBusy} onClick={() => applyAdjust({ sensitivity: "high", mode: "many" })}>⚡ Sensitivitas Tinggi + mode Banyak (instan)</button>
            <button type="button" style={btn} onClick={() => reanalyze({ commentary: true, commentary_scope: "full", sensitivity: "high" })}>↻ Analisis ulang: komentator seluruh pertandingan</button>
          </div>
        </section>
      )}

      {/* penyesuaian deteksi (instan) */}
      <section style={card}>
        <div style={{ fontWeight: 700 }}>Penyesuaian deteksi <span style={{ color: MUTED, fontWeight: 400, fontSize: 12.5 }}>— dihitung ulang dalam hitungan detik, tanpa memindai video</span></div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "10px 0 12px" }}>
          {SENSITIVITIES.map((x) => (
            <button
              key={x.id} type="button" aria-pressed={adj.sensitivity === x.id} title={x.hint} disabled={adjBusy}
              onClick={() => setAdj((a) => ({ ...a, sensitivity: x.id }))}
              style={{ ...btn, padding: "8px 14px", borderColor: adj.sensitivity === x.id ? "#e0554f" : "#353a48", background: adj.sensitivity === x.id ? "#262d3d" : "#11141c" }}
            >
              {x.label}
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label style={{ display: "grid", gap: 5, fontSize: 11.5, fontWeight: 700, color: MUTED }}>
            Mode seleksi
            <select value={adj.mode} disabled={adjBusy} onChange={(e) => { const v = e.target.value; setAdj((a) => ({ ...a, mode: v })); }} style={{ ...input, minWidth: 158 }}>
              {MODES.map((m) => <option key={m.id} value={m.id}>Mode {m.label}</option>)}
            </select>
          </label>
          <label style={{ display: "grid", gap: 5, fontSize: 11.5, fontWeight: 700, color: MUTED }}>
            Maks. klip: <span style={{ color: INK }}>{adj.maxClips}</span>
            <input type="range" min={1} max={30} value={adj.maxClips} disabled={adjBusy} onChange={(e) => { const v = Number(e.target.value); setAdj((a) => ({ ...a, maxClips: v })); }} style={{ width: 180, accentColor: "#e0554f" }} />
          </label>
          <button
            type="button" disabled={adjBusy} onClick={() => applyAdjust({ sensitivity: adj.sensitivity, mode: adj.mode, max_clips: adj.maxClips })}
            style={{ ...btn, minHeight: 34, padding: "8px 16px", background: "#e8eaf0", color: "#0e121b", borderColor: "#e8eaf0", fontWeight: 800 }}
          >
            {adjBusy ? "Menghitung…" : "Hitung ulang sekarang"}
          </button>
        </div>
        <div style={{ color: MUTED, fontSize: 12.5 }}>{(SENSITIVITIES.find((x) => x.id === adj.sensitivity) || {}).hint}</div>
        {adjMsg && <div role="status" style={{ marginTop: 8, fontSize: 12.5 }}>{adjMsg}</div>}
      </section>

      {/* klip manual */}
      <section style={card}>
        <div style={{ fontWeight: 700 }}>✂️ Tambah klip manual</div>
        <div style={{ color: MUTED, fontSize: 12.5, margin: "4px 0 12px" }}>
          Geser ujung rentang atau badan rentang pada garis durasi penuh untuk mencari waktunya. Klik garis untuk memindahkan pratinjau;
          klik penanda berwarna untuk langsung memakai momen event. Klip manual ikut dirender seperti klip lain.
        </div>
        <ClipScrubber
          duration={duration}
          start={manualRange.start}
          end={manualRange.end}
          onChange={setManualWindow}
          previewT={manualPreview}
          onPreview={setManualPreview}
          jobId={jobId}
          marks={events}
        />
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "flex-start", marginTop: 12 }}>
          <img
            alt={`Pratinjau ${fmtTime(manualPreview)}`}
            src={frameUrl(API, jobId, manualPreview, 480)}
            style={{ width: 240, maxWidth: "100%", borderRadius: 8, background: "#0e121b", display: "block" }}
          />
          <div style={{ flex: "1 1 300px", minWidth: 260 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <label style={{ fontSize: 12, color: MUTED }}>
                Mulai
                <input
                  aria-label="Mulai klip manual" value={manualText.start}
                  onChange={(e) => updateManualText("start", e.target.value)}
                  style={{ ...input, display: "block", width: 110 }}
                />
              </label>
              <label style={{ fontSize: 12, color: MUTED }}>
                Akhir
                <input
                  aria-label="Akhir klip manual" value={manualText.end}
                  onChange={(e) => updateManualText("end", e.target.value)}
                  style={{ ...input, display: "block", width: 110 }}
                />
              </label>
              <span style={{ color: MUTED, fontSize: 12.5, alignSelf: "flex-end", paddingBottom: 6 }}>
                durasi {fmtDuration(manualRange.end - manualRange.start)}
              </span>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
              <button type="button" style={btn} onClick={() => setManualWindow(adjustBoundary(manualRange, "start", -5, duration))}>Mulai −5s</button>
              <button type="button" style={btn} onClick={() => setManualWindow(adjustBoundary(manualRange, "start", 5, duration))}>Mulai +5s</button>
              <button type="button" style={btn} onClick={() => setManualWindow(adjustBoundary(manualRange, "end", -5, duration))}>Akhir −5s</button>
              <button type="button" style={btn} onClick={() => setManualWindow(adjustBoundary(manualRange, "end", 5, duration))}>Akhir +5s</button>
              <button type="button" style={btn} onClick={() => setManualWindow({ start: Math.max(0, manualPreview - 5), end: manualPreview + 10 })}>
                Pakai momen pratinjau (−5/+10)
              </button>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 10 }}>
              <button type="button" style={btn} onClick={addManual}>+ Tambah klip</button>
              <button type="button" style={btn} onClick={() => setManualVideo((v) => !v)}>{manualVideo ? "Sembunyikan video penuh" : "▶ Putar video penuh"}</button>
              {manualMsg && <span role="status" style={{ fontSize: 12.5, color: MUTED }}>{manualMsg}</span>}
            </div>
          </div>
        </div>
        {manualVideo && (
          <div style={{ marginTop: 12 }}>
            <video
              ref={manualVideoRef} controls preload="metadata"
              src={`${API}/api/football/source/${encodeURIComponent(jobId)}`}
              onSeeked={(e) => setManualPreview(e.currentTarget.currentTime || 0)}
              style={{ width: "100%", maxWidth: 620, borderRadius: 8, background: "#000", display: "block" }}
            />
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
              <button type="button" style={btn} onClick={() => {
                const t = manualVideoRef.current ? manualVideoRef.current.currentTime : manualPreview;
                setManualPreview(t);
                setManualWindow(adjustBoundary(manualRange, "start", t - manualRange.start, duration));
              }}>Set mulai dari posisi video</button>
              <button type="button" style={btn} onClick={() => {
                const t = manualVideoRef.current ? manualVideoRef.current.currentTime : manualPreview;
                setManualPreview(t);
                setManualWindow(adjustBoundary(manualRange, "end", t - manualRange.end, duration));
              }}>Set akhir dari posisi video</button>
              <span style={{ color: MUTED, fontSize: 12.5, alignSelf: "center" }}>Gunakan tombol putar/geser video untuk menemukan momen, lalu tandai mulai dan akhir.</span>
            </div>
          </div>
        )}
      </section>

      {/* garis waktu */}
      <section style={card}>
        <div style={{ fontWeight: 700, marginBottom: 8 }}>Garis waktu pertandingan</div>
        <div style={{ position: "relative", height: 64 }}>
          <svg viewBox="0 0 100 30" preserveAspectRatio="none" style={{ width: "100%", height: 64, background: "#0e121b", borderRadius: 8 }}>
            <polyline points={timelinePoints(result.timeline.excitement, 100, 30)} fill="none" stroke="#e0554f" strokeWidth="0.6" vectorEffect="non-scaling-stroke" />
          </svg>
          {events.map((ev) => (
            <button
              key={ev.id}
              type="button"
              title={`${categoryMeta(ev.category).label} ${fmtTime(ev.time)}`}
              onClick={() => document.getElementById(`ev-${ev.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
              style={{
                position: "absolute", left: `${(ev.time / duration) * 100}%`, top: 4, transform: "translateX(-50%)",
                width: 14, height: 14, borderRadius: 7, padding: 0, cursor: "pointer",
                background: categoryMeta(ev.category).color, border: selected.has(ev.id) ? "2px solid #fff" : "1px solid #000",
              }}
            />
          ))}
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", color: MUTED, fontSize: 11.5, marginTop: 4 }}>
          <span>0:00</span><span>{fmtTime(duration / 2)}</span><span>{fmtTime(duration)}</span>
        </div>
      </section>

      {/* papan skor */}
      <section style={card}>
        <div style={{ fontWeight: 700 }}>Papan skor</div>
        <div style={{ color: MUTED, fontSize: 12.5, margin: "4px 0 12px" }}>
          {sbInfo.text} Di video 9:16 papan skor di-pin di atas dalam ukuran diperbesar, dan disembunyikan otomatis saat replay.
        </div>
        <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
          <div style={{ flex: "1 1 340px", minWidth: 280 }}>
            <img
              alt="Pratinjau papan skor"
              src={frameUrl(API, jobId, previewT, 560, rectForPreview)}
              style={{ width: "100%", borderRadius: 10, background: "#0e121b", display: "block" }}
            />
            <input
              type="range" min={0} max={Math.max(1, Math.floor(duration))} value={previewT}
              onChange={(e) => setPreviewT(Number(e.target.value))} style={{ width: "100%", accentColor: "#e0554f" }}
            />
            <div style={{ color: MUTED, fontSize: 12 }}>Pratinjau di detik {fmtTime(previewT)}</div>
          </div>
          <div style={{ flex: "1 1 260px" }}>
            {sbPct && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                {[["x", "X (%)"], ["y", "Y (%)"], ["w", "Lebar (%)"], ["h", "Tinggi (%)"]].map(([key, label]) => (
                  <label key={key} style={{ fontSize: 12, color: MUTED }}>
                    {label}
                    <input
                      type="number" step="0.5" value={sbPct[key]} style={{ ...input, width: "100%", boxSizing: "border-box" }}
                      onChange={(e) => { const v = e.target.value; setSbPct((cur) => ({ ...cur, [key]: v })); }}
                    />
                  </label>
                ))}
              </div>
            )}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
              {sbPct && <button type="button" style={btn} disabled={sbBusy} onClick={() => updateScoreboard(false)}>Simpan area</button>}
              <button type="button" style={btn} disabled={sbBusy} onClick={() => updateScoreboard(true)}>↻ Deteksi ulang</button>
              <button type="button" style={btn} disabled={sbBusy} onClick={() => reanalyze(sbPct ? { scoreboard_rect: percentToRect(sbPct) } : {})}>Analisis ulang dengan area ini</button>
            </div>
            {sbMsg && <div role="status" style={{ marginTop: 8, fontSize: 12.5, color: MUTED }}>{sbMsg}</div>}
            {hasBoard && (result.scoreboard.score_changes || []).length > 0 && (
              <div style={{ marginTop: 10, fontSize: 12.5, color: MUTED }}>
                Angka berubah di: {result.scoreboard.score_changes.map((c) => fmtTime(c.t)).join(", ")}
              </div>
            )}
            {hasBoard && (result.scoreboard.absent || []).length > 0 && (
              <div style={{ marginTop: 4, fontSize: 12.5, color: MUTED }}>
                Papan skor hilang (replay/iklan): {result.scoreboard.absent.map(([a, b]) => `${fmtTime(a)}–${fmtTime(b)}`).join(", ")}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* filter */}
      <section style={card}>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
          <label style={{ fontSize: 12.5, color: MUTED }}>
            Skor minimum: {minScore}
            <input type="range" min={0} max={100} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} style={{ display: "block", accentColor: "#e0554f" }} />
          </label>
          <label style={{ fontSize: 12.5, color: MUTED }}>
            Urutkan
            <select value={sortKey} onChange={(e) => setSortKey(e.target.value)} style={{ ...input, display: "block" }}>
              <option value="time">Waktu</option>
              <option value="score">Highlight Score</option>
              <option value="confidence">Keyakinan</option>
            </select>
          </label>
          <label style={{ fontSize: 12.5, display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={onlyReview} onChange={(e) => setOnlyReview(e.target.checked)} /> Hanya yang perlu ditinjau
          </label>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 }}>
          {Object.entries(counts).map(([cat, n]) => {
            const on = categories.has(cat);
            return (
              <button
                key={cat} type="button" aria-pressed={on} onClick={() => setCategories(toggleInSet(categories, cat))}
                style={{ ...btn, padding: "4px 10px", borderColor: on ? categoryMeta(cat).color : "#353a48", background: on ? "#262d3d" : "#11141c" }}
              >
                {categoryMeta(cat).icon} {categoryMeta(cat).label} ({n})
              </button>
            );
          })}
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
          <button type="button" style={btn} onClick={() => setSelected(new Set(visible.map((e) => e.id)))}>Pilih semua yang terlihat</button>
          <button type="button" style={btn} onClick={() => setSelected(selectTop(events, 10))}>Pilih 10 teratas</button>
          <button type="button" style={btn} onClick={() => setSelected(initialSelection(events))}>Pilihan otomatis</button>
          <button type="button" style={btn} onClick={() => setSelected(new Set())}>Kosongkan</button>
          <span style={{ color: MUTED, fontSize: 12.5, alignSelf: "center" }}>{visible.length} dari {events.length} kandidat tampil</span>
        </div>
      </section>

      {events.length === 0 && (
        <div style={card}>
          Tidak ada kandidat yang cukup kuat. Coba mode “Banyak”, aktifkan komentator, atau periksa area papan skor.
          <div style={{ marginTop: 10 }}>
            {MODES.map((m) => (
              <button key={m.id} type="button" style={{ ...btn, marginRight: 8 }} onClick={() => reanalyze({ mode: m.id })}>Analisis ulang: {m.label}</button>
            ))}
          </div>
        </div>
      )}

      {/* daftar event */}
      {visible.map((ev) => {
        const meta = categoryMeta(ev.category);
        const range = ranges[ev.id] || { start: ev.start, end: ev.end };
        const q = queue[ev.id];
        return (
          <article id={`ev-${ev.id}`} key={ev.id} style={{ ...card, borderColor: selected.has(ev.id) ? meta.color : LINE }}>
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
              <img alt={`Frame ${fmtTime(ev.time)}`} src={frameUrl(API, jobId, ev.time, 360)} style={{ width: 240, borderRadius: 8, background: "#0e121b", alignSelf: "flex-start" }} />
              <div style={{ flex: 1, minWidth: 260 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <label style={{ display: "flex", gap: 8, alignItems: "center", fontWeight: 800, fontSize: 15 }}>
                    <input type="checkbox" checked={selected.has(ev.id)} onChange={() => setSelected(toggleInSet(selected, ev.id))} />
                    <span style={{ color: meta.color }}>{meta.icon} {meta.label}</span>
                  </label>
                  <span style={{ color: MUTED, fontSize: 13 }}>di {fmtTime(ev.time)}</span>
                  {ev.needs_review && <span style={{ fontSize: 11.5, background: "rgba(255,193,7,0.15)", border: "1px solid rgba(255,193,7,0.45)", borderRadius: 6, padding: "1px 7px" }}>perlu ditinjau</span>}
                  {ev.evidence_data && ev.evidence_data.verified_goal && <span style={{ fontSize: 11.5, background: "rgba(46,204,113,0.15)", border: "1px solid rgba(46,204,113,0.5)", borderRadius: 6, padding: "1px 7px" }}>terverifikasi papan skor</span>}
                </div>
                {ev.manual ? (
                  <div style={{ marginTop: 10, fontSize: 12.5, color: MUTED }}>Klip manual — tanpa skor deteksi.</div>
                ) : (
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 10 }}>
                  <div>
                    <div style={{ fontSize: 12, color: MUTED }}>Highlight Score: <strong style={{ color: INK }}>{ev.highlight_score}</strong> · {bandLabel(ev.band)}</div>
                    <Bar value={ev.highlight_score} color={meta.color} />
                  </div>
                  <div>
                    <div style={{ fontSize: 12, color: MUTED }}>Keyakinan event: <strong style={{ color: INK }}>{ev.confidence}%</strong> · {confidenceLabel(ev.confidence)}</div>
                    <Bar value={ev.confidence} color="#3498db" />
                  </div>
                </div>
                )}

                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginTop: 12 }}>
                  <span style={{ fontSize: 12.5, color: MUTED }}>Mulai</span>
                  <button type="button" style={btn} onClick={() => move(ev, "start", -5)}>−5s</button>
                  <button type="button" style={btn} onClick={() => move(ev, "start", -1)}>−1s</button>
                  <input
                    type="number" step="0.5" value={range.start} style={{ ...input, width: 80 }}
                    onChange={(e) => setRanges((r) => ({ ...r, [ev.id]: setBoundary(range, "start", e.target.value, duration) }))}
                  />
                  <button type="button" style={btn} onClick={() => move(ev, "start", 1)}>+1s</button>
                  <span style={{ fontSize: 12.5, color: MUTED, marginLeft: 8 }}>Akhir</span>
                  <button type="button" style={btn} onClick={() => move(ev, "end", -1)}>−1s</button>
                  <input
                    type="number" step="0.5" value={range.end} style={{ ...input, width: 80 }}
                    onChange={(e) => setRanges((r) => ({ ...r, [ev.id]: setBoundary(range, "end", e.target.value, duration) }))}
                  />
                  <button type="button" style={btn} onClick={() => move(ev, "end", 1)}>+1s</button>
                  <button type="button" style={btn} onClick={() => move(ev, "end", 5)}>+5s</button>
                  <span style={{ fontSize: 12.5, color: MUTED }}>= {fmtDuration(range.end - range.start)} ({fmtTime(range.start)}–{fmtTime(range.end)})</span>
                </div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                  <button type="button" style={btn} onClick={() => setRanges((r) => ({ ...r, [ev.id]: { start: ev.start, end: ev.end } }))}>↺ Batas otomatis</button>
                  {(ev.replays || []).length > 0 && (
                    <button type="button" style={btn} onClick={() => setRanges((r) => ({ ...r, [ev.id]: withReplay(range, ev.replays, duration) }))}>
                      + Sertakan replay ({fmtTime(ev.replays[0].start)}–{fmtTime(ev.replays[0].end)})
                    </button>
                  )}
                  <button type="button" style={btn} onClick={() => setPreviewId(previewId === ev.id ? null : ev.id)}>{previewId === ev.id ? "Tutup pratinjau" : "▶ Pratinjau klip"}</button>
                  {ev.manual ? (
                    <button type="button" style={btn} onClick={() => removeManual(ev.id)}>🗑 Hapus klip manual</button>
                  ) : (
                    <button type="button" style={btn} onClick={() => setOpenDetail(toggleInSet(openDetail, ev.id))}>{openDetail.has(ev.id) ? "Sembunyikan alasan" : "Alasan & skor"}</button>
                  )}
                </div>

                {previewId === ev.id && (
                  <video
                    key={`${range.start}-${range.end}`} controls autoPlay
                    src={`${API}/api/football/source/${encodeURIComponent(jobId)}#t=${range.start},${range.end}`}
                    style={{ width: "100%", maxWidth: 560, marginTop: 10, borderRadius: 8, background: "#000" }}
                  />
                )}
                {openDetail.has(ev.id) && (
                  <div style={{ marginTop: 10, fontSize: 12.5 }}>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(150px,1fr))", gap: 8 }}>
                      {Object.entries(ev.components || {}).map(([k, v]) => (
                        <div key={k}><div style={{ color: MUTED }}>{COMPONENT_LABELS[k] || k}: {v}</div><Bar value={v} color="#8f9bb8" /></div>
                      ))}
                    </div>
                    <ul style={{ margin: "10px 0 0", paddingLeft: 18, color: MUTED, lineHeight: 1.55 }}>
                      {(ev.reasons || []).map((r) => <li key={r}>{r}</li>)}
                    </ul>
                  </div>
                )}
                {q && (
                  <div role="status" style={{ marginTop: 10, fontSize: 12.5 }}>
                    {q.status === "pending" && "Menunggu render…"}
                    {q.status === "running" && "Merender…"}
                    {q.status === "done" && (<>✅ <a href={q.url} target="_blank" rel="noreferrer" style={{ color: "#7fd6ff" }}>Buka hasil</a>{q.info && q.info.saved_path ? ` · tersimpan: ${q.info.saved_path}` : ""}{q.info && q.info.save_error ? ` · ⚠ ${q.info.save_error}` : ""}{q.info && (q.info.notes || []).length ? ` · ${q.info.notes.join(" ")}` : ""}</>)}
                    {q.status === "error" && <span style={{ color: "#ff8a80" }}>❌ {q.error}</span>}
                  </div>
                )}
              </div>
            </div>
          </article>
        );
      })}

      {/* diagnostik */}
      <section style={card}>
        <details>
          <summary style={{ cursor: "pointer", fontWeight: 700 }}>🩺 Diagnostik — bantu kalibrasi deteksi</summary>
          <div style={{ color: MUTED, fontSize: 12.5, margin: "8px 0" }}>
            Laporan ini hanya berisi angka ringkas (pengaturan, kekuatan sinyal audio, jumlah kandidat), tanpa judul, link, atau isi video.
            Jika hasil meleset, salin lalu tempel ke chat bersama waktu event yang seharusnya terdeteksi.
          </div>
          <textarea readOnly value={buildDiagnosticReport(result)} rows={10} onFocus={(e) => e.target.select()} style={{ ...input, width: "100%", boxSizing: "border-box", fontFamily: "monospace", fontSize: 12 }} />
          <div style={{ marginTop: 8, display: "flex", gap: 10, alignItems: "center" }}>
            <button type="button" style={btn} onClick={copyReport}>📋 Salin laporan</button>
            {copied && <span role="status" style={{ fontSize: 12.5, color: MUTED }}>{copied}</span>}
          </div>
        </details>
      </section>

</div>

        <div className="footballCol" aria-label="Render dan folder simpan">
          {/* pengaturan render */}
          <section style={card}>
            <div style={{ fontWeight: 700 }}>🎬 Render klip</div>
            <div style={{ color: MUTED, fontSize: 12.5, margin: "4px 0 12px" }}>
              Klip terpilih dirender satu per satu. {selectedCount} klip dipilih.
            </div>
            <label style={{ fontSize: 12, color: MUTED, display: "block" }}>
              Mode render
              <select aria-label="Mode render" value={renderMode} onChange={(e) => setRenderMode(e.target.value)} style={{ ...input, width: "100%", marginTop: 4 }} disabled={rendering}>
                {RENDER_MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </select>
            </label>
            {renderMode !== "vertical_blur" && renderMode !== "landscape" && (
              <div style={{ color: MUTED, fontSize: 11.5, marginTop: 4 }}>{RENDER_MODES.find((m) => m.id === renderMode)?.hint}</div>
            )}
            {renderMode !== "landscape" && (
              <label style={{ fontSize: 12.5, display: "flex", gap: 6, alignItems: "center", marginTop: 10 }} title="Papan skor diperbesar di atas frame 9:16; hilang otomatis saat replay">
                <input type="checkbox" checked={pin} onChange={(e) => setPin(e.target.checked)} disabled={rendering || !hasBoard} /> Pin papan skor{!hasBoard ? " (belum ada area)" : ""}
              </label>
            )}
            {renderMode === "vertical_crop" && (
              <label style={{ fontSize: 12.5, display: "block", marginTop: 8 }} title="Eksperimen: mengikuti pusat gerakan pemain, bukan pelacak bola">
                Fokus crop
                <select value={focus} onChange={(e) => setFocus(e.target.value)} style={{ ...input, width: "100%", marginTop: 4 }} disabled={rendering}>
                  <option value="center">Crop di tengah</option>
                  <option value="follow">Ikuti aksi (eksperimen)</option>
                </select>
              </label>
            )}
            <label style={{ fontSize: 12.5, display: "block", marginTop: 10 }}>
              Salinan ke folder simpan
              <select aria-label="Salin ke folder output" value={copyChoice} onChange={(e) => setCopyChoice(e.target.value)} style={{ ...input, width: "100%", marginTop: 4 }} disabled={rendering}>
                <option value="default">Ikuti pengaturan folder simpan</option>
                <option value="yes">Selalu salin</option>
                <option value="no">Jangan salin</option>
              </select>
            </label>
            <div style={{ marginTop: 14 }}>
              <button type="button" style={{ ...primaryBtn, opacity: rendering || selectedCount === 0 ? 0.55 : 1 }} disabled={rendering || selectedCount === 0} onClick={renderSelected}>
                {rendering ? "Merender..." : `Render ${selectedCount} klip`}
              </button>
              <div style={{ color: MUTED, fontSize: 12, marginTop: 8 }}>
                {summary.total ? `${summary.done}/${summary.total} selesai${summary.failed ? ` · ${summary.failed} gagal` : ""}` : "Belum ada render berjalan."}
              </div>
            </div>
            {queueItems.length > 0 && (
              <div style={{ marginTop: 12, borderTop: `1px solid ${LINE}`, paddingTop: 10 }}>
                {queueItems.map((item) => {
                  const ev = events.find((e) => e.id === item.key);
                  return (
                    <div key={item.key} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5, padding: "3px 0" }}>
                      <span style={{ color: item.status === "error" ? "#ff8a80" : item.status === "done" ? "#7bd88f" : MUTED, width: 14 }}>
                        {item.status === "done" ? "✓" : item.status === "error" ? "✕" : "•"}
                      </span>
                      <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {ev ? `${categoryMeta(ev.category).label} ${fmtTime(ev.time)}` : item.key}
                      </span>
                      {item.status === "done" && item.url && <a href={item.url} target="_blank" rel="noreferrer" style={{ color: "#7fd6ff" }}>Buka</a>}
                      {item.status === "done" && item.info?.saved_path && <span title={item.info.saved_path} style={{ color: MUTED }}>tersimpan</span>}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* folder simpan */}
          <section style={card}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center" }}>
              <div>
                <div style={{ fontWeight: 700 }}>📁 Folder simpan</div>
                <div style={{ color: MUTED, fontSize: 12.5, marginTop: 2 }}>
                  {outputSettings.output_dir
                    ? outputSettings.save_copy
                      ? "Salinan otomatis disimpan setelah render."
                      : "Folder diatur, simpan otomatis mati."
                    : "Belum diatur — hasil hanya tampil di browser."}
                </div>
              </div>
              <button
                type="button" onClick={toggleSaveCopy} disabled={outputBusy} aria-pressed={outputSettings.save_copy}
                style={{ ...btn, minWidth: 62, background: outputSettings.save_copy ? "#1f4d2b" : "#1b1f29", borderColor: outputSettings.save_copy ? "#2ecc71" : "#353a48", color: outputSettings.save_copy ? "#9be7ad" : INK }}
              >
                {outputSettings.save_copy ? "ON" : "OFF"}
              </button>
            </div>
            <input
              aria-label="Folder simpan" value={outputDirInput} onChange={(e) => setOutputDirInput(e.target.value)}
              placeholder={outputSettings.suggested_dir || "/Users/nama/Movies/MenoClipper"} spellCheck={false}
              style={{ ...input, width: "100%", boxSizing: "border-box", marginTop: 10 }}
            />
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
              <button type="button" style={btn} onClick={pickOutputFolder} disabled={outputBusy}>Pilih Folder…</button>
              <button type="button" style={btn} onClick={saveOutputDir} disabled={outputBusy || outputDirInput.trim() === (outputSettings.output_dir || "")}>Simpan Path</button>
              <button type="button" style={btn} onClick={openOutputFolder} disabled={outputBusy || !outputSettings.output_dir}>Buka Folder</button>
            </div>
            {outputMsg.text && (
              <div role="status" style={{ color: outputMsg.ok ? "#7bd88f" : "#ff8a8a", fontSize: 12.5, marginTop: 8 }}>{outputMsg.text}</div>
            )}
          </section>

          {/* match highlight */}
          <section style={card}>
            <div style={{ fontWeight: 700 }}>⚽ Match highlight 16:9</div>
            <div style={{ color: MUTED, fontSize: 12.5, margin: "4px 0 10px", lineHeight: 1.55 }}>
              Diawali pluit kick-off, semua gol (bila tidak ada: peluang emas dan kartu merah), ditutup pluit selesai babak 2. Tanpa replay.
            </div>
            <button type="button" style={{ ...primaryBtn, opacity: highlightBusy || rendering ? 0.55 : 1 }} disabled={highlightBusy || rendering} onClick={renderMatchHighlight}>
              {highlightBusy ? "Menggabungkan gol..." : "Buat match highlight"}
            </button>
            {Array.isArray(result?.whistles) && result.whistles.length > 0 && (
              <div style={{ color: MUTED, fontSize: 12, marginTop: 8 }}>
                {result.whistles.map((w) => `${w.label || w.category} ${fmtTime(w.time)}${w.synthetic ? " (perkiraan)" : ""}`).join(" · ")}
              </div>
            )}
            {highlightResult && highlightResult.error && <div style={{ color: "#e0554f", fontSize: 13, marginTop: 8 }}>{highlightResult.error}</div>}
            {highlightResult && highlightResult.url && (
              <div style={{ marginTop: 10, fontSize: 13, lineHeight: 1.55 }}>
                {highlightResult.clips} klip {highlightResult.hasGoals ? "gol" : "(tanpa gol: peluang emas/kartu)"}{highlightResult.whistles?.length ? ", lengkap dengan pluit kick-off & selesai babak 2" : ""}, total {fmtDuration(highlightResult.duration)}.{" "}
                <a href={highlightResult.url} target="_blank" rel="noreferrer" style={{ color: INK }}>Buka video highlight</a>
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}