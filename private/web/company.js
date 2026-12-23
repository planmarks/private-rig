"use strict";
// Incognito for your own companies: what strangers find out about their domains, from public lists. Shown with your own results
// only. Loaded after mailbox.js. Names start with cmp.
const cmp = { box: null, d: null, timer: 0, note: "", wait: false, open: new Set() };
const cmpUrl = "/api/incognito/company";

function cmpPanel() {
  cmp.box = el("section", undefined, "panel hh"); cmp.box.id = "inc-company";
  cmp.box.append(el("h2", "My companies online"), el("p", "Loading…", "hint"));
  cmpLoad();
  return cmp.box;
}
async function cmpLoad() {
  clearTimeout(cmp.timer);
  const box = cmp.box;
  let d;
  try { d = await get(cmpUrl); } catch (e) { if (cmp.box === box) box.replaceChildren(el("h2", "My companies online"), el("p", e.message, "error")); return; }
  if (cmp.box !== box || !box.isConnected) return;  // the page was drawn again meanwhile
  const was = cmp.d?.progress.running || cmp.wait;
  cmp.d = d;
  if (d.progress.running) cmp.timer = setTimeout(cmpLoad, 2500);
  else if (was) { cmp.wait = false; cmp.note = d.progress.error || "Finished."; await dosFresh(); }
  cmpDraw();
}
async function cmpRun(domains) {
  const yes = await question({ title: domains.length === 1 ? `Is ${domains[0]} yours?` : `Are these ${domains.length} domains yours?`, ok: "Yes, check",
    text: `${domains.length > 1 ? domains.join(", ") + ". " : ""}Check only domains of your own company. The domain is looked up in public lists: certificates, web archives, the name system (DNS), code sites and key servers. Those services see the domain. Your website is not opened or tested. It can take 20 minutes for each; you can close this page.` });
  if (!yes) return;
  cmp.note = "";
  try { await post(cmpUrl + "/run", { domains }); cmp.wait = true; } catch (e) { cmp.note = e.message; cmpDraw(); return; }
  await cmpLoad();
}
function cmpDraw() {
  const d = cmp.d, box = cmp.box, head = el("div", undefined, "inc-head"), title = el("div"), bar = el("div", undefined, "inc-bar"), run = d.progress.running, tools = Object.entries(d.tools), some = tools.some(([, on]) => on);
  title.append(el("h2", "My companies online"), el("p", "Addresses, emails and look-alikes of your companies' domains that anyone can find.", "hint"));
  if (d.domains.length > 1) { const all = incSmall("Check all", () => cmpRun(d.domains.map((x) => x.domain)), "main"); all.disabled = run || !some; bar.append(all); }
  head.append(title, bar);
  const state = el("p", run ? d.progress.step + "…" : cmp.note, run || !cmp.note ? "hint" : cmp.note === "Finished." ? "hh-said" : "error");
  state.setAttribute("role", "status"); state.hidden = !state.textContent;
  box.replaceChildren(head, state);
  if (!d.domains.length) {
    const p = el("p", "Write your company's website or email in Settings, and its domain appears here. ");
    p.append(btn("Open Settings", () => { $("q").value = ""; go("settings"); }, "link")); box.append(p);
    return;
  }
  for (const x of d.domains) box.append(cmpOne(x, run, some));
  box.append(el("p", tools.map(([n, on]) => `${n} ${on ? "✓" : "not installed"}`).join(" · "), "hint"));
}
function cmpOne(x, run, some) {
  const box = el("details", undefined, "hh-dev"), top = el("summary"), t = el("span", x.domain), r = x.result, fine = new Set(x.fine), fresh = new Set(r?.new || []);
  t.append(el("small", [x.company, r && "checked " + incWhen(r.time)].filter(Boolean).join(" · ")));
  top.append(t, !r ? el("span", "Not checked yet", "hint") : x.odd.length ? incBadge("bad", hhMany(x.odd.length, "address", "addresses") + " to look at") : incBadge("good", "Nothing odd in the addresses"));
  if (fresh.size) top.append(incBadge("bad", `${fresh.size} new`));
  box.append(top); box.open = cmp.open.has(x.domain);
  box.ontoggle = () => { cmp.open[box.open ? "add" : "delete"](x.domain); };
  const check = incSmall(r ? "Check again" : "Check now", () => cmpRun([x.domain]), r ? "" : "main"), acts = el("div", undefined, "inc-bar");
  check.disabled = run || !some; acts.append(check); box.append(acts);
  if (!r) return box;
  box.append(el("p", "Found with " + r.by.join(" and ") + ".", "hint"));
  for (const e of r.errors) box.append(el("p", e, "error"));
  const say = async (items, yes) => { try { await post(cmpUrl + "/fine", { domain: x.domain, items, yes }); await cmpLoad(); await dosFresh(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  const line = (v, link, bad) => {
    const row = el("div", undefined, "item inc-row"), s = el("span", v, bad && !fine.has(v) ? "hh-bad" : ""), known = fine.has(v);
    row.append(s, ...(fresh.has(v) ? [incBadge("bad", "New")] : []));
    if (bad) { const b = incSmall(known ? "✓ It is fine" : "It is fine", () => say([v], !known)); b.setAttribute("aria-pressed", String(known)); row.append(b); }
    if (link) row.append(incLink("Open", link));
    return row;
  };
  const list = (name, rows, about, link, bad, first = 6) => {
    if (!rows.length) return;
    box.append(el("h3", `${name} (${rows.length})`), el("p", about, "hint inc-src"));
    const sorted = [...rows].sort((a, b) => fine.has(a) - fine.has(b) || fresh.has(b) - fresh.has(a)), make = (v) => line(v, link && link(v), bad);
    box.append(...sorted.slice(0, first).map(make));
    if (rows.length > first) box.append(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...sorted.slice(first).map(make))));
  };
  const web = (h) => "https://" + h, odd = new Set(x.odd), rest = r.hosts.filter((h) => !odd.has(h));
  list("Look at these addresses", x.odd, "Their names say test, old, admin or the like. If one is still running, it is often the least looked after.", web, true, 20);
  list("Work emails anyone can find", r.emails, "Expect false invoices and phishing here.", null, true);
  list("Domains that look almost the same", r.similar, "Somebody has registered them. Do not sign in or type anything there.", null, true);
  list("Public code that may be about you", r.code, "Found by the name only, so it may be someone else's. Look for passwords and keys in your own.", (u) => u, false);
  if (rest.length) { const m = el("details"); m.append(el("summary", `All other addresses (${rest.length})`), ...rest.map((h) => line(h, web(h), false))); box.append(m); }
  return box;
}
