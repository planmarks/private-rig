"use strict";
// ---------- Fitness: food, lab tests, body metrics and medical records. Uses space.js's helpers, business.js's (fields,
// openForm, raw) and market.js's chart. Photos and reports are read by the model on this computer.
const hs = { view: "food", day: "", meta: null, pics: new Map() };
const HS_VIEWS = [["food", "Food"], ["labs", "Lab tests"], ["body", "Body"], ["records", "Records"]];
const isoDay = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const nice = (v, d = 1) => (v === "" || v === null || v === undefined ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: d }));
const longDate = (s) => new Date(s + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const shortDate = (s) => new Date(s + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const hsUpload = (kind, file) => raw("/api/health/upload?" + new URLSearchParams({ kind, name: file.name }), file);

async function picUrl(path) {
  if (!hs.pics.has(path)) hs.pics.set(path, call("/api/raw?" + new URLSearchParams({ path })).then((r) => r.blob()).then((b) => URL.createObjectURL(b)));
  return hs.pics.get(path);
}
function thumb(path, cls = "hs-thumb") {
  const i = el("img", undefined, cls);
  i.alt = "Meal photo"; i.loading = "lazy";
  picUrl(path).then((u) => { i.src = u; }).catch(() => i.remove());
  return i;
}
async function openFile(path) {
  const a = el("a");
  a.href = await picUrl(path); a.download = path.split("/").at(-1); a.click();
}
function pill(status) {
  return status ? el("span", { low: "Low", high: "High", ok: "In range" }[status], "hs-pill " + status) : el("span");
}

async function showHealth(note = "") {
  if (!hs.meta) hs.meta = await get("/api/health");
  const box = $("health"), head = el("div", undefined, "tools hs-views");
  head.setAttribute("role", "group"); head.setAttribute("aria-label", "Fitness");
  for (const [k, name] of HS_VIEWS) {
    const b = btn(name, () => { hs.view = k; showHealth(); }, "chip");
    b.setAttribute("aria-pressed", hs.view === k); head.append(b);
  }
  const p = el("div", undefined, "panel"), msg = el("p", note);
  msg.setAttribute("role", "status");
  p.append(el("h2", "Fitness"), head, msg);
  const body = el("div");
  p.append(body);
  box.textContent = "";
  box.append(p);
  const fail = (e) => { msg.textContent = e.message; msg.className = "error"; };
  try {
    if (hs.view === "food") await foodView(body, msg);
    else if (hs.view === "labs") await labsView(body, msg);
    else if (hs.view === "body") await bodyView(body, msg);
    else await recordsView(body, msg);
  } catch (e) { fail(e); }
}

// ---------- food

function guessMeal() {
  const h = new Date().getHours();
  return h < 10 ? "breakfast" : h < 15 ? "lunch" : h < 21 ? "dinner" : "snack";
}

async function foodView(body, msg) {
  const d = await get("/api/health/food", hs.day ? { day: hs.day } : undefined), today = isoDay(new Date());
  hs.day = d.date;
  const nav = el("div", undefined, "hs-daynav"), shift = (n) => { const x = new Date(d.date + "T12:00"); x.setDate(x.getDate() + n); hs.day = isoDay(x); showHealth(); };
  nav.append(btn("‹", () => shift(-1), "small"), el("b", d.date === today ? "Today" : longDate(d.date)), btn("›", () => shift(1), "small"));
  nav.firstChild.setAttribute("aria-label", "Day before"); nav.children[2].setAttribute("aria-label", "Day after");
  if (d.date !== today) nav.append(btn("Today", () => { hs.day = ""; showHealth(); }, "small"));
  body.append(nav);

  // the day's totals against the goals
  const sum = el("div", undefined, "hs-sum"), g = d.goals, t = d.totals;
  for (const n of hs.meta.nutrients.filter((x) => ["kcal", "protein", "carbs", "fat", "fibre"].includes(x.key))) {
    const c = el("div", undefined, "hs-macro" + (n.key === "kcal" ? " hs-kcal" : ""));
    c.append(el("small", n.name), el("b", nice(t[n.key], 0) + (t[n.key] !== "" ? " " + n.unit : "")));
    if (g[n.key]) {
      const bar = el("div", undefined, "hs-bar"), fill = el("span");
      const share = Math.min(100, (100 * (t[n.key] || 0)) / g[n.key]);
      fill.style.width = share + "%"; if ((t[n.key] || 0) > g[n.key] * 1.05) fill.className = "over";
      bar.append(fill); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", `${Math.round(share)}% of the goal`);
      c.append(bar, el("small", `of ${nice(g[n.key], 0)} ${n.unit}`));
    }
    sum.append(c);
  }
  body.append(sum);

  // the last 14 days
  const most = Math.max(1, ...d.days.map((x) => x.kcal || 0), g.kcal || 0), week = el("div", undefined, "hs-days");
  week.setAttribute("role", "img");
  week.setAttribute("aria-label", "Calories per day: " + d.days.filter((x) => x.kcal !== "").map((x) => `${shortDate(x.date)} ${Math.round(x.kcal)}`).join(", "));
  for (const x of d.days) {
    const col = btn("", () => { hs.day = x.date; showHealth(); }, "hs-day" + (x.date === d.date ? " on" : ""));
    const bar = el("span"); bar.style.height = ((100 * (x.kcal || 0)) / most) + "%";
    if (g.kcal && x.kcal > g.kcal * 1.05) bar.className = "over";
    col.title = `${longDate(x.date)}: ${x.kcal === "" ? "nothing logged" : Math.round(x.kcal) + " kcal"}`;
    col.append(bar, el("small", new Date(x.date + "T12:00").toLocaleDateString("en-GB", { weekday: "narrow" })));
    week.append(col);
  }
  if (g.kcal) { const line = el("i", undefined, "goal"); line.style.bottom = ((100 * g.kcal) / most) + "%"; week.append(line); }
  body.append(week);

  const tools = el("div", undefined, "tools");
  tools.append(btn("Add food", () => mealEditor(null, d.date), "main"), btn("Daily goals", async () => {
    const got = await openForm("Daily goals", "Save", (b, dirty) => fields(b, hs.meta.nutrients.map((n) => [n.key, `${n.name} (${n.unit})`, { type: "number-text" }]), d.goals, dirty),
      (read) => post("/api/health/goals", read()));
    if (got) showHealth("Goals saved.");
  }));
  body.append(tools);

  for (const meal of hs.meta.meals) {
    const rows = d.meals.filter((m) => m.meal === meal);
    if (!rows.length) continue;
    body.append(el("h3", meal[0].toUpperCase() + meal.slice(1)));
    for (const m of rows) {
      const card = el("div", undefined, "hs-meal");
      if (m.photo) card.append(thumb(m.photo));
      const info = el("div", undefined, "hs-meal-info"), head = el("div", undefined, "hs-meal-head");
      head.append(el("b", (m.time ? m.time + " · " : "") + (m.totals.kcal !== "" ? `${m.estimated ? "~" : ""}${nice(m.totals.kcal, 0)} kcal` : "No calories")),
        el("small", ["protein", "carbs", "fat"].map((k) => m.totals[k] !== "" ? `${k[0].toUpperCase()} ${nice(m.totals[k], 0)} g` : "").filter(Boolean).join(" · ")));
      info.append(head);
      if (m.items.length) {
        const ul = el("ul");
        for (const x of m.items) ul.append(el("li", x.name + (x.amount ? ` (${x.amount})` : "") + (x.kcal !== "" ? ` · ${nice(x.kcal, 0)} kcal` : "")));
        info.append(ul);
      } else info.append(el("p", m.text));
      const acts = el("div", undefined, "acts");
      acts.append(btn("Edit", () => mealEditor(m, d.date)), btn("Remove", async () => {
        if (!(await question({ title: "Remove this meal?", ok: "Remove", danger: true }))) return;
        await post("/api/health/meal/remove", { id: m.id }); showHealth("Removed.");
      }));
      info.append(acts);
      card.append(info);
      body.append(card);
    }
  }
  if (!d.meals.length) body.append(el("p", "Nothing logged this day. Add food, with a photo if you like, or ask in Ask: \"I had two eggs and toast for breakfast\".", "hint"));
  body.append(el("p", "Calories and nutrients are estimates by the AI model on this computer, from typical values. Check and correct them before saving.", "hint"));
}

function mealEditor(m, day) {
  const box = $("health"), p = el("div", undefined, "panel"), msg = el("p");
  msg.setAttribute("role", "status");
  box.textContent = "";
  p.append(btn("← Back", () => showHealth(), "small"), el("h2", m ? "Change a meal" : "Add food"));
  const st = { photo: m?.photo || "", file: null, items: (m?.items || []).map((x) => ({ ...x })), estimated: !!m?.estimated };
  let dirty = false;
  const read = fields(p, [["meal", "Meal", { options: hs.meta.meals.map((x) => [x, x[0].toUpperCase() + x.slice(1)]) }],
    ["date", "Day", { type: "date" }], ["time", "Time", { type: "time" }],
    ["text", "What did you eat?", { wide: true, rows: 2, max: 500, hint: "Such as: 2 boiled eggs, a slice of rye bread with butter, coffee with milk" }]],
  { meal: m?.meal || guessMeal(), date: m?.date || day, time: m?.time || (m ? "" : new Date().toTimeString().slice(0, 5)), text: m?.text || "" }, () => { dirty = true; });

  // the photo
  const ph = el("div", undefined, "hs-photo"), pick = el("input"), shown = el("div");
  pick.type = "file"; pick.accept = "image/*"; pick.hidden = true; pick.setAttribute("capture", "environment");
  const drawPhoto = () => {
    shown.textContent = "";
    if (st.file) { const i = el("img", undefined, "hs-thumb big"); i.alt = "Chosen photo"; i.src = URL.createObjectURL(st.file); shown.append(i); }
    else if (st.photo) shown.append(thumb(st.photo, "hs-thumb big"));
    if (st.file || st.photo) shown.append(btn("Remove photo", () => { st.file = null; st.photo = ""; drawPhoto(); }, "small"));
  };
  pick.onchange = () => { if (pick.files[0]) { st.file = pick.files[0]; st.photo = ""; dirty = true; drawPhoto(); } pick.value = ""; };
  ph.append(btn("Add a photo", () => pick.click()), pick, shown);
  drawPhoto();
  p.append(ph);

  const est = btn("Estimate calories and nutrients", async () => {
    est.disabled = true; msg.className = ""; msg.textContent = "The model is looking at it. This can take a minute…";
    try {
      if (st.file) { st.photo = (await hsUpload("meal", st.file)).path; st.file = null; }
      const got = await post("/api/health/meal/estimate", { text: read().text, photo: st.photo });
      st.items = got.items; st.estimated = true; dirty = true;
      msg.textContent = "Estimated. Check the amounts and change what is wrong.";
      drawItems();
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
    est.disabled = false;
  }, "main");
  p.append(el("div", undefined, "tools"), msg);
  p.lastChild.previousSibling.append(est);

  // the foods, one row each
  const table = el("div", undefined, "hs-items"), sumLine = el("p", "", "hint");
  const keys = hs.meta.nutrients;
  const drawItems = () => {
    table.textContent = "";
    const head = el("div", undefined, "hs-irow head");
    const SHORT = { kcal: "kcal", protein: "Protein g", carbs: "Carbs g", fat: "Fat g", fibre: "Fibre g", sugar: "Sugar g", salt: "Salt g" };
    head.append(el("span", "Food"), el("span", "Amount"), ...keys.map((n) => el("span", SHORT[n.key] || n.name)), el("span"));
    table.append(head);
    st.items.forEach((x, n) => {
      const r = el("div", undefined, "hs-irow");
      const inp = (k, label, size) => {
        const i = el("input"); i.value = x[k] ?? ""; i.setAttribute("aria-label", `${label}, row ${n + 1}`);
        if (size) { i.inputMode = "decimal"; i.className = "num"; }
        i.oninput = () => { x[k] = i.value; dirty = true; total(); };
        return i;
      };
      r.append(inp("name", "Food"), inp("amount", "Amount"), ...keys.map((k) => inp(k.key, k.name, true)));
      const x2 = btn("✕", () => { st.items.splice(n, 1); dirty = true; drawItems(); }, "small");
      x2.setAttribute("aria-label", "Remove " + (x.name || "this food"));
      r.append(x2);
      table.append(r);
    });
    table.append(btn("+ Add a food", () => { st.items.push({ name: "", amount: "" }); drawItems(); table.querySelector(".hs-irow:last-of-type input")?.focus(); }, "small"));
    total();
  };
  const total = () => {
    const n = (v) => parseFloat(String(v ?? "").replace(",", ".")) || 0;
    const s = (k) => st.items.reduce((a, x) => a + n(x[k]), 0);
    sumLine.textContent = st.items.length ? `Together: ${Math.round(s("kcal"))} kcal · protein ${Math.round(s("protein"))} g · carbs ${Math.round(s("carbs"))} g · fat ${Math.round(s("fat"))} g` : "Estimate, or add the foods by hand.";
  };
  drawItems();
  p.append(table, sumLine);

  const save = btn("Save", async () => {
    try {
      if (st.file) { st.photo = (await hsUpload("meal", st.file)).path; st.file = null; }
      const items = st.items.filter((x) => String(x.name || "").trim());
      await post("/api/health/meal", { ...(m ? { id: m.id } : {}), ...read(), items, photo: st.photo, estimated: st.estimated });
      hs.day = read().date; dirty = false; showHealth("Saved.");
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }, "main");
  const out = el("div", undefined, "tools");
  out.append(save, btn("Cancel", async () => {
    if (dirty && !(await question({ title: "Leave without saving?", ok: "Leave", danger: true }))) return;
    showHealth();
  }));
  p.append(out);
  box.append(p);
}

// ---------- lab tests

function rangeText(m) {
  return m.low !== null && m.high !== null ? `${m.low}–${m.high}` : m.low !== null ? `above ${m.low}` : m.high !== null ? `below ${m.high}` : "";
}

async function labsView(body, msg) {
  const all = await get("/api/health/labs"), tools = el("div", undefined, "tools"), pick = el("input");
  pick.type = "file"; pick.accept = ".pdf,image/*"; pick.hidden = true;
  pick.onchange = async () => {
    const f = pick.files[0]; pick.value = "";
    if (!f) return;
    msg.className = ""; msg.textContent = "Reading the report. The model can take a minute or two…";
    try { const path = (await hsUpload("lab", f)).path; reviewReport(await post("/api/health/labs/read", { path })); }
    catch (e) { msg.textContent = e.message; msg.className = "error"; }
  };
  tools.append(btn("Read a lab report", () => pick.click(), "main"), btn("Add results", () => addResults(all)), pick);
  body.append(tools);
  const tested = all.filter((m) => m.latest), rest = all.filter((m) => !m.latest);
  const grid = el("div", undefined, "hs-grid");
  for (const m of tested) grid.append(labCard(m));
  body.append(grid);
  if (!tested.length) body.append(el("p", "No results yet. Read a lab report (PDF or a photo of it), or add results by hand.", "hint"));
  if (rest.length) {
    const more = el("details"), g2 = el("div", undefined, "hs-grid");
    more.append(el("summary", `Not tested yet (${rest.length})`), g2);
    for (const m of rest) g2.append(labCard(m));
    body.append(more);
  }
  body.append(el("p", "Typical adult ranges are only a guide. When a report prints its own range, that one is used. This is not medical advice: ask your doctor about your results.", "hint"));
}

function labCard(m) {
  const b = btn("", () => labDetail(m), "hs-card" + (m.latest ? "" : " empty"));
  const top = el("span", undefined, "hs-card-top");
  top.append(el("span", m.name, "hs-card-name"), m.latest ? pill(m.latest.status) : el("span"));
  b.append(top);
  if (m.latest) {
    b.append(el("b", `${nice(m.latest.value, 2)} ${m.latest.unit}`), el("small", shortDate(m.latest.date) + (m.results.length > 1 ? ` · ${m.results.length} results` : "")));
  } else b.append(el("small", rangeText(m) ? `Typical ${rangeText(m)} ${m.unit}` : m.unit));
  return b;
}

async function labDetail(m) {
  const box = $("health"), p = el("div", undefined, "panel");
  box.textContent = "";
  p.append(btn("← Lab tests", () => showHealth(), "small"), el("h2", m.name));
  p.append(el("p", (rangeText(m) ? `Typical adult range: ${rangeText(m)} ${m.unit}.` : `Unit: ${m.unit}.`) + " A range printed on your report is used for that result instead.", "hint"));
  const pts = m.results.filter((r) => r.norm !== null).map((r) => [r.date, r.norm]);
  p.append(mkChart(pts, "", m.name, { fmt: (v) => `${nice(v, 2)} ${m.unit}`, band: [m.low, m.high], byTime: true, dots: true, neutral: true, height: 180,
    empty: m.results.length ? "One result so far: the chart starts with the second one." : "No results yet." }));
  const list = el("div");
  for (const r of [...m.results].reverse()) {
    const d = el("div", undefined, "item hs-result"), t = el("span");
    t.append(el("b", `${nice(r.value, 3)} ${r.unit}`), " ", pill(r.status),
      el("small", [longDate(r.date), r.low !== "" || r.high !== "" ? `report range ${r.low !== "" ? r.low : ""}–${r.high !== "" ? r.high : ""}` : "", r.lab, r.note].filter(Boolean).join(" · ")));
    const a = el("div", undefined, "acts");
    if (r.source) a.append(btn("Report", () => openFile(r.source)));
    a.append(btn("Remove", async () => {
      if (!(await question({ title: "Remove this result?", text: `${m.name} ${r.value} ${r.unit} on ${longDate(r.date)}.`, ok: "Remove", danger: true }))) return;
      await post("/api/health/lab/remove", { id: r.id });
      labDetail((await get("/api/health/labs")).find((x) => x.key === m.key));
    }));
    d.append(t, a); list.append(d);
  }
  const add = btn("Add a result", async () => {
    const got = await openForm(m.name, "Save", (b, dirty) => fields(b, [["date", "Day of the test", { type: "date", required: true }],
      ["value", "Value", { type: "number-text", required: true }], ["unit", "Unit", { max: 20 }], ["low", "Range from (as on the report)", { type: "number-text" }],
      ["high", "Range to", { type: "number-text" }], ["lab", "Laboratory", { max: 80 }], ["note", "Note", { wide: true, max: 500 }]], { date: isoDay(new Date()), unit: m.unit }, dirty),
    (read) => post("/api/health/lab", { marker: m.key, ...read() }));
    if (got) labDetail((await get("/api/health/labs")).find((x) => x.key === m.key));
  }, "main");
  const tools = el("div", undefined, "tools");
  tools.append(add);
  p.append(tools, list);
  box.append(p);
}

async function addResults(all) {
  const got = await openForm("Add lab results", "Save", (b, dirty) => {
    b.append(el("p", "Fill in only the tests you have. Values are in the unit shown; for another unit, add it on the test's own page.", "hint"));
    return fields(b, [["date", "Day of the test", { type: "date", required: true }], ["lab", "Laboratory", { max: 80 }],
      ...all.map((m) => [m.key, `${m.name} (${m.unit})`, { type: "number-text" }])], { date: isoDay(new Date()) }, dirty);
  }, (read) => {
    const r = read(), rows = all.filter((m) => r[m.key]).map((m) => ({ marker: m.key, value: r[m.key], unit: m.unit, date: r.date, lab: r.lab }));
    if (!rows.length) throw new Error("Fill in at least one result.");
    return post("/api/health/labs", { results: rows });
  });
  if (got) showHealth(`Saved ${got.saved} result${got.saved === 1 ? "" : "s"}.`);
}

function reviewReport(d) {
  const box = $("health"), p = el("div", undefined, "panel"), msg = el("p");
  box.textContent = "";
  p.append(btn("← Lab tests", () => showHealth(), "small"), el("h2", "Check the results"));
  p.append(el("p", "The model copied these from the report. Compare them with the report, correct what is wrong, and untick what you do not want to keep.", "hint"));
  const read = fields(p, [["date", "Day of the test", { type: "date", required: true }], ["lab", "Laboratory", { max: 80 }]], { date: d.date, lab: d.lab });
  const rows = d.results.map((x) => ({ ...x, keep: true })), list = el("div", undefined, "hs-review");
  for (const x of rows) {
    const r = el("div", undefined, "hs-rrow"), c = el("input"), lab = el("label");
    c.type = "checkbox"; c.checked = true; c.onchange = () => { x.keep = c.checked; };
    lab.append(c, " ", el("b", x.name), el("small", x.printed !== x.name ? `on the report: ${x.printed}` : ""));
    const inp = (k, label, cls) => { const i = el("input", undefined, cls); i.value = x[k]; i.setAttribute("aria-label", `${label} of ${x.name}`); i.oninput = () => { x[k] = i.value; }; return i; };
    r.append(lab, inp("value", "Value", "num"), inp("unit", "Unit"), inp("low", "Range from", "num"), inp("high", "Range to", "num"));
    list.append(r);
  }
  p.append(el("div", "Value · unit · range from · range to", "hint"), list);
  if (d.other.length) p.append(el("p", `Also on the report, not tracked here: ${d.other.join(", ")}.`, "hint"));
  p.append(el("p", "", "hint"));
  p.lastChild.append(btn("Open the report", () => openFile(d.source), "small"));
  const tools = el("div", undefined, "tools");
  tools.append(btn("Save results", async () => {
    try {
      const r = read();
      if (!r.date) throw new Error("Give the day of the test.");
      const got = await post("/api/health/labs", { results: rows.filter((x) => x.keep).map((x) => ({ marker: x.marker, value: x.value, unit: x.unit, low: x.low, high: x.high, date: r.date, lab: r.lab, source: d.source })) });
      showHealth(`Saved ${got.saved} result${got.saved === 1 ? "" : "s"}.`);
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }, "main"), btn("Cancel", () => showHealth()));
  p.append(tools, msg);
  box.append(p);
}

// ---------- body metrics

async function bodyView(body) {
  const all = await get("/api/health/metrics"), tools = el("div", undefined, "tools");
  tools.append(btn("Add measurements", async () => {
    const got = await openForm("Add measurements", "Save", (b, dirty) => {
      b.append(el("p", "Fill in what you measured. HRV and resting heart rate baselines are as your watch or ring shows them.", "hint"));
      return fields(b, [["date", "Day", { type: "date", required: true }], ...all.map((m) => [m.key, `${m.name} (${m.unit})`, { type: "number-text" }])], { date: isoDay(new Date()) }, dirty);
    }, async (read) => {
      const r = read(), keys = all.filter((m) => r[m.key]);
      if (!keys.length) throw new Error("Fill in at least one.");
      for (const m of keys) await post("/api/health/metric", { key: m.key, value: r[m.key], date: r.date });
      return keys.length;
    });
    if (got) showHealth("Saved.");
  }, "main"));
  body.append(tools);
  const grid = el("div", undefined, "hs-grid");
  for (const m of all) {
    const b = btn("", () => metricDetail(m), "hs-card" + (m.latest ? "" : " empty"));
    b.append(el("span", m.name, "hs-card-name"));
    if (m.latest) {
      b.append(el("b", `${nice(m.latest.value, 1)} ${m.unit}`));
      const diff = m.before && m.before.id !== m.latest.id ? m.latest.value - m.before.value : null;
      b.append(el("small", shortDate(m.latest.date) + (diff !== null ? ` · ${diff >= 0 ? "+" : "−"}${nice(Math.abs(diff), 1)} ${m.unit} since ${shortDate(m.before.date)}` : "")));
    } else b.append(el("small", "Nothing yet"));
    grid.append(b);
  }
  body.append(grid, el("p", "Ask can save these too: \"I weigh 81.5 kg today\" or \"My HRV baseline is 64 ms\".", "hint"));
}

function metricDetail(m) {
  const box = $("health"), p = el("div", undefined, "panel");
  box.textContent = "";
  p.append(btn("← Body", () => showHealth(), "small"), el("h2", m.name));
  p.append(mkChart(m.points, "", m.name, { fmt: (v) => `${nice(v, 1)} ${m.unit}`, byTime: true, dots: m.points.length < 40, neutral: true, height: 180,
    empty: m.points.length ? "One measurement so far: the chart starts with the second one." : "Nothing yet." }));
  const tools = el("div", undefined, "tools");
  tools.append(btn("Add", async () => {
    const got = await openForm(m.name, "Save", (b, dirty) => fields(b, [["date", "Day", { type: "date", required: true }], ["value", `${m.name} (${m.unit})`, { type: "number-text", required: true }],
      ["note", "Note", { wide: true, max: 300 }]], { date: isoDay(new Date()) }, dirty), (read) => post("/api/health/metric", { key: m.key, ...read() }));
    if (got) metricDetail((await get("/api/health/metrics")).find((x) => x.key === m.key));
  }, "main"));
  p.append(tools);
  for (const r of [...m.entries].reverse()) {
    const d = el("div", undefined, "item"), t = el("span"), a = el("div", undefined, "acts");
    t.append(el("b", `${nice(r.value, 2)} ${m.unit}`), el("small", [longDate(r.date), r.note].filter(Boolean).join(" · ")));
    a.append(btn("Remove", async () => {
      await post("/api/health/metric/remove", { id: r.id });
      metricDetail((await get("/api/health/metrics")).find((x) => x.key === m.key));
    }));
    d.append(t, a); p.append(d);
  }
  box.append(p);
}

// ---------- medical records

async function recordsView(body) {
  const rows = await get("/api/health/records"), tools = el("div", undefined, "tools");
  tools.append(btn("Add a record", async () => { if (await editRecord()) showHealth("Saved."); }, "main"));
  body.append(tools);
  for (const r of rows) {
    const d = el("div", undefined, "item"), open = btn("", async () => { if (await editRecord(r)) showHealth("Saved."); }, "open"), t = el("span");
    t.append(r.title, el("small", [longDate(r.date), r.kind[0].toUpperCase() + r.kind.slice(1), r.place, r.files.length ? `${r.files.length} file${r.files.length === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ")));
    open.append(t);
    const a = el("div", undefined, "acts");
    for (const f of r.files.slice(0, 3)) a.append(btn(f.split("/").at(-1).replace(/^\d{4}-\d\d-\d\d /, "").slice(0, 24), () => openFile(f), "small"));
    a.append(btn("Remove", async () => {
      if (!(await question({ title: "Remove this record?", text: "Its files stay in About me/Health/Records.", ok: "Remove", danger: true }))) return;
      await post("/api/health/record/remove", { id: r.id }); showHealth("Removed.");
    }));
    d.append(open, a); body.append(d);
  }
  if (!rows.length) body.append(el("p", "No records yet: doctor visits, diagnoses, prescriptions, vaccinations. Attach letters, scans or photos to each.", "hint"));
}

function editRecord(r) {
  const files = [...(r?.files || [])];
  return openForm(r ? r.title : "Add a record", "Save", (b, dirty) => {
    const read = fields(b, [["date", "Day", { type: "date", required: true }], ["kind", "Kind", { options: hs.meta.records.map((k) => [k, k[0].toUpperCase() + k.slice(1)]) }],
      ["title", "Title", { wide: true, required: true, max: 200, hint: "Such as: Family doctor, knee pain" }], ["place", "Doctor or place", { wide: true, max: 200 }],
      ["text", "Notes", { wide: true, rows: 6, max: 20000, hint: "What was found, what was decided, medicines and doses" }]], r || { date: isoDay(new Date()), kind: "visit" }, dirty);
    const fl = el("div", undefined, "hs-files"), pick = el("input"), msg = el("p", "", "hint");
    pick.type = "file"; pick.hidden = true;
    const draw = () => {
      fl.textContent = "";
      for (const f of files) {
        const row = el("div", undefined, "hs-file");
        const x = btn("✕", () => { files.splice(files.indexOf(f), 1); dirty(); draw(); }, "small");
        x.setAttribute("aria-label", "Take off " + f.split("/").at(-1));
        row.append(btn(f.split("/").at(-1), () => openFile(f), "small"), x);
        fl.append(row);
      }
      fl.append(btn("Attach a file", () => pick.click(), "small"), pick, msg);
    };
    pick.onchange = async () => {
      const f = pick.files[0]; pick.value = "";
      if (!f) return;
      msg.textContent = "Uploading…";
      try { files.push((await hsUpload("record", f)).path); msg.textContent = ""; dirty(); draw(); } catch (e) { msg.textContent = e.message; }
    };
    draw();
    b.append(fl);
    return read;
  }, (read) => post("/api/health/record", { ...(r ? { id: r.id } : {}), ...read(), files }));
}
