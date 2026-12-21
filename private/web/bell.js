"use strict";
// ---------- The bell: notifications from My Space. It sits in My Space's header, and in a small frame on the chat page.
// The chat page cannot read inside the frame: it only learns how big the frame wants to be.
(() => {
  const FRAME = location.pathname === "/bell", root = document.getElementById("bell-root");
  if (!root || location.pathname === "/embed") return;
  const CHAT = ["http://localhost:8080", "http://127.0.0.1:8080"];
  let items = [], open = false, timer = 0, ring = false, shown = new Set();
  try { shown = new Set(JSON.parse(sessionStorage.getItem("bell-shown") || "[]")); } catch { /* none yet */ }
  const key = () => { try { return sessionStorage.getItem("space") || ""; } catch { return ""; } };
  const mk = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
  const button = (text, fn, cls) => { const b = mk("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
  const ago = (t) => new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });

  async function call(path, body) {
    const o = { headers: { Authorization: "Bearer " + key() } };
    if (body) { o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    if (r.status === 401) throw new Error("locked");
    if (!r.ok) throw new Error("failed");
    return r.json();
  }
  function size() {
    if (!FRAME) return;
    const b = root.getBoundingClientRect();
    for (const o of CHAT) window.parent.postMessage({ bell: { w: Math.ceil(b.width), h: Math.ceil(b.height) } }, o);
  }
  function draw(locked) {
    root.textContent = "";
    const b = button("", () => { open = !open; ring = false; draw(); }, "bell-btn" + (ring ? " ring" : ""));
    b.append(mk("span", "🔔", "bell-icon"));
    if (locked) {
      if (!FRAME) { size(); return; }  // My Space's own page shows its sign-in instead
      b.classList.add("locked");
      b.title = "Unlock My Space to see your reminders here";
      b.setAttribute("aria-label", b.title);
      b.onclick = () => window.open("http://localhost:8081/?unlock");
      root.append(b);
      size();
      return;
    }
    b.setAttribute("aria-label", items.length ? `Notifications: ${items.length}` : "Notifications: none");
    b.setAttribute("aria-expanded", open);
    if (items.length) b.append(mk("span", items.length > 99 ? "99+" : String(items.length), "badge"));
    root.append(b);
    if (open) {
      const p = mk("div", undefined, "bell-panel");
      p.setAttribute("role", "region"); p.setAttribute("aria-label", "Notifications");
      if (!items.length) p.append(mk("p", "Nothing new. Reminders, events, birthdays and check-ins show here.", "hint"));
      for (const x of items) {
        const row = mk("div", undefined, "bell-item"), acts = mk("div", undefined, "bell-acts");
        row.append(mk("strong", x.title));
        for (const line of x.text.split("\n")) row.append(mk("p", line));
        row.append(mk("small", ago(Math.max(x.at, x.snooze))));
        acts.append(button("Done", () => act("/api/notification/done", { id: x.id }), "small main"),
          button("10 min", () => act("/api/notification/snooze", { id: x.id, minutes: 10 }), "small"),
          button("1 hour", () => act("/api/notification/snooze", { id: x.id, minutes: 60 }), "small"),
          button("Tomorrow", () => act("/api/notification/snooze", { id: x.id, tomorrow: true }), "small"));
        if (!FRAME && typeof go === "function") acts.append(button("Open", () => { open = false; draw(); go(x.tab); }, "small"));
        else if (FRAME) acts.append(button("Open", () => window.open("http://localhost:8081/#tab=" + x.tab), "small"));
        row.append(acts);
        p.append(row);
      }
      if (items.length > 1) p.append(button("Clear all", () => act("/api/notifications/done", {}), "small"));
      root.append(p);
    }
    size();
  }
  async function act(path, body) {
    try { items = (await call(path, body)).items; } catch (e) { if (e.message === "locked") { items = []; draw(true); return; } }
    draw();
    window.dispatchEvent(new Event("bell-changed"));  // a reminder may have been ticked off
  }
  function desktop(x) {
    if (FRAME || !("Notification" in window) || Notification.permission !== "granted" || !document.hidden) return;
    try { new Notification(x.title, { body: x.text, tag: x.id }); } catch { /* not allowed here */ }
  }
  async function poll() {
    clearTimeout(timer);
    if (!key()) { items = []; open = false; draw(true); }
    else {
      try {
        const got = await call("/api/notifications");
        items = got.items;
        const fresh = items.filter((x) => !shown.has(x.id + ":" + x.snooze));
        for (const x of fresh) { shown.add(x.id + ":" + x.snooze); if (!got.desktop) desktop(x); }  // else the notifier shows it
        if (fresh.length) {
          ring = !open;
          try { sessionStorage.setItem("bell-shown", JSON.stringify([...shown].slice(-500))); } catch { /* shown again later */ }
        }
        draw();
      } catch (e) { draw(e.message === "locked"); }
    }
    timer = setTimeout(poll, 30000);
  }
  window.bellPoll = poll;  // My Space calls it after signing in or out
  // a tab opened from the frame to unlock My Space hands the key back here
  window.addEventListener("message", (ev) => {
    if (ev.origin === location.origin && typeof ev.data?.spaceToken === "string") {
      try { sessionStorage.setItem("space", ev.data.spaceToken); } catch { /* not kept */ }
      poll();
    }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  window.addEventListener("storage", (ev) => { if (ev.key === "space") poll(); });  // unlocked in another My Space frame of this tab
  document.addEventListener("click", (ev) => { if (open && !ev.composedPath().includes(root)) { open = false; draw(); } });
  document.addEventListener("keydown", (ev) => { if (open && ev.key === "Escape") { open = false; draw(); root.querySelector("button")?.focus(); } });
  if (FRAME) {
    document.body.classList.add("bellframe");
    window.addEventListener("resize", size);  // the chat page was hidden while this loaded: measure again once it shows
  }
  poll();
})();
