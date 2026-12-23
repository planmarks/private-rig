"use strict";
// Incognito for the home: what is on the home network, and known flaws of smart home devices. It is shared by the family and
// shown with your own results. Loaded after dossier.js, whose tasks it shows. Names start with hh.
const hh = { box: null, d: null, view: "net", timer: 0, all: false, open: new Set(), note: "", wait: false };
const hhUrl = "/api/incognito/home";
const hhMany = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;

function hhPanel() {
  hh.box = el("section", undefined, "panel hh"); hh.box.id = "inc-home";
  hh.box.append(el("h2", "Home network and devices"), el("p", "Loading…", "hint"));
  hhLoad();
  return hh.box;
}
async function hhLoad() {
  clearTimeout(hh.timer);
  const box = hh.box;
  let d;
  try { d = await get(hhUrl); } catch (e) { if (hh.box === box) box.replaceChildren(el("h2", "Home network and devices"), el("p", e.message, "error")); return; }
  if (hh.box !== box || !box.isConnected) return;  // the page was drawn again meanwhile
  const was = hh.d?.progress.running || hh.wait;  // a quick check may end before it was ever seen running
  hh.d = d;
  if (d.progress.running) hh.timer = setTimeout(hhLoad, 1500);
  else if (was) { hh.wait = false; hh.note = d.progress.error || hhSaid(d); await dosFresh(); }
  hhDraw();
}
function hhSaid(d) {  // what the check that just ended found, in a line
  const o = d.outside;
  if (d.progress.what === "outside" && o) {
    if (o.flaws.length || o.ports.length) return `Finished. Shodan has seen ${o.ports.length ? "port " + o.ports.join(", ") : "nothing"} open at your address ${o.ip}${o.flaws.length ? `, with ${hhMany(o.flaws.length, "known flaw")}` : ""}.`;
    return `Finished. Shodan lists nothing open at your address ${o.ip}.`;
  }
  if (d.progress.what === "wigle") {
    const n = d.wifi.filter((m) => d.wigle[m]?.found).length;
    return n ? `Finished. ${n === 1 ? "Your Wi-Fi is" : n + " of your Wi-Fi addresses are"} on WiGLE's public map. See below.` : "Finished. Your Wi-Fi is not on WiGLE's public map.";
  }
  return "Finished.";
}
async function hhDo(path, body, after = "") {  // sends a change, then shows how it is now
  hh.note = after;
  try { await post(hhUrl + path, body); if (path === "/run") hh.wait = true; else await dosFresh(); } catch (e) { hh.note = e.message; hhDraw(); return; }
  await hhLoad();
}
function hhDraw() {
  const d = hh.d, box = hh.box, head = el("div", undefined, "inc-head"), title = el("div"), tabs = el("div", undefined, "inc-bar"), run = d.progress.running;
  const near = d.scan?.devices || [], strange = near.filter((x) => !x.known && !x.router).length;
  title.append(el("h2", "Home network and devices"), el("p", d.scan ? `${hhMany(near.length, "device")} on the network${strange ? `, ${strange} not confirmed` : ""}. Checked ${incWhen(d.scan.time)}.` : "See what is on your network, which doors are open, and known flaws of your devices.", "hint"));
  for (const [k, name] of [["net", "Network"], ["dev", "Smart home" + (d.devices.length ? ` (${d.devices.length})` : "")]]) {
    const b = btn(name, () => { hh.view = k; hhDraw(); }, "chip"); b.setAttribute("aria-pressed", String(hh.view === k)); tabs.append(b);
  }
  head.append(title, tabs);
  const state = el("p", run ? d.progress.step + "…" : hh.note, run || !hh.note ? "hint" : hh.note.startsWith("Finished.") ? "hh-said" : "error");
  state.setAttribute("role", "status"); state.hidden = !state.textContent;
  box.replaceChildren(head, hh.view === "net" ? hhNetBar(d, run) : hhDevBar(d, run), state);
  if (hh.view === "net") hhNet(box, d); else hhDevices(box, d);
}
function hhTasks(box, test) {  // the same tasks as in the report
  const rows = dos.d.report.tasks.filter((a) => a.key.startsWith("home/") && test(a.key) && !a.done);
  if (!rows.length) return 0;
  box.append(el("h3", `What to do (${rows.length})`), ...rows.slice(0, 6).map(dosTask));
  if (rows.length > 6) box.append(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(6).map(dosTask))));
  return rows.length;
}

// ---------- the network
function hhNetBar(d, run) {
  const bar = el("div", undefined, "inc-bar dos-tools"), a = incSmall(d.scan ? "Check again" : "Check my home network", hhScan, "main"), b = incSmall("Look from the internet", hhOutside), w = incSmall("Find my Wi-Fi on the public map", hhWigle);
  a.disabled = b.disabled = w.disabled = run;
  bar.append(a, b, w, hhAuto(d));
  return bar;
}
function hhAuto(d) {
  const l = el("label", undefined, "check"), i = el("input"); i.type = "checkbox"; i.checked = d.auto;
  i.onchange = () => hhDo("/auto", { auto: i.checked });
  l.append(i, " Check every week and tell me");
  return l;
}
async function hhScan() {
  hh.note = "";
  let w;
  try { w = await get(hhUrl + "/where"); } catch (e) { hh.note = e.message; hhDraw(); return; }
  if (!w.home) {
    const yes = await question({ title: "Is this your home network?", ok: "Yes, check it",
      text: `${w.wifi.name ? `Wi-Fi “${w.wifi.name}”` : "Connected by cable"}, router ${w.gateway}. Check only a network that is yours. Devices are asked what they are and which doors are open. No password is tried, and nothing leaves your home.` });
    if (!yes) return;
  }
  await hhDo("/run", { what: "scan", mac: w.mac, mine: true });
}
async function hhOutside() {
  const yes = await question({ title: "Look from the internet?", ok: "Look",
    text: "This asks ipify.org for your internet address, and then asks Shodan what it already knows about that address. They see your address and nothing else." });
  if (yes) await hhDo("/run", { what: "outside" });
}
async function hhWigle() {
  const d = hh.d;
  if (d.wigle_key && d.wifi.length) {
    const what = await question({ title: "Look on WiGLE's map?", ok: "Go on", label: "What to do", value: "look", options: [{ value: "look", label: `Look up ${hhMany(d.wifi.length, "Wi-Fi address", "Wi-Fi addresses")}` }, { value: "set", label: "Change the BSSID or the key" }] });
    if (!what) return;
    if (what === "look") return hhDo("/run", { what: "wigle" });
  }
  const saved = await openForm("Your Wi-Fi on the public map", "Save and look", (box, dirty) => {
    box.append(el("p", "WiGLE is a public map of Wi-Fi networks, recorded by volunteers who pass by. It needs a free account of your own. Only the BSSID and your key are sent to it. New accounts can look up only a few a day.", "hint"));
    const read = fields(box, [["bssids", "BSSID of your Wi-Fi", { rows: 3, max: 300, hint: "12:34:56:78:9a:bc", note: "One per line. A router has one for each band (2.4 and 5 GHz). The network check finds the one this computer uses; the others are in the router's settings." }],
      ["key", "WiGLE key", { type: "password", max: 300, hint: d.wigle_key ? "Saved. Leave empty to keep it" : "", note: "From your WiGLE account page, the text called “Encoded for use”." }]], { bssids: (d.wifi.length ? d.wifi : [d.wifi_now].filter(Boolean)).join("\n") }, dirty);
    const p = el("p"); p.append(incLink("Open your WiGLE account page", "https://wigle.net/account")); box.append(p);
    return read;
  }, async (read) => { const v = read(); await post(hhUrl + "/wifi", { bssids: v.bssids.split("\n").filter((x) => x.trim()), key: v.key || null }); return true; });
  if (saved) await hhDo("/run", { what: "wigle" });
}
function hhWifiRow(m, x) {
  const row = hhLine(x.found ? "bad" : "good", x.found ? `${x.name || "Your Wi-Fi"} is on WiGLE's public map` : "Your Wi-Fi is not on WiGLE's public map",
    [x.found && `Last recorded ${incDate(x.last)}, first ${incDate(x.first)}`, x.found && x.place, m.toUpperCase(), "looked up " + incWhen(x.time)].filter(Boolean).join(" · "));
  if (x.found) row.append(incSmall("Ask WiGLE to delete it", () => { location.href = `mailto:WiGLE-admin@WiGLE.net?subject=${encodeURIComponent("Please remove my access point")}&body=${encodeURIComponent(`Hello,\r\n\r\nPlease remove my own Wi-Fi access point from your database.\r\n\r\nBSSID (MAC): ${m.toUpperCase()}\r\n\r\nThank you`)}`; }));
  return row;
}
function hhLine(kind, text, small) {
  const x = el("div", undefined, "item inc-row"), t = el("span", text);
  if (small) t.append(el("small", small));
  x.append(t); if (kind) x.append(incBadge(kind, kind === "good" ? "Good" : "Look at this"));
  return x;
}
function hhNet(box, d) {
  hhTasks(box, (k) => !k.startsWith("home/flaw/"));
  const s = d.scan, o = d.outside;
  const maps = d.wifi.filter((m) => d.wigle[m]);
  if (s || o || maps.length) box.append(el("h3", "Overview"));
  if (s) {
    const w = s.wifi, open = s.forwards.length;
    if (w.name) box.append(hhLine(/WPA[23]|OWE|802\.1X/.test(w.security) && !/WPA1/.test(w.security) ? "good" : "bad", `Wi-Fi ${w.name}`, w.security ? "Protection: " + w.security : "No password"));
    else box.append(hhLine("", "Wi-Fi protection was not checked", "The computer is on a cable, or Ubuntu did not say."));
    box.append(s.upnp ? hhLine("bad", "The router opens doors when programs ask (UPnP)", open ? `${hhMany(open, "door")} open now` : "None open now") : hhLine("good", "The router did not offer to open doors (UPnP)", "Doors you opened yourself in the router are not seen from here."));
  }
  if (o) box.append(hhLine(o.ports.length || o.flaws.length ? "bad" : "good", o.ports.length ? `Seen from the internet: port ${o.ports.join(", ")}` : "Shodan lists nothing open at your internet address",
    `${o.ip}, ${incWhen(o.time)}${o.flaws.length ? ". Flaws: " + o.flaws.slice(0, 5).join(", ") : ""}`));
  for (const m of maps) box.append(hhWifiRow(m, d.wigle[m]));
  if (!s) return;
  box.append(el("h3", `Devices on the network (${s.devices.length})`));
  const rows = s.devices.map(hhNetRow), first = hh.all ? rows.length : 12;
  box.append(...rows.slice(0, first));
  if (rows.length > first) box.append(incSmall(`Show all ${rows.length}`, (ev) => { hh.all = true; ev.currentTarget.replaceWith(...rows.slice(first)); }));
  box.append(el("p", "Devices that sleep may be missing. A guest Wi-Fi is usually hidden from here, which is good.", "hint"));
}
function hhNetRow(x) {
  const row = el("div", undefined, "item inc-row"), t = el("span", x.label), acts = el("div", undefined, "acts");
  const what = [...new Set([x.maker || x.card, x.model].filter(Boolean))].join(" ");
  t.append(el("small", [x.kind, what !== x.label && what, x.title && !x.label.includes(x.title) && `“${x.title}”`, x.ip, x.mac].filter(Boolean).join(" · ")));
  if (x.doors.length) {
    const p = el("small", "Open: ");
    x.doors.forEach((o, i) => p.append(i ? ", " : "", el("span", `${o.name} (${o.port})`, o.level ? "hh-bad" : "")));
    t.append(p);
  }
  if (!x.known && !x.router) {
    acts.append(incSmall("I know it", async () => {
      const name = await question({ title: "Your name for it", label: "Name", value: x.label === "Unknown device" ? "" : x.label, ok: "Save" });
      if (name) await hhDo("/known", { mac: x.mac, name });
    }, "main"));
    row.classList.add("hh-new");
  }
  const mine = hh.d.devices.find((o) => o.id === x.device);
  if (!x.self) acts.append(mine ? incSmall("Details", () => hhEdit(mine)) : incSmall("Add to smart home", () => hhEdit(null, { name: x.label === "Unknown device" ? "" : x.label, maker: x.maker || x.card, model: x.model, kind: x.kind || "Other", mac: x.mac })));
  row.append(t, acts);
  return row;
}

// ---------- smart home devices
function hhDevBar(d, run) {
  const bar = el("div", undefined, "inc-bar dos-tools"), a = incSmall("Check all for known flaws", () => hhDo("/run", { what: "flaws" }), "main");
  a.disabled = run || !d.devices.some((x) => x.model);
  bar.append(a, incSmall("Add a device", () => hhEdit()), hhAuto(d));
  return bar;
}
function hhDevices(box, d) {
  if (!d.devices.length) { box.append(el("p", "Add your cameras, lamps, speakers, locks and other smart devices, or pick them from the Network tab. The maker and model are looked up in two public lists: known flaws (NVD), and flaws used in real attacks (CISA).")); return; }
  hhTasks(box, (k) => k.startsWith("home/flaw/"));
  box.append(el("h3", "Your devices"));
  const rank = (x) => { const f = d.flaws[x.id]; return !f ? 1 : f.items.some((i) => i.attacked) ? 4 : f.items.length ? 3 : 0; };
  for (const x of [...d.devices].sort((a, b) => rank(b) - rank(a) || a.name.localeCompare(b.name))) box.append(hhDevice(x, d.flaws[x.id], d.progress.running));
  box.append(el("p", "“None listed” is good news but no proof: small makers' flaws are often not in the lists, and a flaw nobody has reported cannot be found by anyone.", "hint"));
}
function hhDevice(x, f, run) {
  const box = el("details", undefined, "hh-dev"), top = el("summary"), t = el("span", x.name), hot = f ? f.items.filter((i) => i.attacked).length : 0;
  t.append(el("small", [x.kind, `${x.maker} ${x.model}`.trim() !== x.name && `${x.maker} ${x.model}`.trim(), x.firmware && "version " + x.firmware].filter(Boolean).join(" · ")));
  top.append(t, !x.model ? el("span", "Model missing", "hint") : !f ? el("span", "Not checked yet", "hint") : hot ? incBadge("bad", hhMany(hot, "flaw") + " used in attacks") : f.items.length ? incBadge("bad", hhMany(f.items.length, "known flaw")) : incBadge("good", "None listed"));
  box.append(top); box.open = hh.open.has(x.id);
  box.ontoggle = () => { hh.open[box.open ? "add" : "delete"](x.id); };
  const acts = el("div", undefined, "inc-bar"), check = incSmall("Check now", () => hhDo("/run", { what: "flaws", ids: [x.id] }));
  check.disabled = run || !x.model;
  acts.append(check, incSmall("Change", () => hhEdit(x)), incSmall("Remove", async () => {
    if (await question({ title: `Remove ${x.name}?`, text: "It leaves this list, with what was found about it.", ok: "Remove", danger: true })) await hhDo("/device/remove", { id: x.id });
  }));
  box.append(acts);
  const more = [x.mac && "MAC " + x.mac, x.bt_name && "Bluetooth name " + x.bt_name, x.bt_id && "Bluetooth identifier " + x.bt_id, x.note].filter(Boolean);
  if (more.length) box.append(el("p", more.join(" · "), "hint"));
  if (!f) return box;
  const note = [`Checked ${incWhen(f.time)}.`];
  if (f.broad) note.push("The maker's name gave nothing, so only the model was searched: check that the flaws are about your device.");
  if (!f.items.length) note.push("Try a shorter model name if yours has extra letters.");
  if (!f.attack_list) note.push("CISA's list of attacks could not be read this time.");
  box.append(el("p", note.join(" "), "hint"));
  const list = [...f.items].sort((a, b) => !!b.attacked - !!a.attacked || b.published.localeCompare(a.published)).map((i) => {
    const r = el("div", undefined, "item inc-row"), s = el("span", i.id + (f.new.includes(i.id) ? " (new)" : ""));
    s.append(el("small", [i.score != null && `Danger ${i.score} of 10`, incDate(i.published), i.attacked && "used in attacks", ...i.fixed].filter(Boolean).join(" · "), i.attacked ? "hh-bad" : ""), el("small", i.text));
    r.append(s, incLink("Open", i.url)); return r;
  });
  box.append(...list.slice(0, 5));
  if (list.length > 5) box.append(incSmall(`Show all ${list.length}`, (ev) => ev.currentTarget.replaceWith(...list.slice(5))));
  if (f.maker.length) {
    const m = el("details"); m.append(el("summary", `Attacked flaws in other ${x.maker} products (${f.maker.length})`));
    for (const i of f.maker) m.append(el("p", `${incDate(i.added)}: ${i.product} (${i.id})`, "hint"));
    box.append(m);
  }
  return box;
}
async function hhEdit(x, start = {}) {
  const saved = await openForm(x ? x.name : "Add a device", "Save", (box, dirty) => {
    const read = fields(box, [["maker", "Maker", { max: 80, hint: "TP-Link" }], ["model", "Model", { max: 80, hint: "Tapo C200", note: "As on the label or in the app. Only the maker and model go online." }],
      ["name", "Your name for it", { max: 80, hint: "Hall camera" }], ["kind", "Kind", { options: hh.d.kinds.map((k) => [k, k]), value: "Other" }],
      ["firmware", "Firmware version", { max: 60, hint: "From the app" }], ["mac", "MAC address", { max: 17, hint: "12:34:56:78:9a:bc" }],
      ["bt_name", "Bluetooth name", { max: 80 }], ["bt_id", "Bluetooth identifier", { max: 80 }], ["note", "Note", { max: 300, wide: true }]], x || start, dirty);
    return () => ({ ...read(), id: x?.id || "" });
  }, (read) => post(hhUrl + "/device", read()));
  if (saved) { hh.view = "dev"; await hhLoad(); }
}
