/* ============================================================================
   StyleNest — Core App Helpers (CSRF, Toasts, Service Worker, Menu & Drawer)
   ============================================================================ */

(function () {
  "use strict";

  window.StyleNest = window.StyleNest || {};

  window.StyleNest.csrfToken = function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  };

  window.StyleNest.toast = function (message, duration = 3200) {
    let region = document.querySelector(".sn-toast-region");
    if (!region) {
      region = document.createElement("div");
      region.className = "sn-toast-region";
      region.setAttribute("aria-live", "polite");
      region.setAttribute("aria-atomic", "true");
      document.body.appendChild(region);
    }
    const toast = document.createElement("div");
    toast.className = "sn-toast tb-pop";
    const span = document.createElement("span");
    span.textContent = message;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "sn-alert-close";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => toast.remove());
    toast.append(span, closeBtn);
    region.appendChild(toast);
    if (duration > 0) {
      window.setTimeout(() => toast.remove(), duration);
    }
  };

  const overlayMenu = document.getElementById("sn-overlay-menu");
  function setOverlayOpen(open) {
    if (!overlayMenu) return;
    overlayMenu.classList.toggle("is-open", open);
    overlayMenu.setAttribute("aria-hidden", String(!open));
    document.body.style.overflow = open ? "hidden" : "";
    document.querySelectorAll("[data-menu-open]").forEach((b) => {
      b.setAttribute("aria-expanded", String(open));
    });
  }

  const drawer = document.getElementById("sn-side-drawer");
  const drawerBackdrop = document.getElementById("sn-drawer-backdrop");
  function setDrawerOpen(open) {
    if (!drawer || !drawerBackdrop) return;
    drawer.classList.toggle("is-open", open);
    drawerBackdrop.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", String(!open));
    document.body.style.overflow = open ? "hidden" : "";
  }

  document.addEventListener("click", (event) => {
    const pwBtn = event.target.closest("[data-pw-toggle]");
    if (pwBtn) {
      const input = document.getElementById(pwBtn.getAttribute("data-pw-toggle"));
      if (input) {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        pwBtn.classList.toggle("is-visible", show);
        pwBtn.setAttribute("aria-pressed", String(show));
        pwBtn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      }
      return;
    }
    if (event.target.closest("[data-menu-open]")) setOverlayOpen(true);
    else if (event.target.closest("[data-menu-close]")) setOverlayOpen(false);
    else if (event.target.closest("[data-drawer-open]")) setDrawerOpen(true);
    else if (event.target.closest("[data-drawer-close]") || event.target === drawerBackdrop) setDrawerOpen(false);
    else if (event.target.closest("#sn-overlay-menu a")) setOverlayOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setOverlayOpen(false);
      setDrawerOpen(false);
    }
  });

  document.addEventListener("pointerdown", (event) => {
    const btn = event.target.closest(".btn-sn-primary, .btn-sn-cobalt, .btn-sn-coral, .btn-sn-plum, .btn-sn-outline");
    if (!btn || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const rect = btn.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height);
    const ripple = document.createElement("span");
    ripple.className = "sn-ripple";
    ripple.style.width = `${size}px`;
    ripple.style.height = `${size}px`;
    ripple.style.left = `${event.clientX - rect.left - size / 2}px`;
    ripple.style.top = `${event.clientY - rect.top - size / 2}px`;
    btn.appendChild(ripple);
    window.setTimeout(() => ripple.remove(), 540);
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }

  // Keep My Closet badge and Saved Looks count updated live on every workspace page
  const badges = document.querySelectorAll("[data-closet-badge]");
  const savedLooksCount = document.querySelectorAll("[data-saved-looks-count]");
  if (badges.length || savedLooksCount.length) {
    fetch("/api/voice-summary", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || !data.ok) return;
        badges.forEach((b) => {
          b.textContent = String(data.total || 0);
        });
        if (savedLooksCount.length && typeof data.saved_looks === "number") {
          savedLooksCount.forEach((el) => {
            el.textContent = String(data.saved_looks);
          });
        }
      })
      .catch(() => {});
  }

  // Live location detection (GPS/Wi-Fi preferred -> IP city fallback)
  function applyDetectedLocation(data, isManual) {
    if (!data || !data.ok || !data.city) return;
    document.body.setAttribute("data-user-city", data.city);
    document.body.setAttribute("data-location-auto", "1");

    document.querySelectorAll("[data-weather-city]").forEach((el) => {
      el.textContent = data.city;
    });
    const cityInput = document.getElementById("city");
    if (cityInput && (isManual || !cityInput.value.trim())) {
      cityInput.value = data.city;
    }
    if (data.weather && data.weather.available) {
      document.querySelectorAll("[data-weather-temp]").forEach((el) => {
        el.textContent = `${data.weather.temp}°${data.weather.unit}`;
      });
      document.querySelectorAll("[data-weather-condition]").forEach((el) => {
        el.textContent = data.weather.condition;
      });
    }
    document.querySelectorAll("[data-location-status]").forEach((el) => {
      el.textContent = `Detected ${data.city}${data.country ? `, ${data.country}` : ""}.`;
    });
  }

  function postLocation(coords, isManual) {
    const body = coords
      ? { lat: coords.latitude, lon: coords.longitude }
      : {};
    return fetch("/api/location/detect", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": window.StyleNest.csrfToken(),
      },
      body: JSON.stringify(body),
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || !data.ok) return null;
        const prevCity = (document.body.getAttribute("data-user-city") || "").trim().toLowerCase();
        try {
          sessionStorage.setItem("sn_loc_checked_at", String(Date.now()));
        } catch (e) {}
        applyDetectedLocation(data, isManual);
        if (isManual && window.StyleNest.toast) {
          window.StyleNest.toast(`Location updated to ${data.city}`);
        }
        // Reload empty dashboard weather card once so server-rendered rain/temp show cleanly
        if (data.weather && data.weather.available && document.querySelector("[data-weather-empty]")) {
          window.location.reload();
        } else if (!isManual && prevCity && prevCity !== data.city.toLowerCase() && window.StyleNest.toast) {
          window.StyleNest.toast(`Switched weather to ${data.city}`);
        }
        return data;
      })
      .catch(() => null);
  }

  function detectLocation(isManual) {
    const btns = document.querySelectorAll("[data-detect-location]");
    if (isManual) {
      btns.forEach((b) => {
        b.disabled = true;
        const lbl = b.querySelector("[data-loc-label]");
        if (lbl) lbl.textContent = "Detecting…";
      });
    }
    const finish = (data) => {
      if (isManual) {
        btns.forEach((b) => {
          b.disabled = false;
          const lbl = b.querySelector("[data-loc-label]");
          if (lbl) lbl.textContent = b.classList.contains("sn-loc-btn") ? (lbl.closest(".col-md-7, .col-md-6") ? "Use my location" : "Auto") : "Detect my location";
        });
        if (!data && window.StyleNest.toast) {
          window.StyleNest.toast("Could not detect location right now.");
        }
      }
    };
    if ("geolocation" in navigator && isManual) {
      navigator.geolocation.getCurrentPosition(
        (pos) => postLocation(pos.coords, true).then(finish),
        () => postLocation(null, true).then(finish),
        { enableHighAccuracy: false, timeout: 6500, maximumAge: 300000 }
      );
      return;
    }
    // Silent auto-detect: use GPS if already permitted, otherwise IP city lookup (no popup)
    if ("geolocation" in navigator && navigator.permissions && navigator.permissions.query) {
      navigator.permissions
        .query({ name: "geolocation" })
        .then((perm) => {
          if (perm.state === "granted") {
            navigator.geolocation.getCurrentPosition(
              (pos) => postLocation(pos.coords, false).then(finish),
              () => postLocation(null, false).then(finish),
              { enableHighAccuracy: false, timeout: 5500, maximumAge: 600000 }
            );
          } else {
            postLocation(null, false).then(finish);
          }
        })
        .catch(() => postLocation(null, false).then(finish));
      return;
    }
    postLocation(null, false).then(finish);
  }

  document.addEventListener("click", (event) => {
    const locBtn = event.target.closest("[data-detect-location]");
    if (locBtn) {
      event.preventDefault();
      detectLocation(true);
    }
  });

  // Auto-detect city on first load per 20-min window when auto mode is enabled or city is blank
  if (document.body.hasAttribute("data-location-auto")) {
    const autoEnabled = document.body.getAttribute("data-location-auto") === "1";
    const savedCity = (document.body.getAttribute("data-user-city") || "").trim();
    let lastChecked = 0;
    try {
      lastChecked = Number(sessionStorage.getItem("sn_loc_checked_at") || "0");
    } catch (e) {}
    const stale = Date.now() - lastChecked > 20 * 60 * 1000;
    if (!savedCity || (autoEnabled && stale)) {
      detectLocation(false);
    }
  }

  // Smooth GPU-only floating toast auto-dismiss (zero reflow, zero jump, pauses on hover)
  document.querySelectorAll(".sn-alert-stack .sn-alert").forEach((alertEl) => {
    const isPersistentError = alertEl.classList.contains("sn-alert-error");
    const closeBtn = alertEl.querySelector(".sn-alert-close");
    let dismissed = false;
    let remaining = 3400;
    let startedAt = Date.now();
    let timer = null;

    function dismiss() {
      if (dismissed || !alertEl.isConnected) return;
      dismissed = true;
      if (timer) window.clearTimeout(timer);
      alertEl.classList.remove("is-entered");
      alertEl.classList.add("is-dismissing");
      window.setTimeout(() => {
        const stack = alertEl.parentElement;
        alertEl.remove();
        if (stack && stack.children.length === 0) stack.remove();
      }, 540);
    }

    if (closeBtn) closeBtn.addEventListener("click", dismiss);

    // Crisp entrance on next paint
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        alertEl.classList.add("is-entered");
      });
    });

    if (isPersistentError) return;

    const startTimer = () => {
      startedAt = Date.now();
      alertEl.classList.remove("is-paused");
      timer = window.setTimeout(dismiss, remaining);
    };
    const pauseTimer = () => {
      if (dismissed) return;
      if (timer) window.clearTimeout(timer);
      remaining = Math.max(400, remaining - (Date.now() - startedAt));
      alertEl.classList.add("is-paused");
    };

    startTimer();
    alertEl.addEventListener("pointerenter", pauseTimer);
    alertEl.addEventListener("pointerleave", startTimer);
  });
})();
