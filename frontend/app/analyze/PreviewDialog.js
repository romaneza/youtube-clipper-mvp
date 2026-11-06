"use client";

import { useEffect } from "react";

export default function PreviewDialog({ url, title = "Preview hasil render", onClose }) {
  useEffect(() => {
    if (!url) return undefined;
    function onKey(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [url, onClose]);

  if (!url) return null;

  return (
    <div
      className="previewOverlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="previewCard" role="dialog" aria-modal="true" aria-label={title}>
        <div className="previewHeader">
          <strong>{title}</strong>
          <button type="button" className="resultButton" onClick={onClose}>
            Tutup
          </button>
        </div>
        <video className="previewVideo" src={url} controls autoPlay playsInline />
      </div>
    </div>
  );
}
