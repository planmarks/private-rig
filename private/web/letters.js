"use strict";
// Incognito's letters to data brokers: written here, sent by you from your own mail program. Loaded after household.js.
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
  const last = b.letters[b.letters.length - 1], sent = `${last ? { erase: "Letter", access: "Question", remind: "Reminder", complain: "Complaint" }[last.kind] : "Letter"} sent ${ltrDay(last ? last.time : b.time)}`;
  return b.due ? `${sent} · ${b.late ? "no answer, it was due" : "answer due"} ${ltrDay(b.due)}` : sent;
}
async function ltrAll(rows) {  // one company after another
  let n = 0;
  for (const b of rows) { n++; if (!await ltrWrite("erase", b, "", `${n} of ${rows.length}: `)) break; }  // closing the window stops; Skip goes on
}
const ltrLeak = (name, domain) => (/^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/i.test(domain || "") ? [incSmall("Ask what leaked", () => ltrWrite("access", null, "", "", name))] : []);  // a list of many leaks has no company to ask
async function ltrWrite(kind, b, found = "", count = "", leak = "") {  // b: the company, or nothing for a letter to any website or about a leak
  let d, show = null, lang = "", no = 0, skip = false;
  const ask = () => post(incUrl("/letter"), { kind, id: b?.id || "", lang, show, found, leak });
  try { d = await ask(); } catch (e) { await question({ title: "No letter", text: e.message, ok: "OK" }); return false; }
  const done = await openForm(count + (b ? b.name : leak ? `Ask ${d.company} what leaked` : "Letter to a website"), b ? "I sent it" : "Copy the letter", (box) => {
    const msg = el("p", "", "hint"); msg.setAttribute("role", "status");
    const pick = el("div", undefined, "inc-bar"), langs = el("select"), who = el("div", undefined, "ltr-who"), acts = el("div", undefined, "inc-bar");
    const field = (label, i) => { const l = el("label", label), x = el("div", undefined, "ltr-field"); i.id = "ltr-" + label.toLowerCase().replace(/[^a-z]+/g, "-"); l.htmlFor = i.id; x.append(l, i); return x; };
    const to = el("input"), subject = el("input"), body = el("textarea"), where = el("textarea");
    to.type = "email"; to.autocomplete = "off"; to.placeholder = leak ? "The privacy address from their website" : "Not known: use their form, or write the address here"; subject.maxLength = 200; subject.autocomplete = "off"; body.rows = 14; body.maxLength = 12000;
    where.rows = 2; where.maxLength = 3000; where.value = found; where.placeholder = leak ? "Leave empty, or write what you want to know most" : "For example the address of the page about you, or “my mobile number on my profile”";
    langs.setAttribute("aria-label", "Language");
    for (const [v, t] of [["en", "English"], ["et", "Estonian"]]) langs.append(Object.assign(el("option", t), { value: v }));
    const fill = () => {
      subject.value = d.subject; body.value = d.body; langs.value = d.lang; langs.disabled = kind === "complain";
      toRow.hidden = mail.hidden = toCopy.hidden = kind === "complain"; form.textContent = kind === "complain" ? "Open the Inspectorate's form" : leak ? "Open their website" : "Open their form"; form.href = d.form || "#"; form.hidden = !d.form;
      hint.textContent = kind === "complain" ? "For Estonia's Data Protection Inspectorate, in Estonian. Use their form, or save this as a document, sign it digitally and send it to info@aki.ee with your letters attached."
        : leak ? "Look for a privacy address in the privacy policy on their website and write it below. Then open the letter in your mail program and press Send there. Incognito does not count the deadline for this one: they have one month."
        : "Nothing is sent from here. Open it in your mail program and press Send there. Then come back and press “I sent it”.";
      early.hidden = !(b?.due && !b.late && (kind === "remind" || kind === "complain"));
    };
    const again = async () => {
      const mine = ++no;
      try { const x = await ask(); if (mine !== no) return; d = x; fill(); msg.textContent = ""; } catch (e) { msg.className = "error"; msg.textContent = e.message; }
    };
    const early = el("p", b?.due ? `This is early: they have until ${ltrDay(b.due)} to answer.` : "", "error"), hint = el("p", "", "hint"), toRow = field("To", to), mail = el("a", "Open in my mail program", "inc-pill ltr-mail"), form = incLink("", "#");
    if (b) {
      const kinds = b.status === "asked" ? ["remind", "complain", "erase", "access"] : ["erase", "access"];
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
    const copy = (name, what) => incSmall(name, async () => { await navigator.clipboard.writeText(what()); msg.className = "hint"; msg.textContent = "Copied."; });
    acts.append(mail, copy("Copy the text", () => body.value), copy("Copy the subject", () => subject.value), form);
    const toCopy = copy("Copy the address", () => to.value); if (b) acts.append(toCopy);
    to.value = d.to;
    const more = el("details"); more.append(el("summary", "Details of you in the letter"), el("p", "Give only what they need to find you. What you tick is told to the company.", "hint"), who);
    if (count) acts.append(incSmall("Skip this one", () => { skip = true; $("form").close(); }));
    box.append(pick, early, hint, toRow, field("Subject", subject), field(leak ? "Anything to add" : "What you found, and where", where), more, field("Letter", body), acts, msg);
    fill();
    if (b?.status === "asked") box.append(ltrPast(b));
    return () => ({ to: to.value.trim(), text: body.value });
  }, async (read) => {
    const x = read();
    if (b) await post(incUrl("/letter/sent"), { id: b.id, kind, to: kind === "complain" ? "" : x.to }); else await navigator.clipboard.writeText(x.text);
    return true;
  });
  if (done && b) await ltrFresh();
  return done || skip;
}
function ltrPast(b) {  // what was sent before, and what to do if they asked for more time
  const box = el("div", undefined, "ltr-past"), l = el("label", undefined, "check"), i = el("input");
  box.append(el("h3", "Until now"));
  for (const x of b.letters) box.append(el("p", `${ltrDay(x.time)}: ${LTR_KINDS[x.kind]}${x.to ? ", to " + x.to : ""}`, "hint"));
  const act = async (path, body) => { try { await post(incUrl(path), body); $("form").close(); await ltrFresh(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  i.type = "checkbox"; i.checked = b.more; i.onchange = () => act("/letter/more", { id: b.id, yes: i.checked });
  l.append(i, " They wrote that they need more time (up to two more months)");
  box.append(l);
  if (b.letters.length) box.append(incSmall("Take back the last letter", () => act("/letter/undo", { id: b.id })));
  return box;
}
