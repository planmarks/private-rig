"use strict";
// ---------- Your day, on Chat's home screen. This page is My Space's; the chat page shows it in a frame and cannot read it.
// It only learns how tall the frame wants to be.
(() => {
  const root = document.getElementById("today-root"), CHAT = ["http://localhost:8080", "http://127.0.0.1:8080"];
  const MARK = { event: "📅", birthday: "🎂", todo: "☐", reminder: "⏰" };
  let timer = 0, data = null;
  const key = () => { try { return sessionStorage.getItem("space") || ""; } catch { return ""; } };
  const mk = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
  const button = (text, fn, cls) => { const b = mk("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
  const day = (s, o) => new Date(s + "T12:00").toLocaleDateString("en-GB", o);

  async function call(path, body) {
    const o = { headers: { Authorization: "Bearer " + key() } };
    if (body) { o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    if (r.status === 401) throw new Error("locked");
    if (!r.ok) throw new Error("failed");
    return r.json();
  }
  function size() {
    const h = Math.ceil(root.getBoundingClientRect().height);
    for (const o of CHAT) window.parent.postMessage({ today: { h } }, o);
  }
  async function act(path, body) {
    try { await call(path, body); } catch { /* shown as it was */ }
    load();
  }

  function line(x, withDay) {
    const r = mk("div", undefined, "t-line " + x.kind);
    const when = x.kind === "birthday" || x.kind === "todo" ? "" : x.start || "All day";
    r.append(mk("span", MARK[x.kind] || "•", "t-mark"));
    const t = mk("span", undefined, "t-text");
    t.append(x.title);
    const small = [withDay && day(x.on, { weekday: "short", day: "numeric", month: "short" }), when, x.day_of?.[1] > 1 && (x.day_of[0] === 1 ? `${x.day_of[1]} days` : `day ${x.day_of[0]} of ${x.day_of[1]}`), x.kind === "todo" && x.list, x.place].filter(Boolean).join(" · ");
    if (small) t.append(mk("small", small));
    r.append(t);
    if (!withDay && x.kind === "reminder") r.append(button("Done", () => act("/api/reminder/done", { id: x.id }), "small"));
    if (x.kind === "todo" && x.list_id) r.append(button("Done", () => act("/api/todo/item", { list: x.list_id, id: x.id, done: true }), "small"));
    return r;
  }

  function draw(locked) {
    root.textContent = "";
    if (locked) {
      const p = mk("div", undefined, "t-locked");
      p.append(mk("span", "Your day from My Space: calendar, reminders and to-do lists."),
        button("Unlock My Space", () => window.open("http://localhost:8081/?unlock"), "small"));
      root.append(p);
      size();
      return;
    }
    const d = data, head = mk("div", undefined, "t-head");
    head.append(mk("h2", "Today, " + day(d.date, { weekday: "long", day: "numeric", month: "long" })),
      button("Open My Space", () => window.open("http://localhost:8081/#tab=calendar"), "small"));
    root.append(head);
    const today = d.today.length ? d.today : [];
    for (const x of today) root.append(line(x));
    for (const x of d.late) root.append(line({ ...x, title: x.text, kind: "todo", on: x.due, list: `${x.list}, overdue since ${day(x.due, { day: "numeric", month: "short" })}` }));
    if (!today.length && !d.late.length) root.append(mk("p", "Nothing planned today.", "hint"));
    if (d.next.length) {
      root.append(mk("h3", "Coming up"));
      for (const x of d.next) root.append(line(x, true));
    }
    for (const l of d.lists) {
      const box = mk("div", undefined, "t-list"), h = mk("h3", l.name + (l.open > l.items.length ? ` (${l.open})` : ""));
      box.append(h);
      for (const it of l.items) {
        const lab = mk("label", undefined, "t-check"), c = mk("input");
        c.type = "checkbox";
        c.onchange = () => act("/api/todo/item", { list: l.id, id: it.id, done: true });
        lab.append(c, " " + it.text);
        box.append(lab);
      }
      if (!l.items.length) box.append(mk("p", "All done.", "hint"));
      const f = mk("form", undefined, "t-add"), i = mk("input");
      i.placeholder = "Add to " + l.name; i.maxLength = 300; i.setAttribute("aria-label", "Add to " + l.name); i.autocomplete = "off";
      f.append(i);
      f.onsubmit = (ev) => { ev.preventDefault(); if (i.value.trim()) act("/api/todo/item", { list: l.id, text: i.value.trim() }); };
      box.append(f);
      root.append(box);
    }
    if (!d.lists.length && d.any_lists) root.append(mk("p", "To show a to-do list here, open it in My Space and choose Show on Chat home.", "hint"));
    size();
  }

  async function load() {
    clearTimeout(timer);
    if (!key()) draw(true);
    else {
      try { data = await call("/api/today"); draw(); } catch (e) { draw(e.message === "locked"); }
    }
    timer = setTimeout(load, 60000);
  }
  window.addEventListener("message", (ev) => {
    if (ev.origin === location.origin && typeof ev.data?.spaceToken === "string") {
      try { sessionStorage.setItem("space", ev.data.spaceToken); } catch { /* not kept */ }
      load();
    }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
  window.addEventListener("resize", size);
  window.addEventListener("storage", (ev) => { if (ev.key === "space") load(); });  // unlocked in another My Space frame of this tab
  new ResizeObserver(size).observe(root);
  load();
})();
