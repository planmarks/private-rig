"use strict";
// ---------- Markets: what you own and what it is worth. Uses space.js's helpers and business.js's (fields, openForm, raw).
// Prices come through the online check helper, which only ever gets symbols.
const mk = { v: null, platform: "", span: "1y", view: "now", turn: 0 };
const MK_KINDS = [["stock", "Stock"], ["fund", "Fund or ETF"], ["crypto", "Crypto"], ["metal", "Metal"], ["currency", "Currency pair"],
  ["cash", "Cash"], ["other", "Other (your own value)"]];
const MK_BASES = ["EUR", "USD", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "JPY", "CAD", "AUD"];

function money(v, cur, digits) {
  if (v === null || v === undefined || v === "") return "–";
  const a = Math.abs(v), d = digits ?? (a >= 10000 ? 0 : a >= 1 || a === 0 ? 2 : 4);
  try { return new Intl.NumberFormat("en-GB", { style: "currency", currency: cur || "EUR", minimumFractionDigits: d, maximumFractionDigits: d }).format(v); }
  catch { return v.toFixed(d) + " " + (cur || ""); }
}
const qty = (v) => (v === null || v === undefined || v === "" ? "" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: 8 }));
const signed = (v, cur) => (v === null || v === undefined ? "" : (v >= 0 ? "+" : "−") + money(Math.abs(v), cur));
const pct = (v) => (v === null || v === undefined ? "" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2) + "%");
const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");

// a line chart. o.fmt shows a value, o.band = [low, high] shades the normal range, o.byTime spaces points by their dates
function mkChart(points, cur, label, o = {}) {
  const ns = "http://www.w3.org/2000/svg", w = 640, h = o.height || 200, pad = 8, fmt = o.fmt || ((v) => money(v, cur));
  const box = el("div", undefined, "mk-chart");
  if (points.length < 2) { box.append(el("p", o.empty || "Not enough prices for a chart yet.", "hint")); return box; }
  const vals = points.map((p) => p[1]), band = (o.band || []).filter((v) => v !== null && v !== undefined && v !== "");
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (band.length) {  // a range edge close to the values is shown; a far one would flatten the line
    const near = (hi - lo) || Math.abs(hi) * 0.2 || 1;
    for (const b of band) if (b >= lo - near && b <= hi + near) { lo = Math.min(lo, b); hi = Math.max(hi, b); }
    const m = (hi - lo) * 0.1 || 1; lo -= m; hi += m;
  }
  const span = hi - lo || 1, t0 = Date.parse(points[0][0]), tn = Date.parse(points.at(-1)[0]) - t0 || 1;
  const X = (p, i) => pad + (o.byTime ? (Date.parse(p[0]) - t0) / tn : i / (points.length - 1)) * (w - 2 * pad);
  const Y = (v) => pad + (1 - (v - lo) / span) * (h - 2 * pad);
  const xy = points.map((p, i) => [X(p, i), Y(p[1])]);
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`); svg.setAttribute("preserveAspectRatio", "none"); svg.style.height = h + "px";
  svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `${label}: from ${fmt(vals[0])} to ${fmt(vals.at(-1))}`);
  if (!o.neutral) svg.classList.add(vals.at(-1) >= vals[0] ? "up" : "down");
  if (o.band) {
    const [a, b] = o.band, r = document.createElementNS(ns, "rect");
    const clamp = (v) => Math.max(0, Math.min(h, v));
    const top = b !== null && b !== undefined && b !== "" ? clamp(Y(b)) : 0, bottom = a !== null && a !== undefined && a !== "" ? clamp(Y(a)) : h;
    r.setAttribute("x", 0); r.setAttribute("width", w); r.setAttribute("y", top); r.setAttribute("height", Math.max(0, bottom - top)); r.setAttribute("class", "band");
    svg.append(r);
  }
  const line = xy.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + "," + p[1].toFixed(1)).join("");
  const area = document.createElementNS(ns, "path"), path = document.createElementNS(ns, "path");
  area.setAttribute("d", `${line}L${xy.at(-1)[0]},${h}L${xy[0][0]},${h}Z`); area.setAttribute("class", "area");
  path.setAttribute("d", line); path.setAttribute("class", "line");
  const mark = document.createElementNS(ns, "line");
  mark.setAttribute("y1", 0); mark.setAttribute("y2", h); mark.setAttribute("class", "mark"); mark.style.display = "none";
  svg.append(...(o.band ? [] : [area]), path, mark);
  if (o.dots) for (const [x, y] of xy) { const c = document.createElementNS(ns, "circle"); c.setAttribute("cx", x); c.setAttribute("cy", y); c.setAttribute("r", 3.5); c.setAttribute("class", "dot"); svg.append(c); }
  const tip = el("div", "", "mk-tip"), ends = el("div", undefined, "mk-ends");
  const day = (s) => new Date(s + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const vlo = Math.min(...vals), vhi = Math.max(...vals);
  ends.append(el("span", day(points[0][0])), el("span", `${fmt(vlo)} – ${fmt(vhi)}`), el("span", day(points.at(-1)[0])));
  const show = (ev) => {
    const r = svg.getBoundingClientRect(), x = ((ev.clientX - r.left) / r.width) * w;
    let i = 0;
    for (let k = 1; k < xy.length; k++) if (Math.abs(xy[k][0] - x) < Math.abs(xy[i][0] - x)) i = k;
    mark.setAttribute("x1", xy[i][0]); mark.setAttribute("x2", xy[i][0]); mark.style.display = "";
    tip.textContent = `${day(points[i][0])}: ${fmt(points[i][1])}`;
  };
  svg.addEventListener("pointermove", show);
  svg.addEventListener("pointerleave", () => { mark.style.display = "none"; tip.textContent = ""; });
  box.append(tip, svg, ends);
  return box;
}

async function mkSearch(q, list, pick) {
  list.textContent = "";
  if (!q.trim()) return;
  list.append(el("p", "Searching Yahoo Finance…", "hint"));
  try {
    const got = await get("/api/market/find", { q });
    list.textContent = "";
    for (const x of got) {
      const b = btn("", () => pick(x), "mk-hit");
      b.append(el("b", x.symbol), " " + x.name, el("small", [x.kind, x.where].filter(Boolean).join(" · ")));
      list.append(b);
    }
    if (!got.length) list.append(el("p", "Nothing found. Try the company name or the symbol.", "hint"));
  } catch (e) { list.textContent = ""; list.append(el("p", e.message, "error")); }
}

async function editHolding(h) {
  const v = mk.v, plats = [...new Set(v.holdings.map((x) => x.platform).filter(Boolean))];
  return openForm(h ? h.name : "Add a holding", "Save", (box, dirty) => {
    let read;
    if (!h) {
      const s = el("div", undefined, "mk-search"), q = el("input"), list = el("div", undefined, "mk-hits"), go2 = btn("Search", () => mkSearch(q.value, list, pick));
      q.placeholder = "Find by name or symbol, such as Apple, Bitcoin or gold"; q.setAttribute("aria-label", "Find a stock, fund, crypto or metal"); q.autocomplete = "off";
      q.onkeydown = (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go2.click(); } };
      const pick = (x) => {
        const i = read.inputs;
        i.symbol.value = x.symbol; i.name.value = x.name;
        i.kind.value = MK_KINDS.some(([k]) => k === x.kind) ? x.kind : "stock"; i.kind.onchange();
        list.textContent = ""; list.append(el("p", `Picked ${x.symbol}. Now give the amount.`, "hint")); i.amount.focus(); dirty();
      };
      s.append(q, go2); box.append(s, list);
    }
    read = fields(box, [["kind", "Kind", { options: MK_KINDS }], ["symbol", "Symbol", { hint: "AAPL, BTC-USD, GC=F", max: 20 }],
      ["name", "Name", { wide: true }], ["platform", "Platform", { hint: "Revolut, Kraken, LHV…", max: 60 }],
      ["amount", "Amount", { type: "number-text", hint: "10 or 0.25", required: true }], ["cost", "Average buy price (one unit)", { type: "number-text", note: "Optional. In the currency it trades in. Used for gain and loss." }],
      ["currency", "Currency", { hint: "EUR", max: 3, note: "Found by itself for stocks and crypto." }], ["value", "Value of one unit", { type: "number-text", note: "Only for Other: a flat, a car, a private fund." }],
      ["note", "Note", { wide: true, rows: 2, max: 1000 }]], h || { kind: "stock" }, dirty);
    const i = read.inputs, dl = el("datalist");
    dl.id = "mk-platforms"; for (const p of plats) dl.append(el("option", p)); i.platform.setAttribute("list", dl.id); box.append(dl);
    i.kind.onchange = () => {
      const k = i.kind.value;
      i.value.parentElement.hidden = k !== "other";
      i.symbol.parentElement.hidden = k === "other";
      i.cost.parentElement.hidden = k === "cash";
      i.symbol.previousSibling.textContent = k === "cash" ? "Currency of the cash" : "Symbol";
      i.currency.parentElement.hidden = k === "cash";
    };
    i.kind.onchange();
    return read;
  }, (read) => post("/api/market/holding", { ...(h ? { id: h.id } : {}), ...read() }));
}

async function tradeHolding(h, op) {
  const title = { buy: `Bought more ${h.name}`, sell: `Sold ${h.name}`, set: `Set the amount of ${h.name}` }[op];
  return openForm(title, "Save", (box, dirty) => fields(box, [["amount", op === "set" ? "Amount now" : "Amount", { type: "number-text", required: true, value: op === "set" ? h.amount : "" }],
    ...(op === "sell" ? [] : [["price", op === "buy" ? "Price of one unit" : "Average buy price", { type: "number-text", value: op === "set" ? h.cost : "", note: op === "buy" ? "Optional. The average buy price is worked out from it." : "Optional." }]])], {}, dirty),
  (read) => post("/api/market/trade", { id: h.id, op, ...read() }));
}

async function importHoldings(file, msg) {
  const plats = [...new Set(mk.v.holdings.map((x) => x.platform).filter(Boolean))];
  const guess = plats.find((p) => file.name.toLowerCase().includes(p.toLowerCase())) || "";
  const platform = await question({ title: "Which platform is this from?", label: "Platform, such as Revolut, Kraken or LHV", value: guess, ok: "Read the file" });
  if (!platform) return;
  msg.textContent = "Reading the file…"; msg.className = "";
  const rows = await raw("/api/market/read?" + new URLSearchParams({ name: file.name, platform }), file);
  const ok = rows.filter((x) => x.symbol || x.kind === "cash"), bad = rows.length - ok.length;
  const has = mk.v.holdings.some((x) => x.platform.toLowerCase() === platform.toLowerCase());
  const how = await question({
    title: `Import ${ok.length} holding${ok.length === 1 ? "" : "s"} to ${platform}?`, ok: "Import",
    text: `Found: ${ok.slice(0, 6).map((x) => `${qty(x.amount)} ${x.symbol || x.name}`).join(", ")}${ok.length > 6 ? " and more" : ""}.`
      + (bad ? ` ${bad} without a symbol are left out: add them by hand.` : ""),
    ...(has ? { options: [{ value: "replace", label: `Replace what ${platform} had, so it matches the file` }, { value: "add", label: `Add to what ${platform} has` }], value: "replace" } : {}),
  });
  if (!how) { msg.textContent = ""; return; }
  const r = await post("/api/market/import", { platform, replace: how !== "add", holdings: ok });
  await showMarket(`Imported ${r.saved} from ${platform}.` + (r.skipped ? ` ${r.skipped} could not be used.` : ""));
}

const MK_WALLET_AGE = 12 * 3600;
async function showMarket(note = "", force = false) {
  const turn = ++mk.turn, box = $("market");
  if (!mk.v || note) { try { mk.v = await get("/api/market", { online: false }); } catch (e) { box.textContent = e.message; return; } }
  drawMarket(note || "Getting prices…");
  try {
    const v = await get("/api/market");
    if (turn !== mk.turn) return;
    mk.v = v;
    drawMarket(note || (v.online ? "" : "Prices could not be fetched now, so these are the last known ones. Is the online check helper running?"));
    const old = v.wallets.some((w) => Date.now() / 1000 - (w.checked || 0) > MK_WALLET_AGE);
    if (v.online && (old || force) && v.wallets.length) await mkCheckWallets(turn, note, force);
  } catch (e) { if (turn === mk.turn) drawMarket(e.message); }
}

// reads the wallets again through the check helper (only their addresses go there), then shows the new values
async function mkCheckWallets(turn, note, force, id = "") {
  drawMarket(note || "Reading the wallets…");
  let r;
  try { r = await post("/api/market/wallets/check", { id, force }); } catch (e) { if (turn === mk.turn) drawMarket(e.message); return; }
  if (turn !== mk.turn) return;
  mk.v = await get("/api/market");
  if (turn === mk.turn) drawMarket(note || (r.errors.length ? "Some wallets could not be read now: " + r.errors.join("; ") + "." : ""));
}

function drawMarket(note) {
  const v = mk.v, box = $("market"), base = v.base, p = el("div", undefined, "panel"), msg = el("p", note);
  msg.setAttribute("role", "status");
  box.textContent = "";
  const head = el("div", undefined, "mk-head"), t = v.total;
  const sum = el("div", undefined, "mk-sum");
  sum.append(el("h2", "Markets"), el("div", money(t.worth, base), "mk-big"));
  const sub = el("div", undefined, "mk-sub");
  if (t.day) sub.append(el("span", `${signed(t.day, base)} (${pct(t.day_pct)}) today`, tone(t.day)));
  if (t.gain !== null) sub.append(el("span", `${signed(t.gain, base)}${t.gain_pct !== null ? ` (${pct(t.gain_pct)})` : ""} since bought`, tone(t.gain)));
  if (t.missing) sub.append(el("span", `${t.missing} without a price`, "hint"));
  sum.append(sub);
  const cur = el("select");
  cur.setAttribute("aria-label", "Main currency");
  for (const c of new Set([...MK_BASES, base])) { const o = el("option", c); o.value = c; cur.append(o); }
  cur.value = base;
  cur.onchange = async () => { await post("/api/market/base", { base: cur.value }); showMarket(`Totals are in ${cur.value} now.`); };
  const right = el("div", undefined, "mk-cur");
  right.append(el("label", "Main currency"), cur);
  head.append(sum, right);
  p.append(head, msg);

  // the chart
  const ch = el("div", undefined, "mk-chartbox"), tabs = el("div", undefined, "tools");
  tabs.setAttribute("role", "group"); tabs.setAttribute("aria-label", "Chart");
  for (const [k, name] of [["1mo", "1M"], ["6mo", "6M"], ["1y", "1Y"], ["5y", "5Y"]]) {
    const b = btn(name, () => { mk.span = k; mk.view = "now"; drawChart(); }, "chip");
    b.setAttribute("aria-pressed", mk.view === "now" && mk.span === k); tabs.append(b);
  }
  const rec = btn("Recorded", () => { mk.view = "rec"; drawChart(); }, "chip");
  rec.setAttribute("aria-pressed", mk.view === "rec"); tabs.append(rec);
  const area = el("div");
  async function drawChart() {
    for (const b of tabs.children) b.setAttribute("aria-pressed", b === rec ? mk.view === "rec" : mk.view === "now" && b.textContent === { "1mo": "1M", "6mo": "6M", "1y": "1Y", "5y": "5Y" }[mk.span]);
    area.textContent = "";
    if (mk.view === "rec") {
      area.append(mkChart(v.history, base, "Your total as it was recorded"),
        el("p", "Recorded once a day while Markets is open. It shows what you really had, buys and sales included.", "hint"));
      return;
    }
    area.append(el("p", "Loading the chart…", "hint"));
    try {
      const c = await get("/api/market/chart", { span: mk.span });
      area.textContent = "";
      area.append(mkChart(c.points, c.currency, "What today's holdings were worth"),
        el("p", "What your holdings of today would have been worth then. Buys and sales on the way are not in it: see Recorded.", "hint"));
    } catch (e) { area.textContent = ""; area.append(el("p", e.message, "error")); }
  }
  if (v.holdings.length) { ch.append(tabs, area); p.append(ch); drawChart(); }

  // by platform and by kind
  if (v.platforms.length > 1 || v.platforms.length && v.platforms[0].name !== "No platform") {
    const row = el("div", undefined, "mk-tiles");
    for (const x of [{ name: "", worth: t.worth, day: t.day, day_pct: t.day_pct }, ...v.platforms]) {
      const b = btn("", () => { mk.platform = x.name; drawMarket(note); }, "mk-tile");
      b.setAttribute("aria-pressed", mk.platform === x.name);
      b.append(el("span", x.name || "All platforms"), el("b", money(x.worth, base)), el("small", x.day ? pct(x.day_pct) + " today" : "", tone(x.day)));
      row.append(b);
    }
    p.append(row);
  }
  if (t.worth > 0 && v.kinds.length > 1) {
    const bar = el("div", undefined, "mk-alloc"), legend = el("div", undefined, "mk-legend");
    bar.setAttribute("role", "img");
    const parts = v.kinds.filter((k) => k.worth > 0).sort((a, b) => b.worth - a.worth);
    bar.setAttribute("aria-label", "Split: " + parts.map((k) => `${k.name} ${Math.round((100 * k.worth) / t.worth)}%`).join(", "));
    for (const k of parts) {
      const s = el("span", undefined, "k-" + k.name); s.style.flexGrow = k.worth; bar.append(s);
      const l = el("span"); l.append(el("i", undefined, "k-" + k.name), `${(MK_KINDS.find(([x]) => x === k.name)?.[1] || k.name).replace(/ \(.*/, "")} ${Math.round((100 * k.worth) / t.worth)}%`);
      legend.append(l);
    }
    p.append(bar, legend);
  }

  // the holdings
  const tools = el("div", undefined, "tools"), pick = el("input");
  pick.type = "file"; pick.accept = ".csv,.xlsx"; pick.hidden = true;
  pick.onchange = async () => {
    const f = pick.files[0];
    pick.value = "";
    if (f) try { await importHoldings(f, msg); } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  };
  tools.append(btn("Add a holding", async () => { if (await editHolding()) showMarket("Saved."); }, "main"),
    btn("Import from a platform", () => pick.click()), btn("Add a wallet", async () => { const r = await addWallet(); if (r) showMarket(r); }),
    btn("Refresh prices", () => showMarket("", true)), pick);
  p.append(tools);
  const list = el("div", undefined, "mk-list"), rows = v.holdings.filter((r) => !mk.platform || (r.platform || "No platform") === mk.platform);
  for (const r of rows) list.append(holdingRow(r, base));
  if (!v.holdings.length) list.append(el("p", "Nothing here yet. Add what you own, or import the list of holdings from your broker or exchange (CSV or Excel).", "hint"));
  if (v.wallets.length) p.append(walletList(v.wallets));
  p.append(list, el("p", "Prices come from Yahoo Finance through the online check helper. Only the symbols go there: never amounts, "
    + "platforms or totals." + (v.wallets.length ? " Wallets are read by their public address alone, from public blockchain services, "
    + "and small tokens are priced by CoinGecko." : "") + " Ask can tell you how the portfolio is doing and save a buy or a sale: \"I bought 2 ETH on Kraken at 3000\".", "hint"));
  box.append(p);
}

function holdingRow(r, base) {
  const d = el("div", undefined, "item mk-row" + (r.old ? " old" : "")), open = btn("", () => holdingView(r), "open");
  const left = el("span"), right = el("span", undefined, "mk-num");
  const price = r.kind === "cash" ? "" : r.price !== null ? money(r.price, r.price_currency) : "no price";
  left.append(r.name, el("small", [r.kind === "cash" ? "" : r.wallet ? r.network : r.symbol, r.platform, qty(r.amount) + (r.kind === "cash" ? " " + r.currency : ""), price].filter(Boolean).join(" · ")));
  right.append(el("b", money(r.worth, base)), el("small", [r.change ? pct(r.change) + " today" : "", r.gain !== null ? signed(r.gain, base) + " total" : ""].filter(Boolean).join(" · "), tone(r.gain ?? r.change)));
  open.append(left, right);
  d.append(open);
  return d;
}

async function holdingView(r) {
  const box = $("market"), p = el("div", undefined, "panel"), base = mk.v.base;
  box.textContent = "";
  p.append(btn("← All holdings", () => drawMarket(""), "small"), el("h2", r.name));
  p.append(el("p", [r.symbol && r.kind !== "cash" ? r.symbol : "", r.platform, `${qty(r.amount)} owned`].filter(Boolean).join(" · "), "hint"));
  const facts = el("div", undefined, "mk-facts");
  for (const [k, val, cls] of [["Worth", money(r.worth, base)], ["Price", r.kind === "cash" ? "" : money(r.price, r.price_currency)],
    ["Today", pct(r.change), tone(r.change)], ["Bought at", r.cost !== "" ? money(r.cost, r.price_currency || r.currency) : ""],
    ["Gain or loss", r.gain !== null ? `${signed(r.gain, base)} (${pct(r.gain_pct)})` : "", tone(r.gain)]]) {
    if (val) { const f = el("div"); f.append(el("small", k), el("b", val, cls)); facts.append(f); }
  }
  p.append(facts);
  if (r.old) p.append(el("p", "This price may be old.", "hint"));
  const acts = el("div", undefined, "tools");
  const after = async (x, text) => { if (x) { mk.v = null; await showMarket(text); } };
  if (r.wallet) {
    p.append(el("p", `From the wallet ${r.platform} on ${r.network}. The amount is read from the blockchain each time the wallet is read, `
      + "so it cannot be changed here. Edit keeps a buy price and a note." + (r.coin && !r.symbol ? " Its price is from CoinGecko; the charts use today's price for it." : ""), "hint"));
    acts.append(btn("Edit", async () => after(await editHolding(r), "Saved.")));
    p.append(acts);
    box.append(p);
    if (!r.symbol) return;
  } else acts.append(btn("Bought more", async () => after(await tradeHolding(r, "buy"), "Saved.")), btn("Sold", async () => after(await tradeHolding(r, "sell"), "Saved.")),
    btn("Edit", async () => after(await editHolding(r), "Saved.")),
    btn("Remove", async () => {
      if (!(await question({ title: `Remove ${r.name}?`, text: "It leaves Markets. An earlier version of Investments.md stays in About me.", ok: "Remove", danger: true }))) return;
      await post("/api/market/holding/remove", { id: r.id }); after(true, "Removed.");
    }));
  if (!r.wallet) { p.append(acts); box.append(p); }
  if (r.symbol && !["cash", "other"].includes(r.kind)) {
    const area = el("div", undefined, "mk-chartbox"), tabs = el("div", undefined, "tools");
    p.append(area);
    const draw = async (span) => {
      area.textContent = ""; tabs.textContent = "";
      for (const [k, n] of [["1mo", "1M"], ["6mo", "6M"], ["1y", "1Y"], ["5y", "5Y"]]) { const b = btn(n, () => draw(k), "chip"); b.setAttribute("aria-pressed", k === span); tabs.append(b); }
      area.append(tabs, el("p", "Loading the chart…", "hint"));
      try { const c = await get("/api/market/chart", { span, symbol: r.symbol }); area.lastChild.replaceWith(mkChart(c.points, c.currency, `Price of ${r.name}`)); }
      catch (e) { area.lastChild.replaceWith(el("p", e.message, "error")); }
    };
    await draw("1y");
  }
}

// ---------- crypto wallets: a public address, read through the check helper

const mkWhen = (t) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "not yet");
const mkShort = (a) => (a.length > 16 ? a.slice(0, 8) + "…" + a.slice(-6) : a);

async function addWallet() {
  return openForm("Add a wallet", "Add and read it", (box, dirty) => {
    const read = fields(box, [["name", "Name", { hint: "Metamask Main", max: 60, required: true }],
      ["address", "Public address", { wide: true, max: 400, required: true, hint: "0x…, bc1…, T… or a Solana address",
        note: "Copy it from the wallet app (Receive). An address only lets anyone see what the blockchain already shows: it cannot move money. "
          + "Never type a recovery phrase or a private key here." }]], {}, dirty);
    const what = el("p", "", "hint");
    read.inputs.address.addEventListener("input", () => {
      const a = read.inputs.address.value.trim();
      what.textContent = !a ? "" : /^0x[0-9a-f]{40}$/i.test(a) ? "Read on Ethereum, BNB Chain, Arbitrum, Optimism, Base, Polygon and Avalanche."
        : /^0x[0-9a-f]{1,64}$/i.test(a) ? "Read on Aptos." : /^bc1[a-z0-9]{11,71}$/i.test(a) || /^[13][1-9A-HJ-NP-Za-km-z]{24,34}$/.test(a) ? "Read on Bitcoin. Only this one address: a Bitcoin wallet uses many."
        : /^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(a) ? "Read on Tron (TRX and Tether)." : /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(a) ? "Read on Solana." : "";
    });
    box.append(what, el("p", "Only the address goes online, through the check helper: never the name or the amounts. Coins and well-known tokens with a price are kept; "
      + "tokens without one (often bait sent by strangers) are left out.", "hint"));
    return read;
  }, async (read) => {
    const r = await post("/api/market/wallet", read());
    return r.error ? `Saved ${r.wallet.name}, but it could not be read now: ${r.error}`
      : `Found ${r.found} holding${r.found === 1 ? "" : "s"} in ${r.wallet.name}.` + (r.failed.length ? ` ${r.failed.join(", ")} did not answer: try Refresh later.` : "");
  });
}

function walletList(list) {
  const box = el("details", undefined, "mk-wallets"), sum = el("summary", `Wallets (${list.length})`), rows = el("div");
  box.append(sum, rows);
  for (const w of list) {
    const d = el("div", undefined, "item mk-row"), left = el("span"), tools = el("span", undefined, "tools");
    left.append(w.name, el("small", `${mkShort(w.address)} · ${w.chains} · read ${mkWhen(w.checked)}`));
    if (w.error) left.append(el("small", w.error, "error"));
    const copy = btn("Copy address", async () => { try { await navigator.clipboard.writeText(w.address); copy.textContent = "Copied"; } catch { /* no clipboard */ } }, "small");
    tools.append(copy, btn("Read now", () => { const turn = ++mk.turn; mkCheckWallets(turn, "", true, w.id); }, "small"),
      btn("Remove", async () => {
        if (!(await question({ title: `Remove ${w.name}?`, text: "The wallet and its holdings leave Markets. The wallet itself is not touched.", ok: "Remove", danger: true }))) return;
        await post("/api/market/wallet/remove", { id: w.id }); showMarket("Removed.");
      }, "small danger"));
    d.append(left, tools);
    rows.append(d);
  }
  return box;
}
