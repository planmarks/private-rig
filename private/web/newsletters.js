"use strict";
// Incognito's newsletters: senders whose mails can be unsubscribed from, found while mailbox.js reads the mailbox file. You tag each
// one Keep or Unwanted, and leave the unwanted ones. Loaded after delist.js. Names start with nws.
const nws = { d: null, box: null, show: "", q: "", to: "", more: 30, busy: false, stop: false, note: "", bad: false };
const NWS_SAYS = /unsubscri|\bopt(?:ing)?[ -]?out\b|loobu|t[üu]hista.{0,30}(?:tellimus|uudiskir)|ei soovi.{0,60}(?:uudiskir|kirju|pakkumi)|отпис|abmelden|abbestell|(?:peruuta|lopeta).{0,20}tilau|avregistrera|avsluta.{0,20}prenumeration|désinscri|désabonn/i;
const NWS_LINK = /unsub|opt-?out|loobu|abmeld|desinscri|desabon/i, NWS_HERE = /\b(?:here|link|click|hier|ici)\b|siit|siin|siia|sellel|здесь|тут|сюда|ссылк|tästä|tässä|här/i;
const NWS_PEOPLE = /@(?:gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|icloud|me|mac|aol|gmx|web|proton|protonmail|pm|yandex|ya|mail|bk|list|inbox|rambler|hot|online|neti|zoho)\.(?:com|net|de|me|ru|ee|lv|fr|co\.uk)$/;

// ---------- reading the mailbox: the header lines first, the text only if they hold no link
const nwsOne = (t) => { const all = [...new Set(t.toLowerCase().match(/[\w.+-]{1,64}@[a-z0-9.-]{3,120}/g) || [])]; return all.length === 1 ? all[0] : ""; };
function nwsHead(get1, text, x, subs) {  // -> the sender, if the text of this mail should be looked through
  const said = get1("List-Unsubscribe"), ways = (said.match(/<[^>]{5,4200}>/g) || [said]).map((w) => w.replace(/[<>\s]/g, "")).filter((w) => w.length <= 4000);
  const link = ways.find((w) => /^https:/i.test(w)) || ways.find((w) => /^http:/i.test(w)) || "", mail = ways.find((w) => /^mailto:/i.test(w)) || "", head = !!(link || mail);
  if (!head && (NWS_PEOPLE.test(x.sender) || /^(re|fw|fwd|vs|edasi)\s*:/i.test(x.subject))) return null;  // a letter from a person, or one that quotes a newsletter
  const sender = x.sender.replace(/\+[^@]*/, ""), to = nwsOne(get1("To")) || nwsOne(get1("Delivered-To")), key = sender + "|" + to;  // each address of yours has its own subscription
  const s = subs.get(key) || { sender, to, name: "", subject: "", n: 0, first: x.day, last: x.day, at: "", forged: false, post: "", link: "", mail: "", head: false, tries: 0 };
  subs.set(key, s);
  s.n++; if (x.day < s.first) s.first = x.day; if (x.day >= s.last) Object.assign(s, { last: x.day, name: x.name || s.name, subject: x.subject });
  if (head) {
    if (s.head && x.day < s.at) return null;
    const dkim = (text.match(/^Authentication-Results:.*$/gim) || []).join(" ");
    Object.assign(s, { head: true, at: x.day, link, mail, post: /^https:/i.test(link) && /List-Unsubscribe=One-Click/i.test(get1("List-Unsubscribe-Post")) ? link : "", forged: /dkim=/i.test(dkim) && !/dkim=pass/i.test(dkim) });
    return null;
  }
  if (s.head || (s.at ? Date.parse(x.day) - Date.parse(s.at) < 30 * 864e5 : s.tries >= 8)) return null;
  s.tries++;
  return s;
}
function nwsBody(s, day, plain, html) {  // the newest link counts
  if (s.head || day < s.at) return;
  const link = nwsFind(plain, html);
  if (link && link.length <= 4000) { s.link = link; s.at = day; }
}
function nwsFind(plain, html) {  // the unsubscribe link in the text of a mail. The page made here is never shown and loads nothing
  let best = "", most = 0;
  if (html && (NWS_SAYS.test(html) || NWS_LINK.test(html) || /&(?:#|\w+uml;)/.test(html))) {
    for (const a of mbxDoc(html).querySelectorAll("a[href], area[href]")) {
      const u = a.getAttribute("href").trim(), t = (a.textContent + " " + (a.title || "") + " " + [...a.querySelectorAll("img[alt]")].map((i) => i.alt).join(" ")).replace(/\s+/g, " ").trim();
      if (!/^https?:\/\//i.test(u)) continue;
      const w = (a.parentElement?.textContent || "").replace(/\s+/g, " ");
      const n = t.length < 200 && NWS_SAYS.test(t) ? 3 : t.length < 60 && NWS_HERE.test(t) && w.length < 500 && NWS_SAYS.test(w) ? 2 + (500 - w.length) / 1000 :  // “click here”: the shorter the sentence around it, the surer
        NWS_LINK.test(u) ? 1 : 0;
      if (n && n >= most) { best = u; most = n; }
    }
  }
  if (best) return best;
  for (const m of plain.matchAll(/https?:\/\/[^\s<>"')\]]+/gi)) {
    const before = plain.slice(Math.max(0, m.index - 160), m.index).split(/https?:\/\/\S+/i).pop();
    if (NWS_LINK.test(m[0]) || NWS_SAYS.test(before.replace(/\s+/g, " "))) best = m[0];
  }
  return best;
}
function nwsOwner(subs) {  // whose mailbox it is: the address most newsletters went to
  const n = {};
  for (const s of subs.values()) if (s.at && s.to) n[s.to] = (n[s.to] || 0) + s.n;
  return (Object.entries(n).sort((a, b) => b[1] - a[1])[0]?.[0] || "").slice(0, 320);
}
const nwsList = (subs) => [...subs.values()].filter((s) => s.at).sort((a, b) => (a.last < b.last ? 1 : -1)).slice(0, 10000).map(({ head: _, tries: __, ...s }) => ({ ...s, sender: s.sender.slice(0, 320), name: s.name.slice(0, 300), subject: s.subject.slice(0, 1000) }));
async function nwsSend(all, who) {  // -> how many are in the list now
  let total = who === incPerson && nws.d ? nws.d.items.length : 0;
  for (let i = 0; i < all.length;) {
    const some = []; let size = 0;
    while (i < all.length && size < 700000 && some.length < 4000) { size += JSON.stringify(all[i]).length; some.push(all[i++]); }
    total = (await post(incUrl("/subs", who), { items: some })).subs;
  }
  return total;
}

// ---------- the panel
const NWS_LISTS = [["", "Not decided"], ["unwanted", "Unwanted"], ["keep", "Keep"], ["done", "Unsubscribed"]];
const nwsIn = (x) => (x.tag === "unwanted" && x.done ? "done" : x.tag);
function nwsPanel() {
  nws.box = el("section", undefined, "panel hh nws"); nws.box.id = "inc-subs";
  if (nws.who !== incPerson) Object.assign(nws, { who: incPerson, d: null, show: "", q: "", to: "", more: 30, note: nws.busy ? nws.note : "", bad: false });
  nws.box.append(el("h2", "Newsletters"), el("p", "Loading…", "hint"));
  nwsLoad();
  return nws.box;
}
async function nwsLoad() {
  const box = nws.box, who = incPerson;
  let d;
  try { d = await get(incUrl("/subs", who)); } catch (e) { if (nws.box === box) box.replaceChildren(el("h2", "Newsletters"), el("p", e.message, "error")); return; }
  if (nws.box !== box || who !== incPerson) return;
  if (!nws.d && !d.items.some((x) => !nwsIn(x)) && d.items.some((x) => nwsIn(x) === "unwanted")) nws.show = "unwanted";
  nws.d = d; nwsDraw();
}
function nwsDraw() {
  const box = nws.box, all = nws.d.items, head = el("div", undefined, "inc-head"), title = el("div"), bar = el("div", undefined, "inc-bar"), list = el("div");
  title.append(el("h2", "Newsletters"), el("p", all.length ? incYou("Senders in your mailboxes that let you unsubscribe. Tag each one, then leave the unwanted ones.") : "Which newsletters and other regular mails can be stopped?", "hint"));
  head.append(title, bar);
  const state = el("p", nws.note, nws.bad ? "error" : "hh-said"), prog = el("progress"); state.id = "nws-state"; state.hidden = !nws.note; state.setAttribute("role", "status"); prog.id = "nws-prog"; prog.max = 1; prog.hidden = !nws.busy; prog.setAttribute("aria-label", "How far it is");
  box.replaceChildren(head, mbxStatus(), prog, state);
  if (!all.length) {
    nwsCount();
    box.append(el("p", "They are found in a copy of your mailbox. How to get one is described under Forgotten accounts. You can choose several files at once."), ...mbxPick("Choose mailbox files"));
    return;
  }
  const go = incSmall("", nwsLeaveAll, "main"), stop = incSmall("Stop", () => { nws.stop = true; }), chips = el("div", undefined, "chips dos-chips");
  stop.hidden = !nws.busy;
  bar.append(go, stop, ...mbxPick("Add more mailboxes", ""), incSmall("Clear this list", async () => {
    if (!await question({ title: "Clear the list?", text: "The senders, your tags and what you unsubscribed from are deleted here. Nothing changes at the senders.", ok: "Clear", danger: true })) return;
    try { await post(incUrl("/subs/clear"), {}); nws.note = ""; await nwsLoad(); } catch (e) { await question({ title: "Not cleared", text: e.message, ok: "OK" }); }
  }));
  const count = () => {  // the numbers follow each tag; the rows stay where they are
    nwsCount();
    const n = all.filter((x) => nwsIn(x) === "unwanted").length;
    go.textContent = `Unsubscribe from all unwanted (${n})`; go.disabled = !n || nws.busy;
    chips.replaceChildren(...NWS_LISTS.map(([k, name]) => { const b = btn(`${name} ${incNum(all.filter((x) => nwsIn(x) === k).length)}`, () => { nws.show = k; nws.more = 30; nwsDraw(); }, "chip"); b.setAttribute("aria-pressed", String(nws.show === k)); return b; }));
  };
  count();
  const find = el("input", undefined, "nws-find"), tools = el("div", undefined, "inc-bar nws-tools"), each = el("span", undefined, "inc-bar");
  find.type = "search"; find.placeholder = "Search senders"; find.value = nws.q; find.setAttribute("aria-label", "Search senders");
  const rows = () => { const q = nws.q.toLowerCase(); return all.filter((x) => nwsIn(x) === nws.show && (!nws.to || x.to === nws.to) && (!q || `${x.name} ${x.sender} ${x.to} ${x.subject}`.toLowerCase().includes(q))); };
  const fill = () => {
    const some = rows();
    list.replaceChildren(...some.slice(0, nws.more).map((x) => nwsRow(x, count)));
    if (!some.length) list.append(el("p", nws.q || nws.to ? "No sender fits." : nws.show ? "None here." : "Every sender has a tag."));
    if (some.length > nws.more) list.append(incSmall(`Show more (${incNum(some.length - nws.more)} left)`, () => { nws.more += 100; fill(); }));
    each.replaceChildren();
    if (some.length > 1 && !nws.show) for (const [k, name] of [["keep", "Keep"], ["unwanted", "Unwanted"]]) each.append(incSmall(`Tag all ${incNum(some.length)} ${name}`, async () => {
      if (!await question({ title: `Tag ${incNum(some.length)} senders ${name}?`, text: `${nws.q || nws.to ? `All without a tag${nws.to ? ` that write to ${nws.to}` : ""}${nws.q ? ` and fit “${nws.q}”` : ""}.` : "All senders without a tag."} This only sets the tag.`, ok: "Tag them" })) return;
      try { await post(incUrl("/subs/tag"), { ids: some.map((x) => x.id), tag: k }); await nwsLoad(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); }
    }));
  };
  find.oninput = () => { nws.q = find.value.trim(); nws.more = 30; fill(); };
  tools.append(find);
  const tos = Object.entries(all.reduce((n, x) => { if (x.to) n[x.to] = (n[x.to] || 0) + 1; return n; }, {})).sort((a, b) => b[1] - a[1]).slice(0, 30);
  if (nws.to && !tos.some(([k]) => k === nws.to)) nws.to = "";
  if (tos.length > 1) {  // several mailboxes: one address at a time
    const pick = el("select", undefined, "nws-to"); pick.setAttribute("aria-label", "Which of your addresses");
    for (const [k, name] of [["", "All addresses"], ...tos.map(([k, n]) => [k, `${k} (${incNum(n)})`])]) pick.append(Object.assign(el("option", name), { value: k }));
    pick.value = nws.to; pick.onchange = () => { nws.to = pick.value; nws.more = 30; fill(); }; tools.append(pick);
  }
  tools.append(each); box.append(chips);
  if (nws.show === "unwanted") box.append(el("p", "Senders marked “automatic” are left with the button above. The others want you to open their page or send a mail: do that, then press I did it.", "hint inc-src"));
  if (!nws.show) box.append(el("p", "Do not unsubscribe from senders you never dealt with: it tells them that somebody reads your address. Mark those as spam in your mail program.", "hint inc-src"));
  if (nws.show === "done") box.append(el("p", "They have 10 days to stop. If you read a newer mailbox file and they still write, they are back under Unwanted.", "hint inc-src"));
  box.append(tools, list); fill();
}
// ---------- in the statistics
const NWS_SHOWN = [["unwanted", "Unwanted", "st-found"], ["open", "Not decided", "st-none-yet"], ["keep", "Keep", "st-none"], ["done", "Unsubscribed", "st-removed"]];  // red never next to green
function nwsChart(n) {
  const body = el("div"), figures = el("div", undefined, "nws-figures"), bar = el("div", undefined, "inc-stack");
  const figure = (name, v, cls) => { const x = el("div"), l = el("span"); if (cls) l.append(el("i", undefined, cls)); l.append(name); x.append(el("strong", incNum(v)), l); figures.append(x); };
  figure("Total", n.total);
  for (const k of ["keep", "unwanted", "open", "done"]) { const [, name, cls] = NWS_SHOWN.find((x) => x[0] === k); figure(name, n[k], cls); }
  for (const [k, name, cls] of NWS_SHOWN) if (n[k]) { const seg = incTip(el("span", undefined, cls), `${name}: ${incNum(n[k])} of ${incNum(n.total)}`); seg.style.flexGrow = n[k]; bar.append(seg); }
  body.append(figures, bar, incSmall("Go to Newsletters", () => $("inc-subs")?.scrollIntoView({ behavior: "smooth", block: "start" })));
  const f = incChart("Newsletters", "Senders in your mailboxes that let you unsubscribe".replace("your", incPerson ? "the" : "your"), body);
  f.id = "nws-chart";
  return f;
}
function nwsCount() {  // the statistics follow each tag
  const n = { total: nws.d.items.length, keep: 0, unwanted: 0, done: 0, open: 0 };
  for (const x of nws.d.items) n[nwsIn(x) || "open"]++;
  if (dos.d) dos.d.subs = n;
  const old = $("nws-chart");
  if (old) { if (n.total) old.replaceWith(nwsChart(n)); else old.remove(); }
}
const NWS_WAY = { auto: "automatic", page: "on their page", mail: "by mail" };
function nwsRow(x, count) {
  const row = el("div", undefined, "item inc-row"), t = el("span", x.name && x.name.toLowerCase() !== x.sender ? x.name : x.sender), acts = el("span", undefined, "inc-bar"), tags = el("span", undefined, "dos-say"), at = nwsIn(x);
  t.append(el("small", [x.name ? x.sender : "", hhMany(incNum(x.n), "mail").replace(/^1 mails$/, "1 mail"), `last ${incDate(x.last)}`, x.to && `to ${x.to}`].filter(Boolean).join(" · ")));
  if (x.subject) t.append(el("small", `“${x.subject.slice(0, 120)}”`));
  if (x.again) t.append(el("small", "Still wrote more than 10 days after you unsubscribed", "hh-bad"));
  if (x.fail) t.append(el("small", `Automatic did not work: ${x.fail}`, "hh-bad"));
  if (x.forged) t.append(el("small", "The mail server could not prove who sent this, so it is not done automatically", "hh-bad"));
  const did = (yes) => incSmall(yes ? "I did it" : "Undo", async () => { try { await post(incUrl("/subs/done"), { ids: [x.id], done: yes }); await nwsLoad(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } });
  const draw = () => {
    acts.replaceChildren();
    if (at === "done") { t.append(el("small", `Unsubscribed ${NWS_WAY[x.how] || ""} on ${dosDay(x.done)}`.replace("automatic", "automatically"))); acts.append(did(false)); return; }
    if (x.tag === "keep") return;
    if (x.way === "auto") { const b = incSmall("Unsubscribe", () => nwsLeave([x])); b.title = `Automatic: asks ${x.goes} to stop`; b.disabled = nws.busy; acts.append(b); return; }
    const a = incLink(x.way === "page" ? "Unsubscribe on their page" : "Write the mail", x.way === "page" ? x.link : x.mail);
    a.title = x.way === "page" ? `Opens ${x.goes}` : `Opens your mail program.${x.to ? ` Send it from ${x.to}.` : ""}`;
    if (x.way === "mail") a.removeAttribute("target");
    acts.append(a); if (x.tag === "unwanted") acts.append(did(true));
  };
  for (const [k, name, cls] of at === "done" ? [] : [["keep", "Keep", "yes"], ["unwanted", "Unwanted", "no"]]) {
    const b = btn(name, async () => {
      const next = x.tag === k ? "" : k;
      try { await post(incUrl("/subs/tag"), { ids: [x.id], tag: next }); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); return; }
      x.tag = next; tags.querySelectorAll("button").forEach((y) => y.setAttribute("aria-pressed", String(y === b && !!next))); draw(); count();
    }, "small " + cls);
    b.setAttribute("aria-pressed", String(x.tag === k)); tags.append(b);
  }
  if (x.tag === "unwanted" && at !== "done") t.append(el("small", `Unsubscribe: ${NWS_WAY[x.way]}${x.way === "page" ? `, opens ${x.goes}` : ""}`));
  draw(); row.dataset.tag = at; row.append(t, tags, acts);
  return row;
}
async function nwsLeaveAll() {
  const all = nws.d.items.filter((x) => nwsIn(x) === "unwanted"), auto = all.filter((x) => x.way === "auto"), hand = all.length - auto.length;
  const rest = hand ? `${hhMany(hand, "sender")} ${hand === 1 ? "wants" : "want"} you to open a page or send a mail. ${hand === 1 ? "It stays" : "They stay"} in the list under Unwanted.` : "";
  if (!auto.length) { nws.show = "unwanted"; nws.bad = false; nws.note = "None of these can be left automatically. " + rest; nwsDraw(); return; }
  if (!await question({ title: `Unsubscribe from ${hhMany(auto.length, "sender")}?`, text: `Each gets the same request that the unsubscribe button of a mail program sends. This cannot be taken back here: you would have to subscribe again. ${rest}`, ok: "Unsubscribe" })) return;
  await nwsLeave(auto, rest);
}
async function nwsLeave(all, rest = "") {  // five at a time, so it can be stopped
  if (nws.busy) return;
  const who = incPerson; let ok = 0, no = 0, n = 0;
  nws.busy = true; nws.stop = nws.bad = false; nws.note = "Unsubscribing…"; nwsDraw();
  try {
    const open = all.filter((x) => x.tag !== "unwanted");
    if (open.length) await post(incUrl("/subs/tag", who), { ids: open.map((x) => x.id), tag: "unwanted" });
    for (; n < all.length && !nws.stop; n += 5) {
      const { said } = await post(incUrl("/subs/leave", who), { ids: all.slice(n, n + 5).map((x) => x.id) });
      for (const why of Object.values(said)) if (why) no++; else ok++;
      nws.note = `Unsubscribing, ${Math.min(n + 5, all.length)} of ${all.length}…`;
      if (who === incPerson && $("nws-state")) { $("nws-state").textContent = nws.note; $("nws-prog").value = Math.min(1, (n + 5) / all.length); }
    }
    nws.note = [nws.stop && n < all.length ? "Stopped." : "", ok ? `${hhMany(ok, "sender")} accepted the request.` : "", no ? `${hhMany(no, "sender")} did not: use the page instead, under Unwanted.` : "", rest].filter(Boolean).join(" "); nws.bad = !ok && !!no;
  } catch (e) { nws.bad = true; nws.note = (ok ? `${hhMany(ok, "sender")} accepted the request. Then it stopped: ` : "") + e.message; }
  nws.busy = false;
  if (who !== incPerson) nws.note = "";
  else if (tab === "incognito") { if (no || rest) nws.show = "unwanted"; await nwsLoad(); }
}
