/* StyleNest — Scroll & Hover Motion Choreography (Motion Only)
   Uses vanilla JavaScript + GSAP ScrollTrigger + Lenis.
   Zero changes to colours, fonts, text, images, sections, links, backend or .env.
   Transform + opacity only for smooth 60fps scrolling (bi-directional).
   Simplified on mobile (< 992px); fully respects prefers-reduced-motion.

   Mapping to existing StyleNest elements:
   1. Hero heading moves up while outfits preview lifts & straightens (.sn-couple-head, .sn-couple-stage)
   2. Brief pin on hero outfits preview (closest existing element; no phone mockup exists)
   3. Pinned "How it works" steps 1 -> 4, reversing cleanly 4 -> 1 on scroll up (#how-it-works)
   4. Word-by-word scroll reveal on headings & paragraphs (transform + opacity only)
   5. Feature cards move at distinct vertical speeds (#features .sn-sc-arch-cell)
   6. Existing banners & images rise gently (capsule rack card, photo, CTA card, constellation)
   7. Smooth hover effects on buttons & cards (preserved & conflict-free) */
(() => {
  "use strict";

  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const canHover = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  if (reduced) return;

  /* --------------------------------------------------------------------------
     1. HOVER & BUTTON MICRO-ANIMATIONS (preserved & conflict-free)
     -------------------------------------------------------------------------- */
  const splitLinkChars = (el, opts = {}) => {
    if (!el || el.dataset.snSplit === "1") return;
    if (el.closest(".sn-app-shell")) return;
    const text = (el.textContent || "").trim();
    if (!text || el.children.length > 0) return;

    const stepMs = opts.stepMs || 18;
    const maxDelay = opts.maxDelay || 220;

    el.dataset.snSplit = "1";
    if (!el.hasAttribute("aria-label")) el.setAttribute("aria-label", text);
    el.classList.add("sn-char-link");
    if (opts.inheritClone) el.classList.add("sn-char-inherit");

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

    el.textContent = "";
    const mask = document.createElement("span");
    mask.className = "sn-char-mask";
    mask.appendChild(buildRow("sn-char-row is-orig"));
    mask.appendChild(buildRow("sn-char-row is-clone"));
    el.appendChild(mask);
  };

  if (canHover) {
    document
      .querySelectorAll(".sn-pill-links a, .sn-sc-footer-links a, .sn-sc-footer-email, .sn-auth-switch-link")
      .forEach((link) => splitLinkChars(link, { stepMs: 18, maxDelay: 220 }));

    document
      .querySelectorAll(".sn-overlay-list a > span:last-child")
      .forEach((span) => splitLinkChars(span, { stepMs: 22, maxDelay: 260 }));

    document.querySelectorAll(".btn-sn-primary").forEach((btn) => {
      if (btn.closest(".sn-app-shell")) return;
      btn.classList.add("sn-btn-silk");
      splitLinkChars(btn, { stepMs: 13, maxDelay: 170, inheritClone: true });
    });

    document.querySelectorAll(".btn-sn-ghost").forEach((btn) => {
      if (btn.closest(".sn-app-shell")) return;
      btn.classList.add("sn-btn-sweep");
      splitLinkChars(btn, { stepMs: 16, maxDelay: 180 });
    });

    document.querySelectorAll(".btn-sn-outline").forEach((btn) => {
      if (btn.closest(".sn-app-shell")) return;
      btn.classList.add("sn-btn-trace");
      splitLinkChars(btn, { stepMs: 13, maxDelay: 180 });
    });

    // Smooth spring magnetic cursor pull on landing buttons
    document.querySelectorAll(".btn-sn-primary, .btn-sn-outline").forEach((btn) => {
      if (btn.closest(".sn-app-shell")) return;
      let tx = 0, ty = 0, cx = 0, cy = 0, active = false, raf = null;
      const step = () => {
        cx += (tx - cx) * 0.18;
        cy += (ty - cy) * 0.18;
        const rot = Math.max(-1.2, Math.min(1.2, cx * 0.08));
        btn.style.transform = `translate3d(${cx.toFixed(2)}px, ${cy.toFixed(2)}px, 0) rotate(${rot.toFixed(2)}deg)`;
        if (active || Math.abs(tx - cx) > 0.05 || Math.abs(ty - cy) > 0.05) {
          raf = requestAnimationFrame(step);
        } else {
          btn.style.transform = "";
          raf = null;
        }
      };
      btn.addEventListener("pointerenter", () => {
        active = true;
        if (!raf) raf = requestAnimationFrame(step);
      });
      btn.addEventListener("pointermove", (ev) => {
        const r = btn.getBoundingClientRect();
        tx = ((ev.clientX - r.left) / r.width - 0.5) * 14;
        ty = ((ev.clientY - r.top) / r.height - 0.5) * 10;
      });
      btn.addEventListener("pointerleave", () => {
        active = false;
        tx = 0;
        ty = 0;
        if (!raf) raf = requestAnimationFrame(step);
      });
    });

    // Pointer-tracking radial spotlight glow (--mx, --my)
    const attachSpotlight = (el) => {
      let raf = null, px = "50%", py = "50%";
      const paint = () => {
        el.style.setProperty("--mx", px);
        el.style.setProperty("--my", py);
        raf = null;
      };
      el.addEventListener("pointermove", (ev) => {
        const r = el.getBoundingClientRect();
        px = `${(((ev.clientX - r.left) / r.width) * 100).toFixed(1)}%`;
        py = `${(((ev.clientY - r.top) / r.height) * 100).toFixed(1)}%`;
        if (!raf) raf = requestAnimationFrame(paint);
      });
    };
    document
      .querySelectorAll(".sn-sc-rim-card, .sn-sc-arch-cell, .sn-sc-footer-wordmark")
      .forEach(attachSpotlight);

    // Subtle 3D inner-panel tilt on step cards (outer transform stays owned by GSAP)
    document.querySelectorAll(".sn-sc-rim-card").forEach((card) => {
      const inner = card.querySelector(".sn-sc-rim-inner");
      if (!inner) return;
      let raf = null, rx = 0, ry = 0;
      const paint = () => {
        inner.style.transform = `perspective(900px) rotateX(${rx}deg) rotateY(${ry}deg)`;
        raf = null;
      };
      card.addEventListener("pointermove", (ev) => {
        const r = card.getBoundingClientRect();
        const px = (ev.clientX - r.left) / r.width - 0.5;
        const py = (ev.clientY - r.top) / r.height - 0.5;
        rx = (-py * 4.5).toFixed(2);
        ry = (px * 5.2).toFixed(2);
        if (!raf) raf = requestAnimationFrame(paint);
      });
      card.addEventListener("pointerleave", () => {
        rx = 0;
        ry = 0;
        if (raf) cancelAnimationFrame(raf);
        inner.style.transform = "";
      });
    });

    // Constellation orbital pause on card/core hover
    const constellation = document.querySelector(".sn-constellation");
    if (constellation) {
      constellation.querySelectorAll(".sn-const-card, .sn-const-core").forEach((node) => {
        node.addEventListener("pointerenter", () => constellation.classList.add("is-paused"));
        node.addEventListener("pointerleave", () => constellation.classList.remove("is-paused"));
      });
    }
  }

  // Click press ripple on landing CTAs
  document.querySelectorAll(".btn-sn-primary, .btn-sn-outline, .btn-sn-ghost").forEach((btn) => {
    if (btn.closest(".sn-app-shell")) return;
    btn.addEventListener("pointerdown", (ev) => {
      const r = btn.getBoundingClientRect();
      const ripple = document.createElement("span");
      ripple.className = "sn-press-ripple";
      const size = Math.max(r.width, r.height) * 1.4;
      ripple.style.width = `${size}px`;
      ripple.style.height = `${size}px`;
      ripple.style.left = `${ev.clientX - r.left}px`;
      ripple.style.top = `${ev.clientY - r.top}px`;
      btn.appendChild(ripple);
      ripple.addEventListener("animationend", () => ripple.remove(), { once: true });
    });
  });

  /* --------------------------------------------------------------------------
     2. WORD-BY-WORD SPLITTER (skips inline SVG/icon pills; preserves <em>)
     -------------------------------------------------------------------------- */
  const splitWordsPreserve = (root) => {
    if (!root || root.dataset.snWordsSplit === "1") return [];
    root.dataset.snWordsSplit = "1";
    const tokens = [];
    const walker = (node) => {
      [...node.childNodes].forEach((child) => {
        if (child.nodeType === Node.TEXT_NODE) {
          const text = child.textContent || "";
          if (!text.trim()) return;
          const frag = document.createDocumentFragment();
          text.split(/(\s+)/).forEach((part) => {
            if (!part) return;
            if (/^\s+$/.test(part)) {
              frag.appendChild(document.createTextNode(part));
            } else {
              const sp = document.createElement("span");
              sp.className = "sn-word-token";
              sp.textContent = part;
              frag.appendChild(sp);
              tokens.push(sp);
            }
          });
          node.replaceChild(frag, child);
        } else if (child.nodeType === Node.ELEMENT_NODE) {
          // Keep inline SVG icon pills intact as a single unit
          if (child.classList.contains("sn-sc-inline-pill") || child.tagName === "SVG") return;
          walker(child);
        }
      });
    };
    walker(root);
    return tokens;
  };

  /* --------------------------------------------------------------------------
     3. GSAP + SCROLLTRIGGER BI-DIRECTIONAL CHOREOGRAPHY (transform + opacity)
     -------------------------------------------------------------------------- */
  const initScrollChoreography = () => {
    if (!window.gsap || !window.ScrollTrigger) {
      document
        .querySelectorAll(".sn-motion-reveal, .sn-sc-inline-pill, .sn-constellation")
        .forEach((el) => el.classList.add("is-inview"));
      return;
    }

    const gsap = window.gsap;
    const ScrollTrigger = window.ScrollTrigger;
    gsap.registerPlugin(ScrollTrigger);
    ScrollTrigger.config({ ignoreMobileResize: true, limitCallbacks: true });

    // Split headings & paragraphs once (pure text wrapping, zero copy/style changes)
    const statementTitleWords = splitWordsPreserve(document.querySelector(".sn-sc-statement-title"));
    const copyWords = splitWordsPreserve(document.querySelector(".sn-sc-statement-copy"));
    const wordBlocks = [
      ...document.querySelectorAll(
        ".sn-sc-section-h2, .sn-sc-card-h2, .sn-sc-neon-inner .col-lg-5 > p, .sn-sc-cta-inner > p"
      ),
    ].map((el) => ({ el, words: splitWordsPreserve(el) }));

    const navLogo = document.querySelector(".sn-pill-nav .sn-brand img");
    const heroSection = document.querySelector(".sn-hero-couple");
    const heroHead = document.querySelector(".sn-couple-head");
    const heroStage = document.querySelector(".sn-couple-stage");
    const heroFoot = document.querySelector(".sn-couple-foot");
    const menFig = document.querySelector(".sn-hero-couple .sn-float-men");
    const womenFig = document.querySelector(".sn-hero-couple .sn-float-women");
    const chipL = document.querySelector(".sn-couple-chip-l");
    const chipR = document.querySelector(".sn-couple-chip-r");
    const statementSection = document.querySelector(".sn-sc-statement");
    const ringsSection = document.querySelector(".sn-rings-section");
    const ringsAura = document.querySelector(".sn-rings-aura");
    const ringsWheel = document.querySelector(".sn-rings-wheel");
    const centerRing = document.querySelector(".sn-ring-c");
    const outerRings = [...document.querySelectorAll(".sn-ring-o")];
    const ringsCaption = document.querySelector(".sn-rings-caption");
    const constC1 = document.querySelector(".sn-const-c1");
    const constC2 = document.querySelector(".sn-const-c2");
    const hwSection = document.querySelector("#how-it-works");
    const hwBg = document.querySelector(".sn-sc-hw-bg-text");
    const hwCards = [...document.querySelectorAll(".sn-sc-hw-grid .sn-sc-rim-card")];
    const rackSection = document.querySelector(".sn-sc-stack-section");
    const deckB1 = document.querySelector(".sn-deck-b1");
    const deckB2 = document.querySelector(".sn-deck-b2");
    const mockPhone = document.querySelector(".sn-mock-phone");
    const mockTablet = document.querySelector(".sn-mock-tablet");
    const mtFills = [...document.querySelectorAll(".sn-mt-fill")];
    const ctaCard = document.querySelector(".sn-sc-cta-section .sn-sc-neon-card");
    const waveBand = document.querySelector(".sn-wave-band");
    const waveLines = document.querySelector(".sn-wave-lines");
    const waveWordmark = document.querySelector(".sn-wave-wordmark");
    const footerWordmark = document.querySelector(".sn-sc-footer-wordmark");

    const mm = gsap.matchMedia();

    // ----- DESKTOP (>= 992px): Full pinned storytelling & distinct speeds -----
    mm.add("(min-width: 992px)", () => {
      // 1 & 2. Hero silky continuous scroll handoff (ZERO stutter-pin, complete uncropped mesh fading smoothly into black!)
      if (heroSection) {
        if (heroHead) gsap.set(heroHead, { opacity: 1, y: 0 });
        if (heroFoot) gsap.set(heroFoot, { opacity: 1, y: 0 });
        const heroTl = gsap.timeline({
          scrollTrigger: {
            trigger: heroSection,
            start: "top top",
            end: "bottom top",
            scrub: 0.15,
          },
        });
        if (heroHead) {
          heroTl.fromTo(heroHead, { y: 0, opacity: 1 }, { y: -56, opacity: 0, ease: "power1.in" }, 0);
        }
        if (heroStage) {
          heroTl.fromTo(
            heroStage,
            { y: 0, scale: 1, opacity: 1 },
            { y: -32, scale: 0.88, opacity: 0, ease: "none" },
            0
          );
        }
        if (chipL) heroTl.fromTo(chipL, { x: 0, y: 0, opacity: 1 }, { x: -30, y: -24, opacity: 0, ease: "none" }, 0);
        if (chipR) heroTl.fromTo(chipR, { x: 0, y: 0, opacity: 1 }, { x: 30, y: -24, opacity: 0, ease: "none" }, 0);
        if (heroFoot) {
          heroTl.fromTo(heroFoot, { y: 0, opacity: 1 }, { y: -18, opacity: 0, ease: "none" }, 0);
        }
      }

      // Navbar logo subtle scroll rotation
      if (navLogo) {
        gsap.to(navLogo, {
          rotation: 540,
          ease: "none",
          scrollTrigger: {
            trigger: document.body,
            start: "top top",
            end: "bottom bottom",
            scrub: 0.15,
          },
        });
      }

      // 1B. EXACT 5-STAGE STICKY 7-CIRCLE SEED OF LIFE (Image 1 -> 2 -> 3 -> 4 -> 5!)
      // Single ScrollTrigger over CSS sticky stage — ZERO pin jump, exact bi-directional reverse!
      // Image 1 (t=0.00): Pure black, opacity 0
      // Image 2 (t=0.14): Faint dim grey wide spread (d=460px)
      // Image 3 (t=0.38): Crisp white wide hexagon (d=285px), bottom/center brighten first
      // Image 4 (t=0.62): Equal non-touching hexagon ring with clean gap (d=202px) + charcoal halo
      // Image 5 (t=0.88): Exact Seed of Life flower lock (d=R=78px, all 6 pass through exact center!)
      if (ringsSection && outerRings.length) {
        const ringTl = gsap.timeline({
          scrollTrigger: {
            trigger: ringsSection,
            start: "top 95%",
            end: "bottom bottom",
            scrub: 0.15,
          },
        });

        if (ringsAura) {
          ringTl.fromTo(
            ringsAura,
            { opacity: 0, scale: 0.78 },
            { opacity: 0.92, scale: 1.04, duration: 0.52, ease: "power1.out" },
            0.28
          );
        }

        if (centerRing) {
          ringTl.fromTo(
            centerRing,
            { opacity: 0, scale: 0.9, svgOrigin: "300 300" },
            { opacity: 1, scale: 1, svgOrigin: "300 300", duration: 0.24, ease: "power2.out" },
            0.06
          );
        }

        outerRings.forEach((circle) => {
          const dx = parseFloat(circle.dataset.dx || "0");
          const dy = parseFloat(circle.dataset.dy || "0");
          const delay = parseFloat(circle.dataset.delay || "0");

          // Image 1 -> 2 -> 3: emerge invisible from wide screen edges, brighten staggered (bottom first!)
          ringTl.fromTo(
            circle,
            { x: dx * 460, y: dy * 460, opacity: 0 },
            { x: dx * 285, y: dy * 285, opacity: 1, duration: 0.30, ease: "power1.out" },
            0.04 + delay
          );
          // Image 3 -> 4: gather into the crisp non-touching gap hexagon (d = 202px)
          ringTl.to(
            circle,
            { x: dx * 202, y: dy * 202, duration: 0.22, ease: "power1.inOut" },
            0.44
          );
          // Image 4 -> 5: lock cleanly inward into exact Seed of Life flower (d = R = 78px)
          ringTl.to(
            circle,
            { x: dx * 78, y: dy * 78, duration: 0.28, ease: "power2.inOut" },
            0.66
          );
        });

        // Subtle crisp hold & slight lock breathe once Seed of Life completes
        if (ringsWheel) {
          ringTl.fromTo(
            ringsWheel,
            { scale: 1, rotation: 0, svgOrigin: "300 300" },
            { scale: 1.03, rotation: 0, svgOrigin: "300 300", duration: 0.14, ease: "power1.out" },
            0.90
          );
        }

        if (ringsCaption) {
          ringTl.fromTo(
            ringsCaption,
            { opacity: 0, y: 12 },
            { opacity: 0.85, y: 0, duration: 0.16, ease: "power2.out" },
            0.84
          );
        }
      }

      // 4. Word-by-word scrubbed reveals (strictly transform + opacity, bi-directional)
      // 4. Word-by-word scrubbed reveals (strictly transform + opacity, bi-directional)
      if (statementSection && statementTitleWords.length) {
        gsap.fromTo(
          statementTitleWords,
          { opacity: 0.22, y: 18 },
          {
            opacity: 1,
            y: 0,
            stagger: 0.08,
            ease: "none",
            scrollTrigger: {
              trigger: statementSection,
              start: "top 86%",
              end: "top 44%",
              scrub: 0.15,
            },
          }
        );
      }

      if (statementSection && copyWords.length) {
        gsap.fromTo(
          copyWords,
          { opacity: 0.2, y: 12 },
          {
            opacity: 1,
            y: 0,
            stagger: 0.04,
            ease: "none",
            scrollTrigger: {
              trigger: statementSection,
              start: "top 74%",
              end: "top 22%",
              scrub: 0.15,
            },
          }
        );
      }

      wordBlocks.forEach(({ el, words }) => {
        if (!words.length) return;
        gsap.fromTo(
          words,
          { opacity: 0.2, y: 14 },
          {
            opacity: 1,
            y: 0,
            stagger: 0.055,
            ease: "none",
            scrollTrigger: {
              trigger: el,
              start: "top 88%",
              end: "top 54%",
              scrub: 0.15,
            },
          }
        );
      });

      // 6a. Constellation images opposing light vertical parallax
      if (statementSection && (constC1 || constC2)) {
        const pTl = gsap.timeline({
          scrollTrigger: {
            trigger: statementSection,
            start: "top bottom",
            end: "bottom top",
            scrub: 0.15,
          },
        });
        if (constC1) pTl.fromTo(constC1, { y: 38 }, { y: -38, ease: "none" }, 0);
        if (constC2) pTl.fromTo(constC2, { y: -26 }, { y: 42, ease: "none" }, 0);
      }

      // 3. Multi-layer silky scroll wave for classic 4-column "Simple Every Morning" (NO pin trap, ALL 4 cards 100% bright & unclipped!)
      if (hwSection && hwCards.length) {
        const hwLines = hwBg ? [...hwBg.querySelectorAll("span")] : [];
        if (hwLines.length >= 2) {
          const bgTl = gsap.timeline({
            scrollTrigger: {
              trigger: hwSection,
              start: "top 95%",
              end: "bottom 5%",
              scrub: 0.15,
            },
          });
          bgTl.fromTo(
            hwLines[0],
            { x: -38, y: 42, opacity: 0.68 },
            { x: 38, y: -34, opacity: 0.94, ease: "none" },
            0
          );
          bgTl.fromTo(
            hwLines[1],
            { x: 42, y: 24, opacity: 0.72 },
            { x: -42, y: -26, opacity: 0.96, ease: "none" },
            0
          );
        }

        // Distinct continuous vertical wave + subtle tilt straightening + internal icon depth parallax
        const waveConfigs = [
          { fromY: 86, toY: -18, rot: -2.2, iconFrom: 16, iconTo: -12 },
          { fromY: 132, toY: 8, rot: 1.9, iconFrom: 22, iconTo: -16 },
          { fromY: 74, toY: -22, rot: -1.7, iconFrom: 14, iconTo: -10 },
          { fromY: 144, toY: 12, rot: 2.3, iconFrom: 24, iconTo: -18 },
        ];

        hwCards.forEach((card, i) => {
          const cfg = waveConfigs[i % waveConfigs.length];
          gsap.fromTo(
            card,
            { y: cfg.fromY, rotate: cfg.rot, scale: 0.955, opacity: 0.86 },
            {
              y: cfg.toY,
              rotate: 0,
              scale: 1,
              opacity: 1,
              ease: "none",
              scrollTrigger: {
                trigger: hwSection,
                start: "top 96%",
                end: "bottom 14%",
                scrub: 0.15,
              },
            }
          );

          const icon = card.querySelector(".sn-sc-step-icon");
          if (icon) {
            gsap.fromTo(
              icon,
              { y: cfg.iconFrom, scale: 0.9 },
              {
                y: cfg.iconTo,
                scale: 1.05,
                ease: "none",
                scrollTrigger: {
                  trigger: hwSection,
                  start: "top 94%",
                  end: "bottom 16%",
                  scrub: 0.15,
                },
              }
            );
          }
        });
      }
    });

    // ----- DESKTOP: Banners, images & feature cards at distinct speeds -----
    mm.add("(min-width: 992px)", () => {
      // 6b. Stacked Cosmic Showcase Banners — stay 100% CRISP BRIGHT (opacity: 1) the entire time you read them!
      // Light beam blooms brightly as each card enters view, and softly recedes ONLY once its bottom leaves screen (bi-directional!)
      [deckB1, deckB2].forEach((card) => {
        if (!card) return;
        const beam = card.querySelector(".sn-deck-beam");
        const glow = card.querySelector(".sn-sc-neon-glow");

        gsap.fromTo(
          card,
          { y: 36, scale: 0.975, opacity: 0.72 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            ease: "none",
            scrollTrigger: { trigger: card, start: "top 95%", end: "top 72%", scrub: 0.15 },
          }
        );

        // Gently dim ONLY once the card's bottom is actually exiting the top of the screen
        gsap.to(card, {
          scale: 0.96,
          opacity: 0.72,
          y: -18,
          ease: "none",
          immediateRender: false,
          scrollTrigger: { trigger: card, start: "bottom 32%", end: "bottom 0%", scrub: 0.15 },
        });

        // Dramatic electric-violet light beam blooms in as card appears & softly dims on exit (both directions!)
        if (beam) {
          gsap.fromTo(
            beam,
            { opacity: 0.2, scale: 0.86, x: -24 },
            {
              opacity: 1,
              scale: 1.06,
              x: 0,
              ease: "none",
              scrollTrigger: { trigger: card, start: "top 92%", end: "top 38%", scrub: 0.15 },
            }
          );
          gsap.to(beam, {
            opacity: 0.26,
            scale: 0.94,
            ease: "none",
            immediateRender: false,
            scrollTrigger: { trigger: card, start: "bottom 36%", end: "bottom 2%", scrub: 0.15 },
          });
        }

        if (glow) {
          gsap.fromTo(
            glow,
            { opacity: 0.28 },
            {
              opacity: 0.82,
              ease: "none",
              scrollTrigger: { trigger: card, start: "top 90%", end: "top 46%", scrub: 0.15 },
            }
          );
        }
      });

      if (mockPhone && deckB1) {
        gsap.fromTo(
          mockPhone,
          { y: 74, transformPerspective: 1100, rotateX: 11, rotateY: -9, scale: 0.94 },
          {
            y: 0,
            transformPerspective: 1100,
            rotateX: 0,
            rotateY: 0,
            scale: 1,
            ease: "none",
            scrollTrigger: { trigger: deckB1, start: "top 92%", end: "top 28%", scrub: 0.15 },
          }
        );
        const mpGauge = mockPhone.querySelector(".sn-mp-gauge");
        if (mpGauge) {
          gsap.fromTo(
            mpGauge,
            { scale: 0.84, opacity: 0.55 },
            {
              scale: 1,
              opacity: 1,
              ease: "none",
              scrollTrigger: { trigger: deckB1, start: "top 80%", end: "top 34%", scrub: 0.15 },
            }
          );
        }
      }

      if (mockTablet && deckB2) {
        gsap.fromTo(
          mockTablet,
          { y: 72, x: 26, transformPerspective: 1200, rotateY: 11, rotateX: 6, scale: 0.95 },
          {
            y: 0,
            x: 0,
            transformPerspective: 1200,
            rotateY: 0,
            rotateX: 0,
            scale: 1,
            ease: "none",
            scrollTrigger: { trigger: deckB2, start: "top 92%", end: "top 28%", scrub: 0.15 },
          }
        );
        const mtKpis = [...mockTablet.querySelectorAll(".sn-mt-kpi")];
        if (mtKpis.length) {
          gsap.fromTo(
            mtKpis,
            { y: 20, opacity: 0.45 },
            {
              y: 0,
              opacity: 1,
              stagger: 0.08,
              ease: "none",
              scrollTrigger: { trigger: deckB2, start: "top 76%", end: "top 30%", scrub: 0.15 },
            }
          );
        }
      }

      const b2Feats = deckB2 ? [...deckB2.querySelectorAll(".sn-deck-feat")] : [];
      if (b2Feats.length) {
        gsap.fromTo(
          b2Feats,
          { y: 24, opacity: 0.5 },
          {
            y: 0,
            opacity: 1,
            stagger: 0.07,
            ease: "none",
            scrollTrigger: { trigger: deckB2, start: "top 82%", end: "top 38%", scrub: 0.15 },
          }
        );
      }

      if (mtFills.length && deckB2) {
        gsap.fromTo(
          mtFills,
          { scaleX: 0.25 },
          {
            scaleX: 1,
            stagger: 0.08,
            ease: "none",
            scrollTrigger: { trigger: deckB2, start: "top 68%", end: "top 26%", scrub: 0.15 },
          }
        );
      }

      // Subtle cursor light-shift across Banner 1 & Banner 2 beams (desktop hover)
      if (canHover) {
        [deckB1, deckB2].forEach((card) => {
          if (!card) return;
          const beam = card.querySelector(".sn-deck-beam");
          if (!beam) return;
          card.addEventListener("pointermove", (ev) => {
            const r = card.getBoundingClientRect();
            const px = (ev.clientX - r.left) / r.width - 0.5;
            const py = (ev.clientY - r.top) / r.height - 0.5;
            beam.style.translate = `${(px * 26).toFixed(1)}px ${(py * 18).toFixed(1)}px`;
          });
          card.addEventListener("pointerleave", () => {
            beam.style.translate = "";
          });
        });
      }

      // 5. Wave ribbon diagonal drift + massive wordmark parallax (bi-directional)
      if (waveBand) {
        const waveTl = gsap.timeline({
          scrollTrigger: {
            trigger: waveBand,
            start: "top bottom",
            end: "bottom top",
            scrub: 0.15,
          },
        });
        if (waveLines) waveTl.fromTo(waveLines, { x: -48, y: 18 }, { x: 48, y: -22, ease: "none" }, 0);
        if (waveWordmark) {
          waveTl.fromTo(
            waveWordmark,
            { y: 42, scale: 0.94, opacity: 0.45 },
            { y: -22, scale: 1.02, opacity: 1, ease: "none" },
            0
          );
        }
      }

      // 6f. Final CTA banner rises gently (completes crisply even on shorter laptops)
      if (ctaCard) {
        gsap.fromTo(
          ctaCard,
          { y: 48, scale: 0.965, opacity: 0.48 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            ease: "none",
            scrollTrigger: {
              trigger: ctaCard,
              start: "top 95%",
              end: "top 64%",
              scrub: 0.15,
            },
          }
        );
      }

      // Footer wordmark rise (reaches full brightness cleanly at bottom of any screen)
      if (footerWordmark) {
        gsap.fromTo(
          footerWordmark,
          { y: 28, scale: 0.96, opacity: 0.48 },
          {
            y: 0,
            scale: 1,
            opacity: 1,
            ease: "none",
            scrollTrigger: {
              trigger: footerWordmark,
              start: "top 98%",
              end: "top 82%",
              scrub: 0.15,
            },
          }
        );
      }
    });

    // ----- MOBILE / TABLET (< 992px): Simplified, zero pinning, smooth -----
    mm.add("(max-width: 991.98px)", () => {
      if (heroHead) {
        gsap.set(heroHead, { opacity: 1 });
        gsap.fromTo(
          heroHead,
          { y: 0, opacity: 1 },
          {
            y: -12,
            opacity: 1,
            ease: "none",
            scrollTrigger: { trigger: heroSection, start: "top top", end: "bottom top", scrub: 0.15 },
          }
        );
      }
      if (heroStage) {
        gsap.fromTo(
          heroStage,
          { y: 8, scale: 0.98 },
          {
            y: -18,
            scale: 1.01,
            ease: "none",
            scrollTrigger: { trigger: heroSection, start: "top top", end: "bottom top", scrub: 0.15 },
          }
        );
      }

      if (ringsSection && outerRings.length) {
        const mobRingTl = gsap.timeline({
          scrollTrigger: {
            trigger: ringsSection,
            start: "top 82%",
            end: "bottom bottom",
            scrub: 0.15,
          },
        });
        if (centerRing) {
          mobRingTl.fromTo(centerRing, { opacity: 0, scale: 0.88, svgOrigin: "300 300" }, { opacity: 1, scale: 1, svgOrigin: "300 300", duration: 0.3 }, 0.05);
        }
        outerRings.forEach((circle) => {
          const dx = parseFloat(circle.dataset.dx || "0");
          const dy = parseFloat(circle.dataset.dy || "0");
          mobRingTl.fromTo(circle, { x: dx * 210, y: dy * 210, opacity: 0 }, { x: dx * 185, y: dy * 185, opacity: 0.9, duration: 0.32 }, 0.06);
          mobRingTl.to(circle, { x: dx * 78, y: dy * 78, opacity: 1, duration: 0.46 }, 0.38);
        });
        if (ringsCaption) {
          mobRingTl.fromTo(ringsCaption, { opacity: 0, y: 10 }, { opacity: 0.85, y: 0, duration: 0.25 }, 0.72);
        }
      }

      if (statementTitleWords.length && statementSection) {
        gsap.fromTo(
          statementTitleWords,
          { opacity: 0.28 },
          {
            opacity: 1,
            stagger: 0.06,
            ease: "none",
            scrollTrigger: { trigger: statementSection, start: "top 88%", end: "top 55%", scrub: 0.4 },
          }
        );
      }
      if (copyWords.length && statementSection) {
        gsap.fromTo(
          copyWords,
          { opacity: 0.25 },
          {
            opacity: 1,
            stagger: 0.035,
            ease: "none",
            scrollTrigger: { trigger: statementSection, start: "top 80%", end: "top 40%", scrub: 0.4 },
          }
        );
      }

      wordBlocks.forEach(({ el, words }) => {
        if (!words.length) return;
        gsap.fromTo(
          words,
          { opacity: 0.25, y: 8 },
          {
            opacity: 1,
            y: 0,
            stagger: 0.04,
            ease: "none",
            scrollTrigger: { trigger: el, start: "top 90%", end: "top 64%", scrub: 0.4 },
          }
        );
      });

      hwCards.forEach((card) => {
        gsap.fromTo(
          card,
          { opacity: 0.72, y: 20 },
          {
            opacity: 1,
            y: 0,
            ease: "none",
            scrollTrigger: { trigger: card, start: "top 95%", end: "top 72%", scrub: 0.25 },
          }
        );
      });

      if (mockPhone && deckB1) {
        gsap.fromTo(mockPhone, { y: 28 }, { y: 0, ease: "none", scrollTrigger: { trigger: deckB1, start: "top 92%", end: "top 50%", scrub: 0.25 } });
      }
      if (mockTablet && deckB2) {
        gsap.fromTo(mockTablet, { y: 28 }, { y: 0, ease: "none", scrollTrigger: { trigger: deckB2, start: "top 92%", end: "top 50%", scrub: 0.25 } });
      }
      if (mtFills.length && deckB2) {
        gsap.fromTo(mtFills, { scaleX: 0.3 }, { scaleX: 1, ease: "none", scrollTrigger: { trigger: deckB2, start: "top 78%", end: "top 38%", scrub: 0.25 } });
      }
    });

    // Lightweight opacity+transform reveal for inline icon pills & constellation
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-inview");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.14, rootMargin: "0px 0px -6% 0px" }
    );
    document.querySelectorAll(".sn-sc-inline-pill, .sn-constellation").forEach((el) => {
      el.classList.add("sn-motion-reveal");
      io.observe(el);
    });

    window.addEventListener("load", () => ScrollTrigger.refresh(), { once: true });
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(() => ScrollTrigger.refresh());
    }
  };

  // Continuous alive 3D woven silk cloud + touch/tap bloom + cursor spring-parallax + scroll depth dissolve
  const heroInteractive = document.querySelector(".sn-hero-couple");
  if (heroInteractive) {
    const meshBg = heroInteractive.querySelector(".sn-hero-mesh-bg");
    const sculpture = heroInteractive.querySelector(".sn-logo-sculpture");
    const ring1 = heroInteractive.querySelector(".sn-lsc-ring-1");
    const ring2 = heroInteractive.querySelector(".sn-lsc-ring-2");
    const core = heroInteractive.querySelector(".sn-lsc-core");
    const mark = heroInteractive.querySelector(".sn-lsc-mark");
    const glowBg = heroInteractive.querySelector(".sn-couple-glow");
    let tx = 0, ty = 0, cx = 0, cy = 0;
    let pulse = 0, pulseVel = 0;
    let touching = false;
    let smoothScroll = 0;
    let raf = null;
    let heroH = Math.max(1, heroInteractive.offsetHeight || window.innerHeight);

    const updateHeroH = () => {
      heroH = Math.max(1, heroInteractive.offsetHeight || window.innerHeight);
    };
    window.addEventListener("resize", updateHeroH, { passive: true });

    const ensureLoop = () => {
      if (!raf) raf = requestAnimationFrame(tick);
    };

    const tick = (now) => {
      raf = null;
      if (document.hidden) return;
      const yNow = window.scrollY || 0;
      // Stop RAF completely when offscreen — 0% CPU while scrolling lower sections!
      if (yNow > heroH * 1.4 && smoothScroll >= 1.38 && pulse < 0.01 && !touching) {
        return;
      }
      const rawScroll = Math.max(0, Math.min(1.6, yNow / heroH));
      smoothScroll += (rawScroll - smoothScroll) * 0.22;

      // Soft idle 3D silk breathing (always silky-alive, never frozen)
      const t = now * 0.00052;
      const idleX = Math.sin(t) * 14 + Math.cos(t * 0.58) * 6;
      const idleY = Math.cos(t * 0.82) * 9 + Math.sin(t * 0.44) * 4;
      const idleRot = Math.sin(t * 0.6) * 1.6;
      const idleScale = 1.035 + Math.sin(t * 0.9) * 0.024;

      // Spring-damped pointer/touch follow + decaying tap bloom pulse
      cx += (tx - cx) * 0.085;
      cy += (ty - cy) * 0.085;
      pulseVel += -pulse * 0.045;
      pulseVel *= 0.84;
      pulse = Math.max(0, pulse + pulseVel);

      if (meshBg) {
        const scrollYShift = smoothScroll * 108;
        const scrollScale = smoothScroll * 0.085;
        const scrollRot = smoothScroll * 4.2;
        const mx = idleX + cx * 30;
        const my = idleY + cy * 20 + scrollYShift;
        const ms = idleScale + scrollScale + pulse * 0.055 + (touching ? 0.028 : 0);
        const mr = idleRot + cx * 2.4 + scrollRot;
        const mOp = Math.max(0, Math.min(1, 0.94 * (1 - smoothScroll * 0.78)));
        meshBg.style.transform = `translate3d(${mx.toFixed(1)}px, ${my.toFixed(1)}px, 0) scale(${ms.toFixed(3)}) rotate(${mr.toFixed(2)}deg)`;
        meshBg.style.opacity = mOp.toFixed(3);
      }

      if (glowBg) {
        const gOp = Math.max(0, 0.22 + pulse * 0.14) * Math.max(0, 1 - smoothScroll * 0.92);
        glowBg.style.opacity = gOp.toFixed(3);
      }

      if (sculpture) {
        const scScale = 1 + pulse * 0.065;
        sculpture.style.translate = `${(cx * 15).toFixed(1)}px ${(cy * 11).toFixed(1)}px`;
        sculpture.style.rotate = `${(cx * 2.6 + Math.sin(t * 0.7) * 0.9).toFixed(2)}deg`;
        sculpture.style.scale = scScale.toFixed(3);
      }
      if (ring1) {
        ring1.style.translate = `${(cx * -9).toFixed(1)}px ${(cy * -7).toFixed(1)}px`;
      }
      if (ring2) {
        ring2.style.translate = `${(cx * 11).toFixed(1)}px ${(cy * 8).toFixed(1)}px`;
      }
      if (core) {
        core.style.setProperty("--lx", `${(36 + cx * 34).toFixed(1)}%`);
        core.style.setProperty("--ly", `${(30 + cy * 30).toFixed(1)}%`);
        core.style.transform = `perspective(900px) rotateX(${(-cy * 15).toFixed(2)}deg) rotateY(${(cx * 17).toFixed(2)}deg)`;
      }
      if (mark) {
        mark.style.translate = `${(cx * 12).toFixed(1)}px ${(cy * 9).toFixed(1)}px`;
        mark.style.rotate = `${(cx * 5).toFixed(2)}deg`;
      }

      raf = requestAnimationFrame(tick);
    };

    const setPointer = (clientX, clientY, isActive) => {
      const r = heroInteractive.getBoundingClientRect();
      tx = Math.max(-1, Math.min(1, ((clientX - r.left) / r.width - 0.5) * 2));
      ty = Math.max(-1, Math.min(1, ((clientY - r.top) / r.height - 0.5) * 2));
      touching = isActive;
      ensureLoop();
    };

    const triggerBloom = () => {
      pulse = Math.min(1.2, pulse + 0.85);
      pulseVel = 0.08;
      ensureLoop();
    };

    window.addEventListener("scroll", () => {
      if ((window.scrollY || 0) <= heroH * 1.45) ensureLoop();
    }, { passive: true });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && (window.scrollY || 0) <= heroH * 1.45) ensureLoop();
    });

    heroInteractive.addEventListener("pointermove", (ev) => {
      if (ev.pointerType === "touch" && !touching) return;
      setPointer(ev.clientX, ev.clientY, true);
    });
    heroInteractive.addEventListener("pointerdown", (ev) => {
      setPointer(ev.clientX, ev.clientY, true);
      triggerBloom();
    });
    heroInteractive.addEventListener("pointerup", () => {
      touching = false;
      tx = 0;
      ty = 0;
    });
    heroInteractive.addEventListener("pointerleave", () => {
      touching = false;
      tx = 0;
      ty = 0;
    });
    heroInteractive.addEventListener("touchmove", (ev) => {
      if (!ev.touches || !ev.touches[0]) return;
      setPointer(ev.touches[0].clientX, ev.touches[0].clientY, true);
    }, { passive: true });
    heroInteractive.addEventListener("touchend", () => {
      touching = false;
      tx = 0;
      ty = 0;
    }, { passive: true });

    raf = requestAnimationFrame(tick);
  }

  // Subtle desktop cursor parallax on /login & /register atelier photo + liquid glass sheen on card
  const authCosmic = document.querySelector(".sn-auth-cosmic");
  if (authCosmic && canHover) {
    const authImg = authCosmic.querySelector(".sn-auth-half-img");
    const authCard = authCosmic.querySelector(".sn-auth-card-cosmic");
    let raf = null, mx = 0, my = 0;
    const paint = () => {
      if (authImg) authImg.style.transform = `scale(1.04) translate3d(${(-mx * 12).toFixed(1)}px, ${(-my * 9).toFixed(1)}px, 0)`;
      raf = null;
    };
    authCosmic.addEventListener("pointermove", (ev) => {
      const r = authCosmic.getBoundingClientRect();
      mx = (ev.clientX - r.left) / r.width - 0.5;
      my = (ev.clientY - r.top) / r.height - 0.5;
      if (!raf) raf = requestAnimationFrame(paint);
    });
    authCosmic.addEventListener("pointerleave", () => {
      mx = 0;
      my = 0;
      if (authImg) authImg.style.transform = "";
    });
    if (authCard) {
      let cRaf = null, gx = "50%", gy = "24%";
      const paintGlass = () => {
        authCard.style.setProperty("--gx", gx);
        authCard.style.setProperty("--gy", gy);
        cRaf = null;
      };
      authCard.addEventListener("pointermove", (ev) => {
        const r = authCard.getBoundingClientRect();
        gx = `${(((ev.clientX - r.left) / r.width) * 100).toFixed(1)}%`;
        gy = `${(((ev.clientY - r.top) / r.height) * 100).toFixed(1)}%`;
        if (!cRaf) cRaf = requestAnimationFrame(paintGlass);
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initScrollChoreography, { once: true });
  } else {
    initScrollChoreography();
  }
})();
