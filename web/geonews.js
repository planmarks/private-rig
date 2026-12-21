"use strict";
// Geonews: news events on a black and white world map. Uses $, el, api, follow and stopJob from app.js.
const GEO = { world: null, data: null, topic: "", place: "", view: null, job: null, timer: 0, ready: false, pending: "" };
const SVGNS = "http://www.w3.org/2000/svg";
const FULL = { x: -272, y: -132, w: 544, h: 240 };
const KIND = { spot: "Exact place", city: "City", country: "Country only" };

function sv(tag, attrs = {}) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

// Equal Earth map projection: lon/lat in degrees to map units
function project(lon, lat) {
  const A1 = 1.340264, A2 = -0.081106, A3 = 0.000893, A4 = 0.003796, M = Math.sqrt(3) / 2;
  const l = lon * Math.PI / 180, t = Math.asin(M * Math.sin(lat * Math.PI / 180));
  const t2 = t * t, t6 = t2 * t2 * t2;
  const x = l * Math.cos(t) / (M * (A1 + 3 * A2 * t2 + t6 * (7 * A3 + 9 * A4 * t2)));
  const y = t * (A1 + A2 * t2 + t6 * (A3 + A4 * t2));
  return [x * 100, -y * 100];
}

function ringPath(pts, scale) {  // pts: flat [lon, lat, ...] (times scale) or [[lon, lat], ...]
  const out = [];
  const n = scale ? pts.length / 2 : pts.length;
  for (let i = 0; i < n; i++) {
    const [x, y] = scale ? project(pts[2 * i] / scale, pts[2 * i + 1] / scale) : project(pts[i][0], pts[i][1]);
    out.push((i ? "L" : "M") + x.toFixed(2) + " " + y.toFixed(2));
  }
  return out.join("") + "Z";
}

async function geoOpen() {
  if (!GEO.ready) geoSetup();
  try {
    if (!GEO.world) {
      $("geo-when").textContent = "Loading the map…";
      GEO.world = await api("/world.json");
      geoDrawWorld();
    }
    await geoLoad();
  } catch (e) { $("geo-when").textContent = e.message; }
}

function geoShow(id) {
  GEO.pending = id || "";
  show("geo");
}

async function geoLoad() {
  const d = await api("/api/geonews");
  GEO.data = d;
  geoDraw();
  if (d.job && GEO.job !== d.job) geoFollow(d.job);
  if (GEO.pending) {
    const e = d.events.find((x) => x.id === GEO.pending);
    GEO.pending = "";
    if (e) { geoFly(e); geoEvent(e); }
  }
}

function geoDrawWorld() {
  const svg = $("geo-svg");
  svg.textContent = "";
  svg.append(sv("rect", { class: "geo-sea", x: -400, y: -300, width: 800, height: 600 }));
  const grid = sv("g", { class: "geo-grid" });
  for (let lon = -180; lon <= 180; lon += 30) {
    const pts = [];
    for (let lat = -60; lat <= 84; lat += 4) pts.push([lon, lat]);
    grid.append(sv("path", { d: ringPath(pts).slice(0, -1), "vector-effect": "non-scaling-stroke" }));
  }
  for (let lat = -60; lat <= 80; lat += 20) {
    const pts = [];
    for (let lon = -180; lon <= 180; lon += 5) pts.push([lon, lat]);
    grid.append(sv("path", { d: ringPath(pts).slice(0, -1), "vector-effect": "non-scaling-stroke" }));
  }
  const land = sv("g", { class: "geo-land" });
  GEO.lands = {};
  for (const c of GEO.world.countries) {
    const p = sv("path", { d: c.rings.map((r) => ringPath(r, GEO.world.scale)).join(""), "vector-effect": "non-scaling-stroke" });
    p.dataset.id = c.id;
    land.append(p);
    GEO.lands[c.id] = { path: p, name: c.name };
  }
  svg.append(grid, land, sv("g", { id: "geo-cities" }), sv("g", { id: "geo-pins" }));
  geoSetView(FULL);
}

// the view fills the whole box: the sea goes on above and below the world
function geoSetView(v) {
  const box = $("geo-svg").getBoundingClientRect(), aspect = box.width > 0 ? box.height / box.width : FULL.h / FULL.w;
  const w = Math.min(FULL.w, Math.max(FULL.w / 60, v.w)), h = w * aspect;
  const cx = v.x + v.w / 2, cy = v.y + v.h / 2;
  const x = w >= FULL.w ? FULL.x : Math.min(FULL.x + FULL.w - w, Math.max(FULL.x, cx - w / 2));
  const y = h >= FULL.h ? FULL.y + (FULL.h - h) / 2 : Math.min(FULL.y + FULL.h - h, Math.max(FULL.y, cy - h / 2));
  GEO.view = { x, y, w, h };
  $("geo-svg").setAttribute("viewBox", `${x} ${y} ${w} ${h}`);
  const k = geoPx();  // markers keep their size on screen
  for (const m of document.querySelectorAll("#geo-svg .mark")) m.setAttribute("r", m.dataset.r * k);
}

function geoPx() {  // map units per screen pixel
  const width = $("geo-svg").getBoundingClientRect().width;
  return width > 0 ? GEO.view.w / width : GEO.view.w / FULL.w;
}

function geoZoom(f, cx, cy) {
  const v = GEO.view;
  cx ??= v.x + v.w / 2; cy ??= v.y + v.h / 2;
  geoSetView({ x: cx - (cx - v.x) * f, y: cy - (cy - v.y) * f, w: v.w * f, h: v.h * f });
}

function geoFly(e) {
  const w = e.where;
  if (w.lat == null && !(w.code && GEO.lands?.[w.code])) return;
  let cx, cy, size = 70;
  if (w.lat != null) [cx, cy] = project(w.lon, w.lat);
  else {
    const b = GEO.lands[w.code].path.getBBox();
    cx = b.x + b.width / 2; cy = b.y + b.height / 2; size = Math.max(40, b.width * 2.2);
  }
  const width = Math.min(GEO.view.w, size);
  geoSetView({ x: cx - width / 2, y: cy, w: width, h: 0 });
}

function geoShown() {
  const all = GEO.data?.events || [];
  return all.filter((e) => !GEO.topic || e.topic === GEO.topic);
}

// group events that sit on the same pin, city or country
function geoSpots(events) {
  const spots = new Map();
  for (const e of events) {
    const w = e.where || {};
    if (!w.kind) continue;
    const key = w.kind === "country" ? "c:" + w.code : `${w.kind}:${w.lat},${w.lon}`;
    if (!spots.has(key)) spots.set(key, { key, where: w, events: [], count: 0 });
    const s = spots.get(key);
    s.events.push(e); s.count += e.count;
  }
  return [...spots.values()];
}

const heat = (n) => Math.min(0.9, 0.25 + 0.13 * n).toFixed(2);

function geoDraw() {
  const d = GEO.data;
  if (!d || !GEO.lands) return;
  const when = d.time ? new Date(d.time * 1000).toLocaleString([], { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";
  $("geo-when").textContent = !d.time ? "No map yet. Press Update to read your news feeds and place the events. It takes a while."
    : `Made ${when}. ${d.events.length} event${d.events.length === 1 ? "" : "s"}` + (d.done ? "." : ". Still working…");
  // topics
  const topics = [...new Set(d.events.map((e) => e.topic))];
  if (GEO.topic && !topics.includes(GEO.topic)) GEO.topic = "";
  const chips = $("geo-topics");
  chips.textContent = "";
  if (topics.length > 1) {
    for (const t of ["", ...topics]) {
      const b = el("button", t || "All topics", "chip");
      b.type = "button"; b.setAttribute("aria-pressed", GEO.topic === t);
      b.onclick = () => { GEO.topic = t; GEO.place = ""; geoDraw(); };
      chips.append(b);
    }
  }
  const events = geoShown(), spots = geoSpots(events);
  // countries
  for (const l of Object.values(GEO.lands)) { l.path.classList.remove("hot", "lit"); l.path.style.removeProperty("fill-opacity"); delete l.path.dataset.spot; }
  GEO.spotMap = new Map();
  const cities = $("geo-cities"), pins = $("geo-pins");
  cities.textContent = ""; pins.textContent = "";
  const k = geoPx();
  for (const s of spots) {
    const w = s.where;
    let target;
    if (w.kind === "country") {
      const l = GEO.lands[w.code];
      if (!l) continue;
      l.path.classList.add("hot"); l.path.style.fillOpacity = heat(s.count);
      target = l.path;
    } else {
      const [x, y] = project(w.lon, w.lat);
      const g = sv("g", { class: w.kind === "spot" ? "pin" : "city", tabindex: 0, role: "button" });
      if (w.kind === "city" && w.rings?.length) {
        g.append(sv("path", { class: "area", d: w.rings.map((r) => ringPath(r)).join(""), "vector-effect": "non-scaling-stroke", "fill-opacity": heat(s.count) }));
      }
      const r = w.kind === "spot" ? 4 + Math.min(4, s.count) : 6 + Math.min(4, s.count);
      const c = sv("circle", { class: "mark", cx: x, cy: y, r: r * k, "vector-effect": "non-scaling-stroke" });
      c.dataset.r = r;
      if (w.kind === "spot") c.style.fillOpacity = heat(s.count + 2);
      g.append(c);
      (w.kind === "spot" ? pins : cities).append(g);
      g.setAttribute("aria-label", geoLabel(s));
      g.onkeydown = (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); geoPick(s); } };
      target = g;
    }
    target.dataset.spot = s.key;
    GEO.spotMap.set(s.key, s);
  }
  geoList(events);
}

const geoLabel = (s) => `${s.where.name}: ${s.events.map((e) => e.event).join("; ")}`;

function geoList(events) {
  const ol = $("geo-events");
  ol.textContent = "";
  const shown = GEO.place ? events.filter((e) => geoKey(e) === GEO.place) : events;
  $("geo-all").hidden = !GEO.place;
  $("geo-count").textContent = GEO.place ? (shown[0]?.where.name || "Events") : `Events (${events.length})`;
  for (const e of [...shown].sort((a, b) => b.count - a.count)) {
    const li = el("li"), b = el("button", undefined, "geo-item");
    b.type = "button";
    b.append(el("strong", e.event));
    b.append(el("small", `${e.where.name || "No place found"} · ${e.count} report${e.count === 1 ? "" : "s"} · ${e.topic}`));
    b.onclick = () => { geoFly(e); geoEvent(e); };
    b.onmouseenter = b.onfocus = () => geoLight(geoKey(e), true);
    b.onmouseleave = b.onblur = () => geoLight(geoKey(e), false);
    li.append(b); ol.append(li);
  }
  if (!shown.length) ol.append(el("li", GEO.data?.time ? "No events here." : "Nothing yet.", "hint"));
}

function geoKey(e) {
  const w = e.where || {};
  return !w.kind ? "" : w.kind === "country" ? "c:" + w.code : `${w.kind}:${w.lat},${w.lon}`;
}

function geoLight(key, on) {
  if (!key) return;
  for (const n of document.querySelectorAll(`#geo-svg [data-spot="${CSS.escape(key)}"]`)) n.classList.toggle("lit", on);
}

function geoPick(s) {
  if (s.events.length === 1) { geoEvent(s.events[0]); return; }
  GEO.place = s.key;
  geoList(geoShown());
}

function geoTip(ev, s) {
  const tip = $("geo-tip");
  if (!s) { tip.hidden = true; return; }
  tip.textContent = "";
  tip.append(el("strong", s.where.name), el("small", ` · ${KIND[s.where.kind]} · ${s.count} report${s.count === 1 ? "" : "s"}`));
  const ul = el("ul");
  for (const e of s.events.slice(0, 5)) ul.append(el("li", e.event));
  if (s.events.length > 5) ul.append(el("li", `and ${s.events.length - 5} more`));
  tip.append(ul);
  const box = $("geo-map").getBoundingClientRect();
  tip.hidden = false;
  const x = Math.min(ev.clientX - box.left + 14, box.width - tip.offsetWidth - 8);
  const y = Math.min(ev.clientY - box.top + 14, box.height - tip.offsetHeight - 8);
  tip.style.left = Math.max(8, x) + "px"; tip.style.top = Math.max(8, y) + "px";
}

function spotAt(target) {
  const n = target.closest?.("[data-spot]");
  return n ? GEO.spotMap?.get(n.dataset.spot) : null;
}

function geoSetup() {
  GEO.ready = true;
  const svg = $("geo-svg");
  let drag = null, moved = false;
  const toMap = (ev) => {
    const r = svg.getBoundingClientRect(), v = GEO.view;
    return [v.x + (ev.clientX - r.left) / r.width * v.w, v.y + (ev.clientY - r.top) / r.height * v.h];
  };
  svg.addEventListener("wheel", (ev) => {
    if (!GEO.view) return;
    ev.preventDefault();
    const [x, y] = toMap(ev);
    geoZoom(Math.min(2, Math.max(0.5, Math.exp(ev.deltaY * (ev.deltaMode ? 0.05 : 0.002)))), x, y);
  }, { passive: false });
  svg.addEventListener("pointerdown", (ev) => {
    if (!GEO.view || ev.button !== 0) return;
    drag = { x: ev.clientX, y: ev.clientY, v: { ...GEO.view } }; moved = false;
  });
  svg.addEventListener("pointermove", (ev) => {
    if (drag) {
      const r = svg.getBoundingClientRect(), dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { moved = true; svg.setPointerCapture(ev.pointerId); svg.classList.add("dragging"); }
      if (moved) {
        geoSetView({ ...drag.v, x: drag.v.x - dx / r.width * drag.v.w, y: drag.v.y - dy / r.height * drag.v.h });
        geoTip(ev, null);
        return;
      }
    }
    geoTip(ev, spotAt(ev.target));
  });
  const end = () => { drag = null; svg.classList.remove("dragging"); };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
  svg.addEventListener("pointerleave", () => geoTip(null, null));
  svg.addEventListener("click", (ev) => {
    if (moved) { moved = false; return; }
    const s = spotAt(ev.target);
    if (s) geoPick(s);
  });
  $("geo-in").onclick = () => geoZoom(0.6);
  $("geo-out").onclick = () => geoZoom(1 / 0.6);
  $("geo-home").onclick = () => geoSetView(FULL);
  new ResizeObserver(() => { if (GEO.view && !$("geo-page").hidden) geoSetView(GEO.view); }).observe($("geo-svg"));
  $("geo-all").onclick = () => { GEO.place = ""; geoList(geoShown()); };
  $("geo-update").onclick = async () => {
    try {
      const { job } = await api("/api/geonews/update", {});
      geoFollow(job);
    } catch (e) { $("geo-steps").textContent = e.message; }
  };
  $("geo-stop").onclick = () => { if (GEO.job) stopJob(GEO.job); };
  $("geo-ev-close").onclick = () => $("geo-event").close();
}

async function geoFollow(job) {
  GEO.job = job;
  $("geo-update").disabled = true; $("geo-stop").hidden = false;
  clearInterval(GEO.timer);
  GEO.timer = setInterval(() => { if (!$("geo-page").hidden && !document.hidden) api("/api/geonews").then((d) => { GEO.data = d; geoDraw(); }).catch(() => {}); }, 6000);
  try {
    await follow(job, (j) => { $("geo-steps").textContent = j.status === "waiting" ? "Waiting for another job to finish…" : j.steps.at(-1) || "Starting"; });
    $("geo-steps").textContent = "";
  } catch (e) { $("geo-steps").textContent = e.message; }
  clearInterval(GEO.timer);
  GEO.job = null;
  $("geo-update").disabled = false; $("geo-stop").hidden = true;
  geoLoad().catch(() => {});
}

// ---------- the event window

function geoLink(text, url) {
  const a = el("a", text);
  a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}

function geoField(parent, head, text, cls) {
  if (!text) return;
  const d = el("div", undefined, cls || "geo-field");
  d.append(el("h3", head), el("p", text));
  parent.append(d);
}

function geoEvent(e) {
  $("geo-ev-title").textContent = e.event;
  const body = $("geo-ev-body");
  body.textContent = "";
  const w = e.where || {};
  const first = e.first ? new Date(e.first * 1000).toLocaleString([], { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";
  body.append(el("p", [w.name ? `${w.name} (${KIND[w.kind].toLowerCase()})` : "No place found", `${e.count} report${e.count === 1 ? "" : "s"}`,
    e.topic, first && "first report " + first].filter(Boolean).join(" · "), "hint"));
  geoField(body, "What happened", e.summary);
  if (!e.read) body.append(el("p", "Based on the short texts in the news feeds.", "hint"));

  const who = el("div", undefined, "geo-who");
  geoField(who, "Affected the most", e.affected, "geo-card");
  geoField(who, "Gains the most", e.profits, "geo-card");
  geoField(who, "Loses the most", e.loses, "geo-card");
  body.append(who);

  body.append(el("h2", "How the media tell it"));
  if (e.media) {
    geoField(body, "How it is portrayed", e.portrayal);
    geoField(body, "General media consensus", e.consensus);
    geoField(body, "Leaning behind the consensus", e.leaning);
    body.append(el("p", "These are the AI's opinions.", "hint"));
  } else body.append(el("p", "Not compared yet. Update is still working on it.", "hint"));

  body.append(el("h2", `Reports (${e.count})`));
  for (const a of e.articles) {
    const d = el("details", undefined, "geo-art"), s = el("summary");
    s.append(el("strong", a.source + ": "), a.title);
    d.append(s);
    if (a.leaning) d.append(el("p", "Leaning of the publication (AI opinion): " + a.leaning));
    if (a.note) d.append(el("p", "Your note: " + a.note));
    if (a.writing) d.append(el("p", "How it is written (AI opinion): " + a.writing));
    if (!a.leaning && !a.writing) d.append(el("p", "Not compared yet.", "hint"));
    const p = el("p");
    p.append(geoLink("Open the article", a.url));
    d.append(p);
    body.append(d);
  }
  if (e.count > e.articles.length) body.append(el("p", `Showing ${e.articles.length} of ${e.count}.`, "hint"));

  body.append(el("h2", "Markets around the first report"));
  const m = el("div");
  const mb = el("button", "Check markets");
  mb.type = "button";
  mb.onclick = () => geoMarkets(e, m, mb);
  m.append(el("p", "Changes from 4 hours before the first report to 4 hours after it.", "hint"), mb);
  body.append(m);

  if (e.hashtags?.length) {
    body.append(el("h2", "Possible hashtags"));
    const tags = el("div", undefined, "chips");
    for (const t of e.hashtags) tags.append(geoLink("#" + t, "https://bsky.app/search?q=" + encodeURIComponent("#" + t)));
    body.append(tags, el("p", "The AI's guess at what people use, not measured. Links search Bluesky.", "hint"));
  }
  const dlg = $("geo-event");
  if (!dlg.open) dlg.showModal();
  body.scrollTop = 0;
}

async function geoMarkets(e, box, button) {
  button.disabled = true; button.textContent = "Checking…";
  try {
    const r = await api("/api/geonews/markets/" + e.id);
    box.textContent = "";
    if (r.error) { box.append(el("p", r.error, "hint")); return; }
    const t = el("table"), head = el("tr");
    for (const h of ["", "4 h before", "4 h after"]) head.append(el("th", h));
    t.append(head);
    const pct = (v) => {
      const td = el("td", v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(2) + "%");
      if (v) td.className = v > 0 ? "up" : "down";
      return td;
    };
    for (const x of r.moves) {
      const tr = el("tr");
      const name = el("td", x.name);
      if (x.big) { name.prepend(el("strong", "Big move: ")); tr.className = "geo-big"; }
      tr.append(name, pct(x.before), pct(x.after));
      t.append(tr);
    }
    const wrap = el("div", undefined, "table");
    wrap.append(t);
    const late = r.until - r.first < 4 * 3600 ? " The 4 hours after are not over yet." : "";
    box.append(wrap, el("p", "A move near the event does not prove the event caused it." + late, "hint"));
  } catch (err) {
    button.disabled = false; button.textContent = "Check markets";
    box.append(el("p", err.message, "error"));
  }
}
