"use strict";
// ---------- Reminders, and when and how you are told about things. Loaded after todo.js and uses its helpers.
const rm = { repeats: {} };
const LEAD_TEXT = (m) => (m === 0 ? "When it starts" : m < 60 ? `${m} minutes before` : m === 60 ? "1 hour before" : m === 1440 ? "1 day before" : `${m / 60} hours before`);

async function editReminder(r, day) {
  const now = new Date(), soon = new Date(now.getTime() + 3600e3);
  const shown = r ? { ...r, date: r.when.slice(0, 10), time: r.when.slice(11) }
    : { date: day || iso(now), time: `${String(soon.getHours()).padStart(2, "0")}:00` };
  return openForm(r ? r.text : "New reminder", "Save", (box, dirty) => fields(box, [["text", "Remind me to", { wide: true, required: true, max: 200 }],
    ["date", "Day", { type: "date", required: true }], ["time", "Time", { type: "time", required: true }],
    ["repeat", "Repeats", { options: Object.entries(rm.repeats) }], ["note", "Note", { wide: true, rows: 2, max: 1000 }]], shown, dirty),
  (read) => post("/api/reminder", { ...read(), id: r?.id || "" }));
}

function whenText(r) {
  const t = new Date(r.when), today = iso(new Date()), d = r.when.slice(0, 10);
  const tomorrow = iso(new Date(Date.now() + 864e5));
  const day = d === today ? "Today" : d === tomorrow ? "Tomorrow" : t.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return `${day}, ${r.when.slice(11)}` + (r.repeat ? " · " + rm.repeats[r.repeat].toLowerCase() : "");
}

async function showReminders(note = "") {
  const [{ reminders: all, repeats }, s] = [await get("/api/reminders"), await get("/api/notify/settings")];
  rm.repeats = repeats;
  const box = $("reminders"), p = el("div", undefined, "panel"), msg = el("p", note);
  msg.setAttribute("role", "status");
  box.textContent = "";
  p.append(el("h2", "Reminders"));
  const tools = el("div", undefined, "tools");
  tools.append(btn("New reminder", async () => { if (await editReminder()) showReminders("Saved."); }, "main"));
  p.append(tools, msg);
  const now = iso(new Date()) + "T" + new Date().toTimeString().slice(0, 5);
  const groups = [["Overdue", all.filter((r) => !r.done && r.when <= now)], ["Coming up", all.filter((r) => !r.done && r.when > now)],
    ["Done", all.filter((r) => r.done).slice(-20).reverse()]];
  for (const [name, rows] of groups) {
    if (!rows.length) continue;
    p.append(el("h3", name));
    for (const r of rows) {
      const d = el("div", undefined, "item" + (r.done ? " td-item done" : "")), t = el("span"), a = el("div", undefined, "acts");
      const open = btn("", async () => { if (await editReminder(r)) showReminders("Saved."); }, "open");
      t.append("⏰ " + r.text, el("small", [whenText(r), r.note].filter(Boolean).join(" · "), name === "Overdue" ? "late" : ""));
      open.append(t);
      if (!r.done) a.append(btn(r.repeat ? "Done for now" : "Done", async () => { await post("/api/reminder/done", { id: r.id }); window.bellPoll?.(); showReminders(); }));
      a.append(btn("✕", async () => { await post("/api/reminder/remove", { id: r.id }); window.bellPoll?.(); showReminders(); }));
      a.lastChild.setAttribute("aria-label", "Remove " + r.text);
      d.append(open, a); p.append(d);
    }
  }
  if (!all.length) p.append(el("p", "No reminders yet. Make one, or ask in Ask or Chat: \"Remind me to call grandma tomorrow at 10\".", "hint"));
  box.append(p, notifyPanel(s));
}

// when and how you are told
function notifyPanel(s) {
  const p = el("div", undefined, "panel"), msg = el("p");
  msg.setAttribute("role", "status");
  p.append(el("h2", "Notifications"), el("p", "They appear under the bell, here and in Chat. Chat cannot read them. Snooze moves one to later.", "hint"));
  const read = fields(p, [["lead", "Tell me about events", { options: s.leads.map((m) => [String(m), LEAD_TEXT(m)]) }],
    ["morning", "Birthdays, all-day events and to-dos at", { type: "time" }],
    ["events", "Events", { type: "checkbox" }], ["birthdays", "Birthdays", { type: "checkbox" }], ["todos", "To-dos due today", { type: "checkbox" }],
    ["desktop", "On the desktop, also with the browser closed", { options: [["titles", "Show the title"], ["plain", "Show only what kind it is"], ["off", "Do not show"]] }]],
  { ...s, lead: String(s.lead) }, () => save());
  for (const i of Object.values(read.inputs)) i.onchange = () => save();
  p.append(el("p", s.running ? "The desktop notifier is running." : "The desktop notifier is not running. It starts when you sign in to Ubuntu, after the installer has set it up.", "hint"));
  // check-ins: a summary of the day at set times
  p.append(el("h3", "Daily check-ins"), el("p", "At these times you get a short summary of your day: events, birthdays, to-dos and reminders.", "hint"));
  const times = el("div", undefined, "tools"), add = el("input");
  const drawTimes = () => {
    times.textContent = "";
    for (const t of s.checkins) {
      const b = btn(t + " ✕", async () => { s.checkins = s.checkins.filter((x) => x !== t); await save(); drawTimes(); }, "chip");
      b.setAttribute("aria-label", `Remove the check-in at ${t}`);
      times.append(b);
    }
    if (!s.checkins.length) times.append(el("span", "None.", "hint"));
  };
  add.type = "time"; add.setAttribute("aria-label", "New check-in time");
  const addRow = el("div", undefined, "td-add");
  addRow.append(add, btn("Add check-in", async () => { if (!add.value) return; s.checkins = [...new Set([...s.checkins, add.value])]; add.value = ""; await save(); drawTimes(); }));
  drawTimes();
  p.append(times, addRow);
  // the computer's own pop-ups, while this tab is open
  if ("Notification" in window && !s.running) {  // the notifier does this better
    const st = el("p", "", "hint"), b = btn("Show them as desktop pop-ups too", async () => { await Notification.requestPermission(); desk(); });
    const desk = () => {
      b.hidden = Notification.permission !== "default";
      st.textContent = Notification.permission === "granted" ? "Desktop pop-ups are on while a My Space tab is open (and not in front)."
        : Notification.permission === "denied" ? "The browser blocks pop-ups for My Space. Allow them in the browser's site settings." : "";
    };
    desk();
    p.append(b, st);
  }
  p.append(msg);
  async function save() {
    const v = read();
    try {
      Object.assign(s, await post("/api/notify/settings", { lead: Number(v.lead), morning: v.morning, events: v.events, birthdays: v.birthdays, todos: v.todos, desktop: v.desktop, checkins: s.checkins }));
      msg.textContent = "Saved."; msg.className = "";
      window.bellPoll?.();
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }
  return p;
}
window.addEventListener("bell-changed", () => { if (typeof tab !== "undefined" && tab === "reminders") showReminders(); });
