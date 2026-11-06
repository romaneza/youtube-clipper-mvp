"use client";

// Editor "Gaming — Custom": atur area gameplay (hijau) dan facecam (pink) di atas frame video sumber.
// - Drag kotak untuk memindah; tarik pojok kanan-bawah (atau slider Skala) untuk mengubah ukuran.
// - Bentuk kotak TERKUNCI sesuai rasio layout (70:30 / 65:35 / 60:40): tidak ada rasio bebas.
//
// Ditulis tanpa JSX (createElement) agar logikanya bisa diuji di luar Next.js.

import { createElement as h, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import * as M from "./customLayoutMath.js";

const GREEN = "#5ec26a";
const PINK = "#e0559f";
const INK = "#e8eaf0";
const MUTED = "#9aa3b5";
const PANEL = "#0b0e15";
const BORDER = "#2a3040";

const buttonStyle = {
  border: `1px solid #353a48`,
  background: "#1b1f29",
  color: INK,
  borderRadius: 8,
  padding: "10px 14px",
  fontSize: 13,
  fontWeight: 650,
  cursor: "pointer",
};

const pct = (n) => `${n * 100}%`;
const AREA = {
  gameplay: { label: "Area Gameplay", chip: "Gameplay", color: GREEN, emoji: "🎮" },
  facecam: { label: "Area Facecam", chip: "Facecam", color: PINK, emoji: "😊" },
};

export default function GamingCustomEditor(props) {
  const { open, onClose, api, jobId, sourceInfoUrl, sourceFrameUrl, duration, startTime, value, onChange, onAutoDetectFacecam, labels, ratioOptions, defaultRatio, makeDefault } = props;
  const ratioList = ratioOptions || M.RATIO_OPTIONS;
  const baseRatio = defaultRatio || M.DEFAULT_RATIO;
  const buildDefault = makeDefault || M.defaultValue;
  const areaMeta = labels
    ? {
        gameplay: { ...AREA.gameplay, ...(labels.gameplay || {}) },
        facecam: { ...AREA.facecam, ...(labels.facecam || {}) },
      }
    : AREA;
  const infoUrl = sourceInfoUrl || (jobId ? `${api}/api/source-info/${encodeURIComponent(jobId)}` : "");

  const [info, setInfo] = useState(null);
  const [infoError, setInfoError] = useState("");
  const [time, setTime] = useState(0);
  const [frameTime, setFrameTime] = useState(0);
  const [frameState, setFrameState] = useState("loading");
  const [detecting, setDetecting] = useState(false);
  const [message, setMessage] = useState("");
  const stageRef = useRef(null);
  const dragRef = useRef(null);
  const timeInit = useRef(false);

  const srcAspect = info ? info.width / info.height : null;
  const maxTime = Math.max(0, Number((info && info.duration) || duration || 0));

  // Info video sumber (ukuran + durasi).
  useEffect(() => {
    if (!open || !infoUrl) return undefined;
    let cancelled = false;
    setInfoError("");
    fetch(infoUrl, { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error("bad"))))
      .then((json) => {
        if (!cancelled) setInfo(json);
      })
      .catch(() => {
        if (!cancelled) {
          setInfoError("Gagal memuat video sumber. Pastikan backend berjalan dan video sumber masih ada.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, infoUrl]);

  // Waktu awal frame pratinjau = awal klip aktif.
  useEffect(() => {
    if (!open || timeInit.current) return;
    timeInit.current = true;
    const start = Math.max(0, Number(startTime) || 0);
    setTime(start);
    setFrameTime(start);
  }, [open, startTime]);

  // Tunda pengambilan frame saat slider digeser.
  useEffect(() => {
    const id = setTimeout(() => setFrameTime(time), 250);
    return () => clearTimeout(id);
  }, [time]);

  useEffect(() => {
    setFrameState("loading");
  }, [frameTime]);

  // Nilai awal otomatis bila belum ada.
  useEffect(() => {
    if (!open || !srcAspect) return;
    if (!value || !value.gameplay || !value.facecam) {
      onChange(buildDefault((value && value.ratio) || baseRatio, srcAspect));
    }
  }, [open, srcAspect, value]);

  // Tombol Escape menutup editor.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;

  const ready = Boolean(srcAspect && value && value.gameplay && value.facecam);

  function areaAspect(area) {
    return M.targetAspect(value.ratio, area);
  }

  function update(area, rect) {
    onChange({ ...value, [area]: rect });
  }

  // ---------- drag & resize ----------
  function startDrag(event, area, mode) {
    if (!ready || !stageRef.current) return;
    if (event.preventDefault) event.preventDefault();
    if (event.stopPropagation) event.stopPropagation();
    const target = event.currentTarget;
    if (target && target.setPointerCapture) {
      try {
        target.setPointerCapture(event.pointerId);
      } catch {
        // Beberapa browser menolak capture; drag tetap berjalan lewat event pada kotak.
      }
    }
    const box = stageRef.current.getBoundingClientRect();
    dragRef.current = {
      area,
      mode,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      rect: { ...value[area] },
      width: box.width || 1,
      height: box.height || 1,
      target,
    };
  }

  function moveDrag(event) {
    const drag = dragRef.current;
    if (!drag || event.pointerId !== drag.pointerId || !ready) return;
    const dx = (event.clientX - drag.startX) / drag.width;
    const dy = (event.clientY - drag.startY) / drag.height;
    const aspect = areaAspect(drag.area);
    const minW = M.MIN_W[drag.area];
    const next =
      drag.mode === "move"
        ? M.moveRect(drag.rect, dx, dy, aspect, srcAspect, minW)
        : M.resizeRect(drag.rect, drag.rect.w + dx, aspect, srcAspect, minW);
    update(drag.area, next);
  }

  function endDrag(event) {
    const drag = dragRef.current;
    if (!drag || (event && event.pointerId !== drag.pointerId)) return;
    if (drag.target && drag.target.releasePointerCapture) {
      try {
        drag.target.releasePointerCapture(drag.pointerId);
      } catch {
        // Sudah dilepas.
      }
    }
    dragRef.current = null;
  }

  // ---------- aksi ----------
  function chooseRatio(ratio) {
    if (!ready || ratio === value.ratio) return;
    onChange(M.changeRatio(value, ratio, srcAspect));
  }

  function resetLayout() {
    if (!srcAspect) return;
    setMessage("");
    onChange(buildDefault((value && value.ratio) || baseRatio, srcAspect));
  }

  function swapPositions() {
    if (!ready) return;
    onChange({ ...value, swap: !value.swap });
  }

  function scaleArea(area, width) {
    if (!ready) return;
    update(area, M.scaleRectToWidth(value[area], width, areaAspect(area), srcAspect, M.MIN_W[area]));
  }

  async function autoDetect() {
    if (!ready || !onAutoDetectFacecam || detecting) return;
    setDetecting(true);
    setMessage("");
    try {
      const result = await onAutoDetectFacecam();
      if (result && result.found && result.region) {
        update("facecam", M.fitFacecamToRegion(result.region, value.ratio, srcAspect));
        setMessage("Facecam terdeteksi dan dipasang. Geser atau ubah skala bila perlu.");
      } else {
        setMessage((result && result.message) || "Facecam tidak terdeteksi. Atur manual dengan drag.");
      }
    } catch (error) {
      setMessage((error && error.message) || "Deteksi facecam gagal. Atur manual dengan drag.");
    } finally {
      setDetecting(false);
    }
  }

  // ---------- tampilan ----------
  function chip(text, color) {
    return h(
      "span",
      {
        style: {
          position: "absolute",
          left: 6,
          top: 6,
          background: color,
          color: "#0b0e15",
          fontSize: 11,
          fontWeight: 800,
          padding: "2px 7px",
          borderRadius: 6,
          pointerEvents: "none",
        },
      },
      text
    );
  }

  function areaBox(area) {
    const rect = value[area];
    const meta = areaMeta[area];
    return h(
      "div",
      {
        key: area,
        "data-area": area,
        onPointerDown: (event) => startDrag(event, area, "move"),
        onPointerMove: moveDrag,
        onPointerUp: endDrag,
        onPointerCancel: endDrag,
        style: {
          position: "absolute",
          left: pct(rect.x),
          top: pct(rect.y),
          width: pct(rect.w),
          height: pct(rect.h),
          border: `3px dashed ${meta.color}`,
          background: `${meta.color}22`,
          boxSizing: "border-box",
          cursor: "move",
          touchAction: "none",
          zIndex: area === "facecam" ? 3 : 2,
        },
      },
      chip(meta.chip, meta.color),
      h(
        "div",
        {
          "data-handle": area,
          title: "Tarik untuk mengubah skala",
          onPointerDown: (event) => startDrag(event, area, "resize"),
          style: {
            position: "absolute",
            right: 0,
            bottom: 0,
            width: 30,
            height: 30,
            background: meta.color,
            color: "#0b0e15",
            borderTopLeftRadius: 10,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontWeight: 900,
            cursor: "nwse-resize",
            touchAction: "none",
          },
        },
        "↘"
      )
    );
  }

  function infoCard(area) {
    const meta = areaMeta[area];
    const rect = value[area];
    const text = M.describeRect(rect);
    const aspect = areaAspect(area);
    const maxScale = Math.min(1, M.widthFromHeight(1, aspect, srcAspect));
    const pixels = M.sectionHeights(value.ratio);
    return h(
      "div",
      { key: area, "data-card": area, style: { border: `1px solid ${BORDER}`, borderRadius: 14, padding: 16, background: PANEL } },
      h(
        "div",
        { style: { display: "flex", alignItems: "center", gap: 8, fontWeight: 700, color: INK } },
        h("span", { style: { width: 14, height: 14, borderRadius: 4, background: meta.color, display: "inline-block" } }),
        meta.label
      ),
      h("div", { style: { color: MUTED, marginTop: 8, fontSize: 14 } }, `Ukuran: ${text.size}`),
      h("div", { style: { color: MUTED, marginTop: 4, fontSize: 14 } }, `Posisi: ${text.position}`),
      h(
        "div",
        { style: { color: MUTED, marginTop: 4, fontSize: 12 } },
        `Output: ${M.CANVAS_W} × ${area === "gameplay" ? pixels.game : pixels.face} px`
      ),
      h(
        "label",
        { style: { display: "block", marginTop: 12, color: MUTED, fontSize: 12 } },
        "Skala",
        h("input", {
          type: "range",
          "data-scale": area,
          min: M.MIN_W[area],
          max: maxScale,
          step: 0.005,
          value: Math.min(rect.w, maxScale),
          onChange: (event) => scaleArea(area, Number(event.target.value)),
          style: { width: "100%", accentColor: meta.color },
        })
      )
    );
  }

  function outputPreview() {
    const heights = M.sectionHeights(value.ratio);
    const gamePct = (heights.game / M.CANVAS_H) * 100;
    const facePct = 100 - gamePct;
    const block = (area, percent) =>
      h(
        "div",
        {
          key: area,
          style: {
            height: `${percent}%`,
            background: areaMeta[area].color,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: 16,
          },
        },
        areaMeta[area].emoji
      );
    const blocks = value.swap
      ? [block("facecam", facePct), block("gameplay", gamePct)]
      : [block("gameplay", gamePct), block("facecam", facePct)];
    return h(
      "div",
      {
        "data-output-preview": value.swap ? "swap" : "normal",
        style: {
          width: 96,
          aspectRatio: "9 / 16",
          borderRadius: 10,
          overflow: "hidden",
          border: `2px solid #4b5263`,
          display: "flex",
          flexDirection: "column",
        },
      },
      ...blocks
    );
  }

  const timeRow = h(
    "div",
    { style: { display: "flex", alignItems: "center", gap: 10, marginTop: 14, color: MUTED, fontSize: 13 } },
    h(
      "button",
      { type: "button", "data-action": "back", style: buttonStyle, onClick: () => setTime((t) => Math.max(0, t - 5)) },
      "⏪ 5s"
    ),
    h(
      "button",
      { type: "button", "data-action": "forward", style: buttonStyle, onClick: () => setTime((t) => Math.min(maxTime, t + 5)) },
      "5s ⏩"
    ),
    h("span", { style: { minWidth: 38, textAlign: "right" } }, M.formatTime(time)),
    h("input", {
      type: "range",
      "data-time": "slider",
      min: 0,
      max: maxTime || 1,
      step: 0.5,
      value: Math.min(time, maxTime || 1),
      onChange: (event) => setTime(Number(event.target.value)),
      style: { flex: 1, accentColor: "#e0554f" },
    }),
    h("span", null, M.formatTime(maxTime))
  );

  const frameUrl = sourceFrameUrl
    ? sourceFrameUrl(frameTime)
    : `${api}/api/source-frame/${encodeURIComponent(jobId)}?t=${frameTime}&w=960`;

  const stage = ready
    ? h(
        "div",
        {
          ref: stageRef,
          "data-stage": "true",
          style: {
            position: "relative",
            width: "100%",
            aspectRatio: String(srcAspect),
            background: "#000",
            borderRadius: 14,
            overflow: "hidden",
            userSelect: "none",
            touchAction: "none",
          },
        },
        h("img", {
          src: frameUrl,
          alt: "Frame video sumber",
          draggable: false,
          onLoad: () => setFrameState("ok"),
          onError: () => setFrameState("error"),
          style: { position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "fill", pointerEvents: "none" },
        }),
        frameState !== "ok" &&
          h(
            "div",
            {
              style: {
                position: "absolute",
                inset: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: frameState === "error" ? "#ff8a8a" : MUTED,
                fontSize: 13,
                pointerEvents: "none",
              },
            },
            frameState === "error" ? "Frame gagal dimuat" : "Memuat frame…"
          ),
        areaBox("gameplay"),
        areaBox("facecam")
      )
    : h(
        "div",
        { style: { color: infoError ? "#ff8a8a" : MUTED, padding: 40, textAlign: "center" } },
        infoError || "Memuat video sumber…"
      );

  const left = h(
    "div",
    { style: { minWidth: 0 } },
    h(
      "div",
      { style: { display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 14 } },
      h("button", { type: "button", "data-action": "reset", style: buttonStyle, onClick: resetLayout }, "↺ Reset Layout"),
      onAutoDetectFacecam
        ? h(
            "button",
            { type: "button", "data-action": "detect", style: buttonStyle, disabled: !ready || detecting, onClick: autoDetect },
            detecting ? "Mendeteksi…" : "Deteksi Facecam Otomatis"
          )
        : null,
      h("span", { style: { color: MUTED, fontSize: 13 } }, "• Drag area hijau/pink untuk adjust posisi. Tarik pojok kanan-bawah untuk skala.")
    ),
    stage,
    ready && timeRow,
    message && h("div", { "data-message": "true", style: { marginTop: 12, color: MUTED, fontSize: 13 } }, message),
    ready &&
      h(
        "div",
        { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 18 } },
        infoCard("gameplay"),
        infoCard("facecam")
      )
  );

  const right = ready
    ? h(
        "aside",
        { style: { border: `1px solid ${BORDER}`, borderRadius: 18, padding: 20, background: "#0e121b", alignSelf: "start" } },
        h("div", { style: { fontWeight: 800, fontSize: 18, color: INK, marginBottom: 14 } }, labels ? "Rasio Area" : "Rasio Split"),
        h(
          "div",
          { style: { display: "flex", gap: 14 } },
          h(
            "div",
            { style: { flex: 1 } },
            h("div", { style: { color: MUTED, fontSize: 13, marginBottom: 8 } }, "Preset Cepat"),
            ...ratioList.map((ratio) =>
              h(
                "button",
                {
                  key: ratio,
                  type: "button",
                  "data-ratio": ratio,
                  "aria-pressed": value.ratio === ratio,
                  onClick: () => chooseRatio(ratio),
                  style: {
                    ...buttonStyle,
                    display: "block",
                    width: "100%",
                    marginBottom: 8,
                    padding: "14px 10px",
                    background: value.ratio === ratio ? "#262d3d" : "#07090e",
                    borderColor: value.ratio === ratio ? "#8f9bb8" : "#353a48",
                  },
                },
                ratio
              )
            )
          ),
          h(
            "div",
            null,
            h(
              "div",
              { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 8 } },
              h("span", { style: { color: MUTED, fontSize: 13 } }, "Preview Output"),
              h("button", { type: "button", "data-action": "swap", style: { ...buttonStyle, padding: "6px 10px", fontSize: 12 }, onClick: swapPositions }, "Tukar")
            ),
            outputPreview()
          )
        ),
        h(
          "p",
          { style: { color: MUTED, fontSize: 12, lineHeight: 1.5, marginTop: 14, marginBottom: 0 } },
          `Bentuk kotak terkunci mengikuti rasio, jadi hasil tidak pernah terdistorsi. Rasio hanya bisa dipilih dari ${ratioList.length} preset.`
        )
      )
    : null;

  const modal = h(
    "div",
    {
      "data-editor": "true",
      role: "dialog",
      "aria-modal": "true",
      style: {
        position: "fixed",
        inset: 0,
        zIndex: 1000,
        background: "rgba(3,5,10,0.8)",
        overflowY: "auto",
        padding: "28px 16px",
      },
    },
    h(
      "div",
      {
        style: {
          maxWidth: 1180,
          margin: "0 auto",
          background: PANEL,
          border: `1px solid ${BORDER}`,
          borderRadius: 24,
          padding: 28,
          color: INK,
        },
      },
      h(
        "div",
        { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 22 } },
        h("h2", { style: { margin: 0, fontSize: 24 } }, labels ? "Preview Video & Area" : "Preview Video & Rasio Split"),
        h("button", { type: "button", "data-action": "close", style: { ...buttonStyle, background: "#e0554f", borderColor: "#e0554f" }, onClick: onClose }, "Selesai")
      ),
      h("div", { style: { display: "grid", gridTemplateColumns: "minmax(0, 1fr) 300px", gap: 24 } }, left, right)
    )
  );

  return createPortal(modal, document.body);
}
