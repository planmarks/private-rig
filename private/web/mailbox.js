"use strict";
// Incognito's forgotten accounts: which websites have written to you, read from a copy of your mailbox. The file is read here in
// the browser and is not sent anywhere: only the list of senders goes to My Space. Loaded after letters.js. Names start with mbx.
const mbx = { stop: false, busy: false, note: "", bad: false };
const MBX_WHY = [  // what a subject line says about the sender: an account, or only an order
  ["welcome", /\bwelcome\b|tere tulemast|thank(s| you) for (registering|signing up|joining|creating)|(account|registration|sign.?up).{0,30}(created|complete|successful|activated)|konto (on )?(loodud|aktiveeritud)|registreerimi|добро пожаловать|регистраци|willkommen|tervetuloa|välkommen|bienvenue/i],
  ["confirm", /(verify|confirm|activate|validate).{0,40}(e-?mail|account|address|registration|sign.?up)|(e-?mail|account).{0,20}(verification|confirmation|activation)|verification code|kinnita.{0,40}(e-?post|konto|aadress|registreeri)|подтверд/i],
  ["reset", /(reset|change|forgot|new|recover).{0,30}password|password.{0,30}(reset|changed|recovery|updated)|parool|salasõna|парол|passwort|salasana|lösenord|mot de passe/i],
  ["login", /new (sign.?in|log.?in|device)|(sign.?in|log.?in).{0,30}(attempt|alert|notification|code)|security (alert|code|notice)|sisselogimi|вход в/i],
  ["order", /\b(order|invoice|receipt|payment|purchase|booking|subscription)\b|tellimus|\barve\b|kviitung|заказ|счет/i],
];
const MBX_SAYS = { welcome: "welcome mail", confirm: "asked to confirm your email", reset: "password mail", login: "sign-in notice", order: "order or bill" };
const MBX_SKIP = /\b(spam|trash|sent|drafts?|chat)\b|rämpspost|prügikast|saadetud|mustandid|спам|корзина|отправленные/i;  // Gmail's own labels

function mbxWords(t) {  // =?utf-8?B?...?= -> text
  return t.replace(/\?=\s+=\?/g, "?==?").replace(/=\?([^?]+)\?([bq])\?([^?]*)\?=/gi, (all, set, how, x) => {
    try {
      const raw = how.toLowerCase() === "b" ? atob(x) : x.replace(/_/g, " ").replace(/=([0-9a-f]{2})/gi, (_, h) => String.fromCharCode(parseInt(h, 16)));
      return new TextDecoder(set.split("*")[0]).decode(Uint8Array.from(raw, (c) => c.charCodeAt(0)));
    } catch { return all; }
  });
}
function mbxMail(head, mine, found) {  // one mail's header lines
  const text = head.replace(/\r?\n[ \t]+/g, " "), get1 = (k) => mbxWords(new RegExp(`^${k}:[ \\t]*(.*)$`, "im").exec(text)?.[1]?.trim() || "");
  if (MBX_SKIP.test(get1("X-Gmail-Labels"))) return;
  const from = get1("From"), at = /([^\s<>"',;]+)@([a-z0-9.-]+\.[a-z0-9-]+)>?[^@]*$/i.exec(from);
  if (!at || mine.has((at[1] + "@" + at[2]).toLowerCase())) return;
  let t = Date.parse(get1("Date").replace(/\s*\([^)]*\)\s*$/, ""));
  if (!(t > 6e11 && t < Date.now() + 864e5)) t = Date.parse(/^From \S+ +(.*)$/m.exec(text)?.[1] || "");
  if (!(t > 6e11 && t < Date.now() + 864e5)) return;
  const host = at[2].toLowerCase(), day = new Date(t).toISOString().slice(0, 10), subject = get1("Subject");
  const x = found.get(host) || { host, name: "", first: day, last: day, n: 0, why: new Set(), to: new Set() };
  x.n++; if (day < x.first) x.first = day; if (day >= x.last) { x.last = day; x.name = from.split("<")[0].replace(/["']/g, "").trim() || x.name; }
  if (!/^(re|fw|fwd|vs|edasi)\s*:/i.test(subject)) for (const [k, re] of MBX_WHY) if (re.test(subject)) x.why.add(k);
  const to = [get1("Delivered-To"), get1("To"), get1("Cc")].join(" ").toLowerCase();
  for (const e of mine) if (to.includes(e)) x.to.add(e);
  found.set(host, x);
}
async function mbxRead(file, emails, say) {  // a mailbox of any size, a few megabytes at a time
  const mine = new Set(emails), found = new Map(), one = new TextDecoder("latin1"), utf = new TextDecoder("utf-8"), STEP = 4 << 20, start = /\nFrom \S.*\d\d:\d\d/g, blank = /\r?\n\r?\n/g;
  let rest = new Uint8Array(0), head = false, mails = 0;
  if (!/^\uFEFF?\s*From \S/.test(await file.slice(0, 2000).text())) throw new Error("That is not a mailbox file. It should end with .mbox. If you have a .zip file, unpack it first.");
  for (let at = 0; at < file.size; at += STEP) {
    if (mbx.stop) return null;
    const next = new Uint8Array(await file.slice(at, at + STEP).arrayBuffer()), buf = new Uint8Array(rest.length + next.length), end = at + STEP >= file.size;
    buf.set(rest); buf.set(next, rest.length);
    const s = one.decode(buf);  // one letter for one byte, so places in the text are places in the bytes
    let i = 0;
    if (!at) head = true;
    for (;;) {
      if (!head) {
        start.lastIndex = i;
        const m = start.exec(s);
        if (!m) { i = Math.max(i, s.lastIndexOf("\n", s.length - 1)); if (s.length - i > 1000) i = s.length; break; }
        i = m.index + 1; head = true;
      }
      blank.lastIndex = i;
      const m = blank.exec(s);
      if (!m && !end && s.length - i < (2 << 20)) break;  // the header goes on in the next piece
      mails++; mbxMail(utf.decode(buf.subarray(i, m ? m.index : s.length)), mine, found);
      i = m ? m.index : s.length; head = false;
      if (!m) break;
    }
    rest = buf.slice(i);
    say(Math.min(1, (at + STEP) / file.size), mails);
    await new Promise((r) => setTimeout(r));
  }
  return { mails, items: [...found.values()].sort((a, b) => b.why.size - a.why.size || b.n - a.n).slice(0, 20000).map((x) => ({ ...x, name: x.name.slice(0, 200), host: x.host.slice(0, 200), why: [...x.why], to: [...x.to].slice(0, 50) })) };
}

function mbxPanel(d) {
  const p = el("section", undefined, "panel hh"), r = d.results.mailbox, head = el("div", undefined, "inc-head"), title = el("div"), bar = el("div", undefined, "inc-bar");
  p.id = "inc-mailbox";
  title.append(el("h2", "Forgotten accounts"), el("p", r ? `${hhMany(r.items.filter((x) => x.sure).length, "website")} where ${incPerson ? incFirst() + " has" : "you have"} or had an account. Read on ${dosDay(r.time)} from ${incNum(r.mails)} mails.`
    : incYou("Which websites have written to you over the years? Your old mail knows."), "hint"));
  const file = el("input"), state = el("p", mbx.note, mbx.bad ? "error" : "hh-said"), prog = el("progress"), stop = incSmall("Stop", () => { mbx.stop = true; });
  file.type = "file"; file.hidden = true; file.setAttribute("aria-label", "Mailbox file"); state.setAttribute("role", "status"); state.hidden = !mbx.note; prog.hidden = stop.hidden = true; prog.max = 1; prog.setAttribute("aria-label", "How far the mailbox is read");
  const pick = incSmall(r ? "Read another mailbox" : "Choose the mailbox file", () => file.click(), "main");
  file.onchange = async () => {
    const f = file.files[0], who = incPerson; file.value = "";
    if (!f || mbx.busy) return;
    mbx.busy = true; mbx.stop = mbx.bad = false; pick.disabled = true; prog.hidden = stop.hidden = state.hidden = false; state.className = "hint"; state.textContent = "Reading…";
    try {
      const got = await mbxRead(f, d.targets.emails, (part, n) => { prog.value = part; state.textContent = `Reading, ${Math.round(part * 100)}%. ${incNum(n)} mails so far. Keep this page open.`; });
      if (got) { const s = await post(incUrl("/mailbox", who), got); mbx.note = `Finished. ${incNum(got.mails)} mails read, ${hhMany(s.sure, "website")} with an account. You can delete the mailbox file now: it holds all your mail.`; } else mbx.note = "Stopped. Nothing was saved.";
    } catch (e) { mbx.note = e.message; mbx.bad = true; }
    mbx.busy = false;
    if (who === incPerson && tab === "incognito") { await dosFresh(); $("inc-mailbox")?.replaceWith(mbxPanel(dos.d)); }
  };
  bar.append(pick, stop, file);
  if (r) bar.append(incSmall("Clear this list", async () => {
    if (!await question({ title: "Clear the list?", text: "The list of senders is deleted. Your marks stay, and you can read the mailbox again.", ok: "Clear", danger: true })) return;
    try { await post(incUrl("/mailbox/clear"), {}); mbx.note = ""; await dosFresh(); $("inc-mailbox")?.replaceWith(mbxPanel(dos.d)); } catch (e) { await question({ title: "Not cleared", text: e.message, ok: "OK" }); }
  }));
  head.append(title, bar); p.append(head, prog, state);
  const how = el("details"), ol = el("ol"); how.append(el("summary", "How to get the mailbox file"), ol);
  const g = el("li", "Gmail: open "); g.append(incLink("Google Takeout", "https://takeout.google.com/"), " and choose only Mail. Google sends a link when it is ready, which can take hours. Unpack the .zip and choose the file that ends with .mbox.");
  ol.append(g, el("li", "Outlook, Apple Mail and others: add the account to the free program Thunderbird. It keeps each folder as a mailbox file without an ending; its Help menu, Troubleshooting Information, shows the profile folder. Choose the file named INBOX."),
    el("li", "The file is read in this browser. Only the names of the websites, dates and numbers are saved. No subject or text of a mail is."));
  how.open = !r; p.append(how);
  if (!r) return p;
  const line = (x, sure) => {
    const u = "account/https://" + x.host, row = el("div", undefined, "item inc-row"), t = el("span", x.name && x.name.toLowerCase() !== x.host ? `${x.name} (${x.host})` : x.host), old = Date.now() - Date.parse(x.last) > 2 * 365 * 864e5;
    t.append(el("small", [`last mail ${incDate(x.last)}`, `first ${incDate(x.first)}`, hhMany(x.n, "mail"), x.why.map((w) => MBX_SAYS[w]).join(", ")].filter(Boolean).join(" · "), sure && old ? "hh-bad" : ""));
    row.append(t, dosButtons(u), incLink("Open", "https://" + x.host), incSmall("Deletion letter", () => ltrWrite("erase", null, { found: "https://" + x.host })));
    return dosRow(row, u);
  };
  const part = (rows, sure, first) => { const out = rows.slice(0, first).map((x) => line(x, sure)); if (rows.length > first) out.push(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(first).map((x) => line(x, sure))))); return out; };
  const yes = r.items.filter((x) => x.sure), no = r.items.filter((x) => !x.sure);
  if (yes.length) p.append(el("h3", "They welcomed you, or wrote about a password or a sign-in"), el("p", "The longest silent ones come first. A false mail can also claim to be about your account, so open the site yourself and not from an old mail.", "hint inc-src"), ...part(yes, true, 8));
  else p.append(el("p", "No mail about an account was found."));
  if (no.length) { const x = el("details"); x.append(el("summary", `${hhMany(no.length, "other sender")}: newsletters, shops and people`), el("p", "Mark one Correct if you have an account there. Then it is in the report too.", "hint inc-src"), ...part(no, false, 15)); p.append(x); }
  return p;
}
