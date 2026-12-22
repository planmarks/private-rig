"use strict";
// ---------- The map of topics: topics, their sub-topics, what is in them, and what is linked to what.
// Drawn on a canvas by this page itself, no library. Colour is the main topic, shape is the kind of thing.
const TM_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const TM_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
const TM_KIND = { topic: "Topic", file: "File", note: "Note", contact: "Person", map: "Place or map", library: "Library book", incognito: "Incognito finding", engineering: "Engineering project" };
const TM_EDGE = { sub: "Sub-topic of", in: "In the topic", link: "Linked files", mention: "Link in a text" };
const tm = { pick: "", only: "", bare: false, q: "", view: null, run: 0, places: new Map() };  // places: where things were, so the picture stays the same

function tmShape(c, kind, x, y, r) {
  const poly = (n, turn, k = 1) => { for (let i = 0; i < n; i++) { const a = turn + (i * 2 * Math.PI) / n; c[i ? "lineTo" : "moveTo"](x + Math.cos(a) * r * k, y + Math.sin(a) * r * k); } c.closePath(); };
  c.beginPath();
  if (kind === "file") c.roundRect(x - r * 0.85, y - r * 0.85, r * 1.7, r * 1.7, 2);
  else if (kind === "library") c.roundRect(x - r * 0.65, y - r, r * 1.3, r * 2, 1.5);
  else if (kind === "note") poly(3, -Math.PI / 2, 1.2);
  else if (kind === "map") poly(4, 0, 1.15);
  else if (kind === "engineering") poly(5, -Math.PI / 2, 1.1);
  else if (kind === "incognito") poly(6, 0, 1.05);
  else c.arc(x, y, r, 0, 7);
}
function tmLine(c, kind, k) {
  c.setLineDash(kind === "link" ? [7 / k, 4 / k] : kind === "mention" ? [2 / k, 4 / k] : []);
  c.lineWidth = (kind === "sub" ? 4 : kind === "link" ? 2 : 1.2) / k;
}

async function tpMap(p) {
  const me = ++tm.run, g = await get("/api/topics/map");
  const top = el("div", undefined, "tm-tools"), find = el("input"), only = el("select"), bare = el("input"), bl = el("label", undefined, "check");
  const stage = el("div", undefined, "tm-stage"), cv = el("canvas"), tip = el("div", undefined, "tm-tip"), zoom = el("div", undefined, "tm-zoom"), legend = el("div", undefined, "tm-legend"), info = el("div", undefined, "tm-info");
  const by = new Map(g.nodes.map((n) => [n.id, n])), dark = matchMedia("(prefers-color-scheme: dark)"), still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const rootOf = (id) => { let n = by.get(id); for (let i = 0; i < 50 && n?.parent && by.has(n.parent); i++) n = by.get(n.parent); return n?.id; };
  const roots = g.nodes.filter((n) => n.kind === "topic" && !by.has(n.parent)).sort((a, b) => a.name.localeCompare(b.name));
  for (const n of g.nodes) { n.root = n.kind === "topic" ? rootOf(n.id) : ""; n.near = []; }
  for (const e of g.edges) {
    e.a = by.get(e.a); e.b = by.get(e.b); e.a.near.push([e, e.b]); e.b.near.push([e, e.a]);
    if (e.kind === "in") { e.a.root = e.a.root || e.b.root; if (e.b.root !== e.a.root) e.a.shared = true; }
  }
  for (const n of g.nodes) n.r = n.kind === "topic" ? (n.id === n.root ? 17 : 12) + Math.min(10, Math.sqrt(n.near.length)) : 6;
  const colour = (n) => { const i = roots.findIndex((r) => r.id === n.root); return i >= 0 && i < 8 ? (dark.matches ? TM_DARK : TM_LIGHT)[i] : dark.matches ? "#8b94a3" : "#7d8796"; };
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

  find.type = "search"; find.placeholder = "Find in the map"; find.setAttribute("aria-label", "Find in the map"); find.value = tm.q;
  only.setAttribute("aria-label", "Which topic to show");
  only.append(Object.assign(el("option", "All topics"), { value: "" }), ...roots.map((r) => Object.assign(el("option", r.name), { value: r.id })));
  only.value = roots.some((r) => r.id === tm.only) ? tm.only : ""; tm.only = only.value;
  bare.type = "checkbox"; bare.checked = tm.bare; bl.append(bare, " Only topics");
  top.append(btn("New topic", () => tpNew(), "main"), find, only, bl, tpSwitch());
  cv.tabIndex = 0; cv.setAttribute("role", "img");
  cv.setAttribute("aria-label", `Map of ${g.nodes.filter((n) => n.kind === "topic").length} topics and ${g.edges.length} connections. The List shows the same topics as text. Arrow keys move the map, plus and minus zoom.`);
  tip.hidden = true; info.setAttribute("aria-live", "polite");
  stage.append(cv, zoom, tip);
  p.append(top, el("p", "Drag to move, use the wheel to zoom, and click something to see what it is connected to.", "hint"), stage, legend, info);
  if (g.left) p.append(el("p", `${g.left} more things are not drawn, to keep the map readable.`, "hint"));
  if (!g.nodes.length) { stage.replaceChildren(el("p", "No topics yet. Make one, and it shows here with what is in it.", "hint")); return; }

  // ---------- what is shown
  let nodes = [], edges = [];
  const pickShown = () => {
    nodes = g.nodes.filter((n) => (!tm.bare || n.kind === "topic") && (!tm.only || n.root === tm.only || n.near.some(([e, o]) => e.kind === "in" && o.root === tm.only)));
    const on = new Set(nodes);
    edges = g.edges.filter((e) => on.has(e.a) && on.has(e.b));
    if (tm.pick && ![...on].some((n) => n.id === tm.pick)) tm.pick = "";
  };

  // ---------- where things go: they push each other away, and connections pull
  const place = () => {
    const R = 90 + roots.length * 34;
    nodes.forEach((n, i) => {
      const was = tm.places.get(n.id);
      if (n.x !== undefined) return;
      if (was) { [n.x, n.y] = was; return; }
      const ri = Math.max(0, roots.findIndex((r) => r.id === n.root)), a = (ri / Math.max(1, roots.length)) * 2 * Math.PI, b = i * 2.399963, d = n.id === n.root ? 0 : 30 + 6 * Math.sqrt(i);
      n.x = (n.root ? Math.cos(a) * R : 0) + Math.cos(b) * d; n.y = (n.root ? Math.sin(a) * R : 0) + Math.sin(b) * d;
    });
    for (const n of nodes) { n.vx = 0; n.vy = 0; }
  };
  const step_ = (heat) => {
    const cell = 150, grid = new Map();
    for (const n of nodes) { const k = Math.floor(n.x / cell) + "," + Math.floor(n.y / cell); if (!grid.has(k)) grid.set(k, []); grid.get(k).push(n); }
    for (const n of nodes) {
      const gx = Math.floor(n.x / cell), gy = Math.floor(n.y / cell);
      for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const o of grid.get(gx + i + "," + (gy + j)) || []) {
        if (o === n) continue;
        let dx = n.x - o.x, dy = n.y - o.y, d = Math.hypot(dx, dy);
        if (!d) { dx = n.id < o.id ? 1 : -1; dy = 0.5; d = 1; }
        if (d > cell) continue;
        const want = n.r + o.r + (n.kind === "topic" && o.kind === "topic" ? 46 : 12), big = n.kind === "topic" || o.kind === "topic" ? 420 : 130;
        const f = (big / (d * d) + (d < want ? (want - d) * 0.06 : 0)) * (n.root === o.root ? 1 : 2.2) * heat;
        n.vx += (dx / d) * f * 4; n.vy += (dy / d) * f * 4;
      }
      n.vx -= n.x * 0.0016 * heat; n.vy -= n.y * 0.0022 * heat;
    }
    for (const e of edges) {
      const dx = e.b.x - e.a.x, dy = e.b.y - e.a.y, d = Math.hypot(dx, dy) || 1, want = e.kind === "sub" ? 95 : e.kind === "in" ? 58 : 80, k = (e.kind === "mention" ? 0.012 : e.kind === "link" ? 0.02 : 0.07) * heat;
      const f = ((d - want) / d) * k, wa = e.a.kind === "topic" ? 0.35 : 1, wb = e.b.kind === "topic" ? 0.35 : 1;
      e.a.vx += dx * f * wa; e.a.vy += dy * f * wa; e.b.vx -= dx * f * wb; e.b.vy -= dy * f * wb;
    }
    for (const n of nodes) {
      const v = Math.hypot(n.vx, n.vy), m = v > 18 ? 18 / v : 1;
      if (n !== held) { n.x += n.vx * m; n.y += n.vy * m; }
      n.vx *= 0.62; n.vy *= 0.62;
    }
  };

  // ---------- drawing
  let v = { x: 0, y: 0, k: 1 }, w = 1, h = 1, hover = null, held = null, heat = 0, waiting = false, moved = false;
  const c = cv.getContext("2d");
  const fit = () => {
    const x0 = Math.min(...nodes.map((n) => n.x - n.r - 40)), x1 = Math.max(...nodes.map((n) => n.x + n.r + 40)), y0 = Math.min(...nodes.map((n) => n.y - n.r - 20)), y1 = Math.max(...nodes.map((n) => n.y + n.r + 34));
    v.k = Math.min(2, Math.max(0.12, Math.min(w / (x1 - x0), h / (y1 - y0)))); v.x = (x0 + x1) / 2; v.y = (y0 + y1) / 2;
  };
  const sx = (x) => (x - v.x) * v.k + w / 2, sy = (y) => (y - v.y) * v.k + h / 2;
  const hull = (pts) => {
    pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const half = (l) => { const o = []; for (const q of l) { while (o.length > 1 && (o.at(-1)[0] - o.at(-2)[0]) * (q[1] - o.at(-2)[1]) - (o.at(-1)[1] - o.at(-2)[1]) * (q[0] - o.at(-2)[0]) <= 0) o.pop(); o.push(q); } o.pop(); return o; };
    return [...half(pts), ...half([...pts].reverse())];
  };
  const draw = () => {
    waiting = false;
    if (me !== tm.run || !cv.isConnected) return;
    const ink = css("--ink"), soft = css("--soft"), paper = css("--solid"), q = tm.q.trim().toLowerCase(), dpr = devicePixelRatio || 1;
    const focus = hover || by.get(tm.pick), lit = focus ? new Set([focus, ...focus.near.map(([, o]) => o)]) : null;
    const faint = (n) => (lit ? !lit.has(n) : q && !n.name.toLowerCase().includes(q));
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
    c.setTransform(dpr * v.k, 0, 0, dpr * v.k, dpr * (w / 2 - v.x * v.k), dpr * (h / 2 - v.y * v.k));
    for (const r of roots) {  // a soft patch behind each main topic and all that is only in it
      const pts = nodes.filter((n) => n.root === r.id && !n.shared).map((n) => [n.x, n.y]);
      if (pts.length < 2) continue;
      const wide = pts.flatMap(([x, y]) => Array.from({ length: 20 }, (_, i) => [x + 30 * Math.cos(i * Math.PI / 10), y + 30 * Math.sin(i * Math.PI / 10)]));
      c.beginPath(); hull(wide).forEach(([x, y], i) => c[i ? "lineTo" : "moveTo"](x, y)); c.closePath();
      c.globalAlpha = 0.12; c.fillStyle = colour(r); c.fill();
    }
    for (const e of edges) {
      const on = !lit || (lit.has(e.a) && lit.has(e.b) && (e.a === focus || e.b === focus));
      c.globalAlpha = on ? (e.kind === "sub" ? 0.75 : e.kind === "link" ? 0.95 : 0.5) : 0.1;
      c.strokeStyle = e.kind === "sub" ? colour(e.a) : e.kind === "link" ? ink : soft; tmLine(c, e.kind, Math.max(v.k, 0.5));
      c.beginPath(); c.moveTo(e.a.x, e.a.y); c.lineTo(e.b.x, e.b.y); c.stroke();
    }
    c.setLineDash([]);
    for (const n of nodes) {
      c.globalAlpha = faint(n) ? 0.22 : 1;
      tmShape(c, n.kind, n.x, n.y, n.r); c.fillStyle = colour(n); c.fill();
      c.strokeStyle = n.id === tm.pick || n === hover ? ink : paper; c.lineWidth = (n.id === tm.pick || n === hover ? 3 : 2) / Math.max(v.k, 0.6); c.stroke();
    }
    // names: topics first, others when there is room or they matter now. None on top of another
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.textAlign = "center"; c.textBaseline = "top"; c.lineJoin = "round";
    const taken = [], order = [...nodes].sort((a, b) => (b === focus) - (a === focus) || (b.kind === "topic") - (a.kind === "topic") || (b.id === b.root) - (a.id === a.root) || (lit ? lit.has(b) - lit.has(a) : 0) || b.near.length - a.near.length);
    for (const n of order) {
      const matter = lit?.has(n) || (q && n.name.toLowerCase().includes(q));
      if (n.kind !== "topic" && !matter && v.k < 1.15) continue;
      if (faint(n) && !matter) continue;
      const x = sx(n.x), y = sy(n.y) + n.r * v.k + 4, size_ = n.kind === "topic" ? (n.id === n.root ? 15 : 13.5) : 12;
      if (x < -60 || x > w + 60 || y < -20 || y > h + 10) continue;
      const t = n.name.length > 28 ? n.name.slice(0, 27) + "…" : n.name;
      c.font = `${n.kind === "topic" ? 650 : 450} ${size_}px system-ui, sans-serif`;
      const half = c.measureText(t).width / 2 + 3, box = [x - half, y - 1, x + half, y + size_ + 3];
      if (n !== focus && taken.some((o) => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) continue;
      taken.push(box);
      c.globalAlpha = 1; c.strokeStyle = paper; c.lineWidth = 4; c.strokeText(t, x, y); c.fillStyle = ink; c.fillText(t, x, y);
    }
    c.globalAlpha = 1;
  };
  const again = () => { if (!waiting) { waiting = true; requestAnimationFrame(draw); } };
  const settle = () => {
    if (me !== tm.run || !cv.isConnected) return;
    if (heat > 0.02) { step_(heat); heat *= 0.965; if (!moved && !held) fit(); again(); requestAnimationFrame(settle); }
    else { heat = 0; for (const n of nodes) tm.places.set(n.id, [n.x, n.y]); }
  };
  const start = (from = 1) => {
    pickShown(); place();
    const known = nodes.every((n) => tm.places.has(n.id)), t = performance.now();
    let hot = known ? 0.12 : from;
    while (hot > (still ? 0.02 : 0.25) && performance.now() - t < (still ? 1500 : 350)) { step_(hot); hot *= still ? 0.965 : 0.98; }
    moved = false; fit(); again();
    const cold = heat <= 0.02;
    heat = still ? 0 : hot;
    if (still) for (const n of nodes) tm.places.set(n.id, [n.x, n.y]);
    else if (cold) requestAnimationFrame(settle);
  };
  const resize = () => {
    const b = stage.getBoundingClientRect(), dpr = devicePixelRatio || 1;
    if (!b.width) return;
    w = b.width - 2; h = b.height - 2; cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    if (!moved) fit();
    again();
  };

  // ---------- hand and keys
  const at = (ev) => { const b = cv.getBoundingClientRect(); return [ev.clientX - b.left, ev.clientY - b.top]; };
  const hit = ([x, y]) => {
    let best = null, near = 1e9;
    for (const n of nodes) { const d = Math.hypot(sx(n.x) - x, sy(n.y) - y) - n.r * v.k; if (d < 8 && d < near) { near = d; best = n; } }
    return best;
  };
  const zoomBy = (f, [x, y] = [w / 2, h / 2]) => {
    const k = Math.min(5, Math.max(0.1, v.k * f)), wx = (x - w / 2) / v.k + v.x, wy = (y - h / 2) / v.k + v.y;
    v = { k, x: wx - (x - w / 2) / k, y: wy - (y - h / 2) / k }; moved = true; again();
  };
  const show = (n) => {
    tm.pick = n ? n.id : ""; info.textContent = "";
    if (n) {
      const head = el("div", undefined, "tp-head"), ul = el("ul");
      head.append(el("h3", n.name), btn("Open", () => openSource(n.id), "main"));
      info.append(head, el("p", [TM_KIND[n.kind], n.sub].filter(Boolean).join(" · "), "hint"));
      for (const [e, o] of n.near) {
        const li = el("li"), say_ = e.kind === "sub" ? (e.a === n ? "Sub-topic of " : "Has the sub-topic ") : e.kind === "in" ? (e.a === n ? "In the topic " : "Holds ") : e.kind === "link" ? "Linked to " : e.a === n ? "Its text links to " : "Mentioned in ";
        li.append(say_, btn(o.name, () => { show(o); v.x = o.x; v.y = o.y; moved = true; again(); }, "link"), e.why ? `: ${e.why}` : ""); ul.append(li);
      }
      if (n.near.length) info.append(ul);
    }
    again();
  };
  let from = null;
  cv.onpointerdown = (ev) => { cv.setPointerCapture(ev.pointerId); held = hit(at(ev)); from = { p: at(ev), v: { ...v }, far: false }; };
  cv.onpointermove = (ev) => {
    const xy = at(ev);
    if (from) {
      const dx = xy[0] - from.p[0], dy = xy[1] - from.p[1];
      if (Math.hypot(dx, dy) > 4) from.far = true;
      if (!from.far) return;
      tip.hidden = true; moved = true;
      if (held) { held.x = (xy[0] - w / 2) / v.k + v.x; held.y = (xy[1] - h / 2) / v.k + v.y; if (heat <= 0.02 && !still) { heat = 0.3; requestAnimationFrame(settle); } heat = Math.max(heat, still ? 0 : 0.2); }
      else { v.x = from.v.x - dx / v.k; v.y = from.v.y - dy / v.k; }
      again(); return;
    }
    const n = hit(xy);
    if (n !== hover) { hover = n; cv.classList.toggle("on", !!n); again(); }
    tip.hidden = !n;
    if (n) {
      tip.replaceChildren(el("strong", n.name), el("small", [TM_KIND[n.kind], n.sub].filter(Boolean).join(" · ")), el("small", `${n.near.length} connection${n.near.length === 1 ? "" : "s"}. Click for more, double-click to open.`));
      tip.style.left = Math.min(xy[0] + 14, Math.max(0, w - tip.offsetWidth - 6)) + "px"; tip.style.top = Math.min(xy[1] + 14, Math.max(0, h - tip.offsetHeight - 6)) + "px";
    }
  };
  cv.onpointerup = cv.onpointercancel = (ev) => {
    if (from && !from.far && ev.type === "pointerup") show(held);
    if (held) tm.places.set(held.id, [held.x, held.y]);
    from = null; held = null;
  };
  cv.onpointerleave = () => { if (hover) { hover = null; again(); } tip.hidden = true; };
  cv.ondblclick = (ev) => { const n = hit(at(ev)); if (n) openSource(n.id); };
  cv.addEventListener("wheel", (ev) => { ev.preventDefault(); zoomBy(Math.exp(-ev.deltaY * (ev.deltaMode ? 0.05 : 0.0015)), at(ev)); }, { passive: false });
  cv.onkeydown = (ev) => {
    const by_ = { ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, -60], ArrowDown: [0, 60] }[ev.key];
    if (by_) { v.x += by_[0] / v.k; v.y += by_[1] / v.k; moved = true; again(); }
    else if (ev.key === "+" || ev.key === "=") zoomBy(1.25);
    else if (ev.key === "-") zoomBy(0.8);
    else return;
    ev.preventDefault();
  };
  for (const [t, name, fn] of [["+", "Zoom in", () => zoomBy(1.3)], ["−", "Zoom out", () => zoomBy(0.77)], ["Fit", "Show everything", () => { moved = false; fit(); again(); }]]) { const b = btn(t, fn); b.setAttribute("aria-label", name); zoom.append(b); }
  find.oninput = () => { tm.q = find.value; again(); };
  find.onkeydown = (ev) => {
    if (ev.key !== "Enter" || !tm.q.trim()) return;
    const n = nodes.filter((x) => x.name.toLowerCase().includes(tm.q.trim().toLowerCase())).sort((a, b) => (b.kind === "topic") - (a.kind === "topic"))[0];
    if (n) { show(n); v.x = n.x; v.y = n.y; v.k = Math.max(v.k, 1.2); moved = true; again(); }
  };
  only.onchange = () => { tm.only = only.value; start(0.6); };
  bare.onchange = () => { tm.bare = bare.checked; start(0.6); };

  // ---------- what the colours, shapes and lines mean
  const bit = (paint, text) => {
    const s = el("span"), k = el("canvas"), dpr = devicePixelRatio || 1, x = k.getContext("2d");
    k.width = 24 * dpr; k.height = 18 * dpr; k.style.width = "24px"; k.style.height = "18px"; x.scale(dpr, dpr); paint(x); s.append(k, text); legend.append(s);
  };
  const key = () => {
    legend.textContent = "";
    const soft = css("--soft"), ink = css("--ink");
    roots.slice(0, 8).forEach((r) => bit((x) => { x.beginPath(); x.arc(12, 9, 7, 0, 7); x.fillStyle = colour(r); x.fill(); }, r.name));
    if (roots.length > 8) bit((x) => { x.beginPath(); x.arc(12, 9, 7, 0, 7); x.fillStyle = colour({}); x.fill(); }, "Other topics");
    for (const k of Object.keys(TM_KIND)) if (k !== "topic" && g.nodes.some((n) => n.kind === k)) bit((x) => { tmShape(x, k, 12, 9, 6.5); x.fillStyle = soft; x.fill(); }, TM_KIND[k]);
    for (const k of Object.keys(TM_EDGE)) if (g.edges.some((e) => e.kind === k)) bit((x) => { tmLine(x, k, 1); x.strokeStyle = k === "link" ? ink : soft; x.beginPath(); x.moveTo(0, 9); x.lineTo(24, 9); x.stroke(); }, TM_EDGE[k]);
  };
  key();
  dark.addEventListener("change", () => { if (me === tm.run && cv.isConnected) { key(); again(); } });
  new ResizeObserver(resize).observe(stage);
  start(); resize();
  if (tm.pick) show(by.get(tm.pick));
}
