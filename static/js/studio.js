/* ============================================================================
   StyleNest — Outfit Studio Interactive Actions (AJAX + CSRF)
   Handles Like/Dislike feedback, Save outfit + flyToCloset, and Mix-and-Match scoring.
   ============================================================================ */

(function () {
  "use strict";

  function csrfHeaders() {
    return {
      "Content-Type": "application/json",
      "X-CSRFToken": window.StyleNest.csrfToken(),
    };
  }

  // Like / Dislike feedback
  document.addEventListener("click", async (event) => {
    const fbBtn = event.target.closest("[data-feedback-btn]");
    if (fbBtn) {
      const itemIds = (fbBtn.dataset.itemIds || "").split(",").filter(Boolean);
      const rating = parseInt(fbBtn.dataset.rating || "1", 10);
      const occasion = fbBtn.dataset.occasion || "casual";
      fbBtn.disabled = true;
      try {
        const resp = await fetch("/studio/feedback", {
          method: "POST",
          headers: csrfHeaders(),
          body: JSON.stringify({ item_ids: itemIds, rating, occasion }),
        });
        const data = await resp.json().catch(() => ({ ok: false }));
        if (resp.ok && data.ok) {
          window.StyleNest.toast(data.message || "Feedback saved.");
          fbBtn.classList.toggle("btn-sn-primary", rating > 0);
        } else {
          window.StyleNest.toast(data.error || "Could not save feedback.");
        }
      } catch {
        window.StyleNest.toast("Network error while saving feedback.");
      }
      fbBtn.disabled = false;
      return;
    }

    const saveBtn = event.target.closest("[data-save-outfit]");
    if (saveBtn) {
      const itemIds = (saveBtn.dataset.itemIds || "").split(",").filter(Boolean);
      const occasion = saveBtn.dataset.occasion || "casual";
      saveBtn.disabled = true;
      try {
        const resp = await fetch("/studio/save", {
          method: "POST",
          headers: csrfHeaders(),
          body: JSON.stringify({ item_ids: itemIds, occasion, name: `${occasion.charAt(0).toUpperCase() + occasion.slice(1)} outfit` }),
        });
        const data = await resp.json().catch(() => ({ ok: false }));
        if (resp.ok && data.ok) {
          if (typeof window.StyleNest.flyToCloset === "function") {
            window.StyleNest.flyToCloset(saveBtn);
          }
          window.StyleNest.toast(`Saved “${data.name}” to your outfits.`);
          saveBtn.textContent = "Saved";
        } else {
          window.StyleNest.toast(data.error || "Could not save outfit.");
          saveBtn.disabled = false;
        }
      } catch {
        window.StyleNest.toast("Network error while saving outfit.");
        saveBtn.disabled = false;
      }
    }
  });

  // Mix-and-Match Board live scoring & saving
  const mixScoreBtn = document.getElementById("sn-mix-score-btn");
  const mixSaveBtn = document.getElementById("sn-mix-save-btn");
  const mixResult = document.getElementById("sn-mix-result");

  function selectedMixIds() {
    return Array.from(document.querySelectorAll("[data-mix-slot]"))
      .map((s) => s.value)
      .filter(Boolean);
  }

  if (mixScoreBtn) {
    mixScoreBtn.addEventListener("click", async () => {
      const ids = selectedMixIds();
      if (!ids.length) {
        window.StyleNest.toast("Pick at least one clean garment first.");
        return;
      }
      const occasion = document.getElementById("studio-occasion")?.value || "casual";
      mixScoreBtn.disabled = true;
      try {
        const resp = await fetch("/studio/recommend", {
          method: "POST",
          headers: csrfHeaders(),
          body: JSON.stringify({ item_ids: ids, occasion }),
        });
        const data = await resp.json().catch(() => ({ ok: false }));
        if (resp.ok && data.ok && data.outfits && data.outfits.length) {
          const o = data.outfits[0];
          mixResult.classList.remove("d-none");
          mixResult.innerHTML = "";
          const head = document.createElement("div");
          head.className = "d-flex align-items-center justify-content-between mb-2";
          const title = document.createElement("strong");
          title.textContent = `Custom mix score: ${o.score} / 100`;
          const badge = document.createElement("span");
          badge.className = "sn-badge sn-badge-cobalt";
          badge.textContent = o.occasion;
          head.append(title, badge);
          const ul = document.createElement("ul");
          ul.className = "small sn-muted mb-0 ps-3";
          o.reasons.forEach((r) => {
            const li = document.createElement("li");
            li.textContent = r;
            ul.appendChild(li);
          });
          mixResult.append(head, ul);
        } else {
          window.StyleNest.toast(data.error || "Could not score mix.");
        }
      } catch {
        window.StyleNest.toast("Network error while scoring mix.");
      }
      mixScoreBtn.disabled = false;
    });
  }

  if (mixSaveBtn) {
    mixSaveBtn.addEventListener("click", async () => {
      const ids = selectedMixIds();
      if (!ids.length) {
        window.StyleNest.toast("Pick at least one clean garment first.");
        return;
      }
      const occasion = document.getElementById("studio-occasion")?.value || "casual";
      const name = document.getElementById("mix-name")?.value.trim() || "Custom mix";
      const lookbook = document.getElementById("mix-lookbook")?.value.trim() || "";
      mixSaveBtn.disabled = true;
      try {
        const resp = await fetch("/studio/save", {
          method: "POST",
          headers: csrfHeaders(),
          body: JSON.stringify({ item_ids: ids, occasion, name, lookbook_name: lookbook }),
        });
        const data = await resp.json().catch(() => ({ ok: false }));
        if (resp.ok && data.ok) {
          if (typeof window.StyleNest.flyToCloset === "function") {
            window.StyleNest.flyToCloset(mixSaveBtn);
          }
          window.StyleNest.toast(`Saved “${data.name}”${lookbook ? ` to ${lookbook}` : ""}.`);
        } else {
          window.StyleNest.toast(data.error || "Could not save custom mix.");
        }
      } catch {
        window.StyleNest.toast("Network error while saving custom mix.");
      }
      mixSaveBtn.disabled = false;
    });
  }
})();
