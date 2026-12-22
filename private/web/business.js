"use strict";
// Settings, companies, clients, invoices and portfolio. Loaded after space.js and uses its helpers.
let firms = [], draft = null, draftDirty = false, setDirty = false;
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const euro = (c) => `${Math.floor(c / 100).toString().replace(/\B(?=(\d{3})+$)/g, " ")},${String(c % 100).padStart(2, "0")} €`;
const num = (t) => { const v = String(t || "").replace(/[\s €]/g, "").replace(",", "."); return /^\d+(\.\d+)?$/.test(v) ? Number(v) : 0; };
const raw = async (path, body) => (await call(path, { method: "POST", body, headers: { "Content-Type": "application/octet-stream" } })).json();
const firm = (id) => firms.find((f) => f.id === id);
let dateNo = 0;

function clearBusiness() {
  draft = null; draftDirty = setDirty = vaultDirty = false; firms = [];
  $("settings").textContent = ""; $("invoices").textContent = ""; $("incognito").textContent = ""; $("contacts").textContent = ""; people = []; $("calendar").textContent = ""; cal.month = cal.picked = null; $("todo").textContent = ""; td.lists = []; td.sel = null; $("reminders").textContent = ""; $("documents").textContent = ""; $("home").textContent = ""; $("notes-page").textContent = ""; $("topics").textContent = ""; if (typeof tp !== "undefined") Object.assign(tp, { list: [], open: null, editing: false, q: "" }); if (typeof nt !== "undefined") Object.assign(nt, { list: null, open: null, editing: false, tag: "", q: "" }); if (typeof hm !== "undefined") Object.assign(hm, { data: null, open: "", found: null, ask: "" }); if (typeof dm !== "undefined") Object.assign(dm, { meta: null, file: "", template: "", fields: null, preview: null, notes: "", company: "", client: "", contact: "", outName: "" }); clearInterval(incTimer); $("form-body").textContent = "";
}
async function loadFirms() {
  const r = await get("/api/companies");
  firms = r.companies;
  return r;
}

// a set of labelled fields; returns a function that reads them
function fields(box, list, data = {}, onChange) {
  const grid = el("div", undefined, "grid"), got = {};
  for (const [key, label, o = {}] of list) {
    const cell = el("div", undefined, o.wide ? "wide" : ""), id = "f" + ++dateNo;
    const i = el(o.options ? "select" : o.rows ? "textarea" : "input");
    i.id = id;
    if (o.rows) i.rows = o.rows; else if (!o.options) i.type = o.type || "text";
    if (o.type === "number-text") { i.type = "text"; i.inputMode = "decimal"; }
    if (!o.options && o.type !== "date" && o.type !== "checkbox") { i.maxLength = o.max || 300; i.placeholder = o.hint || ""; i.autocomplete = "off"; }
    for (const [v, t] of o.options || []) { const x = el("option", t); x.value = v; i.append(x); }
    if (o.type === "checkbox") {
      i.checked = !!data[key];
      const l = el("label", undefined, "check");
      l.append(i, " " + label); cell.append(l);
    } else {
      const l = el("label", label);
      l.htmlFor = id; i.value = data[key] ?? o.value ?? "";
      cell.append(l, i);
    }
    if (o.required) i.required = true;
    if (o.note) cell.append(el("p", o.note, "hint"));
    i.oninput = () => onChange?.();
    got[key] = i;
    grid.append(cell);
  }
  box.append(grid);
  const read = () => Object.fromEntries(Object.entries(got).map(([k, i]) => [k, i.type === "checkbox" ? i.checked : i.value.trim()]));
  read.inputs = got;
  return read;
}

// a window with fields. save() may throw; the window then stays open
let formDirty = false;
function openForm(title, ok, build, save) {
  $("form-title").textContent = title; $("form-ok").textContent = ok; $("form-msg").textContent = ""; $("form-body").textContent = "";
  formDirty = false;
  const read = build($("form-body"), () => { formDirty = true; });
  return new Promise((done) => {
    let result = null;
    $("form-form").onsubmit = async (ev) => {
      ev.preventDefault();
      $("form-ok").disabled = true;
      $("form-msg").textContent = ""; $("form-msg").className = "error";
      try { result = await save(read); formDirty = false; $("form").close(); }
      catch (e) { $("form-msg").textContent = e.message; }
      $("form-ok").disabled = false;
    };
    $("form").onclose = () => { $("form-body").textContent = ""; done(result); };
    $("form").showModal();
  });
}
async function closeForm() {
  if (formDirty && !(await question({ title: "Close without saving?", text: "What you typed will be lost.", ok: "Close", danger: true }))) return;
  formDirty = false;
  $("form").close();
}
$("form-close").onclick = closeForm;
$("form").addEventListener("cancel", (ev) => { if (formDirty) { ev.preventDefault(); closeForm(); } });
$("to-settings").onclick = () => { $("q").value = ""; go("settings"); };
window.addEventListener("beforeunload", (ev) => { if (setDirty || vaultDirty || draftDirty || formDirty) ev.preventDefault(); });

// ---------- settings

async function showSettings() {
  if (setDirty || vaultDirty) return;  // typed but not saved: keep it on the screen
  const [m, c] = [await get("/api/me"), await loadFirms()], box = $("settings");
  box.textContent = "";
  const vault = vaultPanel(), firmsBox = businesses(c), bar = el("div", undefined, "seg");
  vault.dataset.part = "vault"; firmsBox.dataset.part = "firms";
  bar.setAttribute("role", "tablist"); bar.setAttribute("aria-label", "Settings");
  for (const [k, name] of Object.entries(SETS)) { const t = btn(name, () => showSet(k)); t.dataset.set = k; t.setAttribute("role", "tab"); bar.append(t); }
  box.append(bar, personal(m), vault, firmsBox);
  showSet(setShown);
}
const SETS = { about: "About me", cv: "CV", ai: "AI", vault: "Password vault", firms: "Companies" };
let setShown = "about";  // one part of the settings shows at a time; what is typed in the others stays
function showSet(k) {
  setShown = k;
  for (const t of $("settings").querySelectorAll("[data-set]")) t.setAttribute("aria-selected", t.dataset.set === k);
  for (const e of $("settings").querySelectorAll("[data-part]")) e.hidden = !e.dataset.part.split(" ").includes(k);
  const cv = [...$("settings").querySelectorAll("button")].find((b) => b.textContent === "Export CV");
  if (cv) cv.hidden = k !== "about" && k !== "cv";
}

function personal(m) {
  const p = el("div", undefined, "panel"), msg = el("p");
  msg.setAttribute("role", "status");
  const about = el("div"), cv = el("div"), ai = el("div");  // the parts of this panel; one shows at a time, one button saves them all
  about.dataset.part = "about"; cv.dataset.part = "cv"; ai.dataset.part = "ai";
  p.dataset.part = "about cv ai";
  p.append(about, cv, ai);
  const dirty = () => { setDirty = true; msg.textContent = "Not saved yet."; msg.className = ""; };
  const read = fields(about, [["name", "Full name", { hint: "First and last name" }], ["email", "Email", { type: "email" }], ["phone", "Phone number", { type: "tel" }], ["address", "Address"],
    ["headline", "Profession", { max: 150, hint: "For example: Electrician and web designer" }], ["links", "Links", { max: 400, hint: "Website, LinkedIn, GitHub" }],
    ["about", "About me", { rows: 4, wide: true, max: 3000, hint: "A few sentences for the top of your CV" }]], m, dirty);
  // more of your details, for Incognito. They are not used in the CV.
  about.append(el("h3", "More contact details"), el("p", "For Incognito, which checks where these show up online. They are not put in the CV.", "hint"));
  const lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean);
  const contact = fields(about, [["other_emails", "Other emails", { rows: 3, max: 6000, hint: "One per line" }],
    ["other_phones", "Other phone numbers", { rows: 3, max: 6000, hint: "One per line, such as +372 5123 4567" }],
    ["usernames", "Usernames", { rows: 3, max: 6000, hint: "One per line: names you use on websites and apps" }]],
  { other_emails: m.other_emails.join("\n"), other_phones: m.other_phones.join("\n"), usernames: m.usernames.join("\n") }, dirty);
  about.append(el("h3", "Social media"), el("p", "Links to your profiles. Leave empty what you do not use.", "hint"));
  const social = fields(about, Object.entries(m.social_names).map(([k, n]) => [k, n, { max: 300, hint: "https://" }]), m.social, dirty);
  const others = fields(about, [["other_links", "Other profiles and links", { rows: 3, wide: true, max: 9000, hint: "One per line" }]], { other_links: m.other_links.join("\n") }, dirty);
  const extra = () => { const v = contact(); return { other_emails: lines(v.other_emails), other_phones: lines(v.other_phones), usernames: lines(v.usernames), other_links: lines(others().other_links), social: social() }; };
  // a list of cards, each with the same fields
  const cards = (title, hint, list, items, addText) => {
    const box = el("div"), all = [];
    const add = (data = {}, fresh) => {
      const card = el("div", undefined, "cardrow"), r = fields(card, list, data, dirty);
      card.append(btn("Remove", async () => {
        if (Object.values(r.inputs).some((i) => i.tagName !== "SELECT" && i.type !== "checkbox" && i.value.trim()) &&
          !(await question({ title: "Remove this entry?", text: "It is gone after you save.", ok: "Remove", danger: true }))) return;
        all.splice(all.indexOf(r), 1); card.remove(); dirty();
      }));
      all.push(r); box.append(card);
      if (fresh) Object.values(r.inputs)[0].focus();
    };
    items.forEach((i) => add(i));
    cv.append(el("h3", title));
    if (hint) cv.append(el("p", hint, "hint"));
    cv.append(box, btn(addText, () => add({}, true)));
    return () => all.map((r) => r());
  };
  const when = [["start", "Start", { max: 7, hint: "2021 or 09.2021" }], ["end", "End", { max: 7, hint: "2024 or 06.2024" }], ["now", "It still continues", { type: "checkbox" }]];
  const more = (hint) => ["text", "Description", { rows: 4, wide: true, max: 4000, hint }];
  const education = cards("Education", "", [["school", "School"], ["degree", "Degree, course or certificate"], ["place", "Place", { max: 100 }], ...when, more("What you studied")], m.education, "Add education");
  const experience = cards("Experience", "Add jobs, projects and volunteer work. The order does not matter: the CV puts the newest first.",
    [["kind", "Type", { options: Object.entries(m.kinds), value: "job" }], ["title", "Job title or project name", { max: 150 }], ["org", "Company or client", { max: 150 }], ["place", "Place", { max: 100 }], ...when, ["link", "Link"],
      more("What you did and what came of it. Start a line with - to make a list.")], m.experience, "Add a job or project");
  const skills = cards("Skills", "Languages can go here too, such as: English, fluent", [["name", "Skill", { max: 100 }], ["detail", "Level or details (optional)"]], m.skills, "Add a skill");
  cv.append(el("h3", "Interests"), el("p", "Write keywords with commas between them, such as: hiking, maps, Lapland", "hint"));
  const list = el("div"), rows = [];
  const add = (i = {}) => {
    const card = el("div", undefined, "cardrow"), r = fields(card, [["name", "Interest"], ["keywords", "Keywords", { max: 900 }]], { name: i.name, keywords: (i.keywords || []).join(", ") }, dirty);
    card.append(btn("Remove", () => { rows.splice(rows.indexOf(r), 1); card.remove(); dirty(); }));
    rows.push(r); list.append(card);
    return r;
  };
  m.interests.forEach(add);
  cv.append(list, btn("Add an interest", () => { add().inputs.name.focus(); }));
  ai.append(el("h3", "AI tone"));
  const tone = fields(ai, [["tone", "How should the AI sound?", { options: Object.entries(m.tones) }],
    ["tone_own", "My own words", { hint: "For example: calm, no jokes, short sentences" }]], m, () => { own(); dirty(); });
  const own = () => { tone.inputs.tone_own.parentElement.hidden = tone.inputs.tone.value !== "own"; };
  own();
  ai.append(el("p", "This is used for answers about My Space, here and in Chat. The main Chat cannot see these settings.", "hint"), el("h3", "Tasks and memory"), parallelRow(),
    el("p", "One at a time suits 8 GB of memory: My Space, Chat and Engineering wait for each other. Choose the same in all three. The models themselves are chosen in Chat: Options, Models and memory.", "hint"));
  const tools = el("div", undefined, "tools");
  tools.classList.add("savebar");
  const save = () => post("/api/me", { ...read(), ...tone(), ...extra(), education: education(), experience: experience(), skills: skills(), interests: rows.map((r) => { const v = r(); return { name: v.name, keywords: v.keywords.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 20) }; }) });
  const bad = (e) => { msg.textContent = e.message; msg.className = "error"; };
  tools.append(btn("Save", async () => {
    try { await save(); setDirty = false; msg.textContent = "Saved."; msg.className = ""; } catch (e) { bad(e); }
  }, "main"), btn("Export CV", async () => {
    try {
      await save(); setDirty = false; msg.textContent = "Saved."; msg.className = "";
      const r = await openForm("Export CV", "Export PDF", (box) => {
        box.append(el("p", "Your settings are saved. Choose what goes in the CV.", "hint"));
        return fields(box, [["lang", "Language of the headings", { options: [["en", "English"], ["et", "Estonian"]], note: "Your own text is not translated." }],
          ["address", "Include my address", { type: "checkbox" }], ["interests", "Include my interests", { type: "checkbox" }]], { lang: "en", address: true, interests: true });
      }, (get) => post("/api/me/cv", get()));
      if (!r) return;
      msg.textContent = `Saved as ${r.path}. `;
      msg.append(btn("Open it", () => view(r.path)));
      await download(r.path);
    } catch (e) { bad(e); }
  }));
  p.append(tools, msg);
  return p;
}

function parallelRow() {  // saved by itself, unlike the rest of the panel
  const l = el("label", "How AI tasks run"), s = el("select");
  for (const [v, t] of [["", "One model, one task at a time"], ["1", "Several at once"]]) { const o = el("option", t); o.value = v; s.append(o); }
  get("/api/parallel").then((r) => { s.value = r.parallel ? "1" : ""; }).catch(() => {});
  s.onchange = () => post("/api/parallel", { parallel: s.value === "1" }).catch(() => { s.value = s.value ? "" : "1"; });
  l.append(s);
  return l;
}

// ---------- password vault: its own password, and it locks by itself
let vaultDirty = false;
function vaultPanel() {
  const p = el("div", undefined, "panel"), body = el("div"), msg = el("p");
  msg.setAttribute("role", "status");
  p.append(el("h2", "Password vault"), el("p", "Your passwords, locked with a vault password of their own. They are never sent anywhere and Ask cannot see them. " +
    "Incognito can check them against leaked passwords: it sends only the first 5 letters of a fingerprint, never the password.", "hint"), body, msg);
  const say = (t, bad) => { msg.textContent = t; msg.className = bad ? "error" : ""; };
  const pw = (label, auto) => { const i = el("input"); i.type = "password"; i.maxLength = 500; i.autocomplete = auto; i.setAttribute("aria-label", label); i.placeholder = label; return i; };
  const show = async () => {
    body.textContent = ""; vaultDirty = false;
    let s;
    try { s = await get("/api/vault"); } catch (e) { say(e.message, true); return; }
    if (!s.exists) return start("Create a vault", "Choose a vault password, at least 10 characters. If you forget it, nobody can open the vault.", "/api/vault/create", true);
    if (!s.open) return start("Unlock", `The vault locks after ${s.idle_minutes} minutes without use, and when you sign out.`, "/api/vault/unlock", false);
    try { open((await get("/api/vault/entries")).entries); } catch { start("Unlock", "", "/api/vault/unlock", false); }
  };
  const start = (ok, hint, path, twice) => {
    const f = el("form", undefined, "tools"), a = pw("Vault password", twice ? "new-password" : "current-password"), b = pw("Vault password again", "new-password");
    f.append(a);
    if (twice) f.append(b);
    f.append(btn(ok, undefined, "main"));
    f.lastChild.type = "submit";
    f.onsubmit = async (ev) => {
      ev.preventDefault();
      if (twice && a.value !== b.value) return say("The two passwords are not the same.", true);
      say("Opening…");
      try { const r = await post(path, { password: a.value }); a.value = b.value = ""; say(""); open(r.entries); } catch (e) { say(e.message, true); }
    };
    body.append(el("p", hint, "hint"), f);
    a.focus();
  };
  const open = (entries) => {
    body.textContent = "";
    const list = el("div"), rows = [];
    const add = (e = {}, fresh) => {
      const row = el("div", undefined, "vaultrow"), where = el("input"), secret = pw("Password", "off");
      where.maxLength = 200; where.placeholder = "Where: website or app"; where.autocomplete = "off"; where.setAttribute("aria-label", "Where");
      where.value = e.where || ""; secret.value = e.password || "";
      where.oninput = secret.oninput = () => { vaultDirty = true; say("Not saved yet."); };
      const eye = btn("Show", () => { const hid = secret.type === "password"; secret.type = hid ? "text" : "password"; eye.textContent = hid ? "Hide" : "Show"; });
      const r = { where, secret };
      row.append(where, secret, eye, btn("Remove", () => { rows.splice(rows.indexOf(r), 1); row.remove(); vaultDirty = true; say("Not saved yet."); }));
      rows.push(r); list.append(row);
      if (fresh) where.focus();
    };
    entries.forEach((e) => add(e));
    if (!entries.length) add();
    const tools = el("div", undefined, "tools");
    tools.append(btn("Add a line", () => add({}, true)), btn("Save vault", async () => {
      try { const r = await post("/api/vault/save", { entries: rows.map((r) => ({ where: r.where.value, password: r.secret.value })) }); vaultDirty = false; say(`Saved ${r.entries.length} passwords.`); }
      catch (e) { say(e.message, true); }
    }, "main"), btn("Change vault password", async () => {
      await openForm("Change vault password", "Change", (box) => {
        const g = fields(box, [["old", "Old vault password", { type: "password" }], ["new", "New vault password", { type: "password", note: "At least 10 characters." }], ["again", "New password again", { type: "password" }]]);
        for (const i of Object.values(g.inputs)) i.autocomplete = "new-password";
        return g;
      }, async (get) => { const v = get(); if (v.new !== v.again) throw new Error("The two new passwords are not the same."); await post("/api/vault/password", { old: v.old, new: v.new }); });
    }), btn("Lock", async () => {
      if (vaultDirty && !(await question({ title: "Lock without saving?", text: "Changes since the last save will be lost.", ok: "Lock", danger: true }))) return;
      try { await post("/api/vault/lock", {}); } catch { /* it locks by itself too */ }
      say("Locked."); show();
    }));
    body.append(list, tools);
  };
  show();
  return p;
}

function businesses(c) {
  const p = el("div", undefined, "panel");
  p.append(el("h2", "Companies"), el("p", "Each company has its own folder, clients, services and invoices.", "hint"));
  for (const b of c.broken) p.append(el("p", `The saved details in “${b}” cannot be read. Nothing was deleted.`, "error"));
  for (const f of firms) {
    const d = el("div", undefined, "item"), t = el("span"), open = btn("", () => openCompany(f.id), "open");
    t.append(f.name, el("small", `${f.services.length} services, ${f.clients.length} clients`));
    open.append(el("span", "🏢", "icon"), t);
    const a = el("div", undefined, "acts");
    a.append(btn("Clients", () => showClients(f.id)), btn("Files", () => { $("q").value = ""; tab = "business"; dir = f.folder; load(); }), btn("New invoice", () => { startDraft(f.id); go("invoices"); }));
    d.append(open, a); p.append(d);
  }
  const tools = el("div", undefined, "tools");
  tools.append(btn("Add a company", () => addCompany(), "main"));
  p.append(tools);
  return p;
}
const refresh = async () => { if (tab === "settings") { if (setDirty || vaultDirty) await loadFirms(); else await showSettings(); } };

async function addCompany() {
  const id = await openForm("Add a company", "Create", (box, dirty) => fields(box, [["name", "Company name", { required: true }], ["reg", "Registration number"],
    ["website", "Website"], ["email", "Email", { type: "email" }], ["phone", "Phone number", { type: "tel" }], ["address", "Address"]], {}, dirty),
  async (read) => (await post("/api/companies", read())).id);
  if (!id) return null;
  await loadFirms(); await refresh();
  return openCompany(id).then(() => id);
}

async function openCompany(id) {
  await loadFirms();
  const f = firm(id);
  if (!f) return;
  const saved = await openForm(f.name, "Save", (box, dirty) => {
    const main = fields(box, [["name", "Company name", { required: true }], ["reg", "Registration number"], ["website", "Website"], ["email", "Email", { type: "email" }],
      ["phone", "Phone number", { type: "tel" }], ["address", "Address"]], f, dirty);
    box.append(el("h3", "Services and products"));
    const list = el("div"), rows = [];
    const add = (s = {}) => {
      const card = el("div", undefined, "cardrow"), r = fields(card, [["name", "Name"], ["price", "Price in €", { type: "number-text", max: 20 }],
        ["unit", "Unit", { hint: "h, day, piece, or empty", max: 20 }], ["description", "Description", { rows: 2, wide: true, max: 1000 }]], s, dirty);
      card.append(btn("Remove", () => { rows.splice(rows.indexOf(r), 1); card.remove(); dirty(); }));
      rows.push(r); list.append(card);
      return r;
    };
    f.services.forEach(add);
    box.append(list, btn("Add a service or product", () => add().inputs.name.focus()));

    const inv = el("details"), head = el("summary", "Invoice details: logo, bank, VAT and numbers");
    inv.append(head);
    inv.open = !f.iban;
    const pic = el("div"), pick = el("input");
    pick.type = "file"; pick.accept = "image/png,image/jpeg"; pick.hidden = true;
    const showLogo = async () => {
      const im = el("img", undefined, "logo");
      im.alt = "Logo"; im.src = keepUrl(await blob2(`/api/company/${id}/logo`, "image/png"));
      pic.textContent = ""; pic.append(im);
    };
    if (f.has_logo) showLogo().catch(() => {});
    pick.onchange = async () => {
      try { await raw(`/api/company/${id}/logo`, pick.files[0]); await showLogo(); $("form-msg").textContent = "Logo saved."; $("form-msg").className = ""; }
      catch (e) { $("form-msg").textContent = e.message; $("form-msg").className = "error"; }
      pick.value = "";
    };
    inv.append(pic, btn("Choose a logo", () => pick.click()), pick);
    const bank = fields(inv, [["bank_name", "Name of the account holder", { hint: f.name }], ["iban", "Account number (IBAN)"], ["bank", "Bank"], ["swift", "SWIFT"],
      ["last_number", "Last invoice number already used", { max: 11, hint: "20260910002", note: "New numbers continue after this one. Each month starts at 10001." }],
      ["vat_registered", "Registered for VAT", { type: "checkbox" }], ["vat_text", "Text when not registered for VAT"], ["vat_nr", "VAT number"], ["vat_rate", "VAT rate in %", { type: "number-text" }],
      ["outside", "Invoiced outside this program, in €", { type: "number-text", note: "Only for the 40 000 € VAT warning." }],
      ["outside_year", "…in the year", { max: 4 }]], f, () => { vat(); dirty(); });
    const vat = () => {
      const on = bank.inputs.vat_registered.checked;
      for (const [k, want] of [["vat_text", !on], ["vat_nr", on], ["vat_rate", on], ["outside", !on], ["outside_year", !on]]) bank.inputs[k].parentElement.hidden = !want;
    };
    vat();
    box.append(inv);
    const t = el("div", undefined, "tools");
    t.append(btn("Remove this company", async () => {
      if (!(await question({ title: "Remove this company?", text: "Its folder, clients and invoices go to the trash. You can put them back from there.", ok: "Move to trash", danger: true }))) return;
      try { await post("/api/trash", { path: f.folder }); formDirty = false; $("form").close(); if (draft?.company === id) { draft = null; draftDirty = false; } await refresh(); }
      catch (e) { $("form-msg").textContent = e.message; $("form-msg").className = "error"; }
    }, "danger"));
    box.append(t);
    return () => ({ ...main(), ...bank(), services: rows.map((r) => r()).filter((s) => s.name), rev: f.rev });
  }, (read) => post("/api/company/" + id, read()));
  if (saved) { await loadFirms(); await refresh(); }
}
const blob2 = async (path, type) => new Blob([await (await call(path)).arrayBuffer()], { type });

// ---------- clients

const CLIENT = [["name", "Client name", { required: true }], ["contact", "Contact person"], ["address", "Address"], ["reg", "Registration number"],
  ["vat", "VAT number"], ["email", "Email"], ["phone", "Phone number"]];
async function editClient(id, c) {
  const r = await openForm(c ? c.name : "Add a client", "Save", (box, dirty) => fields(box, CLIENT, c || {}, dirty),
    (read) => post(`/api/company/${id}/client`, { ...read(), id: c?.id || "" }));
  if (r) await loadFirms();
  return r;
}
async function showClients(id) {
  await loadFirms();
  const f = firm(id), box = $("settings");
  if (!f) return showSettings();
  if (setDirty && !(await question({ title: "Leave without saving?", text: "Your changes to the settings will be lost.", ok: "Leave", danger: true }))) return;
  setDirty = false;
  box.textContent = "";
  const p = el("div", undefined, "panel"), msg = el("p"), list = el("div"), find = el("input"), pick = el("input");
  msg.setAttribute("role", "status");
  p.append(btn("‹ Settings", () => showSettings()), el("h2", "Clients of " + f.name));
  const tools = el("div", undefined, "tools");
  pick.type = "file"; pick.accept = ".xlsx,.csv"; pick.hidden = true;
  pick.onchange = async () => {
    const file = pick.files[0];
    try {
      const rows = await raw(`/api/company/${id}/clients/read?` + new URLSearchParams({ name: file.name }), file);
      const yes = await question({ title: `Add ${rows.length} clients?`, text: `Found: ${rows.slice(0, 5).map((r) => r.name).join(", ")}${rows.length > 5 ? " and more" : ""}. Clients you already have are skipped.`, ok: "Add" });
      if (yes) { const { added } = await post(`/api/company/${id}/clients/add`, { clients: rows }); await showClients(id); say2(added); }
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
    pick.value = "";
  };
  const say2 = (n) => { const m = box.querySelector("[role=status]"); if (m) m.textContent = `Added ${n} clients.`; };
  tools.append(btn("Add a client", async () => { if (await editClient(id)) showClients(id); }, "main"), btn("Import from Excel or CSV", () => pick.click()), pick);
  find.type = "search"; find.placeholder = "Find a client"; find.setAttribute("aria-label", "Find a client");
  find.oninput = () => draw();
  const draw = () => {
    list.textContent = "";
    const q = find.value.trim().toLowerCase();
    for (const c of f.clients.filter((x) => Object.values(x).join(" ").toLowerCase().includes(q))) {
      const d = el("div", undefined, "item"), t = el("span"), open = btn("", async () => { if (await editClient(id, c)) showClients(id); }, "open"), a = el("div", undefined, "acts");
      t.append(c.name, el("small", [c.reg, c.address, c.email].filter(Boolean).join(", ")));
      open.append(t);
      a.append(btn("New invoice", () => { startDraft(id, c.id); go("invoices"); }), btn("Remove", async () => {
        if (!(await question({ title: "Remove this client?", text: `${c.name} leaves the list. Invoices already made stay.`, ok: "Remove", danger: true }))) return;
        await post(`/api/company/${id}/client/remove`, { id: c.id }); showClients(id);
      }));
      d.append(open, a); list.append(d);
    }
    if (!list.children.length) list.append(el("p", f.clients.length ? "Nothing found." : "No clients yet.", "hint"));
  };
  draw();
  p.append(tools, msg, find, list);
  box.append(p);
}

// ---------- invoices

const newKey = () => [...crypto.getRandomValues(new Uint8Array(12))].map((x) => x.toString(16).padStart(2, "0")).join("");
function startDraft(company, client = "", from) {
  const again = from ? from.lines.map((l) => ({ ...l, date: "", price: l.price || "", qty: l.qty || "" })) : [{}];
  draft = { company, client, key: newKey(), head: { date: today(), due: "", lang: from?.lang || "et", discount: from && from.discount !== "0" ? from.discount : "", vat: "", note: from?.note || "" }, lines: again };
  draftDirty = !!from;
}

async function showInvoices() {
  await loadFirms();
  const box = $("invoices");
  if (draft && !firm(draft.company)) draft = null;
  if (!draft && firms.length) startDraft(firms[0].id);
  box.textContent = "";
  const p = el("div", undefined, "panel");
  p.append(el("h2", "New invoice"));
  box.append(p);
  if (!firms.length) {
    p.append(el("p", "Add your company first.", "hint"), btn("Add a company", async () => { if (await addCompany()) showInvoices(); }, "main"));
    return;
  }
  const f = firm(draft.company), msg = el("p");
  msg.setAttribute("role", "status");
  const bad = (e) => { msg.textContent = e.message; msg.className = "error"; };

  // 1 company, 2 client
  const choice = (label, options, value, change, more, moreText) => {
    const s = el("select"), r = el("div", undefined, "row"), l = el("label", label);
    s.id = "f" + ++dateNo; l.htmlFor = s.id;
    for (const [v, t] of options) { const x = el("option", t); x.value = v; s.append(x); }
    s.value = value; s.onchange = () => change(s.value);
    r.append(s, btn(moreText, more));
    p.append(l, r);
  };
  choice("1. My company", firms.map((x) => [x.id, x.name]), f.id, async (v) => {
    if (draftDirty && !(await question({ title: "Change company?", text: "The client and the lines will be cleared.", ok: "Change", danger: true }))) { showInvoices(); return; }
    startDraft(v); showInvoices();
  }, async () => { const id = await addCompany(); if (id) { if (!draftDirty) startDraft(id); showInvoices(); } }, "Add company");
  choice("2. Client", [["", "Choose a client"], ...f.clients.map((c) => [c.id, c.name])], draft.client, (v) => { draft.client = v; draftDirty = true; },
    async () => { const c = await editClient(f.id); if (c) { draft.client = c.id; draftDirty = true; showInvoices(); } }, "Add client");

  // 3 lines
  p.append(el("label", "3. Services"));
  const sv = el("datalist");
  sv.id = "services";
  for (const s of f.services) { const o = el("option"); o.value = s.name; sv.append(o); }
  const lines = el("div", undefined, "lines"), totals = el("div", undefined, "totals");
  const inp = (l, key, label, o = {}) => {
    const i = el("input");
    i.type = o.type || "text"; i.placeholder = label; i.setAttribute("aria-label", label); i.value = l[key] || ""; i.autocomplete = "off";
    if (o.num) i.inputMode = "decimal";
    if (o.list) i.setAttribute("list", "services");
    i.maxLength = o.max || 300;
    i.oninput = () => { l[key] = i.value; draftDirty = true; o.then?.(i); sum(); };
    return i;
  };
  const drawLines = () => {
    lines.textContent = "";
    draft.lines.forEach((l, n) => {
      const r = el("div", undefined, l.heading ? "ln head" : "ln"), s = el("div", "", "sum"), a = el("div", undefined, "acts");
      a.append(btn("↑", () => { if (n) { draft.lines.splice(n - 1, 0, draft.lines.splice(n, 1)[0]); drawLines(); } }), btn("✕", () => { draft.lines.splice(n, 1); draftDirty = true; drawLines(); }));
      a.children[0].setAttribute("aria-label", "Move line up"); a.children[1].setAttribute("aria-label", "Remove line");
      const price = l.heading ? el("span") : inp(l, "price", "Price €", { num: true, max: 20 }), unit = l.heading ? el("span") : inp(l, "unit", "Unit", { max: 20 });
      const what = inp(l, "text", l.heading ? "Heading" : "Service", { list: !l.heading, then: (i) => {
        const hit = !l.heading && f.services.find((x) => x.name === i.value);
        if (!hit) return;
        l.price = price.value = hit.price; l.unit = unit.value = hit.unit;
        if (!l.qty) l.qty = qty.value = "1";
      } });
      const qty = l.heading ? inp(l, "note", "Note", { max: 20 }) : inp(l, "qty", "Amount", { num: true, max: 12 });
      what.classList.add("what");
      r.append(what, a, inp(l, "date", "Date", { type: "date" }), qty, ...(l.heading ? [] : [unit, price]), s);
      l.sum_ = s;
      const link = inp(l, "link", "Link (optional)", { max: 500 });
      link.classList.add("link"); link.hidden = !l.link;
      if (!l.link) a.append(btn("🔗", (ev) => { link.hidden = false; ev.currentTarget.remove(); link.focus(); }));
      if (a.children[2]) a.children[2].setAttribute("aria-label", "Add a link");
      r.append(link); lines.append(r);
    });
    sum();
  };
  const lineCents = (l) => Math.round((Math.round(num(l.qty) * 1000) * Math.round(num(l.price) * 100)) / 1000);
  function sum() {
    let t = 0;
    for (const l of draft.lines) { if (l.heading) continue; const c = lineCents(l); t += c; if (l.sum_) l.sum_.textContent = c ? euro(c) : ""; }
    const off = Math.min(100, num(draft.head.discount)), net = Math.round(t * (100 - off) / 100);
    const rate = f.vat_registered ? num(draft.head.vat === "" ? f.vat_rate : draft.head.vat) : 0, vat = Math.round(net * rate / 100);
    totals.textContent = "";
    if (off) totals.append(el("div", `Discount ${off}%: −${euro(t - net)}`));
    if (f.vat_registered) totals.append(el("div", `VAT ${rate}%: ${euro(vat)}`));
    totals.append(el("strong", "Total: " + euro(net + vat)));
  }
  const add = el("div", undefined, "tools");
  add.append(btn("Add a service", () => { draft.lines.push({}); drawLines(); }), btn("Add a heading", () => { draft.lines.push({ heading: true }); drawLines(); }));
  p.append(sv, lines, add);

  // 4 details
  p.append(el("label", "4. Details"));
  const read = fields(p, [["date", "Invoice date", { type: "date" }], ["due", "Due date (optional)", { type: "date" }], ["discount", "Discount %", { type: "number-text", max: 6 }],
    ...(f.vat_registered ? [["vat", "VAT %", { type: "number-text", max: 6, hint: f.vat_rate }]] : []),
    ["lang", "Invoice language", { options: [["et", "Estonian"], ["en", "English"]] }], ["note", "Note on the invoice (optional)", { wide: true, max: 500 }]], draft.head,
  () => { Object.assign(draft.head, read()); draftDirty = true; sum(); });
  drawLines();
  const body = () => ({ ...draft.head, client: draft.client, key: draft.key,
    lines: draft.lines.filter((l) => l.heading ? l.text : l.text || l.qty || l.price).map(({ heading, text, date, qty, unit, price, link, note }) => ({ heading: !!heading, text: text || "", date: date || "", qty: qty || "", unit: unit || "", price: price || "", link: link || "", note: note || "" })) });
  const url = "/api/company/" + f.id + "/invoice", out = el("div", undefined, "tools");
  const previewBtn = btn("Preview", async () => {
    msg.textContent = "";
    const w = window.open("", "_blank");
    try {
      const r = await call(url + "/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body()) });
      const u = keepUrl(new Blob([await r.arrayBuffer()], { type: "application/pdf" }));
      if (w) w.location = u; else throw new Error("The browser blocked the new tab. Allow pop-ups for this page.");
    } catch (e) { w?.close(); bad(e); }
  });
  const exportBtn = btn("Export PDF", async () => {
    msg.textContent = ""; exportBtn.disabled = true;
    try {
      const b = body(), c = await post(url + "/check", b);
      const text = `${c.client.name}, ${c.total.replace(".", ",")} €, date ${c.date.split("-").reverse().join(".")}. The number is then used and the invoice cannot be changed. ${c.warning}`;
      if (await question({ title: `Make invoice ${c.number}?`, text, ok: "Make invoice" })) {
        const r = await post(url, { ...b, agree: c.must_agree });
        startDraft(f.id);
        await showInvoices();
        const m = $("invoices").querySelector("[role=status]");
        m.textContent = `Invoice ${r.number} is saved. `;
        m.append(btn("Open it", () => view(r.path)));
        await download(r.path);
      }
    } catch (e) { bad(e); }
    exportBtn.disabled = false;
  }, "main");
  out.append(exportBtn, previewBtn, btn("Clear", async () => {
    if (draftDirty && !(await question({ title: "Clear this invoice?", text: "What you typed will be lost.", ok: "Clear", danger: true }))) return;
    startDraft(f.id); showInvoices();
  }));
  p.append(totals, out, msg);

  // lists
  const r = await get(`/api/company/${f.id}/invoices`), sent = el("div", undefined, "panel"), got = el("div", undefined, "panel");
  sent.append(el("h2", "Sent invoices of " + f.name), el("p", `${r.year}: ${r.year_total.replace(".", ",")} € without VAT`, "hint"));
  if (!r.invoices.length) sent.append(el("p", "None yet.", "hint"));
  for (const x of r.invoices) {
    const d = el("div", undefined, "item"), t = el("span"), open = btn("", () => view(x.path), "open"), a = el("div", undefined, "acts");
    t.append(`${x.number} ${x.client_name}`, el("small", `${x.date.split("-").reverse().join(".")}, ${x.total.replace(".", ",")} €${x.cancelled ? ", cancelled" : ""}`));
    open.append(el("span", "📕", "icon"), t);
    a.append(btn("Use again", async () => {
      if (draftDirty && !(await question({ title: "Replace the open invoice?", text: "What you typed will be lost.", ok: "Replace", danger: true }))) return;
      startDraft(f.id, f.clients.some((c) => c.id === x.client) ? x.client : "", x); showInvoices(); window.scrollTo(0, 0);
    }), btn(x.cancelled ? "Not cancelled" : "Mark cancelled", act(async () => { await post(url + "/cancel", { number: x.number, on: !x.cancelled }); await showInvoices(); })));
    d.append(open, a); sent.append(d);
  }
  got.append(el("h2", "Received invoices of " + f.name), el("p", "Upload the bills you get from others. They are saved in this company's folder.", "hint"));
  const pick = el("input"), t2 = el("div", undefined, "tools"), gmsg = el("p");
  pick.type = "file"; pick.multiple = true; pick.hidden = true; gmsg.setAttribute("role", "status");
  pick.onchange = async () => {
    let n = 0;
    try {
      for (const file of pick.files) { gmsg.textContent = "Uploading " + file.name; await call("/api/upload?" + new URLSearchParams({ dir: r.received, name: file.name }), { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } }); n++; }
      gmsg.textContent = `Uploaded ${n}.`; gmsg.className = "";
    } catch (e) { gmsg.textContent = `Uploaded ${n}. ${e.message}`; gmsg.className = "error"; }
    pick.value = "";
  };
  t2.append(btn("Upload received invoices", () => pick.click(), "main"), btn("Open folder", () => { tab = "business"; dir = r.received; load(); }), pick);
  got.append(t2, gmsg);
  if (tab === "invoices") box.append(sent, got);
}
async function download(path) {
  const a = el("a");
  a.href = keepUrl(await blob(path, "application/pdf")); a.download = base(path); a.click();
}

// ---------- portfolio

$("pf-add").onclick = act(async () => {
  await loadFirms();
  const here = firms.find((f) => dir === f.folder || dir.startsWith(f.folder + "/"));
  let chosen = [], abouts = [];
  const done = await openForm("Add to Portfolio", "Save", (box, dirty) => {
    const read = fields(box, [["title", "Title", { required: true, wide: true, hint: "Coffee shop website" }],
      ["company", "Belongs to", { options: [["", "Me (no company)"], ...firms.map((f) => [f.id, f.name])], value: here?.id || "" }], ["client", "Client"],
      ["date", "Date", { hint: "March 2026" }], ["role", "My role", { hint: "Designer" }], ["skills", "Skills and tools", { hint: "Figma, WordPress" }], ["link", "Link", { max: 500 }],
      ["problem", "What was the problem?", { rows: 3, wide: true, max: 5000 }], ["did", "What did you do?", { rows: 3, wide: true, max: 5000 }],
      ["result", "What was the result?", { rows: 3, wide: true, max: 5000 }], ["public", "Can be shown publicly", { type: "checkbox", wide: true }]], {}, dirty);
    const list = el("div"), pick = el("input");
    pick.type = "file"; pick.multiple = true; pick.hidden = true;
    pick.onchange = () => {
      for (const f of pick.files) { if (chosen.some((x) => x.name.toLowerCase() === f.name.toLowerCase())) continue; chosen.push(f); abouts.push(""); }
      pick.value = ""; dirty(); draw();
    };
    const draw = () => {
      list.textContent = "";
      chosen.forEach((f, n) => {
        const c = el("div", undefined, "cardrow"), r = fields(c, [["about", f.name + ": what does it show?", { max: 200, wide: true }]], { about: abouts[n] }, () => { abouts[n] = r().about; });
        c.append(btn("Remove", () => { chosen.splice(n, 1); abouts.splice(n, 1); draw(); })); list.append(c);
      });
    };
    box.append(el("h3", "Pictures and files"), el("p", "The AI cannot see pictures yet, so write what each one shows.", "hint"), list, btn("Add files", () => pick.click()), pick);
    return read;
  }, async (read) => {
    const r = await post("/api/portfolio", { ...read(), pictures: chosen.map((f, n) => ({ name: f.name, about: abouts[n] })) });
    const bad = [];
    for (const f of chosen) {
      try { await call("/api/upload?" + new URLSearchParams({ dir: r.dir, name: f.name }), { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); }
      catch (e) { bad.push(`${f.name}: ${e.message}`); }
    }
    return { ...r, bad };
  });
  if (!done) return;
  await load();
  if (done.bad.length) say("Saved, but some files were not uploaded. " + done.bad.join(" "), true);
  else { say("Added to Portfolio. "); $("msg").append(btn("Open it", () => view(done.path))); }
});
