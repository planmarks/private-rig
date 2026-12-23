"use strict";
// Incognito's dossier: a map of how a person's details, accounts, leaks and pages hang together, the report of what to do,
// and the buttons that say if a finding is correct. Loaded after incognito.js and uses its helpers. Names start with dos.
const dos = { view: "map", sure: false, off: new Set(), pick: "", at: new Map(), who: null, d: null, box: null, types: new Set() };
const DOS_KINDS = { name: "Names", email: "Emails", user: "Usernames", phone: "Phones", domain: "Domains", plate: "Number plates", stealer: "Infected computers", google: "Google", leak: "Leaks", username: "Usernames found", address: "Emails found", account: "Accounts", page: "Pages" };
const DOS_ICON = { me: "M12 8m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M4 21c0-4 4-6.500 8-6.500s8 2.500 8 6.500", name: "M4 5h16v14H4zM8 10h8M8 14h5", email: "M3 6h18v12H3zM3 7l9 6 9-6", phone: "M7 3h10v18H7zM11 18h2",
  domain: "M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18", plate: "M2 7h20v10H2zM6 10v4M10 10v4M14 10v4M18 10v4", leak: "M12 4 21 20H3zM12 10v4M12 17v.1", google: "M19 8a8 8 0 1 0 1 4h-7", page: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  account: "M4 4h16v16H4zM12 10m-2.500 0a2.500 2.500 0 1 0 5 0a2.500 2.500 0 1 0-5 0M7.500 17c.5-2.500 2.500-3.500 4.500-3.500s4 1 4.500 3.500" };
DOS_ICON.user = DOS_ICON.username = INC_LIVE.usernames[1]; DOS_ICON.address = DOS_ICON.email; DOS_ICON.stealer = INC_LIVE.stealers[1];

// ---------- correct, false or removed, next to each finding
const dosWord = (v) => (v === "me" ? "Correct" : v === "not" ? "False" : v === "gone" ? "Removed" : "");
async function dosSay(keys, value) {
  await post(incUrl("/mark"), { keys, value });
  for (const k of keys) { const at = k.replace(/^page\//, ""); if (value) dos.d.marks[at] = value; else delete dos.d.marks[at]; }
  document.querySelectorAll("#incognito [data-key]").forEach((x) => { if (keys.includes(x.dataset.key)) x.dataset.mark = value; });
  document.querySelectorAll("#incognito .dos-say").forEach((x) => { if (keys.includes(x.dataset.for)) x.show(value); });
  await dosFresh();
}
async function dosFresh() {  // the numbers, charts and the dossier follow; the lists stay where they are
  const who = incPerson, d = await get(incUrl(""));
  if (who !== incPerson || tab !== "incognito") return;
  dos.d = d;
  document.querySelector("#incognito .inc-tiles")?.replaceWith(incTiles(d));
  const old = $("inc-charts"), charts = incCharts(d);
  if (old && charts) old.replaceWith(charts); else if (old) old.remove(); else if (charts) dos.box.after(charts);
  dosDraw();
  $("inc-letters")?.replaceWith(ltrPanel(d)); $("inc-delist")?.replaceWith(dlsPanel(d));  // a removed page closes its letter
  if (hh.d && hh.box?.isConnected) hhDraw();
  for (const k of INC_ORDER) { const s = document.querySelector(`#inc-${k} > summary .hint`); if (s) s.textContent = incPartNote(k, d); }
}
function dosButtons(key) {
  const box = el("span", undefined, "dos-say");
  box.dataset.for = key;
  const make = (value, sign, title) => {
    const b = btn(sign, async () => {
      const next = b.getAttribute("aria-pressed") === "true" ? "" : value;
      box.querySelectorAll("button").forEach((x) => { x.disabled = true; });
      try { await dosSay([key], next); }
      catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); }
      box.querySelectorAll("button").forEach((x) => { x.disabled = false; });
    }, "small " + { me: "yes", not: "no", gone: "gone" }[value]);
    b.title = title; b.setAttribute("aria-label", title);
    return b;
  };
  const yes = make("me", "✓ Correct", "This finding is correct"), no = make("not", "✕ False", "This is a false hit");
  const at = key.replace(/^page\//, ""), back = dos.d.back[at] && incBadge("bad", "Found again " + dosDay(dos.d.back[at]));
  const gone = /^(account|google|page)\//.test(key) && make("gone", "⊘ Removed", "It was correct and has been removed");  // what leaked cannot be taken back
  box.show = (v) => { for (const [b, w] of [[yes, "me"], [no, "not"], [gone, "gone"]]) if (b) b.setAttribute("aria-pressed", String(v === w)); };
  if (back) box.append(back);
  box.append(yes, no, ...(gone ? [gone] : []));
  box.show(dos.d.marks[at] || "");
  return box;
}
const dosDay = (t) => new Date(t * 1000).toLocaleDateString("en-GB");
function dosRow(row, key) {  // a finding's row: its buttons, and it fades when it is false or removed
  row.dataset.key = key; row.dataset.mark = dos.d.marks[key.replace(/^page\//, "")] || "";
  return row;
}
function dosAll(keys) {  // for a whole username or email at once
  const box = el("span", undefined, "inc-bar dos-all");
  const run = (value) => async (ev) => { const b = ev.currentTarget; b.disabled = true; try { await dosSay(keys, value); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } b.disabled = false; };
  box.append(incSmall(`All ${keys.length} correct`, run("me")), incSmall("All false", run("not")));
  return box;
}

// ---------- the panel
function dosPanel(d) {
  dos.d = d;
  if (dos.who !== incPerson) { dos.who = incPerson; dos.pick = ""; dos.at.clear(); }
  dos.box = el("section", undefined, "panel dos");
  dos.box.id = "inc-dossier";
  dosDraw();
  return dos.box;
}
function dosDraw() {
  const d = dos.d, box = dos.box, head = el("div", undefined, "inc-head"), title = el("div"), tabs = el("div", undefined, "inc-bar");
  title.append(el("h2", "Dossier"));
  const n = d.dossier.nodes.filter((x) => x.id !== "me" && !(x.kind in { name: 1, email: 1, user: 1, phone: 1, domain: 1, plate: 1 })), sure = d.report.findings.length;
  title.append(el("p", n.length || sure ? `${sure} correct, ${d.report.unmarked} not looked at, ${d.report.false} false${d.report.removed.length ? `, ${d.report.removed.length} removed` : ""}` : "Run a check first. What it finds is drawn here.", "hint"));
  for (const [k, name] of [["map", "Map"], ["platforms", "Platforms"], ["report", "Report"]]) {
    const b = btn(name, () => { dos.view = k; dosDraw(); }, "chip"); b.setAttribute("aria-pressed", String(dos.view === k)); tabs.append(b);
  }
  head.append(title, tabs);
  box.replaceChildren(head);
  dosNew(box, d.new);
  if (n.length || sure || d.report.tasks.length) { if (dos.view === "map") dosMap(box, d.dossier); else if (dos.view === "platforms") dosWhere(box, d.platforms); else dosReport(box, d.report); }
}

// ---------- usernames and emails that turned up at your accounts and are not in the settings: which are yours?
function dosNew(box, all) {
  if (!all.length) return;
  const open = all.filter((x) => !x.mark), did = all.filter((x) => x.mark), who = incPerson ? incFirst() : "you", part = el("div", undefined, "dos-new");
  const line = (x) => {
    const row = el("div", undefined, "item inc-row"), t = el("span", x.title), web = x.links.find(([k]) => /^account\/https?:/.test(k));
    t.append(el("small", `${x.kind === "address" ? "Email" : "Username"} · ${x.sub}${x.with.length ? " · together with " + x.with.join(", ") : ""}`));
    row.append(t, dosButtons(x.key)); if (web) row.append(incLink("Open", web[0].slice(8)));
    return dosRow(row, x.key);
  };
  if (open.length) {
    part.append(el("h3", `New details to look at (${open.length})`), el("p", `Tied to accounts of ${who === "you" ? "yours" : who}, but not in the settings. Mark one Correct if it is, or was, ${who === "you" ? "yours" : "theirs"}: then it is drawn on the map with its accounts.`, "hint inc-src"), ...open.slice(0, 6).map(line));
    if (open.length > 6) part.append(incSmall(`Show all ${open.length}`, (ev) => ev.currentTarget.replaceWith(...open.slice(6).map(line))));
  }
  if (did.length) {
    const x = el("details"); x.open = !!dos.did; x.ontoggle = () => { dos.did = x.open; };
    x.append(el("summary", `Details you looked at (${did.length})`), el("p", `To check a correct one for leaks and accounts too, add it to ${incPerson ? incFirst() + "'s details in Family" : "your details in Settings"}.`, "hint inc-src"), ...did.map(line)); part.append(x);
  }
  box.append(part);
}

// ---------- the map: things that are connected pull together, everything else pushes apart
function dosPlace(nodes, edges) {
  const ix = new Map(nodes.map((x, i) => [x.id, i])), near = nodes.map(() => []);
  for (const e of edges) { const a = ix.get(e.a), b = ix.get(e.b); near[a].push(b); near[b].push(a); }
  const ids = nodes.filter((x) => x.id !== "me" && near[ix.get(x.id)].includes(ix.get("me")));
  let turn = 0;
  const total = ids.reduce((s, x) => s + 2 + near[ix.get(x.id)].length, 0) || 1, angle = new Map();
  for (const x of ids) { const w = 2 + near[ix.get(x.id)].length; angle.set(x.id, ((turn + w / 2) / total) * 2 * Math.PI); turn += w; }
  nodes.forEach((x, i) => {
    const was = dos.at.get(x.id);
    if (was) { x.x = was.x; x.y = was.y; return; }
    if (x.id === "me") { x.x = 0; x.y = 0; return; }
    if (angle.has(x.id)) { x.x = 150 * Math.cos(angle.get(x.id)); x.y = 150 * Math.sin(angle.get(x.id)); return; }
    const up = near[i].map((j) => angle.get(nodes[j].id)).find((a) => a !== undefined) ?? i, spread = up + (((i * 7) % 11) - 5) * 0.09, r = 250 + ((i * 5) % 4) * 28;
    x.x = r * Math.cos(spread); x.y = r * Math.sin(spread);
  });
  const known = nodes.every((x) => dos.at.has(x.id));
  dosSettle(nodes, edges, ix, known ? 0 : 220);
  for (const x of nodes) dos.at.set(x.id, x);
  return ix;
}
function dosSettle(nodes, edges, ix, steps, held) {
  for (let s = 0; s < steps; s++) {
    const cool = 1 - s / steps, mx = nodes.map(() => 0), my = nodes.map(() => 0);
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const dx = nodes[i].x - nodes[j].x || 0.1, dy = nodes[i].y - nodes[j].y || 0.1, q = dx * dx + dy * dy;
      if (q > 90000) continue;
      const f = 2600 / Math.max(q, 60), l = Math.sqrt(q);
      mx[i] += dx / l * f; my[i] += dy / l * f; mx[j] -= dx / l * f; my[j] -= dy / l * f;
    }
    for (const e of edges) {
      const a = ix.get(e.a), b = ix.get(e.b), dx = nodes[b].x - nodes[a].x, dy = nodes[b].y - nodes[a].y, l = Math.hypot(dx, dy) || 1, f = (l - (e.a === "me" ? 140 : 85)) * (e.why ? 0.02 : 0.06);
      mx[a] += dx / l * f; my[a] += dy / l * f; mx[b] -= dx / l * f; my[b] -= dy / l * f;
    }
    nodes.forEach((x, i) => {
      if (x.id === "me" || x.id === held) return;
      const l = Math.hypot(mx[i], my[i]) || 1, m = Math.min(l, 14 * cool + 1);
      x.x += mx[i] / l * m - x.x * 0.002; x.y += my[i] / l * m - x.y * 0.002;
    });
  }
}
function dosMap(box, g) {
  const bar = el("div", undefined, "chips dos-chips"), count = {};
  for (const x of g.nodes) count[x.kind] = (count[x.kind] || 0) + 1;
  for (const [k, name] of Object.entries(DOS_KINDS)) {
    if (!count[k]) continue;
    const b = btn(`${name} ${count[k]}`, () => { if (dos.off.has(k)) dos.off.delete(k); else dos.off.add(k); dosDraw(); }, "chip k-" + k);
    b.setAttribute("aria-pressed", String(!dos.off.has(k))); b.title = dos.off.has(k) ? "Show" : "Hide"; bar.append(b);
  }
  const only = btn("Only correct", () => { dos.sure = !dos.sure; dosDraw(); }, "chip"); only.setAttribute("aria-pressed", String(dos.sure)); bar.append(only);
  let nodes = g.nodes.filter((x) => !dos.off.has(x.kind) && (!dos.sure || x.mark === "me")).map((x) => ({ ...x }));
  const has = new Set(nodes.map((x) => x.id)), edges = g.edges.filter((e) => has.has(e.a) && has.has(e.b));
  const ix = dosPlace(nodes, edges), names = new Map(nodes.map((x) => [x.id, x]));
  if (!names.has(dos.pick)) dos.pick = "";
  const near = new Map(nodes.map((x) => [x.id, []]));
  for (const e of edges) { near.get(e.a).push([e.b, e.why]); near.get(e.b).push([e.a, e.why]); }
  // the picture
  const xs = nodes.map((x) => x.x), ys = nodes.map((x) => x.y), pad = 60;
  const all = [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) - Math.min(...xs) + 2 * pad, Math.max(...ys) - Math.min(...ys) + 2 * pad];
  let view = [...all];
  const svg = incSvg("svg", { class: "dos-map", role: "group", "aria-label": "Map of connections" }), lines = incSvg("g", {}), dots = incSvg("g", {});
  const show = () => svg.setAttribute("viewBox", view.join(" "));
  show();
  if (nodes.length <= 45) svg.classList.add("names");
  const drawnE = edges.map((e) => { const l = incSvg("line", { class: e.why ? "why" : "" }); if (e.why) l.append(incSvg("title", {}, e.why)); lines.append(l); return l; });
  const drawn = nodes.map((x) => {
    const r = x.id === "me" ? 30 : x.kind in { name: 1, email: 1, user: 1, phone: 1, domain: 1, plate: 1 } ? 17 : 11;
    const c = incSvg("g", { class: `dos-n k-${x.kind}` + (x.mark === "me" ? "" : " open"), tabindex: 0, role: "button", "aria-label": `${x.id === "me" ? "Person" : DOS_KINDS[x.kind]}: ${x.title}` });
    c.append(incSvg("circle", { r }));
    const photo = x.id === "me" && dos.d.details.photo;
    if (photo) c.append(incSvg("clipPath", { id: "dos-face" }, incSvg("circle", { r: r - 2 })), incSvg("image", { href: photo, x: -r, y: -r, width: 2 * r, height: 2 * r, "clip-path": "url(#dos-face)", preserveAspectRatio: "xMidYMid slice" }));
    else c.append(incSvg("svg", { x: -r * 0.6, y: -r * 0.6, width: r * 1.2, height: r * 1.2, viewBox: "0 0 24 24" }, incSvg("path", { d: DOS_ICON[x.kind] })));
    c.append(incSvg("text", { y: r + 13 }, x.title.length > 26 ? x.title.slice(0, 25) + "…" : x.title));
    c.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(x.id); } });
    dots.append(c);
    return c;
  });
  const place = () => {
    edges.forEach((e, i) => { const a = names.get(e.a), b = names.get(e.b); for (const [k, v] of [["x1", a.x], ["y1", a.y], ["x2", b.x], ["y2", b.y]]) drawnE[i].setAttribute(k, v.toFixed(1)); });
    nodes.forEach((x, i) => drawn[i].setAttribute("transform", `translate(${x.x.toFixed(1)} ${x.y.toFixed(1)})`));
  };
  place();
  svg.append(lines, dots);
  const side = el("div", undefined, "dos-side");
  side.setAttribute("aria-live", "polite");
  const pick = (id) => {
    dos.pick = id;
    const lit = new Set([id, ...(near.get(id) || []).map(([k]) => k)]);
    svg.classList.toggle("picked", !!id);
    nodes.forEach((x, i) => { drawn[i].classList.toggle("lit", !!id && lit.has(x.id)); drawn[i].classList.toggle("sel", x.id === id); });
    edges.forEach((e, i) => drawnE[i].classList.toggle("lit", !!id && (e.a === id || e.b === id)));
    dosSide(side, names.get(id), near.get(id) || [], names, pick, g);
  };
  // drag a thing and its neighbours follow; drag the background to move; the buttons zoom
  const at = (ev) => { const m = svg.getScreenCTM().inverse(), p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m); return [p.x, p.y]; };
  let hold = null;
  svg.addEventListener("pointerdown", (ev) => {
    const i = drawn.findIndex((c) => c.contains(ev.target));
    hold = { i, from: at(ev), view: [...view], moved: false, sx: ev.clientX, sy: ev.clientY };
    svg.setPointerCapture(ev.pointerId);
  });
  svg.addEventListener("pointermove", (ev) => {
    if (!hold) return;
    if (!hold.moved && Math.hypot(ev.clientX - hold.sx, ev.clientY - hold.sy) < 5) return;
    hold.moved = true;
    const [x, y] = at(ev);
    if (hold.i < 0) { view[0] -= x - hold.from[0]; view[1] -= y - hold.from[1]; show(); return; }
    nodes[hold.i].x = x; nodes[hold.i].y = y;
    dosSettle(nodes, edges, ix, nodes.length > 120 ? 1 : 3, nodes[hold.i].id);
    place();
  });
  const drop = (ev) => { if (hold && !hold.moved && ev.type === "pointerup") pick(hold.i < 0 ? "" : nodes[hold.i].id); hold = null; };
  svg.addEventListener("pointerup", drop); svg.addEventListener("pointercancel", drop);
  const zoom = (k) => { const w = view[2] * k, h = view[3] * k; view = [view[0] + (view[2] - w) / 2, view[1] + (view[3] - h) / 2, w, h]; svg.classList.toggle("names", nodes.length <= 45 || view[2] < all[2] * 0.6); show(); };
  svg.addEventListener("wheel", (ev) => { if (!ev.ctrlKey) return; ev.preventDefault(); zoom(ev.deltaY > 0 ? 1.15 : 0.87); }, { passive: false });
  const tools = el("div", undefined, "dos-zoom");
  for (const [t, name, fn] of [["+", "Zoom in", () => zoom(0.75)], ["−", "Zoom out", () => zoom(1.33)], ["⤢", "Show everything", () => { view = [...all]; zoom(1); }]]) { const b = btn(t, fn, "small"); b.title = name; b.setAttribute("aria-label", name); tools.append(b); }
  const frame = el("div", undefined, "dos-frame"), grid = el("div", undefined, "dos-grid");
  frame.append(svg, tools); grid.append(frame, side);
  box.append(bar, grid);
  if (g.more) box.append(el("p", `${g.more} more findings are not drawn. Mark the false ones to make room.`, "hint inc-src"));
  pick(dos.pick);
}
function dosSide(side, x, near, names, pick, g) {
  side.textContent = "";
  if (!x) {
    side.append(el("b", "How to read it"), el("p", "Click a circle to see what it is and what it is connected to. Drag to move things.", "hint"));
    const key = el("div", undefined, "dos-key");
    key.append(el("span", "Correct", "full"), el("span", "Not looked at yet", "open"), el("span", "A connection between findings", "why"));
    side.append(key);
    const ties = g.edges.filter((e) => e.why && names.has(e.a) && names.has(e.b));
    if (ties.length) side.append(el("b", `${ties.length} ${ties.length === 1 ? "connection" : "connections"} between findings`));
    for (const e of ties.slice(0, 8)) side.append(btn(`${dosName(names.get(e.a))} – ${dosName(names.get(e.b))}: ${e.why}`, () => pick(e.a), "link"));
    return;
  }
  side.append(el("small", x.id === "me" ? "Person" : DOS_KINDS[x.kind], "hint"), el("b", x.title));
  const say = (t) => t && side.append(el("p", t, "hint"));
  say([x.host, incDate(x.date) || String(x.date || "").slice(0, 4)].filter(Boolean).join(" · ")); say(x.sub && x.sub.length > 260 ? x.sub.slice(0, 259) + "…" : x.sub);
  if (x.shows?.length) side.append(el("p", "Shows " + (incPerson ? incFirst() + "'s " : "your ") + x.shows.join(", "), "error"));
  if (x.kind in INC_FOUND) {
    const acts = el("div", undefined, "inc-bar"); acts.append(dosButtons(x.id)); if (x.kind === "leak") acts.append(...ltrLeak(x.title, x.host)); if (x.url) acts.append(incLink("Open", x.url)); side.append(acts);
  }
  if (!near.length) return;
  side.append(el("b", `Connected to ${near.length}`));
  const list = el("div", undefined, "dos-near");
  for (const [k, why] of near) list.append(btn(dosName(names.get(k)) + (why ? ": " + why : ""), () => pick(k), "link"));
  side.append(list);
}
const dosName = (x) => x.title + ({ leak: " (leak)", account: " (account)", google: " (Google)", stealer: " (infected computer)" }[x.kind] || "");
const INC_FOUND = { username: 1, address: 1, stealer: 1, google: 1, leak: 1, account: 1, page: 1 };  // the kinds that are findings, not your own details

// ---------- the platforms: where the accounts are, by type
function dosPlatforms(type) {  // from the statistics, with one type open
  if (type) { dos.types.add(type); dos.sure = false; }
  dos.view = "platforms"; dosDraw();
  dos.box.scrollIntoView({ behavior: "smooth", block: "start" });
}
function dosWhere(box, w) {
  const bar = el("div", undefined, "chips dos-chips"), only = btn("Only correct", () => { dos.sure = !dos.sure; dosDraw(); }, "chip");
  only.setAttribute("aria-pressed", String(dos.sure)); bar.append(only);
  const types = w.types.map((k) => ({ name: k.name, rows: k.platforms.map((x) => ({ name: x.name, finds: x.finds.filter((f) => !dos.sure || f.mark === "me") })).filter((x) => x.finds.length) })).filter((k) => k.rows.length);
  const n = types.reduce((s, k) => s + k.rows.length, 0), max = Math.max(1, ...types.map((k) => k.rows.length));
  if (w.count) box.append(bar);
  if (!n) { box.append(el("p", w.count ? "No account is marked correct yet." : "No accounts were found yet. Run the checks of usernames and emails, or read a mailbox under Forgotten accounts.")); return; }
  box.append(el("p", `Accounts on ${incNum(n)} ${n === 1 ? "platform" : "platforms"}. False and removed ones are left out.`, "hint inc-src"));
  for (const k of types) {
    const x = el("details", undefined, "dos-type"), s = el("summary"), track = el("span", undefined, "track"), fill = el("span", undefined, "fill"), names = k.rows.map((y) => y.name);
    fill.style.width = (k.rows.length / max) * 100 + "%"; track.append(fill);
    s.append(el("span", k.name, "name"), track, el("span", incNum(k.rows.length), "num"), el("small", names.slice(0, 8).join(", ") + (names.length > 8 ? ` and ${names.length - 8} more` : "")));
    x.append(s);
    let drawn = false;
    const draw = () => { if (drawn) return; drawn = true; for (const y of k.rows) for (const f of y.finds) x.append(dosFind(y, f)); };
    x.open = dos.types.has(k.name); if (x.open) draw();
    x.ontoggle = () => { if (x.open) { dos.types.add(k.name); draw(); } else dos.types.delete(k.name); };
    box.append(x);
  }
}
function dosFind(x, f) {
  const row = el("div", undefined, "item inc-row"), t = el("span", x.name);
  t.append(el("small", [f.with.length ? "found with " + f.with.join(", ") : "", f.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 80)].filter(Boolean).join(" · ")));
  row.append(t, dosButtons(f.key)); if (f.url) row.append(incLink("Open", f.url));
  return dosRow(row, f.key);
}

// ---------- the report: only what is marked correct
const DOS_LEVELS = { 1: "Do now", 2: "Do soon", 3: "Look through" };
function dosReport(box, r) {
  const bar = el("div", undefined, "inc-bar dos-tools"), msg = el("span", undefined, "hint");
  msg.setAttribute("role", "status");
  const pdf = async (print) => {
    msg.className = "hint"; msg.textContent = "Making it…";
    try {
      const u = URL.createObjectURL(await (await call(incUrl("/report"), { method: "POST", body: "{}", headers: { "Content-Type": "application/json" } })).blob());
      const a = el("a"); a.href = u;
      if (print) a.target = "_blank"; else a.download = `Digital footprint - ${r.name || "me"} - ${new Date().toLocaleDateString("en-CA")}.pdf`;
      a.click(); setTimeout(() => URL.revokeObjectURL(u), 120000);
      msg.textContent = print ? "It opened in a new tab. Print it from there." : "Saved to your downloads.";
    } catch (e) { msg.className = "error"; msg.textContent = e.message; }
  };
  bar.append(incSmall("Save as PDF (A4)", () => pdf(false), "main"), incSmall("Open to print", () => pdf(true)), msg);
  box.append(bar);
  if (r.unmarked) {
    const p = el("p", `Only findings marked correct are in the report. ${r.unmarked} are not looked at yet. `, "hint");
    p.append(btn("Look through them", () => incOpen(INC_ORDER.find((k) => dosLeft(k, dos.d)) || INC_ORDER[1]), "link")); box.append(p);
  }
  if (!r.findings.length && !r.tasks.length && !r.removed.length) { box.append(el("p", "Nothing is marked correct yet. Say Correct or False next to each finding, in Details or on the map.")); return; }
  const left = r.tasks.filter((a) => !a.done).length, m = el("progress");
  m.max = r.tasks.length || 1; m.value = r.tasks.length - left; m.setAttribute("aria-label", "Tasks done");
  box.append(el("p", left ? `${left} of ${r.tasks.length} things left to do` : "Everything is done.", "dos-left"), m);
  for (const lv of [1, 2, 3]) {
    const rows = r.tasks.filter((a) => a.level === lv && !a.done);
    if (!rows.length) continue;
    const h = el("h3", `${DOS_LEVELS[lv]} (${rows.length})`, "lv" + lv); box.append(h);
    const show = lv === 3 ? 5 : 12;
    rows.slice(0, show).forEach((a) => box.append(dosTask(a)));
    if (rows.length > show) box.append(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(show).map(dosTask))));
  }
  const did = r.tasks.filter((a) => a.done);
  if (did.length) { const x = el("details"); x.append(el("summary", `Done (${did.length})`), ...did.map(dosTask)); box.append(x); }
  if (r.exposed.length) {
    box.append(el("h3", "What others can find out"));
    const dl = el("dl", undefined, "dos-out");
    for (const [what, where] of r.exposed) dl.append(el("dt", what), el("dd", where.slice(0, 8).join(", ") + (where.length > 8 ? ` and ${where.length - 8} more` : "")));
    box.append(dl);
  }
  if (r.removed.length) {
    const x = el("details"); x.append(el("summary", `Removed (${r.removed.length})`));
    for (const y of r.removed) {
      const row = el("div", undefined, "item inc-row"), t = el("span", y.title);
      t.append(el("small", [dosName({ title: "", kind: y.kind }).trim().replace(/[()]/g, "") || "page", "marked " + dosDay(y.time), y.url].filter(Boolean).join(" · ")));
      row.append(t, incSmall("Undo", async (ev) => { ev.currentTarget.disabled = true; try { await dosSay([y.key], ""); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } }));
      if (y.url) row.append(incLink("Open", y.url));
      x.append(row);
    }
    box.append(x);
  }
}
function dosTask(a) {
  const x = el("details", undefined, "dos-task lv" + a.level), s = el("summary"), c = el("input"), ul = el("ul");
  c.type = "checkbox"; c.checked = !!a.done; c.setAttribute("aria-label", "Done: " + a.title);
  c.onclick = (ev) => ev.stopPropagation();
  c.onchange = async () => { c.disabled = true; try { await post(incUrl("/done"), { key: a.key, done: c.checked }); await dosFresh(); } catch (e) { c.checked = !c.checked; c.disabled = false; await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  s.append(c, el("span", incYou(a.title)));
  a.steps.forEach((t) => ul.append(el("li", t)));
  x.append(s, el("p", incYou(a.why), "hint"), ul);
  const acts = el("div", undefined, "inc-bar");
  if (a.url) acts.append(incLink("Open", a.url));
  const firm = /^(broker|ask)\//.test(a.key) && [...dos.d.brokers, ...dos.d.asks].find((b) => b.id === a.key.split("/")[1]);
  if (firm && !(firm.engine && !/complain$/.test(a.key))) acts.append(incSmall(a.key.endsWith("/complain") ? "Write the complaint" : a.key.endsWith("/late") ? "Write the reminder" : "Write the letter", () => ltrWrite(firm.status === "asked" ? firm.next || "remind" : "erase", firm)));
  if (a.key.startsWith("leak/")) acts.append(...ltrLeak(a.key.slice(5), dos.d.dossier.nodes.find((x) => x.id === a.key)?.host));
  if (/^(back\/)?page\//.test(a.key)) acts.append(incSmall("Removal letter", () => ltrWrite("erase", null, { found: a.url })), ...(dlsAsked(dos.d, a.url) ? [] : [incSmall("Remove from search", () => dlsWrite({ links: a.url }))]));
  if (/^(back\/)?account\//.test(a.key)) acts.append(incSmall("Deletion letter", () => ltrWrite("erase", null, { found: a.url })));
  if (a.key.startsWith("copy/")) acts.append(incSmall("Letter to the Archive", () => ltrWrite("erase", null, { copy: a.key.slice(5) })));
  if (acts.childNodes.length) x.append(acts);
  return x;
}
function dosLeft(k, d) {  // findings of one check that are not looked at
  const m = d.marks, items = d.results[k]?.items || [], n = (rows) => rows.filter((x) => !m[x]).length;
  if (k === "passwords") return n(items.filter((x) => x.count > 0).map((x) => "password/" + x.where));
  if (k === "breaches") return n([...new Set(items.flatMap((x) => x.breaches.map((b) => "leak/" + b.name)))]);
  if (k === "stealers") return n(items.flatMap((x) => x.computers.map((c) => incComputer(x.email, c))));
  if (k === "copies") return 0;
  if (k === "google") return n(items.filter((x) => x.found).map((x) => "google/" + x.email));
  if (k === "accounts") return n(items.flatMap((x) => x.accounts.filter((a) => a.found === true).map((a) => "account/" + a.url)));
  if (k === "usernames") return n([...new Set(items.flatMap((x) => x.sites.filter((s) => s.found === true).map((s) => "account/" + s.url)))]);
  return n([...new Set(items.flatMap((x) => x.results.filter((y) => y.on === "yes" && !y.gone).map((y) => y.url)))]);
}

// ---------- more details about the person, in Incognito's settings
function dosDetailsTab(d) {
  const p = el("div"), msg = el("p"), v = d.details, lines = (t) => t.split("\n").map((x) => x.trim()).filter(Boolean);
  msg.setAttribute("role", "status");
  p.append(el("p", `More about ${incPerson ? d.targets.name : "you"}, only for Incognito. Leave out what you do not want to keep here. They are saved on this computer, but not encrypted like the password vault.`, "hint"));
  const f = fields(p, [["born", "Date of birth", { type: "date", note: "Looked for on the pages found. Never sent to a search engine." }],
    ["birthplace", "Place of birth", { max: 60, note: "Counts as a word about the person, so it is sent to the search engines with the name." }],
    ["nationality", "Nationality", { max: 60, note: "Only for the report." }],
    ["national_id", "National ID number", { max: 30, note: "Looked for on the pages found. Never sent to a search engine." }],
    ["domains", "Domains", { rows: 3, max: 2000, hint: "One per line, such as example.ee", note: "Searched for on other websites." }],
    ["macs", "MAC addresses of devices", { rows: 3, max: 2000, hint: "One per line, such as 0A:1B:2C:3D:4E:5F", note: "Looked for on the pages found. Never sent to a search engine." }],
    ["plates", "Car number plates", { rows: 2, max: 200, hint: "One per line, such as 123 ABC", note: "Searched for on the web, so the search engines see them." }]],
  { ...v, domains: v.domains.join("\n"), macs: v.macs.join("\n"), plates: v.plates.join("\n") });
  const car = el("p", "What anyone can see about a car by its number: ", "hint"); car.append(incLink("Official vehicle check", "https://eteenindus.mnt.ee/public/soidukTaustakontroll.jsf")); p.append(car);
  let photo = v.photo;
  const row = el("div", undefined, "dos-photo"), file = el("input"), face = el("img");
  file.type = "file"; file.accept = "image/jpeg,image/png,image/webp"; file.setAttribute("aria-label", "Personal photo"); face.alt = "Photo";
  const drop = incSmall("Remove photo", () => { photo = ""; file.value = ""; see(); });
  const see = () => { face.hidden = drop.hidden = !photo; if (photo) face.src = photo; };
  file.onchange = async () => {  // made small here: a square of 320 dots
    if (!file.files[0]) return;
    try {
      const b = await createImageBitmap(file.files[0]), s = Math.min(b.width, b.height), c = el("canvas");
      c.width = c.height = 320;
      const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, 320, 320);
      x.drawImage(b, (b.width - s) / 2, (b.height - s) / 3, s, s, 0, 0, 320, 320);
      photo = c.toDataURL("image/jpeg", 0.88); see();
    } catch { msg.className = "error"; msg.textContent = "That picture could not be read. Choose a JPG, PNG or WebP photo."; }
  };
  row.append(face, file, drop); see();
  p.append(el("h3", "Personal photo"), el("p", "For the dossier and the report. It is not sent anywhere.", "hint"), row);
  const bar = el("div", undefined, "inc-bar");
  bar.append(incSmall("Save details", async () => {
    const w = f();
    try {
      await post(incUrl("/details"), { ...w, domains: lines(w.domains), macs: lines(w.macs), plates: lines(w.plates), photo });
      msg.className = ""; msg.textContent = "Saved. The next check uses them."; await dosFresh();
    } catch (e) { msg.className = "error"; msg.textContent = e.message; }
  }, "main"));
  p.append(bar, msg);
  return p;
}
