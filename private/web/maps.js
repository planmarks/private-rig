"use strict";
// My Maps: your places, routes and areas on a dark offline map. The map viewer (MapLibre) loads the first time.
const mm = { lib: null, map: null, d: null, cur: "", edit: null, pins: [], handles: [], turn: 0, poll: 0, token: "", version: -1, filter: "", side: "list", closed: new Set(), lastGroup: "", findNo: 0, found: null, foundPop: null };
const MM_KIND = { place: "Place", route: "Route", zone: "Area" };

function mmScript(src) {
  return new Promise((ok, no) => {
    if (document.querySelector(`script[src="${src}"]`)) return ok();
    const s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = () => no(new Error("The map viewer did not load. Reload the page."));
    document.head.append(s);
  });
}
async function mmLib() {
  if (mm.lib) return mm.lib;
  const css = document.createElement("link");
  css.rel = "stylesheet"; css.href = "/maps/maplibre-gl.css";
  document.head.append(css);
  await mmScript("/maps/pmtiles.js");
  await mmScript("/maps/basemaps.js");
  const lib = await import("/maps/maplibre-gl.mjs");
  lib.setWorkerUrl(location.origin + "/maps/maplibre-gl-worker.mjs");
  mm.protocol = new pmtiles.Protocol();
  lib.addProtocol("pmtiles", mm.protocol.tile);
  mm.lib = lib;
  return lib;
}

const mmRound = (n) => Math.round(n * 1e6) / 1e6;
const mmKm = (k) => (k >= 10 ? Math.round(k) : k >= 1 ? k.toFixed(1) : (k * 1000).toFixed(0) / 1000) + " km";
const mmDist = (m) => (m >= 1000 ? (m / 1000).toFixed(m >= 10000 ? 0 : 1) + " km" : Math.round(m) + " m");
const mmTime = (min) => { if (min < 1) return "under 1 min"; const h = Math.floor(min / 60), m = Math.round(min % 60); return h ? `${h} h ${m} min` : `${m} min`; };
function mmBetween(a, b) {  // metres; a and b are [lon, lat]
  const r = Math.PI / 180, la1 = a[1] * r, la2 = b[1] * r, dl = (b[0] - a[0]) * r;
  const h = Math.sin((la2 - la1) / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dl / 2) ** 2;
  return 6371008.8 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}
function mmArea(pts) {  // square metres, roughly
  const r = Math.PI / 180, lat0 = pts.reduce((s, p) => s + p[1], 0) / pts.length * r;
  const xy = pts.map((p) => [p[0] * r * 6371008.8 * Math.cos(lat0), p[1] * r * 6371008.8]);
  let s = 0;
  for (let i = 0; i < xy.length; i++) { const [x1, y1] = xy[i], [x2, y2] = xy[(i + 1) % xy.length]; s += x1 * y2 - x2 * y1; }
  return Math.abs(s) / 2;
}
const mmAreaText = (a) => (a >= 1e6 ? (a / 1e6).toLocaleString("en-GB", { maximumFractionDigits: 2 }) + " km²" : a >= 1e4 ? (a / 1e4).toLocaleString("en-GB", { maximumFractionDigits: 2 }) + " ha" : Math.round(a).toLocaleString("en-GB") + " m²");
function mmCircle(lon, lat, radius, n = 72) {  // a circle on the earth as corners
  const r = Math.PI / 180, d = radius / 6371008.8, la = lat * r, lo = lon * r, out = [];
  for (let i = 0; i <= n; i++) {
    const b = (i / n) * 2 * Math.PI;
    const la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
    const lo2 = lo + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2));
    out.push([lo2 / r, Math.max(-85, Math.min(85, la2 / r))]);
  }
  return out;
}
function mmDetail(x) {
  if (x.kind === "place") return `${x.lat.toFixed(5)}, ${x.lon.toFixed(5)}`;
  if (x.kind === "route") return `${mm.d.modes[x.mode]}, ${mmKm(x.km)}` + (x.minutes ? `, ${mmTime(x.minutes)}` : "");
  if (x.shape === "circle") return `Circle, ${mmDist(x.radius)} radius, ${mmAreaText(Math.PI * x.radius ** 2)}`;
  return `${x.points.length} corners, ${mmAreaText(mmArea(x.points))}`;
}
const mmMap = () => mm.d.maps.find((m) => m.id === mm.cur) || mm.d.maps[0];
const mmItems = () => mmMap().items;
function mmHidden() {  // the groups not shown on the map; "" is everything in no group
  const m = mmMap();
  return new Set([...m.groups.filter((g) => g.hidden).map((g) => g.id), ...(m.loose_hidden ? [""] : [])]);
}

async function showMaps(note = "") {
  const box = $("maps");
  if (!box.firstChild) {
    const wrap = el("div", undefined, "mm"), left = el("div", undefined, "mm-left"), stage = el("div", undefined, "mm-stage");
    const top = el("aside", undefined, "panel mm-top"), side = el("aside", undefined, "panel mm-side");
    top.id = "mm-top"; side.id = "mm-side";
    top.setAttribute("aria-label", "Maps, adding and finding"); side.setAttribute("aria-label", "Groups and what is on the map");
    left.append(top, side);
    const m = el("div"); m.id = "mm-map";
    const hint = el("p", "", "mm-hint"); hint.id = "mm-hint"; hint.hidden = true;
    const empty = el("div", undefined, "mm-empty"); empty.id = "mm-empty"; empty.hidden = true;
    stage.append(m, mmFindBox(), hint, empty);
    wrap.append(left, stage);
    box.append(wrap);
  }
  [mm.d, mm.by] = await Promise.all([get("/api/maps"), topicsBy()]);
  if (!mm.d.maps.some((m) => m.id === mm.cur)) mm.cur = mm.d.maps[0].id;
  $("mm-empty").hidden = mm.d.map;
  if (!mm.d.map) {
    $("mm-empty").textContent = "";
    $("mm-empty").append(el("h2", "No map yet"), el("p", "My Maps keeps the map on this computer, so it works without internet. Choose a country in Map settings to download its map.", "hint"));
    mm.side = "countries";
  }
  if (mm.d.map) await mmEnsure();
  mmSide(note);
  if (mm.d.job.running) mmWatch();
}

async function mmEnsure() {
  const lib = await mmLib();
  if (mm.map && mm.version === mm.d.version && mm.token === token) { mm.map.resize(); mmDraw(); return; }
  mm.version = mm.d.version; mm.token = token;
  const url = `${location.origin}/api/maps/tiles?v=${mm.d.version}`;
  mm.protocol.add(new pmtiles.PMTiles(new pmtiles.FetchSource(url, new Headers({ Authorization: "Bearer " + token }))));
  const style = {
    version: 8, glyphs: location.origin + "/maps/fonts/{fontstack}/{range}.pbf", sprite: location.origin + "/maps/sprites/dark",
    sources: { protomaps: { type: "vector", url: "pmtiles://" + url, attribution: "© OpenStreetMap contributors, Protomaps" } },
    layers: basemaps.layers("protomaps", basemaps.namedFlavor("dark"), { lang: "en" }),
  };
  if (mm.map) { mm.map.setStyle(style); return; }
  const v = mm.d.view, b = mm.d.bounds;
  mm.map = new lib.Map({ container: "mm-map", style, attributionControl: { compact: true }, center: v ? [v.lon, v.lat] : [24.75, 59.44], zoom: v ? v.zoom : 6, maxPitch: 0, dragRotate: false });
  if (!v && b) mm.map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 20, animate: false });
  mm.map.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
  mm.map.addControl(new lib.ScaleControl({ unit: "metric" }), "bottom-left");
  mm.map.touchZoomRotate.disableRotation();
  mm.map.on("style.load", () => { mmLayers(); mmDraw(); });
  mm.map.on("click", mmClick);
  mm.map.on("mouseenter", "draft-alt", () => { if (mm.edit) mm.map.getCanvas().style.cursor = "pointer"; });
  mm.map.on("mouseleave", "draft-alt", () => { if (mm.edit) mm.map.getCanvas().style.cursor = "crosshair"; });
  for (const l of ["mine-fill", "mine-route"]) {
    mm.map.on("click", l, (e) => { if (!mm.edit && e.features.length) mmPopup(e.features[0].properties.id, e.lngLat); });
    mm.map.on("mouseenter", l, () => { if (!mm.edit) mm.map.getCanvas().style.cursor = "pointer"; });
    mm.map.on("mouseleave", l, () => { mm.map.getCanvas().style.cursor = ""; });
  }
  let wait = 0;
  mm.map.on("moveend", () => {
    clearTimeout(wait);
    wait = setTimeout(() => { const c = mm.map.getCenter(); post("/api/maps/view", { lon: c.lng, lat: c.lat, zoom: mm.map.getZoom() }).catch(() => {}); }, 1500);
  });
}

function mmLayers() {
  const m = mm.map, empty = { type: "FeatureCollection", features: [] };
  for (const s of ["mine", "draft"]) if (!m.getSource(s)) m.addSource(s, { type: "geojson", data: empty });
  const poly = ["==", ["geometry-type"], "Polygon"], line = ["==", ["geometry-type"], "LineString"];
  const add = (l) => { if (!m.getLayer(l.id)) m.addLayer(l); };
  add({ id: "mine-fill", type: "fill", source: "mine", filter: poly, paint: { "fill-color": ["get", "color"], "fill-opacity": 0.22 } });
  add({ id: "mine-edge", type: "line", source: "mine", filter: poly, paint: { "line-color": ["get", "color"], "line-width": 2 } });
  add({ id: "mine-casing", type: "line", source: "mine", filter: line, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#0b0d12", "line-width": 8, "line-opacity": 0.8 } });
  add({ id: "mine-route", type: "line", source: "mine", filter: line, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": ["get", "color"], "line-width": 5 } });
  add({ id: "draft-fill", type: "fill", source: "draft", filter: poly, paint: { "fill-color": ["get", "color"], "fill-opacity": 0.3 } });
  add({ id: "draft-alt", type: "line", source: "draft", filter: ["==", ["get", "alt"], true], layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ["get", "color"], "line-width": 6, "line-opacity": 0.55 } });
  add({ id: "draft-line", type: "line", source: "draft", filter: ["!=", ["get", "alt"], true], layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ["get", "color"], "line-width": ["case", ["==", ["get", "guess"], true], 3, 5], "line-dasharray": ["case", ["==", ["get", "guess"], true], ["literal", [2, 2]], ["literal", [1, 0]]] } });
}

function mmFeature(x, extra = {}) {
  const props = { id: x.id, color: x.color, ...extra };
  if (x.kind === "route") return x.line && x.line.length > 1 ? { type: "Feature", properties: props, geometry: { type: "LineString", coordinates: x.line } } : null;
  if (x.kind === "zone") {
    if (x.shape === "circle") return x.radius ? { type: "Feature", properties: props, geometry: { type: "Polygon", coordinates: [mmCircle(x.lon, x.lat, x.radius)] } } : null;
    if (x.points.length >= 3) return { type: "Feature", properties: props, geometry: { type: "Polygon", coordinates: [[...x.points, x.points[0]]] } };
    if (x.points.length === 2) return { type: "Feature", properties: { ...props, guess: true }, geometry: { type: "LineString", coordinates: x.points } };
  }
  return null;
}

function mmDraw() {
  if (!mm.map || !mm.map.getSource("mine")) return;
  const skip = mm.edit && mm.edit.x.id, off = mmHidden(), items = mmItems().filter((x) => x.id !== skip && !off.has(x.group || ""));
  mm.map.getSource("mine").setData({ type: "FeatureCollection", features: items.map((x) => mmFeature(x)).filter(Boolean) });
  for (const p of mm.pins) p.remove();
  mm.pins = items.filter((x) => x.kind === "place").map((x) => {
    const e = mmPinEl(x);
    e.onclick = (ev) => { ev.stopPropagation(); if (!mm.edit) mmPopup(x.id, [x.lon, x.lat]); };
    return new mm.lib.Marker({ element: e, anchor: "bottom" }).setLngLat([x.lon, x.lat]).addTo(mm.map);
  });
  mmDraft();
}
function mmPinEl(x) {
  const e = el("button", undefined, "mm-pin");
  e.type = "button"; e.style.setProperty("--c", x.color);
  e.append(el("span", "", "mm-pin-shape"), el("span", x.icon, "mm-pin-icon"));
  e.setAttribute("aria-label", x.name); e.title = x.name;
  return e;
}

function mmPopup(id, at) {
  const x = mmItems().find((y) => y.id === id);
  if (!x) return;
  const d = el("div", undefined, "mm-pop");
  d.append(el("strong", x.name), el("small", mmDetail(x)));
  if (x.note) d.append(el("p", x.note));
  const t = el("div", undefined, "tools");
  const pop = new mm.lib.Popup({ offset: x.kind === "place" ? 30 : 8, maxWidth: "280px" });
  t.append(btn("Edit", () => { pop.remove(); mmEdit(x); }, "main"),
    btn("Topics", act(async () => { if (await chooseTopics(`map:${mm.cur}/${x.id}`, x.name)) { mm.by = await topicsBy(); if (!mm.edit) mmSide(); } })));
  d.append(t);
  pop.setLngLat(at).setDOMContent(d).addTo(mm.map);
}

function mmFit(x) {
  if (!mm.map) return;
  if (x.kind === "place") { mm.map.flyTo({ center: [x.lon, x.lat], zoom: Math.max(mm.map.getZoom(), 14) }); return; }
  const f = mmFeature(x);
  if (!f) return;
  const pts = f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : f.geometry.coordinates;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  mm.map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 60, maxZoom: 16 });
}

// ---------- the side panel: your maps and what is on them, the editor, or the countries

function mmSide(note = "") {
  // upper part: which map, adding, finding and the settings; lower part: the groups and what is in them.
  // While adding, editing or in Map settings, the lower part holds that and the upper part is hidden.
  const s = $("mm-side"), top = $("mm-top");
  s.textContent = ""; top.textContent = "";
  const msg = el("p", note);
  msg.id = "mm-msg"; msg.setAttribute("role", "status");
  top.hidden = mm.side === "countries" || !!mm.edit;
  if (mm.side === "countries") { mmCountries(s, msg); return; }
  if (mm.edit) { mmEditor(s, msg); return; }
  const head = el("div", undefined, "mm-row");
  const pick = el("select");
  pick.setAttribute("aria-label", "Map");
  for (const m of mm.d.maps) { const o = el("option", `${m.name} (${m.items.length})`); o.value = m.id; pick.append(o); }
  pick.value = mm.cur;
  pick.onchange = () => { mm.cur = pick.value; mm.filter = ""; mmDraw(); mmSide(); };
  const more = btn("⋯", () => { menu.hidden = !menu.hidden; }, "mm-icon");
  more.setAttribute("aria-label", "Map choices"); more.title = "New, rename or delete a map";
  head.append(pick, more);
  const menu = el("div", undefined, "tools"); menu.hidden = true;
  menu.append(btn("New map", act(mmNewMap)), btn("Rename", act(mmRename)), btn("Topics of this map", act(async () => { if (await chooseTopics("map:" + mm.cur, mmMap().name)) mm.by = await topicsBy(); })), btn("Delete map", act(mmDeleteMap), "danger"));
  const add = el("div", undefined, "mm-add");
  add.setAttribute("role", "group"); add.setAttribute("aria-label", "Add to the map");
  for (const [label, x] of [["📍 Place", { kind: "place" }], ["🛣️ Route", { kind: "route", mode: "auto", stops: [] }], ["⬠ Area", { kind: "zone", shape: "polygon", points: [] }], ["◯ Circle", { kind: "zone", shape: "circle" }]])
    add.append(btn(label, () => mmEdit(mmNew(x))));
  const f = el("input");
  f.type = "search"; f.placeholder = "Find on this map"; f.setAttribute("aria-label", "Find on this map"); f.value = mm.filter;
  f.oninput = () => { mm.filter = f.value; fill(); };
  const foot = el("div", undefined, "mm-foot");
  foot.append(btn("⚙ Map settings", () => { mm.side = "countries"; mmSide(); }));
  if (mm.d.routing) foot.append(el("small", "Road routes are off: " + mm.d.routing, "hint"));
  top.append(head, menu, add, f, foot, msg);
  if (!mm.d.map) msg.textContent = "Download a map first, in Map settings.";
  const m = mmMap(), items = mmItems(), list = el("div", undefined, "mm-list");
  const gh = el("div", undefined, "mm-ghead"), gt = el("div", undefined, "mm-gtools");
  const keys = () => [...m.groups.map((g) => g.id), ...(items.some((x) => !x.group) ? ["-"] : [])];
  const fold = btn("", () => {
    const all = keys().every((k) => mm.closed.has(k));
    for (const k of keys()) if (all) mm.closed.delete(k); else mm.closed.add(k);
    fill();
  }, "small");
  fold.id = "mm-fold";
  gt.append(fold, btn("+ New group", act(async () => { if (await mmNewGroup()) mmSide(); }), "small"));
  gh.append(el("h3", "Groups"), gt);
  s.append(gh, list);
  const row = (x, off) => {
    const r = el("div", undefined, "mm-item" + (off ? " off" : "")), open = btn("", () => { mmFit(x); if (x.kind === "place" && !off) mmPopup(x.id, [x.lon, x.lat]); }, "mm-open");
    const mark = el("span", x.kind === "place" ? x.icon : "", "mm-mark " + x.kind + (x.shape === "circle" ? " circle" : ""));
    mark.style.setProperty("--c", x.color);
    const t = el("span");
    t.append(el("b", x.name), el("small", mmDetail(x)));
    open.append(mark, t);
    const tags = mm.by.get(`map:${mm.cur}/${x.id}`);
    if (tags) t.append(el("small", "🗂️ " + tags.join(", "), "topic-words"));
    r.append(open, btn("Edit", () => mmEdit(x)));
    return r;
  };
  const fill = () => {
    list.textContent = "";
    const all = keys().length > 0 && keys().every((k) => mm.closed.has(k));
    fold.textContent = all ? "Expand groups" : "Collapse groups";
    fold.hidden = !keys().length;
    const q = mm.filter.trim().toLowerCase(), hit = (x) => !q || (x.name + " " + x.note + " " + (mm.by.get(`map:${mm.cur}/${x.id}`) || []).join(" ")).toLowerCase().includes(q);
    if (!items.length && !m.groups.length) { list.append(el("p", "Nothing here yet. Add a place, a route or an area above, then click the map. Groups keep them in order, and each group can be shown or hidden.", "hint")); return; }
    if (q && !items.some(hit)) { list.append(el("p", "Nothing found.", "hint")); return; }
    for (const g of [...m.groups, { id: "", name: "Not in a group", hidden: m.loose_hidden }]) {
      const got = items.filter((x) => (x.group || "") === g.id && hit(x));
      if (!g.id && !got.length) continue;  // "Not in a group" only when something is
      if (q && !got.length) continue;
      const box = el("section", undefined, "mm-group" + (g.hidden ? " off" : "")), head = el("div", undefined, "mm-ghrow");
      const eye = el("input");
      eye.type = "checkbox"; eye.checked = !g.hidden; eye.title = g.hidden ? "Hidden on the map: click to show" : "Shown on the map: click to hide";
      eye.setAttribute("aria-label", `Show ${g.name} on the map`);
      eye.onchange = act(() => mmShow(g, eye.checked));
      const shut = mm.closed.has(g.id || "-") && !q;
      const name = btn("", () => { if (mm.closed.has(g.id || "-")) mm.closed.delete(g.id || "-"); else mm.closed.add(g.id || "-"); fill(); }, "mm-gname");
      name.setAttribute("aria-expanded", !shut);
      name.append(el("span", shut ? "▸" : "▾", "mm-caret"), el("b", g.name), el("small", ` ${items.filter((x) => (x.group || "") === g.id).length}`));
      head.append(eye, name);
      const menu = el("div", undefined, "tools mm-gmenu");
      menu.hidden = true;
      if (g.id) {
        const more = btn("⋯", () => { menu.hidden = !menu.hidden; }, "mm-icon");
        more.setAttribute("aria-label", `Choices for ${g.name}`);
        head.append(more);
        const at = m.groups.indexOf(g), up = btn("↑ Up", act(() => mmMoveGroup(g, -1))), down = btn("↓ Down", act(() => mmMoveGroup(g, 1)));
        up.disabled = at === 0; down.disabled = at === m.groups.length - 1;
        menu.append(btn("Rename", act(() => mmRenameGroup(g))), up, down, btn("Delete group", act(() => mmDeleteGroup(g)), "danger"));
      }
      box.append(head);
      if (g.id) box.append(menu);
      if (!shut) {
        for (const x of got) box.append(row(x, g.hidden));
        if (!got.length) box.append(el("p", "Empty. Choose this group when you add or edit something.", "hint"));
      }
      list.append(box);
    }
  };
  fill();
}

async function mmNewMap() {
  const n = await question({ title: "New map", label: "Name", value: "", ok: "Create" });
  if (!n) return;
  const m = await post("/api/maps/map", { name: n });
  mm.cur = m.id; await showMaps("Map created.");
}
async function mmRename() {
  const m = mm.d.maps.find((x) => x.id === mm.cur);
  const n = await question({ title: "Rename map", label: "Name", value: m.name, ok: "Rename" });
  if (!n || n === m.name) return;
  await post("/api/maps/map", { id: m.id, name: n }); await showMaps("Renamed.");
}
async function mmDeleteMap() {
  const m = mm.d.maps.find((x) => x.id === mm.cur);
  if (await question({ title: "Delete map", text: `Delete "${m.name}" and the ${m.items.length} things on it? This cannot be undone. Earlier versions of the My maps note keep a copy.`, ok: "Delete", danger: true }) !== "yes") return;
  await post("/api/maps/map/remove", { id: m.id }); mm.cur = ""; await showMaps("Map deleted.");
}

// ---------- search: addresses, streets, towns and named places from the countries on this computer, and your own things

function mmFindBox() {
  const box = el("div", undefined, "mm-find"), input = el("input"), list = el("div");
  input.type = "search"; input.id = "mm-q"; input.placeholder = "Search an address or place";
  input.setAttribute("aria-label", "Search an address or place");
  list.id = "mm-found";
  mmSearchBox(input, list, mmPick);
  box.append(input, list);
  return box;
}

// a search box with its list of results; stop: for a route stop, so only things with one spot are offered
function mmSearchBox(input, list, onPick, stop = false) {
  input.autocomplete = "off"; input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", list.id); input.setAttribute("aria-expanded", "false");
  list.classList.add("mm-found"); list.setAttribute("role", "listbox"); list.hidden = true;
  let wait = 0;
  const pick = (r) => { list.hidden = true; input.setAttribute("aria-expanded", "false"); onPick(r); };
  const find = (first) => mmFind(input, list, pick, first, stop);
  input.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => find(false), 250); });
  input.addEventListener("keydown", (e) => {
    const opts = [...list.querySelectorAll("[role=option]")], at = opts.findIndex((o) => o.classList.contains("on"));
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!opts.length || list.hidden) return;
      const n = (at + (e.key === "ArrowDown" ? 1 : -1) + opts.length) % opts.length;
      opts.forEach((o, i) => o.classList.toggle("on", i === n));
      opts[n].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { e.preventDefault(); clearTimeout(wait); if (opts.length && !list.hidden) opts[Math.max(0, at)].click(); else find(true); }
    else if (e.key === "Escape") { list.hidden = true; input.setAttribute("aria-expanded", "false"); }
  });
  input.addEventListener("focus", () => { if (list.childElementCount && input.value.trim()) { list.hidden = false; input.setAttribute("aria-expanded", "true"); } });
}
document.addEventListener("click", (e) => {  // a click elsewhere closes the open result lists
  for (const l of document.querySelectorAll(".mm-found")) if (!l.hidden && !l.parentElement.contains(e.target)) {
    l.hidden = true;
    const i = l.parentElement.querySelector("[role=combobox]");
    if (i) i.setAttribute("aria-expanded", "false");
  }
});

async function mmFind(input, list, pick, pickFirst = false, stop = false) {
  const no = (list.no = (list.no || 0) + 1), q = input.value.trim();
  if (q.length < 2) { list.hidden = true; list.textContent = ""; return; }
  const got = [], c = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/.exec(q);
  if (c && Math.abs(+c[1]) <= 85 && Math.abs(+c[2]) <= 180) got.push({ name: `${(+c[1]).toFixed(5)}, ${(+c[2]).toFixed(5)}`, detail: "Coordinates (latitude, longitude)", kind: "coords", lat: +c[1], lon: +c[2] });
  const low = q.toLowerCase(), names = Object.fromEntries(mmMap().groups.map((g) => [g.id, g.name]));
  for (const x of mmItems()) if (x.name.toLowerCase().includes(low) && got.length < 6 && (!stop || x.lon !== undefined))
    got.push({ name: x.name, detail: "On your map" + (x.group ? ", " + names[x.group] : ""), kind: "mine", item: x, lon: x.lon, lat: x.lat });
  let why = "";
  try {
    const at = mm.map ? mm.map.getCenter() : null;
    const r = await get("/api/maps/search", at ? { q, lon: at.lng, lat: at.lat } : { q });
    got.push(...r.results); why = r.why;
  } catch (e) { why = e.message; }
  if (no !== list.no || !list.isConnected) return;
  list.textContent = "";
  const icon = { place: "🏙️", street: "🛣️", address: "🏠", thing: "📌", coords: "🧭", mine: "⭐" };
  got.forEach((r, i) => {
    const b = btn("", () => pick(r), "mm-opt" + (i === 0 ? " on" : ""));
    b.setAttribute("role", "option");
    const t = el("span");
    t.append(el("b", r.name), el("small", r.detail || ""));
    b.append(el("span", r.kind === "mine" && r.item.kind === "place" ? r.item.icon : icon[r.kind] || "📍", "mm-opt-icon"), t);
    list.append(b);
  });
  if (!got.length) list.append(el("p", why || "Nothing found. Try fewer words, or the town's name.", "hint"));
  else if (why && !got.some((r) => !["mine", "coords"].includes(r.kind))) list.append(el("p", why, "hint"));
  list.hidden = false; input.setAttribute("aria-expanded", "true");
  if (pickFirst && got.length) pick(got[0]);
}

function mmFoundOff() {
  if (mm.found) { mm.found.remove(); mm.found = null; }
  if (mm.foundPop) { mm.foundPop.remove(); mm.foundPop = null; }
}

function mmPick(r) {
  if (!mm.map || (r.item && mm.edit && r.item.lon === undefined)) return;
  if (r.item && mm.edit && r.item.lon !== undefined) r = { ...r, lon: r.item.lon, lat: r.item.lat, kind: "address" };  // your own place as a stop
  if (r.item && !mm.edit) { mmFit(r.item); if (r.item.kind === "place" && !mmHidden().has(r.item.group || "")) mmPopup(r.item.id, [r.item.lon, r.item.lat]); return; }
  const at = [r.lon, r.lat], zoom = r.kind === "place" ? (/City|Town/.test(r.detail) ? 12 : 14) : r.kind === "street" ? 16 : 17;
  mm.map.flyTo({ center: at, zoom: Math.max(zoom, r.kind === "place" ? 0 : mm.map.getZoom()) });
  if (mm.edit) {  // while drawing, what was found goes into the drawing
    const x = mm.edit.x, p = [mmRound(r.lon), mmRound(r.lat)];
    if (x.kind === "place") { x.lon = p[0]; x.lat = p[1]; if (!x.name) x.name = r.name; }
    else if (x.kind === "route") mmPutStop(p[0], p[1], r.name);
    else if (x.shape === "circle") { x.lon = p[0]; x.lat = p[1]; if (!x.radius) x.radius = 300; }
    else x.points.push(p);
    mmDraft(); mmSide();
    return;
  }
  mmFoundOff();
  const e = el("div", undefined, "mm-hit");
  mm.found = new mm.lib.Marker({ element: e }).setLngLat(at).addTo(mm.map);
  const d = el("div", undefined, "mm-pop"), t = el("div", undefined, "tools");
  d.append(el("strong", r.name), el("small", r.detail || ""));
  t.append(btn("Save as place", () => mmEdit(mmNew({ kind: "place", name: r.name.slice(0, 120), note: r.kind === "coords" ? "" : r.detail || "", lon: mmRound(r.lon), lat: mmRound(r.lat) })), "main"),
    btn("Route from here", () => mmEdit(mmNew({ kind: "route", mode: "auto", stops: [{ lon: mmRound(r.lon), lat: mmRound(r.lat), name: r.name.slice(0, 80) }] }))));
  d.append(t);
  mm.foundPop = new mm.lib.Popup({ offset: 14, maxWidth: "280px" }).setLngLat(at).setDOMContent(d).addTo(mm.map);
}

// ---------- groups: each can be shown or hidden on the map

async function mmShow(g, shown) {
  await post("/api/maps/group/show", { map: mm.cur, id: g.id, shown });
  if (g.id) g.hidden = !shown; else mmMap().loose_hidden = !shown;
  mmDraw(); mmSide();
}
async function mmNewGroup() {
  const n = await question({ title: "New group", label: "Name", value: "", ok: "Create" });
  if (!n) return null;
  const g = await post("/api/maps/group", { map: mm.cur, name: n });
  mmMap().groups.push(g);
  return g;
}
async function mmRenameGroup(g) {
  const n = await question({ title: "Rename group", label: "Name", value: g.name, ok: "Rename" });
  if (!n || n === g.name) return;
  const got = await post("/api/maps/group", { map: mm.cur, id: g.id, name: n });
  g.name = got.name; mmSide();
}
async function mmMoveGroup(g, step) {
  await post("/api/maps/group/move", { map: mm.cur, id: g.id, step });
  const gs = mmMap().groups, at = gs.indexOf(g), to = at + step;
  if (to >= 0 && to < gs.length) [gs[at], gs[to]] = [gs[to], gs[at]];
  mmSide();
}
async function mmDeleteGroup(g) {
  const n = mmItems().filter((x) => x.group === g.id).length;
  if (await question({ title: "Delete group", text: `Delete the group "${g.name}"?` + (n ? ` The ${n} things in it stay on the map, in no group.` : ""), ok: "Delete", danger: true }) !== "yes") return;
  await post("/api/maps/group/remove", { map: mm.cur, id: g.id });
  const m = mmMap();
  m.groups = m.groups.filter((y) => y !== g);
  for (const x of m.items) if (x.group === g.id) x.group = "";
  if (mm.lastGroup === g.id) mm.lastGroup = "";
  mmDraw(); mmSide("Group deleted.");
}

// ---------- adding and changing a place, route or area

function mmNew(x) {  // a new place, route or area, before it is on the map
  return { id: "", name: "", note: "", group: mmMap().groups.some((g) => g.id === mm.lastGroup) ? mm.lastGroup : "",
    color: x.kind === "route" ? "#3b82f6" : x.kind === "zone" ? "#22c55e" : "#ef4444", icon: "📍", ...x };
}

function mmEdit(x) {
  mmFoundOff();
  if (!mm.d.map) { mm.side = "countries"; mmSide("Download a map first."); return; }
  mm.edit = { x: JSON.parse(JSON.stringify(x)), busy: 0, info: x.kind === "route" && x.id ? { km: x.km, minutes: x.minutes, steps: x.steps } : null, options: null, slot: -1 };
  const y = mm.edit.x;
  if (y.kind === "route") {
    if (x.id) y.line = x.line;
    y.choice = y.choice || 0;
    while (y.stops.length < 2) y.stops.push({});  // the start and the destination, to search or click
    mm.edit.slot = y.stops.findIndex((t) => t.lon === undefined);
  }
  mmDraw(); mmSide();
  if (x.id) mmFit(x);
  if (y.kind === "route" && x.id && y.mode !== "line") mmRoute(true);  // the other ways, to choose from
  else if (y.kind === "route" && !x.id) { const f = $("mm-stop-" + Math.max(0, mm.edit.slot)); if (f) f.focus(); }
}

// ---------- route stops: each can be searched or clicked on the map; empty ones are not sent
const mmLetter = (i) => String.fromCharCode(65 + Math.min(i, 25));
const mmFull = (x) => x.stops.filter((t) => t.lon !== undefined);
const mmStopText = (t) => (t.lon === undefined ? "" : t.name || `${t.lat.toFixed(5)}, ${t.lon.toFixed(5)}`);
function mmPutStop(lon, lat, name = "") {  // into the chosen empty stop, the first empty one, or at the end
  const st = mm.edit.x.stops;
  let i = mm.edit.slot;
  if (!(i >= 0 && i < st.length && st[i].lon === undefined)) i = st.findIndex((t) => t.lon === undefined);
  if (i < 0) { if (st.length >= 25) return; st.push({}); i = st.length - 1; }
  st[i] = { lon: mmRound(lon), lat: mmRound(lat), name: (name || "").slice(0, 80) };
  mm.edit.slot = st.findIndex((t) => t.lon === undefined);
  mmRoute();
}
function mmFitStops() {
  const f = mmFull(mm.edit.x);
  if (f.length === 1) mm.map.flyTo({ center: [f[0].lon, f[0].lat], zoom: Math.max(mm.map.getZoom(), 14) });
  else if (f.length > 1) {
    const xs = f.map((t) => t.lon), ys = f.map((t) => t.lat);
    mm.map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 80, maxZoom: 16 });
  }
}
function mmChoose(i) {  // one of the route options
  const o = mm.edit && mm.edit.options && mm.edit.options[i];
  if (!o) return;
  mm.edit.x.choice = i; mm.edit.x.line = o.line; mm.edit.info = o;
  mmDraft(); mmRouteInfo();
}
function mmStop() {
  mm.edit = null;
  for (const h of mm.handles) h.remove();
  mm.handles = [];
  $("mm-hint").hidden = true;
  if (mm.map) mm.map.getCanvas().style.cursor = "";
  mmDraw(); mmSide();
}

function mmHint() {
  const x = mm.edit.x, h = $("mm-hint");
  h.textContent = x.kind === "place" ? (x.lon === undefined ? "Click the map where the place is." : "Drag the pin to move it.")
    : x.kind === "route" ? (mmFull(x).length < 2 ? "Search an address for each stop, or click the map." : "Click the map to add a stop. Drag a stop to move it."
      + ((mm.edit.options || []).length > 1 ? " Click a grey line to take that way." : ""))
    : x.shape === "circle" ? (x.lon === undefined ? "Click the middle of the circle." : "Click or drag the edge handle to set the size.")
    : x.points.length < 3 ? "Click the map for each corner of the area." : "Click to add corners. Drag a corner to move it.";
  h.hidden = false;
  mm.map.getCanvas().style.cursor = "crosshair";
}

function mmClick(e) {
  if (!mm.edit) return;
  const x = mm.edit.x, p = [mmRound(e.lngLat.lng), mmRound(e.lngLat.lat)];
  if (x.kind === "place") { x.lon = p[0]; x.lat = p[1]; }
  else if (x.kind === "route") {
    const pt = e.point, alt = mm.map.getLayer("draft-alt") ? mm.map.queryRenderedFeatures([[pt.x - 6, pt.y - 6], [pt.x + 6, pt.y + 6]], { layers: ["draft-alt"] }) : [];
    if (alt.length) { mmChoose(alt[0].properties.choice); mmHint(); return; }
    mmPutStop(p[0], p[1]);
  }
  else if (x.shape === "circle") { if (x.lon === undefined) { x.lon = p[0]; x.lat = p[1]; x.radius = Math.round(200 * 2 ** (14 - mm.map.getZoom())); } else x.radius = Math.max(1, Math.round(mmBetween([x.lon, x.lat], p))); }
  else { if (x.points.length >= 500) return; x.points.push(p); }
  mmDraft(); mmSide();
}

function mmHandle(at, label, moved, cls = "") {
  const e = el("div", label, "mm-handle " + cls);
  const h = new mm.lib.Marker({ element: e, draggable: true }).setLngLat(at).addTo(mm.map);
  h.on("dragend", () => { const l = h.getLngLat(); moved([mmRound(l.lng), mmRound(l.lat)]); mmDraft(); mmSide(); });
  e.addEventListener("click", (ev) => ev.stopPropagation());
  return h;
}

function mmDraft() {
  if (!mm.map || !mm.map.getSource("draft")) return;
  for (const h of mm.handles) h.remove();
  mm.handles = [];
  if (!mm.edit) { mm.map.getSource("draft").setData({ type: "FeatureCollection", features: [] }); return; }
  const x = mm.edit.x, feats = [];
  if (x.kind === "place" && x.lon !== undefined) {
    const e = mmPinEl(x), h = new mm.lib.Marker({ element: e, anchor: "bottom", draggable: true }).setLngLat([x.lon, x.lat]).addTo(mm.map);
    h.on("dragend", () => { const l = h.getLngLat(); x.lon = mmRound(l.lng); x.lat = mmRound(l.lat); mmSide(); });
    mm.handles.push(h);
  } else if (x.kind === "route") {
    x.stops.forEach((s, i) => { if (s.lon !== undefined) mm.handles.push(mmHandle([s.lon, s.lat], mmLetter(i), (p) => { s.lon = p[0]; s.lat = p[1]; s.name = ""; mmRoute(); })); });
    (mm.edit.options || []).forEach((o, i) => {  // the other ways, grey, under the chosen one
      if (i !== x.choice && o.line.length > 1) feats.push({ type: "Feature", properties: { alt: true, choice: i, color: "#8b93a3" }, geometry: { type: "LineString", coordinates: o.line } });
    });
    const f = mmFeature({ ...x, line: x.line && x.line.length > 1 ? x.line : mmFull(x).map((s) => [s.lon, s.lat]) }, { guess: !(x.line && x.line.length > 1) || mm.edit.busy > 0 });
    if (f) feats.push(f);
  } else if (x.kind === "zone" && x.shape === "circle" && x.lon !== undefined) {
    mm.handles.push(mmHandle([x.lon, x.lat], "", (p) => { x.lon = p[0]; x.lat = p[1]; }, "mid"));
    const edge = mmCircle(x.lon, x.lat, x.radius, 4)[1];
    mm.handles.push(mmHandle(edge, "", (p) => { x.radius = Math.max(1, Math.round(mmBetween([x.lon, x.lat], p))); }, "edge"));
    feats.push(mmFeature(x));
  } else if (x.kind === "zone" && x.shape === "polygon") {
    x.points.forEach((p, i) => mm.handles.push(mmHandle(p, "", (q) => { x.points[i] = q; }, "corner")));
    const f = mmFeature(x);
    if (f) feats.push(f);
  }
  mm.map.getSource("draft").setData({ type: "FeatureCollection", features: feats.filter(Boolean) });
  mmHint();
}

async function mmRoute(keep = false) {  // keep: the same stops, only the options are wanted
  const x = mm.edit.x, no = ++mm.turn, full = mmFull(x);
  if (!keep) { x.choice = 0; x.line = null; mm.edit.info = null; mm.edit.options = null; }
  mm.edit.error = "";
  if (full.length < 2) { mmRouteInfo(); return; }
  mm.edit.busy++;
  mmRouteInfo();
  try {
    const r = await post("/api/maps/route", { stops: full, mode: x.mode });
    if (no !== mm.turn || !mm.edit || mm.edit.x !== x) return;
    mm.edit.options = r.options;
    x.choice = Math.max(0, Math.min(x.choice || 0, r.options.length - 1));
    const o = r.options[x.choice];
    if (o) { x.line = o.line; mm.edit.info = o; }
  } catch (e) { if (no === mm.turn && mm.edit) mm.edit.error = e.message; }
  finally { if (mm.edit) mm.edit.busy--; }
  if (mm.edit && mm.edit.x === x) { mmDraft(); mmRouteInfo(); }
}

function mmReady() {
  const x = mm.edit.x;
  return x.kind === "place" ? x.lon !== undefined : x.kind === "route" ? mmFull(x).length >= 2 && !mm.edit.busy && (x.mode === "line" || !mm.edit.error)
    : x.shape === "circle" ? x.lon !== undefined : x.points.length >= 3;
}

function mmRouteInfo() {  // the length, the time, the options and the directions; changes without redrawing the stops
  const s = $("mm-route-info");
  if (!s || !mm.edit) return;
  const x = mm.edit.x, info = mm.edit.info, opts = mm.edit.options || [], at = x.choice || 0;
  s.textContent = "";
  if (mm.edit.busy) s.append(el("p", "Working out the route…", "hint"));
  else if (mm.edit.error) s.append(el("p", mm.edit.error, "error"));
  else if (info && info.km) {
    if (opts.length > 1) {
      const best = Math.min(...opts.map((o) => o.minutes));
      const nav = el("div", undefined, "mm-optnav");
      const prev = btn("‹", () => mmChoose((at - 1 + opts.length) % opts.length), "mm-icon"), next = btn("›", () => mmChoose((at + 1) % opts.length), "mm-icon");
      prev.setAttribute("aria-label", "Previous route option"); next.setAttribute("aria-label", "Next route option");
      const now = el("span", undefined, "mm-optnow");
      now.setAttribute("aria-live", "polite");
      now.append(el("b", `Route ${at + 1} of ${opts.length}`), el("small", mmKm(info.km) + (info.minutes ? `, about ${mmTime(info.minutes)}` : "")));
      nav.append(prev, now, next);
      const list = el("div", undefined, "mm-optlist");
      list.setAttribute("role", "group"); list.setAttribute("aria-label", "Route options");
      opts.forEach((o, i) => {
        const b = btn("", () => mmChoose(i), "mm-optbtn"), more = o.minutes - best;
        b.setAttribute("aria-pressed", i === at);
        b.append(el("b", mmTime(o.minutes)), el("small", mmKm(o.km) + (more < 1 ? (i === opts.findIndex((y) => y.minutes === best) ? ", fastest" : ", about the same") : `, ${mmTime(more)} slower`)));
        list.append(b);
      });
      s.append(nav, list);
    } else s.append(el("p", mmKm(info.km) + (info.minutes ? `, about ${mmTime(info.minutes)}` : ""), "mm-sum"));
    if (info.steps && info.steps.length) {
      const d = el("details"), ol = el("ol", undefined, "mm-steps");
      d.append(el("summary", `Directions (${info.steps.length} steps)`));
      for (const st of info.steps) { const li = el("li", st.text); if (st.km) li.append(el("small", " " + mmKm(st.km))); ol.append(li); }
      d.append(ol); s.append(d);
    }
  }
  if (mmFull(x).length > 2 && x.mode !== "line" && !mm.edit.busy && !mm.edit.error) s.append(el("p", "Other ways to go are offered only between two stops.", "hint"));
  const save = $("mm-save");
  if (save) save.disabled = !mmReady();
  if (mm.map) mmHint();
}

function mmEditor(s, msg) {
  const x = mm.edit.x, what = x.kind === "zone" ? (x.shape === "circle" ? "circle" : "area") : MM_KIND[x.kind].toLowerCase();
  s.append(el("h2", (x.id ? "Edit " : "New ") + what));
  const name = el("input"); name.maxLength = 120; name.value = x.name; name.placeholder = "Name"; name.setAttribute("aria-label", "Name");
  name.oninput = () => { x.name = name.value; };
  const note = el("textarea"); note.rows = 2; note.maxLength = 2000; note.value = x.note; note.placeholder = "Note"; note.setAttribute("aria-label", "Note");
  note.oninput = () => { x.note = note.value; };
  s.append(name, note);
  const grp = el("select");
  grp.id = "mm-group";
  const fillGroups = () => {
    grp.textContent = "";
    for (const [v, t] of [["", "No group"], ...mmMap().groups.map((g) => [g.id, g.name + (g.hidden ? " (hidden)" : "")]), ["+", "New group…"]]) { const o = el("option", t); o.value = v; grp.append(o); }
    grp.value = x.group || "";
  };
  fillGroups();
  grp.onchange = act(async () => {
    if (grp.value === "+") { const g = await mmNewGroup(); if (g) x.group = g.id; fillGroups(); return; }
    x.group = grp.value;
  });
  const gl = el("label", "Group"); gl.htmlFor = "mm-group";
  s.append(gl, grp);
  // colors
  const cs = el("div", undefined, "mm-colors");
  cs.setAttribute("role", "group"); cs.setAttribute("aria-label", "Color");
  for (const c of mm.d.colors) {
    const b = btn("", () => { x.color = c; mmDraft(); mmSide(); }, "mm-swatch");
    b.style.setProperty("--c", c); b.setAttribute("aria-label", c); b.setAttribute("aria-pressed", x.color === c);
    cs.append(b);
  }
  const own = el("input"); own.type = "color"; own.value = x.color; own.setAttribute("aria-label", "Your own color");
  own.onchange = () => { x.color = own.value; mmDraft(); mmSide(); };
  cs.append(own);
  s.append(el("label", "Color"), cs);
  if (x.kind === "place") {
    const ic = el("div", undefined, "mm-icons");
    ic.setAttribute("role", "group"); ic.setAttribute("aria-label", "Icon");
    for (const i of mm.d.icons) {
      const b = btn(i, () => { x.icon = i; mmDraft(); mmSide(); });
      b.setAttribute("aria-pressed", x.icon === i);
      ic.append(b);
    }
    s.append(el("label", "Icon"), ic);
    if (x.lon !== undefined) s.append(el("p", `${x.lat.toFixed(5)}, ${x.lon.toFixed(5)}`, "hint"));
  } else if (x.kind === "route") {
    const mode = el("select");
    mode.setAttribute("aria-label", "How you travel");
    for (const [k, v] of Object.entries(mm.d.modes)) { const o = el("option", v); o.value = k; mode.append(o); }
    mode.value = x.mode;
    mode.onchange = () => { x.mode = mode.value; mmRoute(); mmSide(); };
    s.append(el("label", "How you travel"), mode);
    if (mm.d.routing && x.mode !== "line") s.append(el("p", mm.d.routing + " Straight lines work without it.", "hint"));
    const stops = el("div", undefined, "mm-stops"), last = x.stops.length - 1;
    stops.setAttribute("role", "group"); stops.setAttribute("aria-label", "Stops");
    x.stops.forEach((st, i) => {
      const row = el("div", undefined, "mm-stoprow"), find = el("div", undefined, "mm-stopfind"), n = el("input"), list = el("div");
      const what = i === 0 ? "Start" : i === last ? "Destination" : `Stop ${mmLetter(i)}`;
      n.type = "search"; n.id = `mm-stop-${i}`; list.id = `mm-stop-${i}-found`; n.maxLength = 200;
      n.value = mmStopText(st); n.placeholder = `${what}: search or click the map`; n.setAttribute("aria-label", what);
      n.addEventListener("focus", () => { mm.edit.slot = i; n.select(); });
      mmSearchBox(n, list, (r) => {
        x.stops[i] = { lon: mmRound(r.lon), lat: mmRound(r.lat), name: r.name.slice(0, 80) };
        mm.edit.slot = x.stops.findIndex((t) => t.lon === undefined);
        mmRoute(); mmDraft(); mmSide(); mmFitStops();
        const nx = mm.edit.slot >= 0 && $("mm-stop-" + mm.edit.slot);
        if (nx) nx.focus();
      }, true);
      find.append(n, list);
      const mark = el("span", mmLetter(i), "mm-letter" + (st.lon === undefined ? " empty" : ""));
      mark.style.setProperty("--c", x.color); mark.setAttribute("aria-hidden", "true");
      const up = btn("↑", () => { [x.stops[i - 1], x.stops[i]] = [x.stops[i], x.stops[i - 1]]; mmRoute(); mmDraft(); mmSide(); }, "mm-icon");
      up.disabled = i === 0; up.setAttribute("aria-label", `Move ${what} up`); up.title = "Move up";
      const rm = btn("×", () => { if (x.stops.length > 2) x.stops.splice(i, 1); else x.stops[i] = {}; mm.edit.slot = x.stops.findIndex((t) => t.lon === undefined); mmRoute(); mmDraft(); mmSide(); }, "mm-icon");
      rm.setAttribute("aria-label", x.stops.length > 2 ? `Remove ${what}` : `Clear ${what}`); rm.title = x.stops.length > 2 ? "Remove" : "Clear";
      row.append(mark, find, up, rm);
      stops.append(row);
    });
    const more = el("div", undefined, "tools mm-stoptools");
    const add = btn("+ Add stop", () => {
      x.stops.splice(last, 0, {});  // between the others and the destination
      mm.edit.slot = last; mmSide();
      const f = $("mm-stop-" + last); if (f) f.focus();
    });
    add.disabled = x.stops.length >= 25;
    const turn = btn("⇅ Reverse", () => { x.stops.reverse(); mm.edit.slot = x.stops.findIndex((t) => t.lon === undefined); mmRoute(); mmDraft(); mmSide(); });
    turn.disabled = mmFull(x).length < 2;
    more.append(add, turn);
    s.append(el("label", "Stops"), stops, more);
    const info = el("div"); info.id = "mm-route-info";
    s.append(info);
  } else if (x.shape === "circle") {
    if (x.lon !== undefined) {
      const r = el("input"); r.type = "number"; r.min = 1; r.max = 2000000; r.step = "any"; r.value = x.radius; r.id = "mm-radius";
      r.onchange = () => { const v = Number(r.value); if (v >= 1) { x.radius = v; mmDraft(); mmSide(); } };
      const l = el("label", "Radius in metres"); l.htmlFor = "mm-radius";
      s.append(l, r, el("p", `${mmAreaText(Math.PI * x.radius ** 2)} inside`, "hint"));
    }
  } else {
    if (x.points.length >= 3) s.append(el("p", `${x.points.length} corners, ${mmAreaText(mmArea(x.points))}`, "mm-sum"));
    if (x.points.length) s.append(btn("Remove last corner", () => { x.points.pop(); mmDraft(); mmSide(); }));
  }
  const t = el("div", undefined, "tools"), save = btn("Save", act(mmSave), "main");
  save.id = "mm-save"; save.disabled = !mmReady();
  t.append(save, btn("Cancel", mmStop));
  if (x.id) t.append(btn("Delete", act(mmDelete), "danger"));
  const who = el("select"), wl = el("label", "Origin");
  who.id = "mm-origin"; wl.htmlFor = who.id;
  for (const [v, n] of Object.entries(ORIGINS)) who.append(Object.assign(el("option", n), { value: v }));
  who.value = x.origin || "me"; x.origin = who.value;
  who.onchange = () => { x.origin = who.value; };
  s.append(wl, who, t, msg);
  if (x.id) s.append(linksBox(`map:${mm.cur}/${x.id}`, x.name || "this"));
  if (x.kind === "route") mmRouteInfo();
}

async function mmSave() {
  const x = mm.edit.x, m = $("mm-msg");
  if (m) { m.textContent = x.kind === "route" && x.mode !== "line" ? "Saving and working out the route…" : "Saving…"; m.className = ""; }
  try {
    const body = { ...x };
    delete body.line;
    if (x.kind === "route") body.stops = mmFull(x);
    const got = await post("/api/maps/item", { map: mm.cur, item: body });
    const items = mmItems(), at = items.findIndex((y) => y.id === got.id);
    if (at >= 0) items[at] = got; else items.push(got);
    mm.lastGroup = got.group;
    if (mm.closed.has(got.group || "-")) mm.closed.delete(got.group || "-");
    mm.by = await topicsBy();
    mmStop();
    const n = $("mm-msg");
    if (n) n.textContent = mmHidden().has(got.group) ? "Saved. Its group is hidden on the map: tick the group to show it." : "Saved.";
  } catch (e) { const n = $("mm-msg"); if (n) { n.textContent = e.message; n.className = "error"; } }
}
async function mmDelete() {
  const x = mm.edit.x;
  if (await question({ title: "Delete", text: `Delete "${x.name || MM_KIND[x.kind]}" from the map?`, ok: "Delete", danger: true }) !== "yes") return;
  await post("/api/maps/item/remove", { map: mm.cur, id: x.id });
  const items = mmItems();
  items.splice(items.findIndex((y) => y.id === x.id), 1);
  mmStop();
}

// ---------- countries: which maps and road data are on this computer

async function mmCountries(s, msg) {
  s.append(el("h2", "Map settings"));
  if (mm.d.map) s.append(btn("← Back to your maps", () => { mm.side = "list"; mmSide(); }));
  s.append(el("p", "The map and road data of each country are kept on this computer, so My Maps works without internet. The online check helper downloads them; your places and routes never leave this computer.", "hint"));
  const j = mm.d.job;
  if (j.running || j.error) {
    const box = el("div", undefined, "mm-job");
    if (j.running) {
      box.append(el("b", j.step));
      if (j.total) {
        const p = el("progress"); p.max = j.total; p.value = j.done;
        box.append(p, el("small", `${size(j.done)} of ${size(j.total)}`));
      } else box.append(el("small", `Working for ${Math.round((Date.now() / 1000 - j.started) / 60)} min. You can use My Space meanwhile.`));
    } else box.append(el("p", j.error, "error"));
    s.append(box);
  }
  const have = mm.d.regions.map((r) => r.id);
  s.append(el("h3", "On this computer"));
  if (!have.length) s.append(el("p", "Nothing yet.", "hint"));
  for (const r of mm.d.regions) {
    const row = el("div", undefined, "mm-item"), t = el("span");
    t.append(el("b", r.name), el("small", `Map ${size(r.map || 0)}` + (r.zoom < 15 ? ", less detail" : "") + (r.roads ? `, roads ${size(r.roads)}` : "") + (r.search ? ", address search" : "") + (r.from ? `, from ${r.from.slice(6, 8)}.${r.from.slice(4, 6)}.${r.from.slice(0, 4)}` : "")));
    const rm = btn("Remove", act(async () => {
      if (await question({ title: "Remove " + r.name, text: "Its map and road data are deleted from this computer. Your places stay.", ok: "Remove", danger: true }) !== "yes") return;
      await mmChange(have.filter((k) => k !== r.id));
    }), "danger");
    rm.disabled = j.running;
    row.append(t, rm);
    s.append(row);
  }
  if (mm.d.regions.some((r) => !r.search) && !/pyosmium/.test(mm.d.searching || "")) {
    const make = btn("Make address search", act(async () => { await mmChange(have); }), "main");
    make.disabled = j.running;
    s.append(el("p", "Address search is made from the road data already on this computer. It takes a few minutes.", "hint"), make);
  }
  if (have.length) {
    const again = btn("Update all to the newest map", act(async () => {
      if (await question({ title: "Update maps", text: "Everything is downloaded again from the newest map. Your places stay.", ok: "Update" }) !== "yes") return;
      await mmChange([]); await mmWait(); await mmChange(have);
    }));
    again.disabled = j.running;
    s.append(again);
  }
  s.append(el("h3", "Add a country or region"));
  const f = el("input");
  f.type = "search"; f.placeholder = "For example: Finland"; f.setAttribute("aria-label", "Find a country or region");
  const list = el("div", undefined, "mm-list");
  s.append(f, list, msg);
  if (!mm.catalog) mm.catalog = await get("/api/maps/regions");
  const fill = () => {
    list.textContent = "";
    const q = f.value.trim().toLowerCase();
    if (!q) { list.append(el("p", "Type a name to find it. Big countries take long to download and need a lot of disk space.", "hint")); return; }
    for (const r of mm.catalog.filter((c) => (c.name + " " + c.in).toLowerCase().includes(q)).slice(0, 30)) {
      const row = el("div", undefined, "mm-item"), t = el("span");
      t.append(el("b", r.name), el("small", (r.in ? r.in + ". " : "") + (r.roads ? "Map and road routes" : "Map only")));
      const b = btn(have.includes(r.id) ? "Added" : "Add", act(async () => { await mmChange([...have, r.id]); }), have.includes(r.id) ? "" : "main");
      b.disabled = have.includes(r.id) || j.running;
      row.append(t, b);
      list.append(row);
    }
  };
  f.oninput = fill;
  fill();
}
async function mmChange(want) {
  mm.d = { ...mm.d, ...(await post("/api/maps/regions", { regions: want })) };
  mmSide(); mmWatch();
}
function mmWait() {
  return new Promise((done) => {
    const t = setInterval(async () => { const st = await get("/api/maps/status").catch(() => null); if (st && !st.job.running) { clearInterval(t); mm.d = { ...mm.d, ...st }; done(); } }, 2000);
  });
}
function mmWatch() {
  clearTimeout(mm.poll);
  mm.poll = setTimeout(async () => {
    if (tab !== "maps") return;
    const st = await get("/api/maps/status").catch(() => null);
    if (!st) return;
    const was = mm.d.version;
    mm.d = { ...mm.d, ...st };
    if (st.job.running) { if (mm.side === "countries") mmSide(); mmWatch(); return; }
    if (st.version !== was || !st.map) await showMaps(st.job.error ? "" : "The maps are ready."); else if (mm.side === "countries") mmSide();
  }, 2000);
}
