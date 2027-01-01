/* StyleNest Stage 6 — Planner calendar & Insights/History tabs */
(() => {
  "use strict";

  // 1. Calendar cell click -> prefill scheduler date & focus
  const dateInput = document.getElementById("plan-date");
  const schedulerCard = document.getElementById("sn-scheduler-card");

  const focusScheduler = (isoDate) => {
    if (dateInput && isoDate) {
      dateInput.value = isoDate;
    }
    if (schedulerCard) {
      const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      schedulerCard.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
      if (dateInput) {
        setTimeout(() => dateInput.focus({ preventScroll: true }), reduced ? 0 : 250);
      }
    }
  };

  document.querySelectorAll("[data-cal-date]").forEach((cell) => {
    const activate = () => {
      document.querySelectorAll("[data-cal-date].is-selected").forEach((c) => c.classList.remove("is-selected"));
      cell.classList.add("is-selected");
      focusScheduler(cell.getAttribute("data-cal-date"));
    };
    cell.addEventListener("click", (e) => {
      if (e.target.closest("a, button, form")) return;
      activate();
    });
    cell.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });

  document.querySelectorAll("[data-open-scheduler]").forEach((btn) => {
    btn.addEventListener("click", () => focusScheduler(dateInput ? dateInput.value : ""));
  });

  // 2. Planner source toggle (saved outfit vs individual clean pieces)
  const savedWrap = document.getElementById("plan-saved-wrap");
  const itemsWrap = document.getElementById("plan-items-wrap");
  const outfitSelect = document.getElementById("plan-outfit-id");
  document.querySelectorAll("[data-plan-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-plan-mode");
      document.querySelectorAll("[data-plan-mode]").forEach((b) => {
        b.classList.toggle("is-selected", b === btn);
      });
      if (mode === "saved") {
        if (savedWrap) savedWrap.classList.remove("d-none");
        if (itemsWrap) itemsWrap.classList.add("d-none");
      } else {
        if (savedWrap) savedWrap.classList.add("d-none");
        if (itemsWrap) itemsWrap.classList.remove("d-none");
        if (outfitSelect) outfitSelect.value = "";
      }
    });
  });

  // 3. Insights / History tab switching with URL sync
  const tabButtons = document.querySelectorAll("[data-insights-tab]");
  const panelOverview = document.getElementById("panel-overview");
  const panelHistory = document.getElementById("panel-history");

  if (tabButtons.length && panelOverview && panelHistory) {
    tabButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-insights-tab");
        const isHistory = target === "history";
        panelOverview.classList.toggle("d-none", isHistory);
        panelHistory.classList.toggle("d-none", !isHistory);
        tabButtons.forEach((b) => {
          const active = b.getAttribute("data-insights-tab") === target;
          b.classList.toggle("is-selected", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        try {
          const url = new URL(window.location.href);
          if (isHistory) url.searchParams.set("tab", "history");
          else url.searchParams.delete("tab");
          window.history.replaceState({}, "", url.toString());
        } catch (err) {
          // Non-fatal
        }
      });
    });
  }
})();
