"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const TABS = { ask: "Ask", all: "All", inbox: "Inbox", personal: "Personal", business: "Business", invoices: "Invoices", trash: "Trash", incognito: "Incognito", settings: "Settings" };
const EMBED = location.pathname === "/embed", PAGES = ["ask", "invoices", "settings", "incognito"];
const START = { all: "", inbox: "inbox", personal: "", business: "" };
const SHOW = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif" };
const WAIT = {
  waiting: "The text inside is being read. Look again in a minute.", empty: "No text was found inside. It may be a scan or a photo.",
  failed: "The text inside could not be read.", denied: "This program may not open the file. Run the installer again to fix it.",
  name: "Only the name of this file can be searched.",
};
let token = "", tab = "all", dir = "", turn = 0, labels = {};
try { token = sessionStorage.getItem("space") || ""; } catch { /* stays empty */ }

const size = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
const when = (t) => new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const parent = (p) => p.split("/").slice(0, -1).join("/");
const base = (p) => p.split("/").at(-1);
const say = (t, bad) => { $("msg").textContent = t; $("msg").className = bad ? "error" : ""; };

async function call(path, o = {}) {
  let r;
  try { r = await fetch(path, { ...o, headers: { ...(o.headers || {}), Authorization: "Bearer " + token } }); }
  catch { throw new Error("My Space is not answering."); }
  if (r.ok) return r;
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") signedOut();
  throw new Error(typeof d.detail === "string" ? d.detail : "That was not accepted.");
}
const get = async (path, q) => (await call(path + (q ? "?" + new URLSearchParams(q) : ""))).json();
const post = async (path, body) => (await call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
const act = (fn) => async (...a) => { try { await fn(...a); } catch (e) { say(e.message, true); } };

function setToken(t) {
  token = t;
  try { if (t) sessionStorage.setItem("space", t); else sessionStorage.removeItem("space"); } catch { /* works until the tab closes */ }
}
function signedOut() {
  setToken("");
  for (const d of ["view", "ask", "form"]) if ($(d).open) $(d).close();
  $("list").textContent = ""; $("view-body").textContent = ""; $("q").value = "";
  clearAsk();
  clearBusiness();
  if (EMBED) { $("space").hidden = true; $("locked").hidden = false; tell("locked"); return; }
  $("space").hidden = $("nav").hidden = true; $("login").hidden = false; $("pw").focus();
}
$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("login-error").textContent = "";
  try {
    const r = await post("/api/login", { password: $("pw").value });
    $("pw").value = "";
    setToken(r.token); handBack(); opened();
  } catch (e) { $("login-error").textContent = e.message; }
});
$("lock").onclick = async () => { await post("/api/logout", {}).catch(() => {}); signedOut(); };
$("to-chat").onclick = () => { location.href = "http://localhost:8080/"; };

function opened() {
  $("login").hidden = $("locked").hidden = true; $("space").hidden = false; $("nav").hidden = EMBED;
  if (EMBED && saving) { showSave(); return; }
  if (EMBED) { tab = "ask"; $("qa").hidden = false; $("box").hidden = true; tell("open"); askWaiting(); return; }
  go("all");
  if (location.hash.length > 1) {  // a source opened from the chat page
    const p = decodeURIComponent(location.hash.slice(1));
    window.history.replaceState(null, "", "/");
    view(p);
  }
}

// small question window; answers with text, or null for cancel
function question({ title, text = "", label = "", value = "", ok, options, danger }) {
  $("ask-title").textContent = title; $("ask-text").textContent = text;
  $("ask-label").textContent = label; $("ask-label").hidden = !label;
  $("ask-input").hidden = !label || !!options; $("ask-input").required = !!label && !options; $("ask-input").value = value;
  $("ask-select").hidden = !options; $("ask-select").textContent = "";
  for (const o of options || []) { const x = el("option", o.label); x.value = o.value; $("ask-select").append(x); }
  if (options) $("ask-select").value = value;
  $("ask-ok").textContent = ok; $("ask-ok").className = danger ? "danger" : "main";
  $("ask").showModal();
  if (label && !options) {
    $("ask-input").focus();
    const dot = value.lastIndexOf(".");
    $("ask-input").setSelectionRange(0, dot > 0 ? dot : value.length);
  }
  return new Promise((done) => {
    let answer = null;
    $("ask-form").onsubmit = (ev) => { ev.preventDefault(); answer = options ? $("ask-select").value : label ? $("ask-input").value.trim() : "yes"; $("ask").close(); };
    $("ask-no").onclick = () => $("ask").close();
    $("ask").onclose = () => done(answer);
  });
}

for (const [k, name] of Object.entries(TABS)) {
  const b = btn(name, () => { if (k === "trash" || PAGES.includes(k) || !$("q").value.trim()) $("q").value = ""; go(k); });
  b.dataset.tab = k;
  if (k !== "settings") $("tabs").append(b);  // it has its own button at the top
}
function go(k) { tab = k; dir = START[k] || ""; say(""); return load(); }

function icon(x) {
  if (x.folder) return "📁";
  const k = x.name.split(".").at(-1).toLowerCase();
  if (SHOW[k]) return "🖼️";
  if (k === "pdf") return "📕";
  if (["xlsx", "ods", "csv"].includes(k)) return "📊";
  if (["mp3", "wav", "m4a", "ogg"].includes(k)) return "🎵";
  if (["mp4", "mov", "mkv", "webm"].includes(k)) return "🎬";
  if (["zip", "7z", "gz", "tar"].includes(k)) return "🗜️";
  return "📄";
}

function crumbs() {
  const c = $("crumbs");
  c.textContent = "";
  if (tab === "trash") { c.append("Trash"); return; }
  if ($("q").value.trim()) { c.append(tab === "all" ? "Search results" : "Search results in " + TABS[tab]); return; }
  const top = START[tab], rest = dir === top ? [] : (top ? dir.slice(top.length + 1) : dir).split("/");
  if (!rest.length) { c.append(TABS[tab]); return; }
  c.append(btn(TABS[tab], () => { dir = top; load(); }));
  rest.forEach((n, i) => {
    const p = [...(top ? [top] : []), ...rest.slice(0, i + 1)].join("/"), name = labels[p] || n;
    c.append("›");
    c.append(i === rest.length - 1 ? el("span", name) : btn(name, () => { dir = p; load(); }));
  });
}

const load = act(async () => {
  const no = ++turn, q = $("q").value.trim();
  if (PAGES.includes(tab) && q) tab = "all";
  for (const b of $("tabs").children) b.setAttribute("aria-pressed", b.dataset.tab === tab);
  for (const [id, t] of [["qa", "ask"], ["settings", "settings"], ["invoices", "invoices"], ["incognito", "incognito"]]) $(id).hidden = tab !== t;
  $("box").hidden = PAGES.includes(tab);
  if (tab === "ask") { await loadScopes(); await loadModels(); return; }
  if (tab === "settings") { await showSettings(); return; }
  if (tab === "invoices") { await showInvoices(); return; }
  if (tab === "incognito") { await showIncognito(); return; }
  crumbs();
  // the first screen of some tabs is a set of folders, so there is no one place to save to
  const place = tab !== "trash" && !q && (dir || tab === "all");
  const work = !q && (tab === "business" && !dir || /^portfolio(\/|$)|^business\/[^/]+\/Portfolio(\/|$)/.test(dir));
  $("tools").hidden = !place && !work;
  for (const id of ["up", "note", "dir"]) $(id).hidden = !place;
  $("pf-add").hidden = !work;
  let rows;
  if (tab === "trash") rows = await get("/api/trash");
  else if (q) rows = await get("/api/search", { q, space: tab === "all" ? "" : tab });
  else rows = await get("/api/list", dir ? { path: dir } : { space: tab });
  if (no !== turn) return;  // something newer was asked for
  const list = $("list");
  list.textContent = "";
  if (!rows.length) list.append(el("p", tab === "trash" ? "The trash is empty." : q ? (tab === "all" ? "Nothing found." : `Nothing found in ${TABS[tab]}. Click All to search everywhere.`) + " Text in new files can take a minute to appear." : "Nothing here yet. Drop files here or click Upload.", "hint"));
  for (const x of rows) list.append(tab === "trash" ? trashRow(x) : row(x, !!q));
});

function row(x, found) {
  if (x.label) labels[x.path] = x.label;
  const d = el("div", undefined, "item"), open = btn("", () => (x.folder ? enter(x.path) : view(x.path)), "open"), t = el("span");
  t.append(x.label || x.name);
  if (found) {
    const s = el("small");
    for (const [i, part] of (x.snippet || "").split(/[\u0002\u0003]/).entries()) s.append(i % 2 ? el("mark", part) : part);
    t.append(el("small", x.path), s);
  } else if (!x.folder) t.append(el("small", `${size(x.size)}, ${when(x.time)}`));
  open.append(el("span", icon(x), "icon"), t);
  d.append(open);
  if (!x.fixed) {
    const a = el("div", undefined, "acts");
    a.append(btn("Rename", act(() => rename(x))), btn("Move", act(() => moveTo(x))), btn("Trash", act(() => toTrash(x))));
    d.append(a);
  }
  return d;
}
function enter(p) { dir = p; say(""); load(); }

async function rename(x) {
  const n = await question({ title: "Rename", label: "New name", value: x.name, ok: "Rename" });
  if (!n || n === x.name) return;
  await post("/api/move", { path: x.path, dir: parent(x.path), name: n });
  say("Renamed."); load();
}
async function moveTo(x) {
  const all = (await get("/api/folders")).filter((f) => f !== x.path && !f.startsWith(x.path + "/"));
  const to = await question({
    title: "Move " + x.name, label: "To folder", ok: "Move", value: parent(x.path),
    options: [{ value: "", label: "Top level" }, ...all.map((f) => ({ value: f, label: f.split("/").join(" › ") }))],
  });
  if (to === null || to === parent(x.path)) return;
  await post("/api/move", { path: x.path, dir: to });
  say("Moved."); load();
}
async function toTrash(x) {
  const { id } = await post("/api/trash", { path: x.path });
  say(`${x.name} is in the trash. `);
  $("msg").append(btn("Undo", act(async () => { await post("/api/restore", { id }); say("Put back."); load(); })));
  load();
}
function trashRow(x) {
  const d = el("div", undefined, "item"), t = el("div", base(x.path), "open"), a = el("div", undefined, "acts");
  t.append(el("small", `From ${parent(x.path) || "top level"}, ${when(x.time)}`));
  a.append(btn("Put back", act(async () => { const r = await post("/api/restore", { id: x.id }); say("Put back: " + r.path); load(); })));
  a.append(btn("Delete forever", act(async () => {
    const yes = await question({ title: "Delete forever?", text: `${base(x.path)} and its earlier versions will be gone. This cannot be undone.`, ok: "Delete forever", danger: true });
    if (!yes) return;
    await post("/api/purge", { id: x.id }); say("Deleted."); load();
  }), "danger"));
  d.append(t, a);
  return d;
}

// adding
$("up").onclick = () => $("pick").click();
$("pick").onchange = () => { upload([...$("pick").files]); $("pick").value = ""; };
async function upload(list) {
  const to = dir, bad = [];
  let n = 0;
  for (const f of list) {
    say(`Uploading ${n + 1} of ${list.length}: ${f.name}`);
    try { await call("/api/upload?" + new URLSearchParams({ dir: to, name: f.name }), { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); n++; }
    catch (e) { bad.push(`${f.name}: ${e.message}`); if (!token) return; }
  }
  say(`Uploaded ${n}. ` + bad.join(" "), bad.length > 0);
  if (dir === to) load();
}
const canDrop = () => !$("space").hidden && !$("box").hidden && !$("tools").hidden && !$("up").hidden;
for (const t of ["dragover", "dragleave", "drop"]) {
  document.addEventListener(t, (ev) => {
    ev.preventDefault();
    $("box").classList.toggle("drop", t === "dragover" && canDrop());
    if (t !== "drop") return;
    if (!canDrop()) { if (!$("space").hidden) say("Open a folder first, then drop files there.", true); return; }
    const items = [...ev.dataTransfer.items].filter((i) => i.kind === "file");
    if (items.some((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()?.isDirectory)) { say("Drop files, not folders.", true); return; }
    upload([...ev.dataTransfer.files]);
  });
}
$("note").onclick = act(async () => {
  const n = await question({ title: "New note", label: "Name", ok: "Create" });
  if (!n) return;
  const r = await post("/api/note", { dir, name: n });
  load(); view(r.path);
});
$("dir").onclick = act(async () => {
  const n = await question({ title: "New folder", label: "Name", ok: "Create" });
  if (!n) return;
  await post("/api/folder", { dir, name: n });
  say("Folder created."); load();
});

// looking at one file
let dirty = false, pics = [];
const vsay = (t, bad) => { $("view-msg").textContent = t; $("view-msg").className = bad ? "error" : ""; };
const vact = (fn) => async () => { try { await fn(); } catch (e) { vsay(e.message, true); } };
const blob = async (path, type) => new Blob([await (await call("/api/raw?" + new URLSearchParams({ path }))).arrayBuffer()], { type });
function keepUrl(b) { const u = URL.createObjectURL(b); pics.push(u); return u; }

const view = act(async (path) => {
  const f = await get("/api/file", { path });
  const body = $("view-body"), tools = $("view-tools");
  dirty = false; vsay("");
  $("view-title").textContent = f.name;
  $("view-info").textContent = `${path}. ${size(f.size)}, ${when(f.time)}`;
  body.textContent = ""; tools.textContent = "";
  if (f.edit) {
    const t = el("textarea");
    t.value = f.text; t.setAttribute("aria-label", "Text of " + f.name);
    t.oninput = () => { dirty = true; vsay("Not saved yet."); };
    body.append(t);
    tools.append(btn("Save", vact(async () => {
      f.hash = (await post("/api/save", { path, text: t.value, hash: f.hash })).hash;
      dirty = false; vsay("Saved.");
    }), "main"));
    tools.append(btn("Earlier versions", vact(async () => {
      const list = await get("/api/versions", { path });
      const old = list.slice(1);
      if (!old.length) { vsay("There are no earlier versions yet."); return; }
      const id = await question({ title: "Earlier versions", text: "The text opens for you to check. Nothing changes until you click Save.", label: "Version", ok: "Open", value: String(old[0].id), options: old.map((v) => ({ value: String(v.id), label: `${when(v.time)}, ${size(v.size)}` })) });
      if (!id) return;
      t.value = (await get("/api/version", { path, id })).text;
      dirty = true; vsay("Earlier version opened. Click Save to keep it.");
    })));
  } else if (SHOW[f.kind] && f.size < 50e6) {
    const im = el("img");
    im.alt = f.name; im.src = keepUrl(await blob(path, SHOW[f.kind]));
    body.append(im);
  } else if (f.text.trim()) {
    body.append(el("div", f.text, "plain"));
  } else body.append(el("p", WAIT[f.state] || "The file is empty.", "hint"));
  if (f.kind === "pdf" && f.size < 100e6) {
    tools.append(btn("Open PDF", vact(async () => {
      // opened first, so the browser does not block the new tab
      const w = window.open("", "_blank");
      const u = keepUrl(await blob(path, "application/pdf"));
      if (w) w.location = u; else vsay("The browser blocked the new tab.", true);
    })));
  }
  tools.append(btn("Download", vact(async () => {
    const a = el("a");
    a.href = keepUrl(await blob(path, "application/octet-stream")); a.download = f.name; a.click();
  })));
  if (!$("view").open) $("view").showModal();
});
async function closeView() {
  if (dirty && !(await question({ title: "Close without saving?", text: "Your changes to this file will be lost.", ok: "Close", danger: true }))) return;
  dirty = false;
  $("view").close();
}
$("view-close").onclick = closeView;
$("view").addEventListener("cancel", (ev) => { if (dirty) { ev.preventDefault(); closeView(); } });
$("view").onclose = () => { $("view-body").textContent = ""; for (const u of pics.splice(0)) setTimeout(() => URL.revokeObjectURL(u), 60000); load(); };
window.addEventListener("beforeunload", (ev) => { if (dirty) ev.preventDefault(); });

// asking the AI
const SCOPES = { personal: "Personal", business: "Business", both: "Both" };
let scope = "both", turns = [], asking = null;
let frameKey = "", keepIt = false, answer = null;  // only in the chat page's frame
let askDraft = "";  // a change Ask is preparing: a client, an invoice or a portfolio entry (see actions.py)
async function keepAnswer() {
  if (EMBED && keepIt && frameKey && answer) await post("/api/kept", { key: frameKey, ...answer }).catch(() => step("This answer could not be saved.", true));
}
async function showKept(key) {
  try {
    const d = await get("/api/kept/" + key), card = el("div", undefined, "turn"), body = el("div");
    write(body, d.text, d.sources); card.append(el("strong", d.q), body, sourceList(d)); $("qa-list").replaceChildren(card);
    window.spaceTurns = { scope: d.scope, list: [{ q: d.q, a: d.text.slice(0, 5000) }] };
  } catch (e) { step(e.message, true); }
}
function showScopes(all) {
  $("qa-scope").textContent = "";
  if (!(scope in all)) { scope = "both"; turns = []; }
  for (const [k, name] of Object.entries(all)) {
    const b = btn(name, () => { if (!asking) { scope = k; marks(); clearAsk(); } });
    b.dataset.scope = k;
    $("qa-scope").append(b);
  }
  marks();
}
async function loadScopes() {
  const { companies } = await get("/api/companies");
  showScopes({ ...SCOPES, ...Object.fromEntries(companies.map((c) => ["company:" + c.id, c.name])) });
}
function marks() { for (const b of $("qa-scope").children) b.setAttribute("aria-pressed", b.dataset.scope === scope); }
showScopes(SCOPES);
function clearAsk() {
  asking?.abort(); asking = null; turns = []; askDraft = "";
  $("qa-list").textContent = ""; $("qa-step").textContent = ""; $("qa-q").value = "";
}
const step = (t, bad) => { $("qa-step").textContent = t; $("qa-step").className = bad ? "error" : ""; };
async function loadModels() {
  try {
    const r = await get("/api/models"), s = $("qa-model");
    s.textContent = "";
    for (const n of r.models) { const o = el("option", n); o.value = n; s.append(o); }
    s.value = r.chosen;
    if (!r.models.length) step("No AI model is downloaded yet. Open Chat, then Options.", true);
  } catch (e) { step(e.message, true); }
}
$("qa-model").onchange = async () => {
  try { await post("/api/model", { name: $("qa-model").value }); step("Saved."); } catch (e) { step(e.message, true); }
};
$("qa-new").onclick = () => { clearAsk(); $("qa-q").focus(); };
$("qa-stop").onclick = () => asking?.abort();
$("qa-q").onkeydown = (ev) => { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); $("qa-form").requestSubmit(); } };

// only plain text and our own source buttons; nothing the model writes can become a link
function write(box, text, sources) {
  box.textContent = "";
  let list = null;
  const line = (to, t) => {
    for (const part of t.split(/(\*\*[^*]+\*\*|\[\d[\d,\s]*\])/)) {
      if (/^\*\*[^*]+\*\*$/.test(part)) { to.append(el("b", part.slice(2, -2))); continue; }
      if (!/^\[\d[\d,\s]*\]$/.test(part)) { to.append(part); continue; }
      for (const n of part.match(/\d+/g)) {
        const s = sources?.find((x) => x.n === Number(n));
        if (!sources) to.append(`[${n}]`);
        else if (s) { const b = btn(n, () => openSource(s.path), "cite"); b.title = s.path; b.setAttribute("aria-label", "Open source " + n + ", " + s.path); to.append(b); }
      }
    }
  };
  for (const t of text.split("\n")) {
    const li = t.match(/^\s*(?:[-*]|\d+\.)\s+(.*)/);
    if (li) { if (!list) { list = el("ul"); box.append(list); } const i = el("li"); line(i, li[1]); list.append(i); continue; }
    list = null;
    if (t.trim()) { const p = el("p"); line(p, t.replace(/^#+\s*/, "")); box.append(p); }
  }
}
function sourceList(d) {
  const box = el("div", undefined, "sources");
  const used = d.sources.filter((s) => s.used);
  if (d.cut) box.append(el("p", "The answer was too long and stops early.", "error"));
  if (d.sources.length && !used.length) box.append(el("p", "The answer names no source, so check it yourself. These are the files it was given:", "error"));
  const seen = new Map();
  for (const s of used.length ? used : d.sources) { if (!seen.has(s.path)) seen.set(s.path, []); seen.get(s.path).push(s); }
  if (seen.size) box.append(el("strong", "Sources"));
  for (const [path, all] of seen) {
    const b = btn("", () => openSource(path), "source");
    b.append(`${all.map((s) => `[${s.n}]`).join(" ")} ${path}${all[0].old ? " (old)" : ""}`, el("small", `Changed ${when(all[0].time)}. “${all[0].text.replace(/\s+/g, " ").slice(0, 160)}…”`));
    box.append(b);
  }
  if (d.unread) box.append(el("p", `${d.unread} of the chosen files have no text that can be read, such as photos, scans or very new files. They were not used.`, "hint"));
  return box;
}
$("qa-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("qa-q").value.trim();
  if (!q || asking) return;
  const me = asking = new AbortController();
  const card = el("div", undefined, "turn"), body = el("div");
  card.append(el("strong", q), body);
  $("qa-list").prepend(card);
  $("qa-go").disabled = true; $("qa-stop").hidden = false; $("qa-q").value = "";
  let text = "", end = null;
  try {
    const r = await call("/api/ask", { method: "POST", signal: me.signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q, scope, before: turns.slice(-2), draft: askDraft, embed: EMBED }) });
    const reader = r.body.getReader(), dec = new TextDecoder();
    let left = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      left += dec.decode(value, { stream: true });
      const rows = left.split("\n"); left = rows.pop();
      for (const row of rows) {
        const d = JSON.parse(row);
        if (d.error) throw new Error(d.error);
        if (d.step) step(d.step + "…");
        if (d.text) { text += d.text; write(body, text); }
        if (d.done) end = d;
      }
    }
    if (!end) throw new Error("The answer stopped early. Try again.");
    write(body, text, end.sources); card.append(sourceList(end));
    askDraft = end.state === "asking" || end.state === "ready" ? end.draft : "";
    if (end.card) card.append(actionCard(end.card, end.draft));
    if (end.saved) card.append(btn("Open it", () => openSource(end.saved)));
    turns.push({ q, a: text.slice(0, 5000) });
    if (EMBED) { window.spaceTurns = { scope, list: turns.slice(-1), draft: askDraft }; answer = { q, scope, text, sources: end.sources, cut: end.cut, unread: end.unread }; keepAnswer(); tell("size"); }
    step("");
  } catch (e) {
    if (me.signal.aborted) { if (asking === me) { body.append(el("p", "Stopped.", "hint")); step(""); } }
    else { step(e.message, true); if (!text) { card.remove(); $("qa-q").value = q; } else body.append(el("p", "This answer is not complete.", "error")); }
  } finally {
    if (asking === me || !asking) { asking = null; $("qa-go").disabled = false; $("qa-stop").hidden = true; }
  }
});

let typing;
$("q").oninput = () => { clearTimeout(typing); if (tab === "trash" || PAGES.includes(tab)) { tab = "all"; dir = ""; } typing = setTimeout(load, 250); };
$("find").addEventListener("submit", (ev) => { ev.preventDefault(); load(); });

// the card for a change Ask prepared. Only a click here saves: the chat page cannot click inside this frame.
function actionCard(c, id) {
  const box = el("div", undefined, "action"), dl = el("dl"), tools = el("div", undefined, "tools"), msg = el("p", "", "hint");
  msg.setAttribute("role", "status");
  for (const [k, v] of c.rows) dl.append(el("dt", k), el("dd", v));
  box.append(el("strong", c.title), dl);
  if (c.note?.trim()) box.append(el("p", c.note.trim(), "hint"));
  const finish = (t, bad) => {
    msg.textContent = t; msg.className = bad ? "error" : "hint";
    if (bad) return;
    tools.replaceChildren();
    if (askDraft === id) askDraft = "";
    if (EMBED && window.spaceTurns) window.spaceTurns.draft = askDraft;
    if (EMBED && answer) { answer.text += "\n\n" + t; keepAnswer(); }
    tell("size");
  };
  const go = btn(c.ok, async () => {
    go.disabled = true;
    try {
      const r = await post(`/api/action/${id}/do`, {});
      finish(r.text);
      if (r.path) tools.append(btn("Open it", () => openSource(r.path)));
      if (!EMBED) load();
    } catch (e) { go.disabled = false; finish(e.message, true); }
  }, "main");
  tools.append(go);
  if (c.preview) tools.append(btn("Preview", async () => {
    const w = window.open("", "_blank");
    try {
      const r = await call(`/api/action/${id}/preview`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const u = keepUrl(new Blob([await r.arrayBuffer()], { type: "application/pdf" }));
      if (w) w.location = u; else throw new Error("The browser blocked the new tab. Allow pop-ups for this page.");
    } catch (e) { w?.close(); finish(e.message, true); }
  }));
  tools.append(btn("Cancel", async () => {
    await post(`/api/action/${id}/cancel`, {}).catch(() => {});
    finish("Cancelled. Nothing was saved.");
  }));
  box.append(tools, msg);
  return box;
}

// inside the chat page: Ask, and the cards above. The chat page gets no text, only a size and whether Ask waits for an answer.
function openSource(path) { if (EMBED) window.open("/#" + encodeURIComponent(path)); else view(path); }
const CHAT = ["http://localhost:8080", "http://127.0.0.1:8080"];
let chat = "", waiting = null, saving = null;
function tell(state) { if (EMBED && chat) window.parent.postMessage({ space: state, height: document.documentElement.scrollHeight, waiting: !!askDraft }, chat); }
function askWaiting() {
  if (!waiting || !token) return;
  const w = waiting;
  waiting = null;
  if (w.show) { showKept(w.show); return; }
  scope = w.scope;
  turns = [];
  // earlier answers in this chat sit in other My Space frames, which only My Space can read. The newest one says if a change waits.
  for (let i = 0; i < window.parent.frames.length; i++) {
    try {
      const f = window.parent.frames[i];
      if (f === window || !f.spaceTurns) continue;
      askDraft = typeof f.spaceTurns.draft === "string" ? f.spaceTurns.draft : "";
      if (f.spaceTurns.scope === scope) turns.push(...f.spaceTurns.list);
    } catch { /* another site's frame */ }
  }
  turns = turns.slice(-2);
  $("qa-q").value = w.question;
  $("qa-form").requestSubmit();
}
if (EMBED) {
  document.body.classList.add("embed");
  window.addEventListener("message", (ev) => {
    if (ev.origin === location.origin && typeof ev.data?.spaceToken === "string") { setToken(ev.data.spaceToken); opened(); return; }
    if (ev.source !== window.parent || !CHAT.includes(ev.origin)) return;
    chat = ev.origin;
    const m = ev.data || {}, isKey = (k) => typeof k === "string" && /^[0-9a-f]{32}$/.test(k);
    if (m.keep === true) { keepIt = true; keepAnswer(); return; }
    if (Array.isArray(m.forget)) {
      const keys = m.forget.filter(isKey).slice(0, 1000);
      if (token && keys.length) post("/api/kept/forget", { keys }).then(() => window.parent.postMessage({ forgot: keys }, chat), () => {});
      return;
    }
    if (typeof m.saveText === "string") {  // a transcript from the chat page, to check and save here
      saving = { text: m.saveText.slice(0, 500000), name: typeof m.name === "string" ? m.name.slice(0, 100) : "Transcript" };
      if (token) showSave(); else tell("locked");
      return;
    }
    if (asking) return;
    if (isKey(m.show)) waiting = { show: m.show };
    else if (typeof m.question === "string") {
      if (isKey(m.key)) frameKey = m.key;
      keepIt = keepIt || m.save === true;
      waiting = { question: m.question.slice(0, 1000), scope: m.scope in SCOPES ? m.scope : "both" };
    } else { tell("ready"); return; }
    if (token) { tell("open"); askWaiting(); } else tell("locked");
  });
  new ResizeObserver(() => tell("size")).observe(document.body);
  $("unlock").onclick = () => window.open("/?unlock");
}
const toChat = (m) => { if (EMBED && chat) window.parent.postMessage(m, chat); };
// the chat page's Transcribe: check the text, choose a folder, save it as a note. The chat page never sees the result.
async function showSave() {
  const box = $("save-panel"), s = saving;
  $("qa").hidden = $("box").hidden = true; box.hidden = false; box.textContent = "";
  let dirs = [];
  try { dirs = await get("/api/folders"); } catch (e) { box.append(el("p", e.message, "error")); tell("size"); return; }
  const f = el("form"), name = el("input"), dir = el("select"), text = el("textarea"), msg = el("p");
  msg.setAttribute("role", "status");
  name.id = "save-name"; name.maxLength = 100; name.value = s.name; name.required = true; name.autocomplete = "off";
  dir.id = "save-dir";
  for (const d of dirs) dir.append(Object.assign(el("option", d), { value: d }));
  dir.value = dirs.includes("inbox") ? "inbox" : dirs[0] || "";
  text.id = "save-text"; text.rows = 14; text.value = s.text; text.setAttribute("aria-label", "Transcript");
  const ok = el("button", "Save to My Space", "main"), cancel = btn("Cancel", () => { saving = null; box.hidden = true; toChat({ saved: false }); });
  ok.type = "submit";
  const row = el("div", undefined, "grid");
  const cell = (l, i) => { const c = el("div"), lab = el("label", l); lab.htmlFor = i.id; c.append(lab, i); return c; };
  row.append(cell("Name", name), cell("Folder", dir));
  const tools = el("div", undefined, "tools");
  tools.append(ok, cancel);
  f.append(row, el("label", "Text"), text, tools, msg);
  f.querySelectorAll("label")[2].htmlFor = text.id;
  f.onsubmit = async (ev) => {
    ev.preventDefault();
    ok.disabled = true; msg.className = ""; msg.textContent = "Saving…";
    try {
      const r = await post("/api/note", { dir: dir.value, name: name.value.trim().replace(/[\\/:*?"<>|]/g, "-"), text: text.value });
      saving = null;
      box.textContent = "";
      box.append(el("h2", "Saved"), el("p", r.path), btn("Open in My Space", () => window.open("/#" + encodeURIComponent(r.path))));
      toChat({ saved: true });  // only that it is done: the chat does not learn the name or folder
    } catch (e) { msg.className = "error"; msg.textContent = e.message; ok.disabled = false; }
    tell("size");
  };
  box.append(el("h2", "Check and save the transcript"), el("p", "Correct the text if needed, then choose where it goes. The chat cannot see what you save.", "hint"), f);
  tell("size");
  name.focus();
}

// a tab that was opened only to unlock the frame gives it the key and closes
function handBack() {
  if (EMBED || location.search !== "?unlock" || !window.opener) return;
  window.opener.postMessage({ spaceToken: token }, location.origin);
  window.close();
}

// business.js is loaded after this file
window.addEventListener("DOMContentLoaded", () => {
  if (token) get("/api/folders").then(() => { handBack(); opened(); }, signedOut); else signedOut();
});
