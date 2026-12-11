"use strict";
// ---------- Home: your Home Assistant automations and scripts. Uses space.js's helpers.
// The AI only points at one item from the list; running it is always your click.
const hm = { data: null, open: "", found: null, ask: "", filter: "", editing: false };

async function showHome(note = "", bad = false) {
  hm.data = await get("/api/home");
  const d = hm.data, box = $("home"), p = el("div", undefined, "panel");
  const msg = el("p", note, bad ? "error" : "");
  msg.setAttribute("role", "status"); msg.id = "hm-msg";
  p.append(el("h2", "Home"), msg);
  box.textContent = ""; box.append(p);
  if (!d.connected || hm.editing) { hmConnect(p); return; }
  hmHead(p); hmAsk(p); hmList(p); hmLog(p);
}
const hmSay = (t, bad) => { const m = $("hm-msg"); if (m) { m.textContent = t; m.className = bad ? "error" : ""; } };
// runs a step; shows its trouble on this page
const hmDo = (fn) => async (...a) => { try { await fn(...a); } catch (e) { hmSay(e.message, true); } };
const hmItem = (id) => hm.data.items.find((x) => x.entity_id === id);

// ---------- connecting
function hmConnect(p) {
  const d = hm.data, f = el("form", undefined, "hm-connect"), url = el("input"), key = el("input"), own = el("input"), lab = el("label", undefined, "check");
  p.append(el("p", "Connect My Space to Home Assistant on your home network. Then import your automations and scripts, " +
    "and run them from here or by asking in plain words.", "hint"));
  url.id = "hm-url"; url.placeholder = "192.168.1.50:8123"; url.value = d.url || ""; url.required = true; url.autocomplete = "off";
  key.id = "hm-key"; key.type = "password"; key.autocomplete = "off";
  key.placeholder = d.connected ? "Leave empty to keep the saved token" : "Paste the token";
  own.type = "checkbox"; own.checked = d.insecure;
  lab.append(own, " My Home Assistant uses its own certificate (https with a certificate it made itself)");
  const l1 = el("label", "Home Assistant's address (numbers, as in Settings → System → Network)"); l1.htmlFor = "hm-url";
  const l2 = el("label", "Long-lived access token (in Home Assistant: your profile → Security → Long-lived access tokens → Create token)"); l2.htmlFor = "hm-key";
  const go = el("button", "Connect and import", "main"); go.type = "submit";
  const row = el("div", undefined, "row"); row.append(go);
  if (d.connected) row.append(btn("Cancel", () => { hm.editing = false; showHome(); }));
  f.append(l1, url, l2, key, lab, row);
  f.onsubmit = hmDo(async (ev) => {
    ev.preventDefault();
    hmSay("Connecting… importing can take a minute.");
    go.disabled = true;
    try {
      const r = await post("/api/home/connect", { url: url.value, token: key.value, insecure: own.checked });
      hm.editing = false;
      await showHome(hmImported(r));
    } finally { go.disabled = false; }
  });
  p.append(f);
  const help = el("div", undefined, "hm-help");
  help.append(el("p", "My Space is closed off from every network, so it cannot reach Home Assistant until you allow its address once. " +
    "On this computer, open a terminal and run (with your own address):", "hint"),
  el("code", "sudo local-ai-home " + (d.url ? d.url.replace(/^https?:\/\/\[?/, "").replace(/\]?:\d+$/, "") : "192.168.1.50")),
  el("p", "Nothing else is allowed. To close it again: sudo local-ai-home off. My Space restarts, so log in again afterwards. " +
    "If Home Assistant runs on this same computer, use 127.0.0.1:8123 and skip this.", "hint"),
  el("p", "The token works like a key to your home. It stays in My Space and is never shown here or to the AI. " +
    "Reading what each automation does needs an administrator's token.", "hint"));
  p.append(help);
}

function hmImported(r) {
  const n = r.items.length;
  let t = `Imported ${n} automation${n === 1 ? "" : "s"} and script${n === 1 ? "" : "s"}.`;
  if (r.unread) t += ` For ${r.unread} the details could not be read (made in YAML files, or not an administrator's token); they are hidden from the AI.`;
  return t;
}

function hmHead(p) {
  const d = hm.data, head = el("div", undefined, "hm-head");
  const name = d.ha.name ? `${d.ha.name} (Home Assistant ${d.ha.version})` : "Home Assistant";
  head.append(el("p", `Connected to ${name} at ${d.url}. ` + (d.synced ? `Imported ${when(d.synced)}.` : "")));
  const row = el("div", undefined, "row");
  const sync = btn("Sync now", hmDo(async () => {
    sync.disabled = true; hmSay("Importing…");
    try { await showHome(hmImported(await post("/api/home/sync", {}))); } finally { sync.disabled = false; }
  }));
  row.append(sync, btn("Change connection", () => { hm.editing = true; showHome(); }),
    btn("Disconnect", hmDo(async () => {
      if (!(await question({ title: "Disconnect from Home Assistant?", text: "The address, the token and the imported list are removed from My Space. The log stays.", ok: "Disconnect", danger: true }))) return;
      await post("/api/home/forget", {}); hm.found = null; await showHome("Disconnected.");
    })));
  head.append(row);
  p.append(head);
}

// ---------- asking in plain words
function hmAsk(p) {
  const f = el("form", undefined, "hm-ask"), q = el("input"), go = el("button", "Find it", "main");
  q.id = "hm-q"; q.placeholder = "For example: turn on the evening lights"; q.value = hm.ask; q.maxLength = 500;
  q.setAttribute("aria-label", "What should happen?");
  go.type = "submit";
  const row = el("div", undefined, "row"); row.append(q, go);
  f.append(el("h3", "Ask"), el("p", "The AI on this computer finds the automation or script that fits. It never runs anything itself: you click Run.", "hint"), row);
  f.onsubmit = hmDo(async (ev) => {
    ev.preventDefault();
    hm.ask = q.value.trim();
    if (!hm.ask) return;
    go.disabled = true; hmSay("Looking…");
    try { hm.found = await post("/api/home/pick", { text: hm.ask }); } finally { go.disabled = false; }
    await showHome();
  });
  p.append(f);
  const r = hm.found;
  if (!r) return;
  const card = el("div", undefined, "hm-found");
  const x = r.pick && hmItem(r.pick);
  if (!x) card.append(el("p", r.why));
  else {
    card.append(el("strong", x.name), el("p", r.why, "hint"));
    if (!r.sure) card.append(el("p", "The AI is not sure this is the right one. Check before running it.", "error"));
    if (x.does.length) card.append(el("p", "Does: " + x.does.slice(0, 4).join("; ") + (x.does.length > 4 ? " …" : ""), "hint"));
    const row = el("div", undefined, "row");
    row.append(btn("Run", () => hmRun(x, "ai"), "main"), btn("Not this one", () => { hm.found = null; showHome(); }));
    card.append(row);
  }
  p.append(card);
}

async function hmRun(x, by = "button") {
  try {
    const text = [x.does.length ? "It does: " + x.does.slice(0, 5).join("; ") + (x.does.length > 5 ? " …" : ".") : "",
      x.kind !== "automation" ? "" : x.conditions ? "Its conditions are checked first, so it may do nothing." : "Its conditions are skipped.",
      x.risky ? (x.read ? "Careful: it can unlock, open, disarm or change heating." : "Careful: its steps could not be read.") : ""];
    if (!(await question({ title: `Run ${x.name}?`, text: text.filter(Boolean).join(" "),
      ok: "Run", danger: x.risky }))) return;
    hmSay("Running…");
    await post("/api/home/run", { entity_id: x.entity_id, by });
    hm.found = null;
    await showHome(`Sent to Home Assistant: ${x.name}.`);
  } catch (e) { hmSay(e.message, true); }
}

// ---------- the list
function hmList(p) {
  const d = hm.data, find = el("input");
  find.placeholder = "Search names"; find.setAttribute("aria-label", "Search names"); find.value = hm.filter;
  const wrap = el("div");
  find.oninput = () => { hm.filter = find.value; draw(); };
  p.append(el("h3", "Automations and scripts"), find, wrap);
  if (!d.items.length) { wrap.append(el("p", "Nothing imported. Click Sync now.", "hint")); return; }
  function draw() {
    wrap.textContent = "";
    const q = hm.filter.trim().toLowerCase();
    for (const [kind, title] of [["automation", "Automations"], ["script", "Scripts"]]) {
      const rows = d.items.filter((x) => x.kind === kind && (!q || x.name.toLowerCase().includes(q) || x.entity_id.includes(q)));
      if (!rows.length) continue;
      const ul = el("ul", undefined, "hm-items");
      for (const x of rows) ul.append(hmRow(x));
      wrap.append(el("h4", `${title} (${rows.length})`), ul);
    }
  }
  draw();
}

function hmRow(x) {
  const off = x.kind === "automation" && x.state === "off";
  const li = el("li", undefined, off ? "off" : ""), top = el("div", undefined, "hm-top"), name = el("div", undefined, "hm-name");
  name.append(el("strong", x.name), el("small", [x.kind === "automation" ? (x.state === "off" ? "Switched off" : "On") : "",
    x.last ? "last ran " + new Date(x.last).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never ran",
    x.hidden ? "hidden from the AI" : ""].filter(Boolean).join(" · ")));
  const row = el("div", undefined, "row");
  const run = btn("Run", () => hmRun(x), "main"); run.disabled = off; if (off) run.title = "Switch it on first";
  row.append(run);
  if (x.kind === "automation")
    row.append(btn(x.state === "off" ? "Switch on" : "Switch off", hmDo(async () => {
      await post("/api/home/switch", { entity_id: x.entity_id, on: x.state === "off" });
      await showHome(`${x.name} is switched ${x.state === "off" ? "on" : "off"}.`);
    })));
  const more = btn(hm.open === x.entity_id ? "Hide details" : "Details", () => { hm.open = hm.open === x.entity_id ? "" : x.entity_id; showHome(); });
  more.setAttribute("aria-expanded", hm.open === x.entity_id);
  row.append(more);
  top.append(name, row);
  li.append(top);
  if (x.risky) li.append(el("p", x.read ? "Can unlock, open, disarm or change heating." : "Its steps could not be read (made in a YAML file, or not an administrator's token).", "hm-risky"));
  if (hm.open !== x.entity_id) return li;
  const det = el("div", undefined, "hm-detail");
  if (x.about) det.append(el("p", x.about));
  for (const [t, list] of [["When", x.when], ["Only if", x.only_if], ["Does", x.does]]) {
    if (!list.length) continue;
    const ul = el("ul");
    for (const s of list) ul.append(el("li", s));
    det.append(el("h5", t), ul);
  }
  det.append(el("p", x.entity_id, "hint"));
  const hid = el("input"), l1 = el("label", undefined, "check");
  hid.type = "checkbox"; hid.checked = x.hidden;
  hid.onchange = hmDo(async () => { await post("/api/home/rule", { entity_id: x.entity_id, hidden: hid.checked }); await showHome(); });
  l1.append(hid, " Hidden from the AI (it can still be run with the button)");
  det.append(l1);
  if (x.kind === "automation") {
    const cond = el("input"), l2 = el("label", undefined, "check");
    cond.type = "checkbox"; cond.checked = x.conditions;
    cond.onchange = hmDo(async () => { await post("/api/home/rule", { entity_id: x.entity_id, conditions: cond.checked }); await showHome(); });
    l2.append(cond, " When run from here, check its conditions first (\"Only if\"). Home Assistant itself skips them unless this is ticked.");
    det.append(l2);
  }
  li.append(det);
  return li;
}

function hmLog(p) {
  const log = hm.data.log;
  if (!log.length) return;
  const ul = el("ul", undefined, "hm-log");
  for (const e of log.slice(0, 15))
    ul.append(el("li", `${when(e.time)} · ${e.name} · ${e.what}${e.by === "ai" ? " (found by the AI)" : ""}${e.ok ? "" : " · failed: " + e.error}`, e.ok ? "" : "error"));
  p.append(el("h3", "Recent"), ul);
}
