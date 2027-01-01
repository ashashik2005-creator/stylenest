/* ============================================================================
   StyleNest — Workspace Cosmic Obsidian Atmosphere & Locked-60fps Motion
   Designed for instant page switching and zero-jank native scrolling on both
   desktop and mobile GPUs. Zero wheel hijacking, zero blur thrashing.
   ============================================================================ */

(function () {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  const isMobile = window.innerWidth < 920;

  // 1. Ultra-light drifting starfield (~24fps ambient — silky visual, tiny GPU cost)
  const canvas = document.getElementById("sn-app-canvas");
  if (canvas && canvas.getContext && !reducedMotion) {
    const ctx = canvas.getContext("2d", { alpha: true });
    const vars = getComputedStyle(document.documentElement);
    const colA = vars.getPropertyValue("--sn-accent-rim-soft").trim() || "rgba(236,197,252,0.7)";
    const colB = vars.getPropertyValue("--sn-text").trim() || "rgba(255,255,255,0.6)";

    const count = isMobile ? 22 : 42;
    const stars = Array.from({ length: count }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.6 + Math.random() * 1.15,
      a: 0.14 + Math.random() * 0.38,
      vx: (Math.random() - 0.5) * 0.00014,
      vy: -0.00006 - Math.random() * 0.00012,
      tw: Math.random() * Math.PI * 2,
      tint: Math.random() > 0.62,
    }));

    let rafId = null;
    let lastDraw = 0;
    const FRAME_INTERVAL = 42; // ~24fps ambient twinkle leaves full GPU headroom for scrolling
    let w = window.innerWidth;
    let h = window.innerHeight;

    const resize = () => {
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = w;
      canvas.height = h;
    };
    resize();
    window.addEventListener("resize", resize, { passive: true });

    const draw = (t) => {
      if (document.hidden) {
        rafId = null;
        return;
      }
      if (t - lastDraw >= FRAME_INTERVAL) {
        lastDraw = t;
        ctx.clearRect(0, 0, w, h);
        for (let i = 0; i < stars.length; i++) {
          const s = stars[i];
          s.x = (s.x + s.vx + 1) % 1;
          s.y = (s.y + s.vy + 1) % 1;
          const pulse = 0.68 + 0.32 * Math.sin(t * 0.0018 + s.tw);
          ctx.globalAlpha = s.a * pulse;
          ctx.fillStyle = s.tint ? colA : colB;
          ctx.beginPath();
          ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }
      rafId = requestAnimationFrame(draw);
    };
    rafId = requestAnimationFrame(draw);

    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (rafId) cancelAnimationFrame(rafId);
        rafId = null;
      } else if (!rafId) {
        lastDraw = 0;
        rafId = requestAnimationFrame(draw);
      }
    });
  }

  // 2. GPU-only top scroll-progress hairline + gentle nebula & hero-aurora parallax (cached maxScroll)
  const progressBar = document.querySelector(".sn-scroll-progress-bar");
  const nebula = document.querySelector(".sn-app-nebula");
  const heroGlows = Array.from(document.querySelectorAll(".sn-page-hero-glow, .sn-dash-hero-aurora"));
  if ((progressBar || nebula || heroGlows.length) && !reducedMotion) {
    let ticking = false;
    let maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);

    const refreshBounds = () => {
      maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    };
    window.addEventListener("resize", refreshBounds, { passive: true });
    window.addEventListener("load", refreshBounds, { passive: true });

    const updateScrollFx = () => {
      ticking = false;
      const y = window.scrollY || 0;
      const p = Math.max(0, Math.min(1, y / maxScroll));
      if (progressBar) progressBar.style.transform = `scaleX(${p.toFixed(4)})`;
      if (nebula) {
        const shift = Math.min(68, y * 0.065);
        nebula.style.transform = `translate3d(0, ${(-shift).toFixed(1)}px, 0)`;
      }
      if (heroGlows.length) {
        const glowY = Math.min(46, y * 0.14);
        const glowX = Math.min(18, y * 0.04);
        for (let i = 0; i < heroGlows.length; i++) {
          heroGlows[i].style.transform = `translate3d(${(-glowX).toFixed(1)}px, ${glowY.toFixed(1)}px, 0)`;
        }
      }
    };
    updateScrollFx();
    window.addEventListener(
      "scroll",
      () => {
        if (!ticking) {
          ticking = true;
          requestAnimationFrame(updateScrollFx);
        }
      },
      { passive: true }
    );
  }

  // 3. Hardware-accelerated IntersectionObserver scroll reveals (fast, silky, never stuck hidden)
  const revealTargets = Array.from(
    document.querySelectorAll(
      ".sn-app-main .sn-dash-hero, .sn-app-main .sn-page-hero, .sn-app-main .sn-bento-card, .sn-app-main .sn-card, .sn-app-main .sn-stat-card, .sn-app-main .sn-garment-card, .sn-app-main .sn-filter-bar, .sn-app-main .sn-dropzone, .sn-app-main .sn-state-box, .sn-app-main .sn-queue-item"
    )
  );

  if (revealTargets.length && !reducedMotion && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        for (let i = 0; i < entries.length; i++) {
          const entry = entries[i];
          if (entry.isIntersecting) {
            entry.target.classList.add("is-cosmic-in");
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.05, rootMargin: "0px 0px 48px 0px" }
    );

    const viewH = window.innerHeight;
    let visibleIdx = 0;
    revealTargets.forEach((el, idx) => {
      if (el.getBoundingClientRect().top < viewH * 0.98) {
        // Gentle staggered arrival for above-the-fold cards (instant feeling, never blank!)
        const delay = Math.min(260, visibleIdx * 42);
        visibleIdx++;
        el.classList.add("sn-enter-item");
        el.style.animationDelay = `${delay}ms`;
        el.classList.add("is-cosmic-in");
      } else {
        el.classList.add("sn-cosmic-reveal");
        el.style.transitionDelay = `${(idx % 4) * 45}ms`;
        observer.observe(el);
      }
    });
  } else {
    revealTargets.forEach((el) => el.classList.add("is-cosmic-in"));
  }

  // 4. rAF-throttled pointer-tracking liquid-glass sheen (desktop fine pointer only)
  if (finePointer && !reducedMotion) {
    const main = document.getElementById("main-content");
    if (main) {
      let activeCard = null;
      let pendingEv = null;
      let sheenRaf = false;

      const applySheen = () => {
        sheenRaf = false;
        const ev = pendingEv;
        pendingEv = null;
        if (!ev) return;
        const card = ev.target.closest(".sn-dash-hero, .sn-page-hero, .sn-bento-card, .sn-card, .sn-stat-card, .sn-garment-card, .sn-filter-bar, .sn-dropzone");
        if (!card) {
          if (activeCard) {
            activeCard.style.removeProperty("--gx");
            activeCard.style.removeProperty("--gy");
            activeCard = null;
          }
          return;
        }
        activeCard = card;
        const r = card.getBoundingClientRect();
        const x = ((ev.clientX - r.left) / Math.max(1, r.width)) * 100;
        const y = ((ev.clientY - r.top) / Math.max(1, r.height)) * 100;
        card.style.setProperty("--gx", `${x.toFixed(1)}%`);
        card.style.setProperty("--gy", `${y.toFixed(1)}%`);
      };

      main.addEventListener(
        "pointermove",
        (ev) => {
          pendingEv = ev;
          if (!sheenRaf) {
            sheenRaf = true;
            requestAnimationFrame(applySheen);
          }
        },
        { passive: true }
      );
      main.addEventListener(
        "pointerleave",
        () => {
          if (activeCard) {
            activeCard.style.removeProperty("--gx");
            activeCard.style.removeProperty("--gy");
            activeCard = null;
          }
        },
        { passive: true }
      );
    }
  }
  // 5. Smooth SVG ring sweep & real metric count-up on Dashboard load
  const ringArcs = document.querySelectorAll(".sn-dash-ring-arc[data-ring-pct]");
  if (ringArcs.length) {
    const CIRC = 314.16;
    ringArcs.forEach((arc) => {
      const pct = Math.max(0, Math.min(100, Number(arc.getAttribute("data-ring-pct")) || 0));
      const targetOffset = CIRC * (1 - pct / 100);
      if (reducedMotion) {
        arc.style.strokeDashoffset = String(targetOffset);
      } else {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            arc.style.strokeDashoffset = String(targetOffset);
          });
        });
      }
    });
  }

  const counters = document.querySelectorAll(".sn-count-up[data-target]");
  if (counters.length && !reducedMotion) {
    counters.forEach((el) => {
      const target = Number(el.getAttribute("data-target"));
      if (!Number.isFinite(target) || target <= 0) return;
      const start = performance.now();
      const duration = 850;
      const tick = (now) => {
        const p = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - p, 3);
        el.textContent = String(Math.round(target * eased));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
  }

  // 6. Signature landing-navbar per-character staggered lavender wave-roll inside the workspace
  if (!reducedMotion) {
    const splitCharWave = (host, textNode, stepMs, maxDelay) => {
      if (!host || !textNode || textNode.dataset.snSplit === "1") return;
      const text = (textNode.textContent || "").trim();
      if (!text || text.length > 34) return;
      textNode.dataset.snSplit = "1";
      if (!host.hasAttribute("aria-label")) host.setAttribute("aria-label", text);
      host.classList.add("sn-char-link");

      const buildRow = (cls) => {
        const row = document.createElement("span");
        row.className = cls;
        row.setAttribute("aria-hidden", "true");
        [...text].forEach((ch, idx) => {
          const span = document.createElement("span");
          span.className = "sn-char";
          span.style.transitionDelay = `${Math.min(idx * stepMs, maxDelay)}ms`;
          span.textContent = ch === " " ? "\u00A0" : ch;
          row.appendChild(span);
        });
        return row;
      };

      const mask = document.createElement("span");
      mask.className = "sn-char-mask";
      mask.appendChild(buildRow("sn-char-row is-orig"));
      mask.appendChild(buildRow("sn-char-row is-clone"));
      textNode.textContent = "";
      textNode.appendChild(mask);
    };

    const SKIP_IDS = new Set([
      "sn-upload-all",
      "sn-clear-queue",
      "sn-camera-capture",
      "sn-camera-flip",
      "sn-camera-fallback",
      "sn-crop-apply",
      "sn-crop-add-copy",
      "sn-crop-rotate",
      "sn-crop-reset",
    ]);

    // Sidebar links + CTA + Log out (keep icons & badges untouched!)
    document
      .querySelectorAll(".sn-sidebar-cta, .sn-sidebar-link, .sn-sidebar-group-summary")
      .forEach((link) => {
        const innerLabel = link.querySelector(":scope > span > span");
        const directLabel = Array.from(link.querySelectorAll(":scope > span")).find(
          (s) => !s.classList.contains("sn-nav-badge") && !s.classList.contains("sn-saved-looks-count") && s.children.length === 0
        );
        const labelSpan = innerLabel || directLabel;
        if (labelSpan && !labelSpan.hasAttribute("data-closet-badge")) {
          splitCharWave(link, labelSpan, 18, 220);
        }
      });

    // Major workspace buttons & Bento titles (skip dynamic JS-updated labels!)
    document
      .querySelectorAll(".sn-app-main .btn-sn-primary, .sn-app-main .btn-sn-outline, .sn-app-main .btn-sn-plum, .sn-app-main .btn-sn-coral, .sn-voice-fab")
      .forEach((btn) => {
        if (SKIP_IDS.has(btn.id) || btn.hasAttribute("data-detect-location") || btn.hasAttribute("data-contrast-toggle") || btn.hasAttribute("data-text-size-toggle") || btn.hasAttribute("data-voice-prompt")) return;
        const innerSpan = btn.querySelector(":scope > span:not([data-loc-label]):not([data-state-label])");
        if (innerSpan && innerSpan.children.length === 0) {
          splitCharWave(btn, innerSpan, 16, 200);
        } else if (btn.children.length === 0) {
          splitCharWave(btn, btn, 16, 200);
        }
      });

    document.querySelectorAll(".sn-bento-card").forEach((card) => {
      const titleEl = card.querySelector(".sn-bento-title");
      if (titleEl) splitCharWave(card, titleEl, 18, 200);
    });

    // Trigger wave cleanly on click/tap too (so touch devices & clicks always feel alive)
    document.addEventListener("pointerdown", (ev) => {
      const link = ev.target.closest(".sn-char-link");
      if (!link) return;
      link.classList.add("is-char-wave");
      window.setTimeout(() => link.classList.remove("is-char-wave"), 520);
    }, { passive: true });
  }
})();
