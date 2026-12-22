"use strict";
// ---------- What a file belongs to: its topics, what it is linked to (with a reason and a quote), and who made it.
// Also people, places, Library books, Incognito findings and Engineering projects, which have an address such as
// contact:a1b2c3 instead of a path (see refs.py). Uses space.js, business.js and topics.js.
const REF = /^(contact|map|library|incognito|engineering):/;
const KINDS = { "": "Everything", file: "Files", contact: "People", map: "My Maps", library: "Library", incognito: "Incognito", text: "Files and books" };
const KIND_ICON = { contact: "👤", map: "📍", library: "📚", incognito: "🕵️", engineering: "🛠️" };
const thingIcon = (path) => (REF.test(path) ? KIND_ICON[path.split(":")[0]] : path.startsWith("topics/") ? "🗂️" : icon({ name: base(path) }));

// ---------- who made it
function originPick(path, origin, tell_) {
  const box = el("label", undefined, "origin"), s = el("select");
  box.append("Origin ");
  for (const [v, t] of Object.entries(ORIGINS)) { const o = el("option", t); o.value = v; s.append(o); }
  s.value = origin.value;
  const note = el("small", origin.sure ? "" : " (assumed)");
  s.onchange = async () => {
    try { await post("/api/origin", { paths: [path], value: s.value }); origin.value = s.value; note.textContent = ""; tell_("Saved."); }
    catch (e) { s.value = origin.value; tell_(e.message, true); }
  };
  box.append(s, note);
  return box;
}

// ---------- which topics people, places and the rest are in, for the small words in their lists
async function topicsBy() {
  const by = new Map();
  for (const t of await get("/api/topics").catch(() => [])) for (const f of t.files) by.set(f, [...(by.get(f) || []), t.title]);
  return by;
}
// a Topics button for a row, with the topics it is in beside it
function topicBit(path, by, name) {
  const s = el("span", undefined, "topic-bit"), words = el("small", "", "topic-words");
  const draw = () => { const l = by.get(path) || []; words.textContent = l.length ? "🗂️ " + l.join(", ") : ""; };
  const b = btn("Topics", async (ev) => {
    ev.stopPropagation();
    try { if (await chooseTopics(path, name)) { const now = await topicsBy(); by.clear(); for (const [k, v] of now) by.set(k, v); draw(); } }
    catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); }
  });
  draw();
  s.append(words, b);
  return s;
}

// ---------- one person, place, book, finding or project
async function openThing(path, quote = "") {
  let x;
  try { x = await get("/api/thing", { path }); } catch (e) { say(e.message, true); return; }
  const body = $("view-body"), tools = $("view-tools"), [kind, rest] = [path.split(":")[0], path.slice(path.indexOf(":") + 1)];
  dirty = false; vsay("");
  $("view-title").textContent = x.name; $("view-info").textContent = x.sub;
  body.textContent = ""; tools.textContent = "";
  if (x.exists === false) body.append(el("p", kind === "incognito" ? "The last check did not find this any more." : "This is gone.", "error"));
  else if (x.origin && (kind === "contact" || (kind === "map" && rest.includes("/")))) $("view-info").append(originPick(path, { value: x.origin, sure: true }, vsay));
  if (kind === "library" && x.exists !== false) {
    if (quote) {
      try {
        const d = await get("/api/links/text", { path, q: quote.split("\n")[0].slice(0, 200) });
        for (const p of d.parts.slice(0, 1)) body.append(el("p", p.place, "hint"), el("div", p.text, "plain"));
        if (!d.parts.length) body.append(el("p", "The quoted words were not found in the book now.", "hint"));
      } catch (e) { body.append(el("p", e.message, "error")); }
    }
    tools.append(btn("Open the Library", () => window.open("http://localhost:8080/#library", "_blank", "noopener")));
  } else if (x.text) body.append(el("div", x.text, "plain"));
  const leave = (k, then) => async () => { $("view").close(); await go(k); then?.(); };
  if (kind === "contact" && x.exists) tools.append(btn("Open in Contacts", leave("contacts", async () => { const c = people.find((y) => y.id === rest); if (c && await editPerson(c)) showContacts("Saved."); })));
  if (kind === "map" && x.exists) tools.append(btn("Open in My Maps", async () => { mm.cur = rest.split("/")[0]; await leave("maps", () => { const i = mmItems().find((y) => y.id === rest.split("/")[1]); if (i) mmFit(i); })(); }));
  if (kind === "incognito") tools.append(btn("Open Incognito", leave("incognito")));
  if (kind === "engineering") tools.append(btn("Open the project", () => window.open("http://localhost:8083/#" + encodeURIComponent(rest), "_blank", "noopener")));
  $("view-links").replaceChildren(linksBox(path, x.name));
  if (!$("view").open) $("view").showModal();
  if (quote) showPassage(body, quote);
}

// marks the quoted words in an opened file and scrolls to them. Line breaks may differ
function showPassage(body, quote) {
  const rx = new RegExp(quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+")), area = body.querySelector("textarea");
  if (area) {
    const m = rx.exec(area.value);
    if (!m) { vsay("The quoted words are not in this file any more."); return; }
    area.focus(); area.setSelectionRange(m.index, m.index + m[0].length);
    area.scrollTop = area.scrollHeight * (m.index / Math.max(1, area.value.length)) - area.clientHeight / 3;
    return;
  }
  const box = body.querySelector(".plain"), text = box?.firstChild, m = text && rx.exec(text.nodeValue || "");
  if (!m) { if (box) vsay("The quoted words were not found in the text."); return; }
  const r = document.createRange(), mark = el("mark");
  r.setStart(text, m.index); r.setEnd(text, m.index + m[0].length); r.surroundContents(mark);
  mark.scrollIntoView({ block: "center" });
}

// ---------- choosing words from a file: {quote, place} or null
function pickQuote(path, name) {
  const box = $("quote-text"), q = $("quote-q"), msg = $("quote-msg");
  $("quote-title").textContent = "Quote from " + name; q.value = ""; msg.textContent = ""; box.textContent = "";
  $("quote").showModal(); q.focus();
  return new Promise((done) => {
    let out = null, no = 0, wait;
    const draw = async () => {
      const me = ++no;
      try {
        const d = await get("/api/links/text", { path, q: q.value.trim() });
        if (me !== no) return;
        box.replaceChildren(...d.parts.map((p) => {
          const s = el("section");
          s.dataset.place = p.place;
          if (p.place) s.append(el("h4", p.place));
          s.append(el("div", p.text, "plain"));
          return s;
        }));
        box.scrollTop = 0;
        msg.className = "hint";
        msg.textContent = !d.parts.length ? "Those words are not in the text." : d.more ? `${d.more} more parts. Search for words to find the right one.` : "";
      } catch (e) { if (me === no) { box.textContent = ""; msg.textContent = e.message; msg.className = "error"; } }
    };
    q.oninput = () => { clearTimeout(wait); wait = setTimeout(draw, 250); };
    q.onkeydown = (ev) => { if (ev.key === "Enter") { ev.preventDefault(); draw(); } };
    $("quote-ok").onclick = () => {
      const s = getSelection(), t = s.rangeCount && box.contains(s.getRangeAt(0).commonAncestorContainer) ? s.toString().trim() : "";
      if (!t) { msg.textContent = "Mark some words in the text first."; msg.className = "error"; return; }
      if (t.length > 3000) { msg.textContent = "That is too long for a quote. Mark up to 3000 letters."; msg.className = "error"; return; }
      const n = s.getRangeAt(0).startContainer;
      out = { quote: t.replace(/\n{2,}/g, "\n"), place: (n.nodeType === 1 ? n : n.parentElement).closest("section")?.dataset.place || "" };
      $("quote").close();
    };
    $("quote-close").onclick = () => $("quote").close();
    $("quote").onclose = () => { no++; clearTimeout(wait); box.textContent = ""; done(out); };
    draw();
  });
}

// ---------- linking two files
async function linkFile(path, name) {
  const to = await chooseFiles({ title: "Link " + name + " to", kinds: ["", "file", "contact", "map", "library", "incognito"], skip: [path], whole: true });
  if (!to) return false;
  const can = (p) => !REF.test(p) || p.startsWith("library:doc/");
  let quote = null;
  return !!(await openForm("Link two files", "Link them", (box, dirty) => {
    const pair = el("p"), shown = el("blockquote", undefined, "lk-quote"), row = el("div", undefined, "tools");
    pair.append(el("strong", name), " and ", el("strong", to.label));
    box.append(pair);
    const f = fields(box, [["why", "Why do they belong together? (optional)", { wide: true, max: 300, hint: "For example: the invoice for this price offer" }]], {}, dirty);
    const draw = () => { shown.hidden = !quote; shown.textContent = quote ? quote.quote : ""; if (quote) shown.append(el("small", `From ${quote.from === path ? name : to.label}${quote.place ? ", " + quote.place : ""}`)); };
    for (const [p, n] of [[path, name], [to.value, to.label]]) if (can(p)) row.append(btn("Quote from " + n, async () => { const got = await pickQuote(p, n); if (got) { quote = { ...got, from: p }; dirty(); draw(); } }));
    draw();
    box.append(el("p", "You can keep a passage with the link:", "hint"), row, shown);
    f.inputs.why.focus();
    return f;
  }, async (read) => {
    await post("/api/links/add", { a: path, b: to.value, why: read().why, ...(quote ? { quote: quote.quote, quoted: quote.from, place: quote.place } : {}) });
    return true;
  }));
}

async function suggestLinks(path, box, after) {
  box.replaceChildren(el("p", "Looking for files that belong with this one. This can take a minute…", "hint"));
  try {
    const got = await post("/api/links/suggest", { path });
    box.replaceChildren(el("p", got.length ? "The AI thinks these belong together. Nothing is linked until you click Link:" : "The AI found no file that clearly belongs with this one.", "hint"));
    for (const x of got) {
      const d = el("div", undefined, "item"), t = el("span"), o = btn("", () => openLinked(x.path), "open"), a = el("div", undefined, "acts");
      t.append(x.name, el("small", x.why)); o.append(el("span", thingIcon(x.path), "icon"), t);
      a.append(btn("Link", async (ev) => {
        ev.currentTarget.disabled = true;
        try { await post("/api/links/add", { a: path, b: x.path, why: x.why, ai: true }); d.remove(); await after(); } catch (e) { t.append(el("small", e.message, "error")); }
      }, "main"), btn("No", () => d.remove()));
      d.append(o, a); box.append(d);
    }
  } catch (e) { box.replaceChildren(el("p", e.message, "error")); }
}

async function openLinked(path, quote = "") {
  if ($("view").open) { await closeView(); if ($("view").open) return; }
  openSource(path, quote);
}

function linkRow(x, again, bad) {
  const d = el("div", undefined, "item lk"), t = el("span"), a = el("div", undefined, "acts");
  const o = x.path ? btn("", () => openLinked(x.path), "open") : el("div", undefined, "open");
  t.append(x.name);
  if (!x.path) t.append(el("small", "Not found. It was deleted, or moved outside My Space.", "tp-gone"));
  if (x.why) t.append(el("span", x.why, "tp-why"));
  if (x.ai) t.append(el("small", "Suggested by the AI"));
  o.append(el("span", x.path ? thingIcon(x.path) : "❔", "icon"), t);
  const doing = (fn) => async () => { try { await fn(); } catch (e) { bad(e.message); } };
  a.append(btn("Why", doing(async () => {
    const why = await question({ title: "Why do they belong together?", label: "Words", value: x.why, ok: "Save", empty: true });
    if (why === null || why === x.why) return;
    await post("/api/links/why", { id: x.id, why }); await again();
  })), btn("Unlink", doing(async () => { await post("/api/links/remove", { id: x.id }); await again(); })));
  d.append(o, a);
  if (x.quote) {
    const from = x.from, q = btn("", () => from?.path && openLinked(from.path, x.quote), "lk-quote");
    q.append(el("span", x.quote), el("small", from ? `From ${from.name}${x.place ? ", " + x.place : ""}. Click to see it there.` : ""));
    q.disabled = !from?.path;
    d.append(q);
  }
  return d;
}

// ---------- under a file, a note, a person…: its topics, its links, and the pages that link to it
function linksBox(path, name = base(path)) {
  const box = el("div", undefined, "tp-links"), msg = el("p"), found = el("div");
  msg.setAttribute("role", "status");
  const bad = (t) => { msg.textContent = t; msg.className = "error"; };
  const draw = async () => {
    try {
      const d = await get("/api/links", { path }), a = el("div", undefined, "tp-back"), b = el("div", undefined, "tp-back"), c = el("div"), head = el("div", undefined, "tp-back");
      a.append(el("strong", "Topics"), ...d.topics.map((x) => fileChip(x)), btn(d.topics.length ? "Change" : "Add to a topic", async () => {
        try { if (await chooseTopics(path, name)) await draw(); } catch (e) { bad(e.message); }
      }, "small"));
      head.append(el("strong", "Linked files"), btn("Link to a file", async () => { try { if (await linkFile(path, name)) await draw(); } catch (e) { bad(e.message); } }, "small"));
      if (!REF.test(path)) head.append(btn("Suggest links", () => suggestLinks(path, found, draw), "small"));
      c.append(head, ...d.linked.map((x) => linkRow(x, draw, bad)));
      b.append(el("strong", "Linked from"), ...d.from.map((x) => fileChip(x)));
      box.replaceChildren(a, c, found, ...(d.from.length ? [b] : []), msg);
    } catch (e) { box.replaceChildren(el("p", e.message, "error")); }
  };
  draw();
  return box;
}
