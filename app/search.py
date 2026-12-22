"""Web search services. Uses several, and switches when one reaches its limit."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from lxml import html as lx

from . import config
from .llm import plain
from .netguard import FetchError, fetch
from .text import clean_url

HOUR = 3600
_pause: dict = {}  # service -> (until, reason)
_last: dict = {}
_locks = {s: threading.Lock() for s in config.SERVICES}
_usage_lock = threading.Lock()


# ---------- each service

def _duck(q, n, recent, key, region="wt-wt"):
    """DuckDuckGo's simple results page. If it asks for a human check, we stop; we never try to get around it."""
    raw = fetch("https://html.duckduckgo.com/html/?" + urlencode(
        {"q": q, "kl": region, **({"df": "w"} if recent else {})}))[0]
    if b"anomaly" in raw or b"captcha" in raw.lower():
        raise FetchError("wants a human check", 429)
    return parse_duck(raw)


def parse_duck(raw):
    out = []
    for box in lx.fromstring(raw).xpath('//div[contains(concat(" ",@class," ")," result ")]'):
        a = box.xpath('.//a[contains(@class,"result__a")]')
        if not a or "result--ad" in box.get("class", ""):
            continue
        u = urljoin("https://duckduckgo.com/", a[0].get("href", ""))
        p = urlsplit(u)
        if p.hostname == "duckduckgo.com":
            u = parse_qs(p.query).get("uddg", [""])[0] if p.path == "/l/" else ""
        note = box.xpath('.//*[contains(@class,"result__snippet")]')
        out.append((u, a[0].text_content(), note[0].text_content() if note else ""))
    return out


def _json(url, headers, body=None):
    h = {"Accept": "application/json", **headers}
    if body is None:
        return json.loads(fetch(url, headers=h)[0])
    return json.loads(fetch(url, headers={**h, "Content-Type": "application/json"}, body=json.dumps(body).encode())[0])


def _rows(items, url, title, text):
    return [(r.get(url), r.get(title), r.get(text)) for r in items or [] if isinstance(r, dict)]


def _brave(q, n, recent, key):
    d = _json("https://api.search.brave.com/res/v1/web/search?" + urlencode(
        {"q": q, "count": n, "text_decorations": "false", **({"freshness": "pw"} if recent else {})}),
        {"X-Subscription-Token": key})
    return _rows(d.get("web", {}).get("results"), "url", "title", "description")


def _tavily(q, n, recent, key):
    d = _json("https://api.tavily.com/search", {"Authorization": "Bearer " + key},
              {"query": q, "max_results": n, "search_depth": "basic", **({"time_range": "week"} if recent else {})})
    return _rows(d.get("results"), "url", "title", "content")


def _exa(q, n, recent, key):
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00.000Z")
    d = _json("https://api.exa.ai/search", {"x-api-key": key},
              {"query": q, "numResults": n, "type": "auto", **({"startPublishedDate": since} if recent else {})})
    return _rows(d.get("results"), "url", "title", "text")


def _langsearch(q, n, recent, key):
    d = _json("https://api.langsearch.com/v1/web-search", {"Authorization": "Bearer " + key},
              {"query": q, "count": n, "freshness": "oneWeek" if recent else "noLimit"})
    return _rows(((d.get("data") or {}).get("webPages") or {}).get("value"), "url", "name", "snippet")


def _serper(q, n, recent, key):
    d = _json("https://google.serper.dev/search", {"X-API-KEY": key},
              {"q": q, "num": n, **({"tbs": "qdr:w"} if recent else {})})
    return _rows(d.get("organic"), "link", "title", "snippet")


CALLS = {"duckduckgo": _duck, "brave": _brave, "tavily": _tavily, "exa": _exa, "langsearch": _langsearch,
         "serper": _serper}


# ---------- counting and pausing

def _month():
    return datetime.now().strftime("%Y-%m")


def usage():
    try:
        d = json.loads((config.STATE / "usage.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return d.get(_month(), {})


def _take(service, limit):
    """Count one search. False if the monthly limit is reached (0 means no limit)."""
    with _usage_lock:
        u = usage()
        if limit and u.get(service, 0) >= limit:
            return False
        u[service] = u.get(service, 0) + 1
        config.atomic_write(config.STATE / "usage.json", json.dumps({_month(): u}))
        return True


def paused(service):
    until, why = _pause.get(service, (0, ""))
    return why if until > time.time() else ""


def unpause(service):
    _pause.pop(service, None)


def status():
    s, used = config.load()["search"], usage()
    return [{"id": i, **config.SERVICES[i], "enabled": s["enabled"][i], "has_key": bool(s["keys"].get(i)),
             "limit": s["limits"][i], "used": used.get(i, 0), "paused": paused(i)} for i in s["order"]]


def _usable(s, i):
    return s["enabled"][i] and (not config.SERVICES[i]["needs_key"] or bool(s["keys"].get(i)))


def ready():
    """Explain what is missing, or return an empty text."""
    s = config.load()["search"]
    if any(_usable(s, i) for i in s["order"]):
        return ""
    return "No search service is ready. Open Options, turn one on, and add its key if it needs one."


# ---------- searching

def call(service, query, count=6, recent=False):
    """Search with one service. Pauses it if it fails."""
    s = config.load()["search"]
    name = config.SERVICES[service]["label"]
    with _locks[service]:
        time.sleep(max(0, (4 if service == "duckduckgo" else 1.1) - (time.monotonic() - _last.get(service, -99))))
        _last[service] = time.monotonic()
        if not _take(service, s["limits"][service]):
            raise FetchError(f"{name}: your monthly limit is reached")
        try:
            rows = CALLS[service](query[:380], count, recent, s["keys"].get(service, ""))
        except FetchError as e:
            code = e.status
            if (code in (401, 403) and service != "duckduckgo") or (code == 422 and service == "brave"):
                wait, why = 30 * 24 * HOUR, "the key was not accepted"
            elif code in (402, 432, 433):
                wait, why = 12 * HOUR, "its limit is used up"
            elif code in (202, 403, 418, 429):
                wait, why = HOUR, "it is limiting searches"
            elif code == 400 and service == "serper":
                wait, why = 12 * HOUR, "it refused the search; the credits may be used up"
            else:
                wait, why = 120, "it did not answer properly"
            _pause[service] = (time.time() + wait, why)
            raise FetchError(f"{name}: {why}")
        except (ValueError, AttributeError, TypeError):
            _pause[service] = (time.time() + 120, "it did not answer properly")
            raise FetchError(f"{name}: it did not answer properly")
    out, seen = [], set()
    for u, title, text in rows:
        u = clean_url(u or "")
        if u and u not in seen:
            seen.add(u)
            out.append({"url": u, "title": plain(title or "")[:150] or u, "text": plain(text or "")[:400], "by": [name]})
    return out[:count]


def _same(u):
    p = urlsplit(u)
    return (p.hostname or "").removeprefix("www.") + p.path.rstrip("/") + "?" + p.query


def merge(lists, count):
    """Mix results. Pages that several services rank high come first."""
    score, item = {}, {}
    for rows in lists:
        for rank, r in enumerate(rows):
            k = _same(r["url"])
            score[k] = score.get(k, 0) + 1 / (20 + rank)
            if k in item:
                item[k]["by"] = item[k]["by"] + r["by"]
                item[k]["text"] = item[k]["text"] or r["text"]
            else:
                item[k] = dict(r)
    return [item[k] for k in sorted(score, key=lambda k: -score[k])][:count]


def search(query, count=6, recent=False):
    problem = ready()
    if problem:
        raise FetchError(problem)
    s = config.load()["search"]
    use = [i for i in s["order"] if _usable(s, i)]
    errors = [f"{config.SERVICES[i]['label']}: {paused(i)}" for i in use if paused(i)]
    use = [i for i in use if not paused(i)]

    def attempt(i):
        try:
            return call(i, query, count, recent)
        except FetchError as e:
            errors.append(str(e))
            return None

    if s["mode"] == "together" and len(use) > 1:
        with ThreadPoolExecutor(len(use)) as ex:
            lists = [x for x in ex.map(attempt, use) if x is not None]
        if lists:
            return merge(lists, count)
    else:
        worked = False
        for i in use:
            got = attempt(i)
            worked = worked or got is not None
            if got:
                return got
        if worked:
            return []
    raise FetchError("No search service could be used. " + ". ".join(dict.fromkeys(errors)) + ".")


def used_by(rows):
    return ", ".join(dict.fromkeys(n for r in rows for n in r.get("by", [])))


KEY = re.compile(r"[A-Za-z0-9_.:-]{0,200}")
