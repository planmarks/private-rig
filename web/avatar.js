"use strict";
// ---------- The avatar view on the home screen: a face (visi, drawn with WebGL in this browser) that listens, sends what
// you say through the same chat as the message box (so tools and commands work the same), and answers aloud with the
// chosen Kokoro voice. Your words and the answers show as speech bubbles. Loaded after app.js, speech.js and voice.js.
// Every name here starts with av. Nothing leaves this computer: sound goes to Local AI's own Whisper, as with Rec.

const AV = {
  on: false, visi: null, view: null, raf: 0, activity: "", busy: false, // busy: from your words until the answer
  listening: false, mic: null, utter: null, pre: [], floor: 0.02, writing: false, quietUntil: 0,
  ctx: null, analyser: null, wave: null,
};
const AV_OK = !!window.VisiCore;
const AV_SECOND = 4;  // the microphone hands over sound 4 times a second
const AV_JUNK = /^(you|thank you\.?|thanks for watching[.!]?|\.+|\[.*\]|\(.*\))$/i;  // what Whisper hears in plain noise

function avSpeaks() { return AV.on; }  // voice.js reads answers aloud while the avatar is shown
function avNote(t) { $("av-note").textContent = t || ""; }
function avState(t) { $("av-state").textContent = t || ""; }

// ---------- the switch between the dashboard and the avatar
function avSet(on, keep = true) {
  AV.on = on;
  if (keep) try { localStorage.setItem("dash", on ? "avatar" : "dashboard"); } catch { /* not remembered */ }
  $("dash-switch").setAttribute("aria-checked", on);
  $("chat").classList.toggle("av", on);
  $("avatar").hidden = !on;
  if (on) avShow(); else { avListen(false); avHide(); }
}
$("dash-switch").onclick = () => { avSound(); avSet(!AV.on); };

function avFigure() {
  const all = AV_OK ? VisiCore.FIGURE_NAMES : [];
  let f = "";
  try { f = localStorage.getItem("av-figure") || ""; } catch { /* default */ }
  return all.includes(f) ? f : all[0] === undefined ? "" : all.includes("visitor") ? "visitor" : all[0];
}

function avShow() {
  if (!AV_OK) { avNote("The avatar could not load in this browser."); return; }
  if (!AV.visi) {
    AV.visi = VisiCore.createVisi({ figure: avFigure(), restingMood: "calm", followPointer: true });
    $("av-figure").replaceChildren(...VisiCore.FIGURE_NAMES.map((n) => Object.assign(el("option", n[0].toUpperCase() + n.slice(1)), { value: n })));
    $("av-figure").value = avFigure();
  }
  if (!AV.view) {
    try { AV.view = VisiCore.mount($("av-canvas"), AV.visi, { framing: "bust" }); }
    catch { avNote("This browser cannot draw the avatar (it needs WebGL). Listening and speaking still work."); }
  }
  avVoices();
  if (!(SP_MIC_OK && LOCAL)) avNote(SP_NO_MIC + " Type below instead; the answers are still spoken.");
  cancelAnimationFrame(AV.raf);
  AV.raf = requestAnimationFrame(avTick);
  avState(AV.listening ? "Listening" : "Press Start listening, or type below.");
}
function avHide() {
  cancelAnimationFrame(AV.raf);
  AV.view?.destroy(); AV.view = null;  // the graphics card is free again on the dashboard
}

// ---------- what the face does, every frame
function avDo(activity) {
  if (activity === AV.activity || !AV.visi) return;
  AV.activity = activity;
  AV.visi[activity]();
}
const avTalking = () => !VO.audio.paused || $("voice-on").classList.contains("speaking");
function avTick() {
  AV.raf = requestAnimationFrame(avTick);
  if ($("chat").hidden && AV.listening) avListen(false);  // another page: the microphone is let go
  const talking = avTalking();
  $("av-quiet").hidden = !talking;
  if (talking) AV.quietUntil = performance.now() + 700;  // a short pause after speaking, so it does not hear itself
  if (!AV.visi) return;
  if (talking && !VO.audio.paused) {
    avDo("speak");
    AV.visi.voice(avLoudness());
  } else {
    AV.visi.voice(null);
    avDo(AV.busy || AV.writing || talking ? "think" : AV.utter ? "listen" : AV.listening ? "listen" : "idle");
  }
}

// the voice's loudness moves the face; the sound goes through the browser's sound engine for that
function avSound() {
  if (AV.ctx) { AV.ctx.resume().catch(() => {}); return; }
  try {
    AV.ctx = new AudioContext();
    const src = AV.ctx.createMediaElementSource(VO.audio);
    AV.analyser = AV.ctx.createAnalyser();
    AV.analyser.fftSize = 512;
    AV.wave = new Uint8Array(AV.analyser.fftSize);
    src.connect(AV.analyser); AV.analyser.connect(AV.ctx.destination);
  } catch { AV.ctx = null; AV.analyser = null; }
}
function avLoudness() {
  if (!AV.analyser) return 0.5;
  AV.analyser.getByteTimeDomainData(AV.wave);
  let sum = 0;
  for (const v of AV.wave) sum += ((v - 128) / 128) ** 2;
  return Math.min(1, Math.sqrt(sum / AV.wave.length) * 5);
}

// ---------- speech bubbles
function avBubble(who, text, cls = "") {
  const b = el("div", undefined, `av-bubble ${who} ${cls}`.trim());
  if (who === "ai" && !cls) render(b, text); else b.textContent = text;
  const box = $("av-talk");
  box.append(b);
  while (box.children.length > 12) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;  // only the bubbles scroll, never the page
  return b;
}
document.addEventListener("chat-asked", (e) => {
  avBubble("me", e.detail);
  AV.busy = true;
  AV.visi?.feel("curious", { hold: 2 });
  avState("Thinking");
});
document.addEventListener("chat-step", (e) => { if (AV.busy) avState(e.detail); });
document.addEventListener("chat-answer", (e) => {
  AV.busy = false;
  avBubble("ai", e.detail || "(No answer.)");
  AV.visi?.feel("warm", { hold: 3 });
  AV.visi?.accent("soft-nod");
  avState(AV.listening ? "Listening" : "");
});
document.addEventListener("chat-error", (e) => {
  AV.busy = false;
  avBubble("ai", e.detail, "error");
  AV.visi?.feel("deflated", { hold: 2 });
  avState(AV.listening ? "Listening" : "");
});
document.addEventListener("chat-space", () => {
  AV.busy = false;
  avBubble("ai", "My Space answers in its own window, which only the Dashboard view shows. Switch to Dashboard to see it.", "note");
  avState(AV.listening ? "Listening" : "");
});

// ---------- listening: it waits for speech, keeps it until you pause, then writes it down and sends it
async function avListen(on) {
  const b = $("av-listen");
  if (on && !(SP_MIC_OK && LOCAL)) { avNote(SP_NO_MIC); return; }
  if (on === AV.listening) return;
  AV.listening = on;
  b.setAttribute("aria-pressed", on);
  b.textContent = on ? "Stop listening" : "Start listening";
  $("av-level").hidden = !on;
  if (!on) {
    AV.utter = null; AV.pre = [];
    const m = AV.mic; AV.mic = null;
    await m?.stop();
    if (AV.on) avState(AV.busy ? "Thinking" : "");
    return;
  }
  api("/api/speech/prepare", {}).catch(() => {});  // Whisper gets ready while you start talking
  try { AV.mic = await spMic(avHeard); }
  catch (e) { AV.listening = false; b.setAttribute("aria-pressed", false); b.textContent = "Start listening"; $("av-level").hidden = true; avNote(e.message); return; }
  if (!AV.listening) { AV.mic.stop(); AV.mic = null; return; }  // turned off while the microphone was starting
  avNote("");
  avState("Listening");
}
$("av-listen").onclick = () => { avSound(); avListen(!AV.listening); };
$("av-quiet").onclick = () => voStop();

function avHeard(pcm, level) {
  $("av-level").value = level;
  if (!pcm.byteLength) return;
  // while it thinks, writes or speaks, what the microphone hears is not a new question
  if (AV.busy || AV.writing || avTalking() || performance.now() < AV.quietUntil) { AV.utter = null; AV.pre = []; return; }
  const loud = level > Math.max(0.06, AV.floor * 3);
  if (!AV.utter) {
    AV.floor = 0.9 * AV.floor + 0.1 * Math.min(level, 0.2);  // how loud the room is
    AV.pre.push(pcm);
    if (AV.pre.length > 2) AV.pre.shift();  // half a second before the first loud part, so the first word is whole
    if (loud) { AV.utter = { chunks: AV.pre, loud: 1, quiet: 0 }; AV.pre = []; avState("Hearing you"); }
    return;
  }
  const u = AV.utter;
  u.chunks.push(pcm);
  if (loud) { u.loud++; u.quiet = 0; } else u.quiet++;
  if (u.quiet >= 1.5 * AV_SECOND || u.chunks.length >= 30 * AV_SECOND) {  // a pause of 1.5 s ends it; 30 s at most
    AV.utter = null;
    if (u.loud >= 2) avWrite(u.chunks); else avState("Listening");  // a click or a cough is not speech
  }
}

async function avWrite(chunks) {
  AV.writing = true;
  avState("Writing down what you said");
  let text = "";
  try { ({ text } = await spSound("/api/speech/once", chunks)); }
  catch (e) { avNote(e.message); }
  AV.writing = false;
  text = (text || "").trim();
  if (!text || AV_JUNK.test(text)) { avState(AV.listening ? "Listening" : ""); return; }
  if ($("send").disabled) {  // the last question is still being answered
    avBubble("me", text, "note");
    avBubble("ai", "I am still on the last question. Ask again when I have answered.", "note");
    avState("Thinking");
    return;
  }
  $("text").value = text;
  $("ask").requestSubmit();
}

// ---------- the voice and the figure
async function avVoices() {
  let s;
  try { s = await api("/api/voice"); } catch { return; }
  const pick = $("av-voice");
  pick.replaceChildren(...Object.entries(s.voices).map(([lang, list]) => {
    const g = el("optgroup");
    g.label = lang;
    g.append(...list.map((v) => Object.assign(el("option", v.label), { value: v.id })));
    return g;
  }));
  pick.value = s.voice;
  pick.onchange = async () => {
    try {
      await api("/api/voice/settings", { model: s.model, voice: pick.value, speed: s.speed });
      if (typeof voOptions === "function" && !$("options").hidden) voOptions();
      avSound();
      voStop();
      const my = VO.n;
      voPlay(await voPiece("", pick.value), my);  // a short sample of the new voice
    } catch (e) { avNote(e.message); }
  };
  if (!s.models.find((m) => m.id === s.model)?.ready) avNote("The voice downloads the first time it speaks, about 140 MB, once.");
  api("/api/voice/prepare", {}).catch(() => {});  // the voice loads now, so the first answer is spoken sooner
}
$("av-figure").onchange = () => {
  const f = $("av-figure").value;
  try { localStorage.setItem("av-figure", f); } catch { /* not remembered */ }
  AV.visi?.character({ figure: f });
};

// the view chosen last time; the face itself is drawn only once the chat page shows
try { if (localStorage.getItem("dash") === "avatar") avSet(true, false); } catch { /* the dashboard */ }
