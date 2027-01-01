/* ============================================================================
   StyleNest — Always-Dark Accessibility Controller
   Manages Dark High Contrast ([data-contrast="high"]) and Larger Text
   ([data-text-size="large"]) persisted cleanly in localStorage.
   ============================================================================ */

(function () {
  "use strict";

  const CONTRAST_KEY = "sn_contrast";
  const TEXT_KEY = "sn_text_size";
  const root = document.documentElement;

  function applyContrast(mode) {
    if (mode === "high") {
      root.setAttribute("data-contrast", "high");
    } else {
      root.removeAttribute("data-contrast");
    }
    document.querySelectorAll("[data-contrast-toggle]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(mode === "high"));
      const lbl = btn.querySelector("[data-state-label]");
      if (lbl) lbl.textContent = mode === "high" ? "High contrast: On" : "High contrast: Off";
    });
  }

  function applyTextSize(mode) {
    if (mode === "large") {
      root.setAttribute("data-text-size", "large");
    } else {
      root.removeAttribute("data-text-size");
    }
    document.querySelectorAll("[data-text-size-toggle]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(mode === "large"));
      const lbl = btn.querySelector("[data-state-label]");
      if (lbl) lbl.textContent = mode === "large" ? "Larger text: On (18px)" : "Larger text: Off";
    });
  }

  try {
    applyContrast(localStorage.getItem(CONTRAST_KEY));
    applyTextSize(localStorage.getItem(TEXT_KEY));
  } catch {
    applyContrast(null);
    applyTextSize(null);
  }

  document.addEventListener("click", (event) => {
    const cBtn = event.target.closest("[data-contrast-toggle]");
    if (cBtn) {
      const next = root.getAttribute("data-contrast") === "high" ? "normal" : "high";
      try { localStorage.setItem(CONTRAST_KEY, next); } catch {}
      applyContrast(next);
      return;
    }

    const tBtn = event.target.closest("[data-text-size-toggle]");
    if (tBtn) {
      const next = root.getAttribute("data-text-size") === "large" ? "normal" : "large";
      try { localStorage.setItem(TEXT_KEY, next); } catch {}
      applyTextSize(next);
    }
  });

  window.addEventListener("storage", (e) => {
    if (e.key === CONTRAST_KEY) applyContrast(e.newValue);
    if (e.key === TEXT_KEY) applyTextSize(e.newValue);
  });
})();
