"use strict";
// ---------- The avatar view on the home screen: a face (visi, drawn with WebGL in this browser) that listens, sends what
// you say through the same chat as the message box (so tools and commands work the same), and answers aloud with the
// chosen Kokoro voice. Your words and the answers show as speech bubbles. Loaded after app.js, speech.js and voice.js.
// Every name here starts with av. Nothing leaves this computer: sound goes to Local AI's own Whisper, as with Rec.

const AV = {
  on: false, visi: null, view: null, raf: 0, activity: "", busy: false, // busy: from your words until the answer
  listening: false, mic: null, utter: null, pre: [], floor: 0.02, writing: false, quietUntil: 0,
  ctx: null, analyser: null, wave: null,
  cfg: null,  // the settings from Options → Avatar, kept on the computer
  phase: "idle", level: 0, micLevel: 0, answeredUntil: 0,  // the glow behind the face
};
const AVP = { visi: null, view: null, raf: 0, activity: "", timer: 0 };  // the preview in Options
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

// ---------- the settings, and a face made from them
const AV_DEFAULTS = { figure: "visitor", head: "capsule", body: "slight", spikiness: 0.3, turn: 0, tint: "", framing: "bust", mood: "calm",
  hearing: "curious", answering: "warm", failing: "deflated", gestures: true, ball: true, follow: true, pause: 1.5, sensitivity: 0.6, autolisten: false,
  glow: true };
const avCfg = () => AV.cfg || AV_DEFAULTS;
async function avLoad() {
  try { AV.cfg = (await api("/api/avatar")).settings; } catch { /* the usual avatar */ }
  return avCfg();
}
function avMake(c) {
  const colours = {};
  if (c.turn) colours.turn = c.turn;
  if (c.tint) colours.tint = c.tint;
  return VisiCore.createVisi({
    ...(c.figure === "custom" ? { head: c.head, body: c.body } : { figure: c.figure }),
    restingMood: c.mood, spikiness: c.spikiness, ballWhileWorking: c.ball, followPointer: c.follow,
    ...(Object.keys(colours).length ? { colours } : {}),
  });
}
function avDraw(canvas, visi, c) {  // null when this browser cannot draw it
  try { return VisiCore.mount(canvas, visi, { framing: c.framing }); } catch { return null; }
}
function avRebuild() {  // after a change of settings: a new face with them
  if (!AV.visi) return;
  AV.view?.destroy(); AV.view = null;
  AV.visi = avMake(avCfg()); AV.activity = "";
  if (AV.on) AV.view = avDraw($("av-canvas"), AV.visi, avCfg());
}

async function avShow() {
  if (!AV_OK) { avNote("The avatar could not load in this browser."); return; }
  const c = await avLoad();
  if (!AV.on) return;
  if (!AV.visi) AV.visi = avMake(c);
  if (!AV.view) {
    AV.view = avDraw($("av-canvas"), AV.visi, c);
    if (!AV.view) avNote("This browser cannot draw the avatar (it needs WebGL). Listening and speaking still work.");
  }
  api("/api/voice/prepare", {}).catch(() => {});  // the voice loads now, so the first answer is spoken sooner
  if (!(SP_MIC_OK && LOCAL)) avNote(SP_NO_MIC + " Type below instead; the answers are still spoken.");
  cancelAnimationFrame(AV.raf);
  AV.raf = requestAnimationFrame(avTick);
  avState(AV.listening ? "Listening" : "Press Start listening, or type below.");
  if (c.autolisten && SP_MIC_OK && LOCAL && !AV.listening && !$("chat").hidden) avListen(true);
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
  avGlow(talking);
  if (!AV.visi) return;
  if (talking && !VO.audio.paused) {
    avDo("speak");
    AV.visi.voice(avLoudness());
  } else {
    AV.visi.voice(null);
    avDo(AV.busy ? (avCfg().ball ? "work" : "think") : AV.writing || talking ? "think" : AV.utter || AV.listening ? "listen" : "idle");
  }
}

// the glow behind the face: one look for each thing it does (style.css, #av-glow)
function avGlow(talking) {
  const now = performance.now(), playing = !VO.audio.paused;
  const phase = now < AV.answeredUntil ? "answered"  // the flash for the answer always shows in full
    : playing || talking ? "speaking"  // between two spoken pieces it stays
    : AV.busy || AV.writing ? "thinking"
    : AV.utter ? "recording"
    : AV.listening ? "waiting" : "idle";
  const box = $("avatar");
  if (phase !== AV.phase) { AV.phase = phase; box.dataset.phase = phase; }
  const want = phase === "speaking" ? (playing ? avLoudness() : 0) : phase === "recording" ? Math.min(1, AV.micLevel * 2.5) : 0;
  AV.level += (want - AV.level) * (want > AV.level ? 0.5 : 0.12);  // quick to rise, slow to fall
  box.style.setProperty("--level", AV.level.toFixed(3));
  box.classList.toggle("no-glow", !avCfg().glow);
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

function avFeel(when, hold) {
  const f = avCfg()[when];
  if (f) AV.visi?.feel(f, { hold });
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
  avFeel("hearing", 2);
  avState("Thinking");
});
document.addEventListener("chat-step", (e) => { if (AV.busy) avState(e.detail); });
document.addEventListener("chat-answer", (e) => {
  AV.busy = false;
  avBubble("ai", e.detail || "(No answer.)");
  AV.answeredUntil = performance.now() + 1200;  // the glow shows the answer has come, then the voice takes over
  avFeel("answering", 3);
  if (avCfg().gestures) AV.visi?.accent("soft-nod");
  avState(AV.listening ? "Listening" : "");
});
document.addEventListener("chat-error", (e) => {
  AV.busy = false;
  avBubble("ai", e.detail, "error");
  avFeel("failing", 2);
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
  AV.micLevel = level;
  if (!pcm.byteLength) return;
  // while it thinks, writes or speaks, what the microphone hears is not a new question
  if (AV.busy || AV.writing || avTalking() || performance.now() < AV.quietUntil) { AV.utter = null; AV.pre = []; return; }
  const loud = level > Math.max(0.12 - 0.1 * avCfg().sensitivity, AV.floor * 3);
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
  if (u.quiet >= avCfg().pause * AV_SECOND || u.chunks.length >= 30 * AV_SECOND) {  // a pause ends it; 30 s at most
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

$("av-settings").onclick = () => { AV.goSettings = true; $("to-options").click(); };

// ---------- Options → Avatar: the form and a live preview
const AV_NAME = (n) => n[0].toUpperCase() + n.slice(1).replace(/-/g, " ");
const avOpt = (v, t) => Object.assign(el("option", t), { value: v });
const AVS_RANGES = { spikiness: (v) => Math.round(v * 100) + " %", turn: (v) => (v > 0 ? "+" : "") + v + "°",
  pause: (v) => Number(v).toFixed(1) + " s", sensitivity: (v) => Math.round(v * 100) + " %" };
const AVS_FEELINGS = ["mood", "hearing", "answering", "failing"];
const AVS_CHECKS = ["gestures", "ball", "follow", "autolisten", "glow"];

function avFormFill(c) {
  if (!$("avs-figure").options.length) {  // the choices, once
    $("avs-figure").append(...VisiCore.FIGURE_NAMES.map((n) => avOpt(n, AV_NAME(n))), avOpt("custom", "My own: choose the head and body"));
    $("avs-head").append(...AV_HEADS.map((n) => avOpt(n, AV_NAME(n) + " head")));
    $("avs-body").append(...AV_BODIES.map((n) => avOpt(n, AV_NAME(n) + " body")));
    for (const k of AVS_FEELINGS) $("avs-" + k).append(...(k === "mood" ? [] : [avOpt("", "Nothing")]), ...VisiCore.FEELING_NAMES.map((n) => avOpt(n, AV_NAME(n))));
    $("avp-feeling").append(...VisiCore.FEELING_NAMES.map((n) => avOpt(n, AV_NAME(n))));
  }
  for (const k of ["figure", "head", "body", "framing", ...AVS_FEELINGS]) $("avs-" + k).value = c[k];
  for (const k of Object.keys(AVS_RANGES)) $("avs-" + k).value = c[k];
  for (const k of AVS_CHECKS) $("avs-" + k).checked = c[k];
  $("avs-tint-on").checked = !!c.tint;
  if (c.tint) $("avs-tint").value = c.tint;
  avFormShow();
}
function avFormShow() {  // the numbers next to the sliders, and what can be chosen now
  for (const [k, f] of Object.entries(AVS_RANGES)) $(`avs-${k}-n`).textContent = f(Number($("avs-" + k).value));
  const own = $("avs-figure").value === "custom";
  $("avs-head").disabled = $("avs-body").disabled = !own;
  $("avs-tint").disabled = !$("avs-tint-on").checked;
}
function avFormRead() {
  const c = { ...avCfg() };
  for (const k of ["figure", "head", "body", "framing", ...AVS_FEELINGS]) c[k] = $("avs-" + k).value;
  for (const k of Object.keys(AVS_RANGES)) c[k] = Number($("avs-" + k).value);
  for (const k of AVS_CHECKS) c[k] = $("avs-" + k).checked;
  c.tint = $("avs-tint-on").checked ? $("avs-tint").value : "";
  if (c.figure !== "custom" && AV_FIGURE_PARTS[c.figure]) [c.head, c.body] = AV_FIGURE_PARTS[c.figure];
  return c;
}
// a named figure is a head on a body: choosing "My own" starts from the figure shown
const AV_FIGURE_PARTS = { keeper: ["small", "mountain"], visitor: ["capsule", "slight"], sprout: ["big", "slight"], sentinel: ["block", "square"],
  lantern: ["pebble", "column"], flame: ["drop", "taper"], warden: ["dome", "square"] };
const AV_HEADS = ["small", "capsule", "big", "block", "pebble", "drop", "dome", "loaf"];
const AV_BODIES = ["mountain", "column", "square", "longneck", "slight", "shrug", "taper"];

function avFormChanged() {
  const c = avFormRead();
  if (c.figure !== "custom") { $("avs-head").value = c.head; $("avs-body").value = c.body; }
  avFormShow();
  AV.cfg = c;
  avPreview(c);
  avRebuild();
  clearTimeout(AVP.timer);
  AVP.timer = setTimeout(async () => {  // saved a moment after the last change
    try { AV.cfg = (await api("/api/avatar", c)).settings; $("avs-state").textContent = "Saved."; }
    catch (e) { $("avs-state").textContent = e.message; }
  }, 400);
}
for (const k of ["figure", "head", "body", "framing", "tint-on", "tint", ...AVS_FEELINGS, ...AVS_CHECKS, ...Object.keys(AVS_RANGES)]) {
  $("avs-" + k).addEventListener(k in AVS_RANGES || k === "tint" ? "input" : "change", avFormChanged);
}
$("avs-reset").onclick = async () => {
  try { AV.cfg = (await api("/api/avatar", { reset: true })).settings; } catch (e) { $("avs-state").textContent = e.message; return; }
  avFormFill(AV.cfg); avPreview(AV.cfg); avRebuild();
  $("avs-state").textContent = "Back to the usual avatar.";
};

function avPreview(c) {
  AVP.view?.destroy();
  AVP.visi = avMake(c); AVP.activity = "";
  AVP.view = avDraw($("avp-canvas"), AVP.visi, c);
  cancelAnimationFrame(AVP.raf);
  AVP.raf = requestAnimationFrame(avPreviewTick);
}
function avPreviewTick() {
  if ($("options").hidden) { AVP.view?.destroy(); AVP.view = null; AVP.visi = null; return; }  // Options closed: stop drawing
  AVP.raf = requestAnimationFrame(avPreviewTick);
  const talking = !VO.audio.paused, a = talking ? "speak" : "idle";
  if (a !== AVP.activity) { AVP.activity = a; AVP.visi[a](); }
  AVP.visi.voice(talking ? avLoudness() : null);
}
$("avp-feel").onclick = () => AVP.visi?.feel($("avp-feeling").value, { hold: 3 });
$("avp-gesture").onclick = () => AVP.visi?.accent("soft-nod");
$("avp-say").onclick = async () => {
  avSound();
  voStop();
  const my = VO.n;
  try { await voPlay(await voPiece("", $("vo-voice").value), my); } catch (e) { $("avs-state").textContent = e.message; }
};
$("vo-try").addEventListener("click", avSound);  // the preview moves with "Try this voice" too

// called when Options opens
async function avOptions() {
  if (!AV_OK) { $("avs-state").textContent = "The avatar could not load in this browser."; return; }
  const c = await avLoad();
  avFormFill(c);
  avPreview(c);
  if (!AVP.view) $("avs-state").textContent = "This browser cannot draw the avatar (it needs WebGL).";
  if (AV.goSettings) {  // from the Avatar settings button; the panels above fill in a moment later, so once more then
    AV.goSettings = false;
    const go = () => { if (!$("options").hidden) $("avatar-panel").scrollIntoView({ block: "start" }); };
    go(); setTimeout(go, 700);
  }
}

// the view chosen last time; the face itself is drawn only once the chat page shows
try { if (localStorage.getItem("dash") === "avatar") avSet(true, false); } catch { /* the dashboard */ }
