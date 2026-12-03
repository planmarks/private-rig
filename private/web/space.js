"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const TABS = { all: "All", inbox: "Inbox", personal: "Personal", business: "Business", trash: "Trash" };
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
  for (const d of ["view", "ask"]) if ($(d).open) $(d).close();
  $("list").textContent = ""; $("view-body").textContent = ""; $("q").value = "";
  $("space").hidden = $("nav").hidden = true; $("login").hidden = false; $("pw").focus();
}
$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("login-error").textContent = "";
  try {
    const r = await post("/api/login", { password: $("pw").value });
    $("pw").value = "";
    setToken(r.token); opened();
  } catch (e) { $("login-error").textContent = e.message; }
});
$("lock").onclick = async () => { await post("/api/logout", {}).catch(() => {}); signedOut(); };
$("to-chat").onclick = () => { location.href = "http://localhost:8080/"; };

function opened() {
  $("login").hidden = true; $("space").hidden = $("nav").hidden = false;
  go("all");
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
  const b = btn(name, () => { if (k === "trash" || !$("q").value.trim()) $("q").value = ""; go(k); });
  b.dataset.tab = k;
  $("tabs").append(b);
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
  for (const b of $("tabs").children) b.setAttribute("aria-pressed", b.dataset.tab === tab);
  crumbs();
  // the first screen of some tabs is a set of folders, so there is no one place to save to
  const place = tab !== "trash" && !q && (dir || tab === "all");
  $("tools").hidden = !place;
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
const canDrop = () => !$("space").hidden && !$("tools").hidden;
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

let typing;
$("q").oninput = () => { clearTimeout(typing); if (tab === "trash") { tab = "all"; dir = ""; } typing = setTimeout(load, 250); };
$("find").addEventListener("submit", (ev) => { ev.preventDefault(); load(); });

if (token) get("/api/folders").then(opened, signedOut); else signedOut();
