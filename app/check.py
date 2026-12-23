"""The online checks for My Space's Incognito tab, as a small program of its own.

My Space has no internet, by design. This program has internet but no files: it cannot open My Space, the chat
program or the library. My Space sends it one thing at a time (an email, a username, a search) and keeps the answers.
Passwords never come here: only the first 5 letters of a password's SHA-1 fingerprint, as Have I Been Pwned asks.

Only My Space knows the key, so other programs on the computer cannot use this one.
"""
import hashlib
import hmac
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import tickers, wallets
from .netguard import FetchError, fetch, part

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def key():
    """From systemd (LoadCredential), or from the environment when testing."""
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "check-key").is_file():
        return (Path(d) / "check-key").read_text().strip()
    return os.environ.get("LOCALAI_CHECK_KEY", "")


@app.middleware("http")
async def guard(req: Request, call_next):
    k = key()
    if len(k) < 32 or not hmac.compare_digest(req.headers.get("x-check-key", ""), k):
        return JSONResponse({"detail": "Not allowed"}, 403)
    if req.method != "POST" or not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"detail": "JSON only"}, 415)
    return await call_next(req)


def _get(url, headers=None, kinds=("text/", "xml", "json")):
    """(status, bytes). 200 and 404 are answers; anything else means the site did not say."""
    try:
        return 200, fetch(url, headers=headers, kinds=kinds, seconds=20, max_bytes=2_000_000)[0]
    except FetchError as e:
        return e.status or 0, b""


def _json(url, headers=None):
    s, raw = _get(url, {"Accept": "application/json", **(headers or {})})
    try:
        return s, json.loads(raw) if s == 200 else None
    except ValueError:
        return 0, None


# ---------- passwords: only 5 letters of each fingerprint leave the computer

class Prefixes(BaseModel):
    prefixes: list[str] = Field(max_length=500)


@app.post("/pwned-range")
def pwned_range(b: Prefixes):
    out = {}
    for p in dict.fromkeys(x.upper() for x in b.prefixes):
        if not re.fullmatch(r"[0-9A-F]{5}", p):
            raise HTTPException(400, "Bad prefix")
        s, raw = _get(f"https://api.pwnedpasswords.com/range/{p}", {"Add-Padding": "true"})
        if s != 200:
            raise HTTPException(502, "Have I Been Pwned did not answer. Try again later.")
        out[p] = {line.split(":")[0]: int(line.split(":")[1]) for line in raw.decode().split() if ":" in line and not line.endswith(":0")}
    return out


# ---------- emails

class Email(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    hibp_key: str = Field("", max_length=100)


@app.post("/email-breaches")
def email_breaches(b: Email):
    """Known leaks that held this email. Have I Been Pwned if there is a key (paid), else XposedOrNot (free)."""
    e = b.email.strip().lower()
    if b.hibp_key:
        s, d = _json(f"https://haveibeenpwned.com/api/v3/breachedaccount/{quote(e)}?truncateResponse=false", {"hibp-api-key": b.hibp_key})
        if s == 404:
            return {"source": "Have I Been Pwned", "breaches": []}
        if s == 200 and isinstance(d, list):
            return {"source": "Have I Been Pwned", "breaches": [
                {"name": x.get("Title") or x.get("Name", ""), "domain": x.get("Domain", ""), "date": x.get("BreachDate", ""),
                 "data": x.get("DataClasses", [])[:20]} for x in d]}
        raise HTTPException(502, "Have I Been Pwned did not answer" + (" (check the key)" if s == 401 else "") + ".")
    s, d = _json(f"https://api.xposedornot.com/v1/breach-analytics?email={quote(e)}")
    if s == 404:
        return {"source": "XposedOrNot", "breaches": []}
    if s == 200 and isinstance(d, dict):
        rows = ((d.get("ExposedBreaches") or {}).get("breaches_details")) or []
        return {"source": "XposedOrNot", "breaches": [
            {"name": x.get("breach", ""), "domain": x.get("domain", ""), "date": str(x.get("xposed_date", "")),
             "data": [y.strip() for y in str(x.get("xposed_data", "")).split(";") if y.strip()][:20]} for x in rows if isinstance(x, dict)]}
    s, d = _json(f"https://api.xposedornot.com/v1/check-email/{quote(e)}")
    if s == 404:
        return {"source": "XposedOrNot", "breaches": []}
    if s == 200 and isinstance(d, dict):
        names = [n for group in d.get("breaches") or [] for n in (group if isinstance(group, list) else [group])]
        return {"source": "XposedOrNot", "breaches": [{"name": str(n), "domain": "", "date": "", "data": []} for n in names]}
    raise HTTPException(502, "XposedOrNot did not answer. Try again later.")


@app.post("/email-accounts")
def email_accounts(b: Email):
    """Public places that show this email. Signing-in or password-reset pages are never used: that would send you
    emails and is against those sites' rules."""
    e = b.email.strip().lower()
    out = []
    s, _ = _get(f"https://www.gravatar.com/avatar/{hashlib.md5(e.encode()).hexdigest()}?d=404&s=40", kinds=("image",))
    out.append({"site": "Gravatar (profile picture used on many sites)", "found": {200: True, 404: False}.get(s),
                "url": f"https://gravatar.com/{hashlib.sha256(e.encode()).hexdigest()}"})
    s, d = _json(f"https://api.github.com/search/commits?q=author-email:{quote(e)}&per_page=1",
                 {"Accept": "application/vnd.github+json"})
    n = d.get("total_count") if s == 200 and isinstance(d, dict) else None
    out.append({"site": "GitHub (public code commits with this email)", "found": None if n is None else n > 0,
                "count": n, "url": f"https://github.com/search?q=author-email%3A{quote(e)}&type=commits"})
    return {"accounts": out}


# ---------- usernames: public profile pages and open APIs only

def _status(url):
    s, _ = _get(url)
    return {200: True, 404: False, 410: False}.get(s)


def _api(url, test, headers=None):
    s, d = _json(url, headers)
    if s == 404:
        return False
    return None if s != 200 or d is None else bool(test(d))


def _text(url, yes, no):
    s, raw = _get(url)
    if s == 404:
        return False
    if s != 200:
        return None
    return True if yes.encode() in raw else False if no.encode() in raw else None


# (name, profile address, how to check). The address has {u} for the username.
SITES = [
    ("GitHub", "https://github.com/{u}", lambda u: _api(f"https://api.github.com/users/{u}", lambda d: d.get("login"))),
    ("GitLab", "https://gitlab.com/{u}", lambda u: _api(f"https://gitlab.com/api/v4/users?username={u}", lambda d: len(d) > 0)),
    ("Codeberg", "https://codeberg.org/{u}", lambda u: _api(f"https://codeberg.org/api/v1/users/{u}", lambda d: d.get("login"))),
    ("Reddit", "https://www.reddit.com/user/{u}", lambda u: _api(f"https://www.reddit.com/user/{u}/about.json", lambda d: d.get("data", {}).get("name"))),
    ("Hacker News", "https://news.ycombinator.com/user?id={u}", lambda u: _api(f"https://hacker-news.firebaseio.com/v0/user/{u}.json", lambda d: d)),
    ("Keybase", "https://keybase.io/{u}", lambda u: _api(f"https://keybase.io/_/api/1.0/user/lookup.json?usernames={u}", lambda d: any(d.get("them") or []))),
    ("Docker Hub", "https://hub.docker.com/u/{u}", lambda u: _api(f"https://hub.docker.com/v2/users/{u}/", lambda d: d.get("username"))),
    ("PyPI", "https://pypi.org/user/{u}/", lambda u: _status(f"https://pypi.org/user/{u}/")),
    ("npm", "https://www.npmjs.com/~{u}", lambda u: _status(f"https://registry.npmjs.org/-/user/org.couchdb.user:{u}")),
    ("Dev.to", "https://dev.to/{u}", lambda u: _api(f"https://dev.to/api/users/by_username?url={u}", lambda d: d.get("username"))),
    ("Hugging Face", "https://huggingface.co/{u}", lambda u: _status(f"https://huggingface.co/api/users/{u}/overview")),
    ("Mastodon (mastodon.social)", "https://mastodon.social/@{u}", lambda u: _api(f"https://mastodon.social/api/v1/accounts/lookup?acct={u}", lambda d: d.get("id"))),
    ("Bluesky", "https://bsky.app/profile/{u}.bsky.social",
     lambda u: _api(f"https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={u}.bsky.social", lambda d: d.get("did"))),
    ("Telegram", "https://t.me/{u}", lambda u: _text(f"https://t.me/{u}", "tgme_page_title", "tgme_page")),
    ("Steam", "https://steamcommunity.com/id/{u}", lambda u: _text(f"https://steamcommunity.com/id/{u}", "profile_header", "could not be found")),
    ("Chess.com", "https://www.chess.com/member/{u}", lambda u: _api(f"https://api.chess.com/pub/player/{u.lower()}", lambda d: d.get("username"))),
    ("Lichess", "https://lichess.org/@/{u}", lambda u: _api(f"https://lichess.org/api/user/{u}", lambda d: d.get("id") and not d.get("disabled"))),
    ("Wikipedia", "https://en.wikipedia.org/wiki/User:{u}",
     lambda u: _api(f"https://en.wikipedia.org/w/api.php?action=query&list=users&ususers={u}&format=json",
                    lambda d: not any("missing" in x or "invalid" in x for x in d.get("query", {}).get("users", [{"missing": 1}])))),
    ("Speedrun.com", "https://www.speedrun.com/users/{u}", lambda u: _api(f"https://www.speedrun.com/api/v1/users?lookup={u}", lambda d: d.get("data"))),
    ("Duolingo", "https://www.duolingo.com/profile/{u}",
     lambda u: _api(f"https://www.duolingo.com/2017-06-30/users?username={u}&fields=username", lambda d: d.get("users"))),
    ("Minecraft", "https://namemc.com/profile/{u}", lambda u: _api(f"https://api.mojang.com/users/profiles/minecraft/{u}", lambda d: d.get("id"))),
    ("Linktree", "https://linktr.ee/{u}", lambda u: _status(f"https://linktr.ee/{u}")),
    ("SoundCloud", "https://soundcloud.com/{u}", lambda u: _status(f"https://soundcloud.com/{u}")),
    ("Vimeo", "https://vimeo.com/{u}", lambda u: _status(f"https://vimeo.com/{u}")),
    ("Flickr", "https://www.flickr.com/people/{u}", lambda u: _status(f"https://www.flickr.com/people/{u}")),
    ("Last.fm", "https://www.last.fm/user/{u}", lambda u: _status(f"https://www.last.fm/user/{u}")),
    ("Letterboxd", "https://letterboxd.com/{u}/", lambda u: _status(f"https://letterboxd.com/{u}/")),
    ("Dribbble", "https://dribbble.com/{u}", lambda u: _status(f"https://dribbble.com/{u}")),
    ("Kaggle", "https://www.kaggle.com/{u}", lambda u: _status(f"https://www.kaggle.com/{u}")),
    ("Medium", "https://medium.com/@{u}", lambda u: _status(f"https://medium.com/@{u}")),
    ("About.me", "https://about.me/{u}", lambda u: _status(f"https://about.me/{u}")),
    ("Disqus", "https://disqus.com/by/{u}/", lambda u: _status(f"https://disqus.com/by/{u}/")),
    ("itch.io", "https://{u}.itch.io", lambda u: _status(f"https://{u.lower()}.itch.io")),
    ("Tumblr", "https://{u}.tumblr.com", lambda u: _status(f"https://{u.lower()}.tumblr.com")),
]
# these block automatic checks, so the page gives a link to look yourself
BY_HAND = [("Instagram", "https://www.instagram.com/{u}/"), ("Facebook", "https://www.facebook.com/{u}"), ("X (Twitter)", "https://x.com/{u}"),
           ("TikTok", "https://www.tiktok.com/@{u}"), ("YouTube", "https://www.youtube.com/@{u}"), ("Threads", "https://www.threads.net/@{u}"),
           ("LinkedIn", "https://www.linkedin.com/in/{u}"), ("Pinterest", "https://www.pinterest.com/{u}/"), ("Snapchat", "https://www.snapchat.com/add/{u}"),
           ("Twitch", "https://www.twitch.tv/{u}"), ("Behance", "https://www.behance.net/{u}"), ("Patreon", "https://www.patreon.com/{u}")]


class Username(BaseModel):
    username: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")


@app.post("/username")
def username(b: Username):
    u = b.username

    def one(site):
        name, page, test = site
        try:
            found = test(u)
        except Exception:  # one odd site must not stop the rest
            found = None
        return {"site": name, "url": page.format(u=u), "found": found}
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(one, SITES))
    return {"sites": rows, "by_hand": [{"site": n, "url": p.format(u=u)} for n, p in BY_HAND]}


# ---------- what the web shows

REGIONS = ("wt-wt", "ee-et", "lv-lv", "lt-lt", "fi-fi", "se-sv", "ru-ru", "de-de", "uk-en", "us-en")


class Query(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    region: str = Field("wt-wt", pattern="^(" + "|".join(REGIONS) + ")$")
    service: str = Field("duckduckgo", pattern="^(duckduckgo|brave|serper)$")
    key: str = Field("", max_length=200, pattern=r"^[A-Za-z0-9_.:-]*$")


@app.post("/mentions")
def mentions(b: Query):
    """Pages that a search finds. DuckDuckGo, free; if it asks for a human check we stop and say so. Brave and Serper
    (Google's results) only with the user's own key."""
    from . import search
    name = {"duckduckgo": "DuckDuckGo", "brave": "Brave Search", "serper": "Serper"}[b.service]
    try:
        rows = search._duck(b.query, 30, False, "", b.region) if b.service == "duckduckgo" else search.CALLS[b.service](b.query, 20, False, b.key)
    except FetchError as e:
        human = b.service == "duckduckgo" and e.status in (202, 429)
        raise HTTPException(503 if human or e.status in (402, 429) else 502, f"{name} " + (
            "asks for a human check now. Try again later." if human else "did not accept the key." if e.status in (401, 403) else
            "says its limit is used up." if e.status in (402, 429) else "did not answer."))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(502, f"{name} did not answer properly.")
    seen, out = set(), []
    for url, title, text in rows:
        if url and url.startswith("http") and url not in seen:
            seen.add(url)
            out.append({"url": url[:500], "title": (title or "")[:200], "text": (text or "")[:300]})
    time.sleep(7 if b.service == "duckduckgo" else 1.1)  # gently: searches come one after another
    return {"results": out}


@app.post("/news")
def news(b: Query):
    """News articles, from Bing News' public feed: no account or key. It searches inside the articles' text."""
    import html
    from urllib.parse import parse_qs, urlencode, urlsplit
    s, raw = _get("https://www.bing.com/news/search?" + urlencode({"format": "rss", "q": b.query}))
    if s != 200:
        raise HTTPException(502, "Bing News did not answer.")
    out = []
    for x in re.findall(r"<item>(.*?)</item>", raw.decode("utf-8", "replace"), re.S):
        def tag(t, x=x):
            m = re.search(f"<{t}>(.*?)</{t}>", x, re.S)
            return re.sub(r"<[^>]+>|\s+", " ", html.unescape(m[1])).strip() if m else ""
        url = tag("link")
        url = parse_qs(urlsplit(url).query).get("url", [url])[0]  # the address inside Bing's own link
        if url.startswith("http") and len(url) <= 500 and url not in [o["url"] for o in out]:
            out.append({"url": url, "title": tag("title")[:200], "text": tag("description")[:300]})
    time.sleep(2)
    return {"results": out}


class Person(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    country: str = Field("US", pattern="^[A-Z]{2}$")


@app.post("/podcasts")
def podcasts(b: Person):
    """Podcast episodes that name you, from Apple's free directory. No account or key."""
    from urllib.parse import urlencode

    from .pages import _name, fold
    s, d = _json("https://itunes.apple.com/search?" + urlencode({"term": b.name, "entity": "podcastEpisode", "country": b.country, "limit": 50}))
    if s != 200 or not isinstance(d, dict):
        raise HTTPException(502, "Apple's podcast directory did not answer.")
    p, out = _name(b.name), []
    for x in d.get("results", []):
        text = str(x.get("description") or "")
        t = f"{x.get('trackName', '')} · {x.get('collectionName', '')}"
        if str(x.get("trackViewUrl", "")).startswith("http") and p and p.search(fold(t + " " + text)):  # it also returns loose matches
            out.append({"url": x["trackViewUrl"][:500], "title": t[:200], "text": re.sub(r"\s+", " ", text)[:300]})
    return {"results": out}


class Page(BaseModel):
    url: str = Field(min_length=8, max_length=500, pattern="^https?://")
    names: list[str] = Field([], max_length=10)
    terms: list[str] = Field([], max_length=60)
    also: list[str] = Field([], max_length=60)


@app.post("/page")
def page(b: Page):
    """Opens one found page and looks for the name in it. The names are only compared here, never sent to the page."""
    from . import pages
    try:
        raw, final = fetch(b.url, kinds=("text/", "xml", "json", "pdf"), seconds=20, max_bytes=pages.BIG)
    except FetchError as e:
        return {"on": "unknown", "gone": e.status in (404, 410), "why": str(e)[:200]}
    try:
        return {**pages.look(raw, final, b.names, b.terms, b.also), "gone": False, "why": ""}
    except Exception as e:  # odd pages must not stop the rest
        return {"on": "unknown", "gone": False, "why": f"The page could not be read ({type(e).__name__})."}


# ---------- Sherlock, Maigret, GHunt, user-scanner, theHarvester and SpiderFoot: free OSINT programs, each in its own folder
# They run here, so they too have internet but no files. Only names and emails that passed the checks above are
# given to them, after "--", so nothing can look like an option.

OSINT = Path(os.environ.get("LOCALAI_OSINT", "/opt/local-ai/osint"))
SAFE_NAME = r"^[A-Za-z0-9_][A-Za-z0-9._-]{1,59}$"


def _home():
    """Where the programs keep their own files: Maigret's site list and GHunt's sign-in."""
    return Path(os.environ.get("STATE_DIRECTORY") or os.environ.get("HOME") or "/tmp")


def _bin(tool):
    p = OSINT / tool / "bin" / tool
    return p if p.is_file() else None


def _ghunt_signed_in():
    return (_home() / ".malfrats/ghunt/creds.m").is_file()


def _run(cmd, out_dir, seconds):
    """(exit code, last lines of output). The program gets a clean environment and an empty folder."""
    import subprocess
    env = {"HOME": str(_home()), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "TERM": "dumb"}
    try:
        r = subprocess.run([str(c) for c in cmd], cwd=out_dir, env=env, capture_output=True, timeout=seconds, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "It took too long and was stopped.")
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")[-2000:]


def _run_all(cmd, cwd, seconds, env):
    """(all it printed, was it stopped). For a program that starts others: when the time is over, they are stopped too and what
    was printed until then is kept."""
    import signal
    import subprocess
    import tempfile
    base = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "TERM": "dumb"}
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env={**base, **env}, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
        late = False
        try:
            p.wait(seconds)
        except subprocess.TimeoutExpired:
            late = True
        if hasattr(os, "killpg"):
            try:
                os.killpg(p.pid, signal.SIGKILL)  # also what it left behind
            except (ProcessLookupError, PermissionError):
                pass
        else:
            p.kill()
        p.wait()
        out.seek(0)
        return out.read(30_000_000).decode("utf-8", "replace"), late


class Nothing(BaseModel):
    pass


@app.post("/tools")
def tools(_: Nothing):
    return {"sherlock": bool(_bin("sherlock")), "maigret": bool(_bin("maigret")), "ghunt": bool(_bin("ghunt")),
            "userscanner": bool(_bin("user-scanner")), "harvester": bool(_bin("theHarvester")), "spiderfoot": _spiderfoot() is not None,
            "ghunt_signed_in": bool(_bin("ghunt")) and _ghunt_signed_in()}


class Tool(BaseModel):
    username: str = Field(min_length=2, max_length=60, pattern=SAFE_NAME)
    all: bool = False


def _need(tool):
    b = _bin(tool)
    if not b:
        raise HTTPException(409, f"{tool.title()} is not installed. Run the installer again.")
    return b


@app.post("/sherlock")
def sherlock(b: Tool):
    import csv
    import tempfile
    exe = _need("sherlock")
    with tempfile.TemporaryDirectory() as d:
        _, log = _run([exe, "--csv", "--print-all", "--no-color", "--timeout", "15", "-fo", "out", "--", b.username], d, 900)
        f = Path(d) / "out" / f"{b.username}.csv"
        if not f.is_file():
            raise HTTPException(502, "Sherlock did not finish." + (" " + log.strip().splitlines()[-1][:200] if log.strip() else ""))
        rows = list(csv.DictReader(f.open(encoding="utf-8", newline="")))
    found = {"Claimed": True, "Available": False}
    sites = [{"site": r.get("name", "")[:100], "url": r.get("url_user", "")[:500], "found": found.get(r.get("exists", ""))} for r in rows]
    return {"checked": len(sites), "sites": [s for s in sites if s["found"] is not False and s["url"].startswith("http")]}


def _short(v):
    return str(v)[:200]


@app.post("/maigret")
def maigret(b: Tool):
    """Never with --cloudflare-bypass or disabled sites: no getting around bot checks."""
    import tempfile
    exe = _need("maigret")
    scope = ["-a"] if b.all else ["--top-sites", "500"]
    with tempfile.TemporaryDirectory() as d:
        _, log = _run([exe, "-J", "simple", "-fo", "out", "--no-color", "--no-progressbar", "--no-recursion", "--timeout", "15",
                       *scope, "--", b.username], d, 1800)
        f = Path(d) / "out" / f"report_{b.username}_simple.json"
        if not f.is_file():
            raise HTTPException(502, "Maigret did not finish." + (" " + log.strip().splitlines()[-1][:200] if log.strip() else ""))
        data = json.loads(f.read_text(encoding="utf-8"))
    sites = []
    for name, r in data.items() if isinstance(data, dict) else []:
        st = (r.get("status") or {}) if isinstance(r, dict) else {}
        if not isinstance(st, dict) or st.get("status") != "Claimed":
            continue
        ids = st.get("ids") or {}
        info = {k: _short(v) for k, v in list(ids.items())[:12] if not k.startswith("_") and v not in (None, "")} if isinstance(ids, dict) else {}
        tags = [t[:30] for t in st.get("tags") or [] if isinstance(t, str)][:10] if isinstance(st.get("tags"), list) else []  # what type of site it is
        sites.append({"site": _short(name)[:100], "url": str(st.get("url") or r.get("url_user") or "")[:500], "found": True, "info": info, **({"tags": tags} if tags else {})})
    return {"sites": [s for s in sites if s["url"].startswith("http")]}


# ---------- newsletters

class Leave(BaseModel):
    url: str = Field(min_length=12, max_length=4000, pattern=r"^https://")


@app.post("/unsubscribe")
def unsubscribe(b: Leave):
    """The one-click request of RFC 8058, as mail programs send it: a fixed text, no cookies, no redirects. why: "" if the sender took it."""
    try:
        fetch(b.url, headers={"Content-Type": "application/x-www-form-urlencoded"}, body=b"List-Unsubscribe=One-Click", kinds=("",), seconds=30)
    except FetchError as e:
        if e.status not in (201, 202, 204):
            return {"why": str(e)[:200]}
    return {"why": ""}


class GEmail(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[A-Za-z0-9._%+][A-Za-z0-9._%+-]*@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _pick(d, *path):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return d


@app.post("/ghunt")
def ghunt(b: GEmail):
    """What a Google account behind this email shows to others: name, picture, Maps reviews, public calendar."""
    import tempfile
    exe = _need("ghunt")
    if not _ghunt_signed_in():
        raise HTTPException(409, "GHunt is not signed in to Google yet. See the README, “GHunt sign-in”.")
    with tempfile.TemporaryDirectory() as d:
        _, log = _run([exe, "email", "--json", "out.json", "--", b.email.lower()], d, 300)
        f = Path(d) / "out.json"
        if not f.is_file():
            if "wasn't found" in log or "does not match a public Google Account" in log:
                return {"found": False}
            if "session" in log.lower() or "credentials" in log.lower():
                raise HTTPException(409, "GHunt's Google sign-in has run out. Sign in again (see the README).")
            raise HTTPException(502, "GHunt did not finish.")
        data = json.loads(f.read_text(encoding="utf-8"))
    p = _pick(data, "PROFILE_CONTAINER") or {}
    prof = p.get("profile") or {}
    maps = p.get("maps") or {}
    photo = _pick(prof, "profilePhotos", "PROFILE") or {}
    return {"found": True,
            "id": _short(prof.get("personId", "")),
            "name": _short(_pick(prof, "names", "PROFILE", "fullname") or ""),
            "own_photo": photo.get("isDefault") is False,
            "photo": _short(photo.get("url", "")) if photo.get("isDefault") is False else "",
            "last_edit": _short(_pick(prof, "sourceIds", "PROFILE", "lastUpdated") or ""),
            "services": [_short(x) for x in (_pick(prof, "inAppReachability", "PROFILE", "apps") or [])][:30],
            "maps_reviews": len(maps.get("reviews") or []), "maps_photos": len(maps.get("photos") or []),
            "calendar": bool(p.get("calendar")), "games": bool(p.get("play_games")),
            "maps": f"https://www.google.com/maps/contrib/{quote(str(prof.get('personId', '')))}" if prof.get("personId") else ""}


@app.post("/user-scanner")
def user_scanner(b: GEmail):
    """At which of about 150 sites an email has an account. See emailscan.py for what is left out."""
    import tempfile
    exe = _need("user-scanner")
    with tempfile.TemporaryDirectory() as d:
        _, log = _run([exe.with_name("python"), "-I", Path(__file__).with_name("emailscan.py"), b.email.lower(), Path(d) / "out.json"], d, 600)
        f = Path(d) / "out.json"
        if not f.is_file():
            raise HTTPException(502, "user-scanner did not finish." + (" " + log.strip().splitlines()[-1][:200] if log.strip() else ""))
        got = json.loads(f.read_text(encoding="utf-8"))
    sites = [{"site": x["site"][:100], "url": x["url"][:500], "found": True} for x in got["sites"] if x["status"] == "Registered" and x["url"].startswith("http")]
    return {"checked": sum(1 for x in got["sites"] if x["status"] in ("Registered", "Not Registered")), "unsure": sum(1 for x in got["sites"] if x["status"] not in ("Registered", "Not Registered")),
            "left_out": got["left_out"], "sites": sites}


# ---------- infected computers: was the password of this email copied from a computer by a virus?

@app.post("/stealers")
def stealers(b: GEmail):
    """Hudson Rock keeps a list of computers that password-stealing viruses have emptied. Only the email is sent. Their answer also
    has parts of passwords and logins and the computer's address; those stop here."""
    s, d = _json(f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-email?email={quote(b.email.lower(), safe='')}")
    if s == 404:
        d = {"stealers": []}
    elif s == 429:
        raise HTTPException(409, "Hudson Rock allows no more questions now. Try again later.")
    if not isinstance(d, dict) or not isinstance(d.get("stealers"), list):
        raise HTTPException(502, "Hudson Rock did not answer. Try again later.")

    def n(x, k):
        return x[k] if isinstance(x.get(k), int) else 0
    return {"computers": [{"date": _short(x.get("date_compromised") or "")[:10], "virus": _short(x.get("stealer_family") or "")[:60],
                           "computer": _short(x.get("computer_name") or "")[:80], "system": _short(x.get("operating_system") or "")[:80],
                           "sites": n(x, "total_user_services"), "work": n(x, "total_corporate_services")}
                          for x in d["stealers"][:20] if isinstance(x, dict)]}


# ---------- old copies of a page in the Internet Archive

class OldPage(BaseModel):
    url: str = Field(min_length=8, max_length=500, pattern=r"^https?://\S+$")


@app.post("/archive")
def archive(b: OldPage):
    """{found, first, last, link}: the oldest and the newest copy. found is None when the Archive did not say."""
    def ask(when):
        s, d = _json(f"https://archive.org/wayback/available?url={quote(b.url, safe='')}&timestamp={when}")
        if s != 200 or not isinstance(d, dict) or not isinstance(d.get("archived_snapshots"), dict) or d.get("error"):
            return None  # its own time limit also looks like an empty answer
        x = d["archived_snapshots"].get("closest") or {}
        return x if x.get("available") and re.fullmatch(r"\d{14}", str(x.get("timestamp"))) and str(x.get("url", "")).startswith(("http://web.archive.org/", "https://web.archive.org/")) else {}
    new = ask(time.strftime("%Y%m%d"))
    if new is None:
        time.sleep(2)
        new = ask(time.strftime("%Y%m%d"))
    if new is None:
        return {"found": None}
    if not new:
        return {"found": False}
    old = ask("19960101") or new
    day = lambda x: f"{x['timestamp'][:4]}-{x['timestamp'][4:6]}-{x['timestamp'][6:8]}"  # noqa: E731
    return {"found": True, "first": day(old), "last": day(new), "link": new["url"].replace("http://", "https://", 1)[:700]}


# ---------- your own company's domain, from public lists only: nothing here opens or tests the company's website

class Domain(BaseModel):
    domain: str = Field(min_length=4, max_length=100, pattern=r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")


HARVEST = "crtsh,certspotter,commoncrawl,urlscan,waybackarchive"  # public lists that need no key and allow programs
FEET = "sfp_dnsresolve,sfp_dnsraw,sfp_urlscan,sfp_threatminer,sfp_github,sfp_searchcode,sfp_pgp,sfp_whois,sfp_email,sfp_similar"


def _under(host, domain):
    return host == domain or host.endswith("." + domain)


@app.post("/harvester")
def harvester(b: Domain):
    import tempfile
    exe = _need("theHarvester")
    with tempfile.TemporaryDirectory() as d:
        _, log = _run([exe, "-d", b.domain, "-b", HARVEST, "-q", "-f", Path(d) / "out.json"], d, 900)
        f = Path(d) / "out.json"
        if not f.is_file():
            raise HTTPException(502, "theHarvester did not finish." + (" " + log.strip().splitlines()[-1][:200] if log.strip() else ""))
        got = json.loads(f.read_text(encoding="utf-8"))
    hosts = {str(h).split(":")[0].lower().strip().removeprefix("*.").rstrip(".") for h in got.get("hosts") or []}
    return {"hosts": sorted(h for h in hosts if _under(h, b.domain))[:1000], "emails": sorted({str(e).lower()[:200] for e in got.get("emails") or [] if "@" in str(e)})[:300],
            "links": sorted({str(u)[:500] for u in got.get("interesting_urls") or [] if str(u).startswith("http")})[:300]}


def _spiderfoot():
    p, sf = OSINT / "spiderfoot/venv/bin/python", OSINT / "spiderfoot/app/sf.py"
    return (p, sf) if p.is_file() and sf.is_file() else None


def _objects(text):
    """Every {...} in SpiderFoot's output, also when it was stopped in the middle."""
    read, i, out = json.JSONDecoder(), 0, []
    while (i := text.find("{", i)) >= 0:
        try:
            x, i = read.raw_decode(text, i)
            out.append(x)
        except ValueError:
            i += 1
    return out


@app.post("/spiderfoot")
def spiderfoot(b: Domain):
    import tempfile
    exe = _spiderfoot()
    if not exe:
        raise HTTPException(409, "SpiderFoot is not installed. Run the installer again.")
    with tempfile.TemporaryDirectory() as d:
        env = {"HOME": d, "SPIDERFOOT_DATA": d, "SPIDERFOOT_CACHE": d + "/cache", "SPIDERFOOT_LOGS": d + "/logs"}
        text, late = _run_all([*exe, "-s", b.domain, "-m", FEET, "-o", "json", "-q"], exe[1].parent, 1200, env)
    got = {}
    for x in _objects(text):
        v = str(x.get("data") or "").strip()
        if v and v not in got.setdefault(str(x.get("type")), []):
            got[x["type"]].append(v)
    if not got:
        raise HTTPException(502, "SpiderFoot " + ("took too long and was stopped." if late else "did not finish."))
    names = [h.lower() for k in ("Internet Name", "Internet Name - Unresolved") for h in got.get(k, [])]
    repos = [m.group(0) for v in got.get("Public Code Repository", []) if (m := re.search(r"https?://[^\s<>\"]+", v))]
    return {"hosts": sorted({h for h in names if _under(h, b.domain)})[:1000],
            "emails": sorted({e.lower()[:200] for k in ("Email Address", "Email Address - Generic") for e in got.get(k, []) if "@" in e})[:300],
            "similar": sorted({x.lower()[:200] for x in got.get("Similar Domain", [])})[:200], "code": sorted({r[:300] for r in repos})[:100], "late": late}


# ---------- prices for My Space's Markets tab: only symbols come here, never amounts

class Symbols(BaseModel):
    symbols: list[str] = Field(max_length=80)


def _symbols(got):
    out = list(dict.fromkeys(got))
    if not all(tickers.SYMBOL.fullmatch(s) for s in out):
        raise HTTPException(400, "Bad symbol")
    return out


@app.post("/prices")
def prices(b: Symbols):
    syms = _symbols(b.symbols)
    with ThreadPoolExecutor(5) as ex:
        return dict(zip(syms, ex.map(tickers.price, syms)))


class Past(Symbols):
    span: str = Field("1y", pattern="^(1mo|6mo|1y|5y)$")


@app.post("/history")
def history(b: Past):
    syms = _symbols(b.symbols)
    with ThreadPoolExecutor(5) as ex:
        return dict(zip(syms, ex.map(lambda s: tickers.history(s, b.span), syms)))


class Find(BaseModel):
    q: str = Field(min_length=1, max_length=60)


@app.post("/find")
def find(b: Find):
    try:
        return tickers.find(b.q)
    except FetchError:
        raise HTTPException(502, "Yahoo Finance did not answer. Try again later.")


# ---------- crypto wallets for Markets: one public address at a time, never names or amounts

class Wallet(BaseModel):
    address: str = Field(min_length=20, max_length=100)
    chain: str = Field("", max_length=10)


@app.post("/wallet")
def wallet(b: Wallet):
    try:
        return wallets.holdings(b.address, b.chain)
    except ValueError as e:
        raise HTTPException(400, str(e))


class Coins(BaseModel):
    coins: list[str] = Field(max_length=200)


@app.post("/coins")
def coins(b: Coins):
    return wallets.coin_prices([c[:120] for c in b.coins])


# ---------- maps for My Maps: public map files only. My Space never sends places or routes here.

MAP_FILES = re.compile(r"https://build\.protomaps\.com/\d{8}\.pmtiles|https://download\.geofabrik\.de/[a-z0-9/-]+-latest\.osm\.pbf")


@app.post("/map/latest")
def map_latest():
    """The newest whole-world map from Protomaps."""
    s, got = _json("https://build-metadata.protomaps.dev/builds.json")
    keys = sorted(x["key"] for x in got or [] if isinstance(x, dict) and re.fullmatch(r"\d{8}\.pmtiles", str(x.get("key", ""))))
    if s != 200 or not keys:
        raise HTTPException(502, "Protomaps did not answer. Try again later.")
    return {"url": "https://build.protomaps.com/" + keys[-1]}


class Piece(BaseModel):
    url: str = Field(max_length=200)
    start: int = Field(ge=0)
    length: int = Field(gt=0, le=32_000_000)


class Sheet(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@app.post("/datasheet")
def datasheet(b: Sheet):
    """A part's datasheet for Engineering, which has no internet itself. PDFs only, at most 40 MB."""
    try:
        data, _ = fetch(b.url, max_bytes=40_000_000, kinds=("application/pdf", "application/octet-stream", "binary/octet-stream"),
                        seconds=90)
    except FetchError as e:
        raise HTTPException(502, f"The datasheet could not be downloaded: {e}")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "That address gives a web page, not a PDF. Open it in your browser and add the PDF yourself.")
    return Response(data, media_type="application/pdf")


class Lcsc(BaseModel):
    lcsc: str = Field(pattern=r"^C[0-9]{1,10}$")


@app.post("/easyeda")
def easyeda(b: Lcsc):
    """A part's symbol and footprint data from EasyEDA's library, by its LCSC number only (never an address), for
    Engineering, which turns it into KiCad files itself."""
    try:
        data, _ = fetch(f"https://easyeda.com/api/products/{b.lcsc}/components", kinds=("json", "text/"), seconds=40,
                        max_bytes=8_000_000, headers={"Accept": "application/json", "Referer": "https://easyeda.com/"})
        d = json.loads(data)
    except FetchError as e:
        raise HTTPException(502, f"EasyEDA could not be reached: {e}")
    except ValueError:
        raise HTTPException(502, "EasyEDA gave an answer that could not be read.")
    if not isinstance(d, dict) or not isinstance(d.get("result"), dict) or d.get("success") is False:
        raise HTTPException(404, f"EasyEDA has no symbol and footprint for {b.lcsc}.")
    return d["result"]


@app.post("/map/part")
def map_part(b: Piece):
    if not MAP_FILES.fullmatch(b.url):
        raise HTTPException(400, "Only map files from Protomaps and Geofabrik")
    try:
        data, total = part(b.url, b.start, b.length)
    except FetchError as e:
        raise HTTPException(416 if e.status == 416 else 502, str(e))
    return Response(data, media_type="application/octet-stream", headers={"x-total": str(total)})


# ---------- smart home: known flaws of a device, by its maker and model

NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KEV = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
_nvd = {"lock": threading.Lock(), "last": 0.0}
_kev = {"lock": threading.Lock(), "time": 0.0, "rows": []}
NVD_GAP = 6.2  # seconds between questions: the NVD allows 5 in 30 seconds


def _big(url):
    try:
        return json.loads(fetch(url, headers={"Accept": "application/json"}, kinds=("json",), seconds=75, max_bytes=20_000_000)[0])
    except (FetchError, ValueError):
        return None


def _ask_nvd(words, start=0):
    with _nvd["lock"]:
        time.sleep(max(0, _nvd["last"] + NVD_GAP - time.monotonic()))
        d = _big(f"{NVD}?keywordSearch={quote(words)}&resultsPerPage=200&startIndex={start}&noRejected")
        _nvd["last"] = time.monotonic()
    if not isinstance(d, dict):
        raise HTTPException(502, "The list of known flaws (NVD) did not answer. Try again later.")
    return d


def attacked():
    """CISA's list of flaws that are used in real attacks. The whole list is downloaded, so CISA does not learn what you own."""
    with _kev["lock"]:
        if time.time() - _kev["time"] > 6 * 3600:
            d = _big(KEV)
            if isinstance(d, dict) and d.get("vulnerabilities"):
                _kev.update(time=time.time(), rows=d["vulnerabilities"])
        return _kev["rows"]


def _words(t):
    return re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*", t.lower())


def _has(text, words):
    return all(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", text) for w in words)


def _flaw(c, words):
    text = next((x["value"] for x in c.get("descriptions", []) if x.get("lang") == "en"), "")
    if not _has(text.lower(), words):  # the NVD also finds parts of words: C7 in C70
        return None
    best = {}
    for k in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        if (c.get("metrics") or {}).get(k):
            best = c["metrics"][k][0].get("cvssData") or {}
            break
    fixed = []
    for m in (m for a in c.get("configurations", []) for n in a.get("nodes", []) for m in n.get("cpeMatch", [])):
        part = m.get("criteria", "").split(":")
        if len(part) > 4 and all(w in re.sub(r"[^a-z0-9]", "", part[4]) for w in (re.sub(r"[^a-z0-9]", "", w) for w in words)):
            t = f"fixed in {m['versionEndExcluding']}" if m.get("versionEndExcluding") else f"up to {m['versionEndIncluding']}" if m.get("versionEndIncluding") else ""
            if t and t not in fixed:
                fixed.append(t[:80])
    return {"id": c["id"], "text": " ".join(text.split())[:600], "score": best.get("baseScore"), "published": c.get("published", "")[:10],
            "attacked": c.get("cisaExploitAdd", ""), "fixed": fixed[:3], "url": f"https://nvd.nist.gov/vuln/detail/{c['id']}"}


class Device(BaseModel):
    maker: str = Field("", max_length=80)
    model: str = Field(min_length=2, max_length=80)


@app.post("/flaws")
def flaws(b: Device):
    """Flaws the NVD lists for a device, newest first, and which are used in attacks. Only the maker and model are sent."""
    maker, model = _words(b.maker), _words(b.model)
    if not model:
        raise HTTPException(400, "Write the model.")
    model = [w for w in model if w not in maker] or model
    words = " ".join([*maker, *model])
    d, broad = _ask_nvd(words), False
    if not d.get("totalResults") and maker and any(ch.isdigit() for ch in b.model) and len("".join(model)) > 3:
        words, broad = " ".join(model), True  # the maker may be written another way there
        d = _ask_nvd(words)
    total = int(d.get("totalResults") or 0)
    if total > 200:  # the oldest come first
        d = _ask_nvd(words, total - 200)
    rows = [f for v in d.get("vulnerabilities", []) if (f := _flaw(v.get("cve") or {}, model))]
    name, others = "".join(maker), []
    for x in attacked() if len(name) > 2 else []:
        who = "".join(_words(str(x.get("vendorProject", ""))))
        if who and (who == name or name.startswith(who) and len(who) > 3):
            others.append({"id": x.get("cveID", ""), "product": str(x.get("product", ""))[:100], "added": x.get("dateAdded", "")})
    others.sort(key=lambda x: x["added"], reverse=True)
    rows.sort(key=lambda f: f["published"], reverse=True)
    return {"items": rows[:80], "total": len(rows), "more": total > 200, "broad": broad and bool(rows), "maker": others[:15], "attack_list": bool(_kev["rows"])}


@app.post("/outside")
def outside(_: Nothing):
    """How the home looks from the internet. Shodan keeps a list of open ports per address; it is asked about yours, not made to look."""
    s, d = _json("https://api.ipify.org?format=json")
    ip = str((d or {}).get("ip", ""))
    if s != 200 or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        raise HTTPException(502, "Your internet address could not be found out. Try again later.")
    s, d = _json(f"https://internetdb.shodan.io/{ip}")
    if s == 404:
        return {"ip": ip, "known": False, "ports": [], "flaws": [], "names": []}
    if s != 200 or not isinstance(d, dict):
        raise HTTPException(502, "Shodan did not answer. Try again later.")
    return {"ip": ip, "known": True, "ports": [p for p in d.get("ports", []) if isinstance(p, int)][:50],
            "flaws": [str(x)[:30] for x in d.get("vulns", [])][:50], "names": [str(x)[:100] for x in d.get("hostnames", [])][:10]}


# ---------- where your Wi-Fi is on the public map

class Wifi(BaseModel):
    bssid: str = Field(pattern=r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
    key: str = Field(min_length=8, max_length=300, pattern=r"^[A-Za-z0-9+/=]+$")  # WiGLE's "Encoded for use": name and token together


@app.post("/wigle")
def wigle(b: Wifi):
    """When and where WiGLE's volunteers last recorded a Wi-Fi. Only its hardware address is sent, with your own WiGLE key."""
    s, d = _json(f"https://api.wigle.net/api/v2/network/search?netid={quote(b.bssid.upper())}", {"Authorization": "Basic " + b.key})
    if s == 401:
        raise HTTPException(409, "WiGLE did not accept the key. Copy “Encoded for use” again from wigle.net/account.")
    if s == 429 or (isinstance(d, dict) and "too many" in str(d.get("message", "")).lower()):
        raise HTTPException(409, "WiGLE allows no more searches today. New accounts get only a few a day; try again tomorrow.")
    if s == 404:
        d = {"success": True, "results": []}
    if not isinstance(d, dict) or not d.get("success"):
        raise HTTPException(502, "WiGLE did not answer. Try again later.")
    x = next((r for r in d.get("results") or [] if isinstance(r, dict) and str(r.get("netid", "")).lower() == b.bssid), None)
    if not x:
        return {"found": False}
    t = lambda k, n=100: str(x.get(k) or "")[:n]  # noqa: E731
    return {"found": True, "name": t("ssid"), "first": t("firsttime", 10), "last": t("lasttime", 10), "lat": x.get("trilat"), "lon": x.get("trilong"),
            "place": ", ".join(p for p in (" ".join(p for p in (t("road"), t("housenumber")) if p), t("city"), t("country")) if p)}
