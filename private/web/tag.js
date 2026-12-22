"use strict";
// ---------- The topics of a Library book or an Engineering project, chosen on the Library's and Engineering's own pages.
// This page is My Space's, shown there in a frame. The page around it says which book or project it is, and learns only
// how tall the frame wants to be: never the names of your topics.
(() => {
  const root = document.getElementById("tag-root");
  const AROUND = ["localhost", "127.0.0.1"].flatMap((h) => [`http://${h}:8080`, `http://${h}:8083`]);
  let item = null, around = "", topics = [], open = false, q = "";
  const key = () => { try { return sessionStorage.getItem("space") || ""; } catch { return ""; } };
  const mk = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
  const button = (text, fn, cls) => { const b = mk("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
  // a Library book or an Engineering project, nothing else
  const fits = (p, from) => typeof p === "string" && p.length < 400 && (from.endsWith(":8080") ? /^library:(doc|zim)\//.test(p) : /^engineering:[^/]/.test(p));

  async function call(path, body) {
    const o = { headers: { Authorization: "Bearer " + key() } };
    if (body) { o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    if (r.status === 401) throw new Error("locked");
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That did not work. Try again.");
    return j;
  }
  const size = () => { if (around) window.parent.postMessage({ tag: { h: Math.ceil(root.getBoundingClientRect().height) } }, around); };
  function locked() {
    root.replaceChildren(mk("p", "Topics are kept in My Space. Unlock it to see and choose them.", "hint"), button("Unlock My Space", () => window.open("/?unlock"), "small"));
    size();
  }
  function trouble(e) { if (e.message === "locked") locked(); else { root.append(mk("p", e.message, "error")); size(); } }
  function tree() {  // each sub-topic after the one it is in
    const out = [], add = (up, depth) => { for (const t of topics) if ((t.parent || null) === up) { out.push({ ...t, depth }); add(t.path, depth + 1); } };
    add(null, 0);
    return out;
  }
  async function change(fn) {
    try { await fn(); topics = await call("/api/topics"); draw(); } catch (e) { trouble(e); }
  }
  function draw() {
    root.textContent = "";
    const mine = topics.filter((t) => t.files.includes(item.path)), row = mk("div", undefined, "tp-back");
    row.append(mk("strong", "Topics"), ...mine.map((t) => mk("span", "🗂️ " + t.title, "nt-tag")));
    if (!mine.length) row.append(mk("span", "none yet", "hint"));
    const more = button(open ? "Done" : "Change", () => { open = !open; q = ""; draw(); }, "small");
    more.setAttribute("aria-expanded", open);
    row.append(more, button("Open in My Space", () => window.open("/#" + encodeURIComponent(item.path), "_blank", "noopener"), "small"));
    root.append(row);
    if (open) {
      const find = mk("input"), ul = mk("ul");
      find.type = "search"; find.placeholder = "Search topics, or type a new one"; find.setAttribute("aria-label", find.placeholder); find.value = q; find.maxLength = 150;
      const list = () => {
        ul.textContent = "";
        const want = q.trim().toLowerCase();
        for (const t of tree()) {
          if (want && !t.title.toLowerCase().includes(want)) continue;
          const on = t.files.includes(item.path), li = mk("li"), b = button((want ? "" : "\u2003".repeat(t.depth)) + (on ? "✓ " : "") + t.title, () => change(() => (on
            ? call("/api/topics/remove", { topic: t.path, target: item.path }) : call("/api/topics/add", { topic: t.path, paths: [item.path] }))));
          b.setAttribute("aria-pressed", on); li.append(b); ul.append(li);
        }
        if (want && !topics.some((t) => t.title.toLowerCase() === want)) {
          const li = mk("li");
          li.append(button("New topic: " + q.trim(), () => change(async () => {
            const t = await call("/api/topics/new", { title: q.trim() });
            await call("/api/topics/add", { topic: t.path, paths: [item.path] }); q = "";
          })));
          ul.append(li);
        }
        if (!ul.children.length) ul.append(mk("li", "No topics yet. Type a name to make the first one.", "hint"));
      };
      find.oninput = () => { q = find.value; list(); size(); };
      list();
      root.append(find, ul);
    }
    size();
  }
  async function load() {
    if (!item) return;
    if (!key()) { locked(); return; }
    try { topics = await call("/api/topics"); draw(); } catch (e) { root.textContent = ""; trouble(e); }
  }
  window.addEventListener("message", (ev) => {
    if (ev.origin === location.origin && typeof ev.data?.spaceToken === "string") {  // from the tab opened to unlock
      try { sessionStorage.setItem("space", ev.data.spaceToken); } catch { /* stays locked */ }
      load(); return;
    }
    if (ev.source !== window.parent || !AROUND.includes(ev.origin) || !fits(ev.data?.item, ev.origin)) return;
    around = ev.origin; open = ev.data.open === true; q = ""; item = { path: ev.data.item };
    load();
  });
  window.addEventListener("storage", (ev) => { if (ev.key === "space") load(); });
  new ResizeObserver(size).observe(root);
  if (window.parent !== window) for (const o of AROUND) window.parent.postMessage({ tag: { ready: true } }, o);
})();
