"use strict";
// ---------- Engineering in the chat page's frame: one exchange per frame. The chat page sends {cmd, key} or {show, key};
// what Engineering answers stays here. Changes wait for Run, which only a click in this frame can give.
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const CHAT = ["http://localhost:8080", "http://127.0.0.1:8080"];
let token = "", chat = "", waiting = null, key = "", asked = "", busy = false;
const lines = [];  // what this exchange showed, kept so a saved chat shows it again
try { token = sessionStorage.getItem("eng") || ""; } catch { /* stays empty */ }

async function call(path, o = {}) {
  let r;
  try { r = await fetch(path, { ...o, headers: { ...(o.headers || {}), Authorization: "Bearer " + token } }); }
  catch { throw new Error("Engineering is not answering."); }
  if (r.ok) return r;
  const d = await r.json().catch(() => ({}));
  if (r.status === 401) { locked(); throw new Error("locked"); }
  throw new Error(typeof d.detail === "string" ? d.detail : Array.isArray(d.detail) ? "That is too long or not allowed." : "That was not accepted.");
}
const get = async (path, q) => (await call(path + (q ? "?" + new URLSearchParams(q) : ""))).json();
const post = async (path, body) => (await call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();

function tell(state) { if (chat) window.parent.postMessage({ eng: state, height: Math.ceil(document.documentElement.scrollHeight) }, chat); }
// what the chat page may know: one of these words, never what is asked or answered
let state = "";
function say(s) { if (s !== state) { state = s; tell(s); } }
new ResizeObserver(() => tell("size")).observe(document.body);

// ---------- a small, safe text view: only text nodes, never HTML from the files or the model
function inline(text, into) {
  let last = 0;
  for (const m of text.matchAll(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
    into.append(text.slice(last, m.index));
    into.append(m[0].startsWith("**") ? el("strong", m[0].slice(2, -2)) : el("code", m[0].slice(1, -1)));
    last = m.index + m[0].length;
  }
  into.append(text.slice(last));
}
function render(text, into) {
  const rows = String(text).replace(/\r/g, "").split("\n");
  let list = null;
  for (let i = 0; i < rows.length; i++) {
    const line = rows[i];
    if (/^```/.test(line)) {
      const code = [];
      for (i++; i < rows.length && !/^```/.test(rows[i]); i++) code.push(rows[i]);
      into.append(el("pre", code.join("\n"))); list = null; continue;
    }
    const m = line.match(/^\s*[-*]\s+(.*)$/);
    if (m) { if (!list) { list = el("ul"); into.append(list); } const li = el("li"); inline(m[1], li); list.append(li); continue; }
    list = null;
    const h = line.match(/^#{1,4}\s+(.*)$/);
    if (h) { into.append(el("strong", h[1], "head")); continue; }
    if (line.trim()) { const p = el("p"); inline(line, p); into.append(p); }
  }
}

// ---------- what this exchange shows
const LOOK = { reply: "reply", text: "", error: "error", what: "what", note: "hint", project: "proj" };
function add(kind, text, keep = true) {
  const d = el("div", undefined, "line " + (LOOK[kind] ?? ""));
  if (kind === "project") d.textContent = text ? "Project: " + text : "No project open";
  else if (kind === "error" || kind === "note" || kind === "what") d.textContent = text;
  else render(text, d);
  $("out").append(d);
  if (keep) lines.push({ kind, text });
  tell("size");
  return d;
}
async function keep() {
  if (!key || !token) return;
  await post("/api/cmd/log", { key, entry: { q: asked, lines } }).catch(() => {});
}
let shownProject;
function project(p) {
  if (p === undefined || p === shownProject) return;
  shownProject = p;
  add("project", p || "");
}

async function handle(r) {
  project(r.project);
  if (r.reply && !r.text) add("reply", r.reply);
  if (r.text) add("text", r.text);
  let ok = true;
  if (r.propose) ok = await propose(r);
  if (r.job) ok = await follow(r.job, r.action);
  if (!r.next) return ok;
  if (!ok) { add("note", "Stopped here. Not done: " + (r.later || []).join(", ") + "."); return false; }
  say("working");
  try { return await handle(await post("/api/cmd/next", { id: r.next })); }
  catch (e) { if (e.message !== "locked") add("error", e.message); return false; }
}
// a change: it runs only when Run is clicked here. True when it went well.
function propose(r) {
  return new Promise((done) => {
    const box = el("div", undefined, "line propose"), mark = { kind: "note", text: "Not run: " + r.what };  // a saved chat shows this
    box.append(el("p", r.what, "what"));
    lines.push(mark);
    const run = btn("Run", async () => {
      run.disabled = no.disabled = true;
      box.remove(); mark.kind = "what"; mark.text = "Ran: " + r.what; add("what", mark.text, false);
      say("working");
      try { done(await handle(await post("/api/cmd/run", { id: r.propose }))); }
      catch (e) { add("error", e.message === "locked" ? "Engineering was locked, so this did not run. Unlock it, then ask again." : e.message); done(false); }
    }, "main");
    const no = btn("Cancel", () => {
      box.remove(); mark.text = "Not done: " + r.what; add("note", mark.text, false); keep(); done(false);
    });
    if (r.later?.length) box.append(el("p", "After that: " + r.later.join(", ") + ".", "hint"));
    box.append(el("div", undefined, "tools"));
    box.lastChild.append(run, no);
    $("out").append(box); tell("size"); say("ask");
    keep();
  });
}
// work that goes on: its steps, then what came out
async function follow(job, action) {
  const row = el("div", undefined, "job"), step = el("span", "Starting…"), live = el("div", undefined, "line");
  const stop = btn("Stop", () => { stop.disabled = true; post("/api/job/stop", { id: job }).catch(() => {}); });
  row.append(el("span", undefined, "spin"), step, stop);
  $("out").append(row, live); tell("size");
  const from = Date.now();
  for (;;) {
    let j;
    try { j = await get("/api/job", { id: job }); } catch (e) { row.remove(); if (e.message !== "locked") add("error", e.message); return false; }
    const took = Math.round((Date.now() - from) / 1000);
    step.textContent = (j.step || "") + (took >= 3 ? ` (${took} s)` : "");
    say(j.state === "waiting" ? "waiting" : "working");
    if (j.partial) { live.textContent = ""; render(j.partial, live); }
    if (j.state === "done" || j.state === "failed") break;
    await new Promise((ok) => setTimeout(ok, 700));
  }
  row.remove(); live.remove();
  let d;
  try { d = await post("/api/cmd/done", { job, action }); } catch (e) { if (e.message !== "locked") add("error", e.message); return false; }
  if (action === "command" && !d.failed) return handle(d);
  add(d.failed ? "error" : "text", d.text || "Done.");
  return !d.failed;
}

async function go(w) {
  busy = true;
  $("locked").hidden = true;
  if (w.show) {
    const { entry } = await get("/api/cmd/log", { key: w.show }).catch(() => ({ entry: null }));
    if (!entry) add("note", "This answer was not kept by Engineering.", false);
    else for (const x of entry.lines || []) add(x.kind, x.text, false);
    busy = false; tell("done"); return;
  }
  asked = w.cmd;
  say("working");
  try { await handle(await post("/api/cmd", { text: w.cmd })); }
  catch (e) {
    if (e.message === "locked") { waiting = w; busy = false; return; }  // an old key: it goes on after Unlock
    add("error", e.message);
  }
  await keep();
  busy = false;
  if (token) say(lines.at(-1)?.kind === "error" ? "failed" : "done");
}
function locked() {
  token = "";
  try { sessionStorage.removeItem("eng"); } catch { /* gone anyway */ }
  $("locked").hidden = false; say("locked");
}
$("unlock").onclick = () => window.open("/?unlock");
window.addEventListener("message", (ev) => {
  // the key from a tab that was opened only to unlock this frame
  if (ev.origin === location.origin && typeof ev.data?.engToken === "string") {
    token = ev.data.engToken;
    try { sessionStorage.setItem("eng", token); } catch { /* until the frame closes */ }
    $("locked").hidden = true;
    if (waiting && !busy) { const w = waiting; waiting = null; go(w); }
    return;
  }
  if (ev.source !== window.parent || !CHAT.includes(ev.origin)) return;
  chat = ev.origin;
  const m = ev.data || {};
  if (busy || waiting || !/^[0-9a-f]{32}$/.test(m.key || "")) return;
  key = m.key;
  if (m.show === true) waiting = { show: key };
  else if (typeof m.cmd === "string" && m.cmd.trim()) waiting = { cmd: m.cmd.slice(0, 4000) };
  else return;
  if (!token) { locked(); return; }
  const w = waiting; waiting = null; go(w);
});
