"use strict";
// Incognito: a dashboard of where your details show up online. Loaded after space.js and business.js and uses their helpers.
// Every name here starts with inc so it cannot clash with the other two scripts.
let incTimer = 0;
const incWhen = (t) => (t ? new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "short", timeStyle: "short" }) : "never");
const incLink = (text, url) => { const a = el("a", text, "inc-pill"); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };
const incSmall = (text, fn, cls = "") => btn(text, fn, ("small " + cls).trim());
const incNum = (n) => Number(n || 0).toLocaleString();
const INC_ORDER = ["passwords", "stealers", "breaches", "google", "usernames", "accounts", "mentions", "copies"];  // results first, by how much they matter

// Whose results are shown: "" is you, otherwise a family member. Every request says whose it is.
let incPerson = "", incFamily = [], incSetTab = "";  // incSetTab: the open tab of the settings
const incUrl = (path, who = incPerson) => "/api/incognito" + path + (who ? (path.includes("?") ? "&" : "?") + "person=" + who : "");
const incFirst = (id = incPerson) => (incFamily.find((m) => m.id === id)?.name || "").split(" ")[0];
function incYou(text, name = incFirst()) {  // "Pages that mention you" -> "Pages that mention Anna"
  if (!name) return text;
  return text.replace(/\b(about|names?|mentions?|of|for) (you|me)\b/g, `$1 ${name}`).replace(/\b[Yy]our\b(?! own browser)/g, name + "'s");
}

let incSocial = {};
let incBy = new Map();  // which topics the findings are in
const incTopic = (ref, name) => topicBit("incognito:" + ref, incBy, name);
async function showIncognito() {
  const box = $("incognito");
  let d;
  try { [d, incBy] = await Promise.all([get(incUrl("")), topicsBy()]); } catch (e) { if (incPerson) { incPerson = ""; return showIncognito(); } box.textContent = ""; box.append(el("p", e.message, "error")); return; }
  if (tab !== "incognito") return;
  if (d.person !== incPerson) return;  // another person was chosen meanwhile
  incFamily = d.family; incSocial = d.social_names;
  box.textContent = "";
  incLiveFeed(d.progress);
  const dossier = dosPanel(d), charts = incCharts(d), all = el("details", undefined, "panel inc-details");
  box.append(incTop(d), incLive.box, incTiles(d), dossier);
  incLiveTiles(d.progress);
  if (charts) box.append(charts);
  box.append(mbxPanel(d), nwsPanel(), incBrokers(d), ltrPanel(d), dlsPanel(d));
  if (!incPerson) box.append(cmpPanel(), hhPanel());  // your companies, and the home, which is everyone's and shown once
  // every finding, folded away: one line per check until it is opened
  all.id = "inc-details"; all.open = incShown.has("all") || !!incWaiting;
  if (incWaiting) incShown.add("mentions");
  all.ontoggle = () => { incShown[all.open ? "add" : "delete"]("all"); };
  all.append(el("summary", "Details"));
  for (const k of INC_ORDER) if (d.parts[k]) all.append(incPart(k, d.parts[k], d.results[k], d));
  box.append(all);
  incPoll(d.progress.running);
}

const incShown = new Set();  // which parts of Details are open
function incOpen(k) {  // open one check's findings and go there
  incShown.add("all"); incShown.add(k);
  $("inc-details").open = true;
  const p = $("inc-" + k);
  if (p) { p.open = true; p.scrollIntoView({ behavior: "smooth", block: "start" }); }
}

// ---------- top bar: what is checked, run, settings

function incTop(d) {
  const p = el("div", undefined, "panel inc-top"), t = d.targets;
  const head = el("div", undefined, "inc-head"), last = Math.max(0, ...Object.values(d.results).map((r) => r.time || 0));
  const title = el("div");
  title.append(el("h2", incPerson ? "Incognito: " + t.name : "Incognito"), el("p", `Last check: ${incWhen(last)}. Origin of all findings: Obtained.`, "hint"));
  const bar = el("div", undefined, "inc-bar");
  const pick = el("select");
  pick.setAttribute("aria-label", "Check one part");
  pick.append(Object.assign(el("option", "Check one part…"), { value: "" }));
  for (const [k, n] of Object.entries(d.parts)) pick.append(Object.assign(el("option", incYou(n)), { value: k }));
  const state = el("div", undefined, "inc-state");
  state.id = "inc-state"; state.setAttribute("role", "status");
  const run = async (parts) => {
    try { incStarted(await post(incUrl("/run"), { parts })); }
    catch (e) { state.textContent = ""; state.append(el("span", e.message, "error")); }
  };
  pick.onchange = () => { if (pick.value) run([pick.value]); pick.value = ""; };
  const set = incSettings(d);
  bar.append(incSmall("Check everything", () => run([]), "main"), pick,
    ...(incFamily.length ? [incSmall("Check several…", incSeveral)] : []),
    incSmall("Settings", (ev) => { set.hidden = !set.hidden; incSetTab = set.hidden ? "" : set.dataset.tab; ev.currentTarget.setAttribute("aria-expanded", !set.hidden); }));
  bar.lastChild.setAttribute("aria-expanded", String(!set.hidden));
  head.append(title, bar);
  if (incFamily.length) p.append(incPeople());
  // what it looks for, in one line
  const what = el("p", undefined, "hint inc-what"), n = (c, one, many) => `${c} ${c === 1 ? one : many}`;
  what.append(`Looking for ${t.name_from ? `“${t.name}”${t.name_from === "contacts" ? " (from your card in Contacts)" : ""}` : "no name"}, ${n(t.emails.length, "email", "emails")}, ${n(t.phones.length, "phone number", "phone numbers")} and ${n(t.usernames.length, "username", "usernames")}. `);
  what.append(Object.assign(btn(incPerson ? "Change" : "Change in Settings", () => { if (incPerson) incMember(incFamily.find((m) => m.id === incPerson)); else { $("q").value = ""; go("settings"); } }, "link")));
  p.append(head, what);
  if (!t.name_from) p.append(incFullName(t.name));
  if (!t.name && !t.emails.length && !t.usernames.length) p.append(el("p", "Add your name, emails and usernames in Settings first.", "error"));
  if (d.parts.passwords && !d.vault.open) p.append(el("p", "The password check needs the password vault open (Settings → Password vault).", "hint"));
  p.append(state, set);
  incShowProgress(d.progress, state);
  return p;
}

function incPeople() {  // whose results are shown and checked
  const box = el("div", undefined, "chips inc-people");
  box.setAttribute("role", "group"); box.setAttribute("aria-label", "Whose results");
  for (const [id, name] of [["", "Me"], ...incFamily.map((m) => [m.id, m.name])]) {
    const b = btn(name, async () => { incPerson = id; await showIncognito(); }, "chip");
    b.setAttribute("aria-pressed", String(id === incPerson));
    box.append(b);
  }
  return box;
}

async function incSeveral() {  // tick who is checked; they go one after another
  const all = [["", "Me"], ...incFamily.map((m) => [m.id, m.name])];
  const g = await openForm("Check several people", "Check everything", (box) => {
    box.append(el("p", "They are checked one after another. This can take a while.", "hint"));
    return fields(box, all.map(([id, name]) => ["p" + id, name, { type: "checkbox" }]), Object.fromEntries(all.map(([id]) => ["p" + id, true])));
  }, async (read) => { const v = read(); return post("/api/incognito/run", { parts: [], people: all.map(([id]) => id).filter((id) => v["p" + id]) }).catch((e) => { throw Object.values(v).some(Boolean) ? e : new Error("Tick at least one."); }); });
  if (g) incStarted(g);
}

async function incMember(m) {  // add or change a family member
  const lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean), old = m || { emails: [], phones: [], usernames: [], about: [], social: {} };
  const saved = await openForm(m ? m.name : "Add a family member", "Save", (box, dirty) => {
    const main = fields(box, [["name", "Full name", { required: true, max: 100, hint: "First and last name" }], ["address", "Address", { note: "Only for the letters to data brokers. It is not searched for." }],
      ["emails", "Emails", { rows: 3, max: 4000, hint: "One per line" }], ["phones", "Phone numbers", { rows: 3, max: 1000, hint: "One per line, such as +372 5123 4567" }],
      ["usernames", "Usernames", { rows: 3, max: 3000, hint: "One per line: names they use on websites and apps" }],
      ["about", "Words about them", { rows: 3, max: 1500, hint: "One per line", note: "Employer, school, town, hobby. They are sent to the search engines with the name, and tell them from others with the same name." }]],
    { ...old, emails: old.emails.join("\n"), phones: old.phones.join("\n"), usernames: old.usernames.join("\n"), about: old.about.join("\n") }, dirty);
    const more = el("details"); more.append(el("summary", "Social media links"));
    const social = fields(more, Object.entries(incSocial).map(([k, n]) => [k, n, { max: 300, hint: "https://" }]), old.social, dirty);
    box.append(more);
    const ok = m ? null : fields(box, [["agreed", "They know about this and agree (or they are my child)", { type: "checkbox" }]], {}, dirty);
    return () => { const v = main(); return { id: m?.id || "", name: v.name, address: v.address, emails: lines(v.emails), phones: lines(v.phones), usernames: lines(v.usernames), about: lines(v.about), social: social(), agreed: ok ? ok().agreed : true }; };
  }, (read) => post("/api/incognito/family", read()));
  if (saved) { if (!m) incPerson = saved.id; await showIncognito(); }
}

function incFamilyTab() {
  const p = el("div");
  p.append(el("p", "People you check for, such as your partner or children. Their details and results are kept only here, in your My Space, and anyone who can open your My Space sees them. Passwords are checked only for you.", "hint"));
  for (const m of incFamily) {
    const x = el("div", undefined, "item inc-row"), t = el("span"), n = (c, one, many) => (c ? [`${c} ${c === 1 ? one : many}`] : []), acts = el("span", undefined, "inc-acts");
    t.append(m.name, el("small", [...n(m.emails.length, "email", "emails"), ...n(m.phones.length, "phone number", "phone numbers"), ...n(m.usernames.length, "username", "usernames")].join(" · ") || "Only the name"));
    acts.append(incSmall("Change", () => incMember(m)), incSmall("Remove", async () => {
      if (!await question({ title: `Remove ${m.name}?`, text: "Their details and everything found about them are deleted from this computer. This cannot be undone.", ok: "Remove", danger: true })) return;
      try { await post("/api/incognito/family/remove", { id: m.id }); if (incPerson === m.id) incPerson = ""; await showIncognito(); }
      catch (e) { await question({ title: "Not removed", text: e.message, ok: "OK" }); }
    }));
    x.append(t, acts); p.append(x);
  }
  p.append(incSmall("Add a family member", () => incMember(), "main"));
  return p;
}

function incFullName(first) {  // only a first name finds strangers, so ask for the rest here
  const f = el("form", undefined, "inc-bar inc-add"), i = el("input"), b = el("button", "Save", "small main"), msg = el("span", undefined, "hint"), box = el("div");
  i.required = true; i.maxLength = 100; i.value = first ? first + " " : ""; i.placeholder = "First and last name"; i.autocomplete = "name"; i.setAttribute("aria-label", "Your first and last name"); msg.setAttribute("role", "status");
  f.onsubmit = async (ev) => {
    ev.preventDefault();
    if (i.value.trim().split(/\s+/).length < 2) { msg.className = "error"; msg.textContent = "Write both your first and last name."; return; }
    try { await post("/api/me", { name: i.value.trim() }); await showIncognito(); } catch (e) { msg.className = "error"; msg.textContent = e.message; }
  };
  f.append(i, b, msg);
  box.append(el("p", `${first ? `Settings has only “${first}”` : "Settings has no name"}, so pages about you are not searched by name: one name alone finds strangers. Write your full name:`, "error"), f);
  return box;
}

function incShowProgress(g, state = $("inc-state")) {  // the live view shows how far it is; here only what went wrong
  if (!state) return;
  state.textContent = "";
  for (const e of g.errors || []) state.append(el("p", incYou(e, (g.name || "").split(" ")[0]), "error"));
}

function incStarted(g) {
  const set = document.querySelector(".inc-settings");  // folded away, so the live view is in sight
  if (set && !set.hidden) { set.hidden = true; incSetTab = ""; document.querySelector(".inc-bar [aria-expanded]")?.setAttribute("aria-expanded", "false"); }
  incShowProgress(g); incLiveFeed(g); incLiveTiles(g); incPoll(true);
}

function incPoll(running) {  // often while checks run; now and then otherwise, for the weekly check
  clearTimeout(incTimer);
  incTimer = setTimeout(async () => {
    if (tab !== "incognito") return;
    let g;
    try { g = await get("/api/incognito/progress?after=" + (incLive.run ? incLive.last : 0)); } catch { return; }
    if (tab !== "incognito") return;
    if (g.started !== incLive.run && incLive.run) { try { g = await get("/api/incognito/progress"); } catch { return; } }  // another check began meanwhile
    const ended = !g.running && (running || g.started !== incLive.run);
    incLiveFeed(g, true); incLiveTiles(g); incShowProgress(g);
    if (ended) { await showIncognito(); incShowProgress(g); } else incPoll(g.running);
  }, running ? 1200 : 15000);
}

// ---------- the live view: a radar, the newest finding, a log and how far each check is

const INC_LIVE = {  // short name and icon (24 x 24, lines) of each check, in the order they run
  passwords: ["Passwords", "M6 11h12v9H6zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11"],
  breaches: ["Leaks", "M12 4 21 20H3zM12 10v4M12 17v.1"],
  stealers: ["Computers", "M4 5h16v11H4zM2 20h20M9 8l6 5M15 8l-6 5"],
  accounts: ["Email traces", "M3 6h18v12H3zM3 7l9 6 9-6"],
  usernames: ["Usernames", "M12 12m-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0M15.5 8.5V13a2.5 2.5 0 0 0 5 0v-1a8.5 8.5 0 1 0-3.5 6.9"],
  google: ["Google", "M19 8a8 8 0 1 0 1 4h-7"],
  mentions: ["Pages", "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"],
  copies: ["Old copies", "M4 7h16v13H4zM3 4h18v3H3zM9 12h6"],
};
const INC_SLICE = 360 / Object.keys(INC_LIVE).length;  // each check's part of the radar
const INC_ICONS = { look: "M10.5 10.5m-6.5 0a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0-13 0M15.5 15.5 21 21", done: "M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M8 12l3 3 5-6",
  radar: "M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 12V3" };
const incSvg = (tag, at, ...kids) => { const x = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in at) x.setAttribute(k, at[k]); x.append(...kids); return x; };
const incIcon = (path, cls = "") => incSvg("svg", { viewBox: "0 0 24 24", class: "inc-ico " + cls, "aria-hidden": "true" }, incSvg("path", { d: path }));
const incTurn = (deg, r) => [105 + r * Math.sin(deg * Math.PI / 180), 105 - r * Math.cos(deg * Math.PI / 180)];  // a place on the radar, 0 is up

const incLive = (() => {
  const box = el("section", undefined, "panel inc-live"), L = { box, run: 0, last: 0, running: false, wait: [], shown: 0, tally: {}, timer: 0, hold: false };
  box.setAttribute("aria-label", "Live view of the check");
  L.head = el("div", undefined, "inc-live-head"); L.state = el("b"); L.count = el("span", undefined, "hint");
  L.head.append(incIcon(INC_ICONS.radar), L.state, L.count);
  L.body = el("div");
  L.dots = incSvg("g", {});
  const svg = incSvg("svg", { viewBox: "0 0 210 210", "aria-hidden": "true" },
    ...[78, 52, 26].map((r) => incSvg("circle", { cx: 105, cy: 105, r, class: "ring" })),
    incSvg("g", { class: "sweep" }, incSvg("path", { d: "M105 105V27A78 78 0 0 0 49.8 49.8Z", class: "wedge" }), incSvg("path", { d: "M105 105V27", class: "hand" })),
    L.dots, incSvg("circle", { cx: 105, cy: 105, r: 4, class: "mid" }));
  L.icons = {}; L.bars = {};
  const bars = el("div", undefined, "inc-live-bars");
  Object.entries(INC_LIVE).forEach(([k, [name, path]], i) => {
    const [x, y] = incTurn((i + 0.5) * INC_SLICE, 95), ic = incSvg("svg", { x: x - 9, y: y - 9, width: 18, height: 18, viewBox: "0 0 24 24", class: "inc-ico" }, incSvg("path", { d: path }));
    svg.append(ic); L.icons[k] = ic;
    const b = el("div"), track = el("span", undefined, "track"), fill = el("span", undefined, "fill"); track.append(fill); b.append(track, el("span", name)); bars.append(b); L.bars[k] = [b, fill];
  });
  const radar = el("div", undefined, "inc-radar"); radar.append(svg);
  L.card = el("div", undefined, "inc-hit"); L.card.setAttribute("role", "status");
  L.log = el("div", undefined, "inc-log");
  const right = el("div", undefined, "inc-live-right"), grid = el("div", undefined, "inc-live-grid");
  right.append(L.card, L.log); grid.append(radar, right); L.body.append(grid, bars); box.append(L.head, L.body);
  // a finding stays while the mouse or the keyboard is on it, so its link can be used
  const hold = (on) => () => { L.hold = on; };
  L.card.onmouseenter = hold(true); L.card.onmouseleave = hold(false);
  L.card.addEventListener("focusin", hold(true)); L.card.addEventListener("focusout", hold(false));
  return L;
})();

function incLiveCard(icon, tone, what, title, text, url, pop) {
  const c = incLive.card, t = el("div");
  t.append(el("span", what, "what"), el("b", title), el("span", text, "hint"));
  c.className = "inc-hit " + tone + (pop ? " pop" : "");
  c.replaceChildren(incIcon(icon), t, ...(url ? [incLink("Open", url)] : []));
  if (pop) { c.style.animation = "none"; void c.offsetWidth; c.style.animation = ""; }  // so each one pops up anew
}

function incLiveDot(e, ping) {
  const i = Object.keys(INC_LIVE).indexOf(e.part), n = incLive.dots.childNodes.length, [cx, cy] = incTurn((i + 0.5) * INC_SLICE + (n * 37) % 34 - 17, 22 + (n * 23) % 52);
  if (i < 0) return;
  const g = incSvg("g", { class: e.bad ? "bad" : "" }, incSvg("circle", { cx, cy, r: 4.5 }));
  if (ping) g.prepend(incSvg("circle", { cx, cy, r: 4.5, class: "ping" }));
  incLive.dots.append(g);
}

function incLiveLog(e) {
  const text = e.kind === "found" ? `Found: ${e.title}` : e.text, x = el("div", undefined, e.kind === "found" ? (e.bad ? "bad" : "hit") : e.kind === "skipped" ? "bad" : "");
  x.append(el("time", new Date(e.time * 1000).toLocaleTimeString("en-GB")), " ", text); x.title = text;
  incLive.log.append(x);
  while (incLive.log.childNodes.length > 5) incLive.log.firstChild.remove();
}

function incLiveNext() {  // one finding after another; faster when many wait
  const L = incLive, e = L.hold ? null : L.wait.shift();
  L.timer = 0;
  if (L.hold) { L.timer = setTimeout(incLiveNext, 300); return; }
  if (!e) { incLiveHead(); return; }
  L.shown++;
  incLiveCard(INC_LIVE[e.part]?.[1] || INC_ICONS.look, e.bad ? "bad" : "hit", incYou(e.what, (L.g.name || "").split(" ")[0]), e.title, e.text + (L.wait.length ? ` · ${L.wait.length} more waiting` : ""), e.url, true);
  incLiveDot(e, true); incLiveHead();
  L.timer = setTimeout(incLiveNext, L.wait.length > 15 ? 600 : L.wait.length > 5 ? 1200 : 2500);
}

function incLiveHead() {
  const L = incLive, g = L.g, busy = g.running || L.wait.length || L.timer, now = (g.parts || []).find((p) => p.state === "now");
  L.box.classList.toggle("on", !!busy); L.box.classList.toggle("scan", !!g.running); L.box.classList.toggle("idle", !g.started);
  L.body.hidden = !g.started;
  if (!g.started) { L.state.textContent = "No scan running"; L.count.textContent = "Opens when a check starts"; return; }
  L.state.textContent = g.running ? "Scanning" + (g.name ? " " + g.name : "") + (now ? ": " + INC_LIVE[now.id][0].toLowerCase() : "") : busy ? "Showing what was found" : "Scan finished" + (g.name ? ": " + g.name : "");
  const all = Object.values(L.tally).reduce((a, b) => a + b, 0), things = (n) => `${n} ${n === 1 ? "thing" : "things"} found`;
  L.count.textContent = (busy ? things(L.shown) : things(all)) + (g.waiting ? ` · ${g.waiting} more ${g.waiting === 1 ? "person" : "people"} to check` : "");
  for (const [k, [b, fill]] of Object.entries(L.bars)) {
    const p = (g.parts || []).find((x) => x.id === k);
    b.hidden = !p;
    if (!p) { L.icons[k].setAttribute("class", "inc-ico"); continue; }
    fill.style.width = (p.state === "done" ? 100 : p.state === "now" ? Math.max(4, Math.min(97, 100 * p.done / (p.total || 1))) : 0) + "%";
    b.className = p.state; b.lastChild.textContent = INC_LIVE[k][0] + (p.state === "skipped" ? ": skipped" : "");
    L.icons[k].setAttribute("class", "inc-ico " + p.state);
  }
  if (busy) return;
  const t = L.tally, bit = (n, one, many) => (n ? [`${n} ${n === 1 ? one : many}`] : []), skipped = (g.parts || []).filter((p) => p.state === "skipped").length;
  const text = [...bit(t.passwords, "password to change", "passwords to change"), ...bit(t.stealers, "infected computer", "infected computers"), ...bit(t.breaches, "leak", "leaks"), ...bit((t.accounts || 0) + (t.usernames || 0) + (t.google || 0), "account", "accounts"),
    ...bit(t.mentions, "page or podcast", "pages and podcasts"), ...bit(t.copies, "old copy", "old copies"), ...bit(skipped, "check skipped", "checks skipped")].join(" · ");
  incLiveCard(INC_ICONS.done, "done", "Done", all ? things(all) : "Nothing new found", text || "Details are below");
}

function incLiveFeed(g, polled) {  // what the server says: draw what is new
  const L = incLive;
  if (g.started !== L.run) {  // another check: start from nothing
    clearTimeout(L.timer);
    Object.assign(L, { run: g.started, last: 0, wait: [], shown: 0, tally: {}, timer: 0, hold: false });
    L.dots.replaceChildren(); L.log.replaceChildren();
    if (g.running) incLiveCard(INC_ICONS.look, "", "Working", incYou("Looking for traces of you", (g.name || "").split(" ")[0]), "Findings appear here");
    // a page opened in the middle of a check: what was found before is on the radar already, not shown one by one
    L.skip = polled || (g.running && Date.now() / 1000 - g.started < 10) ? 0 : g.last;
  }
  L.g = { ...g, events: undefined };
  for (const e of g.events || []) {
    if (e.n <= L.last) continue;
    L.last = e.n; incLiveLog(e);
    if (e.kind !== "found") continue;
    L.tally[e.part] = (L.tally[e.part] || 0) + 1;
    if (e.n <= L.skip) { L.shown++; incLiveDot(e); } else L.wait.push(e);
  }
  if (L.wait.length && !L.timer) incLiveNext(); else incLiveHead();
}

function incLiveTiles(g) {  // the numbers below count along
  if (!g.running || g.person !== incPerson) return;
  const key = { accounts: "usernames", pages: "mentions" };
  for (const [k, n] of Object.entries(g.live || {})) {
    const v = document.querySelector(`.inc-tile[data-k="${key[k] || k}"] .val`);
    if (v && v.textContent !== incNum(n)) { v.textContent = incNum(n); v.classList.remove("bump"); void v.offsetWidth; v.classList.add("bump"); }
  }
}

// ---------- the tiles: one number each, with its change since the last check

function incTiles(d) {
  const s = d.summary, h = d.history, r = d.results, b = d.brokers;
  const count = (st) => b.filter((x) => x.status === st).length;
  const tiles = [
    ["passwords", "Leaked passwords", s.passwords, r.passwords && `of ${incNum(s.passwords_total)} in the vault`, true],
    ["stealers", "Infected computers", s.stealers, r.stealers && "whose passwords a virus copied", true],
    ["breaches", "Leaks with your emails", s.breaches, r.breaches && "known data breaches", true],
    ["google", "Public Google accounts", s.google, r.google && "behind your emails", null],
    ["usernames", "Accounts found", s.accounts, (r.usernames || r.accounts) && "with your usernames or emails", null],
    ["mentions", "Pages about you", s.pages, r.mentions && (s.pages_new ? `${incNum(s.pages_new)} new` : "none new"), null],
  ];
  const box = el("div", undefined, "inc-tiles");
  for (const [k, label, v, sub, upBad] of tiles) {
    if (/^(passwords|stealers)$/.test(k) && !d.parts[k]) continue;
    const done = !!r[k === "usernames" ? (r.usernames ? "usernames" : "accounts") : k];
    const t = el("button", undefined, "inc-tile");
    t.type = "button"; t.dataset.k = k;
    t.onclick = () => incOpen(k);
    t.append(el("span", incYou(label), "lab"), el("span", done ? incNum(v) : "–", "val"));
    t.append(el("span", done ? incYou(String(sub)) : "Not checked yet", "sub"));
    const key = k === "usernames" ? "accounts" : k;
    if (done && h.length > 1) {
      const diff = (h[h.length - 1][key] ?? 0) - (h[h.length - 2][key] ?? 0);
      if (diff) t.append(el("span", `${diff > 0 ? "▲" : "▼"} ${Math.abs(diff)} since the check before`, "delta " + (upBad === true ? (diff > 0 ? "up-bad" : "up-good") : "")));
    }
    if (upBad && done) t.append(incBadge(v ? "bad" : "good", v ? "Act on this" : "All clear"));
    if (done && h.length > 2) t.append(incSpark(h.map((x) => x[key] ?? 0)));
    box.append(t);
  }
  // brokers are tracked by hand
  const t = el("button", undefined, "inc-tile");
  t.type = "button";
  t.onclick = () => $("inc-brokers")?.scrollIntoView({ behavior: "smooth", block: "start" });
  const open = count("found") + count("asked"), left = count("");
  t.append(el("span", incYou("Data brokers with your data"), "lab"), el("span", incNum(open), "val"),
    el("span", `${incNum(count("removed"))} removed · ${incNum(left)} not checked`, "sub"));
  if (open) t.append(incBadge("bad", b.some((x) => x.late) ? "No answer in time" : count("found") ? "Ask them to remove" : "Waiting for an answer"));
  else if (!left) t.append(incBadge("good", "All checked"));
  box.append(t);
  return box;
}

function incBadge(kind, text) {
  const s = el("span", undefined, "inc-badge " + kind);
  s.append(el("span", kind === "bad" ? "!" : "✓", "dot"), text);
  return s;
}

function incSpark(vals) {  // a small trend line: earlier checks quiet, the newest one in the accent
  const w = 120, hgt = 28, max = Math.max(1, ...vals), step = w / Math.max(1, vals.length - 1);
  const pts = vals.map((v, i) => [i * step, hgt - 3 - (v / max) * (hgt - 6)]);
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `-4 0 ${w + 8} ${hgt}`); svg.setAttribute("class", "inc-spark"); svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(ns, "polyline");
  line.setAttribute("points", pts.map((p) => p.join(",")).join(" "));
  const dot = document.createElementNS(ns, "circle"), [x, y] = pts[pts.length - 1];
  dot.setAttribute("cx", x); dot.setAttribute("cy", y); dot.setAttribute("r", 4);
  svg.append(line, dot);
  return svg;
}

// ---------- charts, only where there is something to show

function incCharts(d) {
  const r = d.results, list = [];
  const leaks = new Map();
  for (const x of r.breaches?.items || []) for (const b of x.breaches) leaks.set(b.name.toLowerCase(), b);
  const years = {};
  for (const b of leaks.values()) { const y = /^(19|20)\d\d/.exec(b.date || "")?.[0]; if (y) years[y] = (years[y] || 0) + 1; }
  const ys = Object.keys(years).map(Number);
  if (ys.length) {
    const from = Math.max(Math.min(...ys), Math.max(...ys) - 19), cols = [];
    for (let y = from; y <= Math.max(...ys); y++) cols.push([String(y), years[y] || 0]);
    list.push(incChart("Leaks by year", incYou("When the breaches that held your emails happened"), incColumns(cols, (n) => `${n} ${n === 1 ? "leak" : "leaks"}`)));
  }
  const kinds = {};
  for (const b of leaks.values()) for (const k of b.data || []) kinds[k] = (kinds[k] || 0) + 1;
  const top = Object.entries(kinds).sort((a, b) => b[1] - a[1]).slice(0, 8);
  if (top.length) list.push(incChart("What leaked", "Kinds of data in those breaches", incBars(top, (n) => `in ${n} ${n === 1 ? "leak" : "leaks"}`)));
  const users = (r.usernames?.items || []).map((x) => [x.username, x.sites.filter((s) => s.found === true).length]);
  if (users.some(([, n]) => n)) list.push(incChart("Accounts per username", "Sites where each username was found", incBars(users, (n) => `${n} sites`)));
  if (d.platforms.count) {
    const names = Object.fromEntries(d.platforms.types.map((x) => [x.name, x.platforms.map((y) => y.name)])), body = el("div");
    body.append(incBars(d.platforms.types.map((x) => [x.name, x.platforms.length]), (n, k) => `${n} ${n === 1 ? "platform" : "platforms"} (${names[k].slice(0, 8).join(", ")}${n > 8 ? ` and ${n - 8} more` : ""})`), incSmall("See the platforms", () => dosPlatforms()));
    list.push(incChart(incYou("Where your accounts are"), `${incNum(d.platforms.count)} ${d.platforms.count === 1 ? "platform" : "platforms"}, by type`, body));
    const social = d.platforms.types.find((x) => x.name === "Social media")?.platforms || [], list2 = el("div", undefined, "inc-social");
    for (const y of social.slice(0, 12)) {
      const sure = y.finds.some((f) => f.mark === "me"), row = el("div"), t = el("span", y.name);
      t.append(el("small", [...new Set(y.finds.flatMap((f) => f.with))].join(", "))); row.append(t, sure ? incBadge("good", "Correct") : el("small", "Not looked at")); list2.append(row);
    }
    if (social.length) {
      const all = el("div"), ok = social.filter((y) => y.finds.some((f) => f.mark === "me")).length;
      all.append(list2, incSmall(social.length > 12 ? `See all ${social.length}` : "Look through them", () => dosPlatforms("Social media")));
      list.push(incChart("Social media", `${incNum(social.length)} ${social.length === 1 ? "platform" : "platforms"}, ${incNum(ok)} marked correct`, all));
    }
  }
  const pages = (r.mentions?.items || []).map((x) => [x.query.replace(/^"([^"]*)"$/, "$1"), x.results.filter((y) => y.on !== "no" && !y.gone && !/^(not|gone)$/.test(d.marks[y.url])).length]).filter(([, n]) => n).sort((a, b) => b[1] - a[1]).slice(0, 8);
  if (pages.length) list.push(incChart("Pages per search", incYou("Search results for each of your details"), incBars(pages, (n) => `${n} pages`)));
  if (d.subs.total) list.push(nwsChart(d.subs));
  if (d.brokers.some((b) => b.status)) list.push(incChart("Data brokers", "Where you are with each company", incStack(d)));
  if (!list.length) return null;
  const p = el("div", undefined, "panel");
  p.id = "inc-charts";
  const g = el("div", undefined, "inc-charts");
  g.append(...list);
  p.append(g);
  return p;
}

function incChart(title, sub, body) {
  const f = el("figure", undefined, "inc-chart");
  const cap = el("figcaption");
  cap.append(el("strong", title), el("span", sub, "hint"));
  f.append(cap, body);
  return f;
}

function incTip(node, text) {  // hover and keyboard focus show the value
  node.dataset.tip = text; node.tabIndex = 0; node.setAttribute("aria-label", text);
  return node;
}
document.addEventListener("pointerover", (ev) => incTipShow(ev.target.closest?.("[data-tip]")));
document.addEventListener("focusin", (ev) => incTipShow(ev.target.closest?.("[data-tip]")));
document.addEventListener("pointerout", (ev) => { if (ev.target.closest?.("[data-tip]")) incTipShow(null); });
document.addEventListener("focusout", () => incTipShow(null));
function incTipShow(node) {
  let tip = $("inc-tip");
  if (!node) { if (tip) tip.hidden = true; return; }
  if (!tip) { tip = el("div", undefined, "inc-tip"); tip.id = "inc-tip"; tip.setAttribute("role", "tooltip"); document.body.append(tip); }
  tip.textContent = node.dataset.tip; tip.hidden = false;
  const b = node.getBoundingClientRect(), w = tip.offsetWidth;
  tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, b.left + b.width / 2 - w / 2)) + "px";
  tip.style.top = Math.max(8, b.top - tip.offsetHeight - 8) + "px";
}

function incBars(rows, unit) {  // horizontal bars, value at the tip
  const max = Math.max(1, ...rows.map(([, n]) => n)), box = el("div", undefined, "inc-bars");
  for (const [name, n] of rows) {
    const row = incTip(el("div", undefined, "inc-brow"), `${name}: ${unit(n, name)}`);
    const track = el("span", undefined, "track"), fill = el("span", undefined, "fill");
    fill.style.width = (n / max) * 100 + "%";
    track.append(fill);
    row.append(el("span", name, "name"), track, el("span", incNum(n), "num"));
    box.append(row);
  }
  return box;
}

function incColumns(cols, unit) {  // one column per year from one baseline; the highest one is labelled
  const max = Math.max(1, ...cols.map(([, n]) => n)), box = el("div", undefined, "inc-cols"), every = cols.length > 12 ? 5 : 1;
  cols.forEach(([name, n], i) => {
    const c = incTip(el("div", undefined, "col"), `${name}: ${unit(n)}`), bar = el("span", undefined, "bar");
    bar.style.height = (n / max) * 100 + "%";
    if (n === max) bar.append(el("b", incNum(n)));
    c.append(bar, el("span", i % every === 0 || i === cols.length - 1 ? name : "", "yr"));
    box.append(c);
  });
  return box;
}

function incStack(d) {  // one bar, a segment per status, with a legend: never colour alone
  const box = el("div"), bar = el("div", undefined, "inc-stack"), key = el("div", undefined, "inc-key"), n = d.brokers.length;
  for (const st of ["found", "asked", "", "none", "removed"]) {  // red never next to green
    const name = d.statuses[st], c = d.brokers.filter((b) => b.status === st).length;
    if (!c) continue;
    const seg = incTip(el("span", undefined, "st-" + (st || "none-yet")), `${name}: ${c} of ${n}`);
    seg.style.flexGrow = c;
    bar.append(seg);
    const k = el("span");
    k.append(el("i", undefined, "st-" + (st || "none-yet")), `${name} ${c}`);
    key.append(k);
  }
  box.append(bar, key);
  return box;
}

// ---------- the findings, one panel per check

const incComputer = (email, c) => "stealer/" + [email, c.date, c.computer, c.virus].join("|");
function incPartNote(k, d) {
  const r = d.results[k], left = r ? dosLeft(k, d) : 0;
  return !r ? "Not checked yet" : (left ? `${left} to look at · ` : "") + incWhen(r.time);
}
function incPart(k, name, r, d) {
  const p = el("details", undefined, "inc-part"), head = el("div", undefined, "inc-bar"), sum = el("summary");
  p.id = "inc-" + k; p.open = incShown.has(k);
  p.ontoggle = () => { incShown[p.open ? "add" : "delete"](k); };
  sum.append(el("span", incYou(name)), el("span", incPartNote(k, d), "hint"));
  p.append(sum);
  head.append(incSmall(r ? "Check again" : "Check now", async () => {
    try { incStarted(await post(incUrl("/run"), { parts: [k] })); incLive.box.scrollIntoView({ behavior: "smooth", block: "center" }); }
    catch (e) { await question({ title: "Not started", text: e.message, ok: "OK" }); }
  }));
  p.append(head);
  if (k === "mentions") {
    p.append(incOwnBrowser(d), incAddPage(), el("p", `The next check makes ${d.plan} searches, about ${Math.max(1, Math.round(d.plan * 8 / 60))} min, plus news and podcasts, then opens the pages. Other names, words about you and the sites to look in are in Settings above.`.replace("words about you", incPerson ? "words about them" : "words about you"), "hint inc-src"));
  }
  if (!r) return p;
  const items = r.items || [];
  const row = (title, small, ...extra) => {
    const x = el("div", undefined, "item inc-row"), t = el("span");
    t.append(title);
    if (small) t.append(el("small", small));
    x.append(t, ...extra);
    return x;
  };
  // long lists show the first few, with a button for the rest
  const some = (box, rows, first = 6) => {
    rows.slice(0, first).forEach((x) => box.append(x));
    if (rows.length > first) box.append(incSmall(`Show all ${rows.length}`, (ev) => { ev.currentTarget.replaceWith(...rows.slice(first)); }));
  };
  if (k === "passwords") {
    const bad = items.filter((x) => x.count > 0).sort((a, b) => b.count - a.count);
    p.append(el("p", bad.length ? `${bad.length} of ${items.length} passwords are in known leaks. Change them, and do not use them anywhere.` : `None of your ${items.length} passwords is in the known leaks.`, bad.length ? "error" : ""));
    some(p, bad.map((x) => dosRow(row(x.where, `Seen ${incNum(x.count)} times in leaks`, dosButtons("password/" + x.where)), "password/" + x.where)));
  }
  if (k === "stealers") {
    p.append(el("p", "From Hudson Rock, which collects what password-stealing viruses copied. Only your emails are sent to it.", "hint inc-src"));
    for (const x of items) {
      if (!x.computers.length) p.append(row(x.email, "Not among the computers it knows."));
      for (const c of x.computers) p.append(dosRow(row(c.computer || "Unknown computer", [x.email, incDate(c.date) && "infected " + incDate(c.date), c.system, c.virus && "virus " + c.virus, c.sites + c.work > 0 && `passwords of about ${incNum(c.sites + c.work)} sites`].filter(Boolean).join(" · "), dosButtons(incComputer(x.email, c))), incComputer(x.email, c)));
    }
    p.append(incLink("Hudson Rock", "https://www.hudsonrock.com/free-tools"));
  }
  if (k === "copies") {
    p.append(el("p", "When a page is marked Removed, this looks whether the Internet Archive (web.archive.org) still shows an old copy of it.", "hint inc-src"));
    if (!items.length) p.append(el("p", "No page is marked Removed yet."));
    for (const x of [...items].sort((a, b) => !!b.found - !!a.found)) {
      const now = d.copies.includes(x.url), wait = d.asks.some((b) => b.copy === x.url && b.status === "asked");
      p.append(row(x.title, x.found ? `Copies from ${incDate(x.first)} to ${incDate(x.last)}${wait ? " · letter sent" : ""}` : x.found === false ? "No copy" : "The Archive did not answer. Check again later.",
        ...(x.found ? [...(now && !wait ? [incSmall("Letter to the Archive", () => ltrWrite("erase", null, { copy: x.url }), "main")] : []), incLink("Open the copy", x.link)] : [])));
    }
  }
  if (k === "breaches") for (const x of items) {
    p.append(el("h3", `${x.email}: ${x.breaches.length ? x.breaches.length + " leaks" : "no known leaks"}`), el("p", "Source: " + x.source, "hint inc-src"));
    some(p, [...x.breaches].sort((a, b) => String(b.date).localeCompare(String(a.date)))
      .map((b) => dosRow(row(b.name + (b.domain ? ` (${b.domain})` : ""), [incDate(b.date) || b.date, b.data.join(", ")].filter(Boolean).join(" · "), dosButtons("leak/" + b.name), ...ltrLeak(b.name, b.domain), incTopic("leak/" + b.name, "Leak: " + b.name)), "leak/" + b.name)));
  }
  if (k === "accounts") for (const x of items) {
    p.append(el("h3", x.email));
    if (x.checked) p.append(el("p", x.checked + ". Site checks that would message you, or that pose as a browser to get past a site's protection, are left out.", "hint inc-src"));
    if (x.error) p.append(el("p", x.error, "error"));
    for (const a of x.accounts) p.append((a.found === true ? dosRow : (z) => z)(row(a.site, (a.found === true ? "Found" : a.found === false ? "Not found" : "Not sure") + (a.count ? ` (${a.count})` : ""), ...(a.found === true ? [dosButtons("account/" + a.url), incTopic("account/" + a.url, a.site)] : []), incLink("Open", a.url)), "account/" + a.url));
  }
  if (k === "usernames") for (const x of items) {
    const found = x.sites.filter((s) => s.found === true), unsure = x.sites.filter((s) => s.found === null);
    p.append(el("h3", `${x.username}: found on ${found.length} ${found.length === 1 ? "site" : "sites"}`));
    p.append(el("p", "Checked with " + Object.entries(x.checked || {}).map(([k, v]) => `${k} (${v})`).join(", ") + ". Open each one: it may be someone else.", "hint inc-src"));
    for (const e of x.errors || []) p.append(el("p", e, "error"));
    const about = (s) => [`Found by ${(s.by || []).join(", ")}`, ...Object.entries(s.info || {}).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)].join(" · ");
    if (found.length > 1) p.append(dosAll(found.map((s) => "account/" + s.url)));
    some(p, found.map((s) => dosRow(row(s.site, about(s), dosButtons("account/" + s.url), incTopic("account/" + s.url, s.site), incLink("Open", s.url)), "account/" + s.url)), 8);
    const more = el("div", undefined, "inc-more");
    if (unsure.length) {
      const u = el("details");
      u.append(el("summary", `${unsure.length} ${unsure.length === 1 ? "site" : "sites"} gave no clear answer`));
      for (const s of unsure) u.append(row(s.site, "", incLink("Open", s.url)));
      more.append(u);
    }
    const hand = el("details");
    hand.append(el("summary", `Check ${x.by_hand.length} big sites yourself`));
    for (const s of x.by_hand) hand.append(row(s.site, "", incLink("Open", s.url)));
    more.append(hand);
    p.append(more);
  }
  if (k === "google") for (const x of items) {
    if (x.error) { p.append(row(x.email, x.error)); continue; }
    if (!x.found) { p.append(row(x.email, "No public Google account found.")); continue; }
    const facts = [x.name && `Name shown: ${x.name}`, x.own_photo ? "Has its own profile picture" : "Default profile picture",
      x.last_edit && `Profile last changed: ${x.last_edit}`, `Maps: ${x.maps_reviews} reviews, ${x.maps_photos} photos`,
      x.calendar ? "Calendar is PUBLIC" : "Calendar not public", x.games ? "Has a Play Games profile" : "",
      x.services?.length ? "Services: " + x.services.join(", ") : ""].filter(Boolean).join(" · ");
    p.append(dosRow(row(x.email + (x.id ? ` (Google ID ${x.id})` : ""), facts, dosButtons("google/" + x.email), incTopic("google/" + x.email, "Google account: " + x.email), ...(x.maps ? [incLink("Maps profile", x.maps)] : [])), "google/" + x.email));
  }
  if (k === "mentions") incPages(p, r, d);
  return p;
}

// ---------- pages about you: each one once, with the passage that names you

const INC_WHERE = { title: "in the title", code: "in the hidden part of the page (it may be behind a paywall)", address: "in the page's address", podcast: "in the podcast directory", search: "in the search result; the site did not let this program open the page" };
const incDate = (t) => (/^\d{4}-\d\d-\d\d$/.test(t || "") ? t.split("-").reverse().join("/") : "");
function incPages(p, r, d) {
  const all = new Map();
  for (const x of r.items || []) for (const y of x.results) {
    const was = all.get(y.url);
    if (was) { was.by.push(x.query); if (was.on !== "yes" && y.on === "yes") Object.assign(was, y); } else all.set(y.url, { ...y, by: [x.query] });
  }
  const groups = { me: [], yes: [], unknown: [], no: [], not: [], gone: [] };
  for (const y of all.values()) groups[d.marks[y.url] || (y.gone ? "no" : y.on || "unknown")].push(y);
  // most likely you first: words that belong to you, then new ones
  for (const g of Object.values(groups)) g.sort((a, b) => (b.also?.length || 0) - (a.also?.length || 0) || !!b.new - !!a.new || (b.date || "").localeCompare(a.date || ""));
  const n = groups.me.length + groups.yes.length, fresh = [...groups.me, ...groups.yes].filter((y) => y.new).length;
  if (r.late) p.append(el("p", r.late, "error"));
  p.append(el("p", incYou(`${n} ${n === 1 ? "page names" : "pages name"} you${fresh ? `, ${fresh} new since the last check` : ""}. Each page was opened to see if your name is there. It can still be somebody with the same name: mark it False then.`), "hint inc-src"));
  const line = (y) => {
    const x = el("div", undefined, "item inc-row inc-page"), t = el("div", undefined, "inc-page-text"), host = (() => { try { return new URL(y.url).hostname.replace(/^www\./, ""); } catch { return ""; } })();
    const head = el("span"); head.append(...(y.new ? [incBadge("bad", "New"), " "] : []), y.page_title || y.title || y.url);
    t.append(head, el("small", [host, incDate(y.date), INC_WHERE[y.where] && incYou("Your name is ") + INC_WHERE[y.where]].filter(Boolean).join(" · ")));
    if (y.quote || y.text) t.append(el("small", y.quote || y.text, "inc-quote"));
    if (y.shows?.length) t.append(el("small", incYou("Shows your ") + y.shows.join(", "), "error"));
    if (y.also?.length) t.append(el("small", "Also on the page: " + y.also.join(", "), "inc-also"));
    if (d.marks[y.url] === "me" && y.on === "no") t.append(el("small", incYou("Your name was not found on this page.")));
    if (y.why && y.on === "unknown") t.append(el("small", y.why));
    t.append(el("small", /^(Added by you|Found earlier)$/.test(y.by[0]) ? y.by[0] : "Found with " + y.by.slice(0, 4).join(", "), "inc-by"));
    const acts = el("span", undefined, "inc-acts");
    acts.append(dosButtons("page/" + y.url));
    if (d.marks[y.url] !== "not") acts.append(incTopic("page/" + y.url, y.page_title || y.title || y.url));
    if (d.marks[y.url] === "me" && !dlsAsked(d, y.url)) acts.append(incSmall("Remove from search", () => dlsWrite({ links: y.url })));
    acts.append(incLink("Open", y.url));
    x.append(t, acts);
    return dosRow(x, "page/" + y.url);
  };
  const some = (box, rows, first) => {
    rows.slice(0, first).forEach((y) => box.append(line(y)));
    if (rows.length > first) box.append(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(first).map(line))));
  };
  if (groups.me.length) { p.append(el("h3", "Marked correct")); some(p, groups.me, 10); }
  if (groups.yes.length) { p.append(el("h3", incYou(groups.me.length ? "Your name is on these too" : "Your name is on these"))); some(p, groups.yes, 10); }
  for (const [g, title] of [["unknown", "could not be checked, look yourself"], ["no", incYou("came up in the search, but do not name you or are gone")], ["not", "you marked false"], ["gone", "you marked removed"]]) {
    if (!groups[g].length) continue;
    const x = el("details"); x.append(el("summary", `${groups[g].length} ${groups[g].length === 1 ? "page" : "pages"} ${title}`)); some(x, groups[g], 20); p.append(x);
  }
  const errors = new Map(); for (const x of r.items || []) if (x.error) errors.set(x.error, [...(errors.get(x.error) || []), x.query]);
  for (const [e, q] of errors) p.append(el("p", `${e} (${q.slice(0, 3).join(", ")}${q.length > 3 ? ` and ${q.length - 3} more` : ""})`, "hint inc-src"));
  if (d.targets.phones.length) p.append(el("p", "No free service tells which sites have a phone number, so it is searched on public pages here.", "hint inc-src"));
}
// ---------- searching in your own browser: you do the search, Incognito takes the results from the page

const INC_ENGINES = { Google: "https://www.google.com/search?q=", Bing: "https://www.bing.com/search?q=", DuckDuckGo: "https://duckduckgo.com/?q=" };
const incOpened = new Set();  // searches opened since this page was loaded
let incAskedAt = 0, incAskedFor = "", incWaiting = null;

// Reads the links of a results page. It also runs inside the bookmark, on the search engine's page, so it uses nothing from outside.
function incReadLinks(doc) {
  const own = /(^|\.)(google\.[a-z.]{2,6}|gstatic\.com|googleusercontent\.com|bing\.com|duckduckgo\.com|duck\.com|microsofttranslator\.com)$/, out = [], seen = {};
  const real = (href) => {
    let u;
    try { u = new URL(href, "https://www.google.com"); } catch (e) { return ""; }
    const q = u.searchParams;
    if (own.test(u.hostname)) {  // the engine's own link with the page's address inside
      let to = u.pathname === "/url" ? q.get("q") || q.get("url") : q.get("uddg");
      const b = /^a1(.+)/.exec(q.get("u") || "");
      if (!to && b) { try { to = atob(b[1].replace(/-/g, "+").replace(/_/g, "/")); } catch (e) { to = ""; } }
      try { u = new URL(to); } catch (e) { return ""; }
    }
    if (!/^https?:$/.test(u.protocol) || own.test(u.hostname) || u.href.length > 500) return "";
    u.hash = "";
    return u.href;
  };
  for (const a of doc.querySelectorAll("a[href]")) {
    const url = real(a.getAttribute("href")), h = a.querySelector("h2,h3") || a, title = h.textContent.replace(/\s+/g, " ").trim();
    if (!url || title.length < 3) continue;
    if (seen[url]) { if (a.querySelector("h2,h3")) seen[url].title = title.slice(0, 200); continue; }
    let box = a;  // the words around the link, as long as they belong to this result only
    while (box.parentElement && box.parentElement.textContent.length < 700 && ![...box.parentElement.querySelectorAll("a[href]")].some((x) => { const r = real(x.getAttribute("href")); return r && r !== url; })) box = box.parentElement;
    out.push(seen[url] = { url, title: title.slice(0, 200), text: box.textContent.replace(/\s+/g, " ").trim().slice(0, 300) });
    if (out.length === 60) break;
  }
  return out;
}

const incMark = () => "javascript:" + encodeURIComponent(`(()=>{const r=(${incReadLinks})(document).slice(0,40);if(!r.length)return alert("No results on this page.");open(${JSON.stringify(location.origin)}+"/#found="+encodeURIComponent(JSON.stringify({label:location.hostname.replace(/^www\\./,""),rows:r})))})()`);

async function incBring(label, rows, msg, who = incPerson) {
  if (!rows.length) { msg.className = "error"; msg.textContent = "There are no search results in that. On the results page press Ctrl+A, then Ctrl+C, and paste here."; return; }
  try {
    const r = await post(incUrl("/pages", who), { label, rows });
    msg.className = "hint"; msg.textContent = `${r.count} results taken. Each page is opened now to look for ${who ? incFirst(who) + "'s" : "your"} name.`;
    incStarted(r.progress);
  } catch (e) { msg.className = "error"; msg.textContent = e.message; }
}

function incOwnBrowser(d) {
  const x = el("details", undefined, "inc-own"), msg = el("p", undefined, "hint"), list = el("div");
  x.open = !!d.results.mentions?.late || incOpened.size > 0 || !!incWaiting;
  msg.setAttribute("role", "status");
  x.append(el("summary", "Search in your own browser"), el("p", "You search, as anyone does, so no key is needed and you can answer a human check yourself. Incognito then takes the results from the page and opens each one to look for the name. The first few searches find the most.", "hint"));
  const line = (q) => {
    const row = el("div", undefined, "item inc-row"), name = el("span", q), acts = el("span", undefined, "inc-acts");
    for (const [n, url] of Object.entries(INC_ENGINES)) {
      const key = n + q, a = incLink((incOpened.has(key) ? "✓ " : "") + n, url + encodeURIComponent(q));
      a.addEventListener("click", () => { incOpened.add(key); incAskedAt = Date.now(); incAskedFor = incPerson; a.textContent = "✓ " + n; });
      acts.append(a);
    }
    row.append(name, acts);
    return row;
  };
  d.browser.slice(0, 6).forEach((q) => list.append(line(q)));
  if (d.browser.length > 6) list.append(incSmall(`Show all ${d.browser.length} searches`, (ev) => ev.currentTarget.replaceWith(...d.browser.slice(6).map(line))));
  const t = el("textarea");
  t.rows = 2; t.placeholder = "Paste a results page here: Ctrl+A and Ctrl+C on that page, then Ctrl+V here"; t.setAttribute("aria-label", "Paste a page of search results");
  t.onpaste = (ev) => {
    ev.preventDefault();
    const html = ev.clipboardData.getData("text/html"), text = ev.clipboardData.getData("text/plain");
    let rows = html ? incReadLinks(mbxDoc(html)) : [];  // a page read this way runs nothing and loads nothing
    if (!rows.length) rows = [...new Set(text.match(/https?:\/\/[^\s<>"›]+/g) || [])].slice(0, 60).map((url) => ({ url, title: "", text: "" }));
    incBring("Your browser", rows, msg);
  };
  const mark = el("a", "Send to Incognito", "inc-pill");
  mark.href = incMark(); mark.onclick = (ev) => { ev.preventDefault(); msg.className = "hint"; msg.textContent = "Drag it to the bookmarks bar, then click it there while you look at search results."; };
  const tip = el("p", undefined, "hint");
  tip.append("Quicker: drag ", mark, " to your browser's bookmarks bar once. On a results page, click it and the results come here by themselves.");
  x.append(list, t, tip, msg);
  if (incWaiting) {  // results came without a search being opened here: ask first
    const w = incWaiting, ask = el("p");
    ask.append(`${w.rows.length} results came from ${w.label}${incPerson ? " for " + incFirst() : ""}. `, incSmall("Check them", () => { incWaiting = null; ask.remove(); incBring(w.label, w.rows, msg); }, "main"), " ", incSmall("Ignore", () => { incWaiting = null; ask.remove(); }));
    x.append(ask);
  }
  return x;
}

// The bookmark opens My Space with the results behind the #. That tab hands them to the one where Incognito is open.
const incChannel = "BroadcastChannel" in window ? new BroadcastChannel("incognito") : null;
function incArrived() {  // called when My Space opens; true if results are waiting
  if (!incWaiting) return false;
  go("incognito");
  return true;
}
function incTake(w) {
  const rows = (Array.isArray(w?.rows) ? w.rows : []).slice(0, 60).map((r) => ({ url: String(r?.url || "").slice(0, 500), title: String(r?.title || "").slice(0, 200), text: String(r?.text || "").slice(0, 300) }));
  return rows.length ? { label: String(w.label || "your browser").slice(0, 60), rows } : null;
}
if (incChannel) incChannel.onmessage = (ev) => {
  if (ev.data?.kind !== "found" || $("space").hidden || EMBED) return;
  const w = incTake(ev.data);
  if (!w) return;
  incChannel.postMessage({ kind: "taken", id: ev.data.id });
  const asked = Date.now() - incAskedAt < 3600000;
  if (asked && tab === "incognito" && document.querySelector(".inc-own")) incBring(w.label, w.rows, document.querySelector(".inc-own > [role=status]"), incFamily.some((m) => m.id === incAskedFor) ? incAskedFor : "");
  else { incWaiting = w; go("incognito"); }
};
if (location.hash.startsWith("#found=")) {
  let w = null;
  try { w = incTake(JSON.parse(decodeURIComponent(location.hash.slice(7)))); } catch { /* not ours */ }
  window.history.replaceState(null, "", "/");
  incWaiting = w;
  if (w && incChannel) {
    const id = String(Math.random()), here = new BroadcastChannel("incognito");
    here.onmessage = (ev) => { if (ev.data?.kind === "taken" && ev.data.id === id) { incWaiting = null; here.close(); window.close(); document.querySelector("#login h2, #login h1")?.after(el("p", "The results went to the tab where Incognito is open. You can close this one.")); } };
    here.postMessage({ kind: "found", id, ...w });
  }
}

function incAddPage() {  // a page you know of
  const f = el("form", undefined, "inc-bar inc-add"), i = el("input"), b = el("button", "Add a page", "small"), msg = el("span", undefined, "hint");
  i.type = "url"; i.required = true; i.maxLength = 500; i.placeholder = incYou("https://… a page about you that is missing"); i.setAttribute("aria-label", incYou("Address of a page about you")); msg.setAttribute("role", "status");
  f.onsubmit = async (ev) => {
    ev.preventDefault(); b.disabled = true; msg.className = "hint"; msg.textContent = "Opening it…";
    try { await post(incUrl("/page/add"), { url: i.value }); await showIncognito(); incOpen("mentions"); }
    catch (e) { msg.textContent = e.message; msg.className = "error"; b.disabled = false; }
  };
  f.append(i, b, msg);
  return f;
}

// ---------- data brokers, tracked by hand

function incBrokers(d) {
  const p = el("section", undefined, "panel inc-part"), head = el("div", undefined, "inc-head");
  p.id = "inc-brokers";
  const title = el("div");
  title.append(el("h2", "Data brokers"), el("p", incPerson ? `Search, and if ${incFirst()} is there, send the letter. It is written in ${incFirst()}'s name. The time they have to answer is counted here.` : "Search, and if you are there, send the letter. The time they have to answer is counted here.", "hint"));
  const acts = el("div", undefined, "inc-bar"), mine = d.brokers.filter((b) => b.status === "found"), late = d.brokers.filter((b) => b.late);
  if (mine.length > 1) acts.append(incSmall(`Write to all ${mine.length}`, () => ltrAll(mine), "main"));
  head.append(title, acts);
  p.append(head);
  if (late.length) p.append(el("p", `${late.length === 1 ? "1 company has" : late.length + " companies have"} not answered in time.`, "error"));
  const order = { found: 0, asked: 1, "": 2, none: 3, removed: 4 };  // what needs you first
  const rows = [], sorted = [...d.brokers].sort((a, c) => c.late - a.late || order[a.status] - order[c.status] || a.name.localeCompare(c.name));
  for (const b of sorted) {
    const x = el("div", undefined, "item inc-row inc-broker"), t = el("span"), acts = el("div", undefined, "acts");
    t.append(b.name, el("small", ltrWhen(b) || `${b.kind}, ${b.where}${b.time ? " · " + ltrDay(b.time) : ""}`, b.late ? "hh-bad" : ""));
    const s = el("select"), note = el("input");
    s.setAttribute("aria-label", "Status at " + b.name);
    for (const [v, n] of Object.entries(d.statuses)) s.append(Object.assign(el("option", n), { value: v }));
    s.value = b.status;
    note.maxLength = 300; note.placeholder = "Note"; note.value = b.note; note.autocomplete = "off"; note.setAttribute("aria-label", "Note about " + b.name);
    const keep = async () => {
      try { await post(incUrl("/broker"), { id: b.id, status: s.value, note: note.value }); const moved = b.status !== s.value; b.status = s.value; b.note = note.value; x.dataset.st = s.value; if (moved) await ltrFresh(); }
      catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); }
    };
    s.onchange = keep; note.onchange = keep;
    x.dataset.st = b.status;
    acts.append(incLink(b.search ? "Search" : "Website", b.search || b.site));
    if (b.removal) acts.append(incLink("Removal", b.removal));
    const step = ltrNext(b);
    if (b.status !== "removed" && b.status !== "none") acts.append(incSmall(step === "erase" ? "Letter" : step === "remind" ? "Send a reminder" : "Complain", () => ltrWrite(b.status === "asked" && step === "erase" ? "remind" : step, b), b.status === "found" || b.late ? "main" : ""));
    acts.append(s, note, ...(incPerson ? [] : [incTopic("broker/" + b.id, "Data broker: " + b.name)]));
    x.append(t, acts); rows.push(x);
  }
  // the ones that need you, then a few more; the rest behind a button
  const first = incShown.has("brokers") ? rows.length : Math.max(6, sorted.filter((b) => b.status === "found" || b.status === "asked").length + 4);
  rows.slice(0, first).forEach((x) => p.append(x));
  if (rows.length > first) p.append(incSmall(`Show all ${rows.length} companies`, (ev) => { incShown.add("brokers"); ev.currentTarget.replaceWith(...rows.slice(first)); }));
  return p;
}

// ---------- settings: folded away under the Settings button

function incSettings(d) {  // two tabs: how checks are done, and the family
  const p = el("div", undefined, "inc-settings"), bar = el("div", undefined, "chips"), views = { checks: incSettingsTab(d), details: dosDetailsTab(d), family: incFamilyTab() }, tabs = {};
  bar.setAttribute("role", "tablist");
  const show = (k) => { p.dataset.tab = k; for (const t in views) { views[t].hidden = t !== k; tabs[t].setAttribute("aria-selected", String(t === k)); tabs[t].setAttribute("aria-pressed", String(t === k)); } };
  for (const [k, n] of [["checks", "Checks"], ["details", incPerson ? "Details of " + incFirst() : "My details"], ["family", "Family"]]) { tabs[k] = btn(n, () => { show(k); incSetTab = k; }, "chip"); tabs[k].setAttribute("role", "tab"); bar.append(tabs[k]); }
  p.append(bar, views.checks, views.details, views.family);
  show(incSetTab || "checks");
  p.hidden = !incSetTab;
  return p;
}

function incSettingsTab(d) {
  const p = el("div"), msg = el("p");
  msg.setAttribute("role", "status");
  const has = d.installed, tl = d.settings.tools;
  const f = fields(p, [["auto", "Check again every week", { type: "checkbox", note: "Passwords only while the vault is open." }],
    ["sherlock", "Sherlock for usernames (about 400 sites)", { type: "checkbox" }],
    ["maigret", "Maigret for usernames (500 sites)", { type: "checkbox" }],
    ["maigret_all", "Maigret: all of its over 10,000 sites", { type: "checkbox", note: "Much slower, more wrong hits." }],
    ["userscanner", "user-scanner for emails (about 150 sites)", { type: "checkbox", note: "Asks each site if the email has an account there. The sites see your email." }],
    ["hudson", "Hudson Rock: did a virus copy my passwords?", { type: "checkbox", note: "Your emails are sent to this security company, which may keep them." }],
    ["hibp_key", "Have I Been Pwned key (optional)", { type: "password", max: 100, note: d.settings.hibp ? "A key is saved. Leave empty to keep it." : "Without a key, the free XposedOrNot checks your emails." }]],
  { auto: d.settings.auto, ...tl });
  f.inputs.hibp_key.autocomplete = "off";
  const pg = d.settings.pages, rows = (v) => v.split(/[\n,;]/).map((x) => x.trim()).filter(Boolean);
  p.append(el("h3", incYou("Finding pages about you")));
  if (incPerson) p.append(el("p", `Only for ${d.targets.name}, except the key. What is above this is the same for everyone. Words about them are in the Family tab.`, "hint"));
  const g = fields(p, [["names", "Other names", { rows: 3, max: 400, note: "First and last name together: another spelling, a former name, or the name in Cyrillic. One per line. Nicknames of one word go under Usernames" + (incPerson ? " in the Family tab." : " in My Space's Settings.") }],
    ["words", "Words about you", { rows: 3, max: 1500, note: "Employer, school, town, hobby, a show or project you were in. They find more pages, and tell you from others with your name. The first 6 are searched for." }],
    ["sites", "Sites to look in", { rows: 3, max: 1000, note: "News sites often name people only in the text, so each is searched on its own. Up to 12." }],
    ["region", "Country for the search", { options: [["ee-et", "Estonia"], ["lv-lv", "Latvia"], ["lt-lt", "Lithuania"], ["fi-fi", "Finland"], ["se-sv", "Sweden"], ["ru-ru", "Russia"], ["de-de", "Germany"], ["uk-en", "United Kingdom"], ["us-en", "United States"], ["wt-wt", "No country"]] }],
    ["service", "Search with your own key too", { options: [["", "No, only DuckDuckGo"], ["serper", "Serper (Google's results)"], ["brave", "Brave Search"]] }],
    ["search_key", "Key for it", { type: "password", max: 200, note: d.settings.search_key ? "A key is saved. Leave empty to keep it." : "Optional. Google's results usually find the most. The same key as in Chat's Options works." }],
    ["podcasts", "Look in podcasts (Apple's free directory)", { type: "checkbox" }],
    ["profile", "Use my work, projects and schools from Settings as words about me", { type: "checkbox", note: d.targets.about?.length ? "Now: " + d.targets.about.join(", ") + ". They are sent to the search engines together with your name." : "Settings has none yet (My Space's Settings, CV)." }]].filter(([k]) => !incPerson || (k !== "words" && k !== "profile")),
  { ...pg, names: pg.names.join("\n"), words: pg.words.join("\n"), sites: pg.sites.join("\n") });
  g.inputs.search_key.autocomplete = "off";
  p.append(el("p", has === null ? "The online check helper is not running." :
    ["Sherlock", "Maigret", "GHunt", "user-scanner"].map((n) => `${n} ${has[n.toLowerCase().replace("-", "")] ? "✓" : "not installed"}`).join(" · ") +
    (has.ghunt ? (has.ghunt_signed_in ? " · GHunt signed in" : " · GHunt not signed in (see the README)") : ""), "hint"));
  const tools = el("div", undefined, "inc-bar");
  tools.append(incSmall("Save settings", async () => {
    const v = f(), w = g();
    try {
      await post(incUrl("/settings"), { search_key: w.search_key || null,
        pages: { region: w.region, service: w.service, podcasts: w.podcasts, profile: w.profile ?? true, names: rows(w.names), words: rows(w.words || ""), sites: rows(w.sites) }, auto: v.auto, hibp_key: v.hibp_key || null, tools: { sherlock: v.sherlock, maigret: v.maigret, maigret_all: v.maigret_all, userscanner: v.userscanner, hudson: v.hudson } });
      const now = await get(incUrl("")); document.querySelector(".inc-tiles")?.replaceWith(incTiles(now));  // a check switched off takes its number along
      msg.textContent = "Saved."; msg.className = ""; f.inputs.hibp_key.value = g.inputs.search_key.value = "";
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }, "main"));
  if (d.settings.search_key) tools.append(incSmall("Remove the search key", async () => { try { await post(incUrl("/settings"), { auto: f().auto, search_key: "" }); await showIncognito(); } catch (e) { msg.textContent = e.message; msg.className = "error"; } }));
  if (d.settings.hibp) tools.append(incSmall("Remove the leak-check key", async () => { try { await post(incUrl("/settings"), { auto: f().auto, hibp_key: "" }); await showIncognito(); } catch (e) { msg.textContent = e.message; msg.className = "error"; } }));
  p.append(tools, msg);
  return p;
}
