"use strict";
// Incognito's forgotten accounts: which websites have written to you, read from a copy of your mailbox. The file is read here in
// the browser: the list of senders and the text of a few mails about each account go to My Space on this computer, nothing goes
// further. Loaded after letters.js. Names start with mbx.
const mbx = { stop: false, busy: false, note: "", bad: false, part: 0, who: "" };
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
const MBX_KEEP = 4, MBX_ROOM = 400000;  // mails for each website, and how much of one is read
const mbxGet = (head, k) => new RegExp(`^${k}:[ \\t]*(.*)$`, "im").exec(head.replace(/\r?\n[ \t]+/g, " "))?.[1]?.trim() || "";
function mbxDoc(html) {  // a mail as a page that is never shown. Its styles go first: the browser would report each one, and thousands of reports stop the page
  const [top, ...rest] = html.split(/<style\b/i);
  const plain = [top, ...rest.map((x) => { const end = x.search(/<\/style/i); return end < 0 ? "" : "<" + x.slice(end + 1); })].join("");
  return new DOMParser().parseFromString(plain.replace(/([\s"'])style\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+)/gi, "$1"), "text/html");
}
function mbxHtml(html) {  // the words of a web page mail. Nothing in it is loaded or run: the page made here is never shown
  const page = mbxDoc(html);
  page.querySelectorAll("script,style,head,title,template").forEach((x) => x.remove());
  for (const a of page.querySelectorAll("a[href]")) { const u = a.getAttribute("href").trim(); if (/^https?:/i.test(u) && !a.textContent.includes(u)) a.append(` ${u} `); }
  const out = [], walk = (n) => {
    if (n.nodeType === 3) { out.push(n.nodeValue.replace(/\s+/g, " ")); return; }
    if (n.nodeType !== 1) return;
    const name = n.localName, row = /^(p|div|br|tr|li|h[1-6]|table|ul|ol|blockquote|section|article|header|footer|center|hr|pre)$/.test(name);
    if (row) out.push("\n");
    n.childNodes.forEach(walk);
    if (row && name !== "br") out.push("\n"); else if (name === "td" || name === "th") out.push(" ");
  };
  if (page.body) walk(page.body);
  return out.join("");
}
function mbxBody(head, body, deep = 0) {  // -> [plain, html]; body holds one letter for each byte
  const type = mbxGet(head, "Content-Type"), mark = /boundary="?([^";]+)"?/i.exec(type)?.[1];
  if (/^multipart\//i.test(type) && mark && deep < 6) {
    const got = ["", ""];
    for (const part of ("\n" + body).split("\n--" + mark).slice(1)) {
      if (part.startsWith("--")) break;
      const p = part.replace(/^[^\n]*\n/, ""), cut = /^\r?\n|\r?\n\r?\n/.exec(p);
      if (!cut) continue;
      const [a, b] = mbxBody(p.slice(0, cut.index), p.slice(cut.index + cut[0].length), deep + 1);
      got[0] ||= a; got[1] ||= b;
    }
    return got;
  }
  if ((type && !/^text\/(plain|html)/i.test(type)) || /^attachment/i.test(mbxGet(head, "Content-Disposition"))) return ["", ""];
  const how = mbxGet(head, "Content-Transfer-Encoding").toLowerCase();
  let raw = body.replace(/^>(>*From )/gm, "$1");
  if (how === "base64") { raw = raw.replace(/[^A-Za-z0-9+/]/g, ""); if (raw.length % 4 === 1) raw = raw.slice(0, -1); try { raw = atob(raw); } catch { return ["", ""]; } }
  else if (how === "quoted-printable") raw = raw.replace(/=[ \t]*\r?\n/g, "").replace(/=([0-9a-f]{2})/gi, (_, h) => String.fromCharCode(parseInt(h, 16)));
  let set; try { set = new TextDecoder(/charset="?([^";\s]+)/i.exec(type)?.[1] || "utf-8"); } catch { set = new TextDecoder(); }
  const text = set.decode(Uint8Array.from(raw, (c) => c.charCodeAt(0)));
  return /^text\/html/i.test(type) ? ["", text] : [text, ""];
}
function mbxParts(head, bytes) {  // -> [plain, html]
  let body = "";
  for (let i = 0; i < bytes.length; i += 8192) body += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return mbxBody(head, body);
}
function mbxText(plain, html) {  // what a mail says, as plain text
  let text = plain;
  if (html && plain.trim().length <= 80) { const page = mbxHtml(html); if (page.trim().length > plain.trim().length) text = page; }  // some plain parts only say "this mail needs a newer program"
  if (/<(html|body|table|div)\b/i.test(text)) text = mbxHtml(text);
  return text.replace(/[ \t\u00a0\u200b-\u200f\u034f\u00ad\ufeff]+/g, " ").replace(/ ?\r?\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim().slice(0, 12000);
}
function mbxPlace(x, kind, date) {  // the mails to keep of one sender: the welcome and the confirmation first, then the oldest
  const rank = (m) => MBX_WHY.findIndex(([k]) => k === m.kind) + m.date, m = { kind, date, text: "" };
  x.mails.push(m); x.mails.sort((a, b) => (rank(a) < rank(b) ? -1 : 1));
  return x.mails.splice(MBX_KEEP).includes(m) ? null : m;
}
function mbxMail(head, mine, found, subs) {  // one mail's header lines -> {m: the mail to keep, sub: the newsletter whose link is looked for in the text}
  const text = head.replace(/\r?\n[ \t]+/g, " "), get1 = (k) => mbxWords(new RegExp(`^${k}:[ \\t]*(.*)$`, "im").exec(text)?.[1]?.trim() || "");
  if (MBX_SKIP.test(get1("X-Gmail-Labels"))) return;
  const from = get1("From"), at = /([^\s<>"',;]+)@([a-z0-9.-]+\.[a-z0-9-]+)>?[^@]*$/i.exec(from);
  if (!at || mine.has((at[1] + "@" + at[2]).toLowerCase())) return;
  let t = Date.parse(get1("Date").replace(/\s*\([^)]*\)\s*$/, ""));
  if (!(t > 6e11 && t < Date.now() + 864e5)) t = Date.parse(/^From \S+ +(.*)$/m.exec(text)?.[1] || "");
  if (!(t > 6e11 && t < Date.now() + 864e5)) return;
  const host = at[2].toLowerCase(), day = new Date(t).toISOString().slice(0, 10), subject = get1("Subject");
  const x = found.get(host) || { host, name: "", first: day, last: day, n: 0, why: new Set(), to: new Set(), mails: [] };
  x.n++; if (day < x.first) x.first = day; if (day >= x.last) { x.last = day; x.name = from.split("<")[0].replace(/["']/g, "").trim() || x.name; }
  const says = /^(re|fw|fwd|vs|edasi)\s*:/i.test(subject) ? [] : MBX_WHY.filter(([, re]) => re.test(subject)).map(([k]) => k);
  says.forEach((k) => x.why.add(k));
  const to = [get1("Delivered-To"), get1("To"), get1("Cc")].join(" ").toLowerCase();
  for (const e of mine) if (to.includes(e)) x.to.add(e);
  found.set(host, x);
  const m = says.length && says[0] !== "order" ? mbxPlace(x, says[0], day) : null;
  if (m) {  // where it went: an address that is not in the settings may be an old one of yours. A mail to many people says nothing
    const each = ["Delivered-To", "To"].map((k) => [...new Set(get1(k).toLowerCase().match(/[\w.+-]{1,64}@[a-z0-9.-]{3,120}/g) || [])]);
    Object.assign(m, { sender: from.slice(0, 400), subject: subject.slice(0, 1000), to: [...new Set(each.filter((l) => l.length === 1).flat())] });
  }
  const sub = nwsHead(get1, text, { sender: (at[1] + "@" + at[2]).toLowerCase(), name: from.split("<")[0].replace(/["']/g, "").trim(), subject, day }, subs);
  return m || sub ? { m, sub, day } : null;
}
async function mbxRead(file, emails, say) {  // a mailbox of any size, a few megabytes at a time
  const mine = new Set(emails), found = new Map(), subs = new Map(), one = new TextDecoder("latin1"), utf = new TextDecoder("utf-8"), STEP = 4 << 20, start = /\nFrom \S.*\d\d:\d\d/g, blank = /\r?\n\r?\n/g;
  let rest = new Uint8Array(0), head = false, mails = 0, want = null;  // want: the mail whose text is being read
  const take = (bytes) => { if (want && want.size < MBX_ROOM) { const b = bytes.slice(0, MBX_ROOM - want.size); want.parts.push(b); want.size += b.length; } };
  const close = () => {
    if (!want) return;
    const all = new Uint8Array(want.size); let n = 0;
    for (const b of want.parts) { all.set(b, n); n += b.length; }
    let parts = ["", ""];
    try { parts = mbxParts(want.head, all); } catch { /* a broken mail */ }
    if (want.m) try { want.m.text = mbxText(...parts); } catch { want.m.text = ""; }
    if (want.sub) try { nwsBody(want.sub, want.day, ...parts); } catch { /* no link then */ }
    want = null;
  };
  if (!/^\uFEFF?\s*From \S/.test(await file.slice(0, 2000).text())) throw new Error("That is not a mailbox file. It should end with .mbox or .eml. If you have a .zip file, unpack it first.");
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
        const m = start.exec(s), was = i;
        if (!m) { i = end ? s.length : Math.max(i, s.lastIndexOf("\n", s.length - 1)); if (s.length - i > 1000) i = s.length; take(buf.subarray(was, i)); break; }
        i = m.index + 1; head = true; take(buf.subarray(was, i)); close();
      }
      blank.lastIndex = i;
      const m = blank.exec(s);
      if (!m && !end && s.length - i < (2 << 20)) break;  // the header goes on in the next piece
      const top = utf.decode(buf.subarray(i, m ? m.index : s.length)), keep = mbxMail(top, mine, found, subs);
      mails++; if (keep) want = { ...keep, head: top, parts: [], size: 0 };
      i = m ? m.index : s.length; head = false;
      if (!m) break;
    }
    rest = buf.slice(i);
    say(Math.min(1, (at + STEP) / file.size), mails);
    await new Promise((r) => setTimeout(r));
  }
  close();
  return { mails, owner: nwsOwner(subs), subs: nwsList(subs), kept: [...found.values()].flatMap((x) => x.mails.map((m) => ({ host: x.host.slice(0, 200), ...m }))), items: [...found.values()].sort((a, b) => b.why.size - a.why.size || b.n - a.n).slice(0, 20000).map(({ mails: _, ...x }) => ({ ...x, name: x.name.slice(0, 200), host: x.host.slice(0, 200), why: [...x.why], to: [...x.to].slice(0, 50) })) };
}

async function mbxSend(got, who, f) {  // the list of senders, then the mails in pieces that are not too large for one request
  const s = await post(incUrl("/mailbox", who), { items: got.items, mails: got.mails, name: f.name.slice(0, 200), size: f.size, owner: got.owner });
  let more = {};
  for (let i = 0; i < got.kept.length;) {
    const some = []; let size = 0;
    while (i < got.kept.length && size < 700000 && some.length < 4000) { size += got.kept[i].text.length + 1500; some.push(got.kept[i++]); }
    more = await post(incUrl("/mailbox/keep", who), { items: some });
  }
  return { ...s, ...more, subs: await nwsSend(got.subs, who) };
}
function mbxLetters(x, row) {  // "Read mails": they open below the row
  const name = `Read ${hhMany(x.kept, "mail")}`, b = incSmall(name, async () => {
    if (row.lastChild.className === "mbx-mails") { row.lastChild.remove(); b.textContent = name; b.setAttribute("aria-expanded", "false"); return; }
    b.disabled = true;
    try {
      const { mails } = await post(incUrl("/mailbox/read"), { host: x.host }), box = el("div", undefined, "mbx-mails");
      const users = (x.users || []).map((u) => u.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")), re = users.length ? new RegExp(`(?<![\\w-])(${users.join("|")})(?![\\w-])`, "gi") : null;
      for (const m of mails) {
        const one = el("article"), text = el("div", undefined, "mbx-text");
        text.tabIndex = 0; text.setAttribute("role", "region"); text.setAttribute("aria-label", "Mail: " + (m.subject || "no subject"));
        if (re) m.text.split(re).forEach((t, i) => text.append(i % 2 ? el("mark", t) : t)); else text.append(m.text);
        if (!m.text) text.append(el("span", "The text of this mail could not be read. It may be only a picture.", "hint"));
        one.append(el("b", m.subject || "No subject"), el("small", `${MBX_SAYS[m.kind]} · ${incDate(m.date)} · from ${m.sender}`), text); box.append(one);
      }
      box.append(el("p", "Check the sender's address after the @. Links are shown as text and their secret parts are cut. Passwords that were recognised are hidden.", "hint"));
      row.append(box); b.textContent = "Close mails"; b.setAttribute("aria-expanded", "true");
    } catch (e) { await question({ title: "Not opened", text: e.message, ok: "OK" }); }
    b.disabled = false;
  });
  b.setAttribute("aria-expanded", "false");
  return b;
}
function mbxUsers(d, r) {  // new usernames from the mails: only a correct one goes to the dossier
  const known = new Set(d.targets.usernames.map((u) => u.toLowerCase())), all = new Map();
  for (const x of r.items) for (const u of x.users || []) { const k = u.toLowerCase(); if (!known.has(k)) { if (!all.has(k)) all.set(k, [u, []]); all.get(k)[1].push(x); } }
  if (!all.size) return [];
  const rows = [...all].sort((a, b) => b[1][1].length - a[1][1].length || (a[0] < b[0] ? -1 : 1)).map(([k, [u, from]]) => {
    const row = el("div", undefined, "item inc-row"), t = el("span", u), names = from.map((x) => x.name || x.host);
    t.append(el("small", "in mails from " + names.slice(0, 4).join(", ") + (names.length > 4 ? ` and ${names.length - 4} more` : "")));
    row.append(t, dosButtons("username/" + k)); if (from[0].kept) row.append(mbxLetters(from[0], row));
    return dosRow(row, "username/" + k);
  });
  const out = [el("h3", `Usernames found in these mails (${rows.length})`), el("p", `Mark one Correct and it is in the dossier, connected to its websites. To look for it on other websites too, add it to ${incPerson ? incFirst() + "'s" : "your"} usernames in ${incPerson ? "Family" : "Settings"}.`, "hint inc-src"), ...rows.slice(0, 10)];
  if (rows.length > 10) out.push(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(10))));
  return out;
}
// ---------- choosing files, here and under Newsletters: both show how far the reading is
function mbxStatus() {
  const box = el("div", undefined, "mbx-status"), prog = el("progress"), state = el("p"), stop = incSmall("Stop", () => { mbx.stop = true; });
  prog.max = 1; prog.setAttribute("aria-label", "How far the mailboxes are read"); state.setAttribute("role", "status");
  box.tell = () => {
    const mine = mbx.busy || mbx.who === incPerson;
    box.hidden = !mbx.note || !mine; prog.hidden = stop.hidden = !mbx.busy; prog.value = mbx.part; state.textContent = mine ? mbx.note : ""; state.className = mbx.busy ? "hint" : mbx.bad ? "error" : "hh-said";
  };
  box.append(prog, state, stop); box.tell();
  return box;
}
function mbxTell(note, part = mbx.part) {
  mbx.note = note; mbx.part = part;
  document.querySelectorAll(".mbx-status").forEach((x) => x.tell()); document.querySelectorAll(".mbx-pick").forEach((x) => { x.disabled = mbx.busy; });
}
function mbxPick(label, cls = "main") {
  const file = el("input"), b = incSmall(label, () => file.click(), cls + " mbx-pick");
  file.type = "file"; file.multiple = true; file.hidden = true; file.setAttribute("aria-label", "Mailbox files"); b.disabled = mbx.busy;
  file.onchange = () => { const all = [...file.files]; file.value = ""; if (all.length) mbxTake(all); };
  return [b, file];
}
function mbxBoxes(r) {  // which mailboxes are in the lists
  if (!r?.boxes?.length) return [];
  const x = el("details"), ul = el("ul");
  for (const b of r.boxes) ul.append(el("li", [b.owner || b.name || "An earlier mailbox", b.owner && b.name, `${incNum(b.mails)} mails`, "read " + dosDay(b.time)].filter(Boolean).join(" · ")));
  x.append(el("summary", `${hhMany(r.boxes.length, "mailbox", "mailboxes")} read so far`), ul);
  return [x];
}
function mbxFiles(all) {  // single mails (.eml) are read together, as one mailbox
  const one = all.filter((f) => /\.eml$/i.test(f.name)), rest = all.filter((f) => !one.includes(f)).map((f) => ({ name: f.name, size: f.size, data: f }));
  if (one.length) { const data = new Blob(one.flatMap((f) => ["From eml 00:00\r\n", f, "\r\n\r\n"])); rest.push({ name: hhMany(one.length, "single mail"), size: data.size, data }); }
  return rest;
}
async function mbxTake(chosen) {  // one file after another. What was read of the others stays if one cannot be read
  if (mbx.busy) return;
  const who = incPerson, emails = dos.d.targets.emails, all = mbxFiles(chosen), bad = [], size = all.reduce((n, f) => n + f.size, 0) || 1;
  let before = 0, mails = 0, read = 0, s = null;
  Object.assign(mbx, { busy: true, stop: false, bad: false, who }); mbxTell("Reading…", 0);
  for (const [i, f] of all.entries()) {
    const which = all.length > 1 ? `File ${i + 1} of ${all.length}, ${f.name}: ` : "";
    try {
      const got = await mbxRead(f.data, emails, (part, n) => mbxTell(`${which}${Math.round(part * 100)}% read, ${incNum(n)} mails so far. Keep this page open.`, (before + part * f.size) / size));
      if (!got) break;
      mbxTell(`${which}saving…`);
      s = { ...s, ...await mbxSend(got, who, f) }; mails += got.mails; read++;
    } catch (e) { bad.push(all.length > 1 ? `${f.name}: ${e.message}` : e.message); }
    before += f.size;
  }
  const more = s && [s.users && hhMany(s.users, "new username"), s.emails && hhMany(s.emails, "email address", "email addresses") + " not in the settings"].filter(Boolean).join(" and ");
  mbx.busy = false; mbx.bad = !read && !!bad.length;
  mbxTell([mbx.stop ? `Stopped.${read ? "" : " Nothing was saved."}` : read ? "Finished." : "", read && `${hhMany(read, "mailbox", "mailboxes")} with ${incNum(mails)} mails read.`,
    s && `In all your mailboxes together: ${hhMany(s.sure, "website")} with an account and ${hhMany(s.subs, "subscription")} you can leave.`, more && `Also ${more}: look in the Dossier.`,
    bad.length && `Not read: ${bad.join(" ")}`, read && !mbx.stop && "You can delete the files that were read: they hold all your mail."].filter(Boolean).join(" "));
  if (who === incPerson && tab === "incognito") { await dosFresh(); $("inc-mailbox")?.replaceWith(mbxPanel(dos.d)); nwsLoad(); }
}
function mbxPanel(d) {
  const p = el("section", undefined, "panel hh"), r = d.results.mailbox, head = el("div", undefined, "inc-head"), title = el("div"), bar = el("div", undefined, "inc-bar");
  p.id = "inc-mailbox";
  title.append(el("h2", "Forgotten accounts"), el("p", r ? `${hhMany(r.items.filter((x) => x.sure).length, "website")} where ${incPerson ? incFirst() + " has" : "you have"} or had an account. Read on ${dosDay(r.time)} from ${incNum(r.mails)} mails.`
    : incYou("Which websites have written to you over the years? Your old mail knows."), "hint"));
  bar.append(...mbxPick(r ? "Add more mailboxes" : "Choose mailbox files"));
  if (r) bar.append(incSmall("Clear this list", async () => {
    if (!await question({ title: "Clear the list?", text: "The list of senders and the saved mails are deleted, and usernames found in them leave the dossier. Your marks stay, and you can read the mailbox again.", ok: "Clear", danger: true })) return;
    try { await post(incUrl("/mailbox/clear"), {}); mbx.note = ""; await dosFresh(); $("inc-mailbox")?.replaceWith(mbxPanel(dos.d)); } catch (e) { await question({ title: "Not cleared", text: e.message, ok: "OK" }); }
  }));
  head.append(title, bar); p.append(head, mbxStatus(), ...mbxBoxes(r));
  const how = el("details"), ol = el("ol"); how.append(el("summary", "How to get the mailbox file"), ol);
  const g = el("li", "Gmail: open "); g.append(incLink("Google Takeout", "https://takeout.google.com/"), " and choose only Mail. Google sends a link when it is ready, which can take hours. Unpack the .zip and choose the file that ends with .mbox. If there are several, choose them all together.");
  ol.append(g, el("li", "Outlook, Apple Mail and others: add the account to the free program Thunderbird. It keeps each folder as a mailbox file without an ending; its Help menu, Troubleshooting Information, shows the profile folder. Choose the file named INBOX."),
    el("li", "Several mail accounts: choose all files at once with Ctrl, or add them one after another. The lists are joined, and what you tagged stays."),
    el("li", "The file is read in this browser. The names of the websites, dates and numbers are saved, and up to 4 mails about each account so you can read them: the welcome and the confirmation first. They stay on this computer, not encrypted. Clear this list deletes them."));
  how.open = !r; p.append(how);
  if (!r) return p;
  const line = (x, sure) => {
    const u = "account/https://" + x.host, row = el("div", undefined, "item inc-row"), t = el("span", x.name && x.name.toLowerCase() !== x.host ? `${x.name} (${x.host})` : x.host), old = Date.now() - Date.parse(x.last) > 2 * 365 * 864e5;
    t.append(el("small", [`last mail ${incDate(x.last)}`, `first ${incDate(x.first)}`, hhMany(x.n, "mail"), x.why.map((w) => MBX_SAYS[w]).join(", "), x.users?.length && "username " + x.users.join(", ")].filter(Boolean).join(" · "), sure && old ? "hh-bad" : ""));
    row.append(t, dosButtons(u), ...(x.kept ? [mbxLetters(x, row)] : []), incLink("Open", "https://" + x.host), incSmall("Deletion letter", () => ltrWrite("erase", null, { found: "https://" + x.host })));
    return dosRow(row, u);
  };
  const part = (rows, sure, first) => { const out = rows.slice(0, first).map((x) => line(x, sure)); if (rows.length > first) out.push(incSmall(`Show all ${rows.length}`, (ev) => ev.currentTarget.replaceWith(...rows.slice(first).map((x) => line(x, sure))))); return out; };
  const yes = r.items.filter((x) => x.sure), no = r.items.filter((x) => !x.sure);
  p.append(...mbxUsers(d, r));
  if (yes.length && !yes.some((x) => x.kept)) p.append(el("p", "This list was made before mails were kept. Read the mailbox again to see the mails and the usernames in them.", "hint"));
  else if (yes.length && !yes.some((x) => x.sent)) p.append(el("p", "Read the mailbox again to also find old email addresses of yours.", "hint"));
  if (yes.length) p.append(el("h3", "They welcomed you, or wrote about a password or a sign-in"), el("p", "The longest silent ones come first. A false mail can also claim to be about your account, so open the site yourself and not from an old mail.", "hint inc-src"), ...part(yes, true, 8));
  else p.append(el("p", "No mail about an account was found."));
  if (no.length) { const x = el("details"); x.append(el("summary", `${hhMany(no.length, "other sender")}: newsletters, shops and people`), el("p", "Mark one Correct if you have an account there. Then it is in the report too.", "hint inc-src"), ...part(no, false, 15)); p.append(x); }
  return p;
}
