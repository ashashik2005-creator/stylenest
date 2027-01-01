/* ============================================================================
   StyleNest — Signature 60fps Motion Architecture
   Transform + opacity only, pauses on document.hidden, respects
   prefers-reduced-motion and low-power device guards.
   ============================================================================ */

(function () {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  const lowPower =
    window.innerWidth < 920 ||
    (typeof navigator.hardwareConcurrency === "number" && navigator.hardwareConcurrency <= 4);

  const cssVars = getComputedStyle(document.documentElement);
  const accentCol = cssVars.getPropertyValue("--sn-accent").trim() || "rgba(96,165,250,0.8)";
  const textCol = cssVars.getPropertyValue("--sn-text").trim() || "rgba(248,250,252,0.8)";
  const ctaCol = cssVars.getPropertyValue("--sn-cta-solid").trim() || "rgba(20,110,245,0.9)";

  function initPreloader() {
    const loader = document.getElementById("sn-preloader");
    if (!loader) return;
    if (reducedMotion) { loader.remove(); return; }

    // Skip only when returning internally from another StyleNest page (plays on fresh visits & reloads)
    const navEntry = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
    const sameOriginRef = document.referrer && document.referrer.startsWith(window.location.origin);
    if (sameOriginRef && navEntry && navEntry.type === "navigate") {
      loader.remove();
      return;
    }

    // Lightweight drifting obsidian starfield canvas (respects document.hidden)
    const canvas = loader.querySelector(".sn-intro-stars");
    let starRaf = null;
    let alive = true;
    let onResize = null;
    if (canvas && canvas.getContext) {
      const ctx = canvas.getContext("2d");
      const count = window.innerWidth < 768 ? 42 : 76;
      const stars = Array.from({ length: count }, () => ({
        x: Math.random(),
        y: Math.random(),
        r: 0.6 + Math.random() * 1.45,
        a: 0.22 + Math.random() * 0.62,
        vx: (Math.random() - 0.5) * 0.00018,
        vy: -0.00008 - Math.random() * 0.00016,
        tw: Math.random() * Math.PI * 2,
        hue: Math.random() > 0.72,
      }));
      onResize = () => {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
      };
      onResize();
      window.addEventListener("resize", onResize, { passive: true });

      const drawStars = (t) => {
        if (!alive || document.hidden) return;
        const w = canvas.width;
        const h = canvas.height;
        ctx.clearRect(0, 0, w, h);
        for (const s of stars) {
          s.x = (s.x + s.vx + 1) % 1;
          s.y = (s.y + s.vy + 1) % 1;
          const pulse = 0.65 + 0.35 * Math.sin(t * 0.0028 + s.tw);
          ctx.globalAlpha = s.a * pulse;
          ctx.fillStyle = s.hue ? accentCol : textCol;
          ctx.beginPath();
          ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
        starRaf = requestAnimationFrame(drawStars);
      };
      starRaf = requestAnimationFrame(drawStars);
    }

    document.documentElement.classList.add("sn-intro-active");

    const timers = [];
    const finish = (manual = false) => {
      if (!alive) return;
      alive = false;
      timers.forEach((id) => window.clearTimeout(id));
      if (starRaf) cancelAnimationFrame(starRaf);
      if (onResize) window.removeEventListener("resize", onResize);
      if (manual) loader.classList.add("is-skip");
      document.documentElement.classList.add("sn-intro-releasing");
      document.documentElement.classList.remove("sn-intro-active");
      loader.classList.add("is-done");
      window.setTimeout(() => {
        loader.remove();
        document.documentElement.classList.remove("sn-intro-releasing");
      }, manual ? 420 : 1380);
      window.removeEventListener("keydown", onKey);
    };
    const onKey = (ev) => {
      if (ev.key === "Escape" || ev.key === "Enter" || ev.key === " ") finish(true);
    };
    loader.addEventListener("click", () => finish(true), { once: true });
    window.addEventListener("keydown", onKey);

    // Compute exact half-gap once so GPU-only translate3d merges "style" + "nest" with zero reflow jitter
    const setMergeOffset = () => {
      const slot = loader.querySelector(".sn-intro-logo-slot");
      if (!slot) return;
      const rect = slot.getBoundingClientRect();
      const cs = getComputedStyle(slot);
      const total = rect.width + parseFloat(cs.marginLeft || "0") + parseFloat(cs.marginRight || "0");
      loader.style.setProperty("--sn-merge-x", `${(total * 0.5).toFixed(2)}px`);
    };

    // Slow measured timeline matching 20-07-08.mp4 (~5.6s full dissolve; 100% GPU compositor; tap/Esc skips)
    requestAnimationFrame(() => {
      if (!alive) return;
      setMergeOffset();
      loader.classList.add("is-logo");                                             // Act 1: glowing StyleNest logo fades in
      timers.push(window.setTimeout(() => loader.classList.add("is-turn"), 420));   // Act 2: slow silky 360 turn (finishes cleanly at 2070ms)
      timers.push(window.setTimeout(() => {
        setMergeOffset();
        loader.classList.add("is-split");                                           // Act 3: style [logo] nest glides out GPU-smooth
      }, 2080));
      timers.push(window.setTimeout(() => {
        setMergeOffset();
        loader.classList.add("is-merge");                                           // Act 4: logo fades & wings kiss into stylenest
      }, 3420));
      timers.push(window.setTimeout(() => finish(false), 4560));                    // Act 5: 1.25s silky cross-dissolve into hero
    });
  }

  function initScrollChrome() {
    const navShell = document.querySelector(".sn-pill-nav-shell");
    const progressBar = document.querySelector(".sn-scroll-progress-bar");
    let ticking = false;
    function update() {
      const y = window.scrollY || 0;
      if (navShell) navShell.classList.toggle("is-scrolled", y > 40);
      if (progressBar) {
        const docH = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        progressBar.style.transform = `scaleX(${Math.min(1, Math.max(0, y / docH))})`;
      }
      ticking = false;
    }
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    update();
  }

  function initScrollStorytelling() {
    const revealEls = document.querySelectorAll("[data-reveal]");
    const scrubContainers = document.querySelectorAll("[data-scrub-words]");
    const counters = document.querySelectorAll("[data-counter]");

    scrubContainers.forEach((el) => {
      if (el.dataset.splitDone) return;
      el.dataset.splitDone = "1";
      const tokens = el.textContent.trim().split(/\s+/);
      el.textContent = "";
      tokens.forEach((word, i) => {
        const sp = document.createElement("span");
        sp.className = "sn-scrub-word";
        sp.textContent = word;
        el.appendChild(sp);
        if (i < tokens.length - 1) el.appendChild(document.createTextNode(" "));
      });
    });

    if (reducedMotion) {
      revealEls.forEach((el) => el.classList.add("is-visible"));
      document.querySelectorAll(".sn-scrub-word").forEach((w) => w.classList.add("is-lit"));
      counters.forEach((c) => { c.textContent = c.dataset.counter + (c.dataset.suffix || ""); });
      return;
    }

    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const target = entry.target;
        if (target.hasAttribute("data-reveal")) { target.classList.add("is-visible"); io.unobserve(target); }
        if (target.hasAttribute("data-counter")) { animateCounter(target); io.unobserve(target); }
      });
    }, { threshold: 0.16 });
    revealEls.forEach((el) => io.observe(el));
    counters.forEach((el) => io.observe(el));

    function updateScrubWords() {
      scrubContainers.forEach((container) => {
        const rect = container.getBoundingClientRect();
        const vh = window.innerHeight || 800;
        const progress = Math.min(1, Math.max(0, (vh * 0.85 - rect.top) / (vh * 0.55)));
        const words = container.querySelectorAll(".sn-scrub-word");
        const litCount = Math.round(progress * words.length);
        words.forEach((w, idx) => w.classList.toggle("is-lit", idx < litCount));
      });
    }
    window.addEventListener("scroll", updateScrubWords, { passive: true });
    updateScrubWords();
    initScrollDrawPaths();

    // Native hardware-accelerated scrolling (zero wheel hijacking or double-smoothing lag!)
    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
      anchor.addEventListener("click", (ev) => {
        const id = anchor.getAttribute("href");
        if (!id || id === "#") return;
        const target = document.querySelector(id);
        if (!target) return;
        ev.preventDefault();
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  function animateCounter(el) {
    const end = parseFloat(el.dataset.counter || "0");
    const suffix = el.dataset.suffix || "";
    const duration = 900;
    const start = performance.now();
    function step(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = `${Math.round(end * eased)}${suffix}`;
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function initScrollDrawPaths() {
    document.querySelectorAll("[data-draw-path]").forEach((path) => {
      try {
        const len = path.getTotalLength();
        path.style.strokeDasharray = `${len}`;
        path.style.strokeDashoffset = reducedMotion ? "0" : `${len}`;
        if (reducedMotion) return;
        const update = () => {
          const rect = path.getBoundingClientRect();
          const vh = window.innerHeight || 800;
          const p = Math.min(1, Math.max(0, (vh * 0.9 - rect.top) / (vh * 0.65 + rect.height)));
          path.style.strokeDashoffset = `${len * (1 - p)}`;
        };
        window.addEventListener("scroll", update, { passive: true });
        update();
      } catch {}
    });
  }

  function initShimmerCanvas(canvasId) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || reducedMotion) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    function resize() { canvas.width = Math.max(1, canvas.clientWidth); canvas.height = Math.max(1, canvas.clientHeight); }
    resize();
    window.addEventListener("resize", resize);
    const particles = Array.from({ length: 16 }, (_, i) => ({ x: Math.random(), y: Math.random(), r: 1.2 + Math.random() * 2, vy: 0.00045 + Math.random() * 0.00055, phase: Math.random() * Math.PI * 2, sky: i % 2 === 0 }));
    let last = 0;
    function loop(now) {
      if (!document.hidden && now - last >= 33) {
        last = now;
        const w = canvas.width; const h = canvas.height;
        ctx.clearRect(0, 0, w, h);
        particles.forEach((p) => {
          p.y -= p.vy * 18;
          if (p.y < -0.05) { p.y = 1.05; p.x = Math.random(); }
          const sway = Math.sin(now * 0.001 + p.phase) * 8;
          ctx.globalAlpha = p.sky ? 0.42 : 0.22;
          ctx.fillStyle = p.sky ? accentCol : textCol;
          ctx.beginPath();
          ctx.arc(p.x * w + sway, p.y * h, p.r, 0, Math.PI * 2);
          ctx.fill();
        });
      }
      requestAnimationFrame(loop);
    }
    requestAnimationFrame(loop);
  }

  function initAuthMotion() {
    const pathEl = document.getElementById("sn-auth-route-path");
    const glider = document.getElementById("sn-auth-route-glider");
    if (pathEl && glider && !reducedMotion) {
      const len = pathEl.getTotalLength();
      const samples = 120;
      const pts = Array.from({ length: samples }, (_, i) => pathEl.getPointAtLength((i / samples) * len));
      let idx = 0; let last = 0;
      function glide(now) {
        if (!document.hidden && now - last >= 33) {
          last = now;
          const pt = pts[idx % samples];
          glider.setAttribute("transform", `translate(${pt.x.toFixed(1)}, ${pt.y.toFixed(1)})`);
          idx = (idx + 1) % samples;
        }
        requestAnimationFrame(glide);
      }
      requestAnimationFrame(glide);
    }

    const showcase = document.querySelector(".sn-auth-showcase-card");
    const authPane = document.querySelector(".sn-auth-visual");
    if (showcase && authPane && finePointer && !reducedMotion) {
      authPane.addEventListener("pointermove", (e) => {
        const r = authPane.getBoundingClientRect();
        const rx = ((e.clientY - r.top) / r.height - 0.5) * -8;
        const ry = ((e.clientX - r.left) / r.width - 0.5) * 8;
        showcase.style.transform = `perspective(1000px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      });
      authPane.addEventListener("pointerleave", () => { showcase.style.transform = "perspective(1000px) rotateX(0deg) rotateY(0deg)"; });
    }

    const authCard = document.querySelector(".sn-auth-card");
    if (authCard && authCard.querySelector(".sn-field-error, .sn-alert-error") && !reducedMotion) {
      authCard.classList.add("is-shaking");
    }

    const authForm = document.querySelector("[data-auth-form]");
    if (authForm) {
      authForm.addEventListener("submit", () => {
        const submitBtn = authForm.querySelector('button[type="submit"]');
        if (submitBtn && !submitBtn.disabled) {
          submitBtn.disabled = true;
          const sp = document.createElement("span");
          sp.className = "sn-btn-spinner";
          sp.setAttribute("aria-hidden", "true");
          submitBtn.prepend(sp);
        }
      });
    }
  }

  function initHeroShowcase() {
    const frame = document.querySelector(".hero-photo-frame");
    if (!frame) return;
    if (finePointer && !reducedMotion) {
      frame.addEventListener("pointermove", (e) => {
        const r = frame.getBoundingClientRect();
        const rx = ((e.clientY - r.top) / r.height - 0.5) * -9;
        const ry = ((e.clientX - r.left) / r.width - 0.5) * 9;
        frame.style.transform = `perspective(1200px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      });
      frame.addEventListener("pointerleave", () => { frame.style.transform = "perspective(1200px) rotateX(0deg) rotateY(0deg)"; });
    }

    const mount = document.getElementById("sn-three-mount");
    if (!mount || lowPower || reducedMotion || !finePointer) return;
    const script = document.createElement("script");
    script.src = "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.min.js";
    script.async = true;
    script.onload = () => buildThreeCenterpiece(mount);
    script.onerror = () => {};
    document.head.appendChild(script);
  }

  function buildThreeCenterpiece(mount) {
    if (!window.THREE) return;
    try {
      const THREE = window.THREE;
      const w = mount.clientWidth || 400; const h = mount.clientHeight || 480;
      const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      renderer.setSize(w, h);
      mount.innerHTML = "";
      mount.appendChild(renderer.domElement);
      const fallback = mount.parentElement.querySelector(".sn-hero-stage-art");
      if (fallback) fallback.style.opacity = "0.18";
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 100);
      camera.position.set(0, 0.5, 6.2);
      scene.add(new THREE.AmbientLight(0xf8fafc, 0.72));
      const key = new THREE.DirectionalLight(0x60a5fa, 1.35);
      key.position.set(3, 5, 4);
      scene.add(key);
      const group = new THREE.Group();
      const colours = [0x182032, 0x146ef5, 0x60a5fa];
      const planes = colours.map((hex, i) => {
        const geo = new THREE.BoxGeometry(2.3 - i * 0.25, 2.8 - i * 0.3, 0.12);
        const mat = new THREE.MeshStandardMaterial({ color: hex, metalness: 0.28, roughness: 0.36, transparent: true, opacity: i === 2 ? 0.85 : 0.92 });
        const mesh = new THREE.Mesh(geo, mat);
        mesh.position.z = (i - 1) * 0.38;
        mesh.rotation.z = (i - 1) * 0.08;
        group.add(mesh);
        return mesh;
      });
      scene.add(group);
      let mx = 0; let my = 0; let spread = 0;
      const frame = mount.closest(".hero-photo-frame");
      if (frame) {
        frame.addEventListener("pointermove", (e) => { const r = frame.getBoundingClientRect(); mx = (e.clientX - r.left) / r.width - 0.5; my = (e.clientY - r.top) / r.height - 0.5; spread = 1; });
        frame.addEventListener("pointerleave", () => { mx = 0; my = 0; spread = 0; });
      }
      let rafId = 0;
      function render(now) {
        rafId = requestAnimationFrame(render);
        if (document.hidden) return;
        const t = now * 0.0007;
        group.rotation.y += (mx * 0.65 + Math.sin(t) * 0.22 - group.rotation.y) * 0.06;
        group.rotation.x += (my * -0.45 + 0.08 - group.rotation.x) * 0.06;
        planes.forEach((p, i) => { p.position.z += ((i - 1) * (0.38 + spread * 0.34) - p.position.z) * 0.08; });
        renderer.render(scene, camera);
      }
      rafId = requestAnimationFrame(render);
      window.addEventListener("pagehide", () => { cancelAnimationFrame(rafId); renderer.dispose(); });
    } catch {}
  }

  function initCarousel() {
    const viewport = document.getElementById("sn-carousel-viewport");
    if (!viewport) return;
    const cards = Array.from(viewport.querySelectorAll(".sn-carousel-card"));
    if (!cards.length) return;
    let active = 0; let dragging = false; let startX = 0; let dragOffset = 0;
    function layout() {
      const n = cards.length;
      cards.forEach((card, i) => {
        let diff = i - active;
        if (diff > n / 2) diff -= n;
        if (diff < -n / 2) diff += n;
        const shifted = diff + dragOffset / 240;
        const tx = shifted * (window.innerWidth < 640 ? 180 : 250);
        const tz = -Math.abs(shifted) * 140;
        const rotY = -shifted * 18;
        const ty = Math.abs(shifted) * 18;
        const op = Math.max(0.28, 1 - Math.abs(shifted) * 0.35);
        card.style.transform = `translate3d(${tx.toFixed(1)}px, ${ty.toFixed(1)}px, ${tz.toFixed(1)}px) rotateY(${rotY.toFixed(1)}deg)`;
        card.style.opacity = `${op.toFixed(2)}`;
        card.style.zIndex = String(10 - Math.round(Math.abs(shifted)));
        card.classList.toggle("is-active", Math.round(shifted) === 0);
      });
    }
    viewport.addEventListener("pointerdown", (e) => { dragging = true; startX = e.clientX; viewport.setPointerCapture(e.pointerId); });
    viewport.addEventListener("pointermove", (e) => { if (!dragging) return; dragOffset = e.clientX - startX; layout(); });
    function endDrag() {
      if (!dragging) return;
      dragging = false;
      if (dragOffset < -60) active = (active + 1) % cards.length;
      else if (dragOffset > 60) active = (active - 1 + cards.length) % cards.length;
      dragOffset = 0;
      layout();
    }
    viewport.addEventListener("pointerup", endDrag);
    viewport.addEventListener("pointercancel", endDrag);
    document.querySelectorAll("[data-carousel-prev]").forEach((btn) => btn.addEventListener("click", () => { active = (active - 1 + cards.length) % cards.length; layout(); }));
    document.querySelectorAll("[data-carousel-next]").forEach((btn) => btn.addEventListener("click", () => { active = (active + 1) % cards.length; layout(); }));
    window.addEventListener("resize", layout);
    layout();
  }

  function initDotMatrix() {
    const canvas = document.getElementById("sn-dot-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const host = canvas.parentElement;
    if (!ctx || !host) return;
    let pointer = { x: -999, y: -999 };
    function resize() { canvas.width = Math.max(1, host.clientWidth); canvas.height = Math.max(1, host.clientHeight); }
    resize();
    window.addEventListener("resize", resize);
    host.addEventListener("pointermove", (e) => { const r = host.getBoundingClientRect(); pointer.x = e.clientX - r.left; pointer.y = e.clientY - r.top; });
    host.addEventListener("pointerleave", () => { pointer.x = -999; pointer.y = -999; });
    function draw() {
      if (!document.hidden) {
        const w = canvas.width; const h = canvas.height;
        ctx.clearRect(0, 0, w, h);
        const step = 28;
        for (let x = step / 2; x < w; x += step) {
          for (let y = step / 2; y < h; y += step) {
            const dist = Math.hypot(x - pointer.x, y - pointer.y);
            const active = Math.max(0, 1 - dist / 140);
            ctx.fillStyle = active > 0.08 ? accentCol : textCol;
            ctx.globalAlpha = 0.08 + active * 0.52;
            ctx.beginPath();
            ctx.arc(x, y, 1.3 + active * 2.2, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
      if (!reducedMotion) requestAnimationFrame(draw);
    }
    draw();
  }

  function initTactileHover() {
    if (!finePointer || reducedMotion) return;
    if (document.querySelector(".sn-hero-couple")) return;
    document.querySelectorAll("[data-magnetic]").forEach((btn) => {
      btn.addEventListener("pointermove", (e) => {
        const r = btn.getBoundingClientRect();
        btn.style.transform = `translate3d(${((e.clientX - r.left - r.width / 2) * 0.16).toFixed(1)}px, ${((e.clientY - r.top - r.height / 2) * 0.16).toFixed(1)}px, 0)`;
      });
      btn.addEventListener("pointerleave", () => { btn.style.transform = ""; });
    });
    document.querySelectorAll(".sn-tilt-card").forEach((card) => {
      card.addEventListener("pointermove", (e) => {
        const r = card.getBoundingClientRect();
        card.style.transform = `perspective(900px) rotateX(${(((e.clientY - r.top) / r.height - 0.5) * -6).toFixed(2)}deg) rotateY(${(((e.clientX - r.left) / r.width - 0.5) * 6).toFixed(2)}deg)`;
      });
      card.addEventListener("pointerleave", () => { card.style.transform = ""; });
    });
  }

  window.StyleNest = window.StyleNest || {};
  window.StyleNest.flyToCloset = function (sourceEl) {
    const badges = Array.from(document.querySelectorAll("[data-closet-badge]"));
    const visibleBadge = badges.find((el) => el.getBoundingClientRect().width > 0) || badges[0];
    if (!sourceEl || !visibleBadge || reducedMotion) {
      badges.forEach((b) => { b.textContent = String((parseInt(b.textContent || "0", 10) || 0) + 1); });
      return;
    }
    const s = sourceEl.getBoundingClientRect();
    const t = visibleBadge.getBoundingClientRect();
    const clone = document.createElement("div");
    clone.className = "sn-fly-clone";
    clone.style.cssText = `left:${s.left + s.width / 2 - 16}px;top:${s.top + s.height / 2 - 16}px;width:32px;height:32px;background:${ctaCol};`;
    document.body.appendChild(clone);
    const dx = t.left + t.width / 2 - (s.left + s.width / 2);
    const dy = t.top + t.height / 2 - (s.top + s.height / 2);
    clone.animate(
      [
        { transform: "translate3d(0,0,0) scale(1)", opacity: 1 },
        { transform: `translate3d(${dx * 0.5}px, ${Math.min(dy * 0.25, -90)}px, 0) scale(0.8)`, opacity: 0.9 },
        { transform: `translate3d(${dx}px, ${dy}px, 0) scale(0.35)`, opacity: 0.2 },
      ],
      { duration: 540, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }
    ).onfinish = () => {
      clone.remove();
      badges.forEach((b) => {
        b.textContent = String((parseInt(b.textContent || "0", 10) || 0) + 1);
        b.classList.remove("is-bouncing");
        void b.offsetWidth;
        b.classList.add("is-bouncing");
      });
    };
  };

  window.StyleNest.confetti = function () {
    if (reducedMotion) return;
    const canvas = document.createElement("canvas");
    canvas.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:2600;";
    canvas.width = window.innerWidth; canvas.height = window.innerHeight;
    document.body.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    const cols = [accentCol, ctaCol, textCol];
    const pieces = Array.from({ length: 42 }, () => ({ x: canvas.width * 0.5, y: canvas.height * 0.42, vx: (Math.random() - 0.5) * 14, vy: -6 - Math.random() * 8, s: 4 + Math.random() * 5, c: cols[Math.floor(Math.random() * cols.length)] }));
    const start = performance.now();
    function tick(now) {
      const elapsed = now - start;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      pieces.forEach((p) => { p.x += p.vx; p.y += p.vy; p.vy += 0.36; ctx.globalAlpha = Math.max(0, 1 - elapsed / 1200); ctx.fillStyle = p.c; ctx.fillRect(p.x, p.y, p.s, p.s * 0.65); });
      if (elapsed < 1200) requestAnimationFrame(tick);
      else canvas.remove();
    }
    requestAnimationFrame(tick);
  };

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest("[data-fly-demo]");
    if (trigger) { window.StyleNest.flyToCloset(trigger); window.StyleNest.toast("Saved to lookbook preview."); }
    if (e.target.closest("[data-confetti-demo]")) { window.StyleNest.confetti(); window.StyleNest.toast("Lookbook complete."); }
  });

  document.addEventListener("DOMContentLoaded", () => {
    initPreloader();
    initScrollChrome();
    initScrollStorytelling();
    initShimmerCanvas("sn-hero-canvas");
    initShimmerCanvas("sn-auth-canvas");
    initAuthMotion();
    initHeroShowcase();
    initCarousel();
    initDotMatrix();
    initTactileHover();
  });
})();
