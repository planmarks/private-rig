"use strict";
// ---------- Calendar: a month at a time. Birthdays come from Contacts. Loaded after contacts.js and uses its helpers.
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const cal = { month: null, picked: null, repeats: {} };
const MARK = { birthday: "🎂 ", todo: "☐ ", reminder: "⏰ " };

function longDay(s) {
  const d = new Date(s + "T12:00");
  return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}
function eventFields(repeats) {
  return [["title", "What", { wide: true, required: true, max: 150 }], ["date", "Day", { type: "date", required: true }],
    ["end_date", "Last day", { type: "date", note: "Only if it lasts several days." }],
    ["start", "Starts", { type: "time", note: "Leave empty for all day." }], ["end", "Ends", { type: "time" }],
    ["repeat", "Repeats", { options: Object.entries(repeats) }], ["until", "Repeats until", { type: "date" }],
    ["place", "Place", { wide: true }], ["notes", "Notes", { wide: true, rows: 3, max: 2000 }]];
}
async function editEvent(e, day) {
  return openForm(e ? e.title : "Add an event", "Save", (box, dirty) => fields(box, eventFields(cal.repeats), e || { date: day }, dirty),
    (read) => post("/api/event", { ...read(), id: e?.id || "" }));
}

function eventRow(x, withDay) {
  const d = el("div", undefined, "item"), t = el("span"), a = el("div", undefined, "acts");
  const time = x.start ? x.start + (x.end ? "–" + x.end : "") : "All day";
  t.append((MARK[x.kind] || "") + x.title,
    el("small", [withDay && longDay(x.on), x.kind === "todo" ? "To do, on " + x.list : x.kind === "reminder" ? "Reminder at " + x.start : time, x.day_of[1] > 1 && `day ${x.day_of[0]} of ${x.day_of[1]}`, x.repeat && cal.repeats[x.repeat]?.toLowerCase(), x.place].filter(Boolean).join(" · ")));
  if (x.kind !== "event") {  // it belongs to a contact or a to-do list
    const open = el("div", undefined, "open"); open.append(t); d.append(open);
    a.append(x.kind === "birthday" ? btn("Open contact", () => go("contacts")) : x.kind === "reminder" ? btn("Open reminders", () => go("reminders"))
      : btn("Open list", () => go("todo")));
  } else {
    const open = btn("", async () => { if (await editEvent(x)) showCalendar("Saved."); }, "open");
    open.append(t); d.append(open);
    a.append(btn("Remove", async () => {
      const again = x.repeat ? " It repeats: every time is removed." : "";
      if (!(await question({ title: "Remove this event?", text: `${x.title}, ${longDay(x.on)}.${again}`, ok: "Remove", danger: true }))) return;
      await post("/api/event/remove", { id: x.id }); showCalendar("Removed.");
    }));
  }
  d.append(a);
  return d;
}

async function showCalendar(note = "") {
  const now = new Date();
  cal.month ??= new Date(now.getFullYear(), now.getMonth(), 1);
  cal.picked ??= iso(now);
  const m = cal.month, first = new Date(m.getFullYear(), m.getMonth(), 1);
  const from = new Date(first); from.setDate(1 - ((first.getDay() + 6) % 7));  // the Monday before
  const to = new Date(from); to.setDate(from.getDate() + 41);
  const r = await get("/api/events", { start: iso(from), end: iso(to) });
  cal.repeats = r.repeats;
  const byDay = {};
  for (const x of r.items) (byDay[x.on] ||= []).push(x);

  const box = $("calendar"), p = el("div", undefined, "panel"), msg = el("p", note), pick = el("input");
  msg.setAttribute("role", "status");
  box.textContent = "";
  const head = el("div", undefined, "cal-head");
  const title = el("h2", m.toLocaleDateString("en-GB", { month: "long", year: "numeric" }));
  const move = (n) => { cal.month = new Date(m.getFullYear(), m.getMonth() + n, 1); showCalendar(); };
  head.append(btn("‹", () => move(-1), "small"), title, btn("›", () => move(1), "small"),
    btn("Today", () => { cal.month = null; cal.picked = null; showCalendar(); }, "small"));
  head.children[0].setAttribute("aria-label", "Previous month"); head.children[2].setAttribute("aria-label", "Next month");

  const grid = el("div", undefined, "cal-grid");
  grid.setAttribute("role", "grid");
  for (const w of WEEK) grid.append(el("div", w, "cal-wd"));
  const today = iso(now);
  for (let d = new Date(from); d <= to; d.setDate(d.getDate() + 1)) {
    const k = iso(d), items = byDay[k] || [];
    const cell = btn("", () => { cal.picked = k; showCalendar(); }, "cal-day");
    if (d.getMonth() !== m.getMonth()) cell.classList.add("other");
    if (k === today) cell.classList.add("today");
    if (k === cal.picked) cell.setAttribute("aria-pressed", "true");
    cell.setAttribute("aria-label", longDay(k) + (items.length ? `, ${items.length} event${items.length > 1 ? "s" : ""}` : ""));
    cell.append(el("span", String(d.getDate()), "n"));
    for (const x of items.slice(0, 3)) cell.append(el("span", (MARK[x.kind] || (x.start ? x.start + " " : "")) + x.title, "ev" + ({ birthday: " bd", todo: " td", reminder: " rm" }[x.kind] || "")));
    if (items.length > 3) cell.append(el("span", `+${items.length - 3} more`, "ev more"));
    if (items.length) cell.append(el("span", "•".repeat(Math.min(items.length, 3)), "dots"));
    grid.append(cell);
  }

  const tools = el("div", undefined, "tools");
  pick.type = "file"; pick.accept = ".ics"; pick.hidden = true;
  pick.onchange = async () => {
    const file = pick.files[0];
    pick.value = "";
    if (!file) return;
    try {
      const rows = await raw("/api/events/read?" + new URLSearchParams({ name: file.name }), file);
      if (!(await question({ title: `Add ${rows.length} event${rows.length === 1 ? "" : "s"}?`, ok: "Add",
        text: `Found: ${rows.slice(0, 4).map((x) => x.title).join(", ")}${rows.length > 4 ? " and more" : ""}. Events you already have are skipped. Events that ended over a year ago are left out.` }))) return;
      const { added } = await post("/api/events/add", { events: rows });
      showCalendar(`Added ${added} event${added === 1 ? "" : "s"}.`);
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  };
  tools.append(btn("Add an event", async () => { if (await editEvent(null, cal.picked)) showCalendar("Saved."); }, "main"),
    btn("Import from Google Calendar", () => pick.click()), pick);

  const list = el("div");
  list.append(el("h3", longDay(cal.picked)));
  const mine = byDay[cal.picked] || [];
  for (const x of mine) list.append(eventRow(x));
  if (!mine.length) list.append(el("p", "Nothing on this day.", "hint"));

  p.append(head, grid, tools, msg, list,
    el("p", "Google Calendar: open Settings, then Import and export, then Export. Unzip the file and import the .ics here. My Space cannot go online, so later changes in Google need a new import. Ask and Chat can tell you what is coming up and add events.", "hint"));
  box.append(p);
}
