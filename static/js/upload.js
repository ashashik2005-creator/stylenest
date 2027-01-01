/* ============================================================================
   StyleNest — Honest AI Upload Queue + Camera Guide + Crop & Rotate Tool
   - Never preselects fake defaults ('Charcoal', 'Spring', 'casual', 'all-season').
   - Shows one short, friendly warning with Retake / Crop / Add manually.
   - Requires confirming Type and Colour; Season and Occasion are optional.
   - Prevents double-clicks, handles denied/missing camera, rotation, and crop.
   ============================================================================ */

(function () {
  "use strict";

  const configEl = document.getElementById("sn-upload-config");
  const dropzone = document.getElementById("sn-dropzone");
  if (!configEl || !dropzone) return;

  const config = JSON.parse(configEl.textContent);
  const fileInput = document.getElementById("sn-file-input");
  const cameraInput = document.getElementById("sn-camera-input");
  const openCameraBtn = document.getElementById("sn-open-camera");
  const cameraModal = document.getElementById("sn-camera-modal");
  const cameraVideo = document.getElementById("sn-camera-video");
  const cameraStatus = document.getElementById("sn-camera-status");
  const cameraCaptureBtn = document.getElementById("sn-camera-capture");
  const cameraFlipBtn = document.getElementById("sn-camera-flip");
  const cameraFallbackBtn = document.getElementById("sn-camera-fallback");

  const cropModal = document.getElementById("sn-crop-modal");
  const cropStage = document.getElementById("sn-crop-stage");
  const cropCanvas = document.getElementById("sn-crop-canvas");
  const cropBox = document.getElementById("sn-crop-box");
  const cropRotateBtn = document.getElementById("sn-crop-rotate");
  const cropResetBtn = document.getElementById("sn-crop-reset");
  const cropApplyBtn = document.getElementById("sn-crop-apply");
  const cropAddCopyBtn = document.getElementById("sn-crop-add-copy");

  const queueSection = document.getElementById("sn-queue-section");
  const queueList = document.getElementById("sn-queue-list");
  const queueCount = document.getElementById("sn-queue-count");
  const clearBtn = document.getElementById("sn-clear-queue");
  const uploadAllBtn = document.getElementById("sn-upload-all");
  const progressWrap = document.getElementById("sn-upload-progress-wrap");
  const progressLabel = document.getElementById("sn-upload-progress-label");
  const progressPct = document.getElementById("sn-upload-progress-pct");
  const progressBar = document.getElementById("sn-upload-progress-bar");
  const uploadedSection = document.getElementById("sn-uploaded-section");
  const uploadedGrid = document.getElementById("sn-uploaded-grid");

  const ALLOWED_TYPES = ["image/jpeg", "image/png"];
  const MAX_BYTES = 8 * 1024 * 1024;
  let queue = [];
  let seq = 0;
  let preparationQueue = Promise.resolve();
  let isSaving = false;
  let cameraStream = null;
  let cameraFacing = "environment";

  // Crop modal state
  let cropTargetEntry = null;
  let cropBitmap = null;
  let cropRotation = 0; // degrees (0, 90, 180, 270)
  let cropRect = { x: 0.12, y: 0.12, w: 0.76, h: 0.76 }; // normalized 0..1
  let dragState = null;

  function cap(str) {
    if (!str) return "";
    return str.charAt(0).toUpperCase() + str.slice(1).replace(/-/g, " ");
  }

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    });
    children.forEach((child) => child && node.appendChild(child));
    return node;
  }

  function updateQueueHeader() {
    queueCount.textContent = String(queue.length);
    queueSection.classList.toggle("d-none", queue.length === 0);
  }

  function buildSelect(options, name, cls, placeholder) {
    const select = el("select", { name, class: cls });
    if (placeholder) select.appendChild(el("option", { value: "", text: placeholder }));
    options.forEach(([val, label]) => select.appendChild(el("option", { value: val, text: label })));
    return select;
  }

  function renderQueueItem(entry) {
    const card = el("div", { class: "sn-queue-item", id: entry.id });
    const row = el("div", { class: "d-flex gap-3 align-items-start" });
    const imgWrap = el("div", { class: "d-grid gap-1 flex-shrink-0" });
    const img = el("img", { src: entry.previewUrl, alt: entry.file.name, class: "sn-queue-thumb" });
    const cropMiniBtn = el("button", {
      type: "button",
      class: "btn-sn-ghost btn-sn-sm py-1 px-2 small",
      "data-crop-open": "",
      text: "Crop",
    });
    cropMiniBtn.addEventListener("click", () => openCropModal(entry));
    imgWrap.append(img, cropMiniBtn);

    const fields = el("div", { class: "flex-grow-1 min-w-0 d-grid gap-2" });

    // Top row: Name input (blank until confident detection or user enters) + × remove
    const top = el("div", { class: "d-flex gap-2 align-items-center" });
    const nameInput = el("input", {
      type: "text",
      name: "name",
      class: "sn-input py-2",
      value: "",
      placeholder: "Item name (optional)",
      maxlength: "80",
      "aria-label": "Item name",
    });
    const removeBtn = el("button", {
      type: "button",
      class: "sn-icon-btn flex-shrink-0",
      "aria-label": `Remove ${entry.file.name}`,
      text: "×",
      style: "font-size:1.2rem;line-height:1;",
    });
    removeBtn.addEventListener("click", () => removeEntry(entry.id));
    top.append(nameInput, removeBtn);

    // Detection summary strip
    const analysisStrip = el("div", {
      class: "d-flex flex-wrap align-items-center gap-2 small sn-muted",
      "data-analysis": "",
      text: "Checking photo…",
    });

    // Single short friendly warning container (Retake / Crop / Add manually)
    const warningBox = el("div", { class: "sn-check-warning", "data-warning": "", hidden: "" });

    // Confirmation fields (Type & Colour required; Season & Occasion optional — zero fake defaults!)
    const detailsToggle = el("details", { class: "sn-score-details" });
    detailsToggle.appendChild(el("summary", { class: "sn-filter-summary", text: "Confirm details" }));

    const catSelect = buildSelect(config.categories, "category", "sn-select py-2", "Choose type…");
    const colSelect = buildSelect(
      config.colours.map(([n]) => [n, n]),
      "color_name",
      "sn-select py-2",
      "Choose colour…"
    );
    const seasonSelect = buildSelect(config.seasons, "seasons", "sn-select py-2", "Optional…");
    const occSelect = buildSelect(config.occasions, "occasions", "sn-select py-2", "Optional…");

    // Keep user colour hex aligned when manually changed
    colSelect.addEventListener("change", () => {
      const found = config.colours.find(([n]) => n === colSelect.value);
      entry.selectedHex = found ? found[1] : "";
    });

    const editGrid = el("div", { class: "row g-2 pt-2" }, [
      el("div", { class: "col-6" }, [
        el("label", { class: "sn-label small mb-1", text: "Type *" }),
        catSelect,
      ]),
      el("div", { class: "col-6" }, [
        el("label", { class: "sn-label small mb-1", text: "Colour *" }),
        colSelect,
      ]),
      el("div", { class: "col-6" }, [
        el("label", { class: "sn-label small mb-1", text: "Season" }),
        seasonSelect,
      ]),
      el("div", { class: "col-6" }, [
        el("label", { class: "sn-label small mb-1", text: "Occasion" }),
        occSelect,
      ]),
    ]);
    detailsToggle.appendChild(editGrid);

    const statusLine = el("div", { class: "small fw-semibold", "data-status": "" });
    fields.append(top, analysisStrip, warningBox, detailsToggle, statusLine);
    row.append(imgWrap, fields);
    card.appendChild(row);
    return card;
  }

  function renderWarning(entry, message, actions, severity, topGuess) {
    const box = entry.el.querySelector("[data-warning]");
    if (!box) return;
    if (!message) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    box.hidden = false;
    box.className = severity === "no_clothing" ? "sn-check-warning is-strong" : "sn-check-warning";
    box.textContent = "";

    const msg = el("div", { class: "small mb-2", text: message });
    const btnRow = el("div", { class: "d-flex flex-wrap gap-2" });
    const uniqueActions = Array.from(new Set(actions || []));

    // Optional 1-tap hint ONLY when uncertain (NOT strong non-clothing) — never preselects automatically!
    if (severity === "uncertain" && topGuess && topGuess.category && topGuess.confidence >= 0.35) {
      const pct = Math.round(topGuess.confidence * 100);
      const useBtn = el("button", {
        type: "button",
        class: "btn-sn-primary btn-sn-sm",
        text: `Use ${cap(topGuess.category)} (${pct}%)`,
      });
      useBtn.addEventListener("click", () => {
        const catEl = entry.el.querySelector('[name="category"]');
        const dt = entry.el.querySelector("details");
        if (catEl) catEl.value = topGuess.category;
        entry.predictedCategory = topGuess.category;
        entry.predictionConfidence = topGuess.confidence;
        if (dt) dt.open = true;
        const colEl = entry.el.querySelector('[name="color_name"]');
        if (colEl && !colEl.value) colEl.focus();
      });
      btnRow.appendChild(useBtn);
    }

    uniqueActions.forEach((act) => {
      if (act === "retake") {
        const b = el("button", { type: "button", class: "btn-sn-outline btn-sn-sm", text: "Retake" });
        b.addEventListener("click", () => {
          removeEntry(entry.id);
          openCamera();
        });
        btnRow.appendChild(b);
      } else if (act === "crop") {
        const b = el("button", { type: "button", class: "btn-sn-outline btn-sn-sm", text: "Crop" });
        b.addEventListener("click", () => openCropModal(entry));
        btnRow.appendChild(b);
      } else if (act === "manual") {
        const b = el("button", { type: "button", class: "btn-sn-ghost btn-sn-sm", text: "Add manually" });
        b.addEventListener("click", () => {
          const dt = entry.el.querySelector("details");
          if (dt) dt.open = true;
          const catEl = entry.el.querySelector('[name="category"]');
          if (catEl) catEl.focus();
        });
        btnRow.appendChild(b);
      }
    });

    box.append(msg);
    if (btnRow.childNodes.length) box.append(btnRow);
  }

  async function runLiveAnalysis(entry) {
    const strip = entry.el.querySelector("[data-analysis]");
    const nameInput = entry.el.querySelector('[name="name"]');
    const colSelect = entry.el.querySelector('[name="color_name"]');
    const catSelect = entry.el.querySelector('[name="category"]');
    const detailsToggle = entry.el.querySelector("details");

    // Clear previous detection state before re-running (e.g. after crop)
    entry.predictedCategory = "";
    entry.predictionConfidence = "";
    entry.detectedHex = "";
    entry.selectedHex = "";
    entry.secondaryColors = [];
    entry.dhash = "";
    catSelect.value = "";
    colSelect.value = "";
    nameInput.value = "";
    strip.textContent = "Checking photo…";
    renderWarning(entry, "", [], "");

    try {
      entry.file = await entry.ready;
    } catch {
      strip.textContent = "Photo could not be prepared.";
      renderWarning(entry, "Could not prepare this photo. Try another image or crop it.", ["manual"], "uncertain");
      if (detailsToggle) detailsToggle.open = true;
      return;
    }

    const fd = new FormData();
    fd.append("image", entry.file);
    if (entry.isCropped) fd.append("cropped", "1");

    const warmupTimer = window.setTimeout(() => {
      if (strip.isConnected && strip.textContent === "Checking photo…") {
        strip.textContent = "Starting local AI analysis. The first photo can take a little longer.";
      }
    }, 4000);

    try {
      const resp = await fetch(config.analyzeUrl, {
        method: "POST",
        headers: { "X-CSRFToken": window.StyleNest.csrfToken() },
        body: fd,
      });
      const data = await resp.json().catch(() => ({ ok: false }));
      if (!resp.ok || !data.ok) {
        strip.textContent = data && data.csrf_expired
          ? "Session expired. Refresh this page (Ctrl+R)."
          : "Could not read photo.";
        renderWarning(
          entry,
          data && data.error ? data.error : "Could not analyze automatically. You can add details manually.",
          ["retake", "manual"],
          "uncertain"
        );
        if (detailsToggle) detailsToggle.open = true;
        return;
      }

      entry.dhash = data.dhash || "";
      entry.secondaryColors = (data.color && data.color.secondary_colors) || [];
      const sug = data.suggested || {};
      const verdict = data.verdict || "uncertain";

      strip.textContent = "";

      if (verdict === "ok" && sug.category) {
        // Confident real detection: fill suggested Type & Colour (if not patterned), leave Season & Occasion BLANK!
        catSelect.value = sug.category;
        entry.predictedCategory = sug.category;
        entry.predictionConfidence = sug.confidence;

        if (sug.color_name) {
          const matchOpt = Array.from(colSelect.options).find(
            (o) => o.value.toLowerCase() === sug.color_name.toLowerCase()
          );
          if (matchOpt) {
            colSelect.value = matchOpt.value;
            entry.detectedHex = sug.color_hex || "";
            entry.selectedHex = sug.color_hex || "";
          }
        }
        if (sug.name && nameInput) nameInput.value = sug.name;

        if (sug.color_name) {
          strip.appendChild(
            el("span", { class: "sn-badge" }, [
              el("span", { class: "sn-swatch", style: `background:${sug.color_hex || "var(--sn-accent)"};` }),
              el("span", { text: sug.color_name }),
            ])
          );
        }
        const pct = sug.confidence ? ` (${Math.round(sug.confidence * 100)}%)` : "";
        strip.appendChild(el("span", { class: "small", text: `${cap(sug.category)}${pct}, please confirm` }));
        if (detailsToggle) detailsToggle.open = true;
        if (data.warning) {
          renderWarning(entry, data.warning, data.actions || [], verdict);
        }
      } else {
        // Non-clothing or Not sure: NEVER preselect category, colour, season, occasion, or name!
        const label = verdict === "no_clothing" ? "No clothing detected" : (data.title || "Not sure");
        strip.appendChild(
          el("span", {
            class: verdict === "no_clothing" ? "sn-badge sn-badge-warning" : "sn-badge",
            text: label,
          })
        );
        // Offer detected colour palette swatches as non-selected reference if patterned
        const palette = (data.color && data.color.palette) || [];
        if (palette.length && data.quality && data.quality.is_patterned) {
          palette.slice(0, 3).forEach((p) => {
            strip.appendChild(
              el("span", { class: "sn-swatch", style: `background:${p.hex};`, title: p.name })
            );
          });
        }
        const topGuess = (data.classification && data.classification.available && data.classification.top_k && data.classification.top_k[0]) || null;
        renderWarning(entry, data.warning || "Please confirm the type and colour manually.", data.actions || ["crop", "retake", "manual"], verdict, topGuess);
        if (detailsToggle) detailsToggle.open = true;
      }
    } catch {
      strip.textContent = "Detection unavailable.";
      renderWarning(entry, "Could not reach the analyzer. Choose the type and colour manually.", ["manual"], "uncertain");
      if (detailsToggle) detailsToggle.open = true;
    } finally {
      window.clearTimeout(warmupTimer);
    }
  }

  function validateFileClient(file) {
    if (!file) return "Please select an image file.";
    const extOk = /\.(jpe?g|png)$/i.test(file.name);
    const mimeOk = !file.type || ALLOWED_TYPES.includes(file.type.toLowerCase());
    if (!extOk || !mimeOk) return "Only JPG and PNG photos are supported.";
    if (file.size === 0) return "This file appears to be empty.";
    if (file.size > MAX_BYTES) return "Photo is larger than 8 MB.";
    return "";
  }

  async function prepareFileForRequest(file) {
    const maxRequestBytes = Number(config.maxUploadBytes) || MAX_BYTES;
    const targetBytes = Math.max(256 * 1024, maxRequestBytes - 256 * 1024);
    if (file.size <= targetBytes) return file;
    if (typeof createImageBitmap !== "function") {
      throw new Error("Image resizing is not supported in this browser.");
    }

    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    try {
      const maxDimension = 1600;
      const scale = Math.min(1, maxDimension / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Could not prepare this photo.");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

      for (const quality of [0.88, 0.82, 0.76, 0.7, 0.64, 0.58]) {
        const compressed = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
        if (compressed && compressed.size <= targetBytes) {
          const name = file.name.replace(/\.(?:jpe?g|png)$/i, ".jpg");
          return new File([compressed], name, { type: "image/jpeg", lastModified: file.lastModified });
        }
      }
      throw new Error("Photo is too large to send safely. Crop it and try again.");
    } finally {
      bitmap.close();
    }
  }

  function addFiles(fileList, opts = {}) {
    const files = Array.from(fileList || []);
    if (!files.length) return;

    files.forEach((file) => {
      const err = validateFileClient(file);
      if (err) {
        window.StyleNest.toast(err);
        return;
      }
      const id = `q-${++seq}`;
      const previewUrl = URL.createObjectURL(file);
      const entry = {
        id,
        file,
        ready: preparationQueue.then(() => prepareFileForRequest(file)),
        sourceFile: opts.sourceFile || file, // always keep original for re-crop / extra item
        isCropped: Boolean(opts.isCropped),
        previewUrl,
        detectedHex: "",
        selectedHex: "",
        secondaryColors: [],
        predictedCategory: "",
        predictionConfidence: "",
        dhash: "",
        saving: false,
        el: null,
      };
      entry.el = renderQueueItem(entry);
      preparationQueue = entry.ready.catch(() => {});
      queue.push(entry);
      queueList.appendChild(entry.el);
      runLiveAnalysis(entry);
    });

    updateQueueHeader();
  }

  function removeEntry(id) {
    const idx = queue.findIndex((q) => q.id === id);
    if (idx === -1) return;
    const [removed] = queue.splice(idx, 1);
    URL.revokeObjectURL(removed.previewUrl);
    removed.el.remove();
    updateQueueHeader();
  }

  function appendUploadedCard(data) {
    uploadedSection.classList.remove("d-none");
    const card = el("article", { class: "sn-garment-card" }, [
      el("a", { href: data.detail_url, class: "sn-garment-photo-wrap" }, [
        el("img", { src: data.thumb_url, alt: data.name }),
        el("span", { class: "sn-badge sn-badge-success sn-garment-status", text: "Saved" }),
      ]),
      el("div", { class: "sn-garment-body" }, [
        el("a", { href: data.detail_url, class: "sn-garment-title", text: data.name }),
        el("div", { class: "sn-garment-meta" }, [
          el("span", { text: cap(data.category) }),
          el("span", { class: "d-inline-flex align-items-center gap-1" }, [
            el("span", { class: "sn-swatch", style: `background:${data.color_hex};` }),
            el("span", { text: data.color_name }),
          ]),
        ]),
      ]),
    ]);
    uploadedGrid.prepend(card);
  }

  async function uploadAll() {
    if (isSaving || !queue.length) return;
    isSaving = true;
    uploadAllBtn.disabled = true;
    clearBtn.disabled = true;
    uploadAllBtn.textContent = "Saving…";
    progressWrap.classList.remove("d-none");

    const snapshot = [...queue];
    let done = 0;
    let succeeded = 0;

    for (const entry of snapshot) {
      if (entry.saving) continue;
      const catEl = entry.el.querySelector('[name="category"]');
      const colEl = entry.el.querySelector('[name="color_name"]');
      const seasonEl = entry.el.querySelector('[name="seasons"]');
      const occEl = entry.el.querySelector('[name="occasions"]');
      const statusEl = entry.el.querySelector("[data-status]");
      const detailsToggle = entry.el.querySelector("details");

      // Enforce explicit confirmation of Type and Colour (Season & Occasion are optional!)
      if (!catEl.value || !colEl.value) {
        if (detailsToggle) detailsToggle.open = true;
        statusEl.textContent = !catEl.value && !colEl.value
          ? "Please confirm Type and Colour before saving."
          : !catEl.value
            ? "Please choose a Type before saving."
            : "Please choose a Colour before saving.";
        statusEl.style.color = "var(--sn-warning)";
        done++;
        continue;
      }

      entry.saving = true;
      statusEl.textContent = "Saving…";
      statusEl.style.color = "var(--sn-text-muted)";

      try {
        entry.file = await entry.ready;
      } catch {
        entry.saving = false;
        statusEl.textContent = "Photo could not be prepared. Crop it or choose another image.";
        statusEl.style.color = "var(--sn-error)";
        done++;
        continue;
      }

      const form = new FormData();
      form.append("image", entry.file);
      if (entry.isCropped) form.append("cropped", "1");
      form.append("name", entry.el.querySelector('[name="name"]').value.trim());
      form.append("category", catEl.value);
      form.append("color_name", colEl.value);
      if (entry.selectedHex || entry.detectedHex) {
        form.append("color_hex", entry.selectedHex || entry.detectedHex);
      }
      if (entry.secondaryColors && entry.secondaryColors.length) {
        form.append("secondary_colors", JSON.stringify(entry.secondaryColors));
      }
      if (entry.dhash) form.append("image_dhash", entry.dhash);
      if (entry.predictedCategory) {
        form.append("predicted_category", entry.predictedCategory);
        form.append("prediction_confidence", String(entry.predictionConfidence || ""));
      }
      if (seasonEl && seasonEl.value) form.append("seasons", seasonEl.value);
      if (occEl && occEl.value) form.append("occasions", occEl.value);

      try {
        const resp = await fetch(config.uploadUrl, {
          method: "POST",
          headers: { "X-CSRFToken": window.StyleNest.csrfToken() },
          body: form,
        });
        const data = await resp.json().catch(() => ({ ok: false, error: "Could not save. Refresh and try again." }));
        if (resp.ok && data.ok) {
          succeeded++;
          appendUploadedCard(data);
          removeEntry(entry.id);
        } else {
          entry.saving = false;
          statusEl.textContent = data.csrf_expired
            ? "Session expired. Refresh (Ctrl+R) and try again."
            : data.error || "Could not save.";
          statusEl.style.color = "var(--sn-error)";
        }
      } catch {
        entry.saving = false;
        statusEl.textContent = "Network error while saving.";
        statusEl.style.color = "var(--sn-error)";
      }

      done++;
      const pct = Math.round((done / snapshot.length) * 100);
      progressBar.style.width = `${pct}%`;
      progressPct.textContent = `${pct}%`;
      progressLabel.textContent = `Saved ${succeeded} of ${snapshot.length}`;
    }

    isSaving = false;
    uploadAllBtn.disabled = false;
    clearBtn.disabled = false;
    uploadAllBtn.textContent = "Save to closet";
    if (succeeded > 0) {
      window.StyleNest.toast(`Saved ${succeeded} ${succeeded === 1 ? "item" : "items"} to your closet.`);
    }
  }

  // Interactive Crop & Rotate Modal (multi-item friendly, EXIF-aware)
  function renderCropCanvas() {
    if (!cropBitmap || !cropCanvas) return;
    const rotated = cropRotation % 180 !== 0;
    const srcW = rotated ? cropBitmap.height : cropBitmap.width;
    const srcH = rotated ? cropBitmap.width : cropBitmap.height;
    const maxW = Math.min(540, Math.max(240, (cropStage ? cropStage.clientWidth : 460) - 4));
    const maxH = 380;
    const scale = Math.min(1, maxW / srcW, maxH / srcH);
    const dw = Math.max(120, Math.round(srcW * scale));
    const dh = Math.max(120, Math.round(srcH * scale));

    cropCanvas.width = dw;
    cropCanvas.height = dh;
    const ctx = cropCanvas.getContext("2d");
    ctx.clearRect(0, 0, dw, dh);
    ctx.save();
    ctx.translate(dw / 2, dh / 2);
    ctx.rotate((cropRotation * Math.PI) / 180);
    const drawW = rotated ? dh : dw;
    const drawH = rotated ? dw : dh;
    ctx.drawImage(cropBitmap, -drawW / 2, -drawH / 2, drawW, drawH);
    ctx.restore();

    positionCropBox();
  }

  function positionCropBox() {
    if (!cropBox || !cropCanvas) return;
    const cw = cropCanvas.width;
    const ch = cropCanvas.height;
    cropBox.style.left = `${cropRect.x * cw}px`;
    cropBox.style.top = `${cropRect.y * ch}px`;
    cropBox.style.width = `${cropRect.w * cw}px`;
    cropBox.style.height = `${cropRect.h * ch}px`;
  }

  async function openCropModal(entry) {
    if (!cropModal || !cropCanvas) return;
    cropTargetEntry = entry;
    cropRotation = 0;
    cropRect = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
    try {
      if (typeof createImageBitmap === "function") {
        cropBitmap = await createImageBitmap(entry.sourceFile, { imageOrientation: "from-image" });
      } else {
        const img = new Image();
        img.src = URL.createObjectURL(entry.sourceFile);
        await img.decode();
        cropBitmap = img;
      }
    } catch {
      window.StyleNest.toast("Could not open this image for cropping.");
      return;
    }
    cropModal.hidden = false;
    document.body.classList.add("overflow-hidden");
    renderCropCanvas();
  }

  function closeCropModal() {
    if (cropModal) cropModal.hidden = true;
    document.body.classList.remove("overflow-hidden");
    cropTargetEntry = null;
    dragState = null;
  }

  function exportCroppedFile(callback) {
    if (!cropBitmap) return;
    const rotated = cropRotation % 180 !== 0;
    const fullW = rotated ? cropBitmap.height : cropBitmap.width;
    const fullH = rotated ? cropBitmap.width : cropBitmap.height;

    const fullCanvas = document.createElement("canvas");
    fullCanvas.width = fullW;
    fullCanvas.height = fullH;
    const fctx = fullCanvas.getContext("2d");
    fctx.translate(fullW / 2, fullH / 2);
    fctx.rotate((cropRotation * Math.PI) / 180);
    fctx.drawImage(cropBitmap, -cropBitmap.width / 2, -cropBitmap.height / 2);

    const sx = Math.max(0, Math.round(cropRect.x * fullW));
    const sy = Math.max(0, Math.round(cropRect.y * fullH));
    const sw = Math.max(32, Math.min(fullW - sx, Math.round(cropRect.w * fullW)));
    const sh = Math.max(32, Math.min(fullH - sy, Math.round(cropRect.h * fullH)));

    const outCanvas = document.createElement("canvas");
    outCanvas.width = sw;
    outCanvas.height = sh;
    outCanvas.getContext("2d").drawImage(fullCanvas, sx, sy, sw, sh, 0, 0, sw, sh);

    outCanvas.toBlob(
      (blob) => {
        if (!blob) return;
        const stamp = Date.now().toString(36);
        const croppedFile = new File([blob], `crop-${stamp}.jpg`, { type: "image/jpeg" });
        callback(croppedFile);
      },
      "image/jpeg",
      0.92
    );
  }

  if (cropBox) {
    cropBox.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      const handle = e.target.getAttribute("data-handle") || "move";
      cropBox.setPointerCapture(e.pointerId);
      dragState = {
        handle,
        startX: e.clientX,
        startY: e.clientY,
        orig: { ...cropRect },
      };
    });
    cropBox.addEventListener("pointermove", (e) => {
      if (!dragState || !cropCanvas.width || !cropCanvas.height) return;
      const dx = (e.clientX - dragState.startX) / cropCanvas.width;
      const dy = (e.clientY - dragState.startY) / cropCanvas.height;
      const o = dragState.orig;
      const minSz = 0.14;
      let { x, y, w, h } = o;

      if (dragState.handle === "move") {
        x = Math.max(0, Math.min(1 - w, o.x + dx));
        y = Math.max(0, Math.min(1 - h, o.y + dy));
      } else {
        if (dragState.handle.includes("e")) w = Math.max(minSz, Math.min(1 - o.x, o.w + dx));
        if (dragState.handle.includes("s")) h = Math.max(minSz, Math.min(1 - o.y, o.h + dy));
        if (dragState.handle.includes("w")) {
          const nx = Math.max(0, Math.min(o.x + o.w - minSz, o.x + dx));
          w = o.w + (o.x - nx);
          x = nx;
        }
        if (dragState.handle.includes("n")) {
          const ny = Math.max(0, Math.min(o.y + o.h - minSz, o.y + dy));
          h = o.h + (o.y - ny);
          y = ny;
        }
      }
      cropRect = { x, y, w, h };
      positionCropBox();
    });
    const endDrag = () => { dragState = null; };
    cropBox.addEventListener("pointerup", endDrag);
    cropBox.addEventListener("pointercancel", endDrag);
  }

  if (cropRotateBtn) {
    cropRotateBtn.addEventListener("click", () => {
      cropRotation = (cropRotation + 90) % 360;
      renderCropCanvas();
    });
  }
  if (cropResetBtn) {
    cropResetBtn.addEventListener("click", () => {
      cropRotation = 0;
      cropRect = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
      renderCropCanvas();
    });
  }
  if (cropApplyBtn) {
    cropApplyBtn.addEventListener("click", () => {
      if (!cropTargetEntry) return;
      const entry = cropTargetEntry;
      exportCroppedFile((croppedFile) => {
        URL.revokeObjectURL(entry.previewUrl);
        entry.file = croppedFile;
        entry.isCropped = true;
        entry.previewUrl = URL.createObjectURL(croppedFile);
        const img = entry.el.querySelector(".sn-queue-thumb");
        if (img) img.src = entry.previewUrl;
        closeCropModal();
        runLiveAnalysis(entry);
      });
    });
  }
  if (cropAddCopyBtn) {
    cropAddCopyBtn.addEventListener("click", () => {
      if (!cropTargetEntry) return;
      const src = cropTargetEntry.sourceFile;
      exportCroppedFile((croppedFile) => {
        addFiles([croppedFile], { sourceFile: src, isCropped: true });
        closeCropModal();
        window.StyleNest.toast("Added cropped item to your queue.");
      });
    });
  }
  if (cropModal) {
    cropModal.querySelectorAll("[data-crop-close]").forEach((btn) => btn.addEventListener("click", closeCropModal));
  }

  // Live Camera Modal
  function stopCameraStream() {
    if (cameraStream) {
      cameraStream.getTracks().forEach((track) => track.stop());
      cameraStream = null;
    }
    if (cameraVideo) cameraVideo.srcObject = null;
  }

  function showCameraStatus(msg) {
    if (!cameraStatus) return;
    cameraStatus.textContent = msg;
    cameraStatus.hidden = !msg;
  }

  function closeCamera() {
    stopCameraStream();
    if (cameraModal) cameraModal.hidden = true;
    document.body.classList.remove("overflow-hidden");
    showCameraStatus("");
  }

  async function startCameraStream() {
    stopCameraStream();
    showCameraStatus("Starting camera…");
    if (cameraCaptureBtn) cameraCaptureBtn.disabled = true;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: cameraFacing },
          width: { ideal: 1280 },
          height: { ideal: 1600 },
        },
        audio: false,
      });
      cameraStream = stream;
      cameraVideo.srcObject = stream;
      cameraVideo.classList.toggle("is-mirrored", cameraFacing === "user");
      await cameraVideo.play().catch(() => {});
      showCameraStatus("");
      if (cameraCaptureBtn) cameraCaptureBtn.disabled = false;
    } catch (err) {
      const name = err && err.name ? err.name : "";
      showCameraStatus(
        name === "NotAllowedError" || name === "PermissionDeniedError"
          ? "Camera blocked. Allow camera access or tap Gallery."
          : name === "NotFoundError" || name === "DevicesNotFoundError"
            ? "No camera found. Tap Gallery to choose a photo."
            : "Camera unavailable. Tap Gallery to pick a photo."
      );
      if (cameraCaptureBtn) cameraCaptureBtn.disabled = true;
    }
  }

  function openCamera() {
    if (!cameraModal || !cameraVideo || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      cameraInput.click();
      return;
    }
    cameraModal.hidden = false;
    document.body.classList.add("overflow-hidden");
    startCameraStream();
  }

  function capturePhoto() {
    if (!cameraVideo || !cameraStream || !cameraVideo.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = cameraVideo.videoWidth;
    canvas.height = cameraVideo.videoHeight;
    canvas.getContext("2d").drawImage(cameraVideo, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
        addFiles([new File([blob], `camera-${stamp}.jpg`, { type: "image/jpeg" })]);
        closeCamera();
      },
      "image/jpeg",
      0.92
    );
  }

  fileInput.addEventListener("change", () => { addFiles(fileInput.files); fileInput.value = ""; });
  cameraInput.addEventListener("change", () => { addFiles(cameraInput.files); cameraInput.value = ""; });
  if (openCameraBtn) openCameraBtn.addEventListener("click", openCamera);
  if (cameraCaptureBtn) cameraCaptureBtn.addEventListener("click", capturePhoto);
  if (cameraFlipBtn) {
    cameraFlipBtn.addEventListener("click", () => {
      cameraFacing = cameraFacing === "environment" ? "user" : "environment";
      startCameraStream();
    });
  }
  if (cameraFallbackBtn) {
    cameraFallbackBtn.addEventListener("click", () => {
      closeCamera();
      fileInput.click();
    });
  }
  if (cameraModal) {
    cameraModal.querySelectorAll("[data-camera-close]").forEach((btn) => btn.addEventListener("click", closeCamera));
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (cropModal && !cropModal.hidden) closeCropModal();
      else if (cameraModal && !cameraModal.hidden) closeCamera();
    }
  });
  window.addEventListener("pagehide", stopCameraStream);
  clearBtn.addEventListener("click", () => { if (!isSaving) [...queue].forEach((entry) => removeEntry(entry.id)); });
  uploadAllBtn.addEventListener("click", uploadAll);

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.add("is-dragover"); });
  });
  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => { e.preventDefault(); dropzone.classList.remove("is-dragover"); });
  });
  dropzone.addEventListener("drop", (e) => addFiles(e.dataTransfer.files));
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
  });
})();
