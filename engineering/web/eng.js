"use strict";
// ---------- Engineering: projects on the left, the open file in the middle, the project's chat on the right.
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const when = (t) => new Date(t * 1000).toLocaleString("en-GB", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const size = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
const ext = (p) => (p.includes(".") ? p.split(".").pop().toLowerCase() : "");
const IMAGES = ["png", "jpg", "jpeg", "webp"];
let token = "", kinds = {}, cur = null, open = null, poll = 0, chatJob = "", watched = new Set();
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
    if (f.options) { const s = el("select"); s.id = i.id; for (const [v, t] of f.options) { const o = el("option", t); o.value = v; s.append(o); } s.value = f.value || f.options[0][0]; got[f.key] = s; $("ask-body").append(l, s); continue; }
    got[f.key] = i; $("ask-body").append(l, i);
  }
  $("ask-ok").textContent = ok; $("ask-ok").className = danger ? "main danger-fill" : "main";
  return new Promise((done) => {
    let yes = false;
    $("ask-form").onsubmit = () => { yes = true; };
    $("ask-cancel").onclick = () => $("ask-dialog").close();
    $("ask-dialog").onclose = () => done(yes ? Object.fromEntries(Object.entries(got).map(([k, i]) => [k, i.value])) : null);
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

async function opened() {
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
  $("eng-welcome").hidden = true; $("settings").hidden = which !== "settings"; $("project").hidden = which !== "viewer";
  $("go-settings").toggleAttribute("aria-current", which === "settings"); $("go-projects").toggleAttribute("aria-current", which !== "settings");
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
  if (!same) { open = null; say(""); drawOverview(); loadChat(); }
  else if (open && !d.files.some((f) => f.path === open.path)) { open = null; drawOverview(); }
  if (d.jobs.length) watch();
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
      if (cur.hand.includes(f.path)) b.title = "Changed by hand: the AI will not write over it";
      li.append(b);
    }
    ul.append(li);
  }
  if (!cur.files.length) ul.append(el("li", "No files yet.", "hint"));
}

function drawOverview() {
  const v = $("viewer"); v.textContent = "";
  v.append(el("h2", "About this project"));
  const desc = el("div", undefined, "md"); markdown(cur.card.description || "No description yet.", desc); v.append(desc);
  const have = new Set(cur.files.map((f) => f.path)), docs = el("ul", undefined, "plain docs");
  for (const n of cur.docs) {
    const li = el("li");
    if (have.has(n)) li.append(btn(n, act(() => openFile(n)), "link"), cur.hand.includes(n) ? el("small", " changed by hand, kept", "hint") : "");
    else li.append(el("span", n + " ", "hint"), el("small", "not written yet", "hint"));
    docs.append(li);
  }
  v.append(el("h3", "Documentation"), docs);
  if (cur.unread.length) v.append(el("p", `${cur.unread.length} added file${cur.unread.length > 1 ? "s are" : " is"} not read yet. Write the documentation, or use Add files, to read them.`, "hint"));
  v.append(el("p", `Created ${when(cur.card.created)}.`, "hint"));
}

async function openFile(path) {
  const f = await get("/api/file", { project: cur.card.name, path });
  open = f; drawTree(); say("");
  const v = $("viewer"); v.textContent = "";
  const head = el("div", undefined, "file-head");
  head.append(el("h2", f.path), el("small", `${size(f.size)} · changed ${when(f.time)}`, "hint"));
  const tools = el("div", undefined, "tools");
  head.append(tools); v.append(head);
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
  const hand = cur.hand.length ? ` Files you changed yourself are kept: ${cur.hand.join(", ")}.` : "";
  if (!(await question({ title: "Write the documentation?", text: "The AI reads the description, the added files and the chat, and writes each file in turn. On a small computer this takes several minutes." + hand, ok: "Write it" }))) return;
  await startJob("/api/docs", { project: cur.card.name });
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
    row.append(el("span", undefined, "spin"), el("span", j.step), btn("Stop", act(() => post("/api/job/stop", { id: j.id })), "small"));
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
        else if (j.what === "docs") say(`Written: ${j.result.written.join(", ") || "nothing"}.` + (j.result.kept.length ? ` Kept as you changed them: ${j.result.kept.join(", ")}.` : ""));
        else if (j.what === "read") say(`Read ${j.result.read} file${j.result.read === 1 ? "" : "s"}.` + (j.result.pictures_waiting ? ` ${j.result.pictures_waiting} picture${j.result.pictures_waiting > 1 ? "s wait" : " waits"} for a picture model: pick one in Settings.` : ""));
      }
      if (!open) drawOverview();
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
async function drawSettings() {
  const s = await get("/api/settings");
  showCenter("settings"); $("eng-chat").hidden = true;
  const box = $("settings"); box.textContent = "";
  box.append(el("h2", "Settings"));
  if (s.problem) box.append(el("p", s.problem, "error"));
  box.append(el("h3", "Which model does what"));
  const grid = el("div", undefined, "grid2");
  for (const [task, label] of Object.entries(s.tasks)) {
    const l = el("label", label), sel = el("select"); sel.id = "m-" + task; l.htmlFor = sel.id;
    const none = el("option", task === "vision" ? "None: pictures are not read" : "Automatic"); none.value = ""; sel.append(none);
    for (const m of s.available) {
      if (task === "vision" && m.vision === false) continue;
      const o = el("option", `${m.name} (${size(m.size)})${m.vision ? " · sees pictures" : ""}`); o.value = m.name; sel.append(o);
    }
    sel.value = s.models[task] || "";
    sel.onchange = act(async () => { await post("/api/settings", { models: { ...s.models, [task]: sel.value } }); s.models[task] = sel.value; tell("Saved."); });
    const now = el("small", task === "vision" && !s.chosen.vision ? "" : `Now: ${s.chosen[task] || "none"}`, "hint");
    const cell = el("div"); cell.append(l, sel, now); grid.append(cell);
  }
  box.append(grid);
  const ctx = el("select"); ctx.id = "ctx";
  for (const n of [4096, 8192, 16384, 32768]) { const o = el("option", `${n / 1024}K tokens${n === 8192 ? " (suggested)" : ""}`); o.value = n; ctx.append(o); }
  ctx.value = s.context;
  ctx.onchange = act(async () => { await post("/api/settings", { context: +ctx.value }); tell("Saved."); });
  const cl = el("label", "How much the model reads at once"); cl.htmlFor = "ctx";
  box.append(cl, ctx, el("p", "More lets it read more of the project, but needs more memory and is slower. 8K suits a 4 GB graphics card.", "hint"));

  box.append(el("h3", "Download a model"));
  const row = el("div", undefined, "tools"), name = el("input"); name.id = "pull-name"; name.placeholder = "qwen3.5:4b or hf.co/<user>/<repo>:Q4_K_M"; name.maxLength = 200;
  const pl = el("label", "Model name"); pl.htmlFor = name.id;
  const msg = el("p", "", "hint"); msg.setAttribute("role", "status");
  row.append(name, btn("Download", act(async () => {
    if (!name.value.trim()) return;
    const id = (await post("/api/pull", { name: name.value.trim() })).job;
    const j = await waitJob(id, (x) => { msg.textContent = x.step; });
    msg.textContent = j && j.state === "done" ? "Downloaded." : j ? j.error : "";
    if (j && j.state === "done") drawSettings();
  }), "main"));
  box.append(pl, row, msg, el("p", `Ollama downloads it, from ollama.com or from Hugging Face (GGUF files: hf.co/<user>/<repo>, with :Q4_K_M or another size after it). The suggested model for this computer is ${s.suggested}.`, "hint"));

  box.append(el("h3", "What the AI may read"));
  const lib = el("label", undefined, "check"), libBox = el("input"); libBox.type = "checkbox"; libBox.checked = s.library;
  libBox.onchange = act(async () => { await post("/api/settings", { library: libBox.checked }); tell("Saved."); });
  lib.append(libBox, " The Library (the documents in Chat's Library)"); box.append(lib);
  if (!s.linked) box.append(el("p", "My Space is not linked. Run the installer again to link it.", "hint"));
  else {
    box.append(el("p", "Folders of My Space it may search. About me, Companies, Inbox and Essays are never given.", "hint"));
    for (const [k, v] of Object.entries(s.folders)) {
      const l = el("label", undefined, "check"), c = el("input"); c.type = "checkbox"; c.checked = s.space.includes(k);
      c.onchange = act(async () => {
        const want = Object.keys(s.folders).filter((x) => (x === k ? c.checked : s.space.includes(x)));
        s.space = (await post("/api/settings", { space: want })).space; tell("Saved.");
      });
      l.append(c, " " + v); box.append(l);
    }
  }
  const told = el("p", "", "hint"); told.setAttribute("role", "status"); box.append(told);
  function tell(t) { told.textContent = t; }
}

if (token) opened().catch(() => signedOut()); else signedOut();
