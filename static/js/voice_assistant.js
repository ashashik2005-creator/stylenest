/* ============================================================================
   StyleNest — Voice Stylist Assistant (Web Speech API + Real Closet & Weather)
   100% browser-native SpeechRecognition & speechSynthesis — zero API keys needed.
   Includes typed fallback & quick prompts for devices without a microphone.
   ============================================================================ */

(function () {
  "use strict";

  const fab = document.getElementById("sn-voice-fab");
  const panel = document.getElementById("sn-voice-panel");
  if (!fab || !panel) return;

  const closeBtn = panel.querySelector("[data-voice-close]");
  const micBtn = document.getElementById("sn-voice-mic");
  const stopBtn = document.getElementById("sn-voice-stop");
  const form = document.getElementById("sn-voice-form");
  const input = document.getElementById("sn-voice-input");
  const statusEl = document.getElementById("sn-voice-status");
  const replyEl = document.getElementById("sn-voice-reply");
  const previewEl = document.getElementById("sn-voice-preview");

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  let recognition = null;
  let listening = false;
  let muted = false;
  let chosenVoice = null;

  // Prefer the warmest, smoothest natural female voice available on this device/browser
  const PREFERRED_FEMALE_VOICES = [
    /aria online.*natural/i,
    /jenny online.*natural/i,
    /ava online.*natural/i,
    /sonia online.*natural/i,
    /neerja online.*natural/i,
    /emma online.*natural/i,
    /google uk english female/i,
    /samantha/i,
    /serena/i,
    /moira/i,
    /karen/i,
    /tessa/i,
    /victoria/i,
    /google us english/i,
    /zira/i,
    /hazel/i,
    /heera/i,
    /susan/i,
    /female/i,
  ];
  const AVOID_MALE_VOICES = /\b(david|mark|george|ravi|daniel|alex|fred|tom|male|guy|ryan|prabhat|william)\b/i;

  function pickSoftFemaleVoice() {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;
    const enVoices = voices.filter((v) => /^en/i.test(v.lang || ""));
    const pool = enVoices.length ? enVoices : voices;

    for (const pattern of PREFERRED_FEMALE_VOICES) {
      const hit = pool.find((v) => pattern.test(v.name) && !AVOID_MALE_VOICES.test(v.name));
      if (hit) return hit;
    }
    const nonMale = pool.find((v) => !AVOID_MALE_VOICES.test(v.name));
    return nonMale || pool[0] || null;
  }

  if ("speechSynthesis" in window) {
    chosenVoice = pickSoftFemaleVoice();
    window.speechSynthesis.onvoiceschanged = () => {
      chosenVoice = pickSoftFemaleVoice();
    };
  }

  const OCCASIONS = ["office", "casual", "party", "college", "travel", "wedding", "festive", "gym"];

  function setOpen(open) {
    panel.hidden = !open;
    fab.setAttribute("aria-expanded", String(open));
    if (!open) {
      stopListening();
      stopSpeaking();
    }
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch {}
    }
    if (stopBtn) stopBtn.hidden = true;
  }

  function speak(text) {
    if (muted || !("speechSynthesis" in window) || !text) return;
    stopSpeaking();
    try {
      const u = new SpeechSynthesisUtterance(text);
      const voice = chosenVoice || pickSoftFemaleVoice();
      if (voice) {
        u.voice = voice;
        u.lang = voice.lang || "en-US";
      } else {
        u.lang = "en-US";
      }
      // Smooth, soft, natural warm pacing
      u.rate = 0.94;
      u.pitch = 1.06;
      u.volume = 0.95;
      u.onstart = () => { if (stopBtn) stopBtn.hidden = false; };
      u.onend = () => { if (stopBtn) stopBtn.hidden = true; };
      u.onerror = () => { if (stopBtn) stopBtn.hidden = true; };
      window.speechSynthesis.speak(u);
    } catch {}
  }

  function showReply(text, spoken, outfit) {
    replyEl.textContent = text;
    replyEl.hidden = false;
    previewEl.textContent = "";
    previewEl.hidden = true;

    if (outfit && Array.isArray(outfit.items) && outfit.items.length) {
      const strip = document.createElement("div");
      strip.className = "d-flex flex-wrap gap-2 mt-2";
      outfit.items.slice(0, 4).forEach((item) => {
        const a = document.createElement("a");
        a.href = item.detail_url || "/wardrobe";
        a.className = "sn-voice-thumb";
        const img = document.createElement("img");
        img.src = item.thumb_url;
        img.alt = item.name || "Garment";
        a.appendChild(img);
        strip.appendChild(a);
      });
      const go = document.createElement("a");
      go.href = `/studio?occasion=${encodeURIComponent(outfit.occasion || "casual")}`;
      go.className = "btn-sn-outline btn-sn-sm mt-2";
      go.textContent = "Open in Outfits";
      previewEl.append(strip, go);
      previewEl.hidden = false;
    }
    speak(spoken || text);
  }

  async function handleCommand(raw) {
    const cmd = (raw || "").trim();
    if (!cmd) return;
    statusEl.textContent = "Thinking…";
    replyEl.hidden = true;
    previewEl.hidden = true;

    try {
      const resp = await fetch("/api/voice-ask", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": window.StyleNest.csrfToken(),
        },
        body: JSON.stringify({ message: cmd }),
      });
      const data = await resp.json().catch(() => ({ ok: false }));
      statusEl.textContent = "Listening ready. Tap mic anytime.";
      if (!resp.ok || !data.ok) {
        showReply("Sorry, I couldn't answer right now. Please try again.");
        return;
      }
      showReply(data.reply || "Ask me about any outfit, colour, or city weather.", data.reply, data.outfit || null);
      if (data.navigate) {
        window.setTimeout(() => { window.location.href = data.navigate; }, 700);
      }
    } catch {
      statusEl.textContent = "Listening ready. Tap mic anytime.";
      showReply("Couldn't reach the stylist right now. Please try again.");
    }
  }

  function stopListening() {
    listening = false;
    micBtn.classList.remove("is-listening");
    micBtn.setAttribute("aria-pressed", "false");
    if (recognition) {
      try { recognition.stop(); } catch {}
    }
  }

  function startListening() {
    if (!SpeechRec) {
      statusEl.textContent = "Voice mic isn't supported here. Type a request below.";
      input.focus();
      return;
    }
    if (listening) {
      stopListening();
      return;
    }
    stopSpeaking();
    recognition = new SpeechRec();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      listening = true;
      micBtn.classList.add("is-listening");
      micBtn.setAttribute("aria-pressed", "true");
      statusEl.textContent = "Listening… try “What should I wear?”";
    };
    recognition.onresult = (ev) => {
      const transcript = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : "";
      if (transcript) {
        input.value = transcript;
        handleCommand(transcript);
      }
    };
    recognition.onerror = (ev) => {
      stopListening();
      statusEl.textContent =
        ev.error === "not-allowed"
          ? "Microphone blocked. Allow mic access or type below."
          : "Didn't catch that. Try tapping the mic again.";
    };
    recognition.onend = () => {
      stopListening();
    };
    try {
      recognition.start();
    } catch {
      stopListening();
    }
  }

  fab.addEventListener("click", () => setOpen(panel.hidden));
  if (closeBtn) closeBtn.addEventListener("click", () => setOpen(false));
  if (micBtn) micBtn.addEventListener("click", startListening);
  if (stopBtn) stopBtn.addEventListener("click", stopSpeaking);
  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      handleCommand(input.value);
    });
  }
  panel.querySelectorAll("[data-voice-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const prompt = btn.getAttribute("data-voice-prompt");
      input.value = prompt;
      handleCommand(prompt);
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) setOpen(false);
  });
})();
