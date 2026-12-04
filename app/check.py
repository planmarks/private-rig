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
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .netguard import FetchError, fetch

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

class Query(BaseModel):
    query: str = Field(min_length=2, max_length=200)


@app.post("/mentions")
def mentions(b: Query):
    """Pages that a search finds. DuckDuckGo, free; if it asks for a human check we stop and say so."""
    from .search import _duck
    try:
        rows = _duck(b.query, 30, False, "")
    except FetchError as e:
        raise HTTPException(503 if e.status == 429 else 502, "DuckDuckGo " + ("asks for a human check now. Try again later." if e.status == 429 else "did not answer."))
    seen, out = set(), []
    for url, title, text in rows:
        if url and url.startswith("http") and url not in seen:
            seen.add(url)
            out.append({"url": url[:500], "title": (title or "")[:200], "text": (text or "")[:300]})
    time.sleep(1.5)  # gently: searches come one after another
    return {"results": out}
