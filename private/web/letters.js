"use strict";
// Incognito's letters to data brokers and any other website: written here, sent by you from your own mail program. Loaded after household.js.
// Names start with ltr.
const LTR_KINDS = { erase: "Delete my data", access: "Ask what they have", remind: "Reminder", complain: "Complaint" };
const ltrDay = (t) => new Date(t * 1000).toLocaleDateString("en-GB");
const ltrNext = (b) => (b.status === "asked" && b.next && b.late ? b.next : "erase");

async function ltrFresh() {  // after a letter or a status: the numbers, the report and the companies
  await dosFresh();
  $("inc-brokers")?.replaceWith(incBrokers(dos.d));
}
function ltrWhen(b) {  // the line under a company's name
  if (b.status !== "asked") return "";
  const last = b.letters[b.letters.length - 1], sent = `${last ? { erase: b.engine ? "Request" : "Letter", access: "Question", remind: "Reminder", complain: "Complaint" }[last.kind] : "Letter"} sent ${ltrDay(last ? last.time : b.time)}`;
  return b.due ? `${sent} · ${b.late ? "no answer, it was due" : "answer due"} ${ltrDay(b.due)}` : sent;
}
async function ltrAll(rows) {  // one company after another
  let n = 0;
  for (const b of rows) { n++; if (!await ltrWrite("erase", b, { count: `${n} of ${rows.length}: ` })) break; }  // closing the window stops; Skip goes on
}
const ltrLeak = (name, domain) => (/^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/i.test(domain || "") ? [incSmall("Ask what leaked", () => ltrWrite("access", null, { leak: name }))] : []);  // a list of many leaks has no company to ask
// b: the company, or nothing for a letter to any website (name), about a leak (leak) or to the Internet Archive about a page (copy)
async function ltrWrite(kind, b, { found = b?.found || "", count = "", leak = "", copy = "", name = "" } = {}) {
  if (!b && !name && found) try { name = new URL(found.trim().split("\n")[0]).hostname.replace(/^www\./, ""); } catch { /* not an address: you write it */ }
  let d, show = null, lang = "", no = 0, skip = false;
  const ask = () => post(incUrl("/letter"), { kind, id: b?.id || "", lang, show, found, leak, copy_of: copy, name });
  try { d = await ask(); } catch (e) { await question({ title: "No letter", text: e.message, ok: "OK" }); return false; }
  const done = await openForm(count + (b ? b.name : leak ? `Ask ${d.company} what leaked` : copy ? "Old copies in the Internet Archive" : "Letter to a website"), "I sent it", (box) => {
    const msg = el("p", "", "hint"); msg.setAttribute("role", "status");
    const pick = el("div", undefined, "inc-bar"), langs = el("select"), who = el("div", undefined, "ltr-who"), acts = el("div", undefined, "inc-bar");
    const field = (label, i) => { const l = el("label", label), x = el("div", undefined, "ltr-field"); i.id = "ltr-" + label.toLowerCase().replace(/[^a-z]+/g, "-"); l.htmlFor = i.id; x.append(l, i); return x; };
    const firm = el("input"), firmRow = field("Website or company", firm); firm.maxLength = 300; firm.autocomplete = "off"; firm.value = name; firm.placeholder = "example.ee"; firmRow.hidden = !!(b || leak || copy);
    firm.onchange = () => { name = firm.value; again(); };
    const to = el("input"), subject = el("input"), body = el("textarea"), where = el("textarea");
    to.type = "email"; to.autocomplete = "off"; to.placeholder = leak ? "The privacy address from their website" : "Not known: use their form, or write the address here"; subject.maxLength = 200; subject.autocomplete = "off"; body.rows = 14; body.maxLength = 12000;
    where.rows = 2; where.maxLength = 3000; where.value = found; where.placeholder = leak ? "Leave empty, or write what you want to know most" : "For example the address of the page about you, or “my mobile number on my profile”";
    langs.setAttribute("aria-label", "Language");
    for (const [v, t] of [["en", "English"], ["et", "Estonian"]]) langs.append(Object.assign(el("option", t), { value: v }));
    const fill = () => {
      subject.value = d.subject; body.value = d.body; langs.value = d.lang; langs.disabled = kind === "complain" || !!(copy || b?.copy);
      toRow.hidden = mail.hidden = toCopy.hidden = kind === "complain"; form.textContent = kind === "complain" ? "Open the Inspectorate's form" : leak || !b ? "Open their website" : "Open their form"; form.href = d.form || "#"; form.hidden = !d.form;
      hint.textContent = kind === "complain" ? "For Estonia's Data Protection Inspectorate, in Estonian. Use their form, or save this as a document, sign it digitally and send it to info@aki.ee with your letters attached."
        : leak ? "Look for a privacy address in the privacy policy on their website and write it below. Then open the letter in your mail program and press Send there. Come back and press “I sent it”: the month they have is counted from then."
        : copy ? "The Archive's help page asks for requests at this address. It looks at each one and promises nothing beforehand. Open the letter in your mail program, press Send there, then come back and press “I sent it”."
        : "Nothing is sent from here. Open it in your mail program and press Send there. Then come back and press “I sent it”.";
      early.hidden = !(b?.due && !b.late && (kind === "remind" || kind === "complain"));
    };
    const again = async () => {
      const mine = ++no;
      try { const x = await ask(); if (mine !== no) return; d = x; fill(); msg.textContent = ""; } catch (e) { msg.className = "error"; msg.textContent = e.message; }
    };
    const early = el("p", b?.due ? `This is early: they have until ${ltrDay(b.due)} to answer.` : "", "error"), hint = el("p", "", "hint"), toRow = field("To", to), mail = el("a", "Open in my mail program", "inc-pill ltr-mail"), form = incLink("", "#");
    if (b) {
      const kinds = b.engine ? ["complain"] : b.status === "asked" ? ["remind", "complain", "erase", "access"] : ["erase", "access"];
      for (const k of kinds) {
        const c = btn(LTR_KINDS[k], () => { kind = k; pick.querySelectorAll(".chip").forEach((x) => x.setAttribute("aria-pressed", String(x === c))); again(); }, "chip");
        c.setAttribute("aria-pressed", String(k === kind)); pick.append(c);
      }
    }
    pick.append(langs);
    langs.onchange = () => { lang = langs.value; again(); };
    for (const c of d.choices) {
      const l = el("label", undefined, "check"), i = el("input"); i.type = "checkbox"; i.checked = c.on; i.value = c.value;
      i.onchange = () => { show = [...who.querySelectorAll("input:checked")].map((x) => x.value); again(); };
      l.append(i, " " + c.value); who.append(l);
    }
    where.onchange = () => { found = where.value; again(); };
    mail.onclick = () => { mail.href = `mailto:${encodeURIComponent(to.value.trim()).replace("%40", "@")}?subject=${encodeURIComponent(subject.value)}&body=${encodeURIComponent(body.value.replace(/\n/g, "\r\n"))}`; };
    mail.href = "mailto:";
    const copyIt = (name, what) => incSmall(name, async () => { await navigator.clipboard.writeText(what()); msg.className = "hint"; msg.textContent = "Copied."; });
    acts.append(mail, copyIt("Copy the text", () => body.value), copyIt("Copy the subject", () => subject.value), form);
    const toCopy = copyIt("Copy the address", () => to.value); acts.append(toCopy);
    to.value = d.to;
    const more = el("details"); more.append(el("summary", "Details of you in the letter"), el("p", "Give only what they need to find you. What you tick is told to the company.", "hint"), who);
    if (count) acts.append(incSmall("Skip this one", () => { skip = true; $("form").close(); }));
    const whereRow = field(leak ? "Anything to add" : "What you found, and where", where); whereRow.hidden = !!(copy || b?.copy);
    box.append(pick, early, hint, firmRow, toRow, field("Subject", subject), whereRow, more, field("Letter", body), acts, msg);
    fill();
    if (b?.status === "asked") box.append(ltrPast(b));
    return () => ({ to: to.value.trim(), name: firm.value.trim() });
  }, async (read) => {
    const x = read();
    await post(incUrl("/letter/sent"), { id: b?.id || "", kind, to: kind === "complain" ? "" : x.to, name: x.name, found, leak, copy_of: copy, lang: d.lang, show: d.choices.filter((c) => c.on).map((c) => c.value) });
    return true;
  });
  if (done) await ltrFresh();
  return done || skip;
}
function ltrPast(b) {  // what was sent before, and what to do if they asked for more time
  const box = el("div", undefined, "ltr-past"), l = el("label", undefined, "check"), i = el("input");
  box.append(el("h3", "Until now"));
  for (const x of b.letters) box.append(el("p", `${ltrDay(x.time)}: ${b.engine && x.kind === "erase" ? "Request" : LTR_KINDS[x.kind]}${x.to ? ", to " + x.to : ""}`, "hint"));
  const act = async (path, body) => { try { await post(incUrl(path), body); $("form").close(); await ltrFresh(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  i.type = "checkbox"; i.checked = b.more; i.onchange = () => act("/letter/more", { id: b.id, yes: i.checked });
  l.append(i, " They wrote that they need more time (up to two more months)");
  box.append(l);
  if (b.letters.length) box.append(incSmall("Take back the last letter", () => act("/letter/undo", { id: b.id })));
  return box;
}

// ---------- letters to everyone who is not in the list of data brokers
function ltrPanel(d) {
  const p = el("section", undefined, "panel hh"), head = el("div", undefined, "inc-head"), title = el("div"), asks = d.asks.filter((b) => !b.engine), open = asks.filter((b) => b.status !== "done"), done = asks.filter((b) => b.status === "done"), late = open.filter((b) => b.late).length;
  p.id = "inc-letters";
  title.append(el("h2", "Letters to other websites"), el("p", "Ask any website or company to delete your data. They have one month to answer, and it is counted here.", "hint"));
  head.append(title, incSmall("Write a letter", () => ltrWrite("erase"), "main")); p.append(head);
  if (late) p.append(el("p", `${late === 1 ? "1 has" : late + " have"} not answered in time.`, "error"));
  const settle = async (b, what) => { try { await post(incUrl("/letter/settle"), { id: b.id, what }); await ltrFresh(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  const line = (b) => {
    const x = el("div", undefined, "item inc-row"), t = el("span", b.name), about = b.copy ? "copies of " + b.copy : b.leak ? "what leaked" : b.found.split("\n")[0], acts = el("div", undefined, "acts");
    t.append(el("small", b.status === "done" ? `Closed ${ltrDay(b.closed)}` : ltrWhen(b), b.late ? "hh-bad" : "")); if (about) t.append(el("small", about));
    if (b.status === "done") acts.append(incSmall("Open again", () => settle(b, "asked")), incSmall("Delete", async () => { if (await question({ title: "Delete it from the list?", text: `The dates of your letters to ${b.name} are deleted here. The letters in your mail program stay.`, ok: "Delete", danger: true })) await settle(b, "delete"); }));
    else acts.append(incSmall(b.late && b.next === "complain" ? "Complain" : b.late ? "Send a reminder" : "Letters", () => ltrWrite(b.next || "remind", b), b.late ? "main" : ""), incSmall("They did it", () => settle(b, "done")));
    x.append(t, acts); return x;
  };
  p.append(...open.sort((a, b) => b.late - a.late || (a.due || 9e12) - (b.due || 9e12)).map(line));
  if (done.length) { const x = el("details"); x.append(el("summary", `Closed (${done.length})`), ...done.map(line)); p.append(x); }
  return p;
}
