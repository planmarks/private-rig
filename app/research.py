"""Research: plan, search, read, keep checked facts, look for gaps, write files."""
import time
from datetime import date
from urllib.parse import urlsplit

from . import config, web
from .llm import ask, plain
from .netguard import FetchError
from .text import chunks, cite, clean_url, link, same

LEVELS = {"quick": {"pages": 6, "minutes": 15, "rounds": 1}, "deep": {"pages": 18, "minutes": 45, "rounds": 2}}
LIST = {"type": "array", "items": {"type": "string"}}


def _list(d, key, n):
    v = (d or {}).get(key)
    return [plain(x)[:200] for x in v if isinstance(x, str) and plain(x)][:n] if isinstance(v, list) else []


def run(job, topic, level="quick"):
    lim = LEVELS.get(level, LEVELS["quick"])
    end = time.monotonic() + lim["minutes"] * 60
    if web.ready():
        raise FetchError(web.ready())
    job.step("Planning")
    plan = ask("research", "Plan research on the topic. Give 3 to 5 clear questions and 3 to 5 short web search "
               "queries. Never put private details in queries.", topic,
               {"type": "object", "required": ["questions", "queries"],
                "properties": {"questions": LIST, "queries": LIST}}, 500, job.cancelled)
    questions = _list(plan, "questions", 5) or [topic]
    queries = _list(plan, "queries", 5) or [topic[:200]]
    facts, sources, seen, asked = [], [], set(), []

    for rnd in range(lim["rounds"]):
        for q in queries:
            if q in asked or time.monotonic() > end:
                continue
            asked.append(q)
            job.step(f"Searching: {q}")
            try:
                found = web.search(q, 5)
            except FetchError as e:
                if not sources:
                    raise
                job.step(str(e))
                continue
            per_query = 0
            for f in found:
                host = urlsplit(f["url"]).hostname
                same_site = sum(s["host"] == host for s in sources)
                if f["url"] in seen or same_site >= 3 or per_query >= 3 \
                        or len(sources) >= lim["pages"] * (rnd + 1) // lim["rounds"] or time.monotonic() > end:
                    continue
                seen.add(f["url"])
                per_query += 1
                _read(job, f, host, questions, facts, sources)
        if rnd + 1 < lim["rounds"] and time.monotonic() < end:
            job.step("Looking for gaps")
            gaps = ask("research", "Given the questions and the facts found, write up to 3 short web search queries for "
                       "what is still missing.", "Questions:\n" + "\n".join(questions) + "\n\nFacts:\n"
                       + "\n".join(f["claim"] for f in facts)[:5000],
                       {"type": "object", "required": ["queries"], "properties": {"queries": LIST}}, 200, job.cancelled)
            queries = _list(gaps, "queries", 3)
    if not facts:
        raise FetchError("I found no facts I could check. Try a narrower or different topic.")
    job.step("Writing the report")
    return _write(job, topic, questions, asked, facts, sources)


def _read(job, f, host, questions, facts, sources):
    job.step(f"Reading: {f['title']}")
    try:
        text, final = web.read(f["url"])
    except FetchError:
        return
    sources.append({"title": f["title"], "url": clean_url(final) or f["url"], "host": host})
    num, qs = len(sources), "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
    schema = {"type": "object", "required": ["facts"], "properties": {"facts": {"type": "array", "items": {
        "type": "object", "required": ["question", "claim", "quote"], "properties": {
            "question": {"type": "integer"}, "claim": {"type": "string"}, "quote": {"type": "string"}}}}}}
    for part in chunks(text):
        job.check()
        r = ask("research", "From the page, list up to 4 facts that answer the numbered questions. For each: the question "
                "number, the fact in one plain sentence, and a short exact quote copied from the page that proves it. "
                "If nothing fits, return an empty list. " + web.DATA,
                f"Questions:\n{qs}\n\nPage:\n{part}", schema, 600, job.cancelled) or {}
        got = r.get("facts")
        for x in (got if isinstance(got, list) else [])[:4]:
            if not isinstance(x, dict):
                continue
            claim, quote = plain(x.get("claim", ""))[:400], str(x.get("quote", ""))[:300]
            n = x.get("question")
            # a fact is kept only if its quote is really on the page
            if claim and same(quote, part) and not any(y["claim"] == claim for y in facts):
                facts.append({"claim": claim, "quote": " ".join(plain(quote).split())[:200], "src": num,
                              "q": n if isinstance(n, int) and 1 <= n <= len(questions) else 1})


def _write(job, topic, questions, asked, facts, sources):
    listing, used = "", 0
    for f in facts:
        line = f"- {f['claim']} [{f['src']}]\n"
        if used + len(line) > 6000:
            break
        listing, used = listing + line, used + len(line)
    summary = ask("research", "Write a short summary in plain words using only these facts. Keep the source numbers such "
                  "as [1]. Say where sources disagree. Do not add anything.",
                  f"Topic: {topic}\n\nFacts:\n{listing}", max_tokens=600, cancelled=job.cancelled)
    summary = cite(plain(summary), len(sources))
    src = [f"{i}. {link(s['title'], s['url'])}" for i, s in enumerate(sources, 1)]
    find = [f"# Findings: {topic}", ""]
    for i, q in enumerate(questions, 1):
        find += [f"## {q}", ""]
        mine = [f for f in facts if f["q"] == i]
        for f in mine:
            find += [f"- {f['claim']} [{f['src']}]", f"  - Quote: \"{f['quote']}\""]
        find += [] if mine else ["Nothing found."]
        find.append("")
    missing = [q for i, q in enumerate(questions, 1) if not any(f["q"] == i for f in facts)]
    one = [q for i, q in enumerate(questions, 1) if len({f["src"] for f in facts if f["q"] == i}) == 1]
    note = ("The quotes were found on the pages by code. The summary and the wording of facts were written by a small "
            "AI model. Check important points at the source.")
    readme = (f"# {topic}\n\nResearched {date.today()}. {len(sources)} pages read, {len(facts)} facts kept.\n\n"
              f"## Summary\n\n{summary}\n\n## Files\n\n- `findings.md`: facts by question, with quotes\n"
              f"- `sources.md`: pages read\n- `open-questions.md`: what is missing\n\n## How reliable is this?\n\n{note}\n")
    opened = ["# Open questions", "", "## Nothing found", ""] + ([f"- {q}" for q in missing] or ["- None"]) \
        + ["", "## Only one source", ""] + ([f"- {q}" for q in one] or ["- None"])
    d = config.save_new("research", config.slug(topic), {
        "README.md": readme, "findings.md": "\n".join(find),
        "sources.md": "\n".join(["# Sources", ""] + src + ["", "## Searches used", ""] + [f"- {a}" for a in asked]),
        "open-questions.md": "\n".join(opened) + "\n"})
    extra = "\n\n**Not answered:** " + "; ".join(missing) if missing else ""
    return {"text": f"## Summary\n\n{summary}{extra}\n\n**Sources**\n\n" + "\n".join(src) + f"\n\n{note}",
            "saved": str(d)}
