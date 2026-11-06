"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import PreviewDialog from "./PreviewDialog";

const MIN_CLIP = 1;
const LINE = "#353a48";

function toClock(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function parseClock(value) {
  const input = String(value || "").trim();
  if (!input) return NaN;
  if (/^\d+(\.\d+)?$/.test(input)) return Number(input);
  const parts = input.split(":").map((part) => Number(part));
  if (!parts.length || parts.some((part) => !Number.isFinite(part) || part < 0)) {
    return NaN;
  }
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return NaN;
}

// Penggeser rentang: dua ujung + badan rentang, mengikuti pola ClipScrubber football.
function RangeSlider({ duration, start, end, playhead, onChange, onSeek }) {
  const trackRef = useRef(null);
  const dragRef = useRef(null);
  const [dragging, setDragging] = useState("");

  const total = Math.max(1, Number(duration) || 1);
  const s = Math.min(Math.max(Number(start) || 0, 0), Math.max(0, total - MIN_CLIP));
  const e = Math.max(Math.min(Number(end) || 0, total), s + MIN_CLIP);
  const pct = (t) => Math.min(100, Math.max(0, ((Number(t) || 0) / total) * 100));

  function timeAt(clientX) {
    const el = trackRef.current;
    if (!el) return 0;
    const box = el.getBoundingClientRect();
    return Math.min(total, Math.max(0, ((clientX - box.left) / Math.max(1, box.width)) * total));
  }

  function begin(mode, event) {
    event.preventDefault();
    event.stopPropagation();
    dragRef.current = {
      mode,
      grab: timeAt(event.clientX) - (mode === "move" ? s : 0),
    };
    setDragging(mode);
    try {
      event.currentTarget.setPointerCapture?.(event.pointerId);
    } catch {
      // pointer sudah lepas
    }
  }

  function move(event) {
    const drag = dragRef.current;
    if (!drag) return;
    const t = timeAt(event.clientX);
    if (drag.mode === "start") {
      onChange({ start: Math.min(t, e - MIN_CLIP), end: e });
    } else if (drag.mode === "end") {
      onChange({ start: s, end: Math.max(t, s + MIN_CLIP) });
    } else {
      const width = e - s;
      const next = Math.min(Math.max(0, t - drag.grab), Math.max(0, total - width));
      onChange({ start: next, end: next + width });
    }
  }

  function finish(event) {
    dragRef.current = null;
    setDragging("");
    try {
      event.currentTarget.releasePointerCapture?.(event.pointerId);
    } catch {
      // abaikan
    }
  }

  function nudge(mode, delta) {
    if (mode === "start") {
      onChange({ start: Math.max(0, Math.min(s + delta, e - MIN_CLIP)), end: e });
    } else {
      onChange({ start: s, end: Math.max(s + MIN_CLIP, Math.min(total, e + delta)) });
    }
  }

  const ticks = Array.from({ length: 6 }, (_, i) => (total * i) / 5);

  return (
    <div
      ref={trackRef}
      role="group"
      aria-label="Rentang klip manual"
      onPointerDown={(event) => onSeek?.(timeAt(event.clientX))}
      onPointerMove={move}
      onPointerUp={finish}
      onPointerCancel={finish}
      style={{
        position: "relative",
        height: 56,
        borderRadius: 9,
        cursor: "crosshair",
        touchAction: "none",
        userSelect: "none",
        background: "repeating-linear-gradient(90deg,#0e121b 0 9px,#111624 9px 10px)",
        border: `1px solid ${LINE}`,
        overflow: "hidden",
      }}
    >
      {ticks.map((t) => (
        <div
          key={t}
          style={{
            position: "absolute",
            left: `${pct(t)}%`,
            top: 0,
            bottom: 0,
            borderLeft: "1px solid rgba(255,255,255,0.06)",
          }}
        />
      ))}

      <div
        onPointerDown={(event) => begin("move", event)}
        title="Geser untuk memindahkan seluruh rentang"
        style={{
          position: "absolute",
          left: `${pct(s)}%`,
          width: `${Math.max(0.4, pct(e) - pct(s))}%`,
          top: 0,
          bottom: 0,
          background: "rgba(224,85,79,0.2)",
          borderLeft: "1px solid #e0554f",
          borderRight: "1px solid #e0554f",
          cursor: dragging === "move" ? "grabbing" : "grab",
          zIndex: 2,
        }}
      />

      <div
        style={{
          position: "absolute",
          left: `${pct(playhead)}%`,
          top: 0,
          bottom: 0,
          width: 1,
          background: "#fff",
          opacity: 0.75,
          zIndex: 4,
          pointerEvents: "none",
        }}
      />

      {["start", "end"].map((mode) => {
        const value = mode === "start" ? s : e;
        return (
          <button
            key={mode}
            type="button"
            aria-label={mode === "start" ? "Geser waktu mulai" : "Geser waktu akhir"}
            onPointerDown={(event) => begin(mode, event)}
            onKeyDown={(event) => {
              if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
                event.preventDefault();
                nudge(mode, (event.key === "ArrowLeft" ? -1 : 1) * (event.shiftKey ? 5 : 1));
              }
            }}
            style={{
              position: "absolute",
              left: `${pct(value)}%`,
              top: 2,
              bottom: 2,
              width: 14,
              padding: 0,
              transform: "translateX(-50%)",
              borderRadius: 5,
              border: "1px solid #e0554f",
              background: "#171b25",
              color: "#ffb4b0",
              fontSize: 9,
              lineHeight: 1,
              cursor: dragging === mode ? "grabbing" : "ew-resize",
              zIndex: 5,
            }}
          >
            <span style={{ display: "block", transform: "rotate(90deg)" }}>|||</span>
          </button>
        );
      })}
    </div>
  );
}

export default function ManualClipPanel({
  api,
  jobId,
  duration,
  segments,
  start,
  end,
  onChange,
  onRender,
  rendering,
  resultUrl,
  renderError,
}) {
  const videoRef = useRef(null);
  const anchorRef = useRef(null);
  const [playhead, setPlayhead] = useState(0);
  const [search, setSearch] = useState("");
  const [inDraft, setInDraft] = useState(toClock(start));
  const [outDraft, setOutDraft] = useState(toClock(end));
  const [previewOpen, setPreviewOpen] = useState(false);

  const total = Math.max(1, Number(duration) || 1);
  const safeStart = Math.min(Math.max(Number(start) || 0, 0), total - MIN_CLIP);
  const safeEnd = Math.max(Math.min(Number(end) || 0, total), safeStart + MIN_CLIP);

  useEffect(() => {
    setInDraft(toClock(safeStart));
  }, [safeStart]);

  useEffect(() => {
    setOutDraft(toClock(safeEnd));
  }, [safeEnd]);



  const rows = useMemo(() => {
    const list = Array.isArray(segments) ? segments : [];
    const needle = search.trim().toLowerCase();
    if (!needle) return list;
    return list.filter((row) => String(row.text || "").toLowerCase().includes(needle));
  }, [segments, search]);

  function seek(time) {
    const video = videoRef.current;
    const next = Math.min(Math.max(Number(time) || 0, 0), total);
    setPlayhead(next);
    if (video) {
      try {
        video.currentTime = next;
      } catch {
        // metadata belum siap
      }
    }
  }

  function apply({ start: nextStart, end: nextEnd }) {
    const s = Math.min(Math.max(Number(nextStart) || 0, 0), total - MIN_CLIP);
    const e = Math.max(Math.min(Number(nextEnd) || 0, total), s + MIN_CLIP);
    onChange({ start: s, end: e });
  }

  function pickSentence(row) {
    const rowStart = Number(row.start) || 0;
    const rowEnd = Math.max(rowStart + 0.2, Number(row.end) || rowStart + 0.2);
    const anchor = anchorRef.current;

    if (anchor === null) {
      apply({ start: rowStart, end: rowEnd });
      anchorRef.current = rowStart;
    } else if (rowStart > anchor + 0.05) {
      apply({ start: anchor, end: rowEnd });
    } else if (rowStart < anchor - 0.05) {
      apply({ start: rowStart, end: Math.max(anchor, rowEnd) });
      anchorRef.current = rowStart;
    } else {
      apply({ start: rowStart, end: rowEnd });
      anchorRef.current = rowStart;
    }
    seek(rowStart);
  }

  function setInFromPlayer() {
    const t = Math.min(playhead, safeEnd - MIN_CLIP);
    apply({ start: Math.max(0, t), end: safeEnd });
    anchorRef.current = Math.max(0, t);
  }

  function setOutFromPlayer() {
    apply({ start: safeStart, end: Math.max(safeStart + MIN_CLIP, playhead) });
  }

  function setLength(seconds) {
    apply({ start: safeStart, end: safeStart + seconds });
  }

  const selected = rows.map((row) => {
    const s = Number(row.start) || 0;
    const e = Number(row.end) || s;
    return e > safeStart && s < safeEnd;
  });

  return (
    <div className="manualClipPanel">
      <div className="manualTop">
      <div className="manualMedia">
      <div className="manualPlayerWrap">
        <video
          ref={videoRef}
          className="manualPlayer"
          src={`${api}/api/source-video/${encodeURIComponent(jobId)}`}
          controls
          playsInline
          preload="metadata"
          onTimeUpdate={(event) => setPlayhead(event.currentTarget.currentTime)}
          onSeeked={(event) => setPlayhead(event.currentTarget.currentTime)}
        />
      </div>
      </div>

      <div className="manualControls">
      <div className="manualTimeRow">
        <label className="manualTimeField">
          <span>Mulai</span>
          <input
            value={inDraft}
            onChange={(event) => setInDraft(event.target.value)}
            onBlur={() => {
              const parsed = parseClock(inDraft);
              if (Number.isFinite(parsed)) apply({ start: parsed, end: safeEnd });
              else setInDraft(toClock(safeStart));
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.currentTarget.blur();
            }}
            spellCheck={false}
          />
        </label>

        <label className="manualTimeField">
          <span>Selesai</span>
          <input
            value={outDraft}
            onChange={(event) => setOutDraft(event.target.value)}
            onBlur={() => {
              const parsed = parseClock(outDraft);
              if (Number.isFinite(parsed)) apply({ start: safeStart, end: parsed });
              else setOutDraft(toClock(safeEnd));
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.currentTarget.blur();
            }}
            spellCheck={false}
          />
        </label>

        <div className="manualDurationChip">
          <strong>{toClock(safeEnd - safeStart)}</strong>
          <small>durasi klip</small>
        </div>
      </div>

      <RangeSlider
        duration={total}
        start={safeStart}
        end={safeEnd}
        playhead={playhead}
        onChange={apply}
        onSeek={seek}
      />

      <div className="manualActionRow">
        <button type="button" className="resultButton" onClick={setInFromPlayer}>
          ⟦ Set IN di {toClock(playhead)}
        </button>
        <button type="button" className="resultButton" onClick={setOutFromPlayer}>
          Set OUT di {toClock(playhead)} ⟧
        </button>
        <button
          type="button"
          className="resultButton"
          onClick={() => {
            anchorRef.current = null;
            seek(safeStart);
          }}
        >
          ▶ Putar dari awal klip
        </button>
      </div>

      <div className="manualActionRow">
        <span className="manualHint">Durasi cepat:</span>
        {[15, 30, 45, 60].map((seconds) => (
          <button
            key={seconds}
            type="button"
            className={`manualChip ${Math.abs(safeEnd - safeStart - seconds) < 0.6 ? "isActive" : ""}`}
            onClick={() => setLength(seconds)}
          >
            {seconds}s
          </button>
        ))}
      </div>

      <button
        type="button"
        className="manualRenderButton"
        onClick={onRender}
        disabled={Boolean(rendering)}
      >
        {rendering ? "Merender klip…" : `✂ Render klip ${toClock(safeEnd - safeStart)}`}
      </button>

      {renderError ? <div className="errorMessage">{renderError}</div> : null}

      {resultUrl ? (
        <button
          type="button"
          className="manualPreviewButton"
          onClick={() => setPreviewOpen(true)}
        >
          ▶ Preview hasil render
        </button>
      ) : null}

      {previewOpen && resultUrl ? (
        <PreviewDialog url={resultUrl} onClose={() => setPreviewOpen(false)} />
      ) : null}
      </div>
      </div>

      <div className="manualTranscriptHeader">
        <div>
          <strong>Transkrip</strong>
          <small>
            Klik satu kalimat untuk memilihnya. Klik kalimat lain untuk memperpanjang
            rentang sampai kalimat itu.
          </small>
        </div>
        <input
          className="manualTranscriptSearch"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Cari kata…"
          spellCheck={false}
        />
      </div>

      <div className="manualTranscript" role="list">
        {rows.map((row, index) => {
          const isOn = selected[index];
          return (
            <div
              key={`${row.start}-${index}`}
              role="listitem"
              className={`manualTranscriptRow ${isOn ? "isSelected" : ""}`}
            >
              <button
                type="button"
                className="manualTranscriptTime"
                title="Putar dari kalimat ini"
                onClick={() => seek(Number(row.start) || 0)}
              >
                {toClock(row.start)}
              </button>
              <button
                type="button"
                className="manualTranscriptText"
                onClick={() => pickSentence(row)}
              >
                {String(row.text || "").trim() || "…"}
              </button>
            </div>
          );
        })}
        {rows.length === 0 && (
          <p className="manualTranscriptEmpty">
            Transkrip tidak tersedia atau tidak ada kata yang cocok.
          </p>
        )}
      </div>
    </div>
  );
}
