"use strict";
// Speech to text: the Rec button by the message box, and Transcribe in the Activity panel. Loaded after app.js and uses
// its helpers. Every name here starts with sp so it cannot clash with app.js.
// Sound goes only to this computer's own Local AI; the Whisper model runs there.

const SP_MIC_OK = !!(navigator.mediaDevices && window.AudioWorkletNode);
const SP_NO_MIC = LOCAL ? "This browser cannot use the microphone here." :
  "The microphone works only on the computer that runs Local AI: browsers allow it only on localhost.";
let spInfo = null;  // models, languages and the chosen ones

async function spSound(path, chunks) {  // plain 16-bit sound to the server
  const size = chunks.reduce((a, c) => a + c.byteLength, 0), all = new Uint8Array(size);
  let at = 0;
  for (const c of chunks) { all.set(new Uint8Array(c), at); at += c.byteLength; }
  let r;
  try { r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: all }); }
  catch { throw new Error("The computer is not answering."); }
  const d = await r.json().catch(() => ({}));
  if (r.status === 401) show("login");
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The sound was not accepted.");
  return d;
}

// the microphone: calls onChunk with 16 kHz 16-bit sound every quarter of a second, and how loud it was (0 to 1)
async function spMic(onChunk) {
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { throw new Error(e.name === "NotAllowedError" ? "The browser was not allowed to use the microphone. Allow it in the address bar, then try again." : "No microphone was found."); }
  const ctx = new AudioContext();
  await ctx.audioWorklet.addModule("/mic.js");
  const src = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, "mic16k"), quiet = ctx.createGain();
  quiet.gain.value = 0;  // the sound engine only runs what leads to the speakers; this leads there silently
  let last = null;
  node.port.onmessage = (e) => { if (e.data.done) { last?.(); return; } onChunk(e.data.pcm, e.data.level); };
  src.connect(node); node.connect(quiet); quiet.connect(ctx.destination);
  return {
    async stop() {  // hands over what is left, then lets the microphone go
      await new Promise((done) => { last = done; node.port.postMessage("flush"); setTimeout(done, 500); });
      src.disconnect(); node.disconnect();
      for (const t of stream.getTracks()) t.stop();
      await ctx.close().catch(() => {});
    },
  };
}

const spClock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

// ---------- Rec: say a message, it lands in the message box

let spRec = null;
async function spRecToggle() {
  const b = $("rec");
  if (!SP_MIC_OK) { spSay(SP_NO_MIC); return; }
  if (spRec) { spRecStop(); return; }
  const chunks = [], started = Date.now();
  try {
    api("/api/speech/prepare", {}).catch(() => {});  // the model gets ready while you talk
    spRec = { chunks, mic: await spMic((pcm) => { if (pcm.byteLength) chunks.push(pcm); }), timer: 0 };
  } catch (e) { spRec = null; spSay(e.message); return; }
  b.classList.add("on"); b.setAttribute("aria-pressed", "true");
  const tick = () => {
    const s = (Date.now() - started) / 1000;
    b.textContent = "Stop " + spClock(s);
    if (s >= 600) spRecStop();  // 10 minutes at most
  };
  tick();
  spRec.timer = setInterval(tick, 500);
}

async function spRecStop() {
  const b = $("rec"), r = spRec;
  if (!r) return;
  spRec = null;
  clearInterval(r.timer);
  b.classList.remove("on"); b.setAttribute("aria-pressed", "false");
  b.textContent = "Writing…"; b.disabled = true;
  try {
    await r.mic.stop();
    const { text } = await spSound("/api/speech/once", r.chunks);
    if (!text) spSay("No speech was heard.");
    else {
      const t = $("text");
      t.value = (t.value.trim() ? t.value.trimEnd() + " " : "") + text;
      t.focus(); t.setSelectionRange(t.value.length, t.value.length);
      t.dispatchEvent(new Event("input"));
    }
  } catch (e) { spSay(e.message); }
  b.textContent = "Rec"; b.disabled = false;
}

function spSay(text) {  // a short note under the message box
  const n = $("rec-note");
  n.textContent = text; n.hidden = !text;
  clearTimeout(spSay.t);
  if (text) spSay.t = setTimeout(() => { n.hidden = true; }, 8000);
}

// ---------- Transcribe: live, in the Activity panel

let spLive = null;
async function spLoadInfo() {
  try {  // quietly: before signing in this simply fails
    const r = await fetch("/api/speech");
    if (!r.ok) return;
    spInfo = await r.json();
  } catch { return; }
  const m = $("tr-model"), l = $("tr-lang");
  m.textContent = ""; l.textContent = "";
  for (const x of spInfo.models) m.append(Object.assign(el("option", `${x.label} · ${x.ready ? "ready" : x.size || "not downloaded"}`), { value: x.id, title: x.note }));
  for (const [k, n] of Object.entries(spInfo.languages)) l.append(Object.assign(el("option", n), { value: k }));
  m.value = spInfo.model; l.value = spInfo.language;
  $("tr-hint").textContent = spInfo.models.find((x) => x.id === spInfo.model)?.note || "";
}
async function spChoose() {
  try { spInfo = await api("/api/speech/settings", { model: $("tr-model").value, language: $("tr-lang").value }); $("tr-hint").textContent = spInfo.models.find((x) => x.id === spInfo.model)?.note || ""; }
  catch (e) { $("tr-state").textContent = e.message; }
}

function spShowText(d) {
  const box = $("tr-text");
  box.textContent = "";
  box.append(d.settled || "");
  if (d.tail) box.append((d.settled ? " " : ""), el("span", d.tail, "tail"));
  box.hidden = !d.settled && !d.tail;
  box.scrollTop = box.scrollHeight;
}

async function spLiveToggle() {
  if (spLive) { spLiveStop(); return; }
  if (!SP_MIC_OK) { $("tr-state").textContent = SP_NO_MIC; return; }
  const go = $("tr-go"), state = $("tr-state");
  go.disabled = true; state.textContent = "Starting…";
  let id;
  try { id = (await api("/api/speech/live", { model: $("tr-model").value, language: $("tr-lang").value })).id; }
  catch (e) { state.textContent = e.message; go.disabled = false; return; }
  const live = { id, pending: [], sending: false, level: 0, started: Date.now(), error: "" };
  try { live.mic = await spMic((pcm, level) => { if (pcm.byteLength) live.pending.push(pcm); live.level = level; }); }
  catch (e) { state.textContent = e.message; go.disabled = false; api(`/api/speech/live/${id}/stop`, {}).catch(() => {}); return; }
  spLive = live;
  $("tr-result").hidden = true;
  spShowText({});
  go.disabled = false; go.textContent = "Stop"; go.classList.add("on"); go.setAttribute("aria-pressed", "true");
  $("tr-model").disabled = $("tr-lang").disabled = true;
  live.timer = setInterval(() => spSend(live), 1000);
  live.meter = setInterval(() => {
    $("tr-level").value = live.level;
    state.textContent = live.error || (live.loading ? live.loading : `Listening ${spClock((Date.now() - live.started) / 1000)}`);
  }, 250);
  $("tr-level").hidden = false;
}

async function spSend(live) {  // one piece at a time, in order
  if (live.sending || !live.pending.length) return;
  live.sending = true;
  const piece = live.pending.splice(0);
  try {
    const d = await spSound(`/api/speech/live/${live.id}/audio`, piece);
    live.loading = d.loading; live.error = d.error;
    if (spLive === live || live.stopping) spShowText(d);
  } catch (e) { live.error = e.message; }
  live.sending = false;
}

async function spLiveStop() {
  const live = spLive, go = $("tr-go"), state = $("tr-state");
  if (!live) return;
  spLive = null; live.stopping = true;
  clearInterval(live.timer); clearInterval(live.meter);
  go.disabled = true; go.textContent = "Finishing…"; go.classList.remove("on"); go.setAttribute("aria-pressed", "false");
  $("tr-level").hidden = true;
  state.textContent = "Writing the last words…";
  let d = { text: "", error: "" };
  try {
    await live.mic.stop();
    while (live.sending) await sleep(100);
    await spSend(live);
    d = await api(`/api/speech/live/${live.id}/stop`, {});
  } catch (e) { d.error = e.message; }
  go.disabled = false; go.textContent = "Transcribe";
  $("tr-model").disabled = $("tr-lang").disabled = false;
  state.textContent = d.error || (d.text ? `${spClock(d.seconds || 0)} transcribed.` : "No speech was heard.");
  spShowText({ settled: d.text });
  spLoadInfo();
  if (d.text) { spLastText = d.text; $("tr-result").hidden = false; spReview(d.text); }
}

// ---------- after Stop: check the text and save it in My Space

let spLastText = "";
function spReview(text) {
  const dlg = $("tr-save"), body = $("tr-save-body");
  body.textContent = "";
  const now = new Date(), pad = (n) => String(n).padStart(2, "0");
  const name = `Transcript ${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}.${pad(now.getMinutes())}`;
  if (!LOCAL) {  // My Space opens only on the computer itself
    const a = el("textarea"); a.rows = 14; a.value = text; a.setAttribute("aria-label", "Transcript");
    body.append(el("p", "My Space works only on the computer that runs Local AI. Copy the text instead.", "hint"), a,
      button("Copy", async () => { await navigator.clipboard.writeText(a.value); }, "main"));
    dlg.showModal();
    return;
  }
  // My Space's own frame: it shows the text to correct and the folders to choose from. This page cannot look inside.
  const origin = `http://${location.hostname}:8081`, f = el("iframe", undefined, "space");
  f.title = "Save in My Space"; f.src = origin + "/embed";
  const on = (ev) => {
    if (ev.origin !== origin || ev.source !== f.contentWindow) return;
    const h = Number(ev.data?.height);
    if (h > 0) f.style.height = Math.min(Math.max(h, 120), 2000) + "px";
    if (ev.data?.saved === true) { $("tr-state").textContent = "Saved in My Space."; setTimeout(() => dlg.close(), 1200); }
    if (ev.data?.saved === false) dlg.close();
  };
  window.addEventListener("message", on);
  dlg.addEventListener("close", () => { window.removeEventListener("message", on); body.textContent = ""; }, { once: true });
  f.onload = () => f.contentWindow.postMessage({ saveText: text, name }, origin);
  body.append(f);
  dlg.showModal();
}

// ---------- wiring

$("rec").onclick = spRecToggle;
$("rec").title = SP_MIC_OK ? "Say your message; it is written into the box" : SP_NO_MIC;
$("tr-go").onclick = spLiveToggle;
$("tr-model").onchange = spChoose;
$("tr-lang").onchange = spChoose;
$("tr-again").onclick = () => spReview(spLastText);
$("tr-copy").onclick = async () => { await navigator.clipboard.writeText(spLastText); $("tr-state").textContent = "Copied."; };
$("tr-save-close").onclick = () => $("tr-save").close();
window.addEventListener("beforeunload", (ev) => { if (spLive || spRec) ev.preventDefault(); });
spLoadInfo();
