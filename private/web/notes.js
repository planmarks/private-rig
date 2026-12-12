"use strict";
// ---------- Notes: dated notes with tags, headings and links. Uses space.js's helpers.
// A note is a Markdown file in the Notes folder: "## " lines are headings, [text](address) are links.
const nt = { list: null, open: null, editing: false, tag: "", q: "", dirty: false, people: [] };
const NT_SAFE = /^(https?:\/\/|mailto:)/i;
const NT_PERSON = /^contact:([0-9a-f]{6,32})$/;  // [@Tristan Tamm](contact:a1b2c3): a person from Contacts
// "2026-12-11 14:05" as "11/12/2026 14:05"
const ntDate = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d:\d\d)/.exec(s || ""); return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : s || ""; };

async function showNotes(note = "", bad = false) {
  [nt.list, { contacts: nt.people }] = await Promise.all([get("/api/notes"), get("/api/contacts").catch(() => ({ contacts: [] }))]);
  const box = $("notes-page"), p = el("div", undefined, "panel");
  const msg = el("p", note, bad ? "error" : "");
  msg.setAttribute("role", "status"); msg.id = "nt-msg";
  p.append(el("h2", "Notes"), msg);
  box.textContent = ""; box.append(p);
  if (nt.editing) ntEditor(p);
  else if (nt.open) ntRead(p);
  else ntList(p);
}
const ntSay = (t, bad) => { const m = $("nt-msg"); if (m) { m.textContent = t; m.className = bad ? "error" : ""; } };
const ntDo = (fn) => async (...a) => { try { await fn(...a); } catch (e) { ntSay(e.message, true); } };
const ntTags = (tags) => { const s = el("span", undefined, "nt-tags"); for (const t of tags) s.append(el("span", "#" + t, "nt-tag")); return s; };

// ---------- the list
function ntList(p) {
  const top = el("div", undefined, "nt-bar"), find = el("input");
  find.placeholder = "Search notes"; find.setAttribute("aria-label", "Search notes"); find.value = nt.q;
  top.append(btn("New note", () => { nt.open = null; nt.editing = true; nt.dirty = false; showNotes(); }, "main"), find);
  p.append(top);
  const chips = el("div", undefined, "tools nt-chips");
  chips.setAttribute("role", "group"); chips.setAttribute("aria-label", "Tags");
  if (nt.list.tags.length) {
    for (const [t, n] of [["", nt.list.notes.length], ...nt.list.tags]) {
      const b = btn(t ? `#${t} (${n})` : `All (${n})`, () => { nt.tag = t; showNotes(); }, "chip");
      b.setAttribute("aria-pressed", nt.tag.toLowerCase() === t.toLowerCase());
      chips.append(b);
    }
    p.append(chips);
  }
  const ul = el("ul", undefined, "nt-list");
  p.append(ul);
  const draw = () => {
    ul.textContent = "";
    const q = nt.q.trim().toLowerCase();
    const rows = nt.list.notes.filter((n) => (!nt.tag || n.tags.some((t) => t.toLowerCase() === nt.tag.toLowerCase())) &&
      (!q || (n.title + " " + n.preview + " " + n.tags.join(" ")).toLowerCase().includes(q)));
    if (!rows.length) ul.append(el("li", nt.list.notes.length ? "No notes match." : "No notes yet. Click New note.", "hint"));
    for (const n of rows) {
      const li = el("li"), b = el("button", undefined, "nt-item");
      b.type = "button";
      b.onclick = ntDo(async () => { nt.open = await get("/api/notes/one", { path: n.path }); await showNotes(); });
      const head = el("span", undefined, "nt-head");
      head.append(el("strong", n.title), el("small", ntDate(n.created) + (n.folder ? " · " + n.folder : "")));
      b.append(head);
      if (n.tags.length) b.append(ntTags(n.tags));
      if (n.preview) b.append(el("span", n.preview, "nt-preview"));
      li.append(b); ul.append(li);
    }
  };
  find.oninput = () => { nt.q = find.value; draw(); };
  draw();
}

// ---------- Markdown to the page and back
// [text](address) and bare web addresses become links; only web and mail addresses are opened
function ntInline(text, into) {
  const re = /\[((?:\\.|[^\]\\])*)\]\(([^)\s]+)\)|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;
  let at = 0, m;
  const plain = (s) => s.replace(/\\([\\[\]#])/g, "$1");
  const add = (s) => { const lines = s.split("\n"); lines.forEach((l, i) => { if (i) into.append(el("br")); if (l) into.append(document.createTextNode(l)); }); };
  while ((m = re.exec(text))) {
    if (m.index > 0 && text[m.index - 1] === "\\") continue;
    add(plain(text.slice(at, m.index)));
    const href = m[2] || m[3], label = m[3] ? m[3] : plain(m[1]);
    const who = NT_PERSON.exec(href || "");
    if (who) into.append(ntChip(who[1], label.replace(/^@/, "")));
    else if (NT_SAFE.test(href)) {
      const a = el("a", label || href); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; into.append(a);
    } else add(label);
    at = m.index + m[0].length;
  }
  add(plain(text.slice(at)));
}

// "- [ ] milk" and "- [x] bread" are checkboxes, as in Obsidian
const NT_CHECK = /^\s*[-*+] \[([ xX])\] ?(.*)$/;
// tick(i, box) is given when reading: real checkboxes that save. Without it, the editor's items (data-done).
function ntRender(body, into, tick) {
  let para = [], list = null;
  const endPara = () => { if (para.length) { const e = el("p"); ntInline(para.join("\n"), e); into.append(e); } para = []; };
  body.split("\n").forEach((line, i) => {
    const c = NT_CHECK.exec(line), h = /^#{1,6} (.*)$/.exec(line);
    if (c) {
      endPara();
      if (!list) { list = el("ul", undefined, "nt-checks"); into.append(list); }
      list.append(ntItem(c[2], c[1] !== " ", tick && ((box) => tick(i, box))));
      return;
    }
    list = null;
    if (!line.trim()) endPara();
    else if (h) { endPara(); const e = el("h3"); ntInline(h[1], e); into.append(e); }
    else para.push(line);
  });
  endPara();
}

function ntItem(text, done, tick) {
  const li = el("li");
  if (!tick) {
    li.dataset.done = done ? "1" : "";
    ntInline(text, li);
    if (!li.childNodes.length) li.append(el("br"));
    return li;
  }
  const lab = el("label"), box = el("input"), s = el("span");
  box.type = "checkbox"; box.checked = done; box.onchange = () => tick(box);
  ntInline(text, s);
  lab.append(box, s); li.append(lab);
  li.classList.toggle("done", done);
  return li;
}

const ntEsc = (s) => s.replace(/\\/g, "\\\\").replace(/\[/g, "\\[").replace(/\]/g, "\\]");
function ntHref(v) {
  let h = (v || "").trim();
  if (!h) return "";
  if (/^[\w.+-]+@[\w-]+\.[\w.-]+$/.test(h)) h = "mailto:" + h;
  else if (!/^[a-z][\w+.-]*:/i.test(h)) h = "https://" + h;
  return NT_SAFE.test(h) ? h.replace(/ /g, "%20").replace(/\(/g, "%28").replace(/\)/g, "%29") : "";
}
// the editor's content as Markdown: headings, paragraphs, line breaks and links. Everything else is kept as plain text.
function ntMarkdown(root) {
  const blocks = [];
  let cur = "";
  const flush = () => { if (cur.trim()) blocks.push(cur.replace(/^\n+|\n+$/g, "")); cur = ""; };
  const inline = (n) => {
    let out = "";
    for (const c of n.childNodes) {
      if (c.nodeType === 3) out += ntEsc(c.nodeValue.replace(/\u00a0/g, " "));
      else if (c.nodeName === "BR") out += "\n";
      else if (c.nodeName === "A" && c.dataset.person) out += `[@${ntEsc(c.textContent.replace(/^@/, "").trim())}](contact:${c.dataset.person})`;
      else if (c.nodeName === "A") {
        const href = ntHref(c.getAttribute("href")), t = inline(c);
        out += !href ? t : t === ntEsc(href) ? href : `[${t}](${href})`;
      } else if (c.nodeType === 1) out += inline(c);
    }
    return out;
  };
  const BLOCK = /^(P|DIV|H[1-6]|LI|UL|OL|BLOCKQUOTE|PRE|SECTION|ARTICLE)$/;
  const walk = (n) => {
    for (const c of n.childNodes) {
      if (c.nodeType === 1 && /^H[1-6]$/.test(c.nodeName)) {
        flush();
        const t = inline(c).replace(/\s+/g, " ").trim();
        if (t) blocks.push("## " + t);
      } else if (c.nodeName === "UL" && c.classList.contains("nt-checks")) {
        flush();
        const items = [...c.children].map((li) => [li.dataset.done ? "x" : " ", inline(li).replace(/\s+/g, " ").trim()]).filter(([, t]) => t);
        if (items.length) blocks.push(items.map(([d, t]) => `- [${d}] ${t}`).join("\n"));
      } else if (c.nodeType === 1 && BLOCK.test(c.nodeName)) {
        flush();
        if ([...c.childNodes].some((x) => x.nodeType === 1 && BLOCK.test(x.nodeName))) walk(c);
        else { cur = inline(c); flush(); }
      } else if (c.nodeType === 3) cur += ntEsc(c.nodeValue.replace(/\u00a0/g, " "));
      else if (c.nodeName === "BR") cur += "\n";
      else if (c.nodeType === 1) cur += inline({ childNodes: [c] });
    }
    flush();
  };
  walk(root);
  // a line of text that starts with # is text, not a heading
  return blocks.map((b) => (b.startsWith("## ") || b.startsWith("- [") ? b : b.replace(/^#/gm, "\\#"))).join("\n\n");
}

// ---------- reading one note
function ntRead(p) {
  const n = nt.open, art = el("article", undefined, "nt-note");
  art.append(el("h3", n.title, "nt-title"), el("p", "Created " + ntDate(n.created), "hint"));
  if (n.tags.length) art.append(ntTags(n.tags));
  const body = el("div", undefined, "nt-body");
  // a ticked checkbox is saved at once; then the text is drawn again from what was saved
  const tick = ntDo(async (i, box) => {
    const k = [...body.querySelectorAll("input[type=checkbox]")].indexOf(box);
    for (const b of body.querySelectorAll("input")) b.disabled = true;
    try {
      nt.open = await post("/api/notes/tick", { path: nt.open.path, hash: nt.open.hash, box: k, done: box.checked });
    } finally {
      draw();
      const again = body.querySelectorAll("input[type=checkbox]")[k];
      if (again) again.focus();
    }
  });
  const draw = () => {
    body.textContent = "";
    ntRender(nt.open.body, body, tick);
    if (!nt.open.body.trim()) body.append(el("p", "No text yet.", "hint"));
  };
  draw();
  body.onclick = (ev) => {  // a person opens their contact
    const a = ev.target.closest("a[data-person]");
    if (!a) return;
    ev.preventDefault();
    ntOpenPerson(a.dataset.person);
  };
  art.append(body);
  const row = el("div", undefined, "row");
  row.append(btn("Back to notes", () => { nt.open = null; showNotes(); }),
    btn("Edit", () => { nt.editing = true; nt.dirty = false; showNotes(); }, "main"),
    btn("Delete", ntDo(async () => {
      if (!(await question({ title: `Delete ${n.title}?`, text: "It goes to the Trash, where you can bring it back.", ok: "Delete", danger: true }))) return;
      await post("/api/trash", { path: n.path });
      nt.open = null;
      await showNotes(`${n.title} is in the Trash.`);
    }), "danger"));
  p.append(row, art);
}

// ---------- writing
function ntEditor(p) {
  const n = nt.open, f = el("form", undefined, "nt-edit"), title = el("input"), tags = el("input"), list = el("datalist");
  title.id = "nt-title"; title.placeholder = "Title"; title.maxLength = 150; title.value = n ? n.title : "";
  const lt = el("label", "Title"); lt.htmlFor = "nt-title";
  tags.id = "nt-tags-in"; tags.placeholder = "work, ideas"; tags.value = n ? n.tags.join(", ") : ""; tags.autocomplete = "off";
  tags.setAttribute("list", "nt-known");
  list.id = "nt-known";
  for (const [t] of nt.list.tags) { const o = el("option"); o.value = t; list.append(o); }
  const lg = el("label", "Tags (separate them with commas)"); lg.htmlFor = "nt-tags-in";
  const ed = el("div", undefined, "nt-editor");
  ed.id = "nt-editor"; ed.contentEditable = "true"; ed.setAttribute("role", "textbox"); ed.setAttribute("aria-multiline", "true");
  ed.setAttribute("aria-label", "Note text");
  ntRender(n ? n.body : "", ed);
  if (!ed.childNodes.length) ed.append(el("p"));
  // the buttons keep the text selected: they act on mousedown
  const tool = (text, label, fn) => {
    const b = btn(text, () => {}, "chip"); b.title = label; b.setAttribute("aria-label", label);
    b.onmousedown = (ev) => ev.preventDefault();
    b.onclick = () => { fn(); ed.focus(); nt.dirty = true; };
    return b;
  };
  const bar = el("div", undefined, "tools nt-tools");
  bar.setAttribute("role", "toolbar"); bar.setAttribute("aria-label", "Text style");
  bar.append(tool("Heading", "Make this line a heading", () => ntBlock(ed, "h3")), tool("Body", "Make this line body text", () => ntBlock(ed, "p")),
    tool("Checkbox", "Make these lines checkboxes, or checkboxes back into text", () => ntChecks(ed)),
    tool("Person", "Link a person from Contacts (or type @)", () => ntPerson(ed, false)),
    tool("Link", "Add a link (Ctrl+K)", () => ntLink(ed)), tool("Remove link", "Remove the link here", () => ntUnlink(ed)));
  const when = el("p", n ? "Created " + ntDate(n.created) : "The date and time are added when you save.", "hint");
  const save = el("button", "Save", "main"); save.type = "submit";
  const row = el("div", undefined, "row");
  row.append(save, btn("Cancel", () => ntLeave()));
  f.append(lt, title, lg, tags, list, when, bar, ed, row);
  for (const x of [title, tags]) x.oninput = () => { nt.dirty = true; };
  ed.oninput = (ev) => {
    nt.dirty = true;
    if (!ev.data || !ev.data.endsWith("@")) return;  // @ at the start of a word picks a person
    const r = ntRange(ed), t = r && r.startContainer.nodeType === 3 ? r.startContainer.nodeValue : "";
    if (r && (r.startOffset < 2 || /\s/.test(t[r.startOffset - 2]))) ntPerson(ed, true);
  };
  ed.onpaste = (ev) => {  // pasted text comes in plain: no styles from other pages
    ev.preventDefault();
    document.execCommand("insertText", false, ev.clipboardData.getData("text/plain"));
  };
  ed.onkeydown = (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); ntLink(ed); nt.dirty = true; return; }
    const li = ntLi(ed);
    if (!li) return;
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); ntToggle(li); }  // tick or untick
    else if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); ntSplit(ed, li); nt.dirty = true; }
    else if (ev.key === "Backspace" && ntAtStart(ed, li)) { ev.preventDefault(); ntUnlist(li); nt.dirty = true; }
  };
  f.onkeydown = (ev) => { if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") { ev.preventDefault(); f.requestSubmit(); } };
  ed.onclick = (ev) => {  // Ctrl+click opens a link while writing
    if (ev.target.nodeName === "LI" && ed.contains(ev.target) && ev.offsetX < 28) { ntToggle(ev.target); return; }  // the box
    const a = ev.target.closest("a");
    if (a && (ev.ctrlKey || ev.metaKey) && NT_SAFE.test(a.href)) window.open(a.href, "_blank", "noopener,noreferrer");
  };
  f.onsubmit = ntDo(async (ev) => {
    ev.preventDefault();
    const body = { title: title.value.trim(), body: ntMarkdown(ed), tags: tags.value.split(",").map((t) => t.trim()).filter(Boolean) };
    save.disabled = true;
    try {
      nt.open = n ? await post("/api/notes/save", { ...body, path: n.path, hash: n.hash }) : await post("/api/notes/new", body);
    } finally { save.disabled = false; }
    nt.editing = false; nt.dirty = false;
    await showNotes("Saved.");
  });
  p.append(f);
  document.execCommand("defaultParagraphSeparator", false, "p");
  (n ? ed : title).focus();
}

// from an Ask source: the list, or one note
async function openNote(path) {
  try {
    Object.assign(nt, { editing: false, dirty: false, tag: "", q: "", open: path === "notes" ? null : await get("/api/notes/one", { path }) });
  } catch (e) { say(e.message, true); return; }
  if (tab === "notes") await showNotes(); else go("notes");
}

async function ntLeave() {
  if (nt.dirty && !(await question({ title: "Close without saving?", text: "What you wrote will be lost.", ok: "Close", danger: true }))) return;
  nt.editing = false; nt.dirty = false;
  showNotes();
}

function ntBlock(ed, tag) {
  const li = ntLi(ed);
  if (li) ntUnlist(li, tag);
  else document.execCommand("formatBlock", false, tag);
}

// ---------- checkboxes in the editor: <ul class="nt-checks"><li data-done="1">…</li></ul>
function ntLi(ed) {
  const r = ntRange(ed);
  if (!r) return null;
  const n = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement;
  const li = n.closest("li");
  return li && ed.contains(li) && li.parentElement.classList.contains("nt-checks") ? li : null;
}
const ntToggle = (li) => { li.dataset.done = li.dataset.done ? "" : "1"; nt.dirty = true; };
function ntCaret(node, atEnd) {
  const r = document.createRange(), s = getSelection();
  r.selectNodeContents(node); r.collapse(!atEnd);
  s.removeAllRanges(); s.addRange(r);
}
const ntNewLi = () => { const li = el("li"); li.dataset.done = ""; return li; };
const ntFill = (e) => { if (!e.textContent && !e.querySelector("br")) e.append(el("br")); return e; };

function ntAtStart(ed, li) {
  const r = ntRange(ed);
  if (!r || !r.collapsed) return false;
  const before = document.createRange();
  before.setStart(li, 0); before.setEnd(r.startContainer, r.startOffset);
  return before.toString() === "";
}

// Enter: a new checkbox after this one; on an empty one, back to text
function ntSplit(ed, li) {
  if (!li.textContent.trim()) { ntUnlist(li); return; }
  const r = ntRange(ed);
  r.deleteContents();
  const tail = document.createRange();
  tail.setStart(r.startContainer, r.startOffset);
  tail.setEnd(li, li.childNodes.length);
  const next = ntNewLi();
  next.append(tail.extractContents());
  if (!next.textContent) next.textContent = "";
  li.after(ntFill(next));
  if (!li.textContent) { li.textContent = ""; ntFill(li); }
  ntCaret(next, false);
}

// a checkbox back into a line of text; the boxes after it stay a list of their own
function ntUnlist(li, tag = "p") {
  const ul = li.parentElement, after = [...ul.children].slice([...ul.children].indexOf(li) + 1);
  const e = el(tag);
  e.append(...li.childNodes);
  ul.after(ntFill(e));
  if (after.length) { const rest = el("ul", undefined, "nt-checks"); rest.append(...after); e.after(rest); }
  li.remove();
  if (!ul.children.length) ul.remove();
  ntCaret(e, true);
  return e;
}

// the Checkbox button: the lines here become checkboxes, or a checkbox becomes text again
function ntChecks(ed) {
  const li = ntLi(ed);
  if (li) { ntUnlist(li); return; }
  const r = ntRange(ed);
  if (!r) { ntSay("Click in the text first.", true); return; }
  let b = r.startContainer;
  while (b !== ed && b.parentNode !== ed) b = b.parentNode;
  if (b === ed) { b = el("p"); ed.append(b); }
  else if (b.nodeType !== 1) { const p = el("p"); b.replaceWith(p); p.append(b); b = p; }
  const ul = el("ul", undefined, "nt-checks");
  let cur = ntNewLi();
  for (const c of [...b.childNodes]) {
    if (c.nodeName === "BR") { ul.append(cur); cur = ntNewLi(); } else cur.append(c);
  }
  ul.append(cur);
  for (const x of [...ul.children]) if (!x.textContent.trim() && ul.children.length > 1) x.remove();
  ntFill(ul.lastElementChild);
  b.replaceWith(ul);
  ntCaret(ul.lastElementChild, true);
}

function ntRange(ed) {
  const s = getSelection();
  return s.rangeCount && ed.contains(s.getRangeAt(0).commonAncestorContainer) ? s.getRangeAt(0).cloneRange() : null;
}

async function ntLink(ed) {
  const range = ntRange(ed);
  if (!range) { ntSay("Click in the text first, or select the words for the link.", true); return; }
  const old = (range.startContainer.parentElement || ed).closest("a");
  const got = await question({ title: old ? "Change the link" : "Add a link", label: "Web address", value: old ? old.getAttribute("href") : "https://", ok: "Add" });
  if (got === null) return;
  const href = ntHref(got);
  if (!href || href === "https://") { ntSay("That is not a web or e-mail address.", true); return; }
  ed.focus();
  if (old) { old.href = href; return; }
  const a = el("a", range.collapsed ? got.trim() : range.toString());
  a.href = href;
  if (!range.collapsed) range.deleteContents();
  range.insertNode(a);
  const s = getSelection(), after = document.createRange();
  after.setStartAfter(a); after.collapse(true); s.removeAllRanges(); s.addRange(after);
  nt.dirty = true;
}

function ntUnlink(ed) {
  const range = ntRange(ed);
  const a = range && (range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement).closest("a");
  if (!a || !ed.contains(a)) { ntSay("Click inside a link first.", true); return; }
  a.replaceWith(...a.childNodes);
}

// ---------- people from Contacts
function ntChip(id, label) {
  const c = nt.people.find((x) => x.id === id), a = el("a", "@" + (c ? personName(c) : label || "someone"), "nt-person");
  a.href = "contact:" + id; a.dataset.person = id; a.contentEditable = "false";
  if (!c) { a.classList.add("gone"); a.title = "Not in Contacts any more"; }
  return a;
}

async function ntOpenPerson(id) {
  const c = nt.people.find((x) => x.id === id);
  if (!c) { ntSay("This person is not in Contacts any more.", true); return; }
  if (await editPerson(c)) { ({ contacts: nt.people } = await get("/api/contacts")); await showNotes("Contact saved."); }
}

async function ntPerson(ed, typed) {
  const range = ntRange(ed);
  if (!range) { ntSay("Click in the text first.", true); return; }
  if (!nt.people.length) { ntSay("You have no contacts yet. Add them in Tools, Contacts.", true); return; }
  const got = await question({ title: "Link a person", text: "Pick someone from Contacts. Ask can then use their details with this note.",
    label: "Person", ok: "Link", value: nt.people[0].id,
    options: nt.people.map((c) => ({ value: c.id, label: [personName(c), c.companies[0]].filter(Boolean).join(" · ") })) });
  ed.focus();
  const s = getSelection();
  s.removeAllRanges(); s.addRange(range);
  if (!got) return;
  const r = range.cloneRange();
  if (typed && r.startContainer.nodeType === 3 && r.startOffset > 0 && r.startContainer.nodeValue[r.startOffset - 1] === "@") {
    r.setStart(r.startContainer, r.startOffset - 1);
  }
  r.deleteContents();
  const a = ntChip(got), space = document.createTextNode("\u00a0");
  r.insertNode(space); r.insertNode(a);
  const after = document.createRange();
  after.setStartAfter(space); after.collapse(true); s.removeAllRanges(); s.addRange(after);
  nt.dirty = true;
}
