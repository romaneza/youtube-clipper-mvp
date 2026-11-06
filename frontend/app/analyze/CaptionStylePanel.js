"use client";

// Panel "Caption Style": template, pratinjau animasi hidup, pengaturan font/warna, dan template buatan sendiri.
// Ditulis tanpa JSX (createElement) agar logikanya bisa diuji di luar Next.js.

import { createElement as h, useEffect, useState } from "react";
import {
  ANIMATIONS,
  AUTO_Y,
  CASE_OPTIONS,
  FONT_CHOICES,
  POSITION_OPTIONS,
  SAMPLE_DURATION,
  SAMPLE_TEXT,
  TEMPLATES,
  activeTemplateId,
  isValidFontName,
  normalizeStyle,
  positionY,
  previewFrame,
  templateStyle,
} from "./captionStyles.js";

const INK = "#e8eaf0";
const MUTED = "#9aa3b5";
const LINE = "#2a3040";
const PREVIEW_W = 200;

const buttonStyle = {
  border: "1px solid #353a48", background: "#1b1f29", color: INK, borderRadius: 8,
  padding: "8px 12px", fontSize: 12, fontWeight: 650, cursor: "pointer",
};
const labelStyle = { display: "block", color: MUTED, fontSize: 12, marginBottom: 4 };
const inputStyle = {
  width: "100%", boxSizing: "border-box", background: "#0e121b", color: INK,
  border: "1px solid #353a48", borderRadius: 8, padding: "7px 9px", fontSize: 13,
};

const NEEDS_HIGHLIGHT = ["hormozi", "pop", "karaoke", "neon", "box"];

function hexToRgba(hex, opacity) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
}

function outlineShadow(color, px, extra) {
  const shadows = [];
  if (px > 0) {
    for (let i = 0; i < 8; i++) {
      const a = (Math.PI * 2 * i) / 8;
      shadows.push(`${(Math.cos(a) * px).toFixed(2)}px ${(Math.sin(a) * px).toFixed(2)}px 0 ${color}`);
    }
  }
  if (extra) shadows.push(extra);
  return shadows.join(", ");
}

export default function CaptionStylePanel(props) {
  const { style: rawStyle, onChange, customTemplates, onSaveTemplate, onDeleteTemplate, fonts, api } = props;
  const style = normalizeStyle(rawStyle);
  const custom = customTemplates || [];
  const customFonts = fonts || [];

  const [time, setTime] = useState(0.4);
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");

  // Animasi pratinjau berputar terus.
  useEffect(() => {
    const id = setInterval(() => setTime((value) => (value + 0.05) % (SAMPLE_DURATION + 0.8)), 50);
    return () => clearInterval(id);
  }, []);

  // Font khusus dari backend dimuat ke browser agar pratinjau memakai huruf yang sama.
  useEffect(() => {
    if (typeof document === "undefined" || !customFonts.length) return undefined;
    const element = document.createElement("style");
    element.setAttribute("data-menoclipper-fonts", "true");
    element.textContent = customFonts
      .map((f) => {
        const family = String(f.family).replace(/["\\]/g, "");
        return `@font-face{font-family:"${family}";src:url("${api}/api/caption-font-file/${encodeURIComponent(f.file)}");}`;
      })
      .join("\n");
    document.head.appendChild(element);
    return () => {
      if (element.parentNode) element.parentNode.removeChild(element);
    };
  }, [api, JSON.stringify(customFonts)]);

  const activeId = activeTemplateId(style, custom);

  function setField(key, value) {
    onChange(normalizeStyle({ ...style, [key]: value }));
  }

  function chooseTemplate(id) {
    setMessage("");
    onChange(templateStyle(id));
  }

  function chooseCustom(entry) {
    setMessage("");
    onChange(normalizeStyle(entry.style));
  }

  function saveTemplate() {
    const result = onSaveTemplate(name, style);
    setMessage(result && result.ok ? `Template "${name.trim()}" tersimpan.` : (result && result.error) || "Gagal menyimpan.");
    if (result && result.ok) setName("");
  }

  function typeFont(value) {
    const trimmed = value.trim();
    if (!trimmed) return;
    if (!isValidFontName(trimmed)) {
      setMessage("Nama font tidak valid (huruf, angka, spasi, titik, tanda hubung).");
      return;
    }
    setMessage("");
    setField("font", trimmed);
  }

  // ---------- pratinjau ----------
  function preview() {
    const frame = previewFrame(style, SAMPLE_TEXT, time);
    const k = PREVIEW_W / 1080;
    const top = ((style.position === "auto" ? positionY(style) : positionY(style)) / 1920) * 100;
    const glow = frame.glow ? `0 0 ${8 * k * 5}px ${style.highlight}, 0 0 ${16 * k * 5}px ${style.highlight}` : "";
    const shadow = style.shadow ? `${style.shadow * k * 2}px ${style.shadow * k * 2}px 0 rgba(0,0,0,0.55)` : "";
    const isBox = style.animation === "box";

    const spans = [];
    frame.parts.forEach((part, index) => {
      if (index > 0 && style.animation !== "typewriter") spans.push(" ");
      const common = {
        display: "inline-block",
        transform: `scale(${part.scale})`,
        visibility: part.hidden ? "hidden" : "visible",
        color: part.color,
        whiteSpace: "pre-wrap",
      };
      if (isBox) {
        common.background = part.boxed ? style.highlight : hexToRgba(style.box_color, style.box_opacity / 100);
        common.padding = `0 ${Math.max(2, style.outline * k)}px`;
      }
      if (style.animation === "karaoke") {
        const p = Math.round(part.progress * 100);
        common.backgroundImage = `linear-gradient(to right, ${frame.highlight} ${p}%, ${style.color} ${p}%)`;
        common.WebkitBackgroundClip = "text";
        common.backgroundClip = "text";
        common.WebkitTextFillColor = "transparent";
      }
      spans.push(h("span", { key: index, "data-cs": "part", style: common }, part.text));
    });

    return h(
      "div",
      {
        "data-cs": "preview",
        style: {
          position: "relative", width: PREVIEW_W, aspectRatio: "9 / 16", borderRadius: 14, overflow: "hidden",
          background: "linear-gradient(160deg,#3b4a63,#161a24 70%)", border: "2px solid #4b5263", flex: "none",
        },
      },
      frame.visible &&
        h(
          "div",
          {
            style: {
              position: "absolute", left: "50%", top: `${top}%`, width: "92%",
              transform: `translate(-50%, calc(-50% + ${frame.translateY * k * 3}px))`,
              textAlign: "center", opacity: frame.opacity, lineHeight: 1.15,
              fontFamily: `"${style.font}", sans-serif`, fontSize: style.size * k,
              fontWeight: style.bold ? 800 : 400, fontStyle: style.italic ? "italic" : "normal",
              letterSpacing: `${style.spacing * k}px`,
              textShadow: outlineShadow(style.outline_color, isBox ? 0 : style.outline * k, [glow, shadow].filter(Boolean).join(", ")),
            },
          },
          ...spans
        )
    );
  }

  // ---------- kontrol ----------
  function field(label, control, key) {
    return h("label", { key, style: { display: "block" } }, h("span", { style: labelStyle }, label), control);
  }

  function slider(key, label, min, max, step = 1, unit = "") {
    return field(
      `${label}: ${style[key]}${unit}`,
      h("input", {
        type: "range", "data-cs": key, min, max, step, value: style[key],
        onChange: (event) => setField(key, Number(event.target.value)),
        style: { width: "100%", accentColor: "#e0554f" },
      }),
      key
    );
  }

  function colorInput(key, label) {
    return field(
      label,
      h("input", {
        type: "color", "data-cs": key.replace("_", "-"), value: style[key],
        onChange: (event) => setField(key, event.target.value),
        style: { width: "100%", height: 34, border: "1px solid #353a48", borderRadius: 8, background: "#0e121b", padding: 2 },
      }),
      key
    );
  }

  function toggle(key, label) {
    return h(
      "button",
      {
        key, type: "button", "data-cs": key, "aria-pressed": style[key],
        onClick: () => setField(key, !style[key]),
        style: { ...buttonStyle, background: style[key] ? "#262d3d" : "#11141c", borderColor: style[key] ? "#8f9bb8" : "#353a48" },
      },
      `${label}: ${style[key] ? "ON" : "OFF"}`
    );
  }

  const inList = FONT_CHOICES.includes(style.font) || customFonts.some((f) => f.family === style.font);
  const fontSelect = h(
    "select",
    { "data-cs": "font", value: style.font, onChange: (event) => setField("font", event.target.value), style: inputStyle },
    !inList && h("option", { key: "current", value: style.font }, `${style.font} (kustom)`),
    h("optgroup", { key: "sys", label: "Font Mac" }, ...FONT_CHOICES.map((f) => h("option", { key: f, value: f }, f))),
    customFonts.length > 0 &&
      h("optgroup", { key: "cus", label: "Font kamu (backend/fonts)" }, ...customFonts.map((f) => h("option", { key: f.file, value: f.family }, f.family)))
  );

  const gallery = h(
    "div",
    { style: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 8 } },
    ...TEMPLATES.map((t) =>
      h(
        "button",
        {
          key: t.id, type: "button", "data-cs": `template-${t.id}`, "aria-pressed": activeId === t.id,
          onClick: () => chooseTemplate(t.id), title: t.note,
          style: {
            ...buttonStyle, textAlign: "left", padding: "10px 12px", background: activeId === t.id ? "#262d3d" : "#11141c",
            borderColor: activeId === t.id ? "#e0554f" : "#353a48",
          },
        },
        h("div", { style: { fontWeight: 800, color: INK } }, t.label),
        h("div", { style: { fontWeight: 400, color: MUTED, fontSize: 11, marginTop: 2 } }, t.note)
      )
    ),
    ...custom.map((entry) =>
      h(
        "div",
        { key: entry.id, style: { display: "flex", gap: 4 } },
        h(
          "button",
          {
            type: "button", "data-cs": `custom-${entry.id}`, "aria-pressed": activeId === entry.id, onClick: () => chooseCustom(entry),
            style: { ...buttonStyle, flex: 1, textAlign: "left", background: activeId === entry.id ? "#262d3d" : "#11141c", borderColor: activeId === entry.id ? "#e0554f" : "#353a48" },
          },
          h("div", { style: { fontWeight: 800 } }, `★ ${entry.name}`),
          h("div", { style: { fontWeight: 400, color: MUTED, fontSize: 11 } }, "Template kamu")
        ),
        h("button", { type: "button", "data-cs": `delete-${entry.id}`, title: "Hapus template", onClick: () => onDeleteTemplate(entry.id), style: { ...buttonStyle, padding: "0 10px" } }, "✕")
      )
    )
  );

  const controls = h(
    "div",
    { style: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: 12 } },
    field("Animasi", h("select", { "data-cs": "animation", value: style.animation, onChange: (e) => setField("animation", e.target.value), style: inputStyle }, ...ANIMATIONS.map((a) => h("option", { key: a.id, value: a.id }, a.label))), "animation"),
    field("Font", fontSelect, "font"),
    field("Nama font lain (yang terpasang)", h("input", { type: "text", "data-cs": "font-input", placeholder: "mis. Montserrat ExtraBold", onKeyDown: (e) => { if (e.key === "Enter") typeFont(e.target.value); }, onBlur: (e) => typeFont(e.target.value), style: inputStyle }), "font-input"),
    slider("size", "Ukuran", 24, 160),
    colorInput("color", "Warna teks"),
    NEEDS_HIGHLIGHT.includes(style.animation) && colorInput("highlight", style.animation === "neon" ? "Warna glow" : "Warna highlight"),
    slider("outline", style.animation === "box" ? "Ruang kotak" : "Garis tepi", 0, 20),
    style.animation !== "box" && colorInput("outline_color", "Warna garis tepi"),
    slider("shadow", "Bayangan", 0, 12),
    style.animation === "box" && colorInput("box_color", "Warna kotak"),
    style.animation === "box" && slider("box_opacity", "Opasitas kotak", 0, 100, 1, "%"),
    style.animation !== "static" && slider("words", "Kata per tampilan", 1, 8),
    slider("spacing", "Jarak huruf", 0, 12),
    field("Huruf", h("select", { "data-cs": "case", value: style.case, onChange: (e) => setField("case", e.target.value), style: inputStyle }, ...CASE_OPTIONS.map((c) => h("option", { key: c.id, value: c.id }, c.label))), "case"),
    field("Posisi", h("select", { "data-cs": "position", value: style.position, onChange: (e) => setField("position", e.target.value), style: inputStyle }, ...POSITION_OPTIONS.map((p) => h("option", { key: p.id, value: p.id }, p.label))), "position"),
    slider("offset_y", "Geser vertikal", -400, 400, 10, " px"),
    h("div", { key: "toggles", style: { display: "flex", gap: 8, alignItems: "flex-end" } }, toggle("bold", "Tebal"), toggle("italic", "Miring"))
  );

  return h(
    "section",
    { "data-cs": "panel", style: { border: `1px solid ${LINE}`, borderRadius: 18, padding: 20, background: "#0b0e15", color: INK, marginBottom: 20 } },
    h(
      "div",
      { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 14, flexWrap: "wrap" } },
      h("div", null, h("h3", { style: { margin: 0, fontSize: 18 } }, "Caption Style"), h("div", { style: { color: MUTED, fontSize: 12, marginTop: 2 } }, "Pilih template, atur font, lihat animasinya. Dipakai saat Render dan Preview.")),
      h("button", { type: "button", "data-cs": "reset", onClick: () => chooseTemplate("classic"), style: buttonStyle }, "↺ Kembali ke Classic")
    ),
    h(
      "div",
      { style: { display: "flex", gap: 20, alignItems: "flex-start", flexWrap: "wrap" } },
      h("div", { style: { display: "flex", flexDirection: "column", gap: 8, alignItems: "center" } }, preview(), h("small", { style: { color: MUTED, maxWidth: PREVIEW_W, textAlign: "center", fontSize: 11 } }, "Pratinjau perkiraan. Hasil render memakai font asli di komputermu.")),
      h("div", { style: { flex: 1, minWidth: 280 } }, gallery)
    ),
    h("div", { style: { marginTop: 18 } }, controls),
    h(
      "div",
      { style: { display: "flex", gap: 8, marginTop: 18, alignItems: "center", flexWrap: "wrap" } },
      h("input", { type: "text", "data-cs": "save-name", value: name, maxLength: 30, placeholder: "Nama template baru", onChange: (e) => setName(e.target.value), style: { ...inputStyle, width: 220 } }),
      h("button", { type: "button", "data-cs": "save", onClick: saveTemplate, style: buttonStyle }, "★ Simpan sebagai template"),
      message && h("span", { "data-cs": "message", style: { color: MUTED, fontSize: 12 } }, message)
    )
  );
}
