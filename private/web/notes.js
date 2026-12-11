"use strict";
// ---------- Notes: dated notes with tags, headings and links. Uses space.js's helpers.
// A note is a Markdown file in the Notes folder: "## " lines are headings, [text](address) are links.
const nt = { list: null, open: null, editing: false, tag: "", q: "", dirty: false };
const NT_SAFE = /^(https?:\/\/|mailto:)/i;
// "2026-12-11 14:05" as "11/12/2026 14:05"
const ntDate = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d:\d\d)/.exec(s || ""); return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : s || ""; };

async function showNotes(note = "", bad = false) {
  nt.list = await get("/api/notes");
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
    if (NT_SAFE.test(href)) {
      const a = el("a", label || href); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; into.append(a);
    } else add(label);
    at = m.index + m[0].length;
  }
  add(plain(text.slice(at)));
}

function ntRender(body, into) {
  for (const block of body.split(/\n\s*\n/)) {
    const b = block.replace(/^\n+|\s+$/g, "");
    if (!b) continue;
    const h = /^#{1,6} (.*)$/s.exec(b);
    const e = el(h ? "h3" : "p");
    ntInline(h ? h[1].replace(/\n/g, " ") : b, e);
    into.append(e);
  }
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
  // a paragraph that starts with # is text, not a heading
  return blocks.map((b) => (b.startsWith("## ") ? b : b.replace(/^#/, "\\#"))).join("\n\n");
}

// ---------- reading one note
function ntRead(p) {
  const n = nt.open, art = el("article", undefined, "nt-note");
  art.append(el("h3", n.title, "nt-title"), el("p", "Created " + ntDate(n.created), "hint"));
  if (n.tags.length) art.append(ntTags(n.tags));
  const body = el("div", undefined, "nt-body");
  ntRender(n.body, body);
  if (!n.body.trim()) body.append(el("p", "No text yet.", "hint"));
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
  bar.append(tool("Heading", "Make this line a heading", () => ntBlock("h3")), tool("Body", "Make this line body text", () => ntBlock("p")),
    tool("Link", "Add a link (Ctrl+K)", () => ntLink(ed)), tool("Remove link", "Remove the link here", () => ntUnlink(ed)));
  const when = el("p", n ? "Created " + ntDate(n.created) : "The date and time are added when you save.", "hint");
  const save = el("button", "Save", "main"); save.type = "submit";
  const row = el("div", undefined, "row");
  row.append(save, btn("Cancel", () => ntLeave()));
  f.append(lt, title, lg, tags, list, when, bar, ed, row);
  for (const x of [title, tags]) x.oninput = () => { nt.dirty = true; };
  ed.oninput = () => { nt.dirty = true; };
  ed.onpaste = (ev) => {  // pasted text comes in plain: no styles from other pages
    ev.preventDefault();
    document.execCommand("insertText", false, ev.clipboardData.getData("text/plain"));
  };
  ed.onkeydown = (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); ntLink(ed); nt.dirty = true; }
  };
  f.onkeydown = (ev) => { if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") { ev.preventDefault(); f.requestSubmit(); } };
  ed.onclick = (ev) => {  // Ctrl+click opens a link while writing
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

function ntBlock(tag) { document.execCommand("formatBlock", false, tag); }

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
