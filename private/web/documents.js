"use strict";
// ---------- Documents: a review with feedback, or a Word template filled in. Uses space.js's helpers and business.js's raw.
// The model on this computer reads one part at a time; code checks every quote it gives. Originals are never changed.
const dm = { view: "review", meta: null, file: "", template: "", fields: null, preview: null, timer: 0, filter: "" };
const DM_VIEWS = [["review", "Review"], ["fill", "Fill a template"], ["lists", "Checklists"]];
const DM_IMPORTANCE = { high: "High importance", medium: "Medium importance", low: "Low importance" };
const dmName = (path) => path.split("/").at(-1);

async function showDocuments(note = "", bad = false) {
  dm.meta = await get("/api/docs");
  const box = $("documents"), p = el("div", undefined, "panel"), head = el("div", undefined, "tools");
  head.setAttribute("role", "group"); head.setAttribute("aria-label", "Documents");
  for (const [k, name] of DM_VIEWS) {
    const b = btn(name, () => { dm.view = k; showDocuments(); }, "chip");
    b.setAttribute("aria-pressed", dm.view === k); head.append(b);
  }
  const msg = el("p", note, bad ? "error" : "");
  msg.setAttribute("role", "status"); msg.id = "dm-msg";
  p.append(el("h2", "Documents"), head, msg);
  const body = el("div");
  p.append(body);
  box.textContent = ""; box.append(p);
  if (dm.view === "review") dmReview(body);
  else if (dm.view === "fill") dmFill(body);
  else dmLists(body);
}
const dmSay = (t, bad) => { const m = $("dm-msg"); if (m) { m.textContent = t; m.className = bad ? "error" : ""; } };

// a list of the files to choose from, with a search box and an upload button
function dmPicker(body, templatesOnly, chosen, onPick) {
  const wrap = el("div", undefined, "dm-pick"), find = el("input"), sel = el("select"), up = el("input");
  find.placeholder = "Search file names"; find.setAttribute("aria-label", "Search file names"); find.value = dm.filter;
  sel.setAttribute("aria-label", templatesOnly ? "Template" : "Document");
  const fill = () => {
    const q = find.value.trim().toLowerCase();
    sel.textContent = "";
    const none = el("option", templatesOnly ? "Choose a Word template" : "Choose a document"); none.value = ""; sel.append(none);
    for (const f of dm.meta.files) {
      if (templatesOnly && !f.template) continue;
      if (q && !f.path.toLowerCase().includes(q) && f.path !== chosen) continue;
      const o = el("option", `${dmName(f.path)} · ${f.path.split("/").slice(0, -1).join("/") || "/"}`); o.value = f.path; sel.append(o);
    }
    sel.value = chosen;
  };
  find.oninput = () => { dm.filter = find.value; fill(); };
  fill();
  sel.onchange = () => onPick(sel.value);
  up.type = "file"; up.hidden = true; up.accept = templatesOnly ? ".docx,.dotx" : ".docx,.dotx,.pdf,.odt,.txt,.md";
  up.onchange = act(async () => {
    const f = up.files[0];
    if (!f) return;
    dmSay("Uploading…");
    const r = await raw("/api/upload?" + new URLSearchParams({ dir: "documents", name: f.name }), f);
    await showDocuments(`Uploaded to Documents: ${f.name}`);
    onPick(r.path);
  });
  const row = el("div", undefined, "row");
  row.append(sel, btn("Upload…", () => up.click()));
  wrap.append(find, row, up);
  body.append(wrap);
}

// ---------- review
function dmReview(body) {
  body.append(el("p", "Choose a document and a checklist. The AI on this computer reads it part by part and gives feedback. " +
    "Each point quotes the words it is about; points whose quote is not in the document are left out. The review is saved next to the file.", "hint"));
  dmPicker(body, false, dm.file, (path) => { dm.file = path; showDocuments(); });
  const job = dm.meta.job;
  if (dm.file) {
    const lists = Object.keys(dm.meta.checklists), sel = el("select"), cb = el("input"), lab = el("label", undefined, "check");
    for (const n of lists) { const o = el("option", n); o.value = n; sel.append(o); }
    sel.value = lists.includes(dm.checklist) ? dm.checklist : lists[0];
    sel.onchange = () => { dm.checklist = sel.value; };
    sel.id = "dm-list";
    const l = el("label", "Checklist"); l.htmlFor = "dm-list";
    body.append(l, sel);
    const word = /\.(docx|dotx)$/i.test(dm.file);
    cb.type = "checkbox"; cb.checked = word;
    lab.append(cb, " Also make a copy of the Word file with the feedback as comments in the margin");
    if (word) body.append(lab);
    const go = btn("Review", act(async () => {
      dm.checklist = sel.value;
      await post("/api/docs/review", { path: dm.file, checklist: sel.value, comments: word && cb.checked });
      dmFollow();
    }), "main");
    go.disabled = !job.done; go.id = "dm-go";
    body.append(el("div", undefined, "tools"));
    body.lastChild.append(go);
  }
  const out = el("div"); out.id = "dm-job"; body.append(out);
  dmJob(job);
  if (!job.done) dmFollow();
}

function dmFollow() {
  clearTimeout(dm.timer);
  const tick = async () => {
    if (tab !== "documents") return;
    let j;
    try { j = await get("/api/docs/job"); } catch { return; }
    dmJob(j);
    if (j.done) { dm.meta.files = (await get("/api/docs")).files; return; }
    dm.timer = setTimeout(tick, 1000);
  };
  tick();
}

function dmJob(j) {
  const out = $("dm-job");
  if ($("dm-go")) $("dm-go").disabled = !j.done;
  if (!out || !j.id || j.kind !== "review") return;
  out.textContent = "";
  if (!j.done) {
    const p = el("div", undefined, "dm-progress");
    p.append(el("p", j.steps.at(-1) || "Starting…"), el("p", "This takes a few minutes for a long document. You can leave this page; it keeps going.", "hint"),
      btn("Stop", act(async () => { await post("/api/docs/stop", {}); }), "danger"));
    out.append(p);
    return;
  }
  if (j.error) { out.append(el("p", j.error, "error")); return; }
  const r = j.result, links = el("div", undefined, "tools");
  out.append(el("h3", `Review of ${dmName(r.path)}`), el("p", `Checklist: ${r.checklist}. Model: ${r.model}. Check each point yourself before you act on it.`, "hint"));
  links.append(btn("Open the saved review", () => view(r.report)));
  if (r.copy) links.append(btn(`Open the Word copy with ${r.placed} comment${r.placed === 1 ? "" : "s"}`, () => view(r.copy)));
  out.append(links);
  if (r.summary) out.append(el("h4", "Overall"), el("p", r.summary));
  if (r.structure.length) {
    out.append(el("h4", "The whole document"));
    const ul = el("ul", undefined, "dm-findings");
    for (const x of r.structure) { const li = el("li"); li.append(el("span", x.problem), el("small", x.suggestion)); ul.append(li); }
    out.append(ul);
  }
  for (const imp of ["high", "medium", "low"]) {
    const got = r.findings.filter((f) => f.importance === imp);
    if (!got.length) continue;
    out.append(el("h4", `${DM_IMPORTANCE[imp]} (${got.length})`));
    const ul = el("ul", undefined, "dm-findings " + imp);
    for (const f of got) {
      const li = el("li");
      li.append(el("q", f.quote));
      if (f.where) li.append(el("small", f.where, "dm-where"));
      li.append(el("span", f.problem), el("small", f.suggestion));
      if (f.by === "check") li.append(el("small", "Found by a check, not the AI", "dm-where"));
      ul.append(li);
    }
    out.append(ul);
  }
  if (!r.findings.length && !r.structure.length) out.append(el("p", "No problems were found."));
  if (r.dropped) out.append(el("p", `${r.dropped} more suggestion${r.dropped === 1 ? " was" : "s were"} left out: the quoted words are not in the document.`, "hint"));
}

// ---------- templates
function dmFill(body) {
  body.append(el("p", "Mark each field in the Word file like {{client_name}}. For text the AI should write, add what to write: " +
    "{{summary | 2 sentences about the job}}. Word content controls with a title or tag work too. The template is never changed: " +
    "a filled copy is saved next to it.", "hint"));
  dmPicker(body, true, dm.template, act(async (path) => {
    dm.template = path; dm.fields = null; dm.preview = null;
    if (path) dm.fields = await post("/api/docs/fields", { path });
    showDocuments();
  }));
  if (!dm.template || !dm.fields) return;
  const fs = dm.fields.fields, srcs = dm.fields.sources;
  const uses = (pre) => fs.some((f) => f.source.startsWith(pre));
  body.append(el("h3", "Fields"), el("p", "Choose where each value comes from. Your choices are remembered for this template.", "hint"));
  const table = el("div", undefined, "dm-fields");
  for (const f of fs) {
    const row = el("div", undefined, "dm-field"), name = el("div", undefined, "dm-fname"), sel = el("select"), extra = el("div");
    name.append(el("strong", f.label), el("small", (f.count > 1 ? `${f.count} places` : "1 place") + (f.kind === "control" ? " · content control" : "")));
    sel.setAttribute("aria-label", `Where ${f.label} comes from`);
    for (const [k, t] of Object.entries(srcs)) { const o = el("option", t); o.value = k; sel.append(o); }
    sel.value = f.source;
    const draw = () => {
      extra.textContent = "";
      if (f.source === "typed") {
        const i = el(f.instruction ? "textarea" : "input"); i.value = f.typed || ""; i.placeholder = "Value"; i.maxLength = 5000;
        i.setAttribute("aria-label", `Value for ${f.label}`); i.oninput = () => { f.typed = i.value; };
        extra.append(i);
      } else if (f.source === "ai") {
        const i = el("input"); i.value = f.instruction; i.placeholder = "What to write, such as: 2 sentences about the job"; i.maxLength = 300;
        i.setAttribute("aria-label", `What the AI writes for ${f.label}`); i.oninput = () => { f.instruction = i.value; };
        extra.append(i);
      }
    };
    sel.onchange = () => { const before = [uses("company"), uses("client"), uses("contact"), uses("ai")].join(); f.source = sel.value; draw(); if (before !== [uses("company"), uses("client"), uses("contact"), uses("ai")].join()) showDocuments(); };
    draw();
    row.append(name, sel, extra); table.append(row);
  }
  body.append(table);
  // the saved details some fields come from
  if (uses("company") || uses("client")) {
    const co = el("select"), cl = el("select");
    co.setAttribute("aria-label", "Company"); cl.setAttribute("aria-label", "Client");
    const none = el("option", "Choose a company"); none.value = ""; co.append(none);
    for (const c of dm.meta.companies) { const o = el("option", c.name); o.value = c.id; co.append(o); }
    co.value = dm.company || "";
    const clients = () => {
      cl.textContent = "";
      const n = el("option", "Choose a client"); n.value = ""; cl.append(n);
      for (const c of dm.meta.companies.find((x) => x.id === co.value)?.clients || []) { const o = el("option", c.name); o.value = c.id; cl.append(o); }
      cl.value = dm.client || "";
      cl.hidden = !uses("client");
    };
    co.onchange = () => { dm.company = co.value; dm.client = ""; clients(); };
    cl.onchange = () => { dm.client = cl.value; };
    clients();
    const l = el("label", uses("client") ? "Company and client" : "Company");
    body.append(l, co, cl);
    if (!dm.meta.companies.length) body.append(el("p", "No companies yet. Add them in Settings.", "hint"));
  }
  if (uses("contact")) {
    const ct = el("select");
    ct.setAttribute("aria-label", "Contact");
    const n = el("option", "Choose a contact"); n.value = ""; ct.append(n);
    for (const c of dm.meta.contacts) { const o = el("option", c.name); o.value = c.id; ct.append(o); }
    ct.value = dm.contact || "";
    ct.onchange = () => { dm.contact = ct.value; };
    body.append(el("label", "Contact"), ct);
  }
  if (uses("ai")) {
    const notes = el("textarea");
    notes.rows = 5; notes.maxLength = 6000; notes.value = dm.notes || "";
    notes.placeholder = "Facts for the AI: what the document is about, names, numbers, dates. It uses only these and the fields above, and leaves a field empty when they do not say.";
    notes.setAttribute("aria-label", "Notes for the AI"); notes.oninput = () => { dm.notes = notes.value; };
    body.append(el("label", "Notes for the AI"), notes);
  }
  const go = btn(uses("ai") ? "Fill in and let the AI write its fields" : "Fill in", act(async () => {
    go.disabled = true;
    dmSay(uses("ai") ? "The AI is writing… this can take a minute." : "Filling in…");
    try {
      dm.preview = await post("/api/docs/preview", {
        path: dm.template, company: dm.company || "", client: dm.client || "", contact: dm.contact || "", notes: dm.notes || "",
        chosen: Object.fromEntries(fs.map((f) => [f.key, { source: f.source, instruction: f.instruction || "" }])),
        typed: Object.fromEntries(fs.filter((f) => f.source === "typed").map((f) => [f.key, f.typed || ""])),
      });
      dmSay("");
      dmPreview();
    } catch (e) { dmSay(e.message, true); }
    go.disabled = false;
  }), "main");
  const t = el("div", undefined, "tools"); t.append(go); body.append(t);
  const pv = el("div"); pv.id = "dm-preview"; body.append(pv);
  if (dm.preview) dmPreview();
}

function dmPreview() {
  const box = $("dm-preview"), pv = dm.preview, srcs = dm.fields.sources;
  box.textContent = "";
  box.append(el("h3", "Check before the copy is made"), el("p", "Change anything here. Empty fields are left as they are in the copy.", "hint"));
  if (pv.empty.length) box.append(el("p", `Empty: ${pv.empty.join(", ")}`, "error"));
  for (const [k, v] of Object.entries(pv.values)) {
    const row = el("div", undefined, "dm-field" + (v.value ? "" : " empty")), name = el("div", undefined, "dm-fname"), i = el("textarea");
    name.append(el("strong", v.label), el("small", srcs[v.source] || v.source, v.source === "ai" ? "dm-ai" : ""));
    i.value = v.value; i.rows = Math.min(6, Math.max(1, Math.ceil(v.value.length / 60))); i.maxLength = 5000;
    i.setAttribute("aria-label", `Value for ${v.label}`);
    i.oninput = () => { v.value = i.value; row.classList.toggle("empty", !i.value.trim()); };
    row.append(name, i); box.append(row);
  }
  const name = el("input");
  name.id = "dm-out"; name.maxLength = 120; name.value = dm.outName || dmName(dm.template).replace(/\.(docx|dotx)$/i, "") + " – filled";
  name.oninput = () => { dm.outName = name.value; };
  const l = el("label", "Name of the filled copy"); l.htmlFor = "dm-out";
  const make = btn("Make the filled copy", act(async () => {
    const r = await post("/api/docs/make", { path: dm.template, name: name.value, values: Object.fromEntries(Object.entries(pv.values).map(([k, v]) => [k, v.value])) });
    const done = el("div", undefined, "dm-done");
    done.append(el("p", `Saved: ${r.path}`), btn("Open it", () => view(r.path)));
    if (r.left.length) done.append(el("p", `Still in the copy, not filled: ${r.left.join(", ")}`, "error"));
    box.append(done);
    dm.meta.files = (await get("/api/docs")).files;
  }), "main");
  const t = el("div", undefined, "tools"); t.append(make);
  box.append(l, name, t);
}

// ---------- checklists
function dmLists(body) {
  body.append(el("p", "The questions a review checks. Write one question per line. Changes apply to the next review.", "hint"));
  const rows = [];
  const add = (name = "", qs = []) => {
    const card = el("div", undefined, "cardrow"), n = el("input"), q = el("textarea");
    n.value = name; n.maxLength = 60; n.placeholder = "Name, such as: Grant application"; n.setAttribute("aria-label", "Checklist name");
    q.value = qs.join("\n"); q.rows = Math.max(3, qs.length + 1); q.setAttribute("aria-label", "Questions, one per line");
    const r = { n, q };
    card.append(n, q, btn("Remove", () => { rows.splice(rows.indexOf(r), 1); card.remove(); }, "danger"));
    rows.push(r); list.append(card);
  };
  const list = el("div");
  body.append(list);
  for (const [n, qs] of Object.entries(dm.meta.checklists)) add(n, qs);
  const t = el("div", undefined, "tools");
  t.append(btn("Add a checklist", () => add()), btn("Save", act(async () => {
    const out = {};
    for (const r of rows) if (r.n.value.trim()) out[r.n.value.trim()] = r.q.value.split("\n").map((x) => x.trim()).filter(Boolean);
    await post("/api/docs/checklists", { checklists: out });
    showDocuments("Saved.");
  }), "main"));
  body.append(t);
}
