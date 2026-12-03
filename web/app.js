"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const HINTS = {
  auto: "Ask anything", chat: "Chat with the model (offline)", news: "Special topic, or leave empty",
  weather: "Place, or leave empty", wikipedia: "Ask offline Wikipedia", web: "Search the web", research: "What should I research?",
};
const NAMES = { auto: "Auto", chat: "Chat", news: "News", weather: "Weather", wikipedia: "Wikipedia", web: "Web search", research: "Research" };
let mode = "auto";
let history = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body) {
  const o = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch(path, o); } catch { throw new Error("The laptop is not answering."); }
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") show("login");
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "That input was not accepted.");
  return d;
}

function show(name) {
  for (const s of ["login", "chat", "options"]) $(s).hidden = s !== name;
  $("nav").hidden = name === "login";
  if (name === "options") loadOptions();
}

// Safe text display: builds elements, never uses raw HTML.
function inline(parent, text) {
  const re = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    parent.append(text.slice(last, m.index));
    if (m[1]) parent.append(el("strong", m[1]));
    else if (m[2]) parent.append(el("code", m[2]));
    else {
      const a = el("a", m[3]);
      a.href = m[4]; a.target = "_blank"; a.rel = "noopener noreferrer";
      parent.append(a);
    }
    last = re.lastIndex;
  }
  parent.append(text.slice(last));
}

function render(parent, text) {
  let list = null, table = null;
  for (const line of text.split("\n")) {
    const h = line.match(/^(#{1,4})\s+(.*)/), li = line.match(/^\s*(?:[-*]|(\d+)\.)\s+(.*)/);
    if (line.startsWith("|")) {
      if (/^\|[\s|:-]+\|$/.test(line)) continue;
      const first = !table;
      if (first) {
        const box = el("div", undefined, "table");
        table = el("table"); box.append(table); parent.append(box);
      }
      const tr = el("tr");
      for (const c of line.replace(/^\||\|$/g, "").split("|")) {
        const cell = el(first ? "th" : "td"); inline(cell, c.trim()); tr.append(cell);
      }
      table.append(tr); list = null; continue;
    }
    table = null;
    if (li) {
      const tag = li[1] ? "OL" : "UL";
      if (!list || list.tagName !== tag) { list = el(tag); if (li[1]) list.start = Number(li[1]); parent.append(list); }
      const item = el("li"); inline(item, li[2]); list.append(item); continue;
    }
    list = null;
    if (h) { const x = el(h[1].length < 3 ? "h2" : "h3"); inline(x, h[2]); parent.append(x); }
    else if (line.trim()) { const p = el("p"); inline(p, line); parent.append(p); }
  }
}

async function follow(id, onStep) {
  let misses = 0;
  for (;;) {
    let j;
    try { j = await api("/api/job/" + id); misses = 0; }
    catch (e) { if (++misses > 5 || !$("login").hidden) throw e; await sleep(2000); continue; }
    onStep(j);
    if (j.status === "done") return j.result;
    if (j.status === "failed") throw new Error(j.error);
    if (j.status === "stopped") throw new Error("Stopped.");
    await sleep(1000);
  }
}

function addMsg(cls) {
  const d = el("div", undefined, "msg " + cls);
  $("messages").append(d);
  d.scrollIntoView({ block: "end" });
  return d;
}

$("ask").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("text").value.trim();
  if (!text && mode !== "news" && mode !== "weather") return;
  const used = mode;
  addMsg("user").textContent = text || NAMES[used];
  $("text").value = "";
  $("send").disabled = true;
  const box = addMsg("ai"), steps = el("div", "Starting", "steps"), stop = el("button", "Stop");
  stop.type = "button";
  box.append(steps, stop);
  try {
    const { job } = await api("/api/ask", { text, mode: used, level: $("level").value, history: history.slice(-12) });
    stop.onclick = () => { stop.disabled = true; api("/api/job/" + job + "/stop", {}).catch(() => {}); };
    const r = await follow(job, (j) => { steps.textContent = j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting"; });
    box.textContent = "";
    if (r.tool) box.append(el("div", NAMES[r.tool], "steps"));
    render(box, r.text);
    if (r.articles) {
      box.append(el("strong", "Articles"));
      const ol = el("ol");
      for (const a of r.articles) {
        const li = el("li"), b = el("button", a.title);
        b.type = "button"; b.onclick = () => openArticle(a); li.append(b);
        if (a.label) li.append(el("span", a.label, "from"));
        ol.append(li);
      }
      box.append(ol);
    }
    if (r.saved) box.append(el("div", "Saved: " + r.saved, "steps"));
    if (text) history.push({ role: "user", content: text }, { role: "assistant", content: r.text.slice(0, 4000) });
  } catch (e) {
    box.textContent = "";
    box.append(el("p", e.message, "error"));
  }
  $("send").disabled = false;
  box.scrollIntoView({ block: "nearest" });
});

$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !$("send").disabled) { e.preventDefault(); $("ask").requestSubmit(); }
});

async function openArticle(a) {
  try {
    const d = await api("/api/article?" + new URLSearchParams({ book: a.book, path: a.path }));
    $("reader-title").textContent = d.title;
    $("reader-text").textContent = d.text;
    $("reader").showModal();
  } catch (e) { alert(e.message); }
}
$("reader-close").onclick = () => $("reader").close();

for (const k of Object.keys(NAMES)) {
  const b = el("button", NAMES[k]);
  b.type = "button";
  b.onclick = () => {
    mode = k;
    for (const x of $("modes").children) x.setAttribute("aria-pressed", x === b);
    $("text").placeholder = HINTS[k];
    $("level-row").hidden = k !== "research";
    $("text").focus();
  };
  b.setAttribute("aria-pressed", k === "auto");
  $("modes").append(b);
}
$("text").placeholder = HINTS.auto;

const gb = (n) => (n / 1e9).toFixed(1) + " GB";
const note = (t) => { $("options-note").textContent = t; };
const act = (fn) => async (ev) => {
  if (ev) ev.preventDefault();
  try { await fn(); } catch (e) { note(e.message); window.scrollTo(0, 0); }
};
const size = (n) => (n >= 1e9 ? gb(n) : Math.max(1, Math.round(n / 1e6)) + " MB");
let have = new Map(), watching = null;

async function watchLibrary(job) {
  watching = job;
  $("library-stop").hidden = false; $("library-stop").disabled = false;
  $("library-stop").onclick = () => { $("library-stop").disabled = true; api("/api/job/" + job + "/stop", {}).catch(() => {}); };
  try {
    await follow(job, (j) => { $("library-status").textContent = j.status === "waiting" ? "Waiting for another download" : j.steps.at(-1) || "Starting"; });
    $("library-status").textContent = "Download finished.";
  } catch (e) {
    $("library-status").textContent = e.message === "Stopped." ? "Stopped. Start it again to continue." : e.message;
  }
  watching = null; $("library-stop").hidden = true; $("catalog").hidden = true;
  if (!$("options").hidden) loadOptions();
}

function showCatalog(list) {
  const box = $("catalog-list"), rows = [];
  box.textContent = "";
  const total = () => {
    const on = rows.filter((r) => r.check.checked), sum = on.reduce((n, r) => n + r.pick().size, 0);
    const whole = on.some((r) => r.c.topic === "all" && r.pick().kind === "Full text");
    $("catalog-total").textContent = on.length ? `Selected: ${on.length}, ${size(sum)}` + (whole && on.length > 1 ? ". All articles already includes the Wikipedia topics." : "") : "Nothing selected";
    $("catalog-get").disabled = !on.length;
  };
  let group = null;
  for (const c of list) {
    if (c.group !== group) { group = c.group; box.append(el("h3", group)); }
    const row = el("div", undefined, "cat"), lab = el("label"), check = el("input"), sel = el("select");
    check.type = "checkbox"; lab.append(check, c.label);
    sel.setAttribute("aria-label", c.label + " version");
    c.versions.forEach((v, i) => { const o = el("option", `${v.kind}, ${size(v.size)}` + (have.has(v.file) ? " (downloaded)" : "")); o.value = i; sel.append(o); });
    const r = { c, check, pick: () => c.versions[sel.value] };
    const fix = () => { check.disabled = have.has(r.pick().file); if (check.disabled) check.checked = false; total(); };
    check.onchange = total; sel.onchange = fix;
    row.append(lab, sel); box.append(row); rows.push(r); fix();
  }
  total();
  $("catalog").hidden = false;
  $("catalog").onsubmit = act(async () => {
    const files = rows.filter((r) => r.check.checked).map((r) => r.pick().file);
    const { job } = await api("/api/library/get", { files });
    $("catalog").hidden = true;
    watchLibrary(job);
  });
}

let fieldNo = 0;
function addTopic(t, open) {
  const box = el("details", undefined, "topic"), head = el("summary", t.name || "New topic"), got = {};
  box.open = open; box.append(head);
  const field = (key, label, tag, value, max) => {
    const l = el("label", label), f = el(tag);
    f.id = "field" + fieldNo++; l.htmlFor = f.id; f.value = value || "";
    if (max) f.maxLength = max;
    if (tag === "textarea") f.rows = 3;
    got[key] = f; box.append(l, f);
  };
  field("name", "Name", "input", t.name, 80);
  field("description", "What are you interested in?", "textarea", t.description, 500);
  field("keywords", "Keywords, separated by commas", "input", (t.keywords || []).join(", "));
  field("angle", "Angle for the summary, such as: what it means for a small business", "input", t.angle, 300);
  field("extract", "Facts to pull out as bullet points, one per line (up to 6)", "textarea", (t.extract || []).join("\n"));
  const l = el("label", undefined, "check"), c = el("input");
  c.type = "checkbox"; c.checked = !!t.search;
  l.append(c, "Also search the web beyond your feeds (sends the name and first keywords to your search service)");
  const del = el("button", "Remove topic");
  del.type = "button"; del.onclick = () => box.remove();
  got.name.oninput = () => { head.textContent = got.name.value || "New topic"; };
  box.append(l, del);
  box.read = () => ({
    name: got.name.value.trim(), description: got.description.value.trim(), angle: got.angle.value.trim(), search: c.checked,
    keywords: got.keywords.value.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 20), extract: lines(got.extract.value).slice(0, 6),
  });
  $("topics").append(box);
  if (open) got.name.focus();
}

const lines = (t) => t.split("\n").map((x) => x.trim()).filter(Boolean);

const loadOptions = act(async () => {
  const o = await api("/api/options");
  if (o.error) note(o.error);
  $("tools").textContent = "";
  for (const [k, label] of Object.entries(o.tools)) {
    const row = el("label", label, "tool"), sel = el("select");
    const names = o.models.map((m) => m.name);
    if (!names.includes(o.chosen[k])) {
      const x = el("option", o.chosen[k] + " (not downloaded)"); x.value = o.chosen[k]; sel.append(x);
    }
    for (const n of names) { const x = el("option", n); x.value = n; sel.append(x); }
    sel.value = o.chosen[k];
    sel.onchange = act(async () => { await api("/api/options/model", { tool: k, model: sel.value }); note("Saved."); });
    row.append(sel); $("tools").append(row);
  }
  $("disk").textContent = "Free disk space: " + gb(o.free);
  $("models").textContent = "";
  for (const m of o.models) {
    const li = el("li", `${m.name}, ${gb(m.size)}`);
    if (m.size > 3.6e9) li.append(el("span", " Too big for the 4 GB graphics card, so it will be slow.", "error"));
    const b = el("button", "Remove");
    b.onclick = act(async () => {
      if (!confirm(`Remove ${m.name}? You can download it again later.`)) return;
      await api("/api/models/remove", { name: m.name }); note("Removed."); loadOptions();
    });
    li.append(b); $("models").append(li);
  }
  if (!o.models.length) $("models").append(el("li", "None yet"));
  const i = o.interests;
  $("loc").value = i.location; $("topics").textContent = ""; i.topics.forEach((t) => addTopic(t, false));
  $("bias").checked = i.show_bias; $("notes").value = Object.entries(i.source_notes).map(([k, v]) => k + ": " + v).join("\n");
  $("feeds").value = i.feeds.join("\n"); $("max").value = i.max_items;
  $("engine").textContent = "";
  for (const [k, v] of Object.entries(o.engines)) { const x = el("option", v); x.value = k; $("engine").append(x); }
  $("engine").value = o.engine; $("brave-box").hidden = o.engine !== "brave";
  $("key-state").textContent = o.has_key ? "A search key is saved." : "No search key yet.";
  $("library").textContent = "";
  have = new Map(o.library.map((x) => [x.file, x]));
  for (const x of o.library) {
    const li = el("li", `${x.label}, ${size(x.size)}`), b = el("button", "Remove");
    b.onclick = act(async () => {
      if (!confirm(`Remove ${x.label}? You can download it again later.`)) return;
      await api("/api/library/remove", { name: x.file }); note("Removed."); $("catalog").hidden = true; loadOptions();
    });
    li.append(b); $("library").append(li);
  }
  if (!o.library.length) $("library").append(el("li", "Nothing yet"));
  if (o.library_job && o.library_job !== watching) watchLibrary(o.library_job);
});

$("catalog-load").onclick = act(async () => showCatalog(await api("/api/library/catalog")));
$("topic-add").onclick = () => {
  if ($("topics").children.length >= 12) { note("You can have up to 12 topics."); window.scrollTo(0, 0); return; }
  addTopic({}, true);
};
$("engine").onchange = act(async () => { await api("/api/options/engine", { engine: $("engine").value }); note("Saved."); loadOptions(); });
$("pull").addEventListener("submit", act(async () => {
  const { job } = await api("/api/models/pull", { name: $("pull-name").value.trim() });
  try {
    await follow(job, (j) => { $("pull-status").textContent = j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting"; });
    $("pull-status").textContent = "Downloaded.";
    loadOptions();
  } catch (e) { $("pull-status").textContent = e.message; }
}));
$("interests").addEventListener("submit", act(async () => {
  await api("/api/options/interests", { location: $("loc").value, topics: [...$("topics").children].map((x) => x.read()).filter((t) => t.name), show_bias: $("bias").checked,
    source_notes: Object.fromEntries(lines($("notes").value).map((x) => x.match(/^([^:\s]+)\s*:\s*(.+)$/)).filter(Boolean).map((m) => [m[1], m[2]])),
    feeds: lines($("feeds").value), max_items: Number($("max").value) });
  note("Saved."); window.scrollTo(0, 0);
}));
$("key-form").addEventListener("submit", act(async () => {
  await api("/api/options/key", { key: $("key").value.trim() });
  $("key").value = ""; note("Saved."); loadOptions();
}));

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try { await api("/api/login", { password: $("pw").value }); $("pw").value = ""; $("login-error").textContent = ""; show("chat"); }
  catch (e) { $("login-error").textContent = e.message; }
});
$("to-chat").onclick = () => show("chat");
$("to-options").onclick = () => { note(""); show("options"); };
$("logout").onclick = act(async () => { await api("/api/logout", {}); history = []; $("messages").textContent = ""; show("login"); });

api("/api/options").then(() => show("chat")).catch(() => show("login"));
