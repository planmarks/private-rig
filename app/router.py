"""Decides which tool should handle a message."""
import re
import unicodedata

from . import docs, geonews, library, llm, news, research, weather, web, wiki

KINDS = ["chat", "news", "geonews", "weather", "wikipedia", "web", "research", "space"]
GUIDE = """Split the user's message into the separate requests it makes, and choose a tool for each.
Most messages make one request. Several questions about the same thing are one request. A request that needs another's
answer (such as what to wear, after the weather) comes after it; otherwise keep the order of the message. At most 3.
For each request give: "tool"; "detail" as told below; "part": that request alone, as a full question in the user's
words (keep words such as today or tomorrow).
Set "ask" only when there are several requests, doing them in a different order would give a different result, and the
message does not show the order. Then "ask" is one short question to the user about the order. Otherwise leave it empty.
Tools:
- news: asks for news, headlines or a digest. Put a special topic in "detail", or leave it empty.
- geonews: asks what is happening in a country, city or region of the world, about world events, conflicts or
  disasters, or how the media report an event. Also asks about the news map.
- weather: asks about weather or a forecast. Put only the place name in "detail", or leave it empty. Never put days there.
- wikipedia: facts and how-to that do not change often: history, science, people, places, definitions, survival,
  farming, building, repair, engineering. Also the offline library, and books or documents in it.
- web: current facts, prices, products, opening times, or asks to search online.
- research: asks for research or a detailed report.
- space: asks about the user's own saved files, notes and their tags, documents, contracts, companies, clients, invoices, portfolio,
  personal details, or people the user knows: contacts, their phone numbers, emails, addresses and birthdays. Also the
  user's calendar: events, meetings, appointments and plans, the user's to-do lists and shopping lists, and reminders.
  Also the user's own investments: what they own, on which platforms, and what it is worth or gained. Also the
  user's own health: food diary and calories, lab test results, body measurements (weight, HRV, resting heart rate,
  body fat, lean mass, VO2 max) and medical records, and logging a meal, a measurement or a lab result.
  Also asks to be reminded of something, to add to or tick off a to-do list, add a contact or an event, add a client, make or change an invoice, add a portfolio entry, or save
  a buy or a sale of the user's stocks, funds or crypto. Prices in general, without the user's own holdings, are web.
- chat: greetings, writing help, ideas, anything else.
"""
SCHEMA = {"type": "object", "required": ["requests", "ask"], "properties": {
    "requests": {"type": "array", "minItems": 1, "maxItems": 3, "items": {
        "type": "object", "required": ["tool", "detail", "part"], "properties": {
            "tool": {"type": "string", "enum": KINDS}, "detail": {"type": "string"}, "part": {"type": "string"}}}},
    "ask": {"type": "string"}}}
MOST = 3  # requests done from one message
ORDER = "Answer, and I will do them in that order."  # ends the question about the order


# asks to change something in My Space: code decides, so a small model cannot send it elsewhere
ACT = [(r"\b(invoices?|bill|arve\w*)\b", r"\b(make|create|new|generate|prepare|write|issue|draft|change|modify|edit|fix|update|correct|"
        r"amend|re-?export|redo|re-?issue|bill|koosta\w*|tee|teha|loo|genereeri\w*|muuda\w*|paranda\w*)\b"),
       (r"\b(clients?|customers?|klien\w*)\b", r"\b(add|new|save|register|lisa\w*|salvesta\w*|uus|uue)\b"),
       (r"\b(portfol\w*|portfoolio\w*)\b", r"\b(add|new|save|create|make|lisa\w*|salvesta\w*|uus|uue|loo|tee)\b"),
       (r"\b(contacts?|kontakt\w*)\b", r"\b(add|new|save|create|put|update|change|lisa\w*|salvesta\w*|uus|uue|muuda\w*)\b"),
       (r"\b(calendar|events?|meetings?|appointments?|kalend\w*|sundmus\w*|kohtumi\w*)\b",
        r"\b(add|new|save|create|put|schedule|book|make|lisa\w*|salvesta\w*|pane|uus|uue)\b"),
       (r"\b(to-?dos?|to do|todo\w*|checklist|shopping list|grocery list|ulesan\w*|ostunimekir\w*)\b",
        r"\b(add|put|mark|tick|check off|cross off|done|bought|remove|delete|lisa\w*|pane|kustuta\w*|margi\w*)\b"),
       (r"\b(make|create|new|start|take|add|save|jot)( down)?( me)? (a |an )?(new |quick |short )?note\b|\bnote to self\b", r"."),
       (r"\b(notes?|markm\w*)\b|\.md\b", r"\b(add|put|append\w*|insert\w*|under|tick|untick|mark|check off|cross off|remove|"
        r"delete|take out|lisa\w*|pane|kustuta\w*|margi\w*)\b"),
       (r"\b(remind\w*|reminders?|meeldetulet\w*)\b", r"\b(me|set|add|new|create|make|lisa\w*|mulle)\b"),
       (r"\b(bought|buy|purchased|sold|sell|ostsin|ostsime|muusin|myysin)\b", r"\b(shares?|stocks?|crypto\w*|coins?|bitcoins?|btc|ethereum|eth|etfs?|index funds?|gold|silver|aktsia\w*|osak\w*|krupto\w*|kulda|hobedat)\b"),
       (r"\b(ate|eaten|drank|for (breakfast|lunch|dinner|supper|a snack|snack)|(log|add|save) (a |my |this )?(meal|food|breakfast|lunch|dinner|snack)|soin|join|hommikusoogiks|lounaks|ohtusoogiks)\b", r"."),
       (r"\b(i weigh|my weight|weight (is|was|today)|weighed|kaalun|hrv|heart rate variability|resting heart rate|rhr|body fat|lean (body )?mass|vo2 ?max|rasvaprotsent)\b", r"\d"),
       (r"\b(vitamin d|vitamin b12|b12|ferritin|cholesterol|ldl|hdl|glucose|ha?emoglobin|tsh|hs-?crp|crp|alt|alat|alp|creatinine|creatine|egfr|platelets?|wbc|albumin|folate|ha?ematocrit|mcv|mchc|rdw|mpv|neutrophils|lymphocytes|monocytes|eosinophils|basophils|d-vitamiin|kolesterool|ferritiin|glukoos)\b", r"\d"),
       (r"\b(dashboard|home ?screen|home ?page|chat home|front page|start page|avaleh\w*)\b", r"\b(lists?|to-?dos?|todo\w*|nimekir\w*)\b")]

TRADE = next(x for x in ACT if "bought" in x[0])  # buying and selling investments


def changes_space(text):
    t = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    a, b = ACT[-1]  # "show my list on the home screen" starts like a question
    if re.search(a, t) and re.search(b, t):
        return True
    if re.match(r"^\W*(how|what|which|when|who|where|why|list|show|did|does|is|are|was|should|kas|mitu|mis|millal|kes|kus)\b", t):
        return False
    if re.search(r"\bnow (have|own|hold)\b", t) and re.search(TRADE[1], t):  # "I now have 12 shares of Apple"
        return True
    if re.search(TRADE[0], t) and re.search(r"\d", t) and re.search(r"(?<![\w.])[A-Z]{2,5}(?:[.-][A-Z]{1,4})?(?![\w.])", text):
        return True  # "Sold 3 NVDA": a symbol in capitals
    return any(re.search(a, t) and re.search(b, t) for a, b in ACT)


def plan(job, text):
    """The requests in a message, in the order to do them: [{"tool", "detail", "part"}], and a question about the order
    when that is not clear ("" if it is)."""
    mine = "; ".join(t for k, t in docs.titles() if k.startswith("doc:"))[:500]
    tags = ", ".join(docs.tag_names())[:300]
    guide = GUIDE + (f"Documents in the offline library (for wikipedia): {mine}\n" if mine else "") \
        + (f"Kinds of files in the offline library (for wikipedia): {tags}\n" if tags else "")
    r = llm.ask("routing", guide, text[:1500], SCHEMA, 400, job.cancelled) or {}
    todo = []
    for x in (r.get("requests") or [])[:MOST] if isinstance(r.get("requests"), list) else []:
        if not isinstance(x, dict):
            continue
        tool = x.get("tool") if x.get("tool") in KINDS else "chat"
        part = llm.plain(str(x.get("part") or "")).strip()[:1500]
        todo.append({"tool": tool, "detail": llm.plain(str(x.get("detail") or ""))[:80], "part": part})
    # one request: it is the whole message, so nothing the model left out is lost
    if len(todo) <= 1:
        return [{**(todo[0] if todo else {"tool": "chat", "detail": ""}), "part": text}], ""
    ask = llm.plain(str(r.get("ask") or "")).strip()[:300]
    return todo, ask if ask.endswith("?") else ""


def route(job, text):
    """The tool for a message with one request."""
    first = plan(job, text)[0][0]
    return first["tool"], first["detail"]


def handle(job, text, mode, level, history, where=""):
    detail, auto = "", mode == "auto"
    if auto and changes_space(text):
        mode = "space"
    elif auto and (wiki.asks_about_library(text) or docs.named(text)):
        mode = "wikipedia"
    elif auto:
        job.step("Understanding your request")
        if len(history) >= 2 and history[-1]["role"] == "assistant" and history[-1]["content"].rstrip().endswith(ORDER) \
                and history[-2]["role"] == "user":
            # the answer to the question about the order: the requests are in the message before it
            text = f"{history[-2]['content'][:1200]}\n(Do these in this order: {text[:300]})"
            history = history[:-2]
        todo, ask = plan(job, text)
        if ask and "(Do these in this order:" not in text:  # asked once is enough
            return {"tool": "chat", "text": ask + "\n\n" + ORDER}
        if len(todo) > 1:
            return several(job, text, todo, level, history)
        mode, detail = todo[0]["tool"], todo[0]["detail"]
    if auto and mode == "research":
        # research is long and searches a lot, so the user starts it themselves
        return {"tool": "chat", "text": "This looks like a research job. It takes a while and does several web searches. "
                "To start it, choose **Research** below the message box and send your request again."}
    if mode == "space":
        # this program cannot open private files; the page shows My Space's own window instead
        return {"tool": "space", "text": ""}
    out = _do(job, text, mode, level, history, detail, auto, where if mode == "wikipedia" and not auto else "")
    out["tool"] = mode
    return out


NAMED = {"chat": "Chat", "news": "News", "geonews": "Geonews", "weather": "Weather", "wikipedia": "Library", "web": "Web search",
         "research": "Research", "space": "My Space"}


def several(job, text, todo, level, history):
    """A message with several requests: each is done in turn, and each sees the answers before it."""
    texts, out, earlier = [], {"tools": []}, []
    for n, t in enumerate(todo, 1):
        tool, part = t["tool"], t["part"] or text
        job.step(f"Request {n} of {len(todo)}: {NAMED[tool]}")
        if tool == "space":
            # My Space is another program: it answers in its own window, after these answers
            out["space"] = part[:1000]
            out["tools"].append(tool)
            continue
        if tool == "research":
            texts.append(f"**{part}**\n\nThis looks like a research job. To start it, choose **Research** below the message box "
                         "and send it on its own.")
            continue
        # a chat request may need the answers before it, such as what to wear after the weather
        r = _do(job, part, tool, level, history + earlier, t["detail"], True, "")
        if job.cancelled():
            break
        answer = r.get("text") or ""
        if r.get("articles"):
            if "articles" in out:  # one list of sources per message: the later ones are named in the text
                answer += "\n\nSources: " + "; ".join(a.get("title", "") for a in r["articles"] if a.get("title"))
            else:
                out["articles"] = r["articles"]
        for k in ("events", "saved"):
            if r.get(k) and k not in out:
                out[k] = r[k]
        texts.append(answer)
        earlier += [{"role": "user", "content": part}, {"role": "assistant", "content": answer[:3000]}]
        out["tools"].append(tool)
    out["tool"] = next((x for x in out["tools"] if x != "space"), "chat")
    out["text"] = "\n\n---\n\n".join(x for x in texts if x.strip())
    return out


def _do(job, text, mode, level, history, detail, auto, where):
    if mode == "weather":
        job.step("Getting the forecast")
        return {"text": weather.answer(text, detail if auto else "")}
    if mode == "news":
        return news.digest(job, detail if auto else text)
    if mode == "geonews":
        return geonews.answer(job, text)
    if mode == "wikipedia":
        return wiki.answer(job, text, history, where)
    if mode == "web":
        return web.answer(job, text)
    if mode == "research":
        return research.run(job, text, level)
    job.step("Thinking")
    libs = ", ".join(x["label"] for x in library.installed())[:700] or "none yet"
    msgs = [{"role": "system", "content": "You are a helpful assistant running on the user's own computer. Use plain, "
             "short English. If you are not sure, say so. In this chat you cannot go online or open files. The user can "
             "pick other tools on the page: News, Geonews (news on a world map), Weather, Library (offline Wikipedia, books and documents), Web search, Research. "
             "Never claim you used them. Offline libraries on this computer: " + libs + "."}]
    size, keep = 0, []
    for m in reversed(history):
        size += len(m["content"])
        if size > 6000:
            break
        keep.insert(0, m)
    msgs += keep + [{"role": "user", "content": text}]
    return {"text": llm.plain(llm.chat("chat", msgs, max_tokens=800, cancelled=job.cancelled))}
