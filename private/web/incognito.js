"use strict";
// Incognito: where your details show up online. Loaded after space.js and business.js and uses their helpers.
// Every name here starts with inc so it cannot clash with the other two scripts.
let incTimer = 0;
const incWhen = (t) => (t ? new Date(t * 1000).toLocaleString() : "never");
const incLink = (text, url) => { const a = el("a", text); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };
const incFound = (f) => (f === true ? "Found" : f === false ? "Not found" : "Not sure");

async function showIncognito() {
  const box = $("incognito");
  let d;
  try { d = await get("/api/incognito"); } catch (e) { box.textContent = ""; box.append(el("p", e.message, "error")); return; }
  if (tab !== "incognito") return;
  box.textContent = "";
  box.append(incIntro(d), incRun(d));
  for (const [k, name] of Object.entries(d.parts)) box.append(incPart(k, name, d.results[k], d));
  box.append(incBrokers(d), incSettings(d));
  if (d.progress.running) incPoll();
}

function incIntro(d) {
  const p = el("div", undefined, "panel"), t = d.targets;
  p.append(el("h2", "Incognito"), el("p", "Checks where your details show up online, using free public tools. Your passwords never leave this computer. " +
    "The checks run through a small helper program that has internet but cannot see your files.", "hint"));
  const what = [["Name", t.name ? 1 : 0], ["Emails", t.emails.length], ["Phone numbers", t.phones.length], ["Usernames", t.usernames.length], ["Social media profiles", Object.keys(t.social).length]];
  const ul = el("ul");
  for (const [n, c] of what) ul.append(el("li", `${n}: ${c}`));
  p.append(el("p", "What it checks, from Settings:"), ul);
  if (!t.name && !t.emails.length && !t.usernames.length) p.append(el("p", "Add your name, emails and usernames in Settings first.", "error"));
  p.append(btn("Open Settings", () => { $("q").value = ""; go("settings"); }));
  return p;
}

function incRun(d) {
  const p = el("div", undefined, "panel"), state = el("p"), tools = el("div", undefined, "tools");
  state.id = "inc-state"; state.setAttribute("role", "status");
  const run = async (parts) => {
    try { await post("/api/incognito/run", { parts }); incPoll(); } catch (e) { state.textContent = e.message; state.className = "error"; }
  };
  tools.append(btn("Check everything", () => run([]), "main"));
  for (const [k, name] of Object.entries(d.parts)) tools.append(btn(name, () => run([k])));
  p.append(el("h2", "Run the checks"), el("p", "A full check takes a few minutes. You can leave this page; it keeps going.", "hint"), tools, state);
  if (!d.vault.open) p.append(el("p", "To check your passwords, unlock the password vault in Settings first.", "hint"));
  incShowProgress(d.progress, state);
  return p;
}

function incShowProgress(g, state = $("inc-state")) {
  if (!state) return;
  state.className = "";
  state.textContent = g.running ? `Working (${g.done} of ${g.total || "?"}): ${g.step || "…"}` : "";
  for (const e of g.errors || []) state.append(el("span", " " + e, "error"));
}

function incPoll() {
  clearInterval(incTimer);
  incTimer = setInterval(async () => {
    if (tab !== "incognito") { clearInterval(incTimer); return; }
    let g;
    try { g = await get("/api/incognito/progress"); } catch { clearInterval(incTimer); return; }
    incShowProgress(g);
    if (!g.running) { clearInterval(incTimer); const errs = g.errors; await showIncognito(); if (errs.length) incShowProgress({ running: false, errors: errs }); }
  }, 2000);
}

function incPart(k, name, r, d) {
  const p = el("div", undefined, "panel");
  p.append(el("h2", name));
  if (!r) { p.append(el("p", "Not checked yet.", "hint")); return p; }
  p.append(el("p", `Last checked: ${incWhen(r.time)}`, "hint"));
  const items = r.items || [];
  const row = (title, small, ...extra) => { const x = el("div", undefined, "item"), t = el("span"); t.append(title); if (small) t.append(el("small", small)); x.append(t, ...extra); return x; };
  if (k === "passwords") {
    const bad = items.filter((x) => x.count > 0);
    p.append(el("p", bad.length ? `${bad.length} of ${items.length} passwords are in known leaks. Change them, and do not use them anywhere.` : `None of your ${items.length} passwords is in the known leaks.`, bad.length ? "error" : ""));
    for (const x of bad) p.append(row(x.where, `Seen ${x.count.toLocaleString()} times in leaks`));
  }
  if (k === "breaches") for (const x of items) {
    p.append(el("h3", `${x.email}: ${x.breaches.length ? x.breaches.length + " leaks" : "no known leaks"}`), el("p", "Source: " + x.source, "hint"));
    for (const b of x.breaches) p.append(row(b.name + (b.domain ? ` (${b.domain})` : ""), [b.date, b.data.join(", ")].filter(Boolean).join(" · ")));
  }
  if (k === "accounts") for (const x of items) {
    p.append(el("h3", x.email));
    for (const a of x.accounts) p.append(row(a.site, incFound(a.found) + (a.count ? ` (${a.count})` : ""), incLink("Open", a.url)));
  }
  if (k === "usernames") for (const x of items) {
    const found = x.sites.filter((s) => s.found === true), unsure = x.sites.filter((s) => s.found === null);
    p.append(el("h3", `${x.username}: found on ${found.length} sites`));
    p.append(el("p", "Checked with: " + Object.entries(x.checked || {}).map(([k, v]) => `${k} (${v})`).join(", "), "hint"));
    for (const e of x.errors || []) p.append(el("p", e, "error"));
    const about = (s) => [`Found by ${(s.by || []).join(", ")}. Is this you?`, ...Object.entries(s.info || {}).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)].join(" · ");
    for (const s of found) p.append(row(s.site, about(s), incLink("Open", s.url)));
    if (unsure.length) {
      const more = el("details");
      more.append(el("summary", `${unsure.length} sites did not give a clear answer`));
      for (const s of unsure) more.append(row(s.site, "Not sure", incLink("Open", s.url)));
      p.append(more);
    }
    const hand = el("details");
    hand.append(el("summary", `Check yourself on ${x.by_hand.length} big sites that block automatic checks`));
    for (const s of x.by_hand) hand.append(row(s.site, "", incLink("Open", s.url)));
    p.append(hand);
  }
  if (k === "google") for (const x of items) {
    if (x.error) { p.append(row(x.email, x.error)); continue; }
    if (!x.found) { p.append(row(x.email, "No public Google account found.")); continue; }
    const facts = [x.name && `Name shown: ${x.name}`, x.own_photo ? "Has its own profile picture" : "Default profile picture",
      x.last_edit && `Profile last changed: ${x.last_edit}`, `Maps: ${x.maps_reviews} reviews, ${x.maps_photos} photos`,
      x.calendar ? "Calendar is PUBLIC" : "Calendar not public", x.games ? "Has a Play Games profile" : "",
      x.services?.length ? "Services: " + x.services.join(", ") : ""].filter(Boolean).join(" · ");
    p.append(row(x.email + (x.id ? ` (Google ID ${x.id})` : ""), facts, ...(x.maps ? [incLink("Maps profile", x.maps)] : [])));
  }
  if (k === "mentions") {
    const all = items.flatMap((x) => x.results), fresh = all.filter((x) => x.new);
    p.append(el("p", `${all.length} pages found${fresh.length ? `, ${fresh.length} new since the last check` : ""}. Search engines show only the first page of results.`));
    for (const x of items) {
      const g = el("details");
      g.open = x.results.some((y) => y.new);
      g.append(el("summary", `${x.query}: ${x.results.length} pages${x.error ? " (" + x.error + ")" : ""}`));
      for (const y of x.results) {
        const t = el("span"); t.append(y.new ? el("strong", "New: ") : "", y.title || y.url);
        g.append(row(t, y.text, incLink("Open", y.url)));
      }
      p.append(g);
    }
    if (d.targets.phones.length) p.append(el("p", "There is no free service that tells which sites have your phone number. The web search above looks for it on public pages.", "hint"));
  }
  return p;
}

function incBrokers(d) {
  const p = el("div", undefined, "panel");
  p.append(el("h2", "Data brokers"), el("p", "Companies that collect and sell personal details. They cannot be checked automatically: open the search, " +
    "and if you are there, ask them to remove you. Keep track here.", "hint"));
  const tools = el("div", undefined, "tools");
  tools.append(btn("Removal letter (GDPR)", () => incLetter("erase")), btn("Ask what they have (GDPR)", () => incLetter("access")));
  p.append(tools);
  const counts = {};
  for (const b of d.brokers) counts[b.status] = (counts[b.status] || 0) + 1;
  p.append(el("p", Object.entries(d.statuses).filter(([k]) => counts[k]).map(([k, n]) => `${n}: ${counts[k]}`).join(" · "), "hint"));
  for (const b of d.brokers) {
    const x = el("div", undefined, "item"), t = el("span"), acts = el("div", undefined, "acts");
    t.append(b.name, el("small", `${b.kind}, ${b.where}${b.time ? " · changed " + incWhen(b.time) : ""}`));
    const s = el("select"), note = el("input");
    s.setAttribute("aria-label", "Status at " + b.name);
    for (const [v, n] of Object.entries(d.statuses)) { const o = el("option", n); o.value = v; s.append(o); }
    s.value = b.status;
    note.maxLength = 300; note.placeholder = "Note"; note.value = b.note; note.autocomplete = "off"; note.setAttribute("aria-label", "Note about " + b.name);
    const keep = async () => { try { await post("/api/incognito/broker", { id: b.id, status: s.value, note: note.value }); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
    s.onchange = keep; note.onchange = keep;
    acts.append(incLink(b.search ? "Search my name" : "Website", b.search || b.site));
    if (b.removal) acts.append(incLink("Removal page", b.removal));
    acts.append(s, note);
    x.append(t, acts); p.append(x);
  }
  return p;
}

async function incLetter(kind) {
  let text;
  try { text = (await get("/api/incognito/letter?kind=" + kind)).text; } catch (e) { await question({ title: "No letter", text: e.message, ok: "OK" }); return; }
  await openForm(kind === "access" ? "Ask what they have" : "Removal letter", "Copy", (box) => {
    box.append(el("p", "Send it yourself by email or through the company's privacy form. Nothing is sent from here.", "hint"));
    const a = el("textarea"); a.rows = 16; a.value = text; a.readOnly = true; a.setAttribute("aria-label", "Letter");
    box.append(a);
    return () => a.value;
  }, async (read) => { await navigator.clipboard.writeText(read()); });
}

function incSettings(d) {
  const p = el("div", undefined, "panel"), msg = el("p");
  msg.setAttribute("role", "status");
  p.append(el("h2", "Incognito settings"));
  const f = fields(p, [["auto", "Check again every week (passwords only while the vault is open)", { type: "checkbox" }],
    ["hibp_key", "Have I Been Pwned key (optional)", { type: "password", max: 100, note: d.settings.hibp ? "A key is saved. Leave empty to keep it." : "Without a key, emails are checked with the free XposedOrNot. A paid key from haveibeenpwned.com gives more complete results." }]],
  { auto: d.settings.auto });
  f.inputs.hibp_key.autocomplete = "off";
  const has = d.installed, tl = d.settings.tools;
  p.append(el("h3", "Extra programs"), el("p", has === null ? "The online check helper is not running, so it is not known which programs are installed." :
    ["Sherlock", "Maigret", "GHunt"].map((n) => `${n}: ${has[n.toLowerCase()] ? "installed" : "not installed"}`).join(" · ") +
    (has.ghunt ? (has.ghunt_signed_in ? " · GHunt is signed in to Google" : " · GHunt is not signed in to Google (see the README)") : ""), "hint"));
  const t = fields(p, [["sherlock", "Use Sherlock for usernames (about 400 sites, 1 to 2 minutes each)", { type: "checkbox" }],
    ["maigret", "Use Maigret for usernames (500 sites, a few minutes each)", { type: "checkbox" }],
    ["maigret_all", "Maigret: check all of about 3,000 sites (much slower, more wrong hits)", { type: "checkbox" }]], tl);
  const tools = el("div", undefined, "tools");
  tools.append(btn("Save", async () => {
    const v = f();
    try { await post("/api/incognito/settings", { auto: v.auto, hibp_key: v.hibp_key || null, tools: t() }); msg.textContent = "Saved."; msg.className = ""; f.inputs.hibp_key.value = ""; }
    catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }, "main"));
  if (d.settings.hibp) tools.append(btn("Remove the key", async () => { try { await post("/api/incognito/settings", { auto: f().auto, hibp_key: "" }); await showIncognito(); } catch (e) { msg.textContent = e.message; msg.className = "error"; } }));
  p.append(tools, msg);
  return p;
}
