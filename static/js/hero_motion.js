/* StyleNest — Interactive Hero & Auth Live Motion (UI only, reduced-motion safe) */
(() => {
  "use strict";

  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. Hero interactive switcher ("Both", "Evening", "Everyday") with smooth cross-pulse & ripple
  const heroStage = document.querySelector("[data-hero-interactive]");
  if (heroStage) {
    const heroImg = heroStage.querySelector("[data-hero-img]");
    const matchText = heroStage.querySelector("[data-hero-match]");
    const weatherText = heroStage.querySelector("[data-hero-weather]");
    const dotsWrap = heroStage.querySelector("[data-hero-dots]");
    const tabs = heroStage.querySelectorAll("[data-hero-tab]");

    const PRESETS = {
      both: {
        src: heroStage.getAttribute("data-img-duo"),
        match: "94% Outfit Match",
        weather: "Today · 22°C Clear",
        dots: ["sn-dot-slate", "sn-dot-ivory", "sn-dot-lavender"],
      },
      solo: {
        src: heroStage.getAttribute("data-img-rack"),
        match: "96% Closet Match",
        weather: "Clean & ready · 6 pcs",
        dots: ["sn-dot-rose", "sn-dot-ivory", "sn-dot-navy"],
      },
      atelier: {
        src: heroStage.getAttribute("data-img-atelier"),
        match: "92% Evening Match",
        weather: "Night out · 19°C Cool",
        dots: ["sn-dot-plum", "sn-dot-ivory", "sn-dot-slate"],
      },
    };

    const spawnRipple = (el, ev) => {
      if (reduced || !el) return;
      const r = el.getBoundingClientRect();
      const s = document.createElement("span");
      s.className = "sn-click-ripple";
      s.style.left = `${(ev.clientX || r.left + r.width / 2) - r.left}px`;
      s.style.top = `${(ev.clientY || r.top + r.height / 2) - r.top}px`;
      el.appendChild(s);
      setTimeout(() => s.remove(), 650);
    };

    tabs.forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        const key = btn.getAttribute("data-hero-tab");
        const data = PRESETS[key];
        if (!data || !heroImg) return;
        tabs.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        spawnRipple(btn, ev);

        if (!reduced) {
          heroImg.classList.add("is-swapping");
          setTimeout(() => {
            heroImg.src = data.src;
            heroImg.classList.remove("is-swapping");
          }, 170);
        } else {
          heroImg.src = data.src;
        }
        if (matchText) matchText.textContent = data.match;
        if (weatherText) weatherText.textContent = data.weather;
        if (dotsWrap) {
          dotsWrap.innerHTML = "";
          data.dots.forEach((cls) => {
            const dot = document.createElement("span");
            dot.className = `sn-chip-dot ${cls}`;
            dotsWrap.appendChild(dot);
          });
        }
      });
    });

    // Click the image itself for a playful subtle pulse
    heroImg?.addEventListener("click", (ev) => {
      if (reduced) return;
      heroImg.classList.remove("is-pulse");
      void heroImg.offsetWidth;
      heroImg.classList.add("is-pulse");
      spawnRipple(heroStage.querySelector(".sn-hero-live-visual"), ev);
    });
  }

  // 2. Smooth 3D cursor tilt on [data-tilt-stage] elements (desktop hover only)
  const canHover = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  if (!reduced && canHover) {
    document.querySelectorAll("[data-tilt-stage]").forEach((el) => {
      let raf = null;
      let tx = 0;
      let ty = 0;
      const apply = () => {
        el.style.transform = `perspective(1100px) rotateX(${tx}deg) rotateY(${ty}deg)`;
        raf = null;
      };
      el.addEventListener("pointermove", (ev) => {
        const rect = el.getBoundingClientRect();
        const px = (ev.clientX - rect.left) / rect.width - 0.5;
        const py = (ev.clientY - rect.top) / rect.height - 0.5;
        tx = (-py * 7).toFixed(2);
        ty = (px * 9).toFixed(2);
        if (!raf) raf = requestAnimationFrame(apply);
      });
      el.addEventListener("pointerleave", () => {
        tx = 0;
        ty = 0;
        if (!raf) raf = requestAnimationFrame(apply);
      });
    });
  }

  // 3. Interactive Mood Pills inside Auth Showcase Half-Bleed Panel (/login & /register)
  document.querySelectorAll("[data-auth-moods]").forEach((group) => {
    const scope = group.closest(".sn-auth-half-bleed") || group.closest(".sn-auth-showcase-wrap");
    const scoreEl = scope?.querySelector("[data-auth-score]");
    const labelEl = scope?.querySelector("[data-auth-label]");
    const MOODS = {
      office: { score: "94% Outfit Match", label: "Crisp · Work ready" },
      evening: { score: "96% Evening Match", label: "Satin · Dinner out" },
      weekend: { score: "91% Easy Match", label: "Relaxed · Clean" },
    };
    group.querySelectorAll("[data-mood]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const m = MOODS[btn.getAttribute("data-mood")];
        if (!m) return;
        group.querySelectorAll("[data-mood]").forEach((b) => {
          b.classList.toggle("is-active", b === btn);
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
        if (scoreEl) scoreEl.textContent = m.score;
        if (labelEl) labelEl.textContent = m.label;
      });
    });
  });
})();
