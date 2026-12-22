"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const HINTS = {
  auto: "Ask anything", chat: "Chat with the model (offline)", news: "Special topic, or leave empty",
  geonews: "Ask about world events, such as what is happening in Gaza", weather: "Place and days, such as Tartu tomorrow, or leave empty", wikipedia: "Ask offline Wikipedia and your documents", web: "Search the web", research: "What should I research?", space: "Ask about your own files",
  engineering: "Say what you want, such as: start a project for a desk lamp with an ESP32",
};
const NAMES = { auto: "Auto", chat: "Chat", news: "News", geonews: "Geonews", weather: "Weather", wikipedia: "Library", web: "Web search", research: "Research", space: "My Space", engineering: "Engineering" };
const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
let mode = "auto";
let history = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body) {
  const o = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch(path, o); } catch { throw new Error("The computer is not answering."); }
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") show("login");
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "That input was not accepted.");
  return d;
}

function show(name) {
  const pages = { library: "library-page", geo: "geo-page" };
  for (const s of ["login", "chat", "options", "library", "geo", "off"]) $(pages[s] || s).hidden = s !== name;
  document.body.classList.toggle("wide", name === "geo");
  $("nav").hidden = name === "login" || name === "off";
  $("to-side").hidden = name !== "chat";
  $("to-status").hidden = name === "login" || name === "off";
  closeMenus();
  showSide(name === "chat" && sideOpen);
  if (name === "login" || name === "off") { $("trans").hidden = true; $("to-trans").setAttribute("aria-expanded", false); }
  showStatus(name !== "login" && name !== "off" && statusOpen && $("trans").hidden);
  for (const n of ["chat", "library", "geo", "options"]) {
    if (n === name) $("to-" + n).setAttribute("aria-current", "page"); else $("to-" + n).removeAttribute("aria-current");
  }
  // the menu buttons show where you are too
  if (["library", "geo"].includes(name)) $("tools-go").setAttribute("aria-current", "page"); else $("tools-go").removeAttribute("aria-current");
  if (name === "options") $("cog").setAttribute("aria-current", "page"); else $("cog").removeAttribute("aria-current");
  if (name === "login") closeNews();
  if (name === "library") loadLibrary();
  if (name === "geo") geoOpen();
  if (name === "options") loadOptions();
  if (name === "chat") { loadNow(); loadPrices(); loadChats(); hoLoad(); }
}

// Safe text display: builds elements, never uses raw HTML.
function inline(parent, text) {
  const re = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    parent.append(text.slice(last, m.index));
    if (m[1]) parent.append(el("strong", m[1]));
    else if (m[2]) parent.append(el("code", m[2]));
    else {
      const a = el("a", m[3]);
      a.href = m[4]; a.target = "_blank"; a.rel = "noopener noreferrer";
      parent.append(a);
    }
    last = re.lastIndex;
  }
  parent.append(text.slice(last));
}

function render(parent, text) {
  let list = null, table = null;
  for (const line of text.split("\n")) {
    const h = line.match(/^(#{1,4})\s+(.*)/), li = line.match(/^\s*(?:[-*]|(\d+)\.)\s+(.*)/);
    if (line.startsWith("|")) {
      if (/^\|[\s|:-]+\|$/.test(line)) continue;
      const first = !table;
      if (first) {
        const box = el("div", undefined, "table");
        table = el("table"); box.append(table); parent.append(box);
      }
      const tr = el("tr");
      for (const c of line.replace(/^\||\|$/g, "").split("|")) {
        const cell = el(first ? "th" : "td"); inline(cell, c.trim()); tr.append(cell);
      }
      table.append(tr); list = null; continue;
    }
    table = null;
    const pic = line.match(/^!\[\]\((\/api\/thumb\/[0-9a-f]{32}\.(?:jpg|png|webp|gif))\)$/);
    if (pic) {
      const im = el("img", undefined, "thumb");
      im.alt = ""; im.loading = "lazy"; im.onerror = () => im.remove(); im.src = pic[1];
      parent.append(im); list = null; continue;
    }
    if (li) {
      const tag = li[1] ? "OL" : "UL";
      if (!list || list.tagName !== tag) { list = el(tag); if (li[1]) list.start = Number(li[1]); parent.append(list); }
      const item = el("li"); inline(item, li[2]); list.append(item); continue;
    }
    list = null;
    if (/^\s*(?:-{3,}|\*{3,})\s*$/.test(line)) { parent.append(el("hr")); continue; }  // between the answers to several requests
    if (h) { const x = el(h[1].length < 3 ? "h2" : "h3"); inline(x, h[2]); parent.append(x); }
    else if (line.trim()) { const p = el("p"); inline(p, line); parent.append(p); }
  }
}

async function follow(id, onStep) {
  let misses = 0;
  for (;;) {
    let j;
    try { j = await api("/api/job/" + id + (document.hasFocus() && !document.hidden ? "?seen=1" : "")); misses = 0; }
    catch (e) { if (++misses > 5 || !$("login").hidden) throw e; await sleep(2000); continue; }
    onStep(j);
    if (j.status === "done") { jobDone(j.kind); return j.result; }
    if (j.status === "failed") throw new Error(j.error);
    if (j.status === "stopped") throw new Error("Stopped.");
    await sleep(1000);
  }
}

// Recent news, shown only before the chat starts
let newsNo = 0, newsJob = null;
const stopJob = (job) => api("/api/job/" + job + "/stop", {}).catch(() => {});

function closeNews() {
  newsNo++;  // anything still running for the old digest is ignored
  if (newsJob) stopJob(newsJob);
  newsJob = null;
  $("news").hidden = true; $("news-body").textContent = ""; $("news-steps").textContent = "";
  $("welcome").hidden = false;
}

function foldNews(fold) {
  $("news-body").hidden = fold;
  $("news-min").textContent = fold ? "Open" : "Minimize";
  $("news-min").setAttribute("aria-expanded", !fold);
}
$("news-min").onclick = () => foldNews(!$("news-body").hidden);
$("news-close").onclick = closeNews;
$("news-go").onclick = async () => {
  closeNews();
  const no = newsNo;
  foldNews(false);
  $("welcome").hidden = true;
  $("news").hidden = false;
  $("news-steps").textContent = "Starting";
  try {
    const { job } = await api("/api/ask", { text: "", mode: "news", level: "quick", history: [] });
    if (no !== newsNo) { stopJob(job); return; }
    newsJob = job;
    const r = await follow(job, (j) => {
      if (no === newsNo) $("news-steps").textContent = j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting";
    });
    if (no !== newsNo) return;
    newsJob = null;
    $("news-steps").textContent = "";
    render($("news-body"), r.text);
    if (r.saved) $("news-body").append(el("div", "Saved: " + r.saved, "steps"));
  } catch (e) {
    if (no !== newsNo) return;
    newsJob = null;
    $("news-steps").textContent = "";
    $("news-body").append(el("p", e.message, "error"));
  }
};

// Home screen: clock, weather and prices
const atHome = () => !$("chat").hidden && !$("home").hidden && !document.hidden;
function tickClock() {
  const d = new Date();
  $("clock-time").textContent = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  $("clock-date").textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}
tickClock();
setInterval(tickClock, 1000);

const ICONS = [[0, "☀️"], [2, "🌤️"], [3, "☁️"], [48, "🌫️"], [57, "🌦️"], [67, "🌧️"], [77, "🌨️"], [82, "🌦️"], [86, "🌨️"], [99, "⛈️"]];
async function loadNow() {
  let list;
  try { list = await api("/api/now"); } catch { return; }
  const box = $("now");
  box.textContent = "";
  if (!list.length) box.append(el("p", "Choose a place for weather in Options.", "hint"));
  for (const w of list) {
    const p = el("div", undefined, "place");
    if (w.temp === null) { p.append(el("div", w.name), el("div", "Weather is not available", "soft")); box.append(p); continue; }
    const icon = w.code <= 1 && !w.day ? "🌙" : (ICONS.find((x) => w.code <= x[0]) || ["", ""])[1];
    p.append(el("div", `${icon} ${w.temp}`, list.length > 1 ? "" : "big"), el("div", `${w.name}: ${w.text.toLowerCase()}`), el("div", `Feels like ${w.feels}, wind ${w.wind}`, "soft"));
    box.append(p);
  }
}

let myTickers = [], editing = false;
async function loadPrices() {
  try { myTickers = await api("/api/tickers"); } catch { return; }
  showPrices();
}
function showPrices() {
  const box = $("prices-list");
  box.textContent = "";
  if (!myTickers.length) box.append(el("p", "Click Edit to add stocks, currencies, crypto or metals.", "hint"));
  for (const t of myTickers) {
    const row = el("div", undefined, "price"), left = el("div"), num = el("div", undefined, "num");
    left.append(el("strong", t.name));
    row.title = t.symbol.replace("=X", "");
    if (t.price === null || t.price === undefined) num.append(el("div", "No price", "soft"));
    else {
      num.append(el("div", t.price.toLocaleString("en", { minimumFractionDigits: t.digits, maximumFractionDigits: t.digits }) + " " + t.currency));
      const c = t.change;
      num.append(el("div", (c === null ? "" : `${c > 0 ? "▲ +" : c < 0 ? "▼ " : ""}${c.toFixed(2)}%`) + (t.old ? " (older price)" : ""), c > 0 ? "up" : c < 0 ? "down" : "soft"));
    }
    row.append(left, num);
    if (editing) {
      const del = el("button", "Remove");
      del.type = "button"; del.setAttribute("aria-label", "Remove " + t.name);
      del.onclick = () => saveTickers(myTickers.filter((x) => x !== t));
      row.append(del);
    }
    box.append(row);
  }
}
async function showMetals() {  // one click for the metals
  const box = $("prices-metals");
  box.textContent = "";
  let all = [];
  try { all = await api("/api/tickers/find?" + new URLSearchParams({ q: "metals" })); } catch { return; }
  const left = all.filter((m) => !myTickers.some((t) => t.symbol === m.symbol));
  if (!left.length) return;
  box.append(el("span", "Metals:", "soft"));
  for (const m of left) {
    box.append(button("+ " + m.name.replace(/ \(.*/, ""), async () => {
      if (myTickers.length >= 20) { $("prices-found").textContent = "You can have up to 20."; return; }
      await saveTickers([...myTickers, m]); showMetals();
    }));
  }
}
async function saveTickers(list) {
  try { await api("/api/tickers", { tickers: list.map(({ symbol, name }) => ({ symbol, name })) }); }
  catch (e) { $("prices-found").textContent = e.message; return; }
  await loadPrices();
}
$("prices-edit").onclick = () => {
  editing = !editing;
  $("prices-edit").textContent = editing ? "Done" : "Edit";
  $("prices-edit").setAttribute("aria-expanded", editing);
  $("prices").classList.toggle("edit", editing);
  $("prices-form").hidden = !editing; $("prices-found").textContent = ""; $("prices-q").value = "";
  showPrices();
  if (editing) showMetals();
  if (editing) $("prices-q").focus();
};
$("prices-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("prices-q").value.trim(), out = $("prices-found");
  if (!q) return;
  out.textContent = "Searching";
  try {
    const found = await api("/api/tickers/find?" + new URLSearchParams({ q }));
    out.textContent = found.length ? "Choose one:" : "Nothing found.";
    for (const f of found) {
      const b = el("button", [f.name, f.symbol.replace("=X", ""), f.kind, f.where].filter(Boolean).join(", "));
      b.type = "button";
      b.onclick = async () => {
        if (myTickers.some((t) => t.symbol === f.symbol)) { out.textContent = "You already have that one."; return; }
        if (myTickers.length >= 20) { out.textContent = "You can have up to 20."; return; }
        out.textContent = ""; $("prices-q").value = "";
        await saveTickers([...myTickers, f]);
      };
      out.append(b);
    }
  } catch (e) { out.textContent = e.message; }
});
setInterval(() => { if (atHome()) loadPrices(); }, 300000);
setInterval(() => { if (atHome()) loadNow(); }, 900000);

// the avatar view listens to these: asked, step, answer, error, space, eng
const tell = (what, text) => document.dispatchEvent(new CustomEvent("chat-" + what, { detail: text }));

function addMsg(cls) {
  const d = el("div", undefined, "msg " + cls);
  $("messages").append(d);
  d.scrollIntoView({ block: "end" });
  return d;
}

// My Space answers in its own frame. This page can send a question in, but cannot read what is inside.
function askSpace(box, text, key, files, again) {
  box.textContent = "";
  box.append(el("div", NAMES.space, "steps"));
  if (!LOCAL) { box.append(el("p", "My Space works only on the computer that runs Local AI.", "error")); return; }
  const origin = `http://${location.hostname}:8081`, f = el("iframe", undefined, "space");
  f.dataset.key = key;
  f.title = "Answer from My Space"; f.src = origin + "/embed";
  const on = (ev) => {
    if (!f.isConnected) { window.removeEventListener("message", on); return; }
    if (ev.origin !== origin || ev.source !== f.contentWindow) return;
    if (ev.data?.space === "open" && forget.length) f.contentWindow.postMessage({ forget }, origin);
    if (Array.isArray(ev.data?.forgot)) {
      const gone = ev.data.forgot.filter((k) => forget.includes(k));
      forget = forget.filter((k) => !gone.includes(k));
      if (gone.length) api("/api/chats/forgotten", { keys: gone }).catch(() => {});
    }
    // My Space asked for missing details: the next Auto message goes to it. Only the newest frame counts.
    if (typeof ev.data?.waiting === "boolean" && f === [...document.querySelectorAll("#messages iframe.space")].at(-1)) spaceWaiting = ev.data.waiting;
    const h = Number(ev.data?.height);
    if (h > 0) f.style.height = Math.min(Math.max(h, 90), 4000) + "px";
  };
  window.addEventListener("message", on);
  f.onload = () => f.contentWindow.postMessage(again ? { show: key } : { question: text, scope: files, key, save: !!chatId }, origin);
  box.append(f);
}

$("ask").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("text").value.trim();
  if (!text && mode !== "news" && mode !== "weather") return;
  const used = mode === "auto" && spaceWaiting && text ? "space" : mode, no = chatNo;
  if (used === "space" && text.length > 1000) { addMsg("ai").append(el("p", "Questions for My Space can be up to 1000 letters.", "error")); return; }
  if (used === "engineering" && (!text || text.length > 4000)) { addMsg("ai").append(el("p", text ? "Messages for Engineering can be up to 4000 letters." : "Type a command, such as /help.", "error")); return; }
  closeNews();
  $("home").hidden = true;
  $("send").disabled = true;
  addMsg("user").textContent = text || NAMES[used];
  $("text").value = "";
  tell("asked", text || NAMES[used]);
  if (typeof voStop === "function") voStop();
  if (used === "space") {
    tell("space");
    try {
      await saveChat();
      if (no !== chatNo) return;
      await spaceTurn(addMsg("ai"), text, text, used);
    } catch (e) { if (no === chatNo) addMsg("ai").append(el("p", e.message, "error")); }
    if (no === chatNo) $("send").disabled = false;
    return;
  }
  spaceWaiting = false;
  if (used === "engineering") {
    try {
      await saveChat();
      if (no !== chatNo) return;
      await engTurn(addMsg("ai"), text);
    } catch (e) { if (no === chatNo) { addMsg("ai").append(el("p", e.message, "error")); tell("error", e.message); } }
    if (no === chatNo) $("send").disabled = false;
    return;
  }
  const box = addMsg("ai"), steps = el("div", "Starting", "steps"), stop = el("button", "Stop");
  stop.type = "button";
  box.append(steps, stop);
  let mine = "";
  try {
    await saveChat();
    if (no !== chatNo) return;
    const { job } = await api("/api/ask", { text, mode: used, level: $("level").value, where: $("where").value, history: history.slice(-12), chat: mine = chatId });
    if (no !== chatNo) { if (!mine) stopJob(job); return; }
    if (!chatId) firstJob = job;
    stop.onclick = () => { stop.disabled = true; api("/api/job/" + job + "/stop", {}).catch(() => {}); };
    const r = await follow(job, (j) => { steps.textContent = j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting"; tell("step", steps.textContent); });
    if (no !== chatNo) return;
    firstJob = null;
    if (r.tool === "space") { tell("space"); await spaceTurn(box, text.slice(0, 1000), text, used, true); }
    else {
      showAnswer(box, r);
      tell("answer", r.text);
      voSpeak(r.text, false, box);
      turn({ role: "user", text, tool: used }, { role: "ai", ...answerOf(r) });
      if (text) history.push(...pair(text, r.text));
      if (r.space && no === chatNo) await spaceTurn(addMsg("ai"), r.space, r.space, "space", true);  // the My Space part
    }
    if (chatId) { loadChats(); setTimeout(loadChats, 12000); }
  } catch (e) {
    if (no !== chatNo) return;
    firstJob = null;
    box.textContent = "";
    box.append(el("p", e.message, "error"));
    tell("error", e.message);
    turn({ role: "user", text, tool: used }, { role: "ai", error: e.message });
  }
  $("send").disabled = false;
  box.scrollIntoView({ block: "nearest" });
});

const answerOf = ({ text, tool, tools, articles, saved }) => Object.fromEntries(Object.entries({ text, tool, tools, articles, saved }).filter(([, v]) => v));
const pair = (q, a) => [{ role: "user", content: q }, { role: "assistant", content: a.replace(/^!\[\]\(\/api\/thumb\/.*\)$/gm, "").slice(0, 4000) }];
function showAnswer(box, r) {
    box.textContent = "";
    // a message with several requests names each tool that answered
    if (r.tools?.length > 1) box.append(el("div", r.tools.map((t) => NAMES[t] || "").filter(Boolean).join(" + "), "steps"));
    else if (r.tool) box.append(el("div", NAMES[r.tool], "steps"));
    render(box, r.text);
    if (r.articles) {
      box.append(el("strong", "Sources"));
      const ol = el("ol");
      for (const a of r.articles) {
        const li = el("li"), b = el("button", a.title);
        b.type = "button"; b.onclick = () => openArticle(a); li.append(b);
        if (a.label) li.append(el("span", a.label, "from"));
        if (a.quote) { const d = el("details", undefined, "quote"); d.append(el("summary", "Text used"), el("p", a.quote)); li.append(d); }
        ol.append(li);
      }
      box.append(ol);
    }
    if (r.saved) box.append(el("div", "Saved: " + r.saved, "steps"));
    if (r.tool === "geonews") {
      const b = el("button", "Open the Geonews map");
      b.type = "button"; b.onclick = () => geoShow(r.events?.[0]); box.append(b);
    }
    if (typeof voAddButton === "function") voAddButton(box, r.text);  // read aloud, pause, continue
}

// Saved chats. The first question and answer stay only on the page; from the second question on, the chat is saved.
let spaceWaiting = false;
let chatId = "", chatNo = 0, first = [], firstJob = null, forget = [], sideOpen = window.innerWidth >= 1080;
try { if (localStorage.getItem("side") && window.innerWidth >= 1080) sideOpen = localStorage.getItem("side") === "1"; } catch { /* default */ }
const newKey = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
function turn(...t) { if (!chatId) first.push(...t); }
async function saveChat() {
  if (chatId || first.length < 2) return;
  const no = chatNo, { id } = await api("/api/chats", { turns: first });
  if (no !== chatNo) return;
  chatId = id; first = [];
  for (const f of document.querySelectorAll("#messages iframe.space")) f.contentWindow.postMessage({ keep: true }, new URL(f.src).origin);
  loadChats();
}
async function spaceTurn(box, q, text, tool, asked) {
  const key = newKey(), files = $("scope").value, t = [{ role: "user", text, tool }, { role: "ai", text: "", tool: "space", key, scope: files }];
  if (chatId) await api(`/api/chats/${chatId}/add`, { turns: asked ? t.slice(1) : t });
  else turn(...t);
  askSpace(box, q, key, files);
  if (chatId) { loadChats(); setTimeout(loadChats, 12000); }
}
// Engineering answers in its own frame, as My Space does: this page sends your words in, and cannot read what comes back
// or click its Run buttons. The frame keeps what it showed, under the key, so a saved chat shows it again.
async function engTurn(box, text) {
  const key = newKey(), t = [{ role: "user", text, tool: "engineering" }, { role: "ai", text: "", tool: "engineering", key }];
  if (chatId) await api(`/api/chats/${chatId}/add`, { turns: t });
  else turn(...t);
  askEng(box, text, key);
  if (chatId) { loadChats(); setTimeout(loadChats, 12000); }
}
function askEng(box, text, key, again) {
  box.textContent = "";
  box.append(el("div", NAMES.engineering, "steps"));
  if (!LOCAL) { box.append(el("p", "Engineering works only on the computer that runs Local AI.", "error")); return; }
  box.classList.add("eng");
  const head = box.firstChild;
  let heard = false, last = "";
  const now = (state) => {  // the frame tells only one of these words, not what is asked or answered
    if (!Object.hasOwn(ENG_SAYS, state) || state === last) return;
    last = state; head.textContent = `${NAMES.engineering}: ${ENG_SAYS[state]}`;
    if (!again) { logHere("Engineering: " + ENG_SAYS[state], state === "failed" ? "error" : "step"); tell("eng", state); }
  };
  const origin = `http://${location.hostname}:8083`, f = el("iframe", undefined, "space eng");
  f.title = "Answer from Engineering"; f.src = origin + "/embed";
  const on = (ev) => {
    if (!f.isConnected) { window.removeEventListener("message", on); return; }
    if (ev.origin !== origin || ev.source !== f.contentWindow) return;
    heard = true;
    now(ev.data?.eng);
    const h = Number(ev.data?.height);
    if (h > 0) {
      f.style.height = Math.min(Math.max(h, 60), 4000) + "px";
      if (!again && box === $("messages").lastElementChild) window.scrollTo(0, document.documentElement.scrollHeight);  // the newest answer stays in view as it grows
    }
  };
  window.addEventListener("message", on);
  f.onload = () => f.contentWindow.postMessage(again ? { show: true, key } : { cmd: text, key }, origin);
  box.append(f);
  setTimeout(() => {
    if (heard || !f.isConnected) return;
    f.remove();
    box.append(el("p", "Engineering is not answering. Open http://localhost:8083 to see if it runs. To start it again: sudo systemctl restart local-engineering", "error"));
    now("failed");
  }, 10000);
}
const ENG_SAYS = { locked: "locked, click Unlock Engineering", waiting: "waiting for another AI task to finish", working: "working",
  ask: "waiting for you to click Run", done: "done", failed: "it did not work" };
function logHere(text, kind) {  // a line in Activity from this page: Engineering is another program, so the chat's own log has none
  const li = el("li", undefined, kind), log = $("st-log");
  li.append(el("time", new Date().toLocaleTimeString("en-GB")), " ", text);
  log.append(li); log.scrollTop = log.scrollHeight;
}
function newChat() {
  chatNo++;
  if (typeof voStop === "function") voStop();
  spaceWaiting = false;
  if (firstJob) stopJob(firstJob);
  firstJob = null; chatId = ""; first = []; history = [];
  $("messages").textContent = ""; $("home").hidden = false; $("send").disabled = false;
  closeNews();
  markChat();
}
function markChat() { for (const li of $("chats").children) li.classList.toggle("on", li.dataset.id === chatId); }
function showSide(on) {
  $("side").hidden = !on;
  $("to-side").setAttribute("aria-expanded", on);
  document.body.classList.toggle("sided", on);
}
function setSide(on) {
  sideOpen = on; showSide(on);
  try { if (window.innerWidth >= 1080) localStorage.setItem("side", on ? "1" : "0"); } catch { /* not remembered */ }
  if (on) loadChats();
}
async function loadChats() {
  let r;
  try { r = await api("/api/chats"); } catch { return; }
  forget = r.forget;
  $("chats").textContent = "";
  $("side-note").textContent = r.chats.length ? "" : "A chat is saved here when you send a second message.";
  for (const c of r.chats) {
    const li = el("li"), go = el("button", undefined, "go"), del = el("button", "Delete", "del");
    li.dataset.id = c.id; go.type = del.type = "button"; go.title = c.title;
    go.append(el("span", c.title), el("small", new Date(c.time * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })));
    go.onclick = () => openChat(c.id);
    del.setAttribute("aria-label", "Delete chat " + c.title);
    del.onclick = async () => {
      if (!confirm(`Delete the chat "${c.title}"? This cannot be undone.`)) return;
      try { await api(`/api/chats/${c.id}/delete`, {}); } catch (e) { $("side-note").textContent = e.message; return; }
      if (c.id === chatId) newChat();
      loadChats();
    };
    li.append(go, del); $("chats").append(li);
  }
  markChat();
}
async function openChat(id) {
  if (window.innerWidth < 1080) setSide(false);
  if (id === chatId) return;
  newChat();
  const no = chatNo;
  let d;
  try { d = await api("/api/chats/" + id); } catch (e) { if (no === chatNo) $("side-note").textContent = e.message; return; }
  if (no !== chatNo) return;
  chatId = id; $("home").hidden = true;
  let q = null;
  for (const t of d.turns) {
    if (t.role === "user") { addMsg("user").textContent = t.text || NAMES[t.tool] || ""; q = t; continue; }
    const box = addMsg("ai");
    if (t.error) box.append(el("p", t.error, "error"));
    else if (t.key && t.tool === "engineering") askEng(box, "", t.key, true);
    else if (t.key) askSpace(box, "", t.key, t.scope, true);
    else { showAnswer(box, { ...t, text: t.text || "" }); if (q?.text) history.push(...pair(q.text, t.text || "")); }
  }
  markChat();
  if (!d.job) return;
  $("send").disabled = true;
  const box = addMsg("ai"), steps = el("div", "Starting", "steps"), stop = el("button", "Stop");
  stop.type = "button"; stop.onclick = () => { stop.disabled = true; stopJob(d.job); };
  box.append(steps, stop);
  try {
    const r = await follow(d.job, (j) => { steps.textContent = j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting"; });
    if (no !== chatNo) return;
    if (r.tool === "space") await spaceTurn(box, q.text.slice(0, 1000), q.text, q.tool, true);
    else {
      showAnswer(box, r); voSpeak(r.text, false, box); if (q?.text) history.push(...pair(q.text, r.text));
      if (r.space && no === chatNo) await spaceTurn(addMsg("ai"), r.space, r.space, "space", true);
    }
  } catch (e) { if (no !== chatNo) return; box.textContent = ""; box.append(el("p", e.message, "error")); }
  $("send").disabled = false;
}
$("chat-new").onclick = () => { newChat(); if (window.innerWidth < 1080) setSide(false); $("text").focus(); };
$("side-close").onclick = () => setSide(false);
$("to-side").onclick = () => setSide($("side").hidden);

$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !$("send").disabled) { e.preventDefault(); $("ask").requestSubmit(); }
});

async function loadWhere() {
  let names;
  try { names = await api("/api/library/names"); } catch { return; }
  const s = $("where"), old = s.value;
  while (s.options.length > 4) s.remove(4);
  for (const x of names) { const o = el("option", x.label); o.value = x.file; s.append(o); }
  let tags = {};
  try { tags = await api("/api/library/tags"); } catch { /* none */ }
  for (const t of Object.keys(tags)) { const o = el("option", "Files tagged " + t); o.value = "tag:" + t; s.append(o); }
  s.value = old; if (s.selectedIndex < 0) s.value = "";
}
// ---------- the Library tab: your own documents and the offline libraries
const DOC_STATES = { waiting: "Reading it now", ready: "Ready", empty: "No text found. It may be a scan", locked: "Protected, cannot be read", failed: "Could not be read" };
let libDocs = [], libZims = [], libTag = "", libTimer = null, libAllTags = false;
const LIB_TAGS = 4;  // tags shown before Show more
const button = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
const libNote = (t, bad) => { $("lib-note").textContent = t; $("lib-note").className = bad ? "error" : "hint"; };
const day = (t) => new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
async function loadLibrary() {
  clearTimeout(libTimer);
  try { [libDocs, libZims] = await Promise.all([api("/api/library/documents"), api("/api/library/names")]); }
  catch (e) { libNote(e.message, true); return; }
  drawLibrary();
  if (libDocs.some((x) => x.state === "waiting") && !$("library-page").hidden) libTimer = setTimeout(loadLibrary, 3000);
}
function drawLibrary() {
  const q = $("lib-q").value.trim().toLowerCase(), all = new Map();
  for (const x of [...libDocs, ...libZims]) for (const t of x.tags) all.set(t, (all.get(t) || 0) + 1);
  if (libTag && !all.has(libTag)) libTag = "";
  // the most used tags first; the chosen one always stays in sight
  const sorted = [...all].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const shown = libAllTags ? sorted : sorted.filter(([t], i) => i < LIB_TAGS || t === libTag);
  $("lib-tags").replaceChildren(...shown.map(([t, n]) => {
    const b = button(`${t} (${n})`, () => { libTag = libTag === t ? "" : t; drawLibrary(); }, "chip");
    b.setAttribute("aria-pressed", t === libTag);
    return b;
  }));
  if (sorted.length > LIB_TAGS) {
    const more = button(libAllTags ? "Show less" : `Show more (${sorted.length - shown.length})`, () => { libAllTags = !libAllTags; drawLibrary(); }, "small more");
    more.setAttribute("aria-expanded", libAllTags);
    $("lib-tags").append(more);
  }
  $("tag-list").replaceChildren(...[...all.keys()].map((t) => { const o = el("option"); o.value = t; return o; }));
  const from = $("lib-origin").value;
  const fits = (name, tags, origin = "obtained") => (!from || origin === from) && (!libTag || tags.includes(libTag)) && (!q || name.toLowerCase().includes(q) || tags.some((t) => t.includes(q)));
  const docs = libDocs.filter((x) => fits(x.name, x.tags, x.origin)), zims = libZims.filter((x) => fits(x.label + " " + x.file, x.tags));
  $("lib-docs").replaceChildren(...docs.map(docRow));
  if (!docs.length) $("lib-docs").append(el("li", libDocs.length ? "No document fits." : "Nothing yet. Click Add files, or drop files on this page.", "hint"));
  $("lib-zims").replaceChildren(...zims.map(zimRow));
  if (!zims.length) $("lib-zims").append(el("li", libZims.length ? "No offline library fits." : "None yet. Download some in Options.", "hint"));
}
// a small form in place of a part of the row, such as for tags or a new name
function editIn(old, value, label, save) {
  const f = el("form", undefined, "row edit"), i = el("input"), no = button("Cancel", () => f.replaceWith(old));
  i.value = value; i.setAttribute("aria-label", label);
  f.onsubmit = async (ev) => { ev.preventDefault(); try { await save(i.value); } catch (e) { libNote(e.message, true); } };
  f.append(i, el("button", "Save", "main"), no);
  old.replaceWith(f); i.focus();
  return i;
}
function tagLine(key, tags) {
  const box = el("div", undefined, "tags");
  for (const t of tags) box.append(button(t, () => { libTag = t; drawLibrary(); window.scrollTo(0, 0); }, "chip"));
  box.append(button(tags.length ? "Edit tags" : "Add tags", () => {
    const i = editIn(box, tags.join(", "), "Tags, with commas between them", async (v) => {
      await api("/api/library/tags", { key, tags: v.split(",").map((s) => s.trim()).filter(Boolean) });
      libNote("Tags saved."); loadLibrary();
    });
    i.placeholder = "manual, guide"; i.setAttribute("list", "tag-list");
  }, "small"));
  return box;
}
function docRow(x) {
  const li = el("li"), head = el("div", undefined, "file-head"), name = button(x.name, () => viewDoc(x), "file-name");
  head.append(name, el("small", `${x.kind.toUpperCase()}, ${size(x.size)}, ${day(x.time)}. ${DOC_STATES[x.state] || x.state}.`));
  const tools = el("div", undefined, "file-tools");
  tools.append(button("View", () => viewDoc(x)), button("Rename", () => {
    const i = editIn(head, x.name, "New name", async (v) => {
      if (v.trim() === x.name) { loadLibrary(); return; }
      await api("/api/library/documents/rename", { name: x.name, new: v.trim() }); libNote("Renamed."); loadLibrary();
    });
    const dot = x.name.lastIndexOf(".");
    i.setSelectionRange(x.name.lastIndexOf("/") + 1, dot > 0 ? dot : x.name.length);
  }), ...topicsButton("library:doc/" + x.name, x.name), button("Delete", async () => {
    if (!confirm(`Delete ${x.name} from the library? This cannot be undone.`)) return;
    try { await api("/api/library/documents/remove", { name: x.name }); libNote("Deleted."); loadLibrary(); } catch (e) { libNote(e.message, true); }
  }, "danger-text"));
  const info = el("div", undefined, "file-info");
  tools.append(originPick(x));
  info.append(head, tagLine("doc:" + x.name, x.tags), tools);
  li.className = "doc";
  li.append(docPicture(x), info);
  return li;
}
// where a document came from
function originPick(x) {
  const l = el("label", "Origin ", "lib-from"), s = el("select");
  for (const [v, t] of [["obtained", "Obtained"], ["me", "Created by me"], ["ai", "Created by AI"]]) { const o = el("option", t); o.value = v; s.append(o); }
  s.value = x.origin || "obtained"; l.append(s);
  s.onchange = async () => {
    try { await api("/api/library/documents/origin", { name: x.name, value: s.value }); x.origin = s.value; libNote("Origin saved."); drawLibrary(); }
    catch (e) { s.value = x.origin || "obtained"; libNote(e.message, true); }
  };
  return l;
}
// the topics of a book are My Space's: they show in My Space's own frame, and this page never learns their names
let topicsOf = "";
function topicsButton(ref, name) {
  if (!LOCAL) return [];
  return [button("Topics", () => {
    const f = el("iframe", undefined, "space");
    f.title = "Topics from My Space"; f.src = `http://${location.hostname}:8081/tag`;
    topicsOf = ref; $("lib-topics-title").textContent = name; $("lib-topics-frame").replaceChildren(f); $("lib-topics").showModal();
  })];
}
$("lib-topics-close").onclick = () => $("lib-topics").close();
$("lib-topics").onclose = () => $("lib-topics-frame").replaceChildren();
window.addEventListener("message", (ev) => {
  const f = $("lib-topics-frame").querySelector("iframe"), origin = `http://${location.hostname}:8081`;
  if (!f || ev.source !== f.contentWindow || ev.origin !== origin || typeof ev.data?.tag !== "object") return;
  if (ev.data.tag.ready) f.contentWindow.postMessage({ item: topicsOf, open: true }, origin);
  const h = Number(ev.data.tag.h);
  if (h > 0) f.style.height = Math.min(h, 700) + "px";
});
// the document's own picture (a book cover, an office file's preview, a PDF's first picture), or a plain page
const PICTURED = ["pdf", "epub", "docx", "odt"];
function docPicture(x) {
  const blank = () => { const d = el("button", x.kind.toUpperCase(), "doc-pic blank"); d.type = "button"; d.tabIndex = -1; d.setAttribute("aria-hidden", "true"); d.onclick = () => viewDoc(x); return d; };
  if (!PICTURED.includes(x.kind)) return blank();
  const im = el("img", undefined, "doc-pic");
  im.alt = ""; im.loading = "lazy"; im.decoding = "async";
  im.src = "/api/library/documents/cover?" + new URLSearchParams({ name: x.name, v: `${x.size}-${x.time}` });
  im.onerror = () => im.replaceWith(blank());
  im.onclick = () => viewDoc(x);
  return im;
}
function zimRow(x) {
  const li = el("li"), head = el("div", undefined, "file-head");
  head.append(el("strong", x.label), el("small", `${x.file}, ${size(x.size)}` + (x.docs ? `, ${x.docs} documents inside` : "") + ". Obtained."));
  const tools = el("div", undefined, "file-tools");
  tools.append(...topicsButton("library:zim/" + x.base, x.label), button("Remove", async () => {
    if (!confirm(`Remove ${x.label}? You can download it again later.`)) return;
    try { await api("/api/library/remove", { name: x.file }); libNote("Removed."); loadLibrary(); } catch (e) { libNote(e.message, true); }
  }, "danger-text"));
  li.append(head, tagLine("zim:" + x.file, x.tags), tools);
  return li;
}
async function viewDoc(x) {
  const file = "/api/library/documents/file?" + new URLSearchParams({ name: x.name });
  $("reader-title").textContent = x.name;
  $("reader-text").textContent = "Loading…";
  $("reader-file").hidden = false;
  $("reader-file").onclick = () => window.open(file, "_blank", "noopener");
  $("reader").showModal();
  try {
    const d = await api("/api/library/documents/text?" + new URLSearchParams({ name: x.name }));
    $("reader-text").textContent = d.text || (d.state === "ready" ? "" : DOC_STATES[d.state] || "No text.") + ". Use Open the file.";
  } catch (e) { $("reader-text").textContent = e.message + " Use Open the file."; }
}
function send(file, progress) {
  return new Promise((ok, bad) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/library/upload?" + new URLSearchParams({ name: file.name }));
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = (e) => progress(e.total ? Math.floor(100 * e.loaded / e.total) : 0);
    x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch { /* no text */ } if (x.status === 200) ok(); else bad(new Error(typeof d.detail === "string" ? d.detail : "The file was not accepted.")); };
    x.onerror = () => bad(new Error("The upload stopped. Try again."));
    x.send(file);
  });
}
async function addFiles(list) {
  const bad = [];
  $("lib-add-go").disabled = true;
  for (const [i, f] of list.entries()) {
    try { await send(f, (p) => { $("lib-status").textContent = `Adding ${i + 1} of ${list.length}: ${f.name} ${p}%`; }); } catch (e) { bad.push(`${f.name}: ${e.message}`); }
  }
  $("lib-add-go").disabled = false;
  $("lib-status").textContent = `Added ${list.length - bad.length} of ${list.length}. ` + bad.join(" ");
  loadLibrary();
}
$("lib-add-go").onclick = () => $("lib-add").click();
$("lib-add").onchange = () => { const list = [...$("lib-add").files]; $("lib-add").value = ""; if (list.length) addFiles(list); };
$("lib-q").oninput = $("lib-origin").onchange = drawLibrary;
$("library-page").addEventListener("dragover", (ev) => { if (ev.dataTransfer?.types.includes("Files")) ev.preventDefault(); });
$("library-page").addEventListener("drop", (ev) => { if (!ev.dataTransfer?.files.length) return; ev.preventDefault(); addFiles([...ev.dataTransfer.files]); });

// ---------- the Activity panel on the right
let statusOpen = window.innerWidth >= 1280, statusN = 0, statusTimer = null;
try { const s = localStorage.getItem("status"); if (s) statusOpen = s === "1"; } catch { /* default */ }
function showStatus(on) {  // one panel on the right at a time: Activity or Transcribe
  $("status").hidden = !on;
  if (on) { $("trans").hidden = true; $("to-trans").setAttribute("aria-expanded", false); }
  edgeRight();
  document.body.classList.toggle("statused", on || !$("trans").hidden);
  if (on) pollStatus(); else clearTimeout(statusTimer);
}
function setStatus(on) {
  statusOpen = on;
  try { localStorage.setItem("status", on ? "1" : "0"); } catch { /* not remembered */ }
  showStatus(on);
}
async function pollStatus() {
  clearTimeout(statusTimer);
  if ($("status").hidden) return;
  if (!document.hidden) { try { drawStatus(await api("/api/status?since=" + statusN)); } catch { /* try again soon */ } }
  if (!$("status").hidden) statusTimer = setTimeout(pollStatus, 2000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && !$("status").hidden) pollStatus(); });
function meterRow(name, value, text) {
  const l = el("label", name + " ", "meter"), m = el("meter");
  Object.assign(m, { min: 0, max: 100, low: 70, high: 90, optimum: 0, value: value ?? 0 });
  l.append(el("b", text), m);
  return l;
}
function drawStatus(s) {
  $("cpu").value = s.cpu ?? 0; $("cpu-n").textContent = s.cpu == null ? "–" : s.cpu + " %";
  if (s.ram) { $("ram").value = Math.round(100 * s.ram.used / s.ram.total); $("ram-n").textContent = `${gb(s.ram.used)} of ${gb(s.ram.total)}`; }
  $("gpus").replaceChildren(...s.gpu.flatMap((g) => [
    meterRow(g.name, g.busy, (g.busy == null ? "–" : g.busy + " %") + (g.temp != null ? `, ${g.temp} °C` : "")),
    meterRow("Graphics memory", g.total ? Math.round(100 * g.used / g.total) : 0, `${gb(g.used)} of ${gb(g.total)}`),
  ]));
  if (!s.gpu.length) $("gpus").append(el("p", "No graphics card readings.", "hint"));
  const box = $("st-models");
  box.textContent = "";
  if (!s.ollama.on) box.append(el("p", "Ollama is off. No model can answer.", "error"));
  else if (!s.ollama.loaded.length) box.append(el("p", "No model is loaded now. One loads when you ask something.", "hint"));
  for (const m of s.ollama.loaded) {
    const busy = s.now?.running && s.now.model === m.name, p = el("p", undefined, "st-model");
    const gpu = m.size ? Math.round(100 * m.vram / m.size) : 0;
    p.append(el("span", busy ? "Working" : "Loaded", busy ? "dot on" : "dot"), el("strong", m.name),
      el("small", `${gb(m.size)}, ${gpu === 100 ? "all" : gpu + " %"} on the graphics card`));
    box.append(p);
  }
  const wait = s.jobs.filter((j) => j.status === "waiting").length;
  if (wait) box.append(el("p", `${wait} waiting`, "hint"));
  const n = s.now;
  $("st-now").hidden = !n;
  if (n) {
    $("st-now-head").textContent = `${n.running ? "Writing now" : "Last"}: ${n.model}, for ${n.tool}, ${n.seconds} s`;
    $("st-think").hidden = !n.thinking; $("st-think-text").textContent = n.thinking;
    $("st-text").textContent = n.text || (n.running ? "…" : "");
    $("st-text").scrollTop = $("st-text").scrollHeight;
  }
  const log = $("st-log"), atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
  for (const e of s.log) {
    statusN = Math.max(statusN, e.n);
    const li = el("li", undefined, e.kind);
    li.dataset.n = e.n;
    li.append(el("time", new Date(e.t * 1000).toLocaleTimeString("en-GB")), " ", e.text);
    const old = e.replaces && log.querySelector(`li[data-n="${e.replaces}"]`);
    if (old) old.replaceWith(li); else log.append(li);
  }
  while (log.children.length > 200) log.firstChild.remove();
  if (atEnd) log.scrollTop = log.scrollHeight;
}
// the arrow on the right edge: opens Activity, or closes whichever panel is open there
function edgeRight() { $("to-status").setAttribute("aria-expanded", !$("status").hidden || !$("trans").hidden); }
$("to-status").onclick = () => { if (!$("trans").hidden) spPanel(false); else setStatus($("status").hidden); };
$("status-close").onclick = () => setStatus(false);

// ---------- Shut Down: stops the chat, My Space and Ollama. The system does it; this program may not.
$("shutdown").onclick = async () => {
  if (!confirm("Shut down Local AI?\n\nThis stops the chat, My Space and the AI models until you start Local AI again. Answers being written now are stopped.")) return;
  try { await api("/api/shutdown", {}); } catch (e) { alert(e.message); return; }
  show("off");
  const start = Date.now();
  for (;;) {
    await sleep(1500);
    let up = true;
    try { await fetch("/api/status", { cache: "no-store" }); } catch { up = false; }
    if (!up) {
      $("off-title").textContent = "Local AI is off";
      $("off-text").textContent = "You can close this tab. To start it again: " + (navigator.userAgent.includes("Windows")
        ? "open Local AI from the Start menu."
        : "restart the computer, or run: sudo systemctl start ollama local-ai local-private local-ai-gpu");
      return;
    }
    if (Date.now() - start > 40000) {
      $("off-title").textContent = "It did not turn off";
      $("off-text").textContent = "Local AI is still running. Run the installer once more, which sets up this button, then try again.";
      return;
    }
  }
};

async function openArticle(a) {
  try {
    const d = await api("/api/article?" + new URLSearchParams({ book: a.book, path: a.path }));
    $("reader-title").textContent = d.title;
    $("reader-text").textContent = d.text;
    $("reader").showModal();
  } catch (e) { alert(e.message); }
}
$("reader-close").onclick = () => $("reader").close();
$("reader").addEventListener("close", () => { $("reader-file").hidden = true; });

function setMode(k) {
  mode = k;
  $("mode-auto").setAttribute("aria-pressed", k === "auto");
  $("mode-tools").setAttribute("aria-pressed", k !== "auto");
  $("mode-tools").firstElementChild.textContent = k === "auto" ? "Tools" : NAMES[k];
  for (const x of $("mode-menu").children) x.setAttribute("aria-checked", x.dataset.mode === k);
  $("text").placeholder = HINTS[k];
  $("level-row").hidden = k !== "research";
  $("scope-row").hidden = k !== "space";
  $("where-row").hidden = k !== "wikipedia";
  if (k === "wikipedia") loadWhere();
  $("text").focus();
}
for (const k of Object.keys(NAMES)) {
  if (k === "auto" || ((k === "space" || k === "engineering") && !LOCAL)) continue;
  const b = el("button", NAMES[k]);
  b.type = "button"; b.dataset.mode = k;
  b.setAttribute("role", "menuitemradio"); b.setAttribute("aria-checked", "false");
  b.onclick = () => { closeMenus(); setMode(k); };
  $("mode-menu").append(b);
}
$("mode-auto").onclick = () => setMode("auto");
$("text").placeholder = HINTS.auto;

const gb = (n) => (n / 1e9).toFixed(1) + " GB";
const note = (t) => { $("options-note").textContent = t; };
const act = (fn) => async (ev) => {
  if (ev) ev.preventDefault();
  try { await fn(); } catch (e) { note(e.message); window.scrollTo(0, 0); }
};
const size = (n) => (n >= 1e9 ? gb(n) : n >= 1e6 ? Math.round(n / 1e6) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
let have = new Map(), watching = null;

async function watchLibrary(job) {
  watching = job;
  $("library-stop").hidden = false; $("library-stop").disabled = false;
  $("library-stop").onclick = () => { $("library-stop").disabled = true; api("/api/job/" + job + "/stop", {}).catch(() => {}); };
  try {
    await follow(job, (j) => { $("library-status").textContent = j.status === "waiting" ? "Waiting for another download" : j.steps.at(-1) || "Starting"; });
    $("library-status").textContent = "Download finished.";
  } catch (e) {
    $("library-status").textContent = e.message === "Stopped." ? "Stopped. Start it again to continue." : e.message;
  }
  watching = null; $("library-stop").hidden = true; $("catalog").hidden = true;
  if (!$("options").hidden) loadOptions();
}

function showCatalog(list) {
  const box = $("catalog-list"), rows = [];
  box.textContent = "";
  const total = () => {
    const on = rows.filter((r) => r.check.checked), sum = on.reduce((n, r) => n + r.pick().size, 0);
    const whole = on.some((r) => r.c.topic === "all" && r.pick().kind === "Full text");
    $("catalog-total").textContent = on.length ? `Selected: ${on.length}, ${size(sum)}` + (whole && on.length > 1 ? ". All articles already includes the Wikipedia topics." : "") : "Nothing selected";
    $("catalog-get").disabled = !on.length;
  };
  let group = null;
  for (const c of list) {
    if (c.group !== group) { group = c.group; box.append(el("h3", group)); }
    const row = el("div", undefined, "cat"), lab = el("label"), check = el("input"), sel = el("select");
    check.type = "checkbox"; lab.append(check, c.label);
    sel.setAttribute("aria-label", c.label + " version");
    c.versions.forEach((v, i) => { const o = el("option", `${v.kind}, ${size(v.size)}` + (have.has(v.file) ? " (downloaded)" : "")); o.value = i; sel.append(o); });
    const r = { c, check, pick: () => c.versions[sel.value] };
    const fix = () => { check.disabled = have.has(r.pick().file); if (check.disabled) check.checked = false; total(); };
    check.onchange = total; sel.onchange = fix;
    row.append(lab, sel); box.append(row); rows.push(r); fix();
  }
  total();
  $("catalog").hidden = false;
  $("catalog").onsubmit = act(async () => {
    const files = rows.filter((r) => r.check.checked).map((r) => r.pick().file);
    const { job } = await api("/api/library/get", { files });
    $("catalog").hidden = true;
    watchLibrary(job);
  });
}

let fieldNo = 0;
function addTopic(t, open) {
  const box = el("details", undefined, "topic"), head = el("summary", t.name || "New topic"), got = {};
  box.open = open; box.append(head);
  const field = (key, label, tag, value, max) => {
    const l = el("label", label), f = el(tag);
    f.id = "field" + fieldNo++; l.htmlFor = f.id; f.value = value || "";
    if (max) f.maxLength = max;
    if (tag === "textarea") f.rows = 3;
    got[key] = f; box.append(l, f);
  };
  field("name", "Name", "input", t.name, 80);
  field("description", "What are you interested in?", "textarea", t.description, 500);
  field("keywords", "Keywords, separated by commas", "input", (t.keywords || []).join(", "));
  field("angle", "Angle for the summary, such as: what it means for a small business", "input", t.angle, 300);
  field("extract", "Facts to pull out as bullet points, one per line (up to 6)", "textarea", (t.extract || []).join("\n"));
  const l = el("label", undefined, "check"), c = el("input");
  c.type = "checkbox"; c.checked = !!t.search;
  l.append(c, "Also search the web beyond your feeds (sends the name and first keywords to your search service)");
  const del = el("button", "Remove topic");
  del.type = "button"; del.onclick = () => box.remove();
  got.name.oninput = () => { head.textContent = got.name.value || "New topic"; };
  box.append(l, del);
  box.read = () => ({
    name: got.name.value.trim(), description: got.description.value.trim(), angle: got.angle.value.trim(), search: c.checked,
    keywords: got.keywords.value.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 20), extract: lines(got.extract.value).slice(0, 6),
  });
  $("topics").append(box);
  if (open) got.name.focus();
}

function tick(label, on) {
  const l = el("label", undefined, "check"), c = el("input");
  c.type = "checkbox"; c.checked = !!on; l.append(c, label);
  return [l, c];
}

function addPlace(p) {
  const box = el("div", undefined, "card"), top = el("div", undefined, "top"), checks = el("div", undefined, "checks");
  const title = [p.name, p.kind === "country" ? "" : p.country].filter(Boolean).join(", ");
  top.append(el("strong", `${title} (${p.kind})`));
  const del = el("button", "Remove");
  del.type = "button"; del.onclick = () => box.remove(); top.append(del);
  const [nl, news] = tick("News", p.news), [wl, weather] = tick("Weather", p.weather), [sl, find] = tick("Also search the web for news here", p.search);
  checks.append(nl, wl, sl);
  const l = el("label", "Other words that mean this place, separated by commas"), words = el("input");
  words.id = "field" + fieldNo++; l.htmlFor = words.id; words.value = (p.words || []).join(", ");
  box.append(top, checks, l, words);
  box.read = () => ({
    name: p.name, country: p.country || "", code: p.code || "", kind: p.kind, lat: p.lat ?? null, lon: p.lon ?? null,
    news: news.checked, weather: weather.checked, search: find.checked,
    words: words.value.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 10),
  });
  box.same = (q) => q.name === p.name && q.kind === p.kind && (q.code || "") === (p.code || "") && q.lat === p.lat;
  $("places").append(box);
}

const findPlace = act(async () => {
  const q = $("place-q").value.trim(), out = $("place-found");
  if (!q) return;
  out.textContent = "Searching";
  const found = await api("/api/places?" + new URLSearchParams({ q })).catch((e) => { out.textContent = ""; throw e; });
  out.textContent = found.length ? "Choose one:" : "Nothing found. Use the English name.";
  for (const p of found) {
    const b = el("button", [p.name, p.kind === "country" ? "country" : [p.area, p.country].filter(Boolean).join(", ")].join(", "));
    b.type = "button";
    b.onclick = () => {
      const now = [...$("places").children];
      if (now.some((x) => x.same(p))) { out.textContent = "You already have that place."; return; }
      if (now.length >= 12) { out.textContent = "You can have up to 12 places."; return; }
      addPlace(p);
      $("place-q").value = "";
      out.textContent = `Added ${p.name}. `;
      const fresh = p.feeds.filter((f) => !lines($("feeds").value).includes(f));
      if (fresh.length) {
        const fb = el("button", `Add ${fresh.length} news feed${fresh.length > 1 ? "s" : ""} for ${p.country || p.name}`);
        fb.type = "button";
        fb.onclick = () => {
          $("feeds").value = [...lines($("feeds").value), ...fresh].join("\n");
          const old = lines($("notes").value);
          const add = Object.entries(p.notes).filter(([k]) => !old.some((x) => x.startsWith(k + ":"))).map(([k, v]) => k + ": " + v);
          $("notes").value = [...old, ...add].join("\n");
          out.textContent = "Feeds added. Click Save below to keep your changes.";
        };
        out.append(fb);
      }
      out.append(" Click Save below to keep your changes.");
    };
    out.append(" ", b);
  }
});

function showServices(list) {
  const box = $("services"), typed = new Map();
  for (const c of box.children) typed.set(c.dataset.id, c.draft());  // keep unsaved typing
  box.textContent = "";
  const setup = async (order) => { await api("/api/search/setup", { mode: $("search-mode").value, order }); note("Saved."); loadOptions(); };
  const ids = list.map((x) => x.id);
  $("search-mode").onchange = act(() => setup(ids));
  list.forEach((x, n) => {
    const card = el("div", undefined, "card"), top = el("div", undefined, "top"), btn = el("div", undefined, "buttons");
    card.dataset.id = x.id;
    const [l, on] = tick(`${n + 1}. ${x.label}`, x.enabled);
    top.append(l, el("span", x.paused ? "Paused: " + x.paused : `${x.used} searches this month`, x.paused ? "error" : "hint"));
    const info = el("p", x.note, "hint");
    if (x.site) { info.append(" "); inline(info, `[Get a key](${x.site})`); }
    card.append(top, info);
    const key = el("input"), limit = el("input");
    key.type = "password"; key.autocomplete = "off"; key.placeholder = x.has_key ? "A key is saved" : "Paste key here"; key.setAttribute("aria-label", x.label + " key");
    if (x.needs_key) card.append(key);
    const ll = el("label", "Most searches per month (0 means no limit)");
    limit.type = "number"; limit.min = 0; limit.value = x.limit; limit.id = "field" + fieldNo++; ll.htmlFor = limit.id;
    card.append(ll, limit);
    const old = typed.get(x.id);
    if (old) { key.value = old.key; }
    card.draft = () => ({ key: key.value });
    const save = async (k) => {
      const typedKey = k === undefined ? key.value.trim() : k;
      if (x.needs_key && on.checked && !x.has_key && !typedKey) throw new Error(`${x.label} needs a key first.`);
      await api("/api/search/service", { id: x.id, enabled: on.checked, limit: Number(limit.value) || 0, ...(typedKey || k === "" ? { key: typedKey } : {}) });
      key.value = ""; note("Saved."); loadOptions();
    };
    const add = (text, fn, off) => { const b = el("button", text); b.type = "button"; b.disabled = !!off; b.onclick = act(fn); btn.append(b); return b; };
    add("Save", () => save()).className = "main";
    const t = add("Test", async () => {
      t.disabled = true; t.textContent = "Testing";
      try { const r = await api("/api/search/test", { id: x.id }); info.textContent = `Works: found ${r.found} results.`; }
      catch (e) { info.textContent = e.message; }
      t.disabled = false; t.textContent = "Test";
    });
    if (x.needs_key && x.has_key) add("Remove key", async () => { on.checked = false; await save(""); });
    const move = (d) => { const o = [...ids]; [o[n], o[n + d]] = [o[n + d], o[n]]; return setup(o); };
    add("Move up", () => move(-1), n === 0);
    add("Move down", () => move(1), n === ids.length - 1);
    card.append(btn); box.append(card);
  });
}

const picked = new Map();
let browseAt = 0, browseNo = 0;
function browseTotal() {
  const sum = [...picked.values()].reduce((n, b) => n + b.size, 0);
  $("browse-total").textContent = picked.size ? `Selected: ${picked.size}, ${size(sum)}` : "";
  $("browse-get").hidden = !picked.size;
}
const browse = async (more) => {
  const no = ++browseNo;
  if (!more) { browseAt = 0; $("browse-list").textContent = ""; }
  $("browse-count").textContent = "Loading. The first time takes a moment.";
  const r = await api("/api/library/browse?" + new URLSearchParams({ q: $("browse-q").value, group: $("browse-group").value, searchable: !$("browse-all").checked, offset: browseAt }))
    .catch((e) => { $("browse-count").textContent = ""; throw e; });
  if (no !== browseNo) return;  // a newer search has started
  $("browse-count").textContent = `${r.total} libraries` + (r.hidden ? `. ${r.hidden} more are hidden because the AI cannot search them well. Tick the box above to see them.` : "");
  if ($("browse-group").options.length === 1) for (const g of r.groups) $("browse-group").append(el("option", g));
  for (const b of r.books) {
    const row = el("div", undefined, "book"), [l, c] = tick(b.title, picked.has(b.file));
    const facts = [b.group, size(b.size), b.articles ? b.articles.toLocaleString("en") + " pages" : "", b.date,
      { maxi: "with pictures", nopic: "no pictures", mini: "introductions only" }[b.flavour] || "", b.search ? "" : "the AI can search titles at most", b.video ? "has videos" : "", b.have ? "already on this computer" : ""];
    c.disabled = b.have;
    c.onchange = () => { if (c.checked) picked.set(b.file, b); else picked.delete(b.file); browseTotal(); };
    row.append(l, el("p", b.about), el("p", facts.filter(Boolean).join(" · "), "hint"));
    $("browse-list").append(row);
  }
  browseAt += r.books.length;
  $("browse-more").hidden = browseAt >= r.total;
};

const lines = (t) => t.split("\n").map((x) => x.trim()).filter(Boolean);

// Transcription: a built-in Whisper model, or any faster-whisper model on Hugging Face (owner/name)
async function optSpeech() {
  let s;
  try { s = await api("/api/speech"); } catch { return; }
  const box = el("div", undefined, "tool-speech"), row = el("label", "Speech model", "tool"), sel = el("select");
  const own = el("div", undefined, "tool-own"), repo = el("input"), hint = el("p", "", "hint");
  for (const m of s.models) sel.append(Object.assign(el("option", `${m.hf ? m.id : m.label} · ${m.ready ? "ready" : m.size || "not downloaded"}${m.note ? " · " + m.note : ""}`), { value: m.id, title: m.note }));
  sel.append(Object.assign(el("option", "Hugging Face model…"), { value: "" }));
  sel.value = s.model;
  repo.placeholder = "owner/name, such as TalTechNLP/whisper-large-v3-turbo-et-verbatim-2604";
  repo.setAttribute("aria-label", "Hugging Face model"); repo.maxLength = 200;
  const save = async (model, language = s.language) => {
    try { await api("/api/speech/settings", { model, language }); } catch (e) { note(e.message); return; }
    note("Saved. The model downloads the first time it is used."); loadOptions();
    if (typeof spLoadInfo === "function") spLoadInfo();  // the Transcribe list in the side panel
  };
  own.append(repo, button("Save", () => {
    const v = repo.value.trim();
    if (!/^[\w.-]+\/[\w.-]+$/.test(v)) { note("Write the model as owner/name, as on its Hugging Face page."); return; }
    save(v);
  }, "main"));
  own.hidden = true;
  hint.textContent = "Only models with faster-whisper (CTranslate2) files work. For an Estonian model, also choose Estonian in Transcribe.";
  hint.hidden = true;
  sel.onchange = () => {
    own.hidden = hint.hidden = sel.value !== "";
    if (sel.value) save(sel.value); else repo.focus();
  };
  const lrow = el("label", "Language you speak", "tool"), lang = el("select");
  for (const [k, n] of Object.entries(s.languages)) lang.append(Object.assign(el("option", n), { value: k }));
  lang.value = s.language; lang.onchange = () => save(s.model, lang.value);
  lrow.append(lang);
  row.append(sel); box.append(row, own, hint, lrow); $("avs-speech").replaceChildren(box);
}

let fillForms = true;
const loadOptions = act(async () => {
  const fill = fillForms;
  fillForms = false;
  const o = await api("/api/options");
  if (o.error) note(o.error);
  $("tools").textContent = "";
  for (const [k, label] of Object.entries(o.tools)) {
    const row = el("label", label, "tool"), sel = el("select");
    const names = o.models.map((m) => m.name);
    if (!names.includes(o.chosen[k])) {
      const x = el("option", o.chosen[k] + " (not downloaded)"); x.value = o.chosen[k]; sel.append(x);
    }
    for (const n of names) { const x = el("option", n); x.value = n; sel.append(x); }
    sel.value = o.chosen[k];
    sel.onchange = act(async () => { await api("/api/options/model", { tool: k, model: sel.value }); note("Saved."); });
    row.append(sel); $("tools").append(row);
  }
  $("parallel").value = o.parallel ? "many" : "one";
  spaceModels();
  optSpeech();
  deskOptions().catch(() => {});
  if (typeof voOptions === "function") voOptions();
  if (typeof avOptions === "function") avOptions();
  const hw = o.hardware;
  const vram = Math.max(0, ...(hw?.cards || []).map((c) => c.gb));
  optVram = vram;
  $("hardware").textContent = hw ? `This computer: ${hw.ram} GB memory, ${hw.cards.map((c) => `${c.name} with ${c.gb} GB`).join(", ") || "no usable graphics card"}. Suggested model: ${hw.model}.` : "";
  $("disk").textContent = "Free disk space: " + gb(o.free);
  $("models").textContent = "";
  for (const m of o.models) {
    const li = el("li", `${m.name}, ${gb(m.size)}`);
    if (vram && m.size > vram * 0.9e9) li.append(el("span", ` Too big for the ${vram} GB graphics card, so it will be slower.`, "error"));
    const b = el("button", "Remove");
    b.onclick = act(async () => {
      if (!confirm(`Remove ${m.name}? You can download it again later.`)) return;
      await api("/api/models/remove", { name: m.name }); note("Removed."); loadOptions();
    });
    li.append(b); $("models").append(li);
  }
  if (!o.models.length) $("models").append(el("li", "None yet"));
  if (fill) {
    const i = o.interests;
    $("places").textContent = ""; i.places.forEach(addPlace); $("focus").value = i.focus;
    $("topics").textContent = ""; i.topics.forEach((t) => addTopic(t, false));
    $("bias").checked = i.show_bias; $("notes").value = Object.entries(i.source_notes).map(([k, v]) => k + ": " + v).join("\n");
    $("feeds").value = i.feeds.join("\n"); $("max").value = i.max_items;
  }
  $("search-mode").value = o.search_mode;
  showServices(o.search);
  $("library").textContent = "";
  have = new Map(o.library.map((x) => [x.file, x]));
  for (const x of o.library) {
    const li = el("li", `${x.label}, ${size(x.size)}` + (x.docs ? `, ${x.docs} documents inside` : "")), b = el("button", "Remove");
    b.onclick = act(async () => {
      if (!confirm(`Remove ${x.label}? You can download it again later.`)) return;
      await api("/api/library/remove", { name: x.file }); note("Removed."); $("catalog").hidden = true; loadOptions();
    });
    li.append(b); $("library").append(li);
  }
  if (!o.library.length) $("library").append(el("li", "Nothing yet"));
  if (o.library_job && o.library_job !== watching) watchLibrary(o.library_job);
});

$("place-find").onclick = findPlace;
$("place-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); findPlace(); } });
$("browse").addEventListener("submit", act(() => browse(false)));
$("browse-group").onchange = act(() => browse(false));
$("browse-all").onchange = act(() => browse(false));
$("browse-more").onclick = act(() => browse(true));
$("browse-get").onclick = act(async () => {
  const { job } = await api("/api/library/get", { files: [...picked.keys()] });
  picked.clear(); browseTotal(); $("browse-list").textContent = ""; $("browse-more").hidden = true; $("browse-count").textContent = "";
  $("library-status").scrollIntoView({ block: "center" });
  watchLibrary(job);
});
$("catalog-load").onclick = act(async () => showCatalog(await api("/api/library/catalog")));
$("topic-add").onclick = () => {
  if ($("topics").children.length >= 12) { note("You can have up to 12 topics."); window.scrollTo(0, 0); return; }
  addTopic({}, true);
};
let optVram = 0;
async function pullModel(name) {
  const { job } = await api("/api/models/pull", { name });
  try {
    await follow(job, (j) => { $("pull-status").textContent = (j.status === "waiting" ? "Waiting for another job" : j.steps.at(-1) || "Starting") + ` · ${name}`; });
    $("pull-status").textContent = `Downloaded ${name}. Choose it above for a tool.`;
    loadOptions();
  } catch (e) { $("pull-status").textContent = e.message; }
}
$("pull").addEventListener("submit", act(() => pullModel($("pull-name").value.trim())));
// Hugging Face: look up a model's GGUF files, then Ollama downloads the chosen size
$("hf").addEventListener("submit", act(async () => {
  const box = $("hf-files");
  box.textContent = "";
  box.append(el("p", "Looking up…", "hint"));
  let d;
  try { d = await api("/api/models/hf?repo=" + encodeURIComponent($("hf-repo").value.trim())); } catch (e) { box.textContent = ""; box.append(el("p", e.message, "error")); return; }
  box.textContent = "";
  box.append(el("p", `${d.repo}: choose a size. Smaller is quicker and less exact; Q4_K_M is a good middle.`, "hint"));
  const list = el("ul", undefined, "hf-list");
  for (const f of d.files) {
    const li = el("li", `${f.quant}, ${f.size ? gb(f.size) : "size unknown"}`);
    if (optVram && f.size > optVram * 0.9e9) li.append(el("span", ` Too big for the ${optVram} GB graphics card, so it will be slower.`, "error"));
    const b = el("button", "Download");
    b.onclick = act(async () => {
      if (!confirm(`Download ${f.name}${f.size ? ` (${gb(f.size)})` : ""}?`)) return;
      await pullModel(f.name);
    });
    li.append(b); list.append(li);
  }
  box.append(list);
}));
// News settings save by themselves, so a reinstall or leaving the page cannot lose them
let newsDirty = false, newsTimer = null;
const NOTE = /^(?:https?:\/\/)?(?:www\.)?([^\s:\/]+\.[^\s:\/]+)(?:\/[^\s:]*)?\s*(?::|\s[-–]\s)\s*(.+)$/i;
async function saveNews() {
  clearTimeout(newsTimer);
  const badNotes = lines($("notes").value).filter((x) => !NOTE.test(x));
  if (badNotes.length) throw new Error(`Not saved. Write publication notes as "bbc.com: your note". Fix this line: ${badNotes[0]}`);
  const feeds = lines($("feeds").value).map((x) => (/^https?:\/\//i.test(x) ? x : "https://" + x.replace(/^\/+/, "")));
  const badFeed = feeds.find((x) => /\s/.test(x) || !/^https?:\/\/[^/]+\.[^/]+/i.test(x));
  if (badFeed) throw new Error(`Not saved. This news feed is not a web address: ${badFeed.replace(/^https:\/\//, "")}`);
  newsDirty = false;
  try {
  await api("/api/options/interests", { places: [...$("places").children].map((x) => x.read()), focus: $("focus").value, topics: [...$("topics").children].map((x) => x.read()).filter((t) => t.name), show_bias: $("bias").checked,
    source_notes: Object.fromEntries(lines($("notes").value).map((x) => x.match(NOTE)).filter(Boolean).map((m) => [m[1], m[2]])),
    feeds, max_items: Number($("max").value) });
  } catch (e) { newsDirty = true; throw e; }
}
function newsChanged() {
  newsDirty = true;
  clearTimeout(newsTimer);
  newsTimer = setTimeout(autoSaveNews, 1200);
}
async function autoSaveNews() {
  try { await saveNews(); $("news-saved").textContent = "Saved."; $("news-saved").className = "hint"; } catch (e) { $("news-saved").textContent = e.message; $("news-saved").className = "error"; }
}
for (const e of ["input", "change"]) $("interests").addEventListener(e, (ev) => { if (ev.target.id !== "place-q") newsChanged(); });
$("interests").addEventListener("click", (ev) => { const b = ev.target.closest("button[type=button]"); if (b && !["place-find", "topic-add"].includes(b.id)) newsChanged(); });
$("interests").addEventListener("submit", (ev) => { ev.preventDefault(); autoSaveNews(); });
$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try { await api("/api/login", { password: $("pw").value }); $("pw").value = ""; $("login-error").textContent = ""; show(location.hash === "#library" ? "library" : "chat"); }
  catch (e) { $("login-error").textContent = e.message; }
});
// ---------- drop-down menus: Tools, the cog, and the tools under the message box
function closeMenus(except) {
  for (const b of document.querySelectorAll("[aria-haspopup=menu]")) {
    if (b === except) continue;
    b.setAttribute("aria-expanded", "false");
    $(b.getAttribute("aria-controls")).hidden = true;
  }
}
for (const b of document.querySelectorAll("[aria-haspopup=menu]")) {
  const m = $(b.getAttribute("aria-controls"));
  b.addEventListener("click", () => {
    const open = m.hidden;
    closeMenus(b);
    m.hidden = !open; b.setAttribute("aria-expanded", open);
  });
  b.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    closeMenus(b); m.hidden = false; b.setAttribute("aria-expanded", "true");
    const items = [...m.querySelectorAll("button:not([hidden])")];
    (e.key === "ArrowDown" ? items[0] : items.at(-1))?.focus();
  });
  m.addEventListener("keydown", (e) => {
    const items = [...m.querySelectorAll("button:not([hidden])")], i = items.indexOf(document.activeElement);
    if (e.key === "Escape") { closeMenus(); b.focus(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); items[(i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus(); }
  });
  m.addEventListener("click", (e) => { if (e.target.closest("button")) closeMenus(); });
}
document.addEventListener("click", (e) => { if (!e.target.closest(".drop")) closeMenus(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(); });

$("to-chat").onclick = () => show("chat");
$("to-geo").onclick = () => show("geo");
$("to-library").onclick = $("to-library2").onclick = () => show("library");
// My Space is a separate program that only opens on the computer itself
$("to-space").hidden = !LOCAL;

// ---------- the bell: My Space's notifications, in My Space's own frame. This page only sizes the frame.
if (LOCAL) {
  const origin = `http://${location.hostname}:8081`, f = el("iframe", undefined, "bell");
  f.title = "Notifications from My Space"; f.src = origin + "/bell";
  window.addEventListener("message", (ev) => {
    if (ev.origin !== origin || ev.source !== f.contentWindow || typeof ev.data?.bell !== "object") return;
    const w = Number(ev.data.bell.w), h = Number(ev.data.bell.h);
    f.style.width = Math.min(Math.max(w, 44), 420) + "px"; f.style.height = Math.min(Math.max(h, 44), 640) + "px";
  });
  $("bell-slot").append(f);
  $("bell-slot").hidden = false;  // shown before it loads: a hidden frame cannot measure itself
}

// ---------- My Space's models in Options, in My Space's own frame: this page never sees My Space's settings. It only sizes it.
function spaceModels() {
  const box = $("space-models"), old = box.querySelector("iframe");
  if (!LOCAL) { box.textContent = "Choose these on the computer itself: My Space only opens there."; return; }
  const f = el("iframe", undefined, "space-models");
  f.title = "Models for My Space"; f.src = `http://${location.hostname}:8081/models`;
  if (old) f.style.height = old.style.height;  // no jump while it loads again
  box.textContent = "";
  box.append(f);
}
window.addEventListener("message", (ev) => {
  const f = $("space-models").querySelector("iframe");
  if (!f || ev.source !== f.contentWindow || ev.origin !== `http://${location.hostname}:8081` || typeof ev.data?.models !== "object") return;
  const h = Number(ev.data.models.h);
  if (h > 0) f.style.height = Math.min(h, 1200) + "px";
});

// ---------- your day from My Space on the home screen, in My Space's own frame. This page only sizes it.
function todayFrame() {
  $("today").textContent = "";
  const origin = `http://${location.hostname}:8081`, f = el("iframe", undefined, "today");
  f.title = "Your day, from My Space"; f.src = origin + "/today";
  $("today").append(f);
}
window.addEventListener("message", (ev) => {
  const f = $("today").querySelector("iframe");
  if (!f || ev.source !== f.contentWindow || ev.origin !== `http://${location.hostname}:8081` || typeof ev.data?.today !== "object") return;
  const h = Number(ev.data.today.h);
  if (h > 0) f.style.height = Math.min(h, 1600) + "px";
});
// ---------- a desktop pop-up when a job is done while this tab is in the background
const JOB_NAMES = { ask: "Your answer is ready.", download: "A download is finished.", library: "A library download is finished.", geonews: "Geonews is updated." };
// the desktop notifier: a small program in the desktop session, so it also works with the browser closed
async function deskOptions(d) {
  d ||= await api("/api/options/desktop");
  const box = $("desk-kinds"); box.textContent = "";
  for (const [k, name] of Object.entries(d.kinds)) {
    const l = el("label", undefined, "check"), i = el("input");
    i.type = "checkbox"; i.checked = d.show[k];
    i.onchange = act(async () => { await deskOptions(await api("/api/options/desktop", { ...d.show, [k]: i.checked })); note("Saved."); });
    l.append(i, " " + name); box.append(l);
  }
  $("desk-state").textContent = d.running ? "The desktop notifier is running."
    : "The desktop notifier is not running. It starts when you sign in to Ubuntu, after the installer has set it up.";
  $("browser-alert").hidden = d.running;  // else the same thing would pop up twice
}
let jobAlert = false;
try { jobAlert = localStorage.getItem("job-alert") === "1"; } catch { /* off */ }
function alertState() {
  const ok = "Notification" in window;
  $("job-alert").disabled = !ok;
  $("job-alert").checked = ok && jobAlert && Notification.permission === "granted";
  $("job-alert-state").textContent = !ok ? "This browser cannot show pop-ups."
    : Notification.permission === "denied" ? "The browser blocks pop-ups for this page. Allow them in its site settings." : "";
}
$("job-alert").onchange = async () => {
  jobAlert = $("job-alert").checked;
  if (jobAlert && Notification.permission === "default") await Notification.requestPermission();
  try { localStorage.setItem("job-alert", jobAlert ? "1" : "0"); } catch { /* not remembered */ }
  alertState();
};
alertState();
async function jobDone(kind) {
  if (!jobAlert || !document.hidden || !JOB_NAMES[kind] || !("Notification" in window) || Notification.permission !== "granted") return;
  try { if ((await api("/api/options/desktop")).running) return; } catch { /* then show it here */ }
  try { new Notification("Local AI", { body: JOB_NAMES[kind], tag: "job-" + kind }); } catch { /* not allowed */ }
}
$("to-eng").hidden = !LOCAL;
$("to-eng").onclick = () => { location.href = "http://localhost:8083/"; };
$("parallel").onchange = act(async () => {
  await api("/api/options/parallel", { parallel: $("parallel").value === "many" });
  note("Saved. My Space and Engineering have their own setting.");
});
// Options: one part at a time
function optTab(name) {
  for (const b of $("opt-tabs").children) b.setAttribute("aria-selected", b.dataset.opt === name);
  for (const p of document.querySelectorAll("#options > .opt")) p.hidden = p.id !== "opt-" + name;
}
for (const b of $("opt-tabs").children) b.onclick = () => optTab(b.dataset.opt);
$("to-space").onclick = () => { location.href = "http://localhost:8081/"; };
$("to-options").onclick = () => { note(""); if (newsDirty) autoSaveNews(); else fillForms = true; show("options"); };
$("logout").onclick = act(async () => { await api("/api/logout", {}); newChat(); $("chats").textContent = ""; show("login"); });

addEventListener("DOMContentLoaded", () => api("/api/options").then(() => show(location.hash === "#library" ? "library" : "chat")).catch(() => show("login")));
