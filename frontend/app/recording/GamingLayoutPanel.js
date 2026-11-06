"use client";

import { useEffect, useState } from "react";
import GamingCustomEditor from "../analyze/GamingCustomEditor";
import * as M from "../analyze/customLayoutMath.js";
import s from "./recording-ui.module.css";

// Dua mode memakai editor yang sama:
// - "gaming" : area gameplay + facecam
// - "media"  : area mediashare + reaksi (untuk reaction video live)
const MODES = {
  gaming: {
    ratios: M.RATIO_OPTIONS,
    suffix: "Gameplay : Facecam",
    defaultValue: M.defaultValue,
    labels: null,
    buttonLabel: "Atur posisi gameplay & facecam",
  },
  media: {
    ratios: ["30:70", "35:65", "40:60", "50:50"],
    suffix: "Media : Reaksi",
    defaultValue: M.defaultMediaShare,
    labels: {
      gameplay: { label: "Area mediashare", chip: "Media", emoji: "▶" },
      facecam: { label: "Area reaksi", chip: "Reaksi", emoji: "🎤" },
    },
    buttonLabel: "Atur posisi mediashare & reaksi",
  },
};

export function mediaShareToLayoutParams(value) {
  if (!value || !value.gameplay || !value.facecam) return null;
  return {
    ratio: value.ratio,
    swap: Boolean(value.swap),
    fit: "contain",
    media: M.serializeRect(value.gameplay),
    face: M.serializeRect(value.facecam),
  };
}

export default function GamingLayoutPanel({
  api,
  sourceInfoUrl,
  sourceFrameUrl,
  duration,
  startTime,
  srcAspect,
  value,
  onChange,
  mode = "gaming",
}) {
  const cfg = MODES[mode] || MODES.gaming;
  const [open, setOpen] = useState(false);
  const ready = Boolean(value && value.gameplay && value.facecam);
  const ratio = (value && value.ratio) || cfg.ratios[0];

  // Mode mediashare butuh area awal yang berbeda (PiP kecil + reaksi tengah).
  useEffect(() => {
    if (mode !== "media" || !srcAspect || ready) return;
    onChange(cfg.defaultValue(value?.ratio || cfg.ratios[0], srcAspect));
  }, [mode, srcAspect, ready, value?.ratio]);

  function pickRatio(next) {
    if (!srcAspect) return;
    onChange(ready ? M.changeRatio(value, next, srcAspect) : cfg.defaultValue(next, srcAspect));
  }

  return (
    <>
      <select className={s.select} value={ratio} onChange={(e) => pickRatio(e.target.value)}>
        {cfg.ratios.map((item) => (
          <option key={item} value={item}>{cfg.suffix} {item}</option>
        ))}
      </select>
      <button
        type="button"
        className={s.btn}
        onClick={() => setOpen(true)}
        disabled={!srcAspect}
        title={srcAspect ? "" : "Pilih rekaman dulu"}
      >
        {ready ? "Atur posisi" : `${cfg.buttonLabel} (wajib)`}
      </button>
      <GamingCustomEditor
        open={open}
        onClose={() => setOpen(false)}
        api={api}
        sourceInfoUrl={sourceInfoUrl}
        sourceFrameUrl={sourceFrameUrl}
        duration={duration}
        startTime={startTime}
        value={value}
        onChange={onChange}
        labels={cfg.labels}
        ratioOptions={cfg.ratios}
        defaultRatio={cfg.ratios[0]}
        makeDefault={cfg.defaultValue}
      />
    </>
  );
}
