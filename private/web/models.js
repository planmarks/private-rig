"use strict";
// ---------- The model for each part of My Space, in Chat's Options. This page is My Space's; the chat page shows it
// in a frame and cannot read it. It only learns how tall the frame wants to be.
(() => {
  const root = document.getElementById("models-root"), CHAT = ["http://localhost:8080", "http://127.0.0.1:8080"];
  const key = () => { try { return sessionStorage.getItem("space") || ""; } catch { return ""; } };
  const mk = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
  const button = (text, fn, cls) => { const b = mk("button", text, cls); b.type = "button"; b.onclick = fn; return b; };

  async function call(path, body) {
    const o = { headers: { Authorization: "Bearer " + key() } };
    if (body) { o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    if (r.status === 401) throw new Error("locked");
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That did not work. Try again.");
    return j;
  }
  function size() {
    const h = Math.ceil(root.getBoundingClientRect().height);
    for (const o of CHAT) window.parent.postMessage({ models: { h } }, o);
  }
  function locked() {
    root.textContent = "";
    const p = mk("div", undefined, "t-locked");
    p.append(mk("span", "Unlock My Space to choose its models."),
      button("Unlock My Space", () => window.open("http://localhost:8081/?unlock"), "small"));
    root.append(p);
    size();
  }
  function draw(r, msg = "", bad = false) {
    root.textContent = "";
    for (const [k, label] of Object.entries(r.tools)) {
      const row = mk("label", label, "tool"), sel = mk("select");
      if (k !== "ask") { const o = mk("option", `Same as Ask (${r.chosen || "none"})`); o.value = ""; sel.append(o); }
      for (const n of r.models) { const o = mk("option", n); o.value = n; sel.append(o); }
      sel.value = r.per[k] || "";
      sel.onchange = async () => {
        try { await call("/api/model", { tool: k, name: sel.value }); load("Saved."); } catch (e) { e.message === "locked" ? locked() : load(e.message, true); }
      };
      row.append(sel); root.append(row);
    }
    const prow = mk("label", "How AI tasks run", "tool"), ps = mk("select");
    for (const [v, t] of [["", "One model, one task at a time"], ["1", "Several at once"]]) { const o = mk("option", t); o.value = v; ps.append(o); }
    ps.value = r.parallel ? "1" : "";
    ps.onchange = async () => {
      try { await call("/api/parallel", { parallel: ps.value === "1" }); load("Saved."); } catch (e) { e.message === "locked" ? locked() : load(e.message, true); }
    };
    prow.append(ps); root.append(prow);
    const hint = "Food photos and lab report photos need a model that can read pictures. If the chosen one cannot, another downloaded one that can is used.";
    root.append(mk("p", hint, "hint"));
    if (!r.models.length) { msg = "No AI model is downloaded yet. Download one above."; bad = true; }
    const m = mk("p", msg, bad ? "error" : "hint"); m.setAttribute("role", "status"); root.append(m);
    size();
  }
  async function load(msg, bad) {
    if (!key()) { locked(); return; }
    try { draw(await call("/api/models"), msg, bad); } catch (e) {
      if (e.message === "locked") { locked(); return; }
      root.textContent = ""; root.append(mk("p", e.message, "error")); size();
    }
  }
  window.addEventListener("storage", (ev) => { if (ev.key === "space") load(); });
  new ResizeObserver(size).observe(root);
  load();
})();
