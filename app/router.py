"""Decides which tool should handle a message."""
import re
import unicodedata

from . import docs, geonews, library, llm, news, research, weather, web, wiki

KINDS = ["chat", "news", "geonews", "weather", "wikipedia", "web", "research", "space"]
GUIDE = """Choose the tool for the user's message.
- news: asks for news, headlines or a digest. Put a special topic in "detail", or leave it empty.
- geonews: asks what is happening in a country, city or region of the world, about world events, conflicts or
  disasters, or how the media report an event. Also asks about the news map.
- weather: asks about weather or a forecast. Put only the place name in "detail", or leave it empty. Never put days there.
- wikipedia: facts and how-to that do not change often: history, science, people, places, definitions, survival,
  farming, building, repair, engineering. Also the offline library, and books or documents in it.
- web: current facts, prices, products, opening times, or asks to search online.
- research: asks for research or a detailed report.
- space: asks about the user's own saved files, notes, documents, contracts, companies, clients, invoices, portfolio or
  personal details. Also asks to add a client, make or change an invoice, or add a portfolio entry.
- chat: greetings, writing help, ideas, anything else.
"""
SCHEMA = {"type": "object", "required": ["tool", "detail"], "properties": {
    "tool": {"type": "string", "enum": KINDS}, "detail": {"type": "string"}}}


# asks to change something in My Space: code decides, so a small model cannot send it elsewhere
ACT = [(r"\b(invoices?|bill|arve\w*)\b", r"\b(make|create|new|generate|prepare|write|issue|draft|change|modify|edit|fix|update|correct|"
        r"amend|re-?export|redo|re-?issue|bill|koosta\w*|tee|teha|loo|genereeri\w*|muuda\w*|paranda\w*)\b"),
       (r"\b(clients?|customers?|klien\w*)\b", r"\b(add|new|save|register|lisa\w*|salvesta\w*|uus|uue)\b"),
       (r"\b(portfol\w*|portfoolio\w*)\b", r"\b(add|new|save|create|make|lisa\w*|salvesta\w*|uus|uue|loo|tee)\b")]


def changes_space(text):
    t = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    if re.match(r"^\W*(how|what|which|when|who|where|why|list|show|did|does|is|are|was|kas|mitu|mis|millal|kes|kus)\b", t):
        return False
    return any(re.search(a, t) and re.search(b, t) for a, b in ACT)


def route(job, text):
    mine = "; ".join(t for k, t in docs.titles() if k.startswith("doc:"))[:500]
    tags = ", ".join(docs.tag_names())[:300]
    guide = GUIDE + (f"Documents in the offline library (for wikipedia): {mine}\n" if mine else "") \
        + (f"Kinds of files in the offline library (for wikipedia): {tags}\n" if tags else "")
    r = llm.ask("routing", guide, text[:1500], SCHEMA, 80, job.cancelled) or {}
    tool = r.get("tool") if r.get("tool") in KINDS else "chat"
    return tool, llm.plain(r.get("detail", ""))[:80]


def handle(job, text, mode, level, history, where=""):
    detail, auto = "", mode == "auto"
    if auto and changes_space(text):
        mode = "space"
    elif auto and (wiki.asks_about_library(text) or docs.named(text)):
        mode = "wikipedia"
    elif auto:
        job.step("Understanding your request")
        mode, detail = route(job, text)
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
