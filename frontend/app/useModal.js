"use client";

// Perilaku dialog yang dipakai bersama: Escape menutup, scroll halaman dikunci,
// fokus masuk ke dialog dan Tab berputar di dalamnya.
//
// Penting: callback ditahan di ref dan effect hanya bergantung pada `open`.
// Kalau `onClose` masuk dependency, effect akan jalan ulang setiap render
// (setiap ketikan!) dan sempat memindahkan fokus keluar dari kolom isian.

import { useEffect, useRef } from "react";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), video[controls], [tabindex]:not([tabindex="-1"])';

// Kolom isian lebih penting daripada tombol tutup saat dialog dibuka.
const FIRST_FIELD = 'input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled])';

export default function useModal(open, onClose, options = {}) {
  const ref = useRef(null);
  const closeRef = useRef(onClose);
  const initialFocus = options.initialFocus ?? null;

  closeRef.current = onClose;

  useEffect(() => {
    if (!open) return undefined;
    const node = ref.current;
    const previousFocus = document.activeElement;

    const focusables = () =>
      Array.from(node?.querySelectorAll(FOCUSABLE) || []).filter(
        (el) => el.offsetParent !== null
      );

    const target =
      (initialFocus && node?.querySelector(initialFocus)) ||
      node?.querySelector(FIRST_FIELD) ||
      node?.querySelector(".dialogClose") ||
      focusables()[0];
    if (target) target.focus();

    const onKey = (event) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        closeRef.current?.();
        return;
      }
      // Backspace di luar kolom isian tidak boleh dianggap navigasi mundur.
      if (event.key === "Backspace") {
        const el = event.target;
        const editable =
          el instanceof HTMLElement &&
          (el.isContentEditable ||
            ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
        if (!editable) event.preventDefault();
        return;
      }
      if (event.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) {
        event.preventDefault();
        return;
      }
      const firstEl = items[0];
      const lastEl = items[items.length - 1];
      if (event.shiftKey && document.activeElement === firstEl) {
        event.preventDefault();
        lastEl.focus();
      } else if (!event.shiftKey && document.activeElement === lastEl) {
        event.preventDefault();
        firstEl.focus();
      }
    };

    window.addEventListener("keydown", onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      if (previousFocus && typeof previousFocus.focus === "function") {
        previousFocus.focus();
      }
    };
    // Sengaja tanpa onClose: lihat catatan di atas.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialFocus]);

  return ref;
}
