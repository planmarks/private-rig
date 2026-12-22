"use strict";
// ---------- Topics: pages that gather files about one thing, and the links between files.
// Uses space.js's helpers and the editor of notes.js. The files stay where they are; a topic only links to them.
const tp = { list: [], open: null, editing: false, q: "", under: "", map: false, shut: new Set() };
const tpCount = (n) => (n === 1 ? "1 file" : `${n} files`);
// the topics in order, each sub-topic after the one it is in: [{...topic, depth}]
function tpTree(list = tp.list) {
  const out = [], add = (up, depth) => { for (const t of list) if ((t.parent || null) === up) { out.push({ ...t, depth }); add(t.path, depth + 1); } };
  add(null, 0);
  return out;
}
// "Inside" for the editor: none, or any topic that is not this one or below it
function tpUnder(path, value) {
  const s = el("select"), rows = tpTree(), at = rows.findIndex((t) => t.path === path);
  let end = at + 1;
  while (at >= 0 && end < rows.length && rows[end].depth > rows[at].depth) end++;
  s.id = "tp-under";
  s.append(Object.assign(el("option", "Not inside another topic"), { value: "" }));
  rows.forEach((t, i) => { if (at < 0 || i < at || i >= end) s.append(Object.assign(el("option", "\u2003".repeat(t.depth) + t.title), { value: t.path })); });
  s.value = value || "";
  s.onchange = () => { nt.dirty = true; };
  const l = el("label", "Inside (makes this a sub-topic)"), box = el("div");
  l.htmlFor = s.id; box.append(l, s);
  return { box, get value() { return s.value; } };
}
const tpDo = (fn) => async (...a) => { try { await fn(...a); } catch (e) { ntSay(e.message, true); } };
const tpLoad = async (path) => { tp.open = await get("/api/topics/one", { path }); };

async function showTopics(note = "", bad = false) {
  [tp.list, { contacts: nt.people }] = await Promise.all([get("/api/topics"), get("/api/contacts").catch(() => ({ contacts: [] }))]);
  if (tp.open && !tp.editing) {
    try { await tpLoad(tp.open.path); } catch (e) { tp.open = null; note = e.message; bad = true; }
  }
  const p = el("div", undefined, "panel"), msg = el("p", note, bad ? "error" : "");
  msg.setAttribute("role", "status"); msg.id = "nt-msg";
  p.append(el("h2", "Topics"), msg);
  $("notes-page").textContent = "";  // the two pages share their editor
  $("topics").replaceChildren(p);
  if (tp.editing) {
    const under = tpUnder(tp.open?.path, tp.open ? tp.open.parent : tp.under);
    ntEditor(p, {
      n: tp.open, tags: false, more: under.box, what: "What this topic is about",
      save: async ({ title, body }) => {
        tp.open = tp.open ? await post("/api/topics/save", { path: tp.open.path, hash: tp.open.hash, title, body, parent: under.value }) : await post("/api/topics/new", { title, body, parent: under.value });
        tp.editing = false;
        await showTopics("Saved.");
      },
      leave: () => { tp.editing = false; return showTopics(); },
    });
  } else if (tp.open) tpRead(p);
  else if (tp.map) await tpMap(p);
  else tpList(p);
}

// List or Map
function tpSwitch() {
  const s = el("div", undefined, "tools tp-switch");
  s.setAttribute("role", "group"); s.setAttribute("aria-label", "Show as");
  for (const [v, t] of [[false, "List"], [true, "Map"]]) {
    const b = btn(t, () => { tp.map = v; showTopics(); }, "chip");
    b.setAttribute("aria-pressed", tp.map === v); s.append(b);
  }
  return s;
}
const tpNew = (under = "") => { tp.open = null; tp.under = under; tp.editing = true; nt.dirty = false; showTopics(); };

// ---------- the list
function tpList(p) {
  const top = el("div", undefined, "nt-bar"), find = el("input"), ul = el("ul", undefined, "nt-list");
  find.placeholder = "Search topics"; find.setAttribute("aria-label", "Search topics"); find.value = tp.q;
  top.append(btn("New topic", () => tpNew(), "main"), find, tpSwitch());
  p.append(el("p", "A topic gathers files, notes, people, places and books about one thing. They stay where they are, and one file can be in many topics. A topic can have sub-topics.", "hint"), top, ul);
  const draw = () => {
    const q = tp.q.trim().toLowerCase();
    let rows = tpTree(), hide = 99;
    if (!q) rows = rows.filter((t) => { if (t.depth > hide) return false; hide = tp.shut.has(t.path) ? t.depth : 99; return true; });
    rows = rows.filter((t) => !q || (t.title + " " + t.preview).toLowerCase().includes(q));
    ul.textContent = "";
    if (!rows.length) ul.append(el("li", tp.list.length ? "No topics match." : "No topics yet. Start with a few, such as House, Car or Taxes 2026.", "hint"));
    for (const t of rows) {
      const li = el("li"), b = el("button", undefined, "nt-item"), head = el("span", undefined, "nt-head");
      b.type = "button"; b.onclick = tpDo(() => openTopic(t.path));
      const kids = tp.list.filter((x) => x.parent === t.path).length;
      li.style.paddingLeft = q ? "" : t.depth * 26 + "px"; li.className = "tp-row";
      if (kids && !q) {
        const c = btn(tp.shut.has(t.path) ? "▸" : "▾", () => { if (tp.shut.has(t.path)) tp.shut.delete(t.path); else tp.shut.add(t.path); draw(); }, "tp-fold");
        c.setAttribute("aria-expanded", !tp.shut.has(t.path)); c.setAttribute("aria-label", "Sub-topics of " + t.title);
        li.append(c);
      } else li.append(el("span", undefined, "tp-fold"));
      head.append(el("strong", t.title), el("small", (kids ? `${kids} sub-topic${kids === 1 ? "" : "s"} · ` : "") + tpCount(t.count) + (t.missing ? ` · ${t.missing} not found` : "")));
      b.append(head);
      if (t.preview) b.append(el("span", t.preview, "nt-preview"));
      li.append(b); ul.append(li);
    }
  };
  find.oninput = () => { tp.q = find.value; draw(); };
  draw();
}

async function openTopic(path) {
  try { await tpLoad(path); } catch (e) { (tab === "topics" ? ntSay : say)(e.message, true); return; }
  tp.editing = false;
  if (tab === "topics") await showTopics(); else await go("topics");
}

// ---------- one topic
function tpRead(p) {
  const t = tp.open, art = el("article", undefined, "nt-note"), body = el("div", undefined, "nt-body"), row = el("div", undefined, "row");
  if (t.over.length) {
    const up = el("p", undefined, "tp-over");
    t.over.forEach((x) => up.append(btn(x.title, () => openTopic(x.path), "link"), " › "));
    art.append(up);
  }
  art.append(el("h3", t.title, "nt-title"));
  ntShow(t, body, async (box, done) => {
    let bad = "";
    try { await post("/api/topics/tick", { path: t.path, hash: t.hash, box, done }); } catch (e) { bad = e.message; }
    await showTopics(bad, !!bad);
    $("topics").querySelectorAll(".nt-body input[type=checkbox]")[box]?.focus();
  });
  if (t.body.trim()) art.append(body);
  row.append(btn("Back to topics", () => { tp.open = null; showTopics(); }),
    btn("Ask about this topic", () => { scope = "topic:" + t.path; clearAsk(); go("ask").then(() => $("qa-q").focus()); }, "main"),
    btn("Edit", () => { tp.editing = true; nt.dirty = false; showTopics(); }),
    btn("Delete", tpDo(async () => {
      if (!(await question({ title: `Delete the topic ${t.title}?`, text: (t.subs.length ? "Its sub-topics stay and move to the top level. " : "") + "Its files stay where they are. The topic page goes to the Trash, where you can bring it back.", ok: "Delete", danger: true }))) return;
      await post("/api/trash", { path: t.path });
      tp.open = null;
      await showTopics(`${t.title} is in the Trash.`);
    }), "danger"));
  const sub = el("div", undefined, "tp-back");
  sub.append(el("strong", "Sub-topics"), ...t.subs.map((x) => btn("🗂️ " + x.title, () => openTopic(x.path), "chip")), btn("New sub-topic", () => tpNew(t.path), "small"));
  const head = el("div", undefined, "tp-head"), list = el("div");
  head.append(el("h3", "What is in it"), btn("Add files and more", tpDo(async () => {
    const got = await chooseFiles({ title: "Add to " + t.title, many: true, kinds: Object.keys(KINDS).filter((k) => k !== "text"), skip: [t.path, ...t.files.filter((f) => f.listed).map((f) => f.path)] });
    if (!got) return;
    const { added } = await post("/api/topics/add", { topic: t.path, paths: got });
    await showTopics(`Added ${tpCount(added)}.`);
  }), "small"));
  if (!t.files.length) list.append(el("p", "Nothing yet. Click Add files and more, or use the Topics button next to a file, a person or a place.", "hint"));
  for (const f of t.files) list.append(tpFile(t, f));
  p.append(row, art, sub, head, list);
  const lk = el("div"), lh = el("div", undefined, "tp-back");
  lh.append(el("strong", "Linked files"), btn("Link to a file", tpDo(async () => { if (await linkFile(t.path, t.title)) await showTopics("Linked."); }), "small"));
  lk.append(lh, ...t.linked.map((x) => linkRow(x, () => showTopics(), (m) => ntSay(m, true))));
  p.append(lk);
  if (t.from.length) {
    const back = el("div", undefined, "tp-back");
    back.append(el("strong", "Linked from"), ...t.from.map((x) => fileChip(x)));
    p.append(back);
  }
}

function tpFile(t, f) {
  const d = el("div", undefined, "item"), s = el("span"), a = el("div", undefined, "acts"), key = { topic: t.path, target: f.path || f.target };
  s.append(f.name);
  if (f.path && f.kind !== "file") s.append(el("small", f.sub));
  else if (f.path) {
    s.append(el("small", `${parent(f.path) || "Top level"} · ${size(f.size)} · ${when(f.time)}` + (f.origin ? " · " + ORIGINS[f.origin] : "")));
    if (f.path.startsWith("inbox/")) s.append(el("small", "In the Inbox: Ask does not read it until you move it."));
  } else s.append(el("small", f.trash ? "In the Trash. Put it back there, and it shows here again." : f.kind === "incognito" ? "The last Incognito check did not find it any more." : f.kind !== "file" ? "It is gone from its place." : "Not found. It was moved or renamed outside My Space, or deleted.", "tp-gone"));
  if (f.why) s.append(el("span", f.why, "tp-why"));
  if (!f.listed) s.append(el("small", "Linked in the text above"));
  const o = f.path ? btn("", () => openSource(f.path), "open") : el("div", undefined, "open");
  o.append(el("span", f.path ? thingIcon(f.path) : "❔", "icon"), s);
  if (!f.path && f.kind === "file") a.append(btn("Find it", tpDo(async () => {
    const got = await chooseFiles({ title: "Find " + f.name, q: base(f.target).replace(/\.[^.]*$/, "") });
    if (!got) return;
    await post("/api/topics/repoint", { ...key, new: got });
    await showTopics("The link leads to the right file again.");
  })));
  if (f.listed) a.append(btn("Why", tpDo(async () => {
    const why = await question({ title: "Why is it here?", text: "A few words shown under the file, such as: the quote we chose. Empty removes them.", label: "Words", value: f.why, ok: "Save", empty: true });
    if (why === null || why === f.why) return;
    await post("/api/topics/why", { ...key, why });
    await showTopics();
  })));
  a.append(btn("Remove", tpDo(async () => { await post("/api/topics/remove", key); await showTopics(`${f.name} is out of this topic. The file itself stays.`); })));
  a.lastChild.title = "Take it out of this topic. The file stays.";
  d.append(o, a);
  return d;
}

// ---------- choosing: a list you can search. One click picks one; with many, clicks mark them and the button takes them all
function chooser({ title, text = "", hint = "Search", ok = "Add", many = false, q = "", kinds = null, load }) {
  const list = $("choose-list"), input = $("choose-q"), go_ = $("choose-ok"), marks_ = new Map();
  $("choose-title").textContent = title; $("choose-text").textContent = text; $("choose-text").hidden = !text;
  input.placeholder = hint; input.setAttribute("aria-label", hint); input.value = q; go_.textContent = ok; go_.hidden = !many;
  list.textContent = "";
  const kind = $("choose-kind");
  kind.hidden = !kinds; kind.textContent = "";
  for (const k of kinds || []) kind.append(Object.assign(el("option", KINDS[k]), { value: k }));
  $("choose").showModal(); input.focus();
  return new Promise((done) => {
    let out = null, no = 0, wait;
    const finish = (v) => { out = v; $("choose").close(); };
    const draw = async () => {
      const me = ++no;
      let rows;
      try { rows = await load(input.value.trim(), kind.value); } catch (e) { rows = []; if (me === no) list.replaceChildren(el("p", e.message, "error")); return; }
      if (me !== no) return;
      list.replaceChildren(...rows.map((r) => {
        const b = btn("", () => {
          if (!many) { finish(r); return; }
          const on = !(marks_.has(r.value) ? marks_.get(r.value).on : r.on);
          marks_.set(r.value, { ...r, was: r.on, on });
          b.setAttribute("aria-pressed", on);
        }, "choose-item");
        if (many) b.setAttribute("aria-pressed", marks_.has(r.value) ? marks_.get(r.value).on : !!r.on);
        b.append(el("span", r.label), ...(r.sub ? [el("small", r.sub)] : []));
        return b;
      }));
      if (!rows.length) list.append(el("p", "Nothing found.", "hint"));
    };
    input.oninput = () => { clearTimeout(wait); wait = setTimeout(draw, 150); };
    kind.onchange = draw;
    input.onkeydown = (ev) => { if (ev.key === "Enter") { ev.preventDefault(); list.querySelector("button")?.focus(); } };
    go_.onclick = () => finish([...marks_.values()].filter((r) => !!r.was !== r.on));
    $("choose-close").onclick = () => $("choose").close();
    $("choose").onclose = () => { no++; clearTimeout(wait); list.textContent = ""; done(out); };
    draw();
  });
}

// files by name: the path of one, or a list of paths, or null
// kinds: what can be chosen besides files, see KINDS. whole: the row itself, not only its path
async function chooseFiles({ title, many = false, skip = [], q = "", kinds = null, whole = false }) {
  const got = await chooser({ title, many, q, kinds, hint: kinds ? "Search by name" : "Search files by name or folder", text: many ? "Click what you want, then Add." : "",
    load: async (words, what) => (await get("/api/choose", { q: words, what: kinds ? what : "file" })).filter((f) => !skip.includes(f.path))
      .map((f) => ({ value: f.path, label: `${kinds ? thingIcon(f.path) + " " : ""}${f.name}`, name: f.name, sub: f.sub || parent(f.path) || "Top level", link: f.link })) });
  if (!got) return null;
  if (whole) return { ...got, label: got.name };
  return many ? (got.length ? got.map((r) => r.value) : null) : got.value;
}

// which topics a file is in; true if something changed
async function chooseTopics(path, name = base(path)) {
  const all = (await get("/api/topics")).filter((t) => t.path !== path);
  const got = await chooser({ title: "Topics of " + name, many: true, ok: "Save", hint: "Search topics, or type a new one",
    text: "Mark the topics it belongs to. It stays where it is.",
    load: async (q) => {
      const rows = tpTree(all.map((t) => (t.parent === path ? { ...t, parent: null } : t))).filter((t) => t.title.toLowerCase().includes(q.toLowerCase())).map((t) => ({ value: t.path, label: (q ? "" : "\u2003".repeat(t.depth)) + t.title, sub: tpCount(t.count), on: t.files.includes(path) }));
      if (q && !all.some((t) => t.title.toLowerCase() === q.toLowerCase())) rows.push({ value: "new:" + q, label: "New topic: " + q, make: q });
      return rows;
    } });
  if (!got?.length) return false;
  for (const r of got) {
    if (!r.on) await post("/api/topics/remove", { topic: r.value, target: path });
    else await post("/api/topics/add", { topic: r.make ? (await post("/api/topics/new", { title: r.make })).path : r.value, paths: [path] });
  }
  return true;
}

// ---------- under a file or a note: its topics and what links to it
function fileChip(x, cls = "") {
  return btn(x.name, async () => {
    if ($("view").open) { await closeView(); if ($("view").open) return; }
    openSource(x.path);
  }, "chip " + cls);
}
