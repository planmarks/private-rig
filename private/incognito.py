"""Incognito: is your personal data out there? Leaks, accounts, data brokers and pages that mention you.

My Space has no internet, so the online part is done by a separate helper (app/check.py) that has no files. This
module decides what to ask it, one item at a time, and keeps the answers in a hidden file in your private folder.
"""
import hashlib
import json
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from . import business as biz
from . import files, vault

CHECK = os.environ.get("LOCALAI_CHECK", "http://127.0.0.1:8082")
PARTS = {"passwords": "Passwords in leaks", "breaches": "Emails in leaks", "stealers": "Infected computers", "accounts": "Where your emails show",
         "usernames": "Accounts with your usernames", "google": "Google accounts behind your emails",
         "mentions": "Pages that mention you", "copies": "Old copies of removed pages"}
TOOLS = {"sherlock": True, "maigret": True, "maigret_all": False, "userscanner": True, "hudson": True}  # which extra programs and services to use
# how pages about you are looked for. names: other spellings; words: what tells you from others with your name
PAGES = {"region": "ee-et", "names": [], "words": [], "sites": ["postimees.ee", "delfi.ee", "err.ee", "ohtuleht.ee"], "podcasts": True, "service": "", "profile": True}
WEEK = 7 * 86400
GAP = 1.5  # seconds between questions to a free service
_run = {"running": False, "step": "", "done": 0, "total": 0, "errors": [], "started": 0.0,
        "person": "", "name": "", "parts": [], "live": {}, "events": [], "last": 0}  # events: what the live view shows, only kept in memory
TILE = {"usernames": "accounts", "mentions": "pages"}  # which number on the page a check counts for
_lock = threading.Lock()
_given = []  # search results from your own browser, waiting to be checked: (person, label, rows)
_queue = []  # who is checked next: (person, parts)
_person = ContextVar("incognito_person", default="")  # whose details and results are meant; "" is you


class Off(Exception):
    pass


@contextmanager
def person(pid):
    """Everything inside is about this family member; "" is you."""
    if pid and pid not in [m["id"] for m in family()]:
        raise files.Bad("That family member is not in the list any more.")
    t = _person.set(pid)
    try:
        yield
    finally:
        _person.reset(t)


def _file():
    p = _person.get()
    return files.ROOT / "me" / (f".incognito-{p}.json" if p else ".incognito.json")


def load():
    d = biz._load(_file(), {})
    if _person.get():  # keys, programs and the weekly check are shared; how pages are looked for is each one's own
        with person(""):
            mine = load()["settings"]
        own = (d.get("settings") or {}).get("pages") or {k: mine["pages"][k] for k in ("region", "sites", "service", "podcasts")}
        d["settings"] = {**mine, "pages": own}
    d.setdefault("settings", {"hibp_key": "", "auto": False})
    d["settings"]["tools"] = {**TOOLS, **(d["settings"].get("tools") or {})}
    d["settings"]["pages"] = {**PAGES, **(d["settings"].get("pages") or {})}
    d.setdefault("marks", {})  # page: "me", "not" or "gone" (it was about you and was taken down), as you said
    d.setdefault("removed", {})  # {what is marked "gone": when, and what it was}
    d.setdefault("back", {})  # {what was marked "gone" and found again later: when}
    d.setdefault("added", [])  # pages you added yourself
    d.setdefault("results", {})
    d.setdefault("seen", {})
    d.setdefault("brokers", {})
    d.setdefault("asks", {})  # letters to other websites and companies, see letters.py
    d.setdefault("history", [])
    return d


def _save(d):
    if _person.get():
        d = {**d, "settings": {"pages": d["settings"]["pages"]}}
    _file().parent.mkdir(parents=True, exist_ok=True)
    biz._write(_file(), json.dumps(d, ensure_ascii=False))


def _key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "check-key").is_file():
        return (Path(d) / "check-key").read_text().strip()
    return os.environ.get("LOCALAI_CHECK_KEY", "")


def call(path, body, seconds=180):
    try:
        r = httpx.post(CHECK + path, json=body, headers={"x-check-key": _key()}, timeout=seconds, trust_env=False)
    except httpx.HTTPError:
        raise Off("The online check helper is not running. Run the installer again, or restart the computer.")
    if r.status_code == 403:
        raise Off("The online check helper did not accept My Space. Run the installer again.")
    if r.status_code != 200:
        try:
            raise files.Bad(str(r.json().get("detail", "The check failed."))[:300])
        except ValueError:
            raise files.Bad("The check failed.")
    return r.json()


# ---------- what is checked: your details from Settings

def handle(url):
    """'https://github.com/jane' -> 'jane'. Only for addresses where the last part is the name."""
    try:
        p = [x for x in urlsplit(url if "//" in url else "https://" + url).path.split("/") if x]
    except ValueError:
        return ""
    if not p or p[0] in ("in", "company", "channel", "user", "u", "profile.php", "people", "pages"):
        p = p[1:] if len(p) > 1 and p[0] in ("in", "user", "u") else []
    h = p[0].lstrip("@") if p else ""
    return h if re.fullmatch(r"[A-Za-z0-9._-]{2,60}", h) else ""


def whole(name):
    """A first and a last name. One word alone finds strangers, so it is never searched as a name."""
    return len([w for w in re.split(r"[\s,]+", name) if len(re.sub(r"\W", "", w)) >= 2]) >= 2


def full_name(name, emails, phones):
    """(your name, where it is from). When Settings has only a first name, your own card in Contacts may have the rest:
    the one with your email or phone number."""
    if whole(name):
        return name, "settings"
    from app.pages import fold

    from . import contacts
    try:
        cards = contacts.contacts()
    except files.Bad:
        cards = []

    def digits(p):
        return re.sub(r"\D", "", p)[-7:]  # with or without the country code
    mine = {digits(p) for p in phones}
    for c in cards:
        n = contacts.name(c)
        same = {e.lower() for e in c["personal_emails"] + c["business_emails"]} & set(emails) or {digits(p) for p in c["phones"]} & mine
        if same and whole(n) and (not name or fold(name) in re.split(r"\s+", fold(n))):
            return n, "contacts"
    return name, ""


def about_words(m):
    """What Settings says about you that a page may say too: where you worked, your projects and your schools."""
    out = [x["title"] if x.get("kind") == "project" else x.get("org") or "" for x in m["experience"]] + [x.get("school") or "" for x in m["education"]]
    return list(dict.fromkeys(biz.line(x, 60).replace('"', "") for x in out if len(x.strip()) >= 3))[:10]


def words(t, s):
    return list(dict.fromkeys([*s["words"], *(t.get("about", []) if s.get("profile", True) else [])]))


# ---------- family: other people's details, kept here only for these checks

def _family_file():
    return files.ROOT / "me" / ".incognito-family.json"


def family():
    return [m for m in biz._load(_family_file(), []) if isinstance(m, dict) and re.fullmatch(r"[0-9a-f]{12}", str(m.get("id")))]


def _lines(v, most, size=200):
    return list(dict.fromkeys(x for x in (biz.line(x, size) for x in v or []) if x))[:most]


def save_member(d):
    name = biz.line(d.get("name"), 100)
    if not whole(name):
        raise files.Bad("Write both the first and the last name.")
    emails, phones = _lines(d.get("emails"), 20), _lines(d.get("phones"), 20)
    for e in emails:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
            raise files.Bad(f"{e} does not look like an email address.")
    for p in phones:
        if not re.fullmatch(r"[+(]?[\d\s()./-]{5,30}", p):
            raise files.Bad(f"{p} does not look like a phone number.")
    social = d.get("social") or {}
    out = {"name": name, "emails": emails, "phones": phones, "usernames": _lines(d.get("usernames"), 40, 60), "about": _lines(d.get("about"), 20, 60),
           "social": {k: biz.line(social.get(k), 300) for k in biz.SOCIAL if biz.line(social.get(k), 300)}, "address": biz.line(d.get("address"), 300)}
    with files._lock:
        rows = family()
        old = next((m for m in rows if m["id"] == d.get("id")), None)
        if d.get("id") and not old:
            raise files.Bad("That family member is not in the list any more.")
        if not old and not d.get("agreed"):
            raise files.Bad("Ask them first, then tick that they agree.")
        if not old and len(rows) >= 12:
            raise files.Bad("There is room for 12 family members.")
        out["id"] = old["id"] if old else secrets.token_hex(6)
        rows = [out if m is old else m for m in rows] if old else [*rows, out]
        biz._write(_family_file(), json.dumps(rows, ensure_ascii=False, indent=1))
    return out


def remove_member(pid):
    """The details and everything found about them."""
    with person(pid):  # says so if they are not there
        if not pid:
            raise files.Bad("Choose a family member.")
        with files._lock, _lock:
            if _run["running"] and _run["person"] == pid:
                raise files.Bad("Their check is running. Wait until it ends.")
            _queue[:] = [q for q in _queue if q[0] != pid]
            _given[:] = [g for g in _given if g[0] != pid]
            biz._write(_family_file(), json.dumps([m for m in family() if m["id"] != pid], ensure_ascii=False, indent=1))
            _file().unlink(missing_ok=True)
            from . import mailbox, newsletters
            mailbox._file().unlink(missing_ok=True)
            newsletters._file().unlink(missing_ok=True)


def parts():
    """The checks for this person. The password vault is yours, so passwords are only checked for you."""
    hudson = load()["settings"]["tools"]["hudson"]
    return {k: v for k, v in PARTS.items() if (k != "passwords" or not _person.get()) and (k != "stealers" or hudson)}


def plate_forms(p):
    """123 ABC is written 123ABC and 123-ABC too."""
    return list(dict.fromkeys([p, re.sub(r"[ -]", "", p), re.sub(r"[ -]", "-", p)]))


def _extras(d):
    """The extra details of this person (dossier.py) that the checks use. private: looked for on the pages that were opened,
    by the helper on this computer, and never put in a search."""
    x = d.get("details") or {}
    private = {}
    if x.get("born"):
        y, m, day = x["born"].split("-")
        private.update(dict.fromkeys((f"{day}.{m}.{y}", f"{day}/{m}/{y}", x["born"], f"{int(day)}.{int(m)}.{y}"), "date of birth"))
    if x.get("national_id"):
        private[x["national_id"]] = "national ID number"
    for m in x.get("macs") or []:
        private.update({m: "device address (MAC)", m.replace(":", "-"): "device address (MAC)"})
    return {"domains": x.get("domains") or [], "plates": x.get("plates") or [], "birthplace": x.get("birthplace") or "", "private": private, "names": d["settings"]["pages"]["names"]}


def _member_targets(m):
    emails = [e.lower() for e in m["emails"]]
    users = [u.lstrip("@") for u in m["usernames"]] + [handle(v) for v in m["social"].values()]
    return {"name": m["name"], "name_from": "settings", "emails": emails, "phones": m["phones"],
            "usernames": list(dict.fromkeys(u for u in users if re.fullmatch(r"[A-Za-z0-9._-]{2,60}", u))),
            "social": m["social"], "address": m["address"], "about": [x.replace('"', "") for x in m["about"]]}


def targets():
    d = load()
    t = {**_targets(), **_extras(d)}
    if t["birthplace"] and t["birthplace"] not in t["about"]:
        t["about"] = [*t["about"], t["birthplace"]]
    return t


def _targets():
    if _person.get():
        return _member_targets(next((m for m in family() if m["id"] == _person.get()), None) or
                               {"name": "", "emails": [], "phones": [], "usernames": [], "social": {}, "address": "", "about": []})
    m = biz.me()
    emails = list(dict.fromkeys(e.strip().lower() for e in [m["email"], *m["other_emails"]] if "@" in e))
    phones = list(dict.fromkeys(p.strip() for p in [m["phone"], *m["other_phones"]] if len(re.sub(r"\D", "", p)) >= 5))
    users = [u.strip().lstrip("@") for u in m["usernames"]] + [handle(v) for v in m["social"].values() if v]
    users = list(dict.fromkeys(u for u in users if re.fullmatch(r"[A-Za-z0-9._-]{2,60}", u)))
    name, source = full_name(m["name"].strip(), emails, phones)
    return {"name": name, "name_from": source, "emails": emails, "phones": phones, "usernames": users,
            "social": {k: v for k, v in m["social"].items() if v}, "address": m["address"], "about": about_words(m)}


def names(t, s):
    return list(dict.fromkeys(n for n in [t["name"], *s["names"]] if whole(n)))[:6]


def owned(name):
    """'Kim Tamm' -> 'Kim Tammi', as Estonian texts write whose something is. Only where the ending is regular."""
    return name + "i" if re.search(r"[bcdfghjklmnpqrstvwxz]$", name) and " " in name else ""


def searches(t, s, d=None):
    """[(search, region)] for DuckDuckGo. One search shows about ten pages, so several narrow ones find more than one
    wide one: a news article that names you once comes up only when the search is held to that site."""
    out, who, home = [], names(t, s), s["region"]
    for i, n in enumerate(who):
        out += [(f'"{n}"', home), (f'"{n}"', "wt-wt")]
        if i == 0:
            out += [(f'"{n}" {w if " " not in w else chr(34) + w + chr(34)}', home) for w in words(t, s)[:6]]
        # the sites of pages you said are about you are looked at too
        mine = [(urlsplit(u).hostname or "").removeprefix("www.") for u, m in (d or {}).get("marks", {}).items() if m == "me"]
        out += [(f'"{n}" site:{x}', home) for x in list(dict.fromkeys([*s["sites"], *filter(None, mine)]))[:12 if i == 0 else 4]]
        if home == "ee-et" and owned(n):
            out.append((f'"{owned(n)}"', home))
    out += [(q, "wt-wt") for q in queries(t) if q.strip('"') not in who]
    return list(dict.fromkeys(out))[:60]


def queries(t):
    """The plain searches: each detail in quotes, so the words must come together."""
    out = []
    if whole(t["name"]):
        out.append(f'"{t["name"]}"')
    out += [f'"{e}"' for e in t["emails"]]
    for p in t["phones"]:
        out.append(f'"{p}"')
        digits = re.sub(r"\D", "", p)
        if digits != p:
            out.append(f'"{digits}"')
    out += [f'"{u}"' for u in t["usernames"]]
    out += [f'"{x}" -site:{x}' for x in t.get("domains", [])]  # who else writes about your website
    out += [f'"{w}"' for p in t.get("plates", []) for w in plate_forms(p)[:2]]
    return list(dict.fromkeys(out))[:40]


# ---------- running the checks

def progress(after=0):
    """How far the checks are. after: the last event the page has, so only later ones are sent."""
    with _lock:
        return {**_run, "errors": list(_run["errors"]), "parts": [dict(p) for p in _run["parts"]],
                "live": {k: len(v) for k, v in _run["live"].items()}, "events": [e for e in _run["events"] if e["n"] > after], "waiting": len(_queue)}


def _event(kind, text, **more):  # hold _lock
    _run["last"] += 1
    part = next((p["id"] for p in _run["parts"] if p["state"] == "now"), "")
    _run["events"] = (_run["events"] + [{"n": _run["last"], "time": time.time(), "part": part, "kind": kind, "text": text, **more}])[-1000:]


def _say(text):
    with _lock:
        _event("step", text)


def _found(key, what, title, text="", bad=False, url=""):
    """Something was found: the live view shows it at once. key: what makes it one and the same in the numbers."""
    with _lock:
        part = next((p["id"] for p in _run["parts"] if p["state"] == "now"), "")
        _run["live"].setdefault(TILE.get(part, part), set()).add(key)
        _event("found", str(text or "")[:300], what=what, title=str(title)[:200], bad=bad, url=url if url.startswith("http") else "")


def bring(label, rows):
    """Results of a search you did in your own browser: opened and checked like the others."""
    good = {}
    for r in rows:
        try:
            u = _address(r["url"])
        except files.Bad:
            continue
        good.setdefault(u, {"url": u, "title": biz.line(r.get("title"), 200) or u, "text": biz.line(r.get("text"), 400)})
    if not good:
        raise files.Bad("There are no web addresses in that.")
    with _lock:
        _given.append((_person.get(), biz.line(label, 60) or "Your browser", list(good.values())[:100]))
    try:
        start(["mentions"], browser=True)
    except files.Bad:
        pass  # a check is running: these come right after it
    return len(good)


def start_all(people, chosen):
    """Checks several people, one after another."""
    people = list(dict.fromkeys(people))
    todo = []
    for pid in people:
        with person(pid):
            todo.append((pid, [p for p in chosen if p in parts()] or list(parts())))
    if not todo:
        raise files.Bad("Choose who to check.")
    with _lock:
        if _run["running"]:
            raise files.Bad("Checks are running already.")
        _queue[:] = todo[1:]
    with person(todo[0][0]):
        start(todo[0][1])


def _next():
    """After a check: results from your browser that waited, then the next person."""
    with _lock:
        if _given:
            pid, chosen, browser = _given[0][0], ["mentions"], True
        elif _queue:
            pid, chosen = _queue.pop(0)
            browser = False
        else:
            return
    try:
        with person(pid):
            start(chosen, browser)
    except files.Bad as e:
        print("incognito next:", e)


def start(chosen, browser=False):
    parts_ = [p for p in chosen if p in parts()] or list(parts())
    pid = _person.get()
    name = targets()["name"] if pid else ""
    with _lock:
        if _run["running"]:
            raise files.Bad("Checks are running already.")
        _run.update(running=True, step="Starting", done=0, total=0, errors=[], started=time.time(), live={}, events=[], last=0,
                    person=pid, name=name, parts=[{"id": p, "state": "waiting", "done": 0, "total": 0} for p in parts_])
    threading.Thread(target=_all, args=(parts_, browser, pid), daemon=True).start()


def _step(text, add=0):
    with _lock:
        if text and text != _run["step"]:
            _event("step", text)
        _run["step"] = text or _run["step"]
        _run["done"] += add
        for p in _run["parts"]:
            if p["state"] == "now":
                p["done"] += add


def _more(n):
    with _lock:
        _run["total"] += n
        for p in _run["parts"]:
            if p["state"] == "now":
                p["total"] += n


def _part(p, state, why=""):
    """A check begins, ends or is skipped."""
    d = load() if state == "now" and p in ("usernames", "accounts") else None
    with _lock:
        for x in _run["parts"]:
            if x["id"] == p:
                x["state"] = state
        if state == "now" and TILE.get(p, p) not in _run["live"]:
            live = _run["live"][TILE.get(p, p)] = set()
            other = "accounts" if p == "usernames" else "usernames"
            if d and other not in [x["id"] for x in _run["parts"]]:  # two checks share one number
                live |= {s["url"] for x in (d["results"].get(other) or {}).get("items", []) for s in x.get("sites", x.get("accounts", [])) if s.get("found") is True}
        if why:
            _event("skipped", why, part=p)


def _all(parts, browser=False, pid=""):
    held = _person.set(pid)  # a thread starts without knowing whose check it is
    try:
        t = targets()
        jobs = {"passwords": [None], "breaches": t["emails"], "stealers": t["emails"], "copies": _gone_pages(load()), "accounts": t["emails"], "usernames": t["usernames"],
                "google": t["emails"], "mentions": [] if browser else searches(t, load()["settings"]["pages"], load())}
        with _lock:
            _run["total"] = sum(len(jobs[p]) for p in parts)
            _run["parts"] = [{"id": p, "state": "waiting", "done": 0, "total": len(jobs[p])} for p in parts]
        for p in parts:
            _part(p, "now")
            began = time.time()
            try:
                got = _browser() if browser else globals()["_" + p](jobs[p])
            except Off as e:
                with _lock:
                    _run["errors"].append(str(e))
                    _queue.clear()  # it would be the same for the others
                _part(p, "skipped", str(e))
                break
            except files.Bad as e:
                with _lock:
                    _run["errors"].append(f"{PARTS[p]}: {e}")
                _part(p, "skipped", f"{PARTS[p]}: {e}")
                continue
            with files._lock:
                d = load()
                if p == "copies":  # the Archive does not always answer: what it said before still counts
                    was = {x["url"]: x for x in (d["results"].get("copies") or {}).get("items", [])}
                    got = {"items": [was.get(x["url"], x) if x["found"] is None else x for x in got["items"]]}
                if p == "mentions":
                    now, before = time.time(), set(d["seen"])
                    for x in _rows(got):
                        x["new"] = x["url"] not in before and bool(before)  # the first check has nothing to compare with
                        d["seen"].setdefault(x["url"], now)
                d["results"][p] = {"time": time.time(), **got}
                _again(d, p, got, began)
                _save(d)
            _part(p, "done")
        with files._lock:  # the totals after each run, for "since the last check" and the trend lines
            d = load()
            d["history"] = (d["history"] + [{"time": time.time(), **summary(d["results"], d["marks"])}])[-60:]
            _save(d)
    except Exception as e:  # the page must always learn that it ended
        print("incognito:", type(e).__name__)
        with _lock:
            _run["errors"].append("Something went wrong. Try again.")
    finally:
        with _lock:
            _run.update(running=False, step="", parts=[p if p["state"] == "done" else {**p, "state": "skipped"} for p in _run["parts"]])
        _person.reset(held)
        _next()


def _again(d, p, got, began):
    """What you marked as removed but this check really found again counts as correct again, and says so."""
    if p == "usernames":
        found = {"account/" + s["url"] for x in got["items"] for s in x.get("sites", []) if s.get("found") is True}
    elif p == "accounts":
        found = {"account/" + a["url"] for x in got["items"] for a in x.get("accounts", []) if a.get("found") is True}
    elif p == "google":
        found = {"google/" + x["email"] for x in got["items"] if x.get("found")}
    elif p == "mentions":  # only a page that was opened after you said so: search results show pages long after they are gone
        found = {r["url"] for r in _rows(got) if r.get("on") == "yes" and not r.get("gone") and r.get("where") != "search"
                 and r.get("read", 0) > (d["removed"].get(r["url"]) or {}).get("time", 0)}
    else:
        return
    for k in found:
        was = d["removed"].get(k)
        if d["marks"].get(k) == "gone" and was and was["time"] < began:
            del d["removed"][k]
            d["marks"][k], d["back"][k] = "me", {**was, "removed": was["time"], "time": time.time()}
            d["done"] = {a: t for a, t in (d.get("done") or {}).items() if not (a == was["key"] or a.startswith(was["key"] + "/"))}  # its tasks start anew
            _say(f"Found again, though you marked it as removed: {was['title']}")


def _rows(r):
    return [x for i in (r or {}).get("items", []) for x in i.get("results", [])]


def counts(y, marks):
    """Is this a page about you, as far as is known? Not when you said no, or when it was read and does not name you."""
    m = marks.get(y["url"])
    return m == "me" or (m not in ("not", "gone") and y.get("on") != "no" and not y.get("gone"))


def summary(res, marks=None):
    """The numbers on the dashboard's tiles."""
    def items(p):
        return (res.get(p) or {}).get("items") or []
    pw = items("passwords")
    marks = marks or {}

    def real(kind, k):  # not marked as a false hit or as removed
        return marks.get(f"{kind}/{k}") not in ("not", "gone")
    leaks = {b["name"].lower() for x in items("breaches") for b in x.get("breaches", []) if real("leak", b["name"])}
    sites = {s["url"] for x in items("usernames") for s in x.get("sites", []) if s.get("found") is True and real("account", s["url"])}
    sites |= {u for x in items("mailbox") for u in ["https://" + x["host"]] if (x["sure"] or marks.get("account/" + u) == "me") and real("account", u)}
    sites |= {a["url"] for x in items("accounts") for a in x.get("accounts", []) if a.get("found") is True and real("account", a["url"])}
    pages = {y["url"]: y.get("new") for x in items("mentions") for y in x.get("results", []) if counts(y, marks)}
    return {"passwords": sum(1 for x in pw if x["count"] > 0 and real("password", x["where"])), "passwords_total": len(pw), "breaches": len(leaks), "stealers": len({(x["email"], *stealer_key(y)) for x in items("stealers") for y in x["computers"] if real("stealer", "|".join((x["email"], *stealer_key(y))))}),
            "accounts": len(sites), "google": sum(1 for x in items("google") if x.get("found") and real("google", x["email"])),
            "pages": len(pages), "pages_new": sum(1 for v in pages.values() if v)}


def _passwords(_):
    _step("Checking passwords against known leaks")
    try:
        items = vault.entries()
    except files.Bad:
        raise files.Bad("unlock the password vault in Settings first, then check again.")
    hashes = [hashlib.sha1(e["password"].encode()).hexdigest().upper() if e["password"] else "" for e in items]
    ranges = call("/pwned-range", {"prefixes": sorted({h[:5] for h in hashes if h})}) if any(hashes) else {}
    rows = [{"where": e["where"] or f"Line {i}", "count": ranges.get(h[:5], {}).get(h[5:], 0)}
            for i, (e, h) in enumerate(zip(items, hashes), 1) if h]
    for i, r in enumerate(rows):
        if r["count"]:
            _found(i, "Leaked password", r["where"], f"Seen {r['count']:,} times in leaks", bad=True)
    clean = sum(1 for r in rows if not r["count"])
    _say(f"{clean} of {len(rows)} passwords {'is' if clean == 1 else 'are'} in no known leak")
    _step("", 1)
    return {"items": rows}


def _breaches(emails):
    key, rows = load()["settings"].get("hibp_key", ""), []
    for e in emails:
        _step(f"Looking for {e} in known leaks")
        r = call("/email-breaches", {"email": e, "hibp_key": key})
        rows.append({"email": e, "source": r["source"], "breaches": r["breaches"]})
        for b in r["breaches"]:
            _found(b["name"].lower(), "Email in a leak", " · ".join(x for x in (b["name"], str(b.get("date") or "")[:4]) if x),
                   " · ".join(x for x in (e, ", ".join(b.get("data") or [])) if x), bad=True)
        if not r["breaches"]:
            _say(f"{e} is in no known leak")
        _step("", 1)
    return {"items": rows}


def stealer_key(x):
    """What makes one infected computer different from another."""
    return x["date"], x["computer"], x["virus"]


def _stealers(emails):
    """Hudson Rock: was this email's password copied from a computer by a virus?"""
    rows = []
    for i, e in enumerate(emails):
        _step(f"Asking Hudson Rock if a virus copied passwords of {e}")
        if i:
            time.sleep(GAP)
        rows.append({"email": e, "computers": call("/stealers", {"email": e}, 40)["computers"]})
        for x in rows[-1]["computers"]:
            _found("|".join((e, *stealer_key(x))), "Infected computer", x["computer"] or "Unknown computer", " · ".join(y for y in (e, x["date"][:4], x["virus"]) if y), bad=True)
        if not rows[-1]["computers"]:
            _say(f"{e} is not among the infected computers that Hudson Rock knows")
        _step("", 1)
    return {"items": rows}


def _gone_pages(d):
    """[(address, title)] of what you marked as removed. An account needs a page of its own: a bare website is not about you."""
    return [(x["url"], x["title"]) for x in d["removed"].values() if x["url"].startswith("http") and (x["kind"] == "page" or x["kind"] == "account" and len(urlsplit(x["url"]).path) > 1)][:100]


def _copies(pages):
    """Does the Internet Archive still show what was removed?"""
    rows = []
    for i, (u, title) in enumerate(pages):
        _step("Looking for old copies in the Internet Archive")
        if i:
            time.sleep(GAP)
        try:
            r = call("/archive", {"url": u}, 100)
        except files.Bad:
            r = {"found": None}
        rows.append({"url": u, "title": title, "found": r["found"], **{k: r.get(k, "") for k in ("first", "last", "link")}})
        if r["found"]:
            _found(u, "Old copy in the Internet Archive", title, f"copies from {r['first'][:4]} to {r['last'][:4]}", bad=True, url=r["link"])
        _step("", 1)
    if not pages:
        _say("Nothing is marked as removed yet, so there are no old copies to look for")
    return {"items": rows}


def old_copies(d):
    """The removed pages that the Archive still has."""
    now = {u for u, _ in _gone_pages(d)}
    return [x for x in (d["results"].get("copies") or {}).get("items", []) if x["found"] and x["url"] in now]


def _accounts(emails):
    more = load()["settings"]["tools"]["userscanner"] and (installed() or {}).get("userscanner")
    rows = []
    for e in emails:
        _step(f"Looking where {e} shows")
        row = {"email": e, "accounts": call("/email-accounts", {"email": e})["accounts"], "checked": "", "error": ""}
        if more:
            _step(f"Looking for accounts of {e} with user-scanner (about 150 sites, a few minutes)")
            try:
                r = call("/user-scanner", {"email": e}, 660)
                have = {_site_key(a["url"]) for a in row["accounts"] if a.get("found") is True}
                row["accounts"] += [{**a, "url": a["url"].rstrip("/"), "by": "user-scanner"} for a in r["sites"] if _site_key(a["url"]) not in have]
                row["checked"] = f"user-scanner: {r['checked']} sites answered, {r['unsure']} did not"
            except files.Bad as x:
                row["error"] = f"user-scanner: {x}"
        rows.append(row)
        for a in row["accounts"]:
            if a.get("found") is True:
                _found(a["url"], "Your email shows here", a["site"], e, url=a["url"])
        _step("", 1)
    return {"items": rows}


def installed():
    """Which extra programs the check helper has. None if the helper is not running."""
    try:
        return call("/tools", {}, 10)
    except (Off, files.Bad):
        return None


def _site_key(url):
    s = urlsplit(url.lower())
    return (s.netloc.removeprefix("www.") + s.path).rstrip("/")


def _usernames(users):
    use, have = load()["settings"]["tools"], installed() or {}
    rows = []
    for u in users:
        _step(f"Looking for the username {u} on about 35 sites")
        got = call("/username", {"username": u})
        told = set()
        sites, checked, errors = {}, {"Built-in check": f"{len(got['sites'])} sites"}, []

        def add(rows_, by):
            for s in rows_:
                k = _site_key(s["url"])
                x = sites.setdefault(k, {"site": s["site"], "url": s["url"], "found": s["found"], "by": [], "info": {}})
                x["by"].append(by)
                if s["found"] is True and k not in told:
                    told.add(k)
                    _found(x["url"], "Account found", s["site"], f"{u} · found by {by}", url=s["url"])
                if s["found"] is True:
                    x["found"] = True
                x["info"].update(s.get("info") or {})
                if s.get("tags"):
                    x["tags"] = s["tags"]
        add(got["sites"], "Built-in check")
        if use.get("sherlock") and have.get("sherlock"):
            _step(f"Looking for the username {u} with Sherlock (about 400 sites)")
            try:
                r = call("/sherlock", {"username": u}, 960)
                add(r["sites"], "Sherlock")
                checked["Sherlock"] = f"{r['checked']} sites"
            except files.Bad as e:
                errors.append(f"Sherlock: {e}")
        if use.get("maigret") and have.get("maigret"):
            n = "over 10,000" if use.get("maigret_all") else "500"
            _step(f"Looking for the username {u} with Maigret ({n} sites, this can take a while)")
            try:
                r = call("/maigret", {"username": u, "all": bool(use.get("maigret_all"))}, 1860)
                add(r["sites"], "Maigret")
                checked["Maigret"] = f"{n} sites"
            except files.Bad as e:
                errors.append(f"Maigret: {e}")
        rows.append({"username": u, "sites": list(sites.values()), "by_hand": got["by_hand"], "checked": checked, "errors": errors})
        _step("", 1)
    return {"items": rows}


def _google(emails):
    have = installed() or {}
    if not have.get("ghunt"):
        raise files.Bad("GHunt is not installed. Run the installer again.")
    if not have.get("ghunt_signed_in"):
        raise files.Bad("GHunt is not signed in to Google yet. See the README, “GHunt sign-in”.")
    rows = []
    for e in emails:
        _step(f"Looking for a Google account behind {e} with GHunt")
        try:
            rows.append({"email": e, **call("/ghunt", {"email": e}, 330)})
            if rows[-1].get("found"):
                _found(e, "Public Google account", rows[-1].get("name") or e, e, url=rows[-1].get("maps") or "")
            else:
                _say(f"No public Google details for {e}")
        except files.Bad as x:
            rows.append({"email": e, "found": None, "error": str(x)})
        _step("", 1)
    return {"items": rows}


def _known(d):
    """{page: what an earlier check read there}, so a page is not opened again every time."""
    return {x["url"]: x for x in _rows(d["results"].get("mentions")) if x.get("read")}


def _page(r):
    host = (urlsplit(r["url"]).hostname or "").removeprefix("www.")
    _found(r["url"], "Podcast that names you" if r.get("where") == "podcast" else "Page that names you",
           r.get("page_title") or r.get("title") or r["url"], " · ".join(x for x in (host, r.get("quote") or "") if x), url=r["url"])


def _look(urls, who, t, s, known=None, tell=True, had=()):
    """Opens the pages, four at a time, and says for each whether you are named there."""
    from concurrent.futures import ThreadPoolExecutor
    terms = _terms(t)
    # what a page may give away about you, and what to call it
    secret = {**t.get("private", {}), **({t["address"]: "home address"} if len(t["address"]) > 6 else {}),
              **{e: "email" for e in t["emails"]}, **{p: "phone number" for p in t["phones"]}}
    also = list(dict.fromkeys([*secret, *words(t, s), *terms]))[:60]
    sig = hashlib.sha1(json.dumps([who, sorted(also)]).encode()).hexdigest()[:12]  # other names or words: read again
    out, todo = {}, []
    for u in urls:
        k = (known or {}).get(u)
        if k and k.get("sig") == sig and time.time() - k["read"] < 30 * 86400:
            out[u] = {f: k[f] for f in ("on", "quote", "where", "also", "shows", "date", "gone", "why", "read", "sig", "page_title") if f in k}
        else:
            todo.append(u)

    def one(u):
        try:
            r = call("/page", {"url": u, "names": who, "terms": terms[:60], "also": also}, 60)
            r["shows"] = list(dict.fromkeys(secret[a] for a in r.get("also", []) if a in secret))
            r["also"] = [a for a in r.get("also", []) if a not in t.get("private", {}) and a != t["address"]]
        except files.Bad as e:
            r = {"on": "unknown", "why": str(e)}
        r["page_title"] = r.pop("title", "")
        if r["on"] != "unknown" or r.get("gone"):  # what could not be opened is tried again next time
            r["read"] = time.time()
        if tell:
            _step("Opening the pages found, to see if they name you", 1)
            if r["on"] == "yes" and u not in had:
                _page({"url": u, **r})
        return u, {**r, "sig": sig}
    if tell:
        _more(len(todo))
    with ThreadPoolExecutor(4) as pool:
        out.update(pool.map(one, todo))
    return out


def _terms(t):
    return [*t["emails"], *t["phones"], *t["usernames"], *t.get("domains", []), *(w for p in t.get("plates", []) for w in plate_forms(p))]


def _earlier(d, who, terms):
    """What the last check found. If it was for another name, such as only a first name: only what still names you."""
    from app.pages import named
    last = d["results"].get("mentions") or {}
    return [r for r in _rows(last) if last.get("who") == who or d["marks"].get(r["url"]) == "me"
            or named("\n".join(r.get(k) or "" for k in ("title", "page_title", "text", "quote")), who, terms)]


def _check(rows, urls, d, t, who, earlier):
    """Opens the pages and writes into the rows whether they name you. Tells the live view."""
    from app.pages import named
    s, terms = d["settings"]["pages"], _terms(t)
    known = {u: x for u, x in _known(d).items() if x["read"] > (d["removed"].get(u) or {}).get("time", 0)}  # removed since: read it again
    before = {r["url"]: dict(r) for r in earlier if r.get("on") == "yes"}
    read = _look(urls[:MOST], who, t, s, known, had=before)
    told = {u for u, r in read.items() if r["on"] == "yes" and known.get(u, {}).get("read") != r.get("read")}  # shown while reading
    for r in rows:
        was = before.get(r["url"])
        r.update(read.get(r["url"], {}))
        if was and r.get("on", "unknown") == "unknown" and not r.get("gone"):  # closed today, but it named you before
            r.update({k: was[k] for k in ("on", "quote", "where", "also", "date") if k in was})
        elif r.get("on", "unknown") == "unknown" and not r.get("gone") and named(f"{r['title']}\n{r['text']}", who, terms):
            r.update(on="yes", where="search", quote=r["text"])  # the site lets no program in, but the search result names you
    fine = {r["url"]: r for r in rows if r.get("on") == "yes" and not r.get("gone") and d["marks"].get(r["url"]) not in ("not", "gone")}
    for u, r in fine.items():
        if u not in told and u not in before:
            _page(r)
    old = [u for u in fine if u in before]
    if old:  # known from an earlier check: counted, not shown one by one again
        with _lock:
            _run["live"].setdefault("pages", set()).update(old)
        _say(f"{len(old)} {'page that names you was' if len(old) == 1 else 'pages that name you were'} known from an earlier check")


def _browser():
    """Checks the results you brought from your own browser. Everything found before stays as it is."""
    d, t = load(), targets()
    who, last = names(t, d["settings"]["pages"]), d["results"].get("mentions") or {}
    with _lock:
        given = [g[1:] for g in _given if g[0] == _person.get()]
        _given[:] = [g for g in _given if g[0] != _person.get()]
    earlier = _earlier(d, who, _terms(t))
    keep = {r["url"] for r in earlier}
    items = [{**x, "results": [r for r in x["results"] if r["url"] in keep]} for x in last.get("items", [])]
    with _lock:
        _run["live"]["pages"] = {r["url"] for x in items for r in x["results"] if counts(r, d["marks"])}
    fresh = {}
    for label, rows in given:
        _say(f"{len(rows)} results came from {label}")
        x = next((x for x in items if x["query"] == label), None)
        if not x:
            x = {"query": label, "results": []}
            items.append(x)
        have = {r["url"] for r in x["results"]}
        for r in rows:
            if r["url"] not in have:
                x["results"].append(r)
            fresh.setdefault(r["url"], next(y for y in x["results"] if y["url"] == r["url"]))
    urls = [u for u in fresh if d["marks"].get(u) != "not"]
    _check(list(fresh.values()), urls, d, t, who, earlier)
    return {"items": items, "late": last.get("late", ""), "left": last.get("left", []), "who": who}


PAUSE = 45  # seconds
MOST = 150  # pages opened in one check


def _mentions(jobs):
    d, t = load(), targets()
    s = d["settings"]["pages"]
    who, items, late, pauses = names(t, s), {}, "", 0
    left = [tuple(x) for x in (d["results"].get("mentions") or {}).get("left", [])]
    jobs = sorted(jobs, key=lambda j: j not in left)  # what the last check did not get to comes first
    left = []
    if not who:
        _say("Your full name is not saved, so only your emails, phone numbers and usernames are searched")
    earlier = _earlier(d, who, _terms(t))

    def add(label, rows, error=""):
        x = items.setdefault(label, {"query": label, "results": []})
        have = {r["url"] for r in x["results"]}
        for r in rows:
            if r["url"] not in have:
                have.add(r["url"])
                x["results"].append(r)
        if error:
            x["error"] = error
    # news first: articles that name you only in their text
    news = [f'"{n}"' for n in who] + [f'"{e}"' for e in t["emails"]]
    if who:
        news += [q for q, _ in jobs if q.startswith(f'"{who[0]}" ')]
    news = list(dict.fromkeys(news))[:20]
    _more(len(news))
    for i, q in enumerate(news):
        _step(f"Searching the news for {q}")
        try:
            add("News", call("/news", {"query": q})["results"])
        except files.Bad as e:
            add("News", [], str(e))
            _step("", len(news) - i)
            break
        _step("", 1)
    for i, (q, region) in enumerate(jobs):
        for again in (False, True):
            _step(f"Searching the web for {q}")
            try:
                add(q, call("/mentions", {"query": q, "region": region})["results"])
            except files.Bad as e:
                if "human check" not in str(e):
                    add(q, [], str(e))
                elif again or pauses >= 5 or not i:  # it said no: stop, never try to get around it
                    late = (f"DuckDuckGo asked for a human check after {i} of {len(jobs)} searches. The next check starts with the rest. "
                            "To go on now, use Search in your own browser below.")
                    _say("DuckDuckGo wants a human now, so its searches wait. You can search in your own browser instead")
                    left = jobs[i:]
                else:  # it may only want us slower: one wait, then the same search once more
                    pauses += 1
                    _step("DuckDuckGo asked to slow down. Waiting a little")
                    time.sleep(PAUSE)
                    continue
            break
        if late:
            _step("", len(jobs) - i)
            break
        _step("", 1)
    key = d["settings"].get("search_key", "")
    if s["service"] and key:
        for q in list(dict.fromkeys(q for q, _ in jobs if any(n in q for n in who)))[:20]:
            _step(f"Searching with your own key for {q}")
            try:
                add(q, call("/mentions", {"query": q, "service": s["service"], "key": key})["results"])
            except files.Bad as e:
                add(q, [], str(e))
                break
    if s["podcasts"]:
        for n in who:
            _step(f"Looking for {n} in podcasts")
            try:
                got = call("/podcasts", {"name": n, "country": {"ee-et": "EE", "lv-lv": "LV", "lt-lt": "LT", "fi-fi": "FI", "se-sv": "SE",
                                                              "ru-ru": "RU", "de-de": "DE", "uk-en": "GB"}.get(s["region"], "US")})["results"]
                # the directory's own text names you, so there is nothing to open
                add("Podcasts", [{**x, "on": "yes", "where": "podcast", "quote": x["text"]} for x in got])
            except files.Bad as e:
                add("Podcasts", [], str(e))
    # what you added, and pages that named you before: a search engine does not show the same pages every time
    now = {r["url"] for x in items.values() for r in x["results"]}
    keep = ("url", "title", "text", "on", "where", "quote", "also", "date")
    add("Added by you", [{k: a[k] for k in keep if k in a} for a in d["added"]])
    add("Found earlier", [{k: r[k] for k in keep if k in r} for r in earlier
                          if r["url"] not in now and r["url"] not in {a["url"] for a in d["added"]}
                          and (r.get("on") == "yes" or d["marks"].get(r["url"]) == "me")])
    items = {k: x for k, x in items.items() if x["results"] or k not in ("Added by you", "Found earlier", "Podcasts") or x.get("error")}
    rows = [r for x in items.values() for r in x["results"]]
    urls = list(dict.fromkeys(r["url"] for r in rows if r.get("where") != "podcast" and d["marks"].get(r["url"]) != "not"))
    _check(rows, urls, d, t, who, earlier)
    return {"items": list(items.values()), "late": late, "left": left, "who": who}


def _address(url):
    url = url.strip()
    if "//" not in url:
        url = "https://" + url
    try:
        p = urlsplit(url)
    except ValueError:
        p = None
    if not p or p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname or len(url) > 500 or re.search(r"\s", url):
        raise files.Bad("That is not a web address.")
    return p._replace(fragment="").geturl()


def add_page(url):
    """A page you know of: it is opened, looked at and kept with the others."""
    url, d, t = _address(url), load(), targets()
    s = d["settings"]["pages"]
    try:
        r = _look([url], names(t, s), t, s, tell=False)[url]
    except Off as e:
        raise files.Bad(str(e))
    row = {"url": url, "title": r.get("page_title") or url, "text": "", "new": False, **r}
    with files._lock:
        d = load()
        d["added"] = ([a for a in d["added"] if a["url"] != url] + [row])[-200:]
        d["marks"][url] = "me"
        d["removed"].pop(url, None)
        d["seen"].setdefault(url, time.time())
        m = d["results"].setdefault("mentions", {"time": time.time(), "items": []})
        if url not in {x["url"] for x in _rows(m)}:
            mine = next((x for x in m["items"] if x["query"] == "Added by you"), None)
            if not mine:
                mine = {"query": "Added by you", "results": []}
                m["items"].append(mine)
            mine["results"].append(row)
        _save(d)
    return row


def page_settings(v):
    """The settings for finding pages, made tidy."""
    def tidy(x, most):
        return list(dict.fromkeys(y for y in (biz.line(z, 80).replace('"', "") for z in x) if len(y) >= 2))[:most]
    sites = []
    for x in v.get("sites", []):
        h = (urlsplit(x if "//" in x else "//" + x).hostname or "").removeprefix("www.") if x.strip() else ""
        if h and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h):
            raise files.Bad(f"{biz.line(x, 60)} is not a website. Write it like postimees.ee.")
        sites.append(h)
    return {"region": v["region"], "names": tidy(v.get("names", []), 5), "words": tidy(v.get("words", []), 20),
            "sites": list(dict.fromkeys(filter(None, sites)))[:12], "podcasts": bool(v.get("podcasts")), "profile": bool(v.get("profile", True)), "service": v.get("service", "")}


def weekly():
    """Starts the check of everyone whose last one is a week old."""
    if _run["running"] or not load()["settings"].get("auto"):
        return
    old = []
    for pid in ["", *(m["id"] for m in family())]:
        with person(pid):
            if time.time() - min((r.get("time", 0) for k, r in load()["results"].items() if k in PARTS), default=0) > WEEK:
                old.append(pid)
    if old:
        start_all(old, [p for p in PARTS if p != "passwords" or vault.state()["open"]])


def forever():
    """With weekly checks on, run them when the last ones are a week old. Passwords only if the vault is open."""
    while True:
        time.sleep(3600)
        try:
            weekly()
        except Exception as e:
            print("incognito weekly:", type(e).__name__)


# ---------- data brokers: companies that collect and sell personal details

# (id, name, where, kind, website, removal page or "")
BROKERS = [
    ("inforegister", "Inforegister", "Estonia", "Company and people register", "https://www.inforegister.ee", ""),
    ("teatmik", "Teatmik", "Estonia", "Company and people register", "https://www.teatmik.ee", ""),
    ("ekrediidiinfo", "E-krediidiinfo", "Estonia", "Credit and company data", "https://www.e-krediidiinfo.ee", ""),
    ("creditinfo", "Creditinfo Eesti", "Estonia", "Credit data", "https://www.creditinfo.ee", ""),
    ("1182", "1182", "Estonia", "Phone directory", "https://www.1182.ee", ""),
    ("zoominfo", "ZoomInfo", "Worldwide", "Work contact data", "https://www.zoominfo.com", "https://www.zoominfo.com/trust-center/your-privacy"),
    ("lusha", "Lusha", "Worldwide", "Work contact data", "https://www.lusha.com", "https://www.lusha.com/privacy-center/request-removal/"),
    ("apollo", "Apollo.io", "Worldwide", "Work contact data", "https://www.apollo.io", "https://www.apollo.io/privacy-policy/remove"),
    ("rocketreach", "RocketReach", "Worldwide", "Work contact data", "https://rocketreach.co", ""),
    ("cognism", "Cognism", "Europe", "Work contact data", "https://www.cognism.com", ""),
    ("hunter", "Hunter", "Worldwide", "Work email finder", "https://hunter.io", "https://hunter.io/claim"),
    ("kaspr", "Kaspr", "Europe", "Work contact data", "https://www.kaspr.io", ""),
    ("acxiom", "Acxiom", "Worldwide", "Marketing data", "https://www.acxiom.com", "https://www.acxiom.com/privacy/international/"),
    ("experian", "Experian Marketing", "Worldwide", "Marketing and credit data", "https://www.experian.co.uk", "https://www.experian.co.uk/privacy/consumer-information-portal/opt-out-options/"),
    ("liveramp", "LiveRamp", "Worldwide", "Advertising data", "https://liveramp.com", "https://liveramp.com/privacy/my-privacy-choices/"),
    ("pimeyes", "PimEyes", "Worldwide", "Face search", "https://pimeyes.com", "https://pimeyes.com/en/opt-out"),
    ("clearview", "Clearview AI", "Worldwide", "Face search", "https://www.clearview.ai", "https://www.clearview.ai/privacy-and-requests"),
    ("facecheck", "FaceCheck.ID", "Worldwide", "Face search", "https://facecheck.id", "https://facecheck.id/Face-Search/RemoveMyPhotos"),
    ("pipl", "Pipl", "Worldwide", "People search", "https://pipl.com", ""),
    ("spokeo", "Spokeo", "USA", "People search", "https://www.spokeo.com", "https://www.spokeo.com/optout"),
    ("whitepages", "Whitepages", "USA", "People search", "https://www.whitepages.com", "https://www.whitepages.com/suppression-requests"),
    ("beenverified", "BeenVerified", "USA", "People search", "https://www.beenverified.com", "https://www.beenverified.com/app/optout/search"),
    ("radaris", "Radaris", "USA and more", "People search", "https://radaris.com", "https://radaris.com/control/privacy"),
    ("truepeoplesearch", "TruePeopleSearch", "USA", "People search", "https://www.truepeoplesearch.com", "https://www.truepeoplesearch.com/removal"),
    ("fastpeoplesearch", "FastPeopleSearch", "USA", "People search", "https://www.fastpeoplesearch.com", "https://www.fastpeoplesearch.com/removal"),
    ("peoplefinders", "PeopleFinders", "USA", "People search", "https://www.peoplefinders.com", "https://www.peoplefinders.com/opt-out"),
    ("intelius", "Intelius", "USA", "People search", "https://www.intelius.com", "https://suppression.peopleconnect.us/login"),
    ("thatsthem", "ThatsThem", "USA", "People search", "https://thatsthem.com", "https://thatsthem.com/optout"),
    ("nuwber", "Nuwber", "USA", "People search", "https://nuwber.com", "https://nuwber.com/removal/link"),
    ("mylife", "MyLife", "USA", "People search", "https://www.mylife.com", ""),
]
STATUS = {"": "Not checked", "none": "Nothing found", "found": "My data is there", "asked": "Waiting for an answer", "removed": "Removed"}


def search_link(bid, name):
    """A search on the broker's own site, opened in your browser. Only where the address is simple."""
    parts = name.split()
    if len(parts) < 2:
        return ""
    first, last = parts[0], parts[-1]
    return {"fastpeoplesearch": f"https://www.fastpeoplesearch.com/name/{quote(first.lower())}-{quote(last.lower())}",
            "truepeoplesearch": f"https://www.truepeoplesearch.com/results?name={quote(name)}",
            "radaris": f"https://radaris.com/p/{quote(first)}/{quote(last)}/",
            "spokeo": f"https://www.spokeo.com/{quote(first)}-{quote(last)}",
            "inforegister": f"https://www.inforegister.ee/otsing?q={quote(name)}",
            "teatmik": f"https://www.teatmik.ee/et/search?q={quote(name)}"}.get(bid, "")


def brokers():
    d, name = load()["brokers"], targets()["name"]
    return [{"id": i, "name": n, "where": w, "kind": k, "site": s, "removal": r, "search": search_link(i, name),
             **{"status": "", "time": 0, "note": ""}, **d.get(i, {})} for i, n, w, k, s, r in BROKERS]


def set_broker(bid, status, note):
    if bid not in {b[0] for b in BROKERS} or status not in STATUS:
        raise files.Bad("Unknown company or status.")
    with files._lock:
        d = load()
        b = d["brokers"].setdefault(bid, {"status": "", "note": "", "time": 0})
        b["note"] = biz.line(note, 300)
        if status != b["status"]:  # a changed note does not move the day the answer is counted from
            if status == "asked":
                b.update(letters=[*b.get("letters", []), {"kind": "erase", "time": time.time(), "to": ""}][-30:], more=False)
            b.update(status=status, time=time.time())
        _save(d)
