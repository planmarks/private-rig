"use strict";
// ---------- To-do lists. Loaded after calendar.js and uses its helpers (iso, longDay) and business.js's (fields, openForm).
const td = { lists: [], sel: null };

async function editItem(list, it) {
  return openForm(it.text, "Save", (box, dirty) => fields(box, [["text", "To do", { wide: true, required: true }],
    ["due", "Due", { type: "date", note: "Items with a due day also show in the Calendar." }], ["note", "Note", { wide: true, rows: 3, max: 1000 }]], it, dirty),
  (read) => post("/api/todo/item", { list: list.id, id: it.id, ...read() }));
}
async function nameList(list) {
  const name = await question({ title: list ? "Rename the list" : "New list", label: "Name", value: list?.name || "", ok: list ? "Rename" : "Make list" });
  if (!name?.trim()) return null;
  return post("/api/todo/list", { id: list?.id || "", name: name.trim() });
}

async function showTodo(note = "") {
  td.lists = await get("/api/todo");
  if (!td.lists.find((x) => x.id === td.sel)) td.sel = td.lists[0]?.id || null;
  const box = $("todo"), p = el("div", undefined, "panel"), msg = el("p", note);
  msg.setAttribute("role", "status");
  box.textContent = "";
  p.append(el("h2", "To-do lists"));
  const chips = el("div", undefined, "tools");
  chips.setAttribute("role", "group"); chips.setAttribute("aria-label", "Lists");
  for (const x of td.lists) {
    const open = x.items.filter((it) => !it.done).length;
    const b = btn(x.name + (open ? ` · ${open}` : ""), () => { td.sel = x.id; showTodo(); }, "chip");
    b.setAttribute("aria-pressed", x.id === td.sel);
    chips.append(b);
  }
  chips.append(btn("+ New list", async () => {
    try { const x = await nameList(); if (x) { td.sel = x.id; showTodo(); } } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  }, "small more"));
  p.append(chips, msg);
  const list = td.lists.find((x) => x.id === td.sel);
  if (!list) {
    p.append(el("p", "No lists yet. Make one, such as Shopping or Home, or ask in Ask: \"Add milk and eggs to my shopping list\".", "hint"));
    box.append(p);
    return;
  }

  const add = el("form", undefined, "td-add"), text = el("input"), due = el("input");
  text.placeholder = `Add to ${list.name}`; text.maxLength = 300; text.setAttribute("aria-label", "New item"); text.autocomplete = "off";
  due.type = "date"; due.setAttribute("aria-label", "Due day (if any)");
  const go2 = el("button", "Add", "main");
  add.append(text, due, go2);
  add.onsubmit = async (ev) => {
    ev.preventDefault();
    if (!text.value.trim()) return;
    try { await post("/api/todo/item", { list: list.id, text: text.value.trim(), due: due.value }); await showTodo(); $("todo").querySelector(".td-add input")?.focus(); }
    catch (e) { msg.textContent = e.message; msg.className = "error"; }
  };

  const items = el("div"), today = iso(new Date());
  for (const it of list.items) {
    const d = el("div", undefined, "item td-item" + (it.done ? " done" : "")), lab = el("label", undefined, "open"), c = el("input"), t = el("span");
    c.type = "checkbox"; c.checked = it.done;
    c.onchange = async () => { await post("/api/todo/item", { list: list.id, id: it.id, done: c.checked }); showTodo(); };
    const late = it.due && !it.done && it.due < today;
    t.append(it.text, ...(it.due || it.note ? [el("small", [it.due && (late ? "Overdue: " : "Due ") + longDay(it.due), it.note].filter(Boolean).join(" · "), late ? "late" : "")] : []));
    lab.append(c, t);
    const a = el("div", undefined, "acts");
    a.append(btn("Edit", async () => { if (await editItem(list, it)) showTodo("Saved."); }),
      btn("✕", async () => { await post("/api/todo/item/remove", { list: list.id, id: it.id }); showTodo(); }));
    a.lastChild.setAttribute("aria-label", "Remove " + it.text);
    d.append(lab, a); items.append(d);
  }
  if (!list.items.length) items.append(el("p", "Nothing on this list.", "hint"));

  const done = list.items.filter((it) => it.done).length, tools = el("div", undefined, "tools");
  const pin = btn(list.home ? "Shown on Chat home ✓" : "Show on Chat home", async () => {
    await post("/api/todo/list", { id: list.id, name: list.name, home: !list.home }); showTodo(list.home ? "No longer on Chat home." : "It shows on Chat's home screen now.");
  });
  pin.setAttribute("aria-pressed", !!list.home);
  tools.append(pin);
  tools.append(btn("Rename", async () => { try { if (await nameList(list)) showTodo(); } catch (e) { msg.textContent = e.message; msg.className = "error"; } }),
    btn("Remove list", async () => {
      if (!(await question({ title: `Remove ${list.name}?`, text: `The list and its ${list.items.length} items go. An earlier version of To-do lists.md stays in About me.`, ok: "Remove", danger: true }))) return;
      await post("/api/todo/list/remove", { id: list.id }); showTodo("Removed.");
    }));
  if (done) tools.prepend(btn(`Clear ${done} done`, async () => { await post("/api/todo/clear", { list: list.id }); showTodo(); }));
  p.append(add, items, tools, el("p", "Ask and Chat can read your lists, add to them and tick things off, such as \"Mark milk as done on my shopping list\".", "hint"));
  box.append(p);
}
