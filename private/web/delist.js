"use strict";
// Incognito's requests to Google and Bing to stop showing pages for your name. The text is written here, you send it with their own
// form. Loaded after company.js. Names start with dls.
const DLS_ENGINES = { google: "Google", bing: "Bing" };
const DLS_STALE = { google: "https://search.google.com/search-console/remove-outdated-content", bing: "https://www.bing.com/webmasters/tools/contentremoval" };
const dlsAsked = (d, url, engine) => d.asks.some((b) => b.engine && (!engine || b.engine === engine) && b.status === "asked" && b.found.split("\n").includes(url));

function dlsTip() {  // a small “?” that shows how links are written: with the mouse, the keyboard or a tap
  const box = el("span", undefined, "dls-tip"), b = el("button", "?"), t = el("span", undefined, "dls-bubble");
  b.type = "button"; b.setAttribute("aria-label", "How to write the links"); b.setAttribute("aria-describedby", "dls-how"); b.setAttribute("aria-expanded", "false");
  t.id = "dls-how"; t.setAttribute("role", "tooltip");
  const line = (cls, text, why) => { const x = el("span", undefined, "dls-ex " + cls); x.append(el("b", cls === "yes" ? "✓" : "✕"), el("code", text)); if (why) x.append(el("small", why)); return x; };
  t.append(el("strong", "One link on each line"), line("yes", "https://www.example.ee/news/123"), line("yes", "http://forum.example.com/user?id=45"),
    line("no", "www.example.ee/news/123", "https:// is missing"), line("no", "https://www.google.com/search?q=…", "a page of search results"),
    el("span", "Open the page and copy its whole address from the browser's address bar."));
  let held = false;
  const show = (on) => { box.classList.toggle("on", on); b.setAttribute("aria-expanded", String(on)); };
  b.onclick = (ev) => { ev.preventDefault(); held = !held; show(held); };
  box.onmouseenter = () => show(true); box.onmouseleave = () => { if (!held) show(false); };
  b.onfocus = () => { if (b.matches(":focus-visible")) show(true); }; b.onblur = () => { held = false; show(false); };
  b.onkeydown = (ev) => { if (ev.key === "Escape" && box.classList.contains("on")) { ev.preventDefault(); ev.stopPropagation(); held = false; show(false); } };
  box.append(b, t);
  return box;
}

async function dlsWrite({ engine = "google", links = "", names = null, reasons = [], note = "", lang = "en" } = {}) {
  const d = dos.d, who = incPerson, picked = new Set(reasons);
  let ready = null, no = 0;
  const done = await openForm("Remove from search results", "I sent it", (box, dirty) => {
    const field = (id, label, i, ...more) => { const x = el("div", undefined, "ltr-field"), l = el("label", label), top = el("div", undefined, "dls-label"); i.id = id; l.htmlFor = id; top.append(l, ...more); x.append(top, i); return x; };
    const area = (value, rows, max, hint) => Object.assign(el("textarea"), { value, rows, maxLength: max, placeholder: hint, spellcheck: false });
    const pick = el("div", undefined, "inc-bar"), langs = el("select"), where = area(links, 4, 20000, "https://www.example.ee/news/123"), name = area((names || d.delist.names).join("\n"), 2, 1000, "First and last name"), own = area(note, 2, 2000, "For example how the page is about you, and what has changed since");
    const why = el("div", undefined, "ltr-who dls-why"), msg = el("p", "", "hint"), out = el("div", undefined, "dls-out"), hint = el("p", "", "hint");
    msg.setAttribute("role", "status"); langs.setAttribute("aria-label", "Language of the text");
    for (const [v, t] of [["en", "English"], ["et", "Estonian"]]) langs.append(Object.assign(el("option", t), { value: v }));
    langs.value = lang;
    const body = () => ({ engine, links: where.value, names: name.value.split("\n").filter((x) => x.trim()), reasons: [...picked], note: own.value, lang: langs.value });
    const copyIt = (label, text) => incSmall(label, async (ev) => { const b = ev.currentTarget; await navigator.clipboard.writeText(text); b.textContent = "✓ Copied"; setTimeout(() => { b.textContent = label; }, 1500); });
    const again = async () => {
      const mine = ++no;
      ready = null;
      hint.textContent = engine === "google" ? "Google's form also asks for your email. It answers there. It hides pages only for searches of your name, in Europe."
        : "Bing's form also asks for your country and a document that shows who you are. It wants every spelling of the name and every link in a field of its own. All links in one request must have the same reason. DuckDuckGo takes most of its links from Bing.";
      if (!where.value.trim()) { out.replaceChildren(); msg.className = "hint"; msg.textContent = "Write the links first."; return; }
      let x;
      try { x = await post(incUrl("/delist", who), body()); } catch (e) { if (mine === no) { out.replaceChildren(); msg.className = "error"; msg.textContent = e.message; } return; }
      if (mine !== no) return;
      ready = body(); msg.className = "hint"; msg.textContent = `${hhMany(x.links.length, "link")} ready.`;
      const text = area(x.text, 9, 12000, ""), acts = el("div", undefined, "inc-bar"), form = incLink("Open the form", x.form);
      form.classList.add("ltr-mail"); text.readOnly = true;
      acts.append(form, copyIt("Copy the text", x.text), ...(engine === "google" ? [copyIt("Copy the links", x.links.join("\n")), copyIt("Copy the name", x.names.join(", "))]
        : [...x.names.map((n) => copyIt(`Copy “${n}”`, n)), ...x.links.map((u, i) => copyIt(x.links.length > 1 ? `Copy link ${i + 1}` : "Copy the link", u))]));
      out.replaceChildren(field("dls-text", "Text for the form", text), acts, el("p", "Open the form, copy the parts into it and send it there. Then come back and press “I sent it”.", "hint"));
    };
    for (const [k, label] of Object.entries(DLS_ENGINES)) {
      const c = btn(label, () => { engine = k; pick.querySelectorAll(".chip").forEach((x) => x.setAttribute("aria-pressed", String(x === c))); again(); }, "chip");
      c.setAttribute("aria-pressed", String(k === engine)); pick.append(c);
    }
    pick.append(langs);
    for (const [k, label] of Object.entries(d.delist.reasons)) {
      const l = el("label", undefined, "check"), i = el("input"); i.type = "checkbox"; i.checked = picked.has(k);
      i.onchange = () => { picked[i.checked ? "add" : "delete"](k); dirty(); again(); };
      l.append(i, " " + label); why.append(l);
    }
    for (const i of [where, name, own]) { i.oninput = dirty; i.onchange = again; }
    langs.onchange = again;
    const mine = [...new Map((d.results.mentions?.items || []).flatMap((x) => x.results).filter((y) => d.marks[y.url] === "me" && !y.gone).map((y) => [y.url, y.page_title || y.title || y.url]))], found = el("details");
    if (mine.length) {
      found.append(el("summary", `Add pages you marked Correct (${mine.length})`));
      for (const [url, title] of mine) {
        const row = el("div", undefined, "item inc-row"), t = el("span", title); t.append(el("small", url));
        row.append(t, incSmall("Add", (ev) => { const have = where.value.split("\n").map((x) => x.trim()).filter(Boolean); if (!have.includes(url)) where.value = [...have, url].join("\n"); ev.currentTarget.disabled = true; dirty(); again(); }));
        found.append(row);
      }
    }
    const set = el("fieldset", undefined, "dls-set"); set.append(el("legend", "Why should it go? Tick only what is true"), why);
    box.append(pick, hint, field("dls-links", "Links to remove", where, dlsTip()), ...(mine.length ? [found] : []), field("dls-names", "Name that people search for, one spelling on each line", name), set,
      field("dls-note", "In your own words", own), msg, out);
    if (who) box.append(el("p", `You may send this for ${incFirst()} only if you are allowed to act for them, for example as a parent. Say so in the form. The text is written in their name.`, "hint"));
    again();
    return body;
  }, async (read) => {
    if (!ready || JSON.stringify(ready) !== JSON.stringify(read())) await post(incUrl("/delist", who), read());  // says what is wrong
    await post(incUrl("/delist/sent", who), read());
    return true;
  });
  if (done) await ltrFresh();
}

function dlsPanel(d) {
  const p = el("section", undefined, "panel hh"), head = el("div", undefined, "inc-head"), title = el("div"), asks = d.asks.filter((b) => b.engine), open = asks.filter((b) => b.status !== "done"), done = asks.filter((b) => b.status === "done"), late = open.filter((b) => b.late).length;
  p.id = "inc-delist";
  title.append(el("h2", "Remove from search results"), el("p", "When a website will not delete a page, ask Google and Bing to stop showing it for your name. The page itself stays online.", "hint"));
  head.append(title, incSmall("Submit links", () => dlsWrite(), "main")); p.append(head);
  if (late) p.append(el("p", `${late === 1 ? "1 has" : late + " have"} not answered in time.`, "error"));
  const act = async (path, body) => { try { await post(incUrl(path), body); await ltrFresh(); } catch (e) { await question({ title: "Not saved", text: e.message, ok: "OK" }); } };
  const line = (b) => {
    const x = el("div", undefined, "item inc-row"), links = b.found.split("\n"), t = el("span", `${DLS_ENGINES[b.engine]}: ${hhMany(links.length, "link")}`), acts = el("div", undefined, "acts"), other = b.engine === "google" ? "bing" : "google";
    t.append(el("small", b.status === "done" ? `Hidden, closed ${ltrDay(b.closed)}` : b.refused && b.next ? `Refused ${ltrDay(b.refused)} · you can complain` : ltrWhen(b), b.late || (b.refused && b.next) ? "hh-bad" : ""));
    for (const u of links.slice(0, 3)) t.append(el("small", u));
    if (links.length > 3) t.append(el("small", `and ${links.length - 3} more`));
    if (b.status === "done") acts.append(incSmall("Open again", () => act("/letter/settle", { id: b.id, what: "asked" })), incSmall("Delete", async () => { if (await question({ title: "Delete it from the list?", text: "Only the note here is deleted. The request at the search engine stays as it is.", ok: "Delete", danger: true })) await act("/letter/settle", { id: b.id, what: "delete" }); }));
    else {
      acts.append(incSmall("It is hidden", () => act("/letter/settle", { id: b.id, what: "done" })));
      if (b.next) acts.append(incSmall(b.refused ? "Not refused" : "They refused", () => act("/delist/refused", { id: b.id, yes: !b.refused })));
      acts.append(incSmall(b.next ? "Complain" : "Details", () => ltrWrite("complain", b), b.late || (b.refused && b.next) ? "main" : ""));
      if (!asks.some((a) => a.engine === other && a.found === b.found)) acts.append(incSmall(`Ask ${DLS_ENGINES[other]} too`, () => dlsWrite({ engine: other, links: b.found, names: b.names, reasons: b.reasons, note: b.note, lang: b.lang })));
    }
    x.append(t, acts); return x;
  };
  p.append(...open.sort((a, b) => b.late - a.late || (a.due || 9e12) - (b.due || 9e12)).map(line));
  if (done.length) { const x = el("details"); x.append(el("summary", `Closed (${done.length})`), ...done.map(line)); p.append(x); }
  const gone = el("p", "The page is deleted already, but still in the results? Use their quicker tools instead, which need an account: ", "hint");
  gone.append(incLink("Google", DLS_STALE.google), " ", incLink("Bing", DLS_STALE.bing)); p.append(gone);
  return p;
}
