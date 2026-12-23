"""What strangers can find out about your own companies' domains, from public lists (theHarvester and SpiderFoot).

Only domains that you entered as your own in Settings or in Incognito's details can be checked. The company's website itself is not
opened or tested."""
import json
import re
import threading
import time
from urllib.parse import urlsplit

from . import business as biz
from . import files
from . import incognito as inc

_run = {"running": False, "step": "", "error": "", "domain": "", "time": 0.0}
_lock = threading.Lock()
DOMAIN = re.compile(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
# parts of an address that say it was not meant for everyone, or was left behind
WORDS = re.compile(r"(^|[.-])(test|testing|dev|devel|staging|stage|uat|qa|beta|demo|old|legacy|backup|bak|admin|administrator|cpanel|phpmyadmin|pma|db|mysql|sql|jenkins|"
                   r"git|gitlab|jira|vpn|remote|rdp|intranet|internal|private|temp|tmp|api-dev|preprod|sandbox)\d*(?=[.-])")


def _file():
    return files.ROOT / "me" / ".incognito-company.json"


def load():
    d = biz._load(_file(), {})
    d.setdefault("domains", {})
    d.setdefault("fine", {})  # {domain: what you said is meant to be there}
    return d


def _save(d):
    _file().parent.mkdir(parents=True, exist_ok=True)
    biz._write(_file(), json.dumps(d, ensure_ascii=False))


def _host(v):
    v = str(v or "").strip().lower()
    try:
        h = v.rsplit("@", 1)[-1] if "@" in v and "//" not in v else urlsplit(v if "//" in v else "//" + v).hostname or ""
        h = h.removeprefix("www.").encode("idna").decode() if h else ""
    except (ValueError, UnicodeError):
        return ""
    return h if DOMAIN.fullmatch(h) else ""


def domains():
    """{domain: whose it is}: from your companies in Settings and the domains in your details. Never a mail provider or a social site."""
    from .mailbox import PEOPLE
    shared = PEOPLE | {"facebook.com", "instagram.com", "linkedin.com", "tiktok.com", "youtube.com", "x.com", "twitter.com", "github.com", "etsy.com", "wixsite.com", "wordpress.com",
                       "blogspot.com", "shopify.com", "myshopify.com", "google.com", "voog.com", "linktr.ee", "netlify.app", "github.io", "vercel.app", "pages.dev"}
    out = {}
    for c in biz.companies()["companies"] if biz._top().is_dir() else []:
        for v in (c.get("website"), c.get("email")):
            h = _host(v)
            if h:
                out.setdefault(h, c["name"])
    with inc.person(""):
        for v in (inc.load().get("details") or {}).get("domains") or []:
            if h := _host(v):
                out.setdefault(h, "")
    return {h: n for h, n in out.items() if not any(h == s or h.endswith("." + s) for s in shared)}


def _step(t):
    with _lock:
        _run["step"] = t


def _check(domain, have):
    was = load()["domains"].get(domain) or {}
    got, by, errors = {"hosts": [], "emails": [], "links": [], "similar": [], "code": []}, [], []
    for tool, name, path, seconds, about in (("harvester", "theHarvester", "/harvester", 960, "a few minutes"), ("spiderfoot", "SpiderFoot", "/spiderfoot", 1260, "up to 20 minutes")):
        if not have.get(tool):
            continue
        _step(f"Looking up {domain} with {name} ({about})")
        try:
            r = inc.call(path, {"domain": domain}, seconds)
        except files.Bad as e:
            errors.append(f"{name}: {e}")
            continue
        by.append(name)
        for k in got:
            got[k] = sorted({*got[k], *r.get(k, [])})
        if r.get("late"):
            errors.append(f"{name} was stopped after 20 minutes. What it found until then is here.")
    if not by:
        raise files.Bad(" ".join(errors) or "Neither theHarvester nor SpiderFoot is installed. Run the installer again.")
    got["emails"] = [e for e in got["emails"] if e.rsplit("@", 1)[-1] == domain or e.endswith("." + domain)]
    got["similar"] = [x for x in got["similar"] if x not in domains()]
    with files._lock:
        d = load()
        before = {x for k in got for x in was.get(k, [])}
        if set(was.get("by", [])) - set(by):  # one program did not answer this time: keep what it knew
            got = {k: sorted({*v, *was.get(k, [])}) for k, v in got.items()}
        d["domains"][domain] = {"time": time.time(), "by": by, "errors": errors, "new": sorted({x for v in got.values() for x in v} - before) if was else [], **got}
        _save(d)


def _go(todo):
    problems = []
    try:
        have = inc.installed()
        if have is None:
            raise files.Bad("The online check helper is not running. Run the installer again, or restart the computer.")
        for x in todo:
            with _lock:
                _run["domain"] = x
            try:
                _check(x, have)
            except files.Bad as e:
                problems.append(f"{x}: {e}")
    except (files.Bad, inc.Off) as e:
        problems.append(str(e))
    except Exception as e:  # the page must always learn that it ended
        print("company:", type(e).__name__)
        problems.append("Something went wrong. Try again.")
    with _lock:
        _run.update(running=False, step="", domain="", error=" ".join(dict.fromkeys(problems)), time=time.time())


def start(todo):
    todo = list(dict.fromkeys(todo))
    if not todo or not set(todo) <= set(domains()):
        raise files.Bad("Only your own domains can be checked. Add yours to the company in Settings first.")
    with _lock:
        if _run["running"]:
            raise files.Bad("A check is already running.")
        _run.update(running=True, step="Starting", error="", domain=todo[0])
    threading.Thread(target=_go, args=(todo,), daemon=True).start()


def progress():
    with _lock:
        return dict(_run)


def fine(domain, items, yes=True):
    """You know about these: they are meant to be public."""
    with files._lock:
        d = load()
        if domain not in d["domains"]:
            raise files.Bad("That domain is not in the list any more.")
        now = {*d["fine"].get(domain, []), *items} if yes else set(d["fine"].get(domain, [])) - set(items)
        r = d["domains"][domain]
        d["fine"][domain] = sorted(now & {x for k in ("hosts", "emails", "similar", "code", "links") for x in r.get(k, [])})
        _save(d)


def odd(domain, r, ok):
    """Addresses whose name says that they are for testing, for staff or left behind."""
    return [h for h in r["hosts"] if h not in ok and h != domain and WORDS.search(h.removesuffix(domain))]


def state():
    d, mine = load(), domains()
    rows = []
    for x, name in mine.items():
        r, ok = d["domains"].get(x), d["fine"].get(x, [])
        rows.append({"domain": x, "company": name, "fine": ok, "odd": odd(x, r, ok) if r else [], "result": r})
    have = inc.installed() or {}
    return {"domains": rows, "tools": {"theHarvester": bool(have.get("harvester")), "SpiderFoot": bool(have.get("spiderfoot"))}, "progress": progress()}


def tasks():
    """For the report: {key, level, title, why, steps, url}."""
    out, d, mine = [], load(), domains()
    for x, r in d["domains"].items():
        if x not in mine:
            continue
        ok = set(d["fine"].get(x, []))
        some = lambda v: ", ".join(v[:6]) + (f" and {len(v) - 6} more" if len(v) > 6 else "")  # noqa: E731
        if o := odd(x, r, ok):
            out.append({"key": f"company/{x}/hosts", "level": 2, "title": f"{x}: {len(o)} {'address looks' if len(o) == 1 else 'addresses look'} forgotten or not meant for everyone", "why": some(o) + ".",
                        "steps": ["Open each one, or ask who looks after your website.", "Take down what is not used, and put a sign-in in front of what is.", "Press “It is fine” for those that should be public."], "url": ""})
        if e := [y for y in r["emails"] if y not in ok]:
            out.append({"key": f"company/{x}/emails", "level": 3, "title": f"{x}: {len(e)} work {'email is' if len(e) == 1 else 'emails are'} public", "why": some(e) + ".",
                        "steps": ["Expect false invoices and phishing at these addresses. Warn the people who use them.", "Turn on two-step sign-in for the mailboxes.", "On the website, show a shared address such as info@ and not personal ones."], "url": ""})
        if s := [y for y in r["similar"] if y not in ok]:
            out.append({"key": f"company/{x}/similar", "level": 3, "title": f"{x}: {len(s)} registered {'domain looks' if len(s) == 1 else 'domains look'} almost the same", "why": some(s) + ". Most belong to someone honest, but such names are also used for false invoices.",
                        "steps": ["Look who is behind them, but do not sign in or type anything there.", "If one copies your company, tell its registrar and CERT-EE (cert@cert.ee)."], "url": ""})
    return out
