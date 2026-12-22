"use strict";
// ---------- Contacts: people you know. Loaded after business.js and uses its helpers (fields, openForm, raw).
const PERSON = [["first", "First name"], ["last", "Last name"], ["relationship", "Relationship", { hint: "Friend, colleague, grandmother…" }],
  ["birthday", "Birthday", { hint: "1950-03-12, or 03-12 without the year", max: 40 }],
  ["companies", "Company", { rows: 2, hint: "One per line", max: 2000 }],
  ["personal_emails", "Personal email", { rows: 2, hint: "One per line", max: 2000 }],
  ["business_emails", "Business email", { rows: 2, hint: "One per line", max: 2000 }],
  ["phones", "Phone number", { rows: 2, hint: "One per line", max: 2000 }],
  ["address", "Address", { wide: true }],
  ["origin", "Origin of this card", { options: Object.entries(ORIGINS), value: "me" }],
  ["social", "Social profiles", { rows: 3, wide: true, hint: "Links or usernames, one per line", max: 4000 }]];
const MANY = ["companies", "personal_emails", "business_emails", "phones", "social"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
let people = [];

const personName = (c) => [c.first, c.last].filter(Boolean).join(" ");
function bday(b, withYear = true) {
  if (!b) return "";
  const [y, m, d] = b.startsWith("--") ? ["", ...b.slice(2).split("-")] : b.split("-");
  return `${Number(d)} ${MONTHS[Number(m) - 1]}${y && withYear ? " " + y : ""}`;
}
// days until the next birthday, and the age then (or null)
function nextBday(b) {
  const [y, m, d] = b.startsWith("--") ? ["", ...b.slice(2).split("-")] : b.split("-");
  const now = new Date(), today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  let at = new Date(today.getFullYear(), m - 1, d);
  if (at < today) at = new Date(today.getFullYear() + 1, m - 1, d);
  return { days: Math.round((at - today) / 864e5), age: y ? at.getFullYear() - Number(y) : null };
}

async function editPerson(c) {
  const shown = c ? { ...c, ...Object.fromEntries(MANY.map((k) => [k, c[k].join("\n")])) } : {};
  return openForm(c ? personName(c) : "Add a contact", "Save", (box, dirty) => {
    const read = fields(box, PERSON, shown, dirty);
    if (c) box.append(linksBox("contact:" + c.id, personName(c)));
    return read;
  },
    (read) => {
      const d = read();
      for (const k of MANY) d[k] = d[k].split("\n").map((x) => x.trim()).filter(Boolean);
      return post("/api/contact", { ...d, id: c?.id || "" });
    });
}

async function showContacts(note = "") {
  const by = await topicsBy();
  ({ contacts: people } = await get("/api/contacts"));
  const box = $("contacts");
  box.textContent = "";
  const p = el("div", undefined, "panel"), msg = el("p", note), list = el("div"), find = el("input"), pick = el("input");
  msg.setAttribute("role", "status");
  p.append(el("h2", "Contacts"));
  const soon = people.filter((c) => c.birthday).map((c) => ({ c, ...nextBday(c.birthday) })).filter((x) => x.days <= 30).sort((a, b) => a.days - b.days);
  if (soon.length) {
    const s = el("p", "🎂 ", "hint");
    s.append(soon.slice(0, 6).map((x) => `${personName(x.c)} ${x.days === 0 ? "today" : x.days === 1 ? "tomorrow" : `in ${x.days} days`}`
      + (x.age ? ` (turns ${x.age})` : "")).join(" · "));
    p.append(s);
  }
  const tools = el("div", undefined, "tools");
  pick.type = "file"; pick.accept = ".vcf,.csv,.xlsx"; pick.hidden = true;
  pick.onchange = async () => {
    const file = pick.files[0];
    pick.value = "";
    if (!file) return;
    try {
      const rows = await raw("/api/contacts/read?" + new URLSearchParams({ name: file.name }), file);
      const names = rows.slice(0, 5).map(personName).join(", ");
      if (!(await question({ title: `Add ${rows.length} contact${rows.length === 1 ? "" : "s"}?`, ok: "Add",
        text: `Found: ${names}${rows.length > 5 ? " and more" : ""}. People you already have, with nothing new, are skipped.` }))) return;
      const { added } = await post("/api/contacts/add", { contacts: rows });
      await showContacts(`Added ${added} contact${added === 1 ? "" : "s"}.`);
    } catch (e) { msg.textContent = e.message; msg.className = "error"; }
  };
  tools.append(btn("Add a contact", async () => { if (await editPerson()) showContacts("Saved."); }, "main"),
    btn("Import", () => pick.click()), pick);
  find.type = "search"; find.placeholder = "Find a contact, or a topic"; find.setAttribute("aria-label", "Find a contact");
  find.oninput = () => draw();
  const draw = () => {
    list.textContent = "";
    const q = find.value.trim().toLowerCase();
    for (const c of people.filter((x) => (JSON.stringify(x) + (by.get("contact:" + x.id) || []).join(" ")).toLowerCase().includes(q))) {
      const d = el("div", undefined, "item person"), t = el("span"), a = el("div", undefined, "acts");
      const open = btn("", async () => { if (await editPerson(c)) showContacts("Saved."); }, "open");
      const face = el("span", ((c.first[0] || "") + (c.last[0] || "")).toUpperCase() || "?", "face");
      face.setAttribute("aria-hidden", "true");
      t.append(personName(c), el("small", [c.relationship, c.companies[0], c.phones[0], c.personal_emails[0] || c.business_emails[0],
        c.birthday && "🎂 " + bday(c.birthday, false)].filter(Boolean).join(" · ")));
      open.append(face, t);
      a.append(topicBit("contact:" + c.id, by, personName(c)), btn("Remove", async () => {
        if (!(await question({ title: "Remove this contact?", text: `${personName(c)} leaves your contacts. An earlier version of Contacts.md stays in About me.`, ok: "Remove", danger: true }))) return;
        await post("/api/contact/remove", { id: c.id }); showContacts("Removed.");
      }));
      d.append(open, a); list.append(d);
    }
    if (!list.children.length) list.append(el("p", people.length ? "Nothing found." : "No contacts yet. Add one, import a file, or ask in Ask: \"Add Mari Tamm to my contacts, her phone is…\"", "hint"));
  };
  draw();
  p.append(tools, msg, find, list,
    el("p", "Import a vCard (.vcf) from your phone or Google Contacts (Export, then vCard), or a CSV or Excel file. Ask and Chat can look people up and add new ones.", "hint"));
  box.append(p);
}
