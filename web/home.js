"use strict";
// ---------- The tiles of the dashboard: which show, their order and width, and the month calendar. Loaded after app.js.
// Every name here starts with ho. The choice is kept on the computer, so every device shows the same dashboard.

let hoTiles = [];
const HO_BOX = { clock: "clock", now: "now", calendar: "month", today: "today", prices: "prices", news: "welcome" };
const HO_NAMES = { clock: "Clock", now: "Weather", calendar: "Calendar (month)", today: "My day, from My Space", prices: "Markets", news: "Recent news" };

function hoApply() {
  $("widgets").append(...hoTiles.map((t) => $(HO_BOX[t.id])).filter((e, i) => $("widgets").children[i] !== e));  // moved only when needed: a moved frame loads again
  for (const t of hoTiles) {
    const e = $(HO_BOX[t.id]);
    e.classList.remove("small", "medium", "wide");
    e.classList.add(t.size);
    e.classList.toggle("off", !t.on || (t.id === "today" && !LOCAL));  // My Space opens only on the computer itself
  }
  if (hoTiles.find((t) => t.id === "today")?.on && LOCAL) { if (!$("today").firstChild) todayFrame(); } else $("today").textContent = "";
}
async function hoLoad() {
  let d;
  try { d = await api("/api/home"); } catch { return; }
  hoTiles = d.tiles;
  try {  // the older switch for My Space's day was kept in this browser
    if (localStorage.getItem("today") === "0") { hoTiles.find((t) => t.id === "today").on = false; await hoSave(); }
    localStorage.removeItem("today");
  } catch { /* no storage */ }
  hoApply();
}
async function hoSave() {
  try { hoTiles = (await api("/api/home", { tiles: hoTiles })).tiles; $("ho-state").textContent = "Saved."; }
  catch (e) { $("ho-state").textContent = e.message; }
}
async function hoChanged() { await hoSave(); hoApply(); hoList(); }

// ---------- the editor
function hoList() {
  const box = $("ho-list");
  box.textContent = "";
  hoTiles.forEach((t, i) => {
    const li = el("li"), l = el("label", undefined, "check"), c = el("input"), s = el("select");
    c.type = "checkbox"; c.checked = t.on;
    c.onchange = () => { t.on = c.checked; hoChanged(); };
    l.append(c, " " + HO_NAMES[t.id]);
    for (const [v, n] of [["small", "Quarter"], ["medium", "Half"], ["wide", "Full width"]]) s.append(Object.assign(el("option", n), { value: v }));
    s.value = t.size; s.setAttribute("aria-label", "Width of " + HO_NAMES[t.id]);
    s.onchange = () => { t.size = s.value; hoChanged(); };
    const move = (by, text) => {
      const b = el("button", by < 0 ? "↑" : "↓", "small");
      b.type = "button"; b.disabled = i + by < 0 || i + by >= hoTiles.length; b.setAttribute("aria-label", `Move ${HO_NAMES[t.id]} ${text}`);
      b.onclick = () => { hoTiles.splice(i + by, 0, hoTiles.splice(i, 1)[0]); hoChanged(); };
      return b;
    };
    li.append(l, s, move(-1, "up"), move(1, "down"));
    box.append(li);
  });
}
$("ho-edit").onclick = $("ho-edit2").onclick = async () => { $("ho-state").textContent = ""; await hoLoad(); hoList(); $("ho-dialog").showModal(); };
$("ho-close").onclick = () => $("ho-dialog").close();
$("ho-reset").onclick = () => { hoTiles = []; hoChanged(); };

// ---------- the month
let hoShown = null;  // the first day of the month on show, or null for this month
function hoMonth() {
  const now = new Date(), first = hoShown || new Date(now.getFullYear(), now.getMonth(), 1), box = $("month-days");
  $("month-name").textContent = first.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  box.textContent = "";
  for (const d of ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]) box.append(el("span", d, "head"));
  const day = new Date(first);
  day.setDate(1 - ((first.getDay() + 6) % 7));  // the week starts on Monday
  do {
    for (let i = 0; i < 7; i++) {
      const s = el("span", String(day.getDate()), day.getMonth() === first.getMonth() ? "" : "other");
      if (day.toDateString() === now.toDateString()) { s.className = "now"; s.setAttribute("aria-current", "date"); }
      box.append(s);
      day.setDate(day.getDate() + 1);
    }
  } while (day.getMonth() === first.getMonth());
}
function hoTurn(by) {
  const now = new Date(), f = hoShown || new Date(now.getFullYear(), now.getMonth(), 1);
  hoShown = by ? new Date(f.getFullYear(), f.getMonth() + by, 1) : null;
  hoMonth();
}
$("month-back").onclick = () => hoTurn(-1);
$("month-next").onclick = () => hoTurn(1);
$("month-name").onclick = () => hoTurn(0);
setInterval(() => { if (!hoShown && atHome()) hoMonth(); }, 60000);
hoMonth();
