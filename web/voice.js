"use strict";
// ---------- reading answers aloud with Kokoro, on this computer. The speaker button next to Rec turns it on and off.
// An answer is cut into pieces of whole sentences; the next two are made while one plays.
// Each answer has its own button at the bottom: read it aloud, pause, continue.

const VO = { on: false, n: 0, audio: new Audio(), stop: null, box: null, paused: false };  // box: the answer being read
try { VO.on = localStorage.getItem("voice") === "1"; } catch { /* off */ }

function voButton() {
  const b = $("voice-on");
  b.setAttribute("aria-pressed", VO.on);
  b.title = VO.on ? "Answers are read aloud. Click to turn off." : "Read answers aloud";
}
function voStop() {
  VO.n++;
  VO.audio.pause();
  VO.audio.removeAttribute("src");
  VO.stop?.();
  VO.box = null; VO.paused = false;
  $("voice-on").classList.remove("speaking");
  voMark();
}

// ---------- the button under each answer
const VO_LOOK = { idle: ["Read aloud", "Read this answer aloud"], playing: ["Pause", "Pause the reading"], paused: ["Continue", "Continue the reading"] };
function voMark() {
  for (const b of document.querySelectorAll("#messages .vo-play")) {
    const state = b.parentElement !== VO.box ? "idle" : VO.paused ? "paused" : "playing";
    if (b.dataset.state === state) continue;
    b.dataset.state = state;
    b.lastChild.textContent = VO_LOOK[state][0];
    b.setAttribute("aria-label", VO_LOOK[state][1]);
  }
}
function voAddButton(box, text) {
  if (!text?.trim()) return;
  const b = el("button", undefined, "vo-play");
  b.type = "button";
  b.append(el("span", undefined, "icon"), el("span", VO_LOOK.idle[0]));
  b.dataset.state = "idle";
  b.setAttribute("aria-label", VO_LOOK.idle[1]);
  b.onclick = () => {
    if (VO.box !== box) { voSpeak(text, true, box); return; }
    if (VO.paused) voResume(); else voPause();
  };
  box.append(b);
  voMark();
}
function voPause() {
  VO.paused = true;
  VO.audio.pause();
  $("voice-on").classList.remove("speaking");
  voMark();
}
function voResume() {
  VO.paused = false;
  $("voice-on").classList.add("speaking");
  if (VO.audio.getAttribute("src")) voGo();  // else the next piece starts by itself when it is ready
  voMark();
}
function voGo() {
  VO.audio.play().catch((e) => {
    if (e.name === "AbortError") return;  // paused again before it started
    spSay(e.name === "NotAllowedError" ? "The browser did not allow the sound. Click the page once, then try again." : "This browser could not play the voice.");
    VO.stop?.();
  });
}
async function voPiece(text, voice = "") {
  let r;
  try { r = await fetch("/api/voice/say", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, voice }) }); }
  catch { throw new Error("The computer is not answering."); }
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new Error(typeof d.detail === "string" ? d.detail : "The answer could not be read aloud.");
  }
  return r.blob();
}
function voPlay(blob, my) {
  return new Promise((done) => {
    if (my !== VO.n) { done(); return; }
    const url = URL.createObjectURL(blob);
    const end = () => { URL.revokeObjectURL(url); VO.audio.onended = VO.audio.onerror = null; VO.stop = null; done(); };
    VO.stop = end;
    VO.audio.onended = VO.audio.onerror = end;
    VO.audio.src = url;
    if (!VO.paused) voGo();  // paused: it waits for Continue
  });
}
// called with each new answer (and its message, for its button); does nothing while the speaker is off
async function voSpeak(text, force, box = null) {
  if (!(VO.on || force || (typeof avSpeaks === "function" && avSpeaks())) || !text) return;
  voStop();
  const my = VO.n;
  VO.box = box;
  voMark();
  let parts;
  try { ({ pieces: parts } = await api("/api/voice/pieces", { text: text.slice(0, 60000) })); } catch (e) { spSay(e.message); return; }
  if (my !== VO.n || !parts.length) return;
  if (!VO.paused) $("voice-on").classList.add("speaking");
  const made = [];  // the computer makes one at a time; two wait ready, so it never stands still
  const ahead = (i) => { if (i < parts.length && !made[i]) (made[i] = voPiece(parts[i])).catch(() => {}); };  // its error is shown when its turn comes
  for (let i = 0; i < parts.length; i++) {
    ahead(i);
    let blob;
    try { blob = await made[i]; } catch (e) { if (my === VO.n) { spSay(e.message); voStop(); } return; }
    if (my !== VO.n) return;
    ahead(i + 1);
    if (i + 1 < parts.length) made[i + 1].then?.(() => { if (my === VO.n) ahead(i + 2); }, () => {});  // in order, one after the other
    made[i] = true;  // lets go of the sound
    await voPlay(blob, my);
    if (my !== VO.n) return;
  }
  $("voice-on").classList.remove("speaking");
  VO.box = null; voMark();
  if (chatId) setTimeout(loadChats, 25000);  // the chat gets its title after the reading
}
$("voice-on").onclick = async () => {
  VO.on = !VO.on;
  try { localStorage.setItem("voice", VO.on ? "1" : "0"); } catch { /* not remembered */ }
  voButton();
  if (!VO.on) { voStop(); spSay(""); return; }
  try {  // load the model now, so the next answer is read without a wait
    const s = await api("/api/voice/prepare", {});
    const m = s.models.find((x) => x.id === s.model);
    if (!m?.ready) spSay(`Getting the voice ready. The first time it downloads once, about ${m?.size}.`);
  } catch (e) { spSay(e.message); }
};
voButton();

// ---------- Options: the voice model, the voice and the speed
async function voOptions() {
  let s;
  try { s = await api("/api/voice"); } catch { return; }
  $("vo-model").replaceChildren(...s.models.map((m) => Object.assign(el("option",
    `${m.label} · ${m.id === "piper" ? `about ${m.size} a voice` : m.ready ? "downloaded" : m.size} · ${m.note}`), { value: m.id })));
  voVoices(s);
  $("vo-model").value = s.model;
  $("vo-speed").min = s.speeds[0]; $("vo-speed").max = s.speeds[1]; $("vo-speed").value = s.speed;
  voSpeedText();
  voState(s);
}
// Kokoro and Piper have their own voices; a Piper voice says whether it is downloaded
function voVoices(s) {
  const piper = s.model === "piper";
  $("vo-voice").replaceChildren(...Object.entries(piper ? s.piper_voices : s.voices).map(([lang, list]) => {
    const g = el("optgroup");
    g.label = lang;
    g.append(...list.map((v) => Object.assign(el("option", v.label + (piper && !v.ready ? " · download" : "")), { value: v.id })));
    return g;
  }));
  $("vo-voice").value = s.voice;
  $("vo-voice").dataset.model = s.model;
}
function voPace(m) {
  if (!m?.pace) return "";
  return m.pace > 0.9 ? ` Too slow here: 10 seconds of speech took ${Math.round(m.pace * 10)} seconds to make, so there are gaps. Try another voice model.`
    : ` 10 seconds of speech took ${Math.max(1, Math.round(m.pace * 10))} to make.`;
}
function voState(s) {
  const m = s.models.find((x) => x.id === s.model);
  $("vo-state").className = s.error ? "error" : "hint";
  $("vo-state").textContent = s.error || s.loading || (s.loaded === s.model ? "Ready." + voPace(m) : m?.ready
    ? "Downloaded. It loads when it is first used." + voPace(m) : `Not downloaded yet (${m?.size}). It downloads when you turn the speaker on or press Try this voice.`);
  clearTimeout(voState.t);
  if (s.loading) voState.t = setTimeout(async () => { if (!$("options").hidden) try { voState(await api("/api/voice")); } catch { /* later */ } }, 2000);
}
const voSpeedText = () => { $("vo-speed-n").textContent = Number(Number($("vo-speed").value).toFixed(2)) + "×"; };
async function voSave() {
  try {
    const model = $("vo-model").value, same = $("vo-voice").dataset.model === model;  // another model: the voice it had
    const s = await api("/api/voice/settings", { model, voice: same ? $("vo-voice").value : "", speed: Number($("vo-speed").value) });
    voVoices(s);
    voState(s);
    note("Saved.");
  } catch (e) { note(e.message); }
}
$("vo-model").onchange = $("vo-voice").onchange = $("vo-speed").onchange = voSave;
$("vo-speed").oninput = voSpeedText;
$("vo-try").onclick = async () => {
  voStop();
  const my = VO.n;
  $("vo-try").disabled = true;
  try {
    const blob = await voPiece("", $("vo-voice").value);
    api("/api/voice").then(voState).catch(() => {});  // shows how quick it was
    await voPlay(blob, my);
  }
  catch (e) {
    $("vo-state").className = "hint"; $("vo-state").textContent = e.message;
    setTimeout(() => api("/api/voice").then(voState).catch(() => {}), 1500);
  }
  $("vo-try").disabled = false;
};
