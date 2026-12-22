"use strict";
// ---------- Engineering: projects on the left, the open file in the middle, the project's chat on the right.
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const when = (t) => new Date(t * 1000).toLocaleString("en-GB", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const size = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
const ext = (p) => (p.includes(".") ? p.split(".").pop().toLowerCase() : "");
const IMAGES = ["png", "jpg", "jpeg", "webp"];
let token = "", kinds = {}, cur = null, open = null, poll = 0, chatJob = "", watched = new Set(), tab = "files", kc = null, kcPic = "";
try { token = sessionStorage.getItem("eng") || ""; } catch { /* stays empty */ }

async function call(path, o = {}) {
  let r;
  try { r = await fetch(path, { ...o, headers: { ...(o.headers || {}), Authorization: "Bearer " + token } }); }
  catch { throw new Error("Engineering is not answering."); }
  if (r.ok) return r;
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") signedOut();
  throw new Error(typeof d.detail === "string" ? d.detail : "That was not accepted.");
}
const get = async (path, q) => (await call(path + (q ? "?" + new URLSearchParams(q) : ""))).json();
const post = async (path, body) => (await call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
const say = (t, bad) => { $("p-msg").textContent = t || ""; $("p-msg").className = bad ? "error" : "hint"; };
const act = (fn) => async (...a) => { try { await fn(...a); } catch (e) { say(e.message, true); } };

// ---------- a small, safe Markdown view: only text nodes, never HTML from the file or the model
function inline(text, into) {
  const rx = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|\[\d+\])/g;
  let last = 0;
  for (const m of text.matchAll(rx)) {
    into.append(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) into.append(el("strong", t.slice(2, -2)));
    else if (t.startsWith("`")) into.append(el("code", t.slice(1, -1)));
    else if (t.startsWith("[")) into.append(el("sup", t, "cite"));
    else into.append(el("em", t.slice(1, -1)));
    last = m.index + t.length;
  }
  into.append(text.slice(last));
}
function markdown(src, into) {
  const lines = String(src).replace(/\r/g, "").replace(/\[([^\]]+)\]\(([^)]*)\)/g, "$1").split("\n");
  let list = null, i = 0;
  const end = () => { list = null; };
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      end();
      const code = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) code.push(lines[i]);
      into.append(el("pre", code.join("\n"))); i++; continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line)) {
      end();
      const rows = [];
      for (; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) if (!/^\s*\|[\s:|-]+\|\s*$/.test(lines[i])) rows.push(lines[i].trim().slice(1, -1).split("|").map((c) => c.trim()));
      into.append(table(rows)); continue;
    }
    let m = line.match(/^(#{1,4})\s+(.*)$/);
    if (m) { end(); const h = el("h" + Math.min(6, m[1].length + 1)); inline(m[2], h); into.append(h); i++; continue; }
    m = line.match(/^\s*(?:[-*+]|(\d+)[.)])\s+(?:\[([ xX])\]\s+)?(.*)$/);
    if (m) {
      const want = m[1] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== want) { list = el(want); into.append(list); }
      const li = el("li");
      if (m[2] !== undefined) { const box = el("span", m[2] === " " ? "☐ " : "☑ ", "box"); li.append(box); }
      inline(m[3], li); list.append(li); i++; continue;
    }
    if (!line.trim()) { end(); i++; continue; }
    end();
    const p = el("p");
    const para = [];
    for (; i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*[-*+]\s|\s*\d+[.)]\s|\s*\|)/.test(lines[i]); i++) para.push(lines[i].trim());
    if (!para.length) { para.push(line); i++; }
    inline(para.join(" "), p); into.append(p);
  }
}
function table(rows) {
  const t = el("table");
  rows.forEach((r, n) => { const tr = el("tr"); for (const c of r) { const td = el(n ? "td" : "th"); inline(c, td); tr.append(td); } t.append(tr); });
  const w = el("div", undefined, "table-wrap"); w.append(t); return w;
}
function csvRows(text) {
  const rows = []; let row = [], cell = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) { if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (ch === '"') q = false; else cell += ch; }
    else if (ch === '"') q = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n") { row.push(cell); rows.push(row); row = []; cell = ""; }
    else if (ch !== "\r") cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

// ---------- small question window
function question({ title, text = "", fields = [], ok = "OK", danger = false }) {
  $("ask-title").textContent = title; $("ask-text").textContent = text; $("ask-body").textContent = "";
  const got = {};
  for (const f of fields) {
    const l = el("label", f.label); const i = el(f.rows ? "textarea" : "input");
    i.id = "ask-" + f.key; l.htmlFor = i.id; if (f.rows) i.rows = f.rows; i.value = f.value || ""; i.maxLength = f.max || 2000;
    if (f.hint) i.placeholder = f.hint;
    if (f.check) {
      const c = el("input"); c.type = "checkbox"; c.id = i.id; c.checked = !!f.value;
      const row = el("label", undefined, "check"); row.htmlFor = c.id; row.append(c, " ", el("strong", f.label));
      if (f.note) row.append(el("small", " " + f.note, "hint"));
      got[f.key] = c; $("ask-body").append(row); continue;
    }
    if (f.options) { const s = el("select"); s.id = i.id; for (const [v, t] of f.options) { const o = el("option", t); o.value = v; s.append(o); } s.value = f.value || f.options[0][0]; got[f.key] = s; $("ask-body").append(l, s); continue; }
    got[f.key] = i; $("ask-body").append(l, i);
  }
  $("ask-ok").textContent = ok; $("ask-ok").className = danger ? "main danger-fill" : "main";
  return new Promise((done) => {
    let yes = false;
    $("ask-form").onsubmit = () => { yes = true; };
    $("ask-cancel").onclick = () => $("ask-dialog").close();
    $("ask-dialog").onclose = () => done(yes ? Object.fromEntries(Object.entries(got).map(([k, i]) => [k, i.type === "checkbox" ? i.checked : i.value])) : null);
    $("ask-dialog").showModal();
    (Object.values(got)[0] || $("ask-ok")).focus();
  });
}

// ---------- signing in
function setToken(t) { token = t; try { if (t) sessionStorage.setItem("eng", t); else sessionStorage.removeItem("eng"); } catch { /* until the tab closes */ } }
function signedOut() {
  setToken(""); clearTimeout(poll);
  $("ide").hidden = $("nav").hidden = true; $("login").hidden = false; $("login-box").hidden = false; $("pw").focus();
}
$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault(); $("login-error").textContent = "";
  try { const r = await post("/api/login", { password: $("pw").value }); $("pw").value = ""; setToken(r.token); opened(); }
  catch (e) { $("login-error").textContent = e.message; }
});
$("lock").onclick = async () => { await post("/api/logout", {}).catch(() => {}); signedOut(); };

// a tab opened from the chat page's Engineering frame, only to unlock it: it hands over the key and closes
function handBack() {
  if (location.search !== "?unlock" || !window.opener) return false;
  try { window.opener.postMessage({ engToken: token }, location.origin); } catch { return false; }
  window.close();
  return true;
}
async function opened() {
  if (handBack()) return;
  $("login-box").hidden = true; $("ide").hidden = $("nav").hidden = false;
  await loadProjects();
  const want = decodeURIComponent(location.hash.slice(1));
  if (want) openProject(want).catch(() => {});
}

// ---------- the project list
async function loadProjects() {
  const d = await get("/api/projects");
  kinds = d.kinds;
  const ul = $("project-list"); ul.textContent = "";
  for (const p of d.projects) {
    const li = el("li"), b = btn("", act(() => openProject(p.name)), "proj");
    b.append(el("span", p.name), el("small", `${kinds[p.kind] || p.kind} · ${when(p.updated)}`));
    if (cur && cur.card.name === p.name) b.setAttribute("aria-current", "true");
    li.append(b); ul.append(li);
  }
  if (!d.projects.length) ul.append(el("li", "No projects yet.", "hint"));
  return d;
}

$("new-project").onclick = () => {
  const s = $("n-kind"); s.textContent = "";
  for (const [k, v] of Object.entries(kinds)) { const o = el("option", v); o.value = k; s.append(o); }
  $("new-form").reset(); $("new-msg").textContent = ""; $("new-dialog").showModal(); $("n-name").focus();
};
$("new-cancel").onclick = () => $("new-dialog").close();
$("new-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const files = [...$("n-files").files], write = $("n-write").checked;
  if (!$("n-desc").value.trim() && !files.length) { $("new-msg").textContent = "Describe the project, or add documents or pictures."; return; }
  $("new-ok").disabled = true; $("new-msg").textContent = "";
  try {
    const r = await post("/api/projects", { name: $("n-name").value, kind: $("n-kind").value, description: $("n-desc").value });
    $("new-dialog").close();
    await openProject(r.name);
    await upload(files);
    if (write) await startJob("/api/docs", { project: r.name });
    else if (files.length) await startJob("/api/read", { project: r.name });
  } catch (e) { $("new-msg").textContent = e.message; }
  $("new-ok").disabled = false;
});

$("show-deleted").onclick = act(async () => {
  const list = await get("/api/deleted");
  showCenter("viewer"); $("project").hidden = true; $("eng-welcome").hidden = true;
  const box = $("settings"); box.hidden = false; box.textContent = "";
  box.append(el("h2", "Deleted projects"), el("p", "They stay here until you delete them for good.", "hint"));
  for (const x of list) {
    const row = el("div", undefined, "row");
    row.append(el("span", `${x.name} · deleted ${when(x.time)}`), btn("Restore", act(async () => { const r = await post("/api/deleted/restore", { id: x.id }); await loadProjects(); openProject(r.name); }), "small"),
      btn("Delete for good", act(async () => {
        if (!(await question({ title: `Delete ${x.name} for good?`, text: "Its folder and every file in it are removed. This cannot be undone.", ok: "Delete for good", danger: true }))) return;
        await post("/api/deleted/purge", { id: x.id }); $("show-deleted").click();
      }), "small danger"));
    box.append(row);
  }
  if (!list.length) box.append(el("p", "Nothing here.", "hint"));
});

// ---------- one project
function showCenter(which) {
  $("eng-welcome").hidden = true; $("settings").hidden = which !== "settings"; $("sheets").hidden = which !== "sheets"; $("project").hidden = which !== "viewer";
  $("scan").hidden = which !== "scan"; $("go-scan").toggleAttribute("aria-current", which === "scan");
  $("go-settings").toggleAttribute("aria-current", which === "settings"); $("go-sheets").toggleAttribute("aria-current", which === "sheets");
  $("go-projects").toggleAttribute("aria-current", which === "viewer");
}
async function openProject(name) {
  const d = await get("/api/project", { name });
  const same = cur && cur.card.name === name;
  cur = d; location.hash = encodeURIComponent(name);
  showCenter("viewer"); $("eng-chat").hidden = false; $("files-box").hidden = false;
  $("p-name").textContent = d.card.name;
  $("p-kind").textContent = `${kinds[d.card.kind] || d.card.kind} · ${d.path}`;
  drawTree();
  drawJobs(d.jobs);
  for (const j of d.jobs) watched.add(j.id);
  await loadProjects();
  if (!same) topicsField(d.card.name);
  if (!same) { open = null; kcPic = ""; say(""); setTab("files"); drawOverview(); loadChat(); }
  else if (open && !d.files.some((f) => f.path === open.path)) { open = null; drawOverview(); }
  if (d.jobs.length) watch();
}
// the project's topics are My Space's: they show in My Space's own frame, and this page never learns their names
function topicsField(name) {
  const f = el("iframe"); f.title = "Topics from My Space"; f.src = `http://${location.hostname}:8081/tag`; f.dataset.item = "engineering:" + name;
  $("p-topics").replaceChildren(f);
}
window.addEventListener("message", (ev) => {
  const f = $("p-topics").querySelector("iframe"), origin = `http://${location.hostname}:8081`;
  if (!f || ev.source !== f.contentWindow || ev.origin !== origin || typeof ev.data?.tag !== "object") return;
  if (ev.data.tag.ready) f.contentWindow.postMessage({ item: f.dataset.item }, origin);
  const h = Number(ev.data.tag.h);
  if (h > 0) f.style.height = Math.min(h, 600) + "px";
});
const ORIGINS = { obtained: "Obtained", me: "Created by me", ai: "Created by AI" };
function originPick(path, value) {
  const l = el("label", "Origin ", "origin"), s = el("select");
  for (const [v, t] of Object.entries(ORIGINS)) { const o = el("option", t); o.value = v; s.append(o); }
  s.value = value; l.append(s);
  s.onchange = act(async () => { await post("/api/file/origin", { project: cur.card.name, path, value: s.value }); say("Origin saved."); await refresh(); });
  return l;
}
async function refresh() { if (cur) await openProject(cur.card.name); }

function drawTree() {
  const ul = $("file-tree"); ul.textContent = "";
  for (const f of cur.files) {
    const li = el("li"); li.style.paddingLeft = (f.path.split("/").length - 1) * 14 + "px";
    if (f.folder) li.append(el("span", f.path.split("/").pop() + "/", "folder"));
    else {
      const b = btn(f.path.split("/").pop(), act(() => openFile(f.path)), "file");
      if (open && open.path === f.path) b.setAttribute("aria-current", "true");
      b.title = [ORIGINS[f.origin], cur.hand.includes(f.path) ? "changed by hand: the AI will not write over it" : ""].filter(Boolean).join(", ");
      li.append(b);
    }
    ul.append(li);
  }
  if (!cur.files.length) ul.append(el("li", "No files yet.", "hint"));
}

function drawOverview() {
  setTab("files");
  const v = $("viewer"); v.textContent = "";
  v.append(el("h2", "About this project"));
  const desc = el("div", undefined, "md"); markdown(cur.card.description || "No description yet.", desc); v.append(desc);
  const have = new Set(cur.files.map((f) => f.path)), docs = el("ul", undefined, "plain docs");
  for (const n of cur.docs) {
    const li = el("li");
    if (have.has(n)) li.append(btn(n, act(() => openFile(n)), "link"), cur.hand.includes(n) ? el("small", " changed by hand, kept", "hint") : "");
    else li.append(el("span", n + " ", "hint"), el("small", "not written yet", "hint"));
    const why = cur.plan.docs.find((d) => d.name === n);
    if (why) li.append(" ", el("small", why.by === "owner" ? "· your choice" : why.why ? "· " + why.why : "", "hint"),
      " ", btn("Not needed", act(async () => { await post("/api/project/plan", { name: cur.card.name, doc: n, needed: false }); await refresh(); drawOverview(); }), "small"));
    docs.append(li);
  }
  v.append(el("h3", "Documentation"), docs);
  const opt = el("ul", undefined, "plain docs");
  for (const x of cur.plan.docs.filter((d) => !d.needed)) {
    const li = el("li");
    li.append(el("span", x.name + " ", "hint"), el("small", "not needed" + (x.why ? ": " + x.why : x.by === "usual" ? " (usual for this kind; not decided yet)" : ""), "hint"),
      " ", btn("Write it after all", act(async () => { await post("/api/project/plan", { name: cur.card.name, doc: x.name, needed: true }); await refresh(); drawOverview(); }), "small"));
    opt.append(li);
  }
  if (opt.children.length) v.append(el("h3", "Left out"), opt);
  if (cur.plan.stale) v.append(el("p", "Which documents this project needs is decided again when the documentation is written next.", "hint"));
  drawProjectSheets(v);
  drawChecks(v);
  if (cur.unread.length) v.append(el("p", `${cur.unread.length} added file${cur.unread.length > 1 ? "s are" : " is"} not read yet. Write the documentation, or use Add files, to read them.`, "hint"));
  v.append(el("p", `Created ${when(cur.card.created)}.`, "hint"));
}

async function openFile(path) {
  if (/^kicad\/[^/]+\.kicad_(sch|pcb|pro)$/.test(path)) return setTab("kicad");
  if (/^firmware\/platformio\.ini$/.test(path)) return setTab("fw");
  const m3 = /^cad\/([^/]+)\.(scad|stl)$/.exec(path);
  if (m3) { cadOpen = m3[1]; return setTab("cad"); }
  setTab("files");
  const f = await get("/api/file", { project: cur.card.name, path });
  open = f; drawTree(); say("");
  const v = $("viewer"); v.textContent = "";
  const head = el("div", undefined, "file-head");
  head.append(el("h2", f.path), el("small", `${size(f.size)} · changed ${when(f.time)}`, "hint"));
  const tools = el("div", undefined, "tools");
  head.append(originPick(f.path, f.origin), tools); v.append(head);
  const body = el("div"); v.append(body);
  if (f.edit) {
    const view = () => {
      body.textContent = "";
      if (f.kind === "md") { const d = el("div", undefined, "md"); markdown(f.text, d); body.append(d); }
      else if (f.kind === "csv") body.append(table(csvRows(f.text).filter((r) => r.some((c) => c.trim()))));
      else body.append(el("pre", f.text));
    };
    view();
    tools.append(btn("Edit", () => editor(f, body, tools, view)), btn("Ask the AI to change it", act(() => aiChange(f, body, tools, view))),
      btn("Delete file", act(async () => {
        if (!(await question({ title: `Delete ${f.path}?`, text: "A copy is kept in the project's .eng/versions folder.", ok: "Delete", danger: true }))) return;
        await post("/api/file/remove", { project: cur.card.name, path: f.path }); open = null; await refresh(); drawOverview();
      }), "danger"));
  } else {
    const k = f.kind;
    if (IMAGES.includes(k) || k === "pdf") {
      const blob = await (await call("/api/raw?" + new URLSearchParams({ project: cur.card.name, path: f.path }))).blob();
      const url = URL.createObjectURL(blob);
      if (IMAGES.includes(k)) { const im = el("img", undefined, "pic"); im.src = url; im.alt = f.name; body.append(im); }
      else tools.append(btn("Open the PDF", () => window.open(url, "_blank", "noopener")));
    }
    if (f.text) { body.append(el("h3", IMAGES.includes(k) ? "What the AI sees in it" : "Text read from it")); body.append(el("pre", f.text.slice(0, 200000), "read")); }
    else if (f.text === null) body.append(el("p", "Not read yet. Write the documentation, or add files again, to read it.", "hint"));
  }
}

function editor(f, body, tools, view, proposed) {
  body.textContent = ""; tools.hidden = true;
  const ta = el("textarea", undefined, "editor"); ta.value = proposed ?? f.text; ta.spellcheck = f.kind === "md";
  const bar = el("div", undefined, "tools");
  if (proposed !== undefined) body.append(el("p", "The AI's version. Look it over, change it if you like, then save it, or keep the old one.", "hint"));
  bar.append(btn(proposed !== undefined ? "Save the AI's version" : "Save", act(async () => {
    const r = await post("/api/file/save", { project: cur.card.name, path: f.path, text: ta.value, hash: f.hash });
    f.text = ta.value.replace(/\r\n/g, "\n"); f.hash = r.hash; tools.hidden = false; view(); say("Saved."); refresh();
  }), "main"), btn(proposed !== undefined ? "Keep the old one" : "Cancel", () => { tools.hidden = false; view(); }));
  body.append(ta, bar); ta.focus();
}

async function aiChange(f, body, tools, view) {
  const a = await question({ title: `Change ${f.path}`, fields: [{ key: "how", label: "What should change?", rows: 3, hint: "Add a USB-C connector to the BOM and the electronics" }], ok: "Ask the AI" });
  if (!a || !a.how.trim()) return;
  const job = await startJob("/api/rewrite", { project: cur.card.name, path: f.path, instruction: a.how });
  const done = await waitJob(job);
  if (done && done.state === "done") editor(f, body, tools, view, done.result.text);
}

// ---------- adding files
$("p-add").onclick = () => $("pick").click();
$("pick").onchange = act(async () => {
  const files = [...$("pick").files]; $("pick").value = "";
  if (!files.length) return;
  await upload(files);
  await startJob("/api/read", { project: cur.card.name });
});
async function upload(files) {
  for (const [n, f] of files.entries()) {
    say(`Adding ${n + 1} of ${files.length}: ${f.name}`);
    await call("/api/upload?" + new URLSearchParams({ project: cur.card.name, name: f.name }), { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f });
  }
  if (files.length) say(`Added ${files.length} file${files.length > 1 ? "s" : ""} to sources/.`);
  await refresh();
}
$("new-file").onclick = act(async () => {
  const a = await question({ title: "New file", fields: [{ key: "path", label: "Name (a folder can come first, such as notes/ideas.md)", hint: "notes.md" }], ok: "Create" });
  if (!a || !a.path.trim()) return;
  await post("/api/file/new", { project: cur.card.name, path: a.path.trim() });
  await refresh(); openFile(a.path.trim());
});

// ---------- the project's own buttons
$("p-docs").onclick = act(async () => {
  const name = cur.card.name;
  if (cur.plan.stale) {  // first the AI decides which documents the project needs, so the person can see and change that
    const j = await waitJob(await startJob("/api/plan", { project: name }), (x) => say(x.step));
    say("");
    if (!j || j.state !== "done") { if (j) say(j.error, true); return; }
    await refresh();
  }
  const hand = cur.hand.length ? ` Files you changed yourself are kept: ${cur.hand.join(", ")}.` : "";
  const a = await question({ title: "Write the documentation?",
    text: `Always written: README, TECHNICAL, ROADMAP, BOM, TESTING, OPEN_QUESTIONS and CLAUDE.md. The AI decided on the others below; change any you like. The numbers come from the checked facts of the datasheets the project uses, and the test and safety instructions are reviewed for danger. On a small computer this takes several minutes.` + hand,
    fields: cur.plan.docs.map((x) => ({ key: x.name, label: x.name, check: true, value: x.needed, note: x.by === "owner" ? "(your choice)" : x.why })), ok: "Write it" });
  if (!a) return;
  for (const x of cur.plan.docs) if (a[x.name] !== x.needed) await post("/api/project/plan", { name, doc: x.name, needed: a[x.name] });
  await startJob("/api/docs", { project: name });
});
$("p-edit").onclick = act(async () => {
  const a = await question({ title: "Edit the description", fields: [
    { key: "kind", label: "Kind", options: Object.entries(kinds), value: cur.card.kind },
    { key: "description", label: "Description", rows: 8, max: 20000, value: cur.card.description }], ok: "Save" });
  if (!a) return;
  await post("/api/project/edit", { name: cur.card.name, kind: a.kind, description: a.description });
  await refresh(); drawOverview();
});
$("p-claude").onclick = () => {
  question({ title: "Open in Claude Code", text: `The project folder has a CLAUDE.md that tells Claude Code what the project is and where things are. On the computer that runs Local AI, open a terminal and run:\n\ncd "${cur.path}"\nclaude\n\nClaude Code works online: what it reads goes to Anthropic.`, ok: "Close" });
};
$("p-delete").onclick = act(async () => {
  if (!(await question({ title: `Delete ${cur.card.name}?`, text: "It goes to Deleted projects, where you can restore it.", ok: "Delete", danger: true }))) return;
  await post("/api/projects/delete", { name: cur.card.name });
  cur = null; open = null; $("eng-chat").hidden = $("files-box").hidden = true; $("project").hidden = true; $("eng-welcome").hidden = false;
  location.hash = ""; loadProjects();
});

// ---------- jobs: the AI's long work. The page asks how it goes.
async function startJob(path, body) {
  const r = await post(path, body);
  watched.add(r.job);
  watch();
  return r.job;
}
function drawJobs(list) {
  const box = $("p-jobs"); box.textContent = "";
  for (const j of list.filter((x) => x.what !== "chat")) {
    const row = el("div", undefined, "job");
    row.append(el("span", undefined, "spin"), el("span", j.step + (j.pct ? ` · ${j.pct} %` : "")), btn("Stop", act(() => post("/api/job/stop", { id: j.id })), "small"));
    box.append(row);
  }
}
function watch() {
  clearTimeout(poll);
  poll = setTimeout(async () => {
    if (!cur) return;
    let d;
    try { d = await get("/api/project", { name: cur.card.name }); } catch { return; }
    const was = watched; watched = new Set(d.jobs.map((j) => j.id));
    cur = d; drawJobs(d.jobs); drawTree();
    if ([...was].some((i) => !watched.has(i))) {  // one has ended: tell how it went
      for (const i of was) if (!watched.has(i)) {
        const j = await get("/api/job", { id: i }).catch(() => null);
        if (!j || j.what === "chat") continue;
        if (j.state === "failed") say(j.error, true);
        else if (j.what === "docs") say(`Written: ${j.result.written.join(", ") || "nothing"}.` + (j.result.kept.length ? ` Kept as you changed them: ${j.result.kept.join(", ")}.` : "") + (j.result.skipped.length ? ` Not needed: ${j.result.skipped.join(", ")}.` : "") + " See the checks below.");
        else if (j.what === "read") say(`Read ${j.result.read} file${j.result.read === 1 ? "" : "s"}.` + (j.result.pictures_waiting ? ` ${j.result.pictures_waiting} picture${j.result.pictures_waiting > 1 ? "s wait" : " waits"} for a picture model: pick one in Settings.` : ""));
      }
      if (!open && tab === "files") drawOverview();
    }
    if (d.jobs.length) watch();
  }, 1500);
}
function waitJob(id, each) {
  return new Promise((done) => {
    const tick = async () => {
      let j;
      try { j = await get("/api/job", { id }); } catch (e) { say(e.message, true); return done(null); }
      if (each) each(j);
      if (j.state === "done" || j.state === "failed") { if (j.state === "failed" && !each) say(j.error, true); return done(j); }
      setTimeout(tick, 700);
    };
    tick();
  });
}

// ---------- chat
async function loadChat() {
  const log = $("chat-log"); log.textContent = "";
  const turns = await get("/api/chat", { project: cur.card.name });
  for (const t of turns) drawTurn(t.q, t.a, t.sources);
  if (!turns.length) log.append(el("p", "Ask anything about the project: choices of parts, materials, sizes, what to do next. Answers count when the documentation is written again.", "hint"));
  log.scrollTop = log.scrollHeight;
}
function drawTurn(q, a, sources) {
  const log = $("chat-log"), box = el("div", undefined, "turn");
  box.append(el("p", q, "q"));
  const ans = el("div", undefined, "a md"); if (a !== undefined) markdown(a, ans); box.append(ans);
  const src = el("ol", undefined, "src"); box.append(src);
  if (sources) showSources(src, sources);
  log.querySelector(".hint")?.remove(); log.append(box); log.scrollTop = log.scrollHeight;
  return { ans, src };
}
function showSources(ol, sources) {
  ol.textContent = "";
  for (const s of sources.filter((x) => x.used)) { const li = el("li", s.label); li.value = s.n; ol.append(li); }
}
$("chat-form").addEventListener("submit", act(async (ev) => {
  ev.preventDefault();
  const q = $("chat-q").value.trim();
  if (!q || chatJob) return;
  $("chat-q").value = "";
  const { ans, src } = drawTurn(q);
  ans.textContent = "Reading the project…";
  $("chat-go").disabled = true; $("chat-stop").hidden = false;
  try {
    chatJob = await startJob("/api/chat", { project: cur.card.name, q });
    const j = await waitJob(chatJob, (x) => {
      if (x.partial) { ans.textContent = ""; markdown(x.partial, ans); } else ans.textContent = x.step;
      $("chat-log").scrollTop = $("chat-log").scrollHeight;
    });
    if (j && j.state === "done") { ans.textContent = ""; markdown(j.result.text, ans); showSources(src, j.result.sources); }
    else if (j) { ans.textContent = j.error; ans.classList.add("error"); }
  } finally { chatJob = ""; $("chat-go").disabled = false; $("chat-stop").hidden = true; }
}));
$("chat-q").addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); $("chat-form").requestSubmit(); } });
$("chat-stop").onclick = () => { if (chatJob) post("/api/job/stop", { id: chatJob }).catch(() => {}); };
$("chat-clear").onclick = act(async () => {
  if (!(await question({ title: "Start the chat over?", text: "The answers so far are removed from this project.", ok: "Start over", danger: true }))) return;
  await post("/api/chat/clear", { project: cur.card.name }); loadChat();
});

// ---------- settings
$("go-projects").onclick = () => { if (cur) { showCenter("viewer"); $("eng-chat").hidden = false; } else { showCenter("viewer"); $("project").hidden = true; $("eng-welcome").hidden = false; } };
$("go-settings").onclick = act(drawSettings);
$("go-chat").onclick = () => { location.href = "http://localhost:8080/"; };
$("go-space").onclick = () => { location.href = "http://localhost:8081/"; };
async function drawSettings() {
  const s = await get("/api/settings");
  showCenter("settings"); $("eng-chat").hidden = true;
  const box = $("settings"); box.textContent = "";
  const head = el("div", undefined, "side-head"), told = el("p", "", "hint"); told.setAttribute("role", "status");
  head.append(el("h2", "Settings"), told); box.append(head);
  const cols = el("div", undefined, "set-cols"), left = el("section"), right = el("section"); cols.append(left, right);
  if (s.problem) box.append(el("p", s.problem, "error"));
  box.append(cols);
  left.append(el("h3", "Which model does what"));
  for (const [task, label] of Object.entries(s.tasks)) {
    const l = el("label", undefined, "tool"), name = el("span", label), sel = el("select"); sel.id = "m-" + task;
    const none = el("option", task === "vision" ? "None: pictures are not read" : "Automatic"); none.value = ""; sel.append(none);
    for (const m of s.available) {
      if (task === "vision" && m.vision === false) continue;
      const o = el("option", `${m.name} (${size(m.size)})${m.vision ? " · sees pictures" : ""}`); o.value = m.name; sel.append(o);
    }
    sel.value = s.models[task] || "";
    sel.onchange = act(async () => { await post("/api/settings", { models: { ...s.models, [task]: sel.value } }); s.models[task] = sel.value; tell("Saved."); });
    if (!s.models[task] && s.chosen[task]) none.textContent = `Automatic: ${s.chosen[task]}`;
    l.append(name, sel); left.append(l);
  }
  const ctx = el("select"); ctx.id = "ctx";
  for (const n of [4096, 8192, 16384, 32768]) { const o = el("option", `${n / 1024}K tokens${n === 8192 ? " (suggested)" : ""}`); o.value = n; ctx.append(o); }
  ctx.value = s.context;
  ctx.onchange = act(async () => { await post("/api/settings", { context: +ctx.value }); tell("Saved."); });
  const cl = el("label", undefined, "tool"); cl.append(el("span", "How much the model reads at once"), ctx);
  const par = el("select"), pr = el("label", undefined, "tool"); par.id = "parallel";
  for (const [v, t] of [["", "One model, one task at a time"], ["1", "Several at once"]]) { const o = el("option", t); o.value = v; par.append(o); }
  par.value = s.parallel ? "1" : "";
  par.onchange = act(async () => { await post("/api/settings", { parallel: par.value === "1" }); tell("Saved."); });
  pr.append(el("span", "How AI tasks run"), par);
  right.append(el("h3", "Tasks and memory"), pr, cl,
    el("p", "One at a time suits 8 GB of memory: Engineering, Chat and My Space wait for each other. Choose the same in all three. Reading more at once needs more memory; 8K suits a 4 GB graphics card.", "hint"));

  left.append(el("h3", "Download a model"));
  const row = el("div", undefined, "tools"), name = el("input"); name.id = "pull-name"; name.placeholder = "qwen3.5:4b or hf.co/<user>/<repo>:Q4_K_M"; name.maxLength = 200;
  name.setAttribute("aria-label", "Model name");
  const msg = el("p", "", "hint"); msg.setAttribute("role", "status");
  row.append(name, btn("Download", act(async () => {
    if (!name.value.trim()) return;
    const id = (await post("/api/pull", { name: name.value.trim() })).job;
    const j = await waitJob(id, (x) => { msg.textContent = x.step; });
    msg.textContent = j && j.state === "done" ? "Downloaded." : j ? j.error : "";
    if (j && j.state === "done") drawSettings();
  }), "main"));
  left.append(row, msg, el("p", `Ollama downloads it, from ollama.com or from Hugging Face (GGUF files: hf.co/<user>/<repo>, with :Q4_K_M or another size after it). The suggested model for this computer is ${s.suggested}.`, "hint"));

  right.append(el("h3", "What the AI may read"));
  const lib = el("label", undefined, "check"), libBox = el("input"); libBox.type = "checkbox"; libBox.checked = s.library;
  libBox.onchange = act(async () => { await post("/api/settings", { library: libBox.checked }); tell("Saved."); });
  lib.append(libBox, " The Library (the documents in Chat's Library)"); right.append(lib);
  if (!s.linked) right.append(el("p", "My Space is not linked. Run the installer again to link it.", "hint"));
  else {
    right.append(el("p", "Folders of My Space it may search. About me, Companies, Inbox and Essays are never given.", "hint"));
    for (const [k, v] of Object.entries(s.folders)) {
      const l = el("label", undefined, "check"), c = el("input"); c.type = "checkbox"; c.checked = s.space.includes(k);
      c.onchange = act(async () => {
        const want = Object.keys(s.folders).filter((x) => (x === k ? c.checked : s.space.includes(x)));
        s.space = (await post("/api/settings", { space: want })).space; tell("Saved.");
      });
      l.append(c, " " + v); right.append(l);
    }
  }
  function tell(t) { told.textContent = t; }
}

if (token) opened().catch(() => signedOut()); else signedOut();

// ---------- datasheets: one shelf for every project
async function openSheet(path) {
  const blob = await (await call("/api/datasheets/file?" + new URLSearchParams({ path }))).blob();
  window.open(URL.createObjectURL(blob), "_blank", "noopener");
}
function drawProjectSheets(v) {
  v.append(el("h3", "Datasheets"));
  const ul = el("ul", undefined, "plain docs");
  for (const s of cur.sheets) {
    const li = el("li");
    li.append(btn(s.path, act(() => (s.shelf ? openSheet(s.rel) : openFile(s.path))), "link"), " ", el("small", "· " + s.why, "hint"));
    if (s.shelf) li.append(" ", btn("Not for this project", act(async () => { await post("/api/project/sheet", { project: cur.card.name, path: s.rel, use: false }); await refresh(); drawOverview(); }), "small"));
    ul.append(li);
  }
  if (cur.sheets.length) v.append(ul);
  else v.append(el("p", "None yet. When it writes the documentation, the AI uses the datasheets on your shelf whose part the project names, or picks ones that fit.", "hint"));
  v.append(btn("Use a datasheet from the shelf", act(async () => {
    const used = new Set(cur.sheets.map((s) => s.rel)), list = (await get("/api/datasheets")).list.filter((x) => !used.has(x.path));
    if (!list.length) return say("There is nothing else on the shelf. Add datasheets on the Datasheets page.");
    const a = await question({ title: "Use a datasheet", text: "The documentation uses its checked facts the next time it is written.",
      fields: [{ key: "path", label: "Datasheet", options: list.map((x) => [x.path, x.path + (x.names.length ? " (" + x.names.slice(0, 3).join(", ") + ")" : "")]) }], ok: "Use it" });
    if (!a) return;
    await post("/api/project/sheet", { project: cur.card.name, path: a.path, use: true }); await refresh(); drawOverview();
  }), "small"));
}
function drawChecks(v) {
  const c = cur.card.checks;
  if (!c) return;
  const ul = el("ul", undefined, "plain checks"), line = (t, warn) => ul.append(el("li", t, warn ? "warn" : ""));
  if (c.unchecked.length) line(`No datasheet for ${c.unchecked.join(", ")}: their values are the model's guesses until checked. Add their datasheets on the Datasheets page and write the documentation again.`, true);
  for (const [n, s] of Object.entries(c.safety)) line(s.left ? `${n}: ${s.found} dangerous instruction${s.found > 1 ? "s" : ""} found and not all could be changed. Read the warning at its top.` : `${n}: ${s.found} dangerous instruction${s.found > 1 ? "s were" : " was"} found and changed (listed at its end).`, !!s.left);
  if (c.cut.length) line(`Cut off at the model's length limit: ${c.cut.join(", ")}. Raise "How much the model reads at once" in Settings, or pick a bigger model, and write again.`, true);
  if (c.untidy.length) line(`The model argued with itself in ${c.untidy.join(", ")}. Read these carefully, or write them again with a bigger model.`, true);
  const r = c.references || { found: 0, kept: 0 };
  if (r.found) line(`Library and My Space: ${r.kept} of ${r.found} passages found were about this project and used; the others were left out.`);
  if (!ul.children.length) line("No problems were found.");
  v.append(el("h3", `Checks when it was last written (${when(c.time)})`), ul);
}

$("go-sheets").onclick = () => drawSheets().catch((e) => say(e.message, true));
$("pick-sheets").onchange = async () => {
  const files = [...$("pick-sheets").files]; $("pick-sheets").value = "";
  const msg = $("ds-msg");
  try {
    for (const [n, f] of files.entries()) {
      msg.textContent = `Adding ${n + 1} of ${files.length}: ${f.name}`;
      await call("/api/datasheets/upload?" + new URLSearchParams({ name: f.name }), { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f });
    }
    const j = files.length ? await sheetJob("/api/datasheets/read", {}) : null;
    const told = $("ds-msg").textContent;
    await drawSheets(); if (j) $("ds-msg").textContent = told;
  } catch (e) { msg.textContent = e.message; msg.className = "error"; }
};
async function sheetJob(path, body) {
  const msg = $("ds-msg"), j = await waitJob((await post(path, body)).job, (x) => { msg.textContent = x.step; });
  msg.textContent = !j ? "" : j.state === "failed" ? j.error : path.endsWith("/read") ? `Read ${j.result.read} datasheet${j.result.read === 1 ? "" : "s"}.` : "Done.";
  msg.className = j && j.state === "failed" ? "error" : "hint";
  return j;
}
async function drawSheets(q = "") {
  const d = await get("/api/datasheets", q ? { q } : undefined);
  showCenter("sheets"); $("eng-chat").hidden = true;
  const box = $("sheets"); box.textContent = "";
  box.append(el("h2", "Datasheets"), el("p", "The datasheets of the parts you use again and again, for every project. The AI picks the ones a project needs, takes each one's key facts once, and keeps only the facts it finds in the datasheet's own words.", "hint"));
  const tools = el("div", undefined, "tools"), msg = el("p", "", "hint"); msg.id = "ds-msg"; msg.setAttribute("role", "status");
  const ward = (fn) => async () => { try { await fn(); } catch (e) { msg.textContent = e.message; msg.className = "error"; } };
  tools.append(btn("Add datasheets", () => $("pick-sheets").click(), "main"));
  if (d.unread) tools.append(btn(`Read the new ones (${d.unread})`, ward(async () => { await sheetJob("/api/datasheets/read", {}); const told = $("ds-msg").textContent; await drawSheets(q); $("ds-msg").textContent = told; })));
  box.append(tools, el("p", `You can also copy PDFs into this folder on the computer (subfolders are fine), then press Read the new ones: ${d.folder}`, "hint"), msg);
  const row = el("div", undefined, "tools"), s = el("input"), sl = el("label", "Search the datasheets");
  s.id = "ds-q"; s.maxLength = 200; s.value = q; s.placeholder = "Part number, maker or what it does"; sl.htmlFor = s.id;
  const go = ward(() => drawSheets(s.value.trim()));
  s.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
  row.append(s, btn("Search", go));
  box.append(sl, row);
  const facts = el("div"); facts.id = "ds-facts";
  if (!d.list.length) box.append(el("p", q ? "Nothing found." : "No datasheets yet.", "hint"));
  else {
    const t = el("table", undefined, "sheets"), hr = el("tr");
    for (const h of ["Datasheet", "Parts", "What it is", "Key facts", ""]) hr.append(el("th", h));
    t.append(hr);
    for (const x of d.list) {
      const tr = el("tr"), name = el("td"), acts = el("div", undefined, "tools"), last = el("td");
      name.append(el("span", x.path), el("small", size(x.size) + (x.pages ? ` · ${x.pages} page${x.pages === 1 ? "" : "s"}` : ""), "hint"));
      acts.append(btn("Open", ward(() => openSheet(x.path)), "small"),
        btn(x.facts === null ? "Read the facts" : "Facts", ward(async () => {
          if (x.facts === null) {
            const j = await sheetJob("/api/datasheets/facts", { path: x.path });
            if (!j || j.state !== "done") return;
            await drawSheets(q);  // the count in the table
          }
          await showFacts(x, $("ds-facts"), ward);
        }), "small"),
        btn("Remove", ward(async () => {
          if (!(await question({ title: `Remove ${x.path}?`, text: "It is moved to the .trash folder next to the projects, where you can take it back.", ok: "Remove", danger: true }))) return;
          await post("/api/datasheets/remove", { path: x.path }); await drawSheets(q);
        }), "small danger"));
      last.append(acts);
      tr.append(name, el("td", x.read ? x.names.join(", ") || "none found" : "not read yet"), el("td", x.state === "empty" ? "No text inside (a scan?)" : x.about.slice(0, 140)),
        el("td", x.facts === null ? "not read yet" : `${x.facts} checked`), last);
      t.append(tr);
    }
    const w = el("div", undefined, "table-wrap"); w.append(t); box.append(w);
  }
  box.append(facts);
}
async function showFacts(x, into, ward) {
  const f = (await get("/api/datasheets/facts", { path: x.path })).facts;
  into.textContent = "";
  into.append(el("h3", "Key facts: " + x.path));
  if (!f) { into.append(el("p", "Not read yet.", "hint")); return; }
  if (f.unreadable) into.append(el("p", "No text was found in this PDF (it may be a scan), so it has no facts.", "hint"));
  if (f.part || f.what) into.append(el("p", [f.part, f.what].filter(Boolean).join(": ")));
  const ul = el("ul", undefined, "facts");
  for (const y of f.facts) { const li = el("li"); li.append(el("strong", y.name + ": "), y.value, el("small", `“${y.quote}”`, "hint")); ul.append(li); }
  if (f.facts.length) into.append(ul);
  if (f.pins.length) into.append(el("p", "Pins: " + f.pins.map((p) => `${p.pin} ${p.name}`).join(", ")));
  into.append(el("p", `${f.facts.length} fact${f.facts.length === 1 ? "" : "s"} kept` + (f.dropped ? `; ${f.dropped} left out, because their words or numbers are not in the datasheet` : "") + `. Read ${when(f.time)}.`, "hint"),
    btn("Read them again", ward(async () => { const j = await sheetJob("/api/datasheets/facts", { path: x.path }); if (j && j.state === "done") await showFacts(x, into, ward); }), "small"));
  into.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ---------- KiCad: the schematic and the board, as KiCad itself reads them
function setTab(which) {
  tab = which;
  for (const t of ["files", "kicad", "cad", "fw", "art"]) $("tab-" + t).setAttribute("aria-selected", which === t);
  $("viewer").hidden = which !== "files"; $("kicad").hidden = which !== "kicad"; $("cad").hidden = which !== "cad"; $("fw").hidden = which !== "fw";
  $("art").hidden = which !== "art";
  if (which === "art") drawArt().catch((e) => say(e.message, true));
  if (which === "fw") drawFw().catch((e) => say(e.message, true));
  if (which !== "cad" && view3d) { view3d.destroy(); view3d = null; }
  if (which === "kicad") drawKicad().catch((e) => say(e.message, true));
  if (which === "cad") drawCad().catch((e) => say(e.message, true));
}
$("tab-cad").onclick = () => setTab("cad");
$("tab-fw").onclick = () => setTab("fw");
$("tab-files").onclick = () => { open = null; drawTree(); drawOverview(); };
$("tab-kicad").onclick = () => setTab("kicad");

async function kcJob(path, body, after) {
  const j = await waitJob(await startJob(path, { project: cur.card.name, ...body }), (x) => say(x.step));
  if (!j) return null;
  if (j.state === "failed") { say(j.error, true); await drawKicad(); return null; }
  say(after ? after(j.result) : "Done.");
  await drawKicad();
  return j.result;
}
const problemList = (list) => {
  const ul = el("ul", undefined, "plain problems");
  for (const p of list.slice(0, 60)) {
    const li = el("li"); li.append(el("span", p.severity, "sev " + p.severity), " " + p.text);
    if (p.where.length) li.append(el("small", " · " + p.where.join("; "), "hint"));
    ul.append(li);
  }
  if (list.length > 60) ul.append(el("li", `and ${list.length - 60} more`, "hint"));
  return ul;
};
function askChat(text) { $("chat-q").value = text; $("chat-q").focus(); $("eng-chat").scrollIntoView({ behavior: "smooth", block: "nearest" }); }

async function drawKicad() {
  const name = cur.card.name;
  kc = await get("/api/kicad", { project: name });
  if (tab !== "kicad" || !cur || cur.card.name !== name) return;
  const box = $("kicad"); box.textContent = "";
  const st = kc.status;
  if (!st.installed) {
    box.append(el("h2", "KiCad"), el("p", "KiCad is not installed on this computer. Install it with Local AI's installer (it downloads about 1.5 GB):"),
      el("pre", "sudo bash install.sh --kicad"), el("p", "Then reload this page.", "hint"));
    return;
  }
  const head = el("div", undefined, "file-head");
  head.append(el("h2", "KiCad"), el("small", `KiCad ${st.version}` + (st.board ? "" : " · boards cannot be made here (no pcbnew)"), "hint"));
  box.append(head);
  if (!kc.library) {
    const p = el("p", "KiCad's parts library is not indexed yet. The AI needs it to choose parts; it takes about a minute, once.", "hint");
    box.append(p, btn("Index the library", act(async () => {
      const j = await waitJob((await post("/api/kicad/library", {})).job, (x) => say(x.step));
      say(j && j.state === "done" ? "The library is indexed." : j ? j.error : "", j && j.state === "failed"); drawKicad();
    }), "main"));
  }
  if (!kc.files) {
    box.append(el("p", "This project has no KiCad project yet. Start an empty one and draw in KiCad yourself, or let the AI propose a schematic from the documentation (ELECTRONICS.md and BOM.csv). You see the proposal before anything is drawn."));
    const t = el("div", undefined, "tools");
    t.append(btn("Let the AI propose the schematic", act(() => kcJob("/api/kicad/draft", { request: "" }, () => "The proposal is ready: look at it below.")), "main"),
      btn("Start an empty KiCad project", act(async () => { await post("/api/kicad/start", { project: name }); await refresh(); drawKicad(); })));
    box.append(t);
    drawProposal(box);
    return;
  }
  box.append(el("p", `Open ${kc.files.pro} in KiCad to work on it yourself. Close the schematic or board in KiCad before the AI changes it.`, "hint"));
  if (kc.open.length) box.append(el("p", `Open in KiCad now: ${kc.open.join(", ")}. The AI will not change these until you close them.`, "error"));
  if (kc.problem) box.append(el("p", kc.problem, "error"));
  if (kc.changes && kc.changes.length) {
    const c = el("div", undefined, "notice");
    c.append(el("h3", "Changed in KiCad since the AI last worked on it"));
    const ul = el("ul"); for (const x of kc.changes) ul.append(el("li", x)); c.append(ul);
    c.append(el("p", "The AI sees these changes in the chat and in its next proposal.", "hint"), btn("Noted", act(async () => { await post("/api/kicad/seen", { project: name }); drawKicad(); }), "small"));
    box.append(c);
  }
  drawProposal(box);

  // ask the AI
  const ask = el("div", undefined, "ask-ai");
  const ta = el("textarea"); ta.id = "kc-ask"; ta.rows = 2; ta.maxLength = 4000; ta.placeholder = "For example: add a status LED on STAT with a 1k resistor to VBUS";
  const lab = el("label", "Ask the AI to change the schematic"); lab.htmlFor = ta.id;
  const t = el("div", undefined, "tools");
  t.append(btn("Propose the change", act(async () => { if (!ta.value.trim()) return ta.focus(); await kcJob("/api/kicad/draft", { request: ta.value }, () => "The proposal is ready: look at it above."); })),
    btn("Complete it from the documentation", act(() => kcJob("/api/kicad/draft", { request: "" }, () => "The proposal is ready: look at it above."))),
    btn("Undo the last change", act(async () => {
      if (!(await question({ title: "Undo the last change to the schematic?", text: "The schematic goes back to the copy kept before the last change. Changes you made in KiCad since then are lost.", ok: "Undo", danger: true }))) return;
      await post("/api/kicad/undo", { project: name }); say("The schematic is back to its earlier version."); drawKicad();
    }), "small"));
  ask.append(lab, ta, t); box.append(ask);

  // the schematic
  box.append(el("h3", `Schematic · ${kc.parts.length} parts`));
  const pic = el("div", undefined, "kc-pic");
  pic.append(btn(kcPic ? "Draw it again" : "Show the schematic", act(async () => {
    const r = await call("/api/kicad/preview?" + new URLSearchParams({ project: name }));
    if (kcPic) URL.revokeObjectURL(kcPic);
    kcPic = URL.createObjectURL(await r.blob()); drawKicad();
  }), "small"));
  if (kcPic) { const im = el("img", undefined, "sch"); im.src = kcPic; im.alt = "The schematic, drawn by KiCad"; pic.append(im); }
  box.append(pic);
  if (kc.parts.length) {
    const rows = [["Part", "Value", "Footprint", "Datasheet"]];
    const t2 = el("table"), tr = el("tr");
    for (const h of rows[0]) tr.append(el("th", h)); t2.append(tr);
    for (const p of kc.parts) {
      const r = el("tr");
      r.append(el("td", p.ref), el("td", p.value), el("td", p.footprint || "none yet", p.footprint ? "" : "hint"));
      const ds = el("td");
      if (/^https?:\/\//.test(p.datasheet)) ds.append(btn("Get it", act(() => kcJob("/api/kicad/datasheet", { url: p.datasheet, name: p.value || p.ref }, (x) => `Saved ${x.path}. The AI can read it now.`)), "small"));
      else ds.append(el("span", "—", "hint"));
      r.append(ds); t2.append(r);
    }
    const w = el("div", undefined, "table-wrap"); w.append(t2); box.append(w);
    const nets = el("details"); nets.append(el("summary", `${kc.nets.length} nets`));
    const ul = el("ul", undefined, "plain small-list");
    for (const n of kc.nets) ul.append(el("li", `${n.name}: ${n.nodes.map((x) => x[0] + ":" + x[1]).join(", ")}`));
    nets.append(ul); box.append(nets);
  }
  const erc = kc.checks.erc;
  const t3 = el("div", undefined, "tools");
  t3.append(btn("Check the schematic (ERC)", act(() => kcJob("/api/kicad/check", { what: "erc" }, (x) => `${x.problems.length} problems found.`))));
  if (erc && erc.problems.length) t3.append(btn("Ask the AI about these", () => askChat("KiCad's schematic check found these problems. Which matter, and how do I fix them?"), "small"));
  box.append(t3);
  if (erc) box.append(el("p", `Checked ${when(erc.time)}: ${erc.problems.length ? `${erc.errors} errors, ${erc.problems.length - erc.errors} warnings.` : "no problems."}`, "hint"), problemList(erc.problems));

  // the board
  const b = kc.board;
  box.append(el("h3", "Board"));
  if (b && !b.error) box.append(el("p", `${b.footprints.length} footprints, ${b.tracks} tracks, ${b.vias} vias, ${b.copper_layers} copper layers` + (b.size ? `, ${b.size[0]} × ${b.size[1]} mm.` : ", no outline yet.")));
  else if (b && b.error) box.append(el("p", b.error, "error"));
  else box.append(el("p", "No board yet. Make it from the schematic: the parts are placed beside each other with their connections; you place and route them in KiCad.", "hint"));
  const t4 = el("div", undefined, "tools");
  if (st.board) t4.append(btn(b ? "Update the board from the schematic" : "Make the board from the schematic", act(() => kcJob("/api/kicad/board", {}, (x) =>
    [x.added.length ? `Added ${x.added.join(", ")}.` : "", x.updated.length ? `Changed: ${x.updated.join("; ")}.` : "", x.removed.length ? `Taken off: ${x.removed.join(", ")}.` : "",
      x.missing.length ? `Not placed: ${x.missing.join("; ")}.` : "", `${x.drc.unrouted} connections still to route.`].filter(Boolean).join(" ")))));
  if (b) t4.append(btn("Check the board (DRC)", act(() => kcJob("/api/kicad/check", { what: "drc" }, (x) => `${x.problems.length + x.parity.length} problems, ${x.unrouted} connections not routed.`))));
  box.append(t4);
  const drc = kc.checks.drc;
  if (drc && b) {
    box.append(el("p", `Checked ${when(drc.time)}: ${drc.problems.length + drc.parity.length} problems, ${drc.unrouted} connections not routed.`, "hint"), problemList([...drc.parity, ...drc.problems]));
    if (drc.problems.length + drc.parity.length) box.append(btn("Ask the AI about these", () => askChat("KiCad's board check found these problems. Which matter, and how do I fix them?"), "small"));
  }

  // files for making it
  box.append(el("h3", "Files for ordering and building"));
  box.append(el("p", "Schematic PDF, BOM, netlist" + (b ? ", and for the board the Gerber and drill files in one zip (what PCB makers ask for), the placement file and a picture." : ".") + " They go to kicad/out.", "hint"));
  box.append(btn("Make the files", act(() => kcJob("/api/kicad/outputs", {}, (x) => `Made ${x.made.length} files in kicad/out.` + (x.failed.length ? ` Not made: ${x.failed.join("; ")}` : "")))));

  // the library
  box.append(el("h3", "The parts library (KiCad's and yours)"));
  const sr = el("div", undefined, "tools"), q = el("input"); q.id = "kc-q"; q.placeholder = "TP4056, USB-C receptacle, 0805 resistor…"; q.maxLength = 200;
  const kind = el("select"); kind.id = "kc-kind"; kind.setAttribute("aria-label", "What to search");
  for (const [v, tx] of [["symbols", "Parts"], ["footprints", "Footprints"]]) { const o = el("option", tx); o.value = v; kind.append(o); }
  const found = el("div", undefined, "kc-found");
  const go = act(async () => {
    if (!q.value.trim()) return;
    const got = await get("/api/kicad/search", { q: q.value, kind: kind.value });
    found.textContent = "";
    if (!got.length) found.append(el("p", "Nothing found.", "hint"));
    for (const x of got) {
      const row = el("div", undefined, "row");
      if (kind.value === "footprints") { row.append(el("span", `${x.footprint} · ${x.pads} pads · ${x.description}`)); found.append(row); continue; }
      row.append(el("span", `${x.lib_id} · ${x.description}` + (x.footprints.length ? ` · ${x.footprints[0]}` : "")));
      row.append(btn("Add to the schematic", act(async () => {
        const r = await post("/api/kicad/edit", { project: name, steps: [{ do: "add", lib_id: x.lib_id, footprint: x.footprints[0] || "" }] });
        say([...r.done, ...r.problems].join(". ") + ". Connect it in KiCad, or ask the AI."); drawKicad();
      }), "small"));
      if (/^https?:\/\//.test(x.datasheet)) row.append(btn("Get the datasheet", act(() => kcJob("/api/kicad/datasheet", { url: x.datasheet, name: x.lib_id.split(":")[1] }, (y) => `Saved ${y.path}.`)), "small"));
      found.append(row);
    }
  });
  q.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
  sr.append(q, kind, btn("Search", go));
  const ql = el("label", "Search for a part or footprint"); ql.htmlFor = q.id;
  if (kc.library) box.append(ql, sr, found, el("p", "Datasheets are downloaded through the online check helper, only when you press the button; Engineering itself has no internet.", "hint"));
  if (kc.library) await drawParts(box, name);
}

// parts that are not in KiCad's own library
async function partJob(path, body) {
  const j = await waitJob((await post(path, body)).job, (x) => say(x.step));
  if (!j) return;
  if (j.state === "failed") say(j.error, true);
  else {
    const r = j.result, bad = r.parts.filter((p) => !p.ok).length;
    say((r.parts.length ? `Added ${r.parts.map((p) => p.lib_id).join(", ")}.` : "No part was added.") + (bad ? ` ${bad} need${bad === 1 ? "s" : ""} checking: see below.` : r.parts.length ? " Its pins match." : "")
      + (r.problems.length ? " " + r.problems.join(" ") : ""), !r.parts.length);
  }
  await drawKicad();
}
$("pick-parts").onchange = act(async () => {
  const f = $("pick-parts").files[0]; $("pick-parts").value = "";
  if (!f) return;
  say(`Adding ${f.name}`);
  const r = await (await call("/api/parts/upload?" + new URLSearchParams({ name: f.name }), { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f })).json();
  const j = await waitJob(r.job, (x) => say(x.step));
  if (j && j.state === "failed") say(j.error, true);
  else if (j) { const p = j.result; say(`Imported ${p.parts.map((x) => x.lib_id).join(", ") || "no symbol"}` + (p.footprints.length ? ` and ${p.footprints.length} footprint${p.footprints.length > 1 ? "s" : ""}` : "") + "." + (p.problems.length ? " " + p.problems.join(" ") : "")); }
  await drawKicad();
});
async function drawParts(box, name) {
  const d = await get("/api/parts");
  box.append(el("h3", "Parts not in KiCad's library"));
  box.append(el("p", "Add a part in one of three ways. Each is checked: its pins against its footprint's pads, and against the datasheet's pins when the datasheet is on your shelf. Added parts are kept for every project, and the search above finds them.", "hint"));
  const add = el("div", undefined, "parts-add");
  // 1: drawn by the AI from a datasheet on the shelf
  const r1 = el("div"), t1 = el("div", undefined, "tools"), sel = el("select"); sel.id = "pt-sheet";
  const l1 = el("label", "Draw the symbol from a datasheet on your shelf (the AI uses its checked pins, and one of KiCad's footprints)"); l1.htmlFor = sel.id;
  const usable = d.sheets.filter((s) => s.pins === null || s.pins >= 2);
  for (const s of usable) { const o = el("option", s.path + (s.names.length ? ` (${s.names.slice(0, 2).join(", ")})` : "") + (s.pins === null ? " · facts not read yet" : ` · ${s.pins} pins`)); o.value = s.path; sel.append(o); }
  if (usable.length) { t1.append(sel, btn("Draw it", act(() => partJob("/api/parts/draw", { path: sel.value })))); r1.append(l1, t1); }
  else r1.append(el("p", "To have the AI draw a symbol, first add the part's datasheet on the Datasheets page.", "hint"));
  // 2: LCSC
  const r2 = el("div"), t2 = el("div", undefined, "tools"), code = el("input"); code.id = "pt-lcsc"; code.placeholder = "C25804"; code.maxLength = 20;
  const l2 = el("label", "Get a part from LCSC by its number (JLCPCB's parts)"); l2.htmlFor = code.id;
  const lc = act(() => code.value.trim() && partJob("/api/parts/lcsc", { code: code.value.trim() }));
  code.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); lc(); } });
  t2.append(code, btn("Get it", lc)); r2.append(l2, t2, el("small", "Only the part number goes online, to EasyEDA, through the check helper. Its symbols and footprints are made by EasyEDA's users, so check them.", "hint"));
  // 3: a downloaded zip
  const r3 = el("div");
  r3.append(btn("Import a downloaded zip", () => $("pick-parts").click()),
    el("p", `Download the KiCad version of a part from SnapMagic (SnapEDA), Ultra Librarian or Mouser, signing in there yourself, then import the zip here. Whole KiCad libraries (.kicad_sym files and .pretty folders) can also be copied into ${d.folder}; then press Index the library.`, "hint"));
  add.append(r1, r2, r3); box.append(add);
  if (!d.list.length) return;
  box.append(el("h4", `Added parts (${d.list.length})`));
  for (const x of d.list) {
    const row = el("div", undefined, "part-row"), c = x.check;
    row.append(el("strong", x.lib_id), el("small", ` · ${x.source}` + (x.lcsc ? ` ${x.lcsc}` : "") + (x.file ? ` · ${x.file}` : "") + ` · footprint: ${x.footprint || "none"}`, "hint"));
    if (c.ok) row.append(el("div", "Checked: every pin has its pad" + (c.datasheet ? ` and matches ${c.datasheet}` : "") + ".", "ok"));
    else if (c.problems.length) { const ul = el("ul", undefined, "bad"); for (const p of c.problems) ul.append(el("li", p)); row.append(ul); }
    if (c.ok && !c.datasheet) row.append(el("small", "Not compared with a datasheet: add the part's datasheet on the Datasheets page and check again.", "hint"));
    const t = el("div", undefined, "tools");
    t.append(btn("Add to the schematic", act(async () => {
      const r = await post("/api/kicad/edit", { project: name, steps: [{ do: "add", lib_id: x.lib_id }] });
      say([...r.done, ...r.problems].join(". ") + ". Connect it in KiCad, or ask the AI."); drawKicad();
    }), "small"),
    btn("Check again", act(async () => { await post("/api/parts/check", { lib_id: x.lib_id }); await drawKicad(); }), "small"),
    btn("Remove", act(async () => {
      if (!(await question({ title: `Remove ${x.lib_id}?`, text: "It is taken out of the shared library (a copy is kept in the .trash folder). Schematics that use it keep their own copy.", ok: "Remove", danger: true }))) return;
      await post("/api/parts/remove", { lib_id: x.lib_id }); await drawKicad();
    }), "small danger"));
    row.append(t); box.append(row);
  }
}

function drawProposal(box) {
  const p = kc.proposal;
  if (!p) return;
  const d = el("div", undefined, "notice proposal");
  d.append(el("h3", "The AI's proposal"), el("p", p.request ? `For: ${p.request}` : "From the documentation.", "hint"));
  const ol = el("ol"); for (const x of p.readable) ol.append(el("li", x)); d.append(ol);
  if (p.problems.length) { d.append(el("p", "Left out:", "hint")); const ul = el("ul"); for (const x of p.problems) ul.append(el("li", x)); d.append(ul); }
  const checks = p.checks || [], errors = checks.filter((x) => x.level === "error");
  if (checks.length) {
    d.append(el("h4", errors.length ? `Circuit checks: ${errors.length} error${errors.length > 1 ? "s" : ""}${checks.length > errors.length ? `, ${checks.length - errors.length} warning${checks.length - errors.length > 1 ? "s" : ""}` : ""}` : `Circuit checks: ${checks.length} warning${checks.length > 1 ? "s" : ""}`));
    const ul = el("ul", undefined, "checks circuit");
    for (const x of checks) ul.append(el("li", x.text, x.level === "error" ? "bad" : "warn"));
    d.append(ul);
  } else d.append(el("p", "Circuit checks: no shorts to ground, open inputs, one-pin nets or unclear values found. Still a draft: check it against the datasheets before building.", "hint"));
  if (p.notes) { const n = el("div", undefined, "md"); markdown("**The AI's notes:** " + p.notes, n); d.append(n); }
  const done = (x) => `Done: ${x.done.length} changes.` + (x.problems.length ? ` Not done: ${x.problems.join(" ")}` : "") + ` KiCad's check: ${x.erc.errors} errors, ${x.erc.problems.length - x.erc.errors} warnings.`;
  const t = el("div", undefined, "tools");
  if (!errors.length) t.append(btn("Apply it to the schematic", act(() => kcJob("/api/kicad/apply", {}, done)), "main"));
  else t.append(btn("Apply anyway…", act(async () => {
    if (!(await question({ title: "Apply a circuit with errors?", text: `The checks found ${errors.length} error${errors.length > 1 ? "s" : ""}, such as: ${errors[0].text} The schematic will have them until you fix them in KiCad (Undo takes the change back).`, ok: "Apply anyway", danger: true }))) return;
    await kcJob("/api/kicad/apply", { anyway: true }, done);
  })));
  t.append(btn("Discard it", act(async () => { await post("/api/kicad/discard", { project: cur.card.name }); drawKicad(); })));
  d.append(t); box.append(d);
}

// ---------- how far a job is: a bar with percent, the time, and for pictures the picture as it grows
function progressBox() {
  const box = el("div", undefined, "work"), bar = el("progress"), text = el("p"), img = el("img"), note = el("small", "A rough preview. It sharpens with each step.", "hint");
  box.hidden = img.hidden = note.hidden = true; bar.max = 100; img.alt = "The picture so far"; text.setAttribute("role", "status");
  box.append(bar, text, img, note);
  const start = Date.now(), clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  let first = null;  // when the real work began: loading says nothing about how long the rest takes
  return { box, show(j) {
    box.hidden = false;
    const p = j.pct, now = Date.now();
    if (p == null) bar.removeAttribute("value"); else bar.value = p;
    if (p >= 10 && !first) first = { at: now, p };
    const left = first && p > first.p && p < 100 ? ((now - first.at) / (p - first.p)) * (100 - p) / 1000 : 0;
    text.textContent = (p == null ? "" : `${p} % · `) + `${j.step} · ${clock((now - start) / 1000)}` + (left > 2 ? ` · about ${clock(left)} left` : "");
    if (j.preview) { img.src = "data:image/png;base64," + j.preview; img.hidden = note.hidden = false; }
  }, end() { box.hidden = true; } };
}
// a choice kept for this project
function choiceRow(label, what, value, options) {
  const l = el("label", undefined, "pick"), s = el("select");
  for (const [v, t, off] of options) { const o = el("option", t); o.value = v; o.disabled = !!off; s.append(o); }
  s.value = value;
  if (s.selectedIndex < 0) s.value = "";
  s.onchange = act(async () => { await post("/api/choices", { project: cur.card.name, [what]: s.value }); say("Saved for this project."); });
  l.append(el("span", label), s);
  return l;
}
const textModels = (c, what) => [["", c.usual[what] ? `As in Settings: ${c.usual[what]}` : "As in Settings"], ...c.models.map((m) => [m, m])];

// ---------- 3D models: the AI writes OpenSCAD code, or TripoSR makes a shape from a picture
let cadOpen = "", view3d = null;

async function cadJob(path, body, after, prog) {
  const j = await waitJob(await startJob(path, { project: cur.card.name, ...body }), (x) => (prog ? prog.show(x) : say(x.step)));
  prog?.end();
  if (!j) return null;
  if (j.state === "failed") say(j.error, true);
  else say(after ? after(j.result) : "Done.");
  await refresh(); await drawCad();
  return j.state === "done" ? j.result : null;
}
const mm = (v) => v.map((x) => `${+x.toFixed(1)}`).join(" × ") + " mm";

async function drawCad() {
  const name = cur.card.name, box = $("cad");
  const d = await get("/api/cad", { project: name });
  if (tab !== "cad" || !cur || cur.card.name !== name) return;
  if (view3d) { view3d.destroy(); view3d = null; }
  box.textContent = "";
  if (!d.models.some((m) => m.name === cadOpen)) cadOpen = d.models.length ? d.models[0].name : "";

  // the models in this project
  if (d.models.length) {
    const list = el("div", undefined, "cad-list"); list.setAttribute("role", "list");
    for (const m of d.models) {
      const b = btn(m.name, () => { cadOpen = m.name; drawCad().catch((e) => say(e.message, true)); }, m.name === cadOpen ? "small on" : "small");
      b.setAttribute("aria-pressed", m.name === cadOpen); b.setAttribute("role", "listitem");
      list.append(b);
    }
    box.append(list);
  }
  if (cadOpen) await drawModel(box, name, cadOpen, d.installed);

  // a new one
  const nw = el("div", undefined, "cad-new"), byCode = el("div"), byPic = el("div"), way = el("div", undefined, "seg ways");
  const show = (w) => { byCode.hidden = w !== "code"; byPic.hidden = w === "code"; for (const b of way.children) b.setAttribute("aria-selected", b.dataset.w === w); };
  for (const [w, t] of [["code", "Exact part: AI writes CAD code"], ["picture", "Free shape: 3D from a picture"]]) {
    const b = btn(t, act(async () => { show(w); await post("/api/choices", { project: name, shape: w }); })); b.dataset.w = w; way.append(b);
  }
  way.setAttribute("role", "group"); way.setAttribute("aria-label", "How the model is made");
  nw.append(el("h3", d.models.length ? "A new model" : "Make a 3D model"));
  nw.append(way, byCode, byPic); show(d.choice.shape);
  drawFromPicture(byPic, d, name);
  if (!d.installed) byCode.append(el("p", "OpenSCAD is not installed on this computer, so this way does not work yet. Install it with: sudo bash install.sh --cad", "notice"));
  byCode.append(el("p", "Describe the part with its sizes in millimetres. The AI writes OpenSCAD code, OpenSCAD makes the shape, and you can turn it around, change its sizes and export the STL. The code and the STL are kept in the project's cad folder.", "hint"));
  const n = el("input"); n.id = "cad-name"; n.maxLength = 60; n.placeholder = "enclosure";
  const nl = el("label", "Name"); nl.htmlFor = n.id;
  const q = el("textarea"); q.id = "cad-ask"; q.rows = 3; q.maxLength = 4000;
  q.placeholder = "A box for an 80 × 50 mm board: 2 mm walls, 25 mm tall inside, four M3 posts 3 mm from the corners, a USB-C cut-out on one short side, and a lid that clicks on.";
  const ql = el("label", "What should it be?"); ql.htmlFor = q.id;
  const go = btn("Make it", act(async () => {
    if (!n.value.trim() || !q.value.trim()) return say("Give a name and a description.", true);
    if (d.models.some((m) => m.name.toLowerCase() === n.value.trim().toLowerCase()) && !(await question({ title: `Change ${n.value.trim()}?`, text: "A model with this name exists. Your description is taken as a change to it.", ok: "Change it" }))) return;
    cadOpen = n.value.trim();
    await cadJob("/api/cad/make", { name: n.value.trim(), request: q.value }, (m) => `Made ${m.name}: ${mm(m.measure.size)}.`);
  }), "main");
  go.disabled = !d.installed;
  byCode.append(choiceRow("Model that writes the code", "cad", d.choice.cad, textModels(d.choice, "cad")), nl, n, ql, q, go);
  box.append(nw);
}

// a picture made smaller, as PNG
async function pngOf(url, px) {
  const img = new Image(); img.src = url; await img.decode();
  const k = Math.min(1, px / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement("canvas");
  c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/png");
}
function drawFromPicture(box, d, project) {
  box.append(el("p", "TripoSR turns one picture of an object into a 3D shape: good for figures, handles and models to look at, not for parts that must fit. The back is guessed. It runs on the processor, so it is slower than a picture.", "hint"));
  if (!d.shapes.ready) box.append(el("p", `TripoSR is not installed${d.shapes.missing && d.shapes.missing !== "TripoSR" ? ` (${d.shapes.missing})` : ""}. Install it on this computer with: sudo bash install.sh --shapes`, "notice"));
  const n = el("input"), nl = el("label", "Name"), side = el("input"), sl = el("label", "Longest side (mm)"), det = el("select"), dl = el("label", "Detail");
  n.id = "shp-name"; n.maxLength = 60; n.placeholder = "figure"; nl.htmlFor = n.id;
  side.id = "shp-side"; side.type = "number"; side.min = 5; side.max = 1000; side.value = 100; sl.htmlFor = side.id;
  det.id = "shp-detail"; dl.htmlFor = det.id;
  for (const [v, t] of [["fine", "Fine"], ["quick", "Quick, uses less memory"]]) { const o = el("option", t); o.value = v; det.append(o); }
  const pic = el("img", undefined, "shp-pic"), file = el("input"), from = el("select"), prog = progressBox();
  let png = "", note = "";
  const set = act(async (url, what) => { png = await pngOf(url, 768); note = what; pic.src = png; pic.hidden = false; });
  pic.hidden = true; pic.alt = "The picture the shape is made from";
  file.type = "file"; file.accept = "image/png,image/jpeg,image/webp"; file.setAttribute("aria-label", "A picture from this computer");
  file.onchange = async () => { const f = file.files[0]; if (!f) return; const u = URL.createObjectURL(f); from.value = ""; await set(u, "From the picture " + f.name); URL.revokeObjectURL(u); };
  from.setAttribute("aria-label", "A picture from the Art tab");
  from.append(Object.assign(el("option", "Or a picture from the Art tab…"), { value: "" }));
  get("/api/art", { project }).then((a) => { for (const x of a.items.filter((i) => i.name.endsWith(".png"))) { const o = el("option", x.name); o.value = x.name; o.item = x; from.append(o); } }).catch(() => {});
  from.onchange = act(async () => { const o = from.selectedOptions[0]; if (!o.item) return; file.value = ""; await set(await artUrl(project, o.item), "From " + o.value); });
  const src = el("div", undefined, "tools"); src.append(file, from);
  const row = el("div", undefined, "pick3"), cell = (l, i) => { const c = el("div"); c.append(l, i); row.append(c); };
  cell(nl, n); cell(sl, side); cell(dl, det);
  const go = btn("Make the shape", act(async () => {
    if (!n.value.trim()) return say("Give the model a name.", true);
    if (!png) return say("Choose a picture first.", true);
    if (d.models.some((m) => m.name.toLowerCase() === n.value.trim().toLowerCase()) && !(await question({ title: `Replace ${n.value.trim()}?`, text: "A model with this name exists. A shape made from a picture is replaced; a model made with code is kept.", ok: "Replace it" }))) return;
    const nm = n.value.trim(); go.disabled = true;
    const r = await cadJob("/api/cad/picture", { name: nm, picture: png, longest: +side.value || 100, detail: det.value, note }, (m) => `Made ${m.name}: ${mm(m.measure.size)}.`, prog).finally(() => { go.disabled = false; });
    if (r) { cadOpen = nm; await drawCad(); }
  }), "main");
  go.disabled = !d.shapes.ready;
  box.append(el("p", "Use a picture of one object, whole, on a plain background, seen a little from above.", "hint"), src, pic, row, go, prog.box);
}

async function drawModel(box, project, name, installed) {
  const m = await get("/api/cad/model", { project, name });
  const sec = el("section", undefined, "cad-model");
  sec.append(el("h3", m.name));
  if (m.request) sec.append(el("p", "Asked for: " + m.request, "hint"));
  if (m.history && m.history.length > 1) sec.append(el("p", "Changes: " + m.history.slice(1).map((h) => h.ask).join(" · "), "hint"));
  // the viewer
  const wrap = el("div", undefined, "cad-view"), cv = el("canvas");
  cv.tabIndex = 0; cv.setAttribute("role", "img");
  cv.setAttribute("aria-label", `3D view of ${m.name}` + (m.measure ? `, ${mm(m.measure.size)}` : "") + ". Drag or use the arrow keys to turn it, scroll or + and − to zoom, double-click or 0 to reset.");
  wrap.append(cv); sec.append(wrap);
  if (m.measure) {
    const x = m.measure;
    sec.append(el("p", `Size ${mm(x.size)} · ${x.volume} cm³ (about ${Math.round(x.volume * 1.24)} g of PLA if solid) · ${x.triangles} triangles · ` + (x.closed ? "closed surface" : `${x.open_edges} open edges`), "hint"));
    sec.append(el("small", "Drag to turn it, scroll to zoom, double-click to reset. The grid is 10 mm.", "hint"));
  }
  if (m.has_stl) {
    const rt = el("div", undefined, "tools cad-render"), colour = el("input"), cl = el("label", "Colour"), bg = el("select"), grid = el("input"), gl2 = el("label", "Grid");
    colour.type = "color"; colour.id = "cad-colour"; colour.value = cadColour; cl.htmlFor = colour.id;
    colour.oninput = () => { cadColour = colour.value; if (view3d && view3d.colour) view3d.colour(colour.value); };
    for (const [v, t] of [["white", "White background"], ["dark", "Dark background"], ["clear", "No background"]]) { const o = el("option", t); o.value = v; bg.append(o); }
    bg.setAttribute("aria-label", "Background for the picture");
    grid.type = "checkbox"; grid.id = "cad-grid"; gl2.htmlFor = grid.id;
    const shot = () => view3d && view3d.snapshot ? view3d.snapshot(bg.value, grid.checked) : "";
    rt.append(cl, colour, bg, grid, gl2,
      btn("Save as a picture", act(async () => {
        const png = shot(); if (!png) return;
        const r = await post("/api/art/render", { project, png, source: `3D model ${name}` });
        say(`Saved ${r.name} in the project's art folder.`); await refresh();
      }), "small"),
      btn("Make it look real…", () => { artStart = { png: shot(), from: name }; setTab("art"); }, "small"));
    sec.append(rt);
  }
  if (m.stale) sec.append(el("p", "The code changed since the STL was made (it was edited in the Files tab).", "notice"));
  const warn = [...(m.checks || []), ...(m.warnings || [])];
  if (warn.length) { const ul = el("ul", undefined, "checks circuit"); for (const w of warn) ul.append(el("li", w, "warn")); sec.append(ul); }
  if (m.notes) { const n = el("div", undefined, "md"); markdown("**The AI's notes:** " + m.notes, n); sec.append(n); }

  const t = el("div", undefined, "tools");
  if (m.has_stl) t.append(btn("Export STL", act(async () => {
    const blob = await (await call("/api/cad/stl?" + new URLSearchParams({ project, name }))).blob();
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${name}.stl`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }), "main"));
  if (installed && m.stale) t.append(btn("Make the STL from the code", act(() => cadJob("/api/cad/code", { name, code: m.code }, () => "Made the STL from the code."))));
  t.append(btn("Delete", act(async () => {
    if (!(await question({ title: `Delete ${name}?`, text: "The code is kept in the project's .eng/versions folder; the STL is deleted.", ok: "Delete", danger: true }))) return;
    await post("/api/cad/remove", { project, name }); cadOpen = ""; await refresh(); await drawCad();
  }), "danger"));
  sec.append(t);

  if (installed && !m.from_picture) {
    // sizes: no AI needed
    if (m.params.length) {
      const f = el("form", undefined, "cad-params"); f.append(el("h4", "Sizes and options"));
      const grid = el("div", undefined, "grid");
      for (const p of m.params) {
        const id = "cp-" + p.name, l = el("label", p.name + (p.note ? ` · ${p.note}` : "")); l.htmlFor = id;
        let i;
        if (p.kind === "switch") { i = el("input"); i.type = "checkbox"; i.checked = p.value === "true"; }
        else { i = el("input"); i.value = p.value; i.inputMode = p.kind === "number" ? "decimal" : "text"; i.maxLength = 80; }
        i.id = id; i.dataset.name = p.name; i.dataset.kind = p.kind;
        const row = el("div"); row.append(l, i); grid.append(row);
      }
      f.append(grid, el("small", "Changing these runs OpenSCAD again; the AI is not asked.", "hint"));
      const run = act(async () => {
        const values = {};
        for (const i of grid.querySelectorAll("input")) values[i.dataset.name] = i.dataset.kind === "switch" ? i.checked : i.value;
        await cadJob("/api/cad/params", { name, values }, (r) => `Made it again: ${mm(r.measure.size)}.`);
      });
      const go = el("button", "Make it with these sizes"); go.type = "submit";
      f.onsubmit = (ev) => { ev.preventDefault(); run(); };
      f.append(go); sec.append(f);
    }
    // a change by the AI
    const c = el("div", undefined, "cad-change"), q = el("textarea"); q.id = "cad-change"; q.rows = 2; q.maxLength = 4000;
    q.placeholder = "Make it 2 mm wider and add four M3 holes in the bottom.";
    const ql = el("label", "Ask the AI for a change"); ql.htmlFor = q.id;
    c.append(ql, q, btn("Change it", act(async () => {
      if (!q.value.trim()) return;
      await cadJob("/api/cad/make", { name, request: q.value }, (r) => `Changed: ${mm(r.measure.size)}.`);
    })));
    sec.append(c);
    // the code
    const det = el("details"), sum = el("summary", "The OpenSCAD code"), code = el("textarea", undefined, "code");
    code.value = m.code; code.rows = 18; code.spellcheck = false; code.setAttribute("aria-label", "OpenSCAD code");
    det.append(sum, code, btn("Make it from this code", act(() => cadJob("/api/cad/code", { name, code: code.value }, (r) => `Made it from the code: ${mm(r.measure.size)}.`))));
    sec.append(det);
  }
  box.append(sec);
  if (m.has_stl) {
    const buf = await (await call("/api/cad/stl?" + new URLSearchParams({ project, name }))).arrayBuffer();
    if (cadOpen === name && tab === "cad") { if (view3d) view3d.destroy(); view3d = stlViewer(cv, buf); view3d.colour && view3d.colour(cadColour); }
  } else wrap.append(el("p", "No STL yet.", "hint"));
}

let cadColour = "#6ba8f2", artStart = null;
// A small WebGL viewer for binary STL files: drag to turn, wheel to zoom, Z is up (as in OpenSCAD and slicers).
function stlViewer(canvas, buf) {
  const gl = canvas.getContext("webgl", { antialias: true });
  if (!gl) { canvas.replaceWith(el("p", "This browser cannot show 3D (WebGL is off). Export the STL and open it in a slicer.", "hint")); return { destroy() {} }; }
  const dv = new DataView(buf), n = buf.byteLength >= 84 ? dv.getUint32(80, true) : 0;
  const pos = new Float32Array(n * 9), nor = new Float32Array(n * 9);
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < n; i++) {
    const o = 84 + i * 50 + 12, v = [];
    for (let k = 0; k < 9; k++) { const x = dv.getFloat32(o + k * 4, true); pos[i * 9 + k] = x; v.push(x); lo[k % 3] = Math.min(lo[k % 3], x); hi[k % 3] = Math.max(hi[k % 3], x); }
    const ax = v[3] - v[0], ay = v[4] - v[1], az = v[5] - v[2], bx = v[6] - v[0], by = v[7] - v[1], bz = v[8] - v[2];
    let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx; const l = Math.hypot(nx, ny, nz) || 1;
    nx /= l; ny /= l; nz /= l;
    for (let k = 0; k < 3; k++) { nor[i * 9 + k * 3] = nx; nor[i * 9 + k * 3 + 1] = ny; nor[i * 9 + k * 3 + 2] = nz; }
  }
  if (!n) { lo.fill(0); hi.fill(1); }
  const c = [0, 1, 2].map((k) => (lo[k] + hi[k]) / 2), r = Math.max(1, Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2);
  // a 10 mm grid under the model
  const g = [], step = 10, gx0 = Math.floor((lo[0] - r * 0.3) / step) * step, gx1 = Math.ceil((hi[0] + r * 0.3) / step) * step;
  const gy0 = Math.floor((lo[1] - r * 0.3) / step) * step, gy1 = Math.ceil((hi[1] + r * 0.3) / step) * step, gz = lo[2] - 0.01;
  for (let x = gx0; x <= gx1 + 1e-6; x += step) g.push(x, gy0, gz, x, gy1, gz);
  for (let y = gy0; y <= gy1 + 1e-6; y += step) g.push(gx0, y, gz, gx1, y, gz);
  const shader = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const program = (vs, fs) => { const p = gl.createProgram(); gl.attachShader(p, shader(gl.VERTEX_SHADER, vs)); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p); return p; };
  const solid = program("attribute vec3 p; attribute vec3 q; uniform mat4 m; uniform mat4 v; varying vec3 nn; void main(){ nn = (v * vec4(q, 0.0)).xyz; gl_Position = m * vec4(p, 1.0); }",
    "precision mediump float; uniform vec3 base; varying vec3 nn; void main(){ vec3 n = normalize(nn); if (!gl_FrontFacing) n = -n; float d = max(dot(n, normalize(vec3(0.4, 0.5, 0.8))), 0.0); float b = max(dot(n, normalize(vec3(-0.6, -0.2, 0.3))), 0.0); vec3 h = normalize(normalize(vec3(0.4, 0.5, 0.8)) + vec3(0.0, 0.0, 1.0)); float sp = pow(max(dot(n, h), 0.0), 40.0) * 0.25; vec3 col = base * (0.28 + 0.62 * d + 0.18 * b) + vec3(sp); gl_FragColor = vec4(col, 1.0); }");
  const flat = program("attribute vec3 p; uniform mat4 m; void main(){ gl_Position = m * vec4(p, 1.0); }",
    "precision mediump float; uniform vec4 k; void main(){ gl_FragColor = k; }");
  const buffer = (data) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return b; };
  const bp = buffer(pos), bn = buffer(nor), bg = buffer(new Float32Array(g));
  const mul = (a, b) => { const o = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; };
  const rotX = (t) => new Float32Array([1, 0, 0, 0, 0, Math.cos(t), Math.sin(t), 0, 0, -Math.sin(t), Math.cos(t), 0, 0, 0, 0, 1]);
  const rotZ = (t) => new Float32Array([Math.cos(t), Math.sin(t), 0, 0, -Math.sin(t), Math.cos(t), 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  const move = (x, y, z) => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]);
  const persp = (f, a, near, far) => { const t = 1 / Math.tan(f / 2); return new Float32Array([t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]); };
  const home = { yaw: -0.6, pitch: 1.05, zoom: 1 };
  let { yaw, pitch, zoom } = home, frame = 0, drag = null, alive = true, base = [0.42, 0.66, 0.95], look = null;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  function draw(size) {
    frame = 0;
    if (!alive) return;
    const w = size ? size[0] : Math.round(canvas.clientWidth * devicePixelRatio), h = size ? size[1] : Math.round(canvas.clientHeight * devicePixelRatio);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    const bgc = look ? look.bg : (dark ? [0.07, 0.08, 0.11, 1] : [0.95, 0.96, 0.98, 1]);
    gl.clearColor(...bgc); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST);
    const dist = r * 3.2 / zoom;
    const view = mul(move(0, 0, -dist), mul(rotX(-pitch), mul(rotZ(yaw), move(-c[0], -c[1], -c[2]))));
    const mvp = mul(persp(0.6, w / Math.max(1, h), dist / 50, dist + r * 4), view);
    gl.useProgram(flat);
    gl.uniformMatrix4fv(gl.getUniformLocation(flat, "m"), false, mvp);
    gl.uniform4fv(gl.getUniformLocation(flat, "k"), dark ? [0.35, 0.38, 0.45, 1] : [0.75, 0.78, 0.84, 1]);
    const fp = gl.getAttribLocation(flat, "p"); gl.bindBuffer(gl.ARRAY_BUFFER, bg); gl.enableVertexAttribArray(fp); gl.vertexAttribPointer(fp, 3, gl.FLOAT, false, 0, 0);
    if (!look || look.grid) gl.drawArrays(gl.LINES, 0, g.length / 3);
    gl.disableVertexAttribArray(fp);
    gl.useProgram(solid);
    gl.uniform3fv(gl.getUniformLocation(solid, "base"), base);
    gl.uniformMatrix4fv(gl.getUniformLocation(solid, "m"), false, mvp); gl.uniformMatrix4fv(gl.getUniformLocation(solid, "v"), false, view);
    const sp = gl.getAttribLocation(solid, "p"), sq = gl.getAttribLocation(solid, "q");
    gl.bindBuffer(gl.ARRAY_BUFFER, bp); gl.enableVertexAttribArray(sp); gl.vertexAttribPointer(sp, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, bn); gl.enableVertexAttribArray(sq); gl.vertexAttribPointer(sq, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, n * 3); gl.disableVertexAttribArray(sp); gl.disableVertexAttribArray(sq);
  }
  const later = () => { if (!frame) frame = requestAnimationFrame(() => draw()); };
  const turn = (dx, dy) => { yaw += dx; pitch = Math.min(Math.PI, Math.max(0, pitch + dy)); later(); };
  const zoomBy = (f) => { zoom = Math.min(20, Math.max(0.2, zoom * f)); later(); };
  canvas.onpointerdown = (e) => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => { if (!drag) return; turn((e.clientX - drag[0]) * 0.01, -(e.clientY - drag[1]) * 0.01); drag = [e.clientX, e.clientY]; };
  canvas.onpointerup = canvas.onpointercancel = () => { drag = null; };
  canvas.onwheel = (e) => { e.preventDefault(); zoomBy(e.deltaY < 0 ? 1.12 : 1 / 1.12); };
  canvas.ondblclick = () => { ({ yaw, pitch, zoom } = home); later(); };
  canvas.onkeydown = (e) => {
    const k = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, 0.12], ArrowDown: [0, -0.12] }[e.key];
    if (k) { e.preventDefault(); turn(...k); }
    else if (e.key === "+" || e.key === "=") zoomBy(1.15);
    else if (e.key === "-") zoomBy(1 / 1.15);
    else if (e.key === "0") { ({ yaw, pitch, zoom } = home); later(); }
  };
  const ro = new ResizeObserver(later); ro.observe(canvas);
  later();
  const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255);
  return {
    colour(c) { base = hex(c); later(); },
    // a picture of the view as it is now: background "white", "dark" or "clear", 1024 px on its long side
    snapshot(bg, grid) {
      look = { bg: bg === "clear" ? [0, 0, 0, 0] : bg === "dark" ? [0.07, 0.08, 0.11, 1] : [1, 1, 1, 1], grid };
      const a = canvas.clientWidth / Math.max(1, canvas.clientHeight), w = a >= 1 ? 1024 : Math.round(1024 * a), h = a >= 1 ? Math.round(1024 / a) : 1024;
      draw([w, h]);
      const url = canvas.toDataURL("image/png");
      look = null; draw();
      return url;
    },
    destroy() { alive = false; ro.disconnect(); if (frame) cancelAnimationFrame(frame); const x = gl.getExtension("WEBGL_lose_context"); if (x) x.loseContext(); } };
}

// ---------- firmware: the AI writes the code, PlatformIO builds and uploads it, the serial port shows what it does
let fwPorts = null, fwPort = "";

async function fwJob(path, body, log, after) {
  log.hidden = false; log.textContent = "";
  const j = await waitJob(await startJob(path, { project: cur.card.name, ...body }), (x) => { say(x.step); if (x.partial) { log.textContent = x.partial; log.scrollTop = log.scrollHeight; } });
  if (!j) return null;
  if (j.state === "failed") say(j.error, true);
  else say(after ? after(j.result) : "Done.");
  await refresh(); await drawFw();
  return j.state === "done" ? j.result : null;
}

async function drawFw() {
  const name = cur.card.name, box = $("fw");
  const d = await get("/api/fw", { project: name });
  if (tab !== "fw" || !cur || cur.card.name !== name) return;
  box.textContent = "";
  if (!d.installed) box.append(el("p", "PlatformIO is not installed on this computer, so firmware cannot be built yet. Install it with: sudo bash install.sh --firmware (or --firmware=esp32,stm32 for some chip families only).", "notice"));
  const log = el("pre", undefined, "fw-log"); log.hidden = true; log.setAttribute("aria-live", "polite"); log.setAttribute("aria-label", "Output");

  // the board
  const bsec = el("section"); bsec.append(el("h3", "The board"));
  const bt = el("div", undefined, "tools"), sel = el("select"); sel.id = "fw-board"; sel.setAttribute("aria-label", "Board");
  if (!d.board) { const o = el("option", "Choose the board…"); o.value = ""; sel.append(o); }
  for (const b of d.boards) { const o = el("option", b.name + (d.installed && !b.ready ? ` (tools not installed: --firmware=${b.family})` : "")); o.value = b.id; o.selected = b.id === d.board; sel.append(o); }
  const cur3 = d.boards.find((b) => b.id === (d.board || sel.value));
  const fwk = el("select"); fwk.id = "fw-framework"; fwk.setAttribute("aria-label", "Framework");
  const upl = el("select"); upl.id = "fw-upload"; upl.setAttribute("aria-label", "Upload with");
  const fill = (b) => {
    fwk.textContent = ""; upl.textContent = "";
    if (!b) return;
    for (const f of b.frameworks) { const o = el("option", f === "espidf" ? "ESP-IDF (C)" : "Arduino (C++)"); o.value = f; o.selected = f === d.framework; fwk.append(o); }
    for (const [u, t] of b.uploads) { const o = el("option", "Upload: " + t); o.value = u; o.selected = u === d.upload; upl.append(o); }
  };
  fill(cur3);
  sel.onchange = () => fill(d.boards.find((b) => b.id === sel.value));
  bt.append(sel, fwk, upl, btn(d.board ? "Change" : "Use this board", act(async () => {
    if (!sel.value) return say("Choose the board.", true);
    await post("/api/fw/setup", { project: name, board: sel.value, framework: fwk.value, upload: upl.value });
    say("The board is set. Its PlatformIO project is in the firmware folder."); await refresh(); await drawFw();
  })));
  bsec.append(bt);
  if (!d.board) { bsec.append(el("p", "The firmware folder becomes a PlatformIO project for this board. You can also open it in VS Code with PlatformIO.", "hint")); box.append(bsec); return; }
  box.append(bsec);

  // the AI writes it
  const w = el("section", undefined, "cad-change"), q = el("textarea"); q.id = "fw-ask"; q.rows = 3; q.maxLength = 4000;
  q.placeholder = d.history.length ? "Blink the LED twice as fast, and print the battery voltage every second." : "Read the battery voltage on the BAT_SENSE pin every second, print it, and light the LED below 3.5 V.";
  const ql = el("label", d.history.length ? "Ask the AI for a change" : "What should the firmware do?"); ql.htmlFor = q.id;
  w.append(ql, q, el("small", "The AI sees the project's documents and the microcontroller's connections on the schematic. Its code is built; build errors go back to it, up to three tries.", "hint"),
    btn(d.history.length ? "Change it" : "Write it", act(async () => {
      if (!q.value.trim()) return;
      await fwJob("/api/fw/write", { request: q.value }, log, (r) => r.build && r.build.ok ? `Written and built${r.tries > 1 ? ` (in ${r.tries} tries)` : ""}.` : "The code does not build yet: see the errors below.");
    }), "main"));
  if (d.installed) box.append(w);
  if (d.notes) { const n = el("div", undefined, "md"); markdown("**The AI's notes:** " + d.notes, n); box.append(n); }

  // the code
  const det = el("details"), code = el("textarea", undefined, "code");
  det.open = !d.history.length && !!d.build;
  code.value = d.code; code.rows = 22; code.spellcheck = false; code.setAttribute("aria-label", d.main);
  det.append(el("summary", `The code: ${d.main}` + (d.files.length > 1 ? ` (and ${d.files.length - 1} more file${d.files.length > 2 ? "s" : ""} in the firmware folder)` : "")), code,
    btn("Save and build", act(() => fwJob("/api/fw/code", { code: code.value }, log, (r) => r.ok ? "Saved and built." : "Saved; it does not build: see the errors."))));
  box.append(det);

  // build
  const b = d.build, bs = el("section");
  bs.append(el("h3", "Build"));
  const tb = el("div", undefined, "tools");
  if (d.installed) tb.append(btn("Build", act(() => fwJob("/api/fw/build", {}, log, (r) => r.ok ? "Built." : "It does not build: see the errors."))));
  bs.append(tb, log);
  if (b) {
    bs.append(el("p", (b.ok ? "Built " : "Failed ") + when(b.time) + ".", b.ok ? "ok" : "bad"));
    for (const [k, v] of Object.entries(b.sizes || {})) {
      const row = el("div", undefined, "fw-size"), m = el("meter"); m.min = 0; m.max = 100; m.high = 90; m.optimum = 30; m.value = v.percent;
      m.setAttribute("aria-label", k === "ram" ? "RAM" : "Flash");
      row.append(el("span", k === "ram" ? "RAM" : "Flash"), m, el("small", `${v.percent}% · ${Math.round(v.used / 1024)} of ${Math.round(v.total / 1024)} KB`, "hint"));
      bs.append(row);
    }
    if (b.errors.length) {
      const ul = el("ul", undefined, "checks circuit");
      for (const e of b.errors) ul.append(el("li", (e.file ? `${e.file}:${e.line}: ` : "") + e.text, "bad"));
      bs.append(ul, btn("Ask the AI about these errors", () => askChat("The firmware build fails with:\n" + b.errors.slice(0, 5).map((e) => `${e.file}:${e.line}: ${e.text}`).join("\n") + "\nWhy, and how do I fix it?"), "small"));
    }
    const ch = b.checks || [];
    if (ch.length) {
      bs.append(el("h4", "Checks"));
      const ul = el("ul", undefined, "checks circuit");
      for (const c of ch) ul.append(el("li", c.text, c.level === "error" ? "bad" : c.level === "warning" ? "warn" : "hint"));
      bs.append(ul);
    }
  }
  box.append(bs);

  // the board on USB
  const us = el("section"); us.append(el("h3", "Upload and watch it run"));
  const ut = el("div", undefined, "tools"), port = el("select"); port.id = "fw-port"; port.setAttribute("aria-label", "Port");
  const fillPorts = () => {
    port.textContent = "";
    const auto = el("option", "Find the port by itself"); auto.value = ""; port.append(auto);
    for (const p of fwPorts || []) { const o = el("option", p.port + (p.description ? ` · ${p.description}` : "")); o.value = p.port; port.append(o); }
    if (d.serial && d.serial.port && ![...port.options].some((o) => o.value === d.serial.port)) { const o = el("option", d.serial.port); o.value = d.serial.port; port.append(o); }
    if (fwPort && ![...port.options].some((o) => o.value === fwPort)) { const o = el("option", fwPort); o.value = fwPort; port.append(o); }
    port.value = fwPort || (d.serial ? d.serial.port : "");
  };
  fillPorts();
  port.onchange = () => { fwPort = port.value; };
  ut.append(port, btn("Look for boards", act(async () => { fwPorts = await get("/api/fw/ports"); fillPorts(); say(fwPorts.length ? `Found ${fwPorts.length} port${fwPorts.length > 1 ? "s" : ""}.` : "No board found on USB. Check the cable: some only charge.", !fwPorts.length); }), "small"));
  if (d.installed) ut.append(btn("Upload", act(async () => {
    if (!b || !b.ok) return say("Build it first.", true);
    await fwJob("/api/fw/upload", { port: port.value }, log, () => "Uploaded. Watch the serial output to see it run.");
  }), "main"));
  us.append(ut);
  const mt = el("div", undefined, "tools"), baud = el("select"), secs = el("select");
  baud.setAttribute("aria-label", "Speed"); secs.setAttribute("aria-label", "How long");
  for (const v of d.bauds) { const o = el("option", `${v} baud`); o.value = v; o.selected = v === ((d.serial && d.serial.baud) || 115200); baud.append(o); }
  for (const v of [10, 20, 60, 120, 300]) { const o = el("option", `${v} seconds`); o.value = v; o.selected = v === 20; secs.append(o); }
  mt.append(baud, secs, btn("Watch the serial output", act(async () => {
    if (!port.value) return say("Pick the port: press Look for boards.", true);
    await fwJob("/api/fw/monitor", { port: port.value, baud: +baud.value, seconds: +secs.value }, log, (r) => `Listened on ${r.port}.`);
  })));
  us.append(mt, el("small", "The port is read only while this runs (stop it with the job's Stop button). Close other serial monitors first.", "hint"));
  if (d.serial && d.serial.text) {
    us.append(el("h4", `Last serial output (${when(d.serial.time)})`), el("pre", d.serial.text.slice(-6000), "fw-log"),
      btn("Ask the AI about this output", () => askChat("The board printed this on the serial port:\n" + d.serial.text.slice(-1500) + "\nIs it working as it should? What should I check?"), "small"));
  }
  box.append(us);
  const dbox = el("section"); dbox.id = "fw-debug";
  box.append(dbox);
  await drawDebug(d);
}

// ---------- debugging: step through the code with a probe; crashes read from the serial output
let dbgTimer = 0;
async function drawDebug(fwd) {
  clearTimeout(dbgTimer);
  const name = cur.card.name, box = $("fw-debug");
  if (!box) return;
  const d = await get("/api/fw/debug", { project: name });
  if (tab !== "fw" || !cur || cur.card.name !== name || !$("fw-debug")) return;
  box.textContent = "";
  box.append(el("h3", "Debug"));
  const again = () => drawDebug(fwd).catch((e) => say(e.message, true));
  const doit = (fn) => act(async () => { await fn(); await again(); });
  const explainJob = async (what, question) => {
    const out = el("div", undefined, "md notice"); box.append(out);
    const j = await waitJob(await startJob("/api/fw/debug/explain", { project: name, what, question: question || "" }),
      (x) => { say(x.step); if (x.partial) { out.textContent = ""; markdown(x.partial, out); } });
    if (j && j.state === "failed") say(j.error, true); else if (j) say("");
    await again();
  };

  // a crash in the last serial output
  const c = d.crash;
  if (c) {
    const cs = el("div", undefined, "notice");
    cs.append(el("h4", "The board crashed: " + c.reason));
    if (c.explained) cs.append(el("p", c.explained));
    if (c.frames && c.frames.length) {
      const ol = el("ol", undefined, "dbg-frames");
      for (const f of c.frames) {
        const li = el("li"); li.append(el("strong", f.func), el("span", f.file || f.name ? ` · ${f.file || f.name}:${f.line}` : ""));
        if (f.code) li.append(el("code", f.code));
        if (!f.file) li.className = "hint";
        ol.append(li);
      }
      cs.append(el("p", "Where it was (the latest call first):", "hint"), ol);
      if (c.stale) cs.append(el("p", "The code was built again after this upload, so these lines may not match what ran. Upload, crash it again, and read it again.", "warn"));
    } else if (c.addresses.length) cs.append(el("p", "The backtrace could not be turned into lines: build the firmware that crashed, then look again.", "hint"));
    cs.append(btn("Ask the AI about the crash", act(() => explainJob("crash")), "small"));
    box.append(cs);
  }

  if (!d.probes.length) {
    box.append(el("p", "Step-by-step debugging needs a debug probe, and is not set up here for this board. Use the serial output: print what the code does, and crashes are read from it.", "hint"));
    if (d.explained) { const n = el("div", undefined, "md"); markdown(d.explained.text, n); box.append(n); }
    return;
  }
  const s = d.session, live = s && s.state !== "ended";
  // the probe
  const pt = el("div", undefined, "tools"), ps = el("select"); ps.setAttribute("aria-label", "Debug probe");
  for (const [k, t] of d.probes) { const o = el("option", "Probe: " + t); o.value = k; o.selected = k === (d.probe || d.probes[0][0]); ps.append(o); }
  ps.disabled = !!live;
  ps.onchange = doit(() => post("/api/fw/debug/probe", { project: name, probe: ps.value }));
  pt.append(ps);
  if (!live) pt.append(btn("Start debugging", act(async () => {
    if (d.elsewhere) return say(`Debugging is running for ${d.elsewhere}. Stop it there first.`, true);
    const log = el("pre", undefined, "fw-log"); box.append(log);
    const j = await waitJob(await startJob("/api/fw/debug/start", { project: name }), (x) => { say(x.step); if (x.partial) { log.textContent = x.partial; log.scrollTop = log.scrollHeight; } });
    if (j && j.state === "failed") say(j.error, true);
    else if (j) say(j.result.problems && j.result.problems.length ? "Started; some breakpoints were not set: " + j.result.problems.join("; ") : "Stopped at the start of the program. Set breakpoints by clicking line numbers, then Continue.", !!(j.result.problems || []).length);
    await again();
  }), "main"));
  box.append(pt);
  const wire = d.wiring[ps.value];
  if (wire) box.append(el("small", "Wiring: " + wire, "hint"));
  box.append(el("small", ` This chip has ${d.limit} breakpoints. Debugging loads a slower debug build; upload again afterwards.`, "hint"));

  // where it is
  const at = s && s.at, top = at && at.frames.find((f) => f.file);
  if (live) {
    const st = el("p", undefined, "dbg-state");
    if (s.state === "running") st.append(el("strong", "Running…"));
    else if (s.state === "starting") st.append(el("strong", "Starting…"));
    else st.append(el("strong", "Stopped"), el("span", (s.frame ? ` in ${s.frame.func} at ${s.frame.file || s.frame.name}:${s.frame.line}` : "") + (s.reason ? ` (${s.reason.replace(/-/g, " ")}${s.signal ? ": " + s.signal : ""})` : "")));
    const ct = el("div", undefined, "tools dbg-controls"), stopped = s.state === "stopped";
    const step = (what, label, key) => { const b = btn(label, doit(() => post("/api/fw/debug/act", { project: name, what })), "small"); b.disabled = !stopped; if (key) b.title = key; return b; };
    const pause = btn("Pause", doit(() => post("/api/fw/debug/act", { project: name, what: "pause" })), "small"); pause.disabled = s.state !== "running";
    ct.append(step("continue", "Continue"), pause, step("next", "Step over"), step("step", "Step into"), step("finish", "Step out"),
      btn("Stop debugging", doit(() => post("/api/fw/debug/act", { project: name, what: "end" })), "small danger"));
    box.append(st, ct);
  } else if (s && s.state === "ended" && s.log.length) {
    box.append(el("p", "The debugger has ended.", "hint"));
  }

  // the code, with breakpoints in the line numbers
  if (fwd.code) {
    const lines = fwd.code.split("\n").slice(0, 3000), list = el("ol", undefined, "dbg-code");
    list.setAttribute("aria-label", `${fwd.main}: press a line number to set or remove a breakpoint`);
    const marks = new Set(d.breakpoints.filter((b) => b.file === fwd.main).map((b) => b.line));
    lines.forEach((text, i) => {
      const n = i + 1, li = el("li"), g = btn(String(n), doit(() => post("/api/fw/debug/break", { project: name, file: fwd.main, line: n })), "gutter");
      g.setAttribute("aria-label", `${marks.has(n) ? "Remove the breakpoint at" : "Set a breakpoint at"} line ${n}`); g.setAttribute("aria-pressed", marks.has(n));
      if (marks.has(n)) li.classList.add("bp");
      if (top && top.file === fwd.main && top.line === n && s.state === "stopped") { li.classList.add("here"); li.setAttribute("aria-current", "step"); }
      li.append(g, el("code", text || " "));
      list.append(li);
    });
    const det = el("details"); det.open = true;
    det.append(el("summary", `${fwd.main} · breakpoints: ${d.breakpoints.length ? d.breakpoints.map((b) => `${b.file === fwd.main ? "" : b.file + ":"}${b.line}`).join(", ") : "none (press a line number)"}`), list);
    box.append(det);
    const here = list.querySelector(".here");
    if (here) requestAnimationFrame(() => { list.scrollTop = Math.max(0, here.offsetTop - list.clientHeight / 2); });
  }

  // the stack, the variables, the watches
  if (at) {
    const grid = el("div", undefined, "dbg-grid"), sk = el("div"), vs = el("div");
    sk.append(el("h4", "Call stack"));
    const ol = el("ol", undefined, "dbg-frames");
    for (const f of at.frames) {
      const li = el("li"), b = btn(`${f.func} · ${f.file || f.name || f.addr}${f.line ? ":" + f.line : ""}`, doit(() => post("/api/fw/debug/act", { project: name, what: "frame", level: f.level })), "link");
      if (f.level === at.level) b.setAttribute("aria-current", "true");
      if (!f.file) li.className = "hint";
      li.append(b); ol.append(li);
    }
    sk.append(ol);
    vs.append(el("h4", "Variables"));
    if (at.variables.length) {
      const t = el("table", undefined, "dbg-vars");
      for (const v of at.variables) { const tr = el("tr"); tr.append(el("td", v.name), el("td", v.value), el("td", v.type, "hint")); t.append(tr); }
      vs.append(t);
    } else vs.append(el("p", "None here.", "hint"));
    grid.append(sk, vs);
    box.append(grid);
  }
  const wf = el("form", undefined, "dbg-watch"), wi = el("input"), wl = el("label", "Watch (names, fields, indexes; separate with commas)");
  wi.id = "dbg-w"; wi.maxLength = 600; wi.value = d.watches.join(", "); wi.placeholder = "count, sensor.value, buf[0]"; wl.htmlFor = wi.id;
  const wb = btn("Watch", null, "small"); wb.type = "submit";
  wf.addEventListener("submit", (ev) => ev.preventDefault());
  wf.onsubmit = doit(() => post("/api/fw/debug/watch", { project: name, watches: wi.value.split(",").map((x) => x.trim()).filter(Boolean) }));
  wf.append(wl, el("div", undefined, "tools"));
  wf.lastChild.append(wi, wb);
  box.append(wf);
  if (at && at.watches.length) {
    const ul = el("ul", undefined, "dbg-watches");
    for (const w of at.watches) { const li = el("li"); li.append(el("code", w.expr), el("span", " = " + w.value, w.bad ? "bad" : "")); ul.append(li); }
    box.append(ul);
  }
  if (live && s.state === "stopped") box.append(btn("Ask the AI why it stopped here", act(() => explainJob("stop")), "small"));
  if (live && (s.console || s.log.length)) {
    const det = el("details"); det.append(el("summary", "What GDB and the probe said"), el("pre", (s.log.slice(-30).join("\n") + "\n" + s.console).trim(), "fw-log"));
    box.append(det);
  }
  if (d.explained) {
    const n = el("div", undefined, "md notice"); n.append(el("h4", d.explained.what === "crash" ? "The AI on the crash" : "The AI on where it stopped"));
    markdown(d.explained.text, n); box.append(n);
  }
  if (live && (s.state === "running" || s.state === "starting")) dbgTimer = setTimeout(again, 1500);
}

// ---------- Scan: photos of a part on the printed sheet, measured
let scanNow = "", scanView = "top";
const scanPics = new Map();
async function scanPic(id, n, kind) {
  const key = `${id}/${n}/${kind}`;
  if (!scanPics.has(key)) scanPics.set(key, URL.createObjectURL(await (await call("/api/scan/image?" + new URLSearchParams({ scan_id: id, n, kind }))).blob()));
  return scanPics.get(key);
}
$("go-scan").onclick = act(() => drawScan());
$("pick-scan").onchange = async () => {
  const f = $("pick-scan").files[0]; $("pick-scan").value = "";
  if (!f) return;
  const msg = $("scan-msg");
  msg.textContent = "Measuring the photo…"; msg.className = "hint";
  try {
    const q = new URLSearchParams({ view: scanView }); if (scanNow) q.set("scan_id", scanNow);
    const d = await (await call("/api/scan/photo?" + q, { method: "POST", body: f })).json();
    scanNow = d.id;
    await drawScan();
  } catch (e) { msg.textContent = e.message; msg.className = "error"; }
};
async function drawScan() {
  const d = await get("/api/scan");
  showCenter("scan"); $("eng-chat").hidden = true;
  const box = $("scan"); box.textContent = "";
  box.append(el("h2", "Scan a part"), el("p", "Print the scan sheet at actual size (100%), lay the part on it between the four squares, and photograph it from straight above with the whole sheet in the picture. The squares give true sizes: about ±0.5–1 mm with a good phone photo. A photo of the part lying on its side gives its height, or type the height.", "hint"));
  const msg = el("p", "", "hint"); msg.id = "scan-msg"; msg.setAttribute("role", "status");
  const ward = (fn) => async (...a) => { try { await fn(...a); } catch (e) { msg.textContent = e.message; msg.className = "error"; } };
  const tools = el("div", undefined, "tools");
  tools.append(btn("Get the scan sheet (PDF)", ward(async () => {
    const b = await (await call("/api/scan/sheet")).blob(), a = el("a"); a.href = URL.createObjectURL(b); a.download = "scan-sheet.pdf"; a.click();
  })));
  box.append(tools);
  if (!d.installed) { box.append(el("p", "OpenCV is not installed, so photos cannot be measured. Run the installer again: sudo bash install.sh", "error"), msg); return; }
  const s = d.scans.find((x) => x.id === scanNow);
  const add = el("div", undefined, "tools");
  add.append(btn(s ? "Add a top photo" : "New scan: top photo", () => { scanView = "top"; $("pick-scan").click(); }, "main"));
  if (s) add.append(btn("Add a side photo", () => { scanView = "side"; $("pick-scan").click(); }), btn("New scan", () => { scanNow = ""; drawScan(); }));
  box.append(add, msg);
  if (s) await drawOneScan(s, box, ward, d.cad);
  const old = d.scans.filter((x) => x.id !== scanNow);
  if (old.length) {
    box.append(el("h3", "Earlier scans"));
    const ul = el("ul", undefined, "scan-list");
    for (const x of old) {
      const li = el("li"), z = x.sizes;
      li.append(el("span", `${when(x.time)} · ${x.photos.length} photo${x.photos.length === 1 ? "" : "s"}` + (z ? ` · ${z[0]} × ${z[1]}${z[2] ? " × " + z[2] : ""} mm` : "") + (x.project ? ` · in ${x.project}` : "")),
        btn("Open", () => { scanNow = x.id; drawScan(); }, "small"),
        btn("Delete", ward(async () => { if (!(await question({ title: "Delete this scan?", text: "Its photos and sizes are removed. What was put into a project stays there.", ok: "Delete", danger: true }))) return; await post("/api/scan/remove", { scan_id: x.id }); drawScan(); }), "small"));
      ul.append(li);
    }
    box.append(ul);
  }
}
async function drawOneScan(s, box, ward, haveCad) {
  const z = s.sizes;
  box.append(el("h3", "This scan"));
  if (z) box.append(el("p", `Size: ${z[0]} × ${z[1]} mm` + (z[2] ? ` × ${z[2]} mm high` : ", height not known yet"), "scan-size"));
  for (const p of s.photos) {
    const fig = el("figure", undefined, "scan-photo"), cap = el("figcaption");
    cap.append(el("strong", `Photo ${p.n} (${p.view === "top" ? "from the top" : "on its side"})`));
    if (p.ok) {
      cap.append(el("span", ` ${p.size[0]} × ${p.size[1]} mm, about ±${p.accuracy} mm (${p.px_per_mm} pixels per mm).`));
      const img = el("img"); img.alt = `What was found in photo ${p.n}: the outline and holes`; img.src = await scanPic(s.id, p.n, "found");
      fig.append(img);
      if (p.holes.length) {
        const ul = el("ul");
        for (const h of p.holes) ul.append(el("li", `${h.round ? "Round hole" : "Opening"} about ${h.d} mm across`));
        cap.append(ul);
      }
    }
    const pr = el("ul");
    for (const q of p.problems || []) pr.append(el("li", q, p.ok ? "warning" : "error"));
    cap.append(pr, btn("Remove this photo", ward(async () => { await post("/api/scan/photo/remove", { scan_id: s.id, n: p.n }); drawScan(); }), "small"));
    fig.prepend(cap);
    box.append(fig);
  }
  const hf = el("form", undefined, "tools"), hi = el("input"), hl = el("label", "Height (mm), from calipers");
  hi.id = "scan-h"; hi.inputMode = "decimal"; hi.maxLength = 10; hi.value = s.height || ""; hl.htmlFor = hi.id;
  const hb = btn("Set the height", null); hb.type = "submit";
  hf.addEventListener("submit", (ev) => ev.preventDefault());
  hf.onsubmit = ward(async () => { await post("/api/scan/height", { scan_id: s.id, height: hi.value.trim() }); drawScan(); });
  hf.append(hl, hi, hb);
  box.append(hf);
  if (!s.photos.some((p) => p.ok)) return;
  box.append(el("h3", "Use it"));
  if (!haveCad) box.append(el("p", "OpenSCAD is not installed, so no 3D model is made: the photos and sizes still go into the project. (sudo bash install.sh --cad)", "hint"));
  else if (!z || !z[2]) box.append(el("p", "With a top photo and the height, a 3D model of the outline is made too.", "hint"));
  const f = el("form", undefined, "scan-use"), nm = el("input"), nl = el("label", "Project"), kd = el("select"), ds = el("textarea"), dl = el("label", "What is it? (for a new project)");
  nm.id = "scan-pn"; nm.maxLength = 120; nm.required = true; nm.value = s.project || ""; nl.htmlFor = nm.id;
  const projectsNow = (await get("/api/projects")).projects.map((x) => x.name);
  const list = el("datalist"); list.id = "scan-projects"; for (const n of projectsNow) list.append(el("option", n)); nm.setAttribute("list", list.id);
  for (const [k, v] of Object.entries(kinds)) { const o = el("option", v); o.value = k; kd.append(o); }
  kd.setAttribute("aria-label", "Kind of project");
  ds.id = "scan-desc"; ds.rows = 2; ds.maxLength = 4000; dl.htmlFor = ds.id;
  const go = btn("Put it in the project", null, "main"); go.type = "submit";
  f.addEventListener("submit", (ev) => ev.preventDefault());
  f.onsubmit = ward(async () => {
    const name = nm.value.trim(), isNew = !projectsNow.includes(name);
    const j = await waitJob((await post("/api/scan/project", { scan_id: s.id, project: name, new: isNew, kind: kd.value, description: ds.value })).job,
      (x) => { $("scan-msg").textContent = x.step; });
    if (!j || j.state === "failed") { $("scan-msg").textContent = j ? j.error : ""; $("scan-msg").className = "error"; return; }
    await loadProjects();
    await openProject(j.result.project);
    if (j.result.model) { setTab("cad"); say(`The 3D model ${j.result.model} was made from the scan. The photos are in sources/; press Read on the new files to have the AI describe them.`); }
    else say("The photos and sizes are in sources/." + (j.result.problem ? " The 3D model was not made: " + j.result.problem : ""), !!j.result.problem);
  });
  f.append(nl, nm, list, kd, dl, ds, go);
  box.append(f, el("p", "A new name makes a new project; the name of a project there is adds the scan to it.", "hint"));
}

// ---------- Art: logos (SVG), pictures and mockups (the image model), renders of the 3D models
$("tab-art").onclick = () => setTab("art");
const artPics = new Map();
async function artUrl(project, x) {
  const key = `${project}/${x.name}/${x.time}`;
  if (!artPics.has(key)) artPics.set(key, URL.createObjectURL(await (await call("/api/art/file?" + new URLSearchParams({ project, name: x.name }))).blob()));
  return artPics.get(key);
}
function download(url, name) { const a = el("a"); a.href = url; a.download = name; a.click(); }
async function svgToPng(url, px) {
  const img = new Image(); img.src = url; await img.decode();
  const c = document.createElement("canvas"), a = (img.naturalWidth || 512) / (img.naturalHeight || 512);
  c.width = a >= 1 ? px : Math.round(px * a); c.height = a >= 1 ? Math.round(px / a) : px;
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/png");
}
async function artJob(path, body, prog, after) {
  const j = await waitJob(await startJob(path, { project: cur.card.name, ...body }), prog.show);
  prog.end();
  if (!j) return null;
  if (j.state === "failed") say(j.error, true); else say(after(j.result));
  await refresh(); await drawArt();
  return j.state === "done" ? j.result : null;
}
let artNew = "";
function bigPicture(url, name) {
  const dl = el("dialog", undefined, "big"), im = el("img"); im.src = url; im.alt = name;
  dl.append(im, btn("Close", () => dl.close())); dl.onclose = () => dl.remove();
  document.body.append(dl); dl.showModal();
}
async function drawArt() {
  const name = cur.card.name, box = $("art");
  const d = await get("/api/art", { project: name });
  if (tab !== "art" || !cur || cur.card.name !== name) return;
  box.textContent = "";
  const lprog = progressBox(), pprog = progressBox();

  // logos
  const ls = el("section", undefined, "cad-change"), lq = el("textarea"), ll = el("label", "Logo: what should it show? (optional)"), cnt = el("select");
  lq.id = "art-logo"; lq.rows = 2; lq.maxLength = 2000; ll.htmlFor = lq.id;
  lq.placeholder = `A simple mark for ${name}: a battery and a leaf, green and dark grey, with the name under it.`;
  for (const n of [1, 2, 3]) { const o = el("option", n === 1 ? "1 logo" : `${n} logos, each a different idea`); o.value = n; cnt.append(o); }
  cnt.setAttribute("aria-label", "How many logos");
  const lt = el("div", undefined, "tools");
  lt.append(cnt, btn("Draw logos", act(() => artJob("/api/art/logo", { request: lq.value, count: +cnt.value }, lprog, (r) => `Drew ${r.made.join(", ")}.`)), "main"));
  ls.append(el("h3", "Logo"), el("p", "The AI draws the logo as SVG: sharp at any size and the name spelled right. You can download it as SVG or PNG, or edit the SVG.", "hint"), choiceRow("Model that draws logos", "logo", d.choice.logo, textModels(d.choice, "logo")), ll, lq, lt, lprog.box);
  box.append(ls);

  // pictures
  const ps = el("section", undefined, "cad-change"), pq = el("textarea"), pl = el("label", "Picture: what should it show?");
  pq.id = "art-pic"; pq.rows = 3; pq.maxLength = 2000; pl.htmlFor = pq.id;
  pq.placeholder = "The device on a wooden workbench, soft daylight, product photo.";
  ps.append(el("h3", "Pictures and mockups"));
  const im = d.images || {};
  if (!im.ready) ps.append(el("p", im.problem || `No image model is installed${im.missing ? ` (${im.missing})` : ""}. Install it on this computer with: sudo bash install.sh --images`, "notice"));
  else {
    const best = im.models.find((m) => m.ready);
    ps.append(el("p", "The chat models are set aside while a picture is made.", "hint"),
      choiceRow("Model that makes pictures", "image", d.choice.image, [["", `Automatic: ${best.label}`], ...im.models.map((m) => [m.id, `${m.label}: ${m.ready ? m.note : "not installed"}`, !m.ready])]));
  }
  const size = el("select"); size.setAttribute("aria-label", "Size");
  for (const v of d.sizes) { const o = el("option", v.replace("x", " × ") + " px"); o.value = v; size.append(o); }
  size.value = d.choice.image === "sd-turbo" ? "512x512" : "768x768";
  ps.querySelector(".pick select")?.addEventListener("change", (ev) => { size.value = ev.target.value === "sd-turbo" ? "512x512" : "768x768"; });
  const en = el("input"), enl = el("label", "Let the AI add the project's details to the description"); en.type = "checkbox"; en.checked = true; en.id = "art-enrich"; enl.htmlFor = en.id;
  const seed = el("input"), sl = el("label", "Seed (empty: new each time)"); seed.id = "art-seed"; seed.inputMode = "numeric"; seed.maxLength = 10; sl.htmlFor = seed.id;
  ps.append(pl, pq);
  let strength = null;
  if (artStart && artStart.png) {
    const st = el("div", undefined, "art-start"), th = el("img"); th.src = artStart.png; th.alt = `Starting picture: the 3D model ${artStart.from}`;
    strength = el("input"); strength.type = "range"; strength.min = 0.3; strength.max = 0.9; strength.step = 0.05; strength.value = 0.65; strength.id = "art-strength";
    const stl = el("label", "How much it may change the shape (left: keep the render, right: free)"); stl.htmlFor = strength.id;
    st.append(th, el("div"));
    st.lastChild.append(el("strong", `Starting from the 3D model ${artStart.from}`), stl, strength, btn("Do not start from it", () => { artStart = null; drawArt(); }, "small"));
    ps.append(st);
    if (!pq.value) pq.value = "A realistic product photo of this device, matte plastic, studio light, plain background.";
  }
  const pt = el("div", undefined, "tools");
  pt.append(size, btn(artStart ? "Make it look real" : "Draw the picture", act(async () => {
    if (pq.value.trim().length < 3) return say("Describe the picture.", true);
    const body = { request: pq.value, size: size.value, enrich: en.checked, seed: seed.value.trim() ? +seed.value : -1 };
    if (artStart) Object.assign(body, { start: artStart.png, strength: +strength.value });
    const r = await artJob("/api/art/picture", body, pprog, (x) => `Drew ${x.name}${x.seconds ? ` in ${x.seconds} s` : ""}.`);
    if (r) { artStart = null; artNew = r.name; await drawArt(); $("art-new")?.scrollIntoView({ block: "nearest" }); }
  }), "main"));
  const opts = el("div", undefined, "tools"); opts.append(en, enl);
  const so = el("div", undefined, "tools"); so.append(sl, seed);
  if (im.ready) ps.append(opts, so, pt);
  ps.append(el("small", "Tip: in the 3D models tab, “Make it look real…” starts a picture from a model's render, so the shape stays close to your design.", "hint"));
  ps.append(pprog.box);
  const fresh = d.items.find((x) => x.name === artNew);
  if (fresh) {  // the picture just made, large
    const f = el("figure", undefined, "art-new"), im2 = el("img"); f.id = "art-new"; im2.alt = fresh.request;
    im2.src = await artUrl(name, fresh); im2.onclick = () => bigPicture(im2.src, fresh.name);
    f.append(im2, el("figcaption", `${fresh.name}: click it to see it full size.`, "hint")); ps.append(f);
  }
  box.append(ps);

  // what the project has
  box.append(el("h3", "In this project"));
  if (!d.items.length) { box.append(el("p", "Nothing yet. Logos, pictures and saved renders are kept in the project's art folder.", "hint")); return; }
  const grid = el("div", undefined, "art-grid");
  for (const x of d.items) {
    const card = el("figure", undefined, "art-card"), img = el("img"), cap = el("figcaption"), t = el("div", undefined, "tools");
    img.alt = `${x.kind}: ${x.request || x.name}`; img.loading = "lazy";
    artUrl(name, x).then((u) => { img.src = u; img.onclick = () => bigPicture(u, x.name); }).catch(() => {});
    cap.append(el("strong", x.name), el("small", ` · ${x.kind} · ${when(x.time)}`, "hint"));
    if (x.request) cap.append(el("p", x.request, "hint"));
    if (x.notes) cap.append(el("p", x.notes, "hint"));
    if (x.prompt && x.prompt !== x.request) { const det = el("details"); det.append(el("summary", "The description the image model got"), el("p", x.prompt + (x.seed != null ? ` (seed ${x.seed})` : ""))); cap.append(det); }
    t.append(btn("Download", act(async () => download(await artUrl(name, x), x.name)), "small"));
    if (x.name.endsWith(".svg")) {
      t.append(btn("PNG 1024 px", act(async () => download(await svgToPng(await artUrl(name, x), 1024), x.name.replace(/\.svg$/, ".png"))), "small"),
        btn("Edit SVG", act(async () => {
          const text = await (await call("/api/art/file?" + new URLSearchParams({ project: name, name: x.name }))).text();
          const f = el("div", undefined, "cad-change"), ta = el("textarea", undefined, "code"); ta.value = text; ta.rows = 14; ta.spellcheck = false; ta.setAttribute("aria-label", `SVG of ${x.name}`);
          f.append(ta, btn("Save the SVG", act(async () => { await post("/api/art/svg", { project: name, name: x.name, svg: ta.value }); artPics.clear(); say("Saved (cleaned of anything but drawing)."); await drawArt(); }), "small"));
          card.append(f); ta.focus();
        }), "small"));
    } else if (x.kind === "picture" || x.kind === "mockup") {
      t.append(btn("Again", () => { pq.value = x.request; pq.focus(); pq.scrollIntoView({ block: "center" }); }, "small"));
    }
    t.append(btn("Delete", act(async () => {
      if (!(await question({ title: `Delete ${x.name}?`, text: "A copy is kept in the project's .eng/versions folder.", ok: "Delete", danger: true }))) return;
      await post("/api/art/remove", { project: name, name: x.name }); await refresh(); await drawArt();
    }), "small danger"));
    cap.append(t);
    card.append(img, cap);
    grid.append(card);
  }
  box.append(grid);
}
