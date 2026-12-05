"use client";

// Panel "Upload Video Lokal": tombol pilih file (file picker), nama + ukuran file,
// petunjuk format/batas, dan pesan error. Validasi dilakukan oleh pemanggil.
// Ditulis tanpa JSX (createElement) agar bisa diuji di luar Next.js.

import { createElement as h, useRef } from "react";
import { DEFAULT_UPLOAD_CONFIG, formatFileSize } from "./analyzeOptions.js";

const INK = "#e8eaf0";
const MUTED = "#9aa3b5";

const buttonStyle = {
  border: "1px solid #353a48",
  background: "#1b1f29",
  color: INK,
  borderRadius: 8,
  padding: "9px 14px",
  fontSize: 13,
  fontWeight: 650,
  cursor: "pointer",
};

export default function LocalUploadPanel(props) {
  const { file, error, config, disabled, onSelect, onClear } = props;
  const cfg = config || DEFAULT_UPLOAD_CONFIG;
  const inputRef = useRef(null);

  function openPicker() {
    if (disabled) return;
    if (inputRef.current && inputRef.current.click) inputRef.current.click();
  }

  function handleChange(event) {
    const picked = event.target.files && event.target.files[0];
    if (picked) onSelect(picked);
    // Kosongkan agar memilih file yang sama lagi tetap memicu perubahan.
    event.target.value = "";
  }

  const pickButton = (label, key) =>
    h(
      "button",
      {
        type: "button",
        "data-upload": key,
        disabled: Boolean(disabled),
        onClick: openPicker,
        style: { ...buttonStyle, opacity: disabled ? 0.55 : 1, cursor: disabled ? "not-allowed" : "pointer" },
      },
      label
    );

  const body = file
    ? h(
        "div",
        { style: { display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" } },
        h("span", { "aria-hidden": "true", style: { fontSize: 22 } }, "🎬"),
        h(
          "div",
          { style: { flex: 1, minWidth: 0 } },
          h(
            "div",
            {
              "data-upload": "name",
              title: file.name,
              style: { color: INK, fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
            },
            file.name
          ),
          h("div", { "data-upload": "size", style: { color: MUTED, fontSize: 13, marginTop: 2 } }, formatFileSize(file.size))
        ),
        pickButton("Ganti", "replace"),
        h(
          "button",
          { type: "button", "data-upload": "clear", disabled: Boolean(disabled), onClick: onClear, style: { ...buttonStyle, opacity: disabled ? 0.55 : 1 } },
          "Hapus"
        )
      )
    : h(
        "div",
        { style: { display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" } },
        h("span", { style: { color: MUTED, fontSize: 14, flex: 1 } }, "Belum ada file dipilih."),
        pickButton("Pilih File Video", "pick")
      );

  return h(
    "div",
    {
      "data-upload": "panel",
      style: { border: "1px dashed #4b5263", borderRadius: 12, padding: 16, background: "rgba(255,255,255,0.02)" },
    },
    h("input", {
      ref: inputRef,
      type: "file",
      "data-upload": "input",
      accept: cfg.extensions.join(","),
      disabled: Boolean(disabled),
      onChange: handleChange,
      style: { display: "none" },
    }),
    body,
    h(
      "div",
      { "data-upload": "hint", style: { color: MUTED, fontSize: 12, marginTop: 10 } },
      cfg.max_mb > 0
        ? `Format: ${cfg.extensions.join(", ")} • Maksimal ${cfg.max_mb} MB`
        : `Format: ${cfg.extensions.join(", ")}`
    ),
    error && h("div", { "data-upload": "error", role: "alert", style: { color: "#ff8a8a", fontSize: 13, marginTop: 10 } }, error)
  );
}
