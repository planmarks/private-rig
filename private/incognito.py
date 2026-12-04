"""Incognito: is your personal data out there? Leaks, accounts, data brokers and pages that mention you.

My Space has no internet, so the online part is done by a separate helper (app/check.py) that has no files. This
module decides what to ask it, one item at a time, and keeps the answers in a hidden file in your private folder.
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from . import business as biz
from . import files, vault

CHECK = os.environ.get("LOCALAI_CHECK", "http://127.0.0.1:8082")
PARTS = {"passwords": "Passwords in leaks", "breaches": "Emails in leaks", "accounts": "Where your emails show",
         "usernames": "Accounts with your usernames", "google": "Google accounts behind your emails",
         "mentions": "Pages that mention you"}
TOOLS = {"sherlock": True, "maigret": True, "maigret_all": False}  # which extra username programs to use
WEEK = 7 * 86400
_run = {"running": False, "step": "", "done": 0, "total": 0, "errors": [], "started": 0.0}
_lock = threading.Lock()


class Off(Exception):
    pass


def _file():
    return files.ROOT / "me" / ".incognito.json"


def load():
    d = biz._load(_file(), {})
    d.setdefault("settings", {"hibp_key": "", "auto": False})
    d["settings"].setdefault("tools", dict(TOOLS))
    d.setdefault("results", {})
    d.setdefault("seen", {})
    d.setdefault("brokers", {})
    d.setdefault("history", [])
    return d


def _save(d):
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


def targets():
    m = biz.me()
    emails = list(dict.fromkeys(e.strip().lower() for e in [m["email"], *m["other_emails"]] if "@" in e))
    phones = list(dict.fromkeys(p.strip() for p in [m["phone"], *m["other_phones"]] if len(re.sub(r"\D", "", p)) >= 5))
    users = [u.strip().lstrip("@") for u in m["usernames"]] + [handle(v) for v in m["social"].values() if v]
    users = list(dict.fromkeys(u for u in users if re.fullmatch(r"[A-Za-z0-9._-]{2,60}", u)))
    return {"name": m["name"].strip(), "emails": emails, "phones": phones, "usernames": users,
            "social": {k: v for k, v in m["social"].items() if v}, "address": m["address"]}


def queries(t):
    """Searches for pages about you. Quoted, so the words must come together."""
    out = []
    if t["name"]:
        out.append(f'"{t["name"]}"')
    out += [f'"{e}"' for e in t["emails"]]
    for p in t["phones"]:
        out.append(f'"{p}"')
        digits = re.sub(r"\D", "", p)
        if digits != p:
            out.append(f'"{digits}"')
    out += [f'"{u}"' for u in t["usernames"]]
    return list(dict.fromkeys(out))[:30]


# ---------- running the checks

def progress():
    with _lock:
        return dict(_run, errors=list(_run["errors"]))


def start(parts):
    parts = [p for p in parts if p in PARTS] or list(PARTS)
    with _lock:
        if _run["running"]:
            raise files.Bad("Checks are running already.")
        _run.update(running=True, step="Starting", done=0, total=0, errors=[], started=time.time())
    threading.Thread(target=_all, args=(parts,), daemon=True).start()


def _step(text, add=0):
    with _lock:
        _run["step"] = text
        _run["done"] += add


def _all(parts):
    try:
        t = targets()
        jobs = {"passwords": [None], "breaches": t["emails"], "accounts": t["emails"], "usernames": t["usernames"],
                "google": t["emails"], "mentions": queries(t)}
        with _lock:
            _run["total"] = sum(len(jobs[p]) for p in parts)
        for p in parts:
            try:
                got = globals()["_" + p](jobs[p])
            except Off as e:
                with _lock:
                    _run["errors"].append(str(e))
                break
            except files.Bad as e:
                with _lock:
                    _run["errors"].append(f"{PARTS[p]}: {e}")
                continue
            with files._lock:
                d = load()
                if p == "mentions":
                    now, before = time.time(), set(d["seen"])
                    for r in got["items"]:
                        for x in r["results"]:
                            x["new"] = x["url"] not in before and bool(before)  # the first check has nothing to compare with
                            d["seen"].setdefault(x["url"], now)
                d["results"][p] = {"time": time.time(), **got}
                _save(d)
        with files._lock:  # the totals after each run, for "since the last check" and the trend lines
            d = load()
            d["history"] = (d["history"] + [{"time": time.time(), **summary(d["results"])}])[-60:]
            _save(d)
    except Exception as e:  # the page must always learn that it ended
        print("incognito:", type(e).__name__)
        with _lock:
            _run["errors"].append("Something went wrong. Try again.")
    finally:
        with _lock:
            _run.update(running=False, step="")


def summary(res):
    """The numbers on the dashboard's tiles."""
    def items(p):
        return (res.get(p) or {}).get("items") or []
    pw = items("passwords")
    leaks = {b["name"].lower() for x in items("breaches") for b in x.get("breaches", [])}
    sites = {s["url"] for x in items("usernames") for s in x.get("sites", []) if s.get("found") is True}
    sites |= {a["url"] for x in items("accounts") for a in x.get("accounts", []) if a.get("found") is True}
    pages = {y["url"]: y.get("new") for x in items("mentions") for y in x.get("results", [])}
    return {"passwords": sum(1 for x in pw if x["count"] > 0), "passwords_total": len(pw), "breaches": len(leaks),
            "accounts": len(sites), "google": sum(1 for x in items("google") if x.get("found")),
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
    _step("", 1)
    return {"items": rows}


def _breaches(emails):
    key, rows = load()["settings"].get("hibp_key", ""), []
    for e in emails:
        _step(f"Looking for {e} in known leaks")
        r = call("/email-breaches", {"email": e, "hibp_key": key})
        rows.append({"email": e, "source": r["source"], "breaches": r["breaches"]})
        _step("", 1)
    return {"items": rows}


def _accounts(emails):
    rows = []
    for e in emails:
        _step(f"Looking where {e} shows")
        rows.append({"email": e, "accounts": call("/email-accounts", {"email": e})["accounts"]})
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
        sites, checked, errors = {}, {"Built-in check": f"{len(got['sites'])} sites"}, []

        def add(rows_, by):
            for s in rows_:
                k = _site_key(s["url"])
                x = sites.setdefault(k, {"site": s["site"], "url": s["url"], "found": s["found"], "by": [], "info": {}})
                x["by"].append(by)
                if s["found"] is True:
                    x["found"] = True
                x["info"].update(s.get("info") or {})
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
            n = "about 3,000" if use.get("maigret_all") else "500"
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
        except files.Bad as x:
            rows.append({"email": e, "found": None, "error": str(x)})
        _step("", 1)
    return {"items": rows}


def _mentions(qs):
    rows = []
    for q in qs:
        _step(f"Searching the web for {q}")
        try:
            rows.append({"query": q, "results": call("/mentions", {"query": q})["results"]})
        except files.Bad as e:
            rows.append({"query": q, "results": [], "error": str(e)})
            if "human check" in str(e):
                break  # never try to get around it
        _step("", 1)
    return {"items": rows}


def forever():
    """With weekly checks on, run them when the last ones are a week old. Passwords only if the vault is open."""
    while True:
        time.sleep(3600)
        try:
            d = load()
            last = min((r.get("time", 0) for r in d["results"].values()), default=0)
            if d["settings"].get("auto") and time.time() - last > WEEK and not _run["running"]:
                start([p for p in PARTS if p != "passwords" or vault.state()["open"]])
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
    ("zoominfo", "ZoomInfo", "Worldwide", "Work contact data", "https://www.zoominfo.com", "https://www.zoominfo.com/about-zoominfo/privacy-manage-profile"),
    ("lusha", "Lusha", "Worldwide", "Work contact data", "https://www.lusha.com", "https://www.lusha.com/opt-out/"),
    ("apollo", "Apollo.io", "Worldwide", "Work contact data", "https://www.apollo.io", ""),
    ("rocketreach", "RocketReach", "Worldwide", "Work contact data", "https://rocketreach.co", ""),
    ("cognism", "Cognism", "Europe", "Work contact data", "https://www.cognism.com", ""),
    ("hunter", "Hunter", "Worldwide", "Work email finder", "https://hunter.io", "https://hunter.io/claim"),
    ("kaspr", "Kaspr", "Europe", "Work contact data", "https://www.kaspr.io", ""),
    ("acxiom", "Acxiom", "Worldwide", "Marketing data", "https://www.acxiom.com", "https://isapps.acxiom.com/optout/optout.aspx"),
    ("experian", "Experian Marketing", "Worldwide", "Marketing and credit data", "https://www.experian.com", ""),
    ("liveramp", "LiveRamp", "Worldwide", "Advertising data", "https://liveramp.com", ""),
    ("pimeyes", "PimEyes", "Worldwide", "Face search", "https://pimeyes.com", "https://pimeyes.com/en/opt-out-request-form"),
    ("clearview", "Clearview AI", "Worldwide", "Face search", "https://www.clearview.ai", "https://www.clearview.ai/privacy-and-requests"),
    ("facecheck", "FaceCheck.ID", "Worldwide", "Face search", "https://facecheck.id", ""),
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
STATUS = {"": "Not checked", "none": "Nothing found", "found": "My data is there", "asked": "Removal asked", "removed": "Removed"}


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
    d, name = load()["brokers"], biz.me()["name"].strip()
    return [{"id": i, "name": n, "where": w, "kind": k, "site": s, "removal": r, "search": search_link(i, name),
             **{"status": "", "time": 0, "note": ""}, **d.get(i, {})} for i, n, w, k, s, r in BROKERS]


def set_broker(bid, status, note):
    if bid not in {b[0] for b in BROKERS} or status not in STATUS:
        raise files.Bad("Unknown company or status.")
    with files._lock:
        d = load()
        d["brokers"][bid] = {"status": status, "note": biz.line(note, 300), "time": time.time()}
        _save(d)


def letter(kind="erase"):
    """A GDPR request to send to a company yourself. Nothing is sent from here."""
    t = targets()
    me = biz.me()
    who = [f"Name: {t['name']}"] + [f"Email: {e}" for e in t["emails"]] + [f"Phone: {p}" for p in t["phones"]]
    if me["address"]:
        who.append(f"Address: {me['address']}")
    ask = ("Under Article 15 of the GDPR, please tell me whether you hold personal data about me. If you do, send me a copy "
           "of it, where you got it from, why you use it and who you have shared it with."
           if kind == "access" else
           "Under Article 17 of the GDPR, please delete all personal data you hold about me, and confirm when it is done. "
           "Under Article 21, I object to any use of my data for marketing and to any sale or sharing of it. Please also "
           "tell anyone you have shared my data with to delete it (Article 19).")
    return ("Subject: " + ("Request for access to my personal data" if kind == "access" else "Request to delete my personal data") + "\n\n"
            "Hello,\n\n" + ask + "\n\nTo find me in your records, use these details:\n" + "\n".join(who) +
            "\n\nPlease answer within one month, as the GDPR requires (Article 12). Do not use these details for anything else.\n\n"
            "Kind regards,\n" + (t["name"] or ""))
