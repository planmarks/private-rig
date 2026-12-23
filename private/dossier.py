"""Incognito's dossier: every finding of one person in one list, what is connected to what, and a report of what to do.

Everything here is worked out from what the last checks saved. Nothing goes online.
"""
import base64
import io
import re
import time
from datetime import date, datetime
from urllib.parse import urlsplit

from . import business as biz
from . import company, files, household, letters, pdf, platforms
from . import incognito as inc



# ---------- more about the person: used here and never sent to a search engine, except the place of birth, domains and number plates

FIELDS = {"born": "", "birthplace": "", "nationality": "", "national_id": "", "domains": [], "macs": [], "plates": [], "photo": ""}


def details():
    return {**FIELDS, **(inc.load().get("details") or {})}


def _photo(v):
    if not v:
        return ""
    from PIL import Image
    try:
        raw = base64.b64decode(v.removeprefix("data:image/jpeg;base64,"), validate=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as im:
            if max(im.size) > 1000:
                raise ValueError
            im.load()
    except Exception:
        raise files.Bad("That picture could not be read. Choose a JPG, PNG or WebP photo.")
    return v


def save_details(v):
    out = dict(FIELDS)
    if v.get("born"):
        try:
            if not date(1900, 1, 1) <= date.fromisoformat(v["born"]) <= date.today():
                raise ValueError
        except ValueError:
            raise files.Bad("Check the date of birth.")
        out["born"] = v["born"]
    out["birthplace"], out["nationality"] = biz.line(v.get("birthplace"), 60).replace('"', ""), biz.line(v.get("nationality"), 60)
    out["national_id"] = biz.line(v.get("national_id"), 30)
    if out["national_id"] and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ./-]{3,29}", out["national_id"]):
        raise files.Bad("Check the national ID number.")
    for x in v.get("domains") or []:
        h = re.sub(r"^https?://", "", x.strip().lower()).split("/")[0].removeprefix("www.")
        if h and not re.fullmatch(r"([a-z0-9äöõüšž-]{1,63}\.)+[a-z][a-z0-9-]{1,62}", h):
            raise files.Bad(f"{biz.line(x, 60)} is not a domain. Write it like example.ee.")
        out["domains"] = list(dict.fromkeys([*out["domains"], *([h] if h else [])]))[:20]
    for x in v.get("macs") or []:
        m = re.sub(r"[^0-9A-Fa-f]", "", x).upper()
        if x.strip() and (len(m) != 12 or not re.fullmatch(r"[0-9A-Fa-f:. -]+", x.strip())):
            raise files.Bad(f"{biz.line(x, 60)} is not a MAC address. Write it like 0A:1B:2C:3D:4E:5F.")
        if m:
            out["macs"] = list(dict.fromkeys([*out["macs"], ":".join(m[i:i + 2] for i in range(0, 12, 2))]))[:40]
    for x in v.get("plates") or []:
        p = " ".join(x.upper().split())
        if p and (not re.fullmatch(r"[A-Z0-9ÄÖÕÜ][A-Z0-9ÄÖÕÜ -]{2,11}", p) or not re.search(r"\d", p) or len(re.sub(r"[ -]", "", p)) < 4):
            raise files.Bad(f"{biz.line(x, 30)} is not a number plate. Write it like 123 ABC.")
        p = re.sub(r"^(\d{2,3})[ -]?([A-Z]{3})$", r"\1 \2", p)  # as on Estonian plates
        out["plates"] = list(dict.fromkeys([*out["plates"], *([p] if p else [])]))[:10]
    out["photo"] = _photo(v.get("photo") or "")
    with files._lock:
        d = inc.load()
        d["details"] = out
        inc._save(d)
    return out


# ---------- findings: one flat list. key is what a mark and a task are kept under.

def _host(url):
    try:
        return (urlsplit(url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def _site(host):
    """'m.shop.example.ee' -> 'example.ee', to see that a leak and an account are the same company."""
    p = host.lower().split(".")
    return ".".join(p[-3:] if len(p) > 2 and p[-2] in ("co", "com", "org", "net", "gov", "ac") and len(p[-1]) == 2 else p[-2:])


def _key(kind, x):
    return f"{kind}/{x}"


def new(d, t):
    """Usernames and email addresses that are not in the settings but are tied to your accounts: in the mails of an account, or on a
    public profile. You decide which are yours: {key, kind, title, sub, by, links: [[account, its name, why]], mark}."""
    from .mailbox import EMAIL, same_email
    res, marks, out = d["results"], d["marks"], {}
    users, emails = {u.lower(): u for u in t["usernames"]}, {same_email(e): e for e in t["emails"]}

    def add(kind, k, title, by, account, name, why):
        x = out.setdefault(f"{kind}/{k}", {"key": f"{kind}/{k}", "kind": kind, "title": title, "by": [], "links": [], "mark": marks.get(f"{kind}/{k}", "")})
        x["by"] += [b for b in by if b not in x["by"]]
        if [account, name, why] not in x["links"]:
            x["links"].append([account, name, why])
    for x in (res.get("mailbox") or {}).get("items", []):
        key, name = "account/https://" + x["host"], x["name"] or x["host"]
        if marks.get(key) == "not":
            continue
        by = _mail_by(x, users, emails)
        for u in x.get("users", []):
            if u.lower() not in users and "@" not in u:
                add("username", u.lower(), u, by, key, name, "its mail names this username")
        for e in x.get("sent", []):
            if same_email(e) not in emails:
                add("address", same_email(e), e, by, key, name, "its mail went to this address, or names it")
    for x in (res.get("usernames") or {}).get("items", []):
        for s in x.get("sites", []):
            if s.get("found") is True and marks.get("account/" + s["url"]) not in ("not", "gone"):
                for m in EMAIL.finditer(" ".join(str(v) for v in (s.get("info") or {}).values())):
                    e, host = m[0].lower().strip(".-"), _site(_host(s["url"]))
                    if same_email(e) not in emails and _site(e.split("@")[1]) != host:
                        add("address", same_email(e), e, ["user:" + x["username"]], "account/" + s["url"], s["site"], "its public profile shows this address")
    at = {}
    for x in out.values():
        for k, _, _ in x["links"]:
            at.setdefault(k, []).append(x["title"])
    for x in out.values():  # what it was found together with: your own details, and other new ones at the same accounts
        x["with"] = list(dict.fromkeys([b.split(":", 1)[1] for b in x["by"]] + [o for k, _, _ in x["links"] for o in at[k] if o != x["title"]]))[:4]
        x["by"] = x["by"] or ["name:" + t["name"]] * bool(t["name"])
        whys = {}
        for _, name, why in x["links"]:
            whys.setdefault(why, []).append(name)
        x["sub"] = "; ".join(", ".join(n[:5]) + (f" and {len(n) - 5} more" if len(n) > 5 else "") + ": " + why for why, n in whys.items())
    return sorted(out.values(), key=lambda x: (x["kind"], -len(x["links"]), x["title"].lower()))


def _mail_by(x, users, emails):
    """Which of your details the mails of one website name: the email they went to and the username in them."""
    from .mailbox import same_email
    by = ["email:" + e for e in x["emails"]] + ["email:" + emails[same_email(e)] for e in x.get("sent", []) if same_email(e) in emails]
    return list(dict.fromkeys(by + ["user:" + users[u.lower()] for u in x.get("users", []) if u.lower() in users]))


def findings(d, t):
    """Everything the last checks found: {key, kind, title, sub, url, by, mark, ...}. by: which of your details led to it."""
    res, marks, out = d["results"], d["marks"], {}

    def items(p):
        return (res.get(p) or {}).get("items") or []

    def add(kind, k, by, **more):
        key = _key(kind, k)
        x = out.setdefault(key, {"key": key, "kind": kind, "sub": "", "url": "", "by": [], "mark": marks.get(k if kind == "page" else key, ""), **more})
        x["by"] += [b for b in by if b not in x["by"]]
        return x
    for x in items("passwords"):
        if x.get("count", 0) > 0:
            add("password", x["where"], [], title=x["where"], sub=f"Seen {x['count']:,} times in leaks")
    for x in items("breaches"):
        for b in x.get("breaches", []):
            add("leak", b["name"], ["email:" + x["email"]], title=b["name"], sub=", ".join(b.get("data") or []), date=str(b.get("date") or ""),
                data=b.get("data") or [], host=str(b.get("domain") or "").lower())
    for x in items("stealers"):
        for c in x["computers"]:
            add("stealer", "|".join((x["email"], *inc.stealer_key(c))), ["email:" + x["email"]], title=c["computer"] or "Unknown computer", date=c["date"], system=c["system"],
                sub=", ".join(s for s in (f"virus {c['virus']}" if c["virus"] else "", c["system"], f"passwords of about {c['sites'] + c['work']} sites" if c["sites"] + c["work"] else "") if s))
    for x in items("google"):
        if x.get("found"):
            add("google", x["email"], ["email:" + x["email"]], title=x.get("name") or x["email"], sub="Public Google account", url=x.get("maps") or "",
                calendar=bool(x.get("calendar")), reviews=x.get("maps_reviews") or 0, photos=x.get("maps_photos") or 0)
    for x in items("accounts"):
        for a in x.get("accounts", []):
            if a.get("found") is True:
                add("account", a["url"], ["email:" + x["email"]], title=a["site"], url=a["url"], host=_host(a["url"]), info={})
    for x in items("usernames"):
        for s in x.get("sites", []):
            if s.get("found") is True:
                add("account", s["url"], ["user:" + x["username"]], title=s["site"], url=s["url"], host=_host(s["url"]), info=s.get("info") or {}, tags=s.get("tags") or [],
                    sub="; ".join(f"{k}: {v}" for k, v in (s.get("info") or {}).items()))
    from .mailbox import same_email
    users, emails, told = {u.lower(): u for u in t["usernames"]}, {same_email(e): e for e in t["emails"]}, {}
    for x in new(d, t):  # in the dossier once you said it is correct
        if x["mark"] == "me":
            add(x["kind"], x["key"].split("/", 1)[1], x["by"], title=x["title"], sub=x["sub"], links=x["links"])
            for account, _, _ in x["links"]:
                told.setdefault(account, []).append(x["title"])
    for x in items("mailbox"):
        u, by = "https://" + x["host"], _mail_by(x, users, emails)
        if not by:  # the mails went to an address you did not give: do not say it was one of yours
            by = ["name:" + t["name"]] if t["name"] else ["email:" + e for e in t["emails"][:1]]
        if x["sure"] or marks.get("account/" + u):
            f = add("account", u, by, title=x["name"] or x["host"], url=u, host=x["host"], info={}, sub=f"Wrote to you from {x['first'][:4]} to {x['last'][:4]}" + (f"; with {', '.join(told['account/' + u])}" if told.get("account/" + u) else ""))
            f["last"], f["named"] = x["last"], [n.lower() for n in x.get("users", [])]
    ids = _ids(t)
    for x in items("mentions"):
        q = x["query"].lower()
        for y in x.get("results", []):
            m = marks.get(y["url"])
            if m not in ("me", "gone") and (y.get("on") != "yes" or y.get("gone")):
                continue  # not opened, or it does not name you
            also = {a.lower() for a in y.get("also") or []}
            by = [i["id"] for i in ids if i["kind"] != "name" and any(f'"{w}"' in q or w in also for w in (map(str.lower, inc.plate_forms(i["title"])) if i["kind"] == "plate" else [i["title"].lower()]))]
            who = next((i["id"] for i in ids if i["kind"] == "name" and f'"{i["title"].lower()}' in q), "")
            by += [who or "name:" + t["name"]] if who or not by else []
            add("page", y["url"], by, title=y.get("page_title") or y.get("title") or y["url"], sub=y.get("quote") or "", url=y["url"],
                host=_host(y["url"]), date=y.get("date") or "", shows=y.get("shows") or [])
    return list(out.values())


def on_platforms(fs):
    """The platforms your accounts are on, by type. False and removed ones do not count."""
    return platforms.breakdown([f for f in fs if f["kind"] in ("account", "google") and f["mark"] not in ("not", "gone")], _site)


def _ids(t):
    """Your details, the points everything else hangs from."""
    rows = [("name", n) for n in dict.fromkeys([t["name"], *t.get("names", [])]) if n]
    rows += [("email", e) for e in t["emails"]] + [("user", u) for u in t["usernames"]] + [("phone", p) for p in t["phones"]]
    rows += [("domain", x) for x in t.get("domains", [])] + [("plate", x) for x in t.get("plates", [])]
    return [{"id": f"{k}:{v}", "kind": k, "title": v} for k, v in rows]


def _same(accounts):
    """[(found by username, found by email, sure)] on one website. sure: a mail of the website names that username."""
    sites = {}
    for f in accounts:
        if f["host"]:
            sites.setdefault(_site(f["host"]), []).append(f)
    out = []
    for fs in sites.values():
        for a in fs:
            who = {b[5:].lower() for b in a["by"] if b.startswith("user:")}
            for b in fs:
                if who and "named" not in a and a is not b and ("named" in b or not any(x.startswith("user:") for x in b["by"])):
                    if b.get("named") and not who & set(b["named"]):
                        continue  # its mails name another username
                    out.append((a, b, bool(who & set(b.get("named", [])))))
    return out


CAN_GO = ("account", "google", "page")  # a leak or a leaked password cannot be taken back


def mark(keys, value):
    """correct ("me"), a false hit ("not"), it was correct and has been removed ("gone") or not said yet ("")."""
    if value not in ("", "me", "not", "gone"):
        raise files.Bad("Choose correct, false or removed.")
    if value == "gone" and any(k.split("/", 1)[0] not in CAN_GO for k in keys):
        raise files.Bad("What has leaked cannot be removed again.")
    with files._lock:
        d = inc.load()
        pages = {x["url"] for x in inc._rows(d["results"].get("mentions"))}
        what = {f["key"]: f for f in findings(d, inc.targets())}
        known = set(what) | {_key("page", u) for u in pages} | {x["key"] for x in d["removed"].values()} | {k for x in (d["results"].get("mailbox") or {}).get("items", []) for k in ["account/https://" + x["host"]]} | {x["key"] for x in new(d, inc.targets())}
        if not keys or not set(keys) <= known:
            raise files.Bad("That finding is not in the list any more.")
        for key in keys:
            k = key.removeprefix("page/")  # pages were marked before the others, by their address alone
            d["marks"].pop(k, None)
            d["back"].pop(k, None)
            was = d["removed"].pop(k, None)
            letters.marked(d, key, (what.get(key) or was or {}).get("url") or (k if key != k else ""), value == "gone")
            if value:
                d["marks"][k] = value
            if value == "gone":
                f = what.get(key) or {}
                d["removed"][k] = was or {"key": key, "kind": key.split("/", 1)[0], "title": f.get("title") or k.removeprefix("account/"),
                                          "url": f.get("url") or (k if key != k else ""), "by": f.get("by") or [], "time": time.time()}
            if value == "not":
                d["added"] = [a for a in d["added"] if a["url"] != k]
        inc._save(d)


def done(key, yes):
    """A task of the report, ticked or not."""
    with files._lock:
        d = inc.load()
        if key not in {a["key"] for a in report(d)["tasks"]}:
            raise files.Bad("That task is not in the report any more.")
        d.setdefault("done", {}).pop(key, None)
        if yes:
            d["done"][key] = time.time()
        inc._save(d)


# ---------- what is connected to what

def graph(d, t=None):
    """{nodes, edges, more}: the person, their details, the findings, and why two things are connected."""
    t = t or inc.targets()
    all_ = [f for f in findings(d, t) if f["mark"] not in ("not", "gone") and f["kind"] != "password"]
    order = {"username": 0, "address": 0, "stealer": 0, "google": 0, "leak": 1, "account": 2, "page": 3}
    accounts = {f["key"]: f for f in all_ if f["kind"] == "account"}
    pairs = _same(accounts.values())
    named = {k for f in all_ for k, _, _ in f.get("links", [])} | {f["key"] for p in pairs for f in p[:2]}  # what ties your details together goes first
    all_.sort(key=lambda f: (f["mark"] != "me" and f["key"] not in named, order[f["kind"]]))
    rows, more = all_[:160], max(0, len(all_) - 160)
    ids = {i["id"]: i for i in _ids(t)}
    for f in rows:  # details that were changed since the check still show where a finding came from
        for b in f["by"]:
            ids.setdefault(b, {"id": b, "kind": b.split(":", 1)[0], "title": b.split(":", 1)[1]})
    edges = {}

    def link(a, b, why):
        if a != b and (b, a) not in edges:
            edges.setdefault((a, b), why)
    for i in ids:
        link("me", i, "")
    for f in rows:
        for b in f["by"]:
            link(b, f["key"], "")
    # an email and a username that are the same word are likely known to the same people
    for a in ids.values():
        for b in ids.values():
            if a["kind"] == "email" and b["kind"] == "user" and a["title"].split("@")[0].lower() == b["title"].lower():
                link(a["id"], b["id"], "same name before the @")
            if a["kind"] == "email" and b["kind"] == "domain" and a["title"].split("@")[-1] == b["title"]:
                link(a["id"], b["id"], "address at this domain")
    here = {f["key"] for f in rows}
    for f in rows:
        for account, _, why in f.get("links", []):
            if account in here:
                link(f["key"], account, why)
    # a profile found by username and an account found by email on the same website: then both details lead to the profile
    for a, b, sure in pairs:
        if a["key"] in here and b["key"] in here:
            say = f"{b['title']} also knows this address, and its mail names the username" if sure else f"has an account at {_site(a['host'])} too, maybe this one"
            link(b["key"], a["key"], "same account" if sure else "same website, maybe the same account")
            for e in b["by"]:
                if e.startswith("email:") and e not in a["by"]:
                    link(e, a["key"], say)
            for f in rows:
                if f["kind"] == "address" and any(k == b["key"] for k, _, _ in f["links"]):
                    link(f["key"], a["key"], say)
    # the same company in a leak, an account and a page
    sites = {}
    for f in rows:
        if f.get("host"):
            sites.setdefault(_site(f["host"]), []).append(f)
    for host, fs in sites.items():
        for a in fs:
            for b in fs:
                if (a["kind"], b["kind"]) in (("leak", "account"), ("leak", "page")):
                    link(a["key"], b["key"], f"same site, {host}")
    # what a public profile says: another of your details, or the address of another account
    accounts = [f for f in rows if f["kind"] == "account"]
    for f in accounts:
        said = " ".join(str(v) for v in f["info"].values()).lower()
        if not said:
            continue
        for i in ids.values():
            if i["id"] not in f["by"] and len(i["title"]) > 4 and re.search(rf"(?<!\w){re.escape(i['title'].lower())}(?!\w)", said):
                link(i["id"], f["key"], f"the profile at {f['title']} says it")
        for g in accounts:
            u = re.sub(r"^https?://(www\.)?", "", g["url"].lower()).rstrip("/")
            if g is not f and "/" in u and u in said:
                link(f["key"], g["key"], f"the profile at {f['title']} links to it")
    nodes = [{"id": "me", "kind": "me", "title": t["name"] or "You", "mark": "me"}, *({**i, "mark": "me"} for i in ids.values()),
             *({"id": f["key"], **{k: f.get(k, "") for k in ("kind", "title", "sub", "url", "mark", "date", "host")}, "shows": f.get("shows", [])} for f in rows)]
    return {"nodes": nodes, "edges": [{"a": a, "b": b, "why": w} for (a, b), w in edges.items()], "more": more}


# ---------- the report: only what you marked as correct

SECRET = re.compile(r"passw|credential|pin\b|security question|parool", re.I)
MONEY = re.compile(r"card|bank|payment|financ|credit", re.I)
ID = re.compile(r"government|passport|national|social security|licen[cs]e|birth", re.I)


def _day(t):
    return date.fromtimestamp(t).strftime("%d/%m/%Y")


def report(d, t=None):
    """{name, tasks, exposed, findings, unmarked, ...}. A task: {key, level, title, why, steps, url, done}. Level 1 is the most urgent."""
    t = t or inc.targets()
    every = findings(d, t)
    good, ticked = [f for f in every if f["mark"] == "me"], d.get("done") or {}
    tasks, exposed = [], {}

    def task(key, level, title, why, steps, url=""):
        tasks.append({"key": key, "level": level, "title": title, "why": why, "steps": steps, "url": url, "done": ticked.get(key, 0)})

    def shown(what, where):
        rows = exposed.setdefault(what[:1].upper() + what[1:], [])
        if where not in rows:
            rows.append(where)
    for k, x in d["back"].items():
        task("back/" + x["key"], 1, f"{x['title']}: it is back", f"You marked it as removed on {_day(x['removed'])}, but the check on {_day(x['time'])} found it again.",
             ["Open it and look. Some sites need a few days to delete.", "If it is still there, ask again, or mark it Removed again when it is gone."], x["url"])
    for f in good:
        name = f["title"]
        for x in f.get("data", []):
            shown(x, f"{name} leak")
        for x in f.get("shows", []):
            shown(x, f["host"] or name)
        if f["kind"] == "password":
            task(f["key"], 1, f"Change the password of {name}", f["sub"] + ".",
                 ["Make a new password that is used nowhere else.", "Turn on two-step sign-in if the site has it."])
        elif f["kind"] == "leak":
            kinds, site = " ".join(f["data"]), "https://" + f["host"] if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", f["host"]) else ""
            steps = []
            if SECRET.search(kinds):
                steps += [f"Change the password at {name}, and anywhere the same one was used.", "Turn on two-step sign-in."]
            if MONEY.search(kinds):
                steps.append("Look through your bank statements. Ask the bank for a new card if a full card number leaked.")
            if ID.search(kinds):
                steps.append("Be careful with calls and letters that know these details about you.")
            urgent = bool(steps)
            steps += ["Do not trust messages that say they come from this company.", "If you do not use the account, delete it."]
            task(f["key"], 1 if urgent else 3, f"{name}: act on the leak" + (f" of {f['date'][:4]}" if f["date"][:4].isdigit() else ""),
                 "Leaked: " + (f["sub"] or "not known") + ".", steps, site)
        elif f["kind"] == "stealer":
            when = f" on {'/'.join(reversed(f['date'].split('-')))}" if re.fullmatch(r"\d{4}-\d\d-\d\d", f["date"]) else ""
            shown("saved passwords and sign-ins", f"computer {name}")
            task(f["key"], 1, f"A virus copied the passwords of the computer {name}", f"It was infected{when} ({f['sub']}). {f['by'][0].split(':', 1)[1]} was among the sign-ins it took.",
                 ["Find out which computer it was. Do all of this on another, clean device.", "Reinstall that computer if it is still in use. A virus scan alone can miss it.",
                  "Change every password that was saved on it: email and bank first.", "Sign out everywhere in your email, Google and social accounts. A stolen sign-in works without the password.",
                  "Turn on two-step sign-in."])
        elif f["kind"] == "google":
            if f["calendar"]:
                task(f["key"] + "/calendar", 1, "Make the Google calendar private", "Anyone can see it.",
                     ["Open Google Calendar's settings and turn off “Make available to public”."], "https://calendar.google.com/calendar/r/settings")
            if f["reviews"] or f["photos"]:
                task(f["key"] + "/maps", 2, "Hide or clean up the Google Maps reviews", f"{f['reviews']} reviews and {f['photos']} photos show where you have been.",
                     ["In Google Maps, open your contributions and delete what you do not want seen.", "Or restrict your profile in Maps' settings."], f["url"])
            task(f["key"], 3, "Check what the Google account shows", f"{f['by'][0].split(':', 1)[1]} leads to “{name}”.",
                 ["Choose what others see: name, picture, birthday."], "https://myaccount.google.com/profile")
        elif f["kind"] == "account" and f.get("last"):
            old = f["last"] < date.fromtimestamp(time.time() - 2 * 365 * 86400).isoformat()
            task(f["key"], 2 if old else 3, f"{name}: delete the account if you do not use it", f"Its last mail to you is from {'/'.join(reversed(f['last'].split('-')))}." + (" You may have forgotten it." if old else ""),
                 ["Sign in and delete the account in its settings. Use “forgot password” if you need to.", "If that is not possible, send the deletion letter in Incognito."], f["url"])
        elif f["kind"] == "account":
            task(f["key"], 3, f"{name}: keep it private or delete it", "The account can be found with " + _by(f) + ".",
                 ["If you use it, check what strangers can see.", "If you do not, delete the account."], f["url"])
        elif f["kind"] == "page":
            private = [x for x in f["shows"]]
            task(f["key"], 1 if {"national ID number", "date of birth", "home address"} & set(private) else 2 if private else 3,
                 f"{f['host']}: {'have your details removed' if private else 'decide if this page may stay'}",
                 f"“{name}”" + (f" shows your {', '.join(private)}." if private else " names you."),
                 ["Ask the site to remove it. The removal letter in Incognito can be used.",
                  "If it does not help, ask Google and Bing to stop showing it for your name. The request is ready under “Remove from search results”."], f["url"])
    for b in letters.firms():
        key, about = ("ask/" if b.get("own") else "broker/") + b["id"], f"{b['kind']}, {b['where']}."
        if b["status"] == "found":
            task(key, 1, f"{b['name']}: ask them to delete your data", about + " Your data is there.",
                 ["Send the removal letter, or use their form.", "Say in Incognito that you sent it. The month they have is counted from then."], b["removal"] or b["site"])
        elif b["status"] == "asked" and b["late"] and b["next"] == "remind":
            task(key + "/late", 1, f"{b['name']}: no answer in time, send a reminder", f"An answer was due on {_day(b['due'])}.",
                 ["Send the reminder. It is ready in Incognito.", f"If nothing comes in {letters.PATIENCE} days, you can complain."], b["site"])
        elif b["status"] == "asked" and (b["late"] or b.get("refused") and b["next"]):
            title, why = ("no answer to the reminder", f"The time in the reminder ended on {_day(b['due'])}.") if not b.get("engine") else ("your request was refused", "They keep showing the pages for your name.") if b.get("refused") else ("no answer in time", f"An answer was due on {_day(b['due'])}.")
            task(key + "/complain", 2 if b.get("refused") else 1, f"{b['name']}: {title}, you can complain", why,
                 ["Open the complaint in Incognito and copy it.", "Send it with the Data Protection Inspectorate's form, signed digitally, with your letters attached."], letters.COMPLAIN)
        elif b["status"] == "asked" and b["due"]:
            task(key + "/wait", 3, f"{b['name']}: wait for the answer", f"It is due on {_day(b['due'])}.", ["Incognito tells you when the time is over."], b["site"])
    waits = {b.get("copy") for b in letters.asks() if b["status"] == "asked"}
    for x in inc.old_copies(d):
        if x["url"] not in waits:
            task("copy/" + x["url"], 2, f"{x['title']}: old copies are still in the Internet Archive", f"You marked the page as removed, but copies from {x['first'][:4]} to {x['last'][:4]} can be opened by anyone.",
                 ["Look at the copy: does it show your details?", "Send the letter to the Internet Archive. It looks at every request and promises nothing beforehand."], x["link"])
    home = [] if inc._person.get() else [*household.tasks(), *company.tasks()]  # the home belongs to everyone; its tasks are in your own report
    for a in home:
        task(a["key"], a["level"], a["title"], a["why"], a["steps"], a["url"])
    tasks.sort(key=lambda a: (bool(a["done"]), a["level"]))
    more = details()
    return {"name": t["name"], "photo": more["photo"], "born": more["born"], "nationality": more["nationality"], "time": time.time(),
            "checked": max((r.get("time", 0) for r in d["results"].values()), default=0), "tasks": tasks,
            "removed": sorted(d["removed"].values(), key=lambda x: -x["time"]), "exposed": sorted(([k, v] for k, v in exposed.items()), key=lambda x: -len(x[1])), "findings": good,
            "unmarked": sum(1 for f in every if not f["mark"]), "false": sum(1 for f in every if f["mark"] == "not")}


def _by(f):
    names = {"email": "the email", "user": "the username", "phone": "the phone number", "domain": "the domain", "plate": "the number plate", "name": "the name"}
    return " and ".join(f"{names[k]} {v}" for k, v in (b.split(":", 1) for b in f["by"][:3])) or "a search"


LEVELS = {1: "Do now", 2: "Do soon", 3: "Look through"}
KINDS = {"stealer": "Infected computers", "password": "Leaked passwords", "leak": "Leaks", "google": "Google accounts", "username": "Usernames found", "address": "Email addresses found", "account": "Accounts", "page": "Pages"}
ONE = {"stealer": "infected computer", "password": "leaked password", "leak": "leak", "google": "Google account", "username": "username found", "address": "email address found", "account": "account", "page": "page"}


def _short(t, n):
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def make(d):
    """The report as an A4 PDF, for printing: tasks have a box to tick, and addresses are written out as well as linked."""
    r, g = report(d), graph(d)
    p = pdf.Doc(format="A4")
    p.words, p.number = {"page": "Page"}, f"Digital footprint: {r['name']}"
    pdf.fonts(p)
    p.set_auto_page_break(False)
    p.set_margins(0, 0, 0)
    p.c_margin = 0
    p.set_title(p.number)
    left, width, y = 18, 174, 0.0
    colors = {1: (184, 40, 40), 2: (170, 105, 0), 3: (70, 90, 120)}

    def lines(text, w, style, size):
        p.set_font("main", style, size)
        return p.multi_cell(w, 5, pdf.clean(text), dry_run=True, output="LINES") or [""]

    def room(h):
        nonlocal y
        if y + h > 278:
            p.add_page()
            y = 18

    def text(s, style="", size=10, x=left, w=None, color=pdf.INK, link="", gap=0.0):
        nonlocal y
        h = size * 0.48
        for part in lines(s, w or left + width - x, style, size):
            room(h)
            p.set_font("main", style, size)
            p.set_text_color(*color)
            p.set_xy(x, y)
            p.cell(w or left + width - x, h, part, link=link)
            y += h
        y += gap

    def head(s):
        nonlocal y
        y += 5
        room(24)  # never a heading alone at the bottom
        text(s, "B", 14)
        p.set_draw_color(*pdf.LINE)
        p.line(left, y + 1, left + width, y + 1)
        y += 4

    p.add_page()
    y = 18
    side = 0
    if r["photo"]:
        p.image(io.BytesIO(base64.b64decode(r["photo"].split(",", 1)[1])), x=left + width - 28, y=18, w=28, h=28, keep_aspect_ratio=True)
        side = 34
    text("Digital footprint report", "", 11, color=(110, 110, 110), w=width - side)
    text(r["name"] or "No name", "B", 22, w=width - side, gap=1)
    born = "/".join(reversed(r["born"].split("-"))) if r["born"] else ""
    text("   ".join(x for x in (f"Born {born}" if born else "", r["nationality"], f"Report made {_day(r['time'])}",
                                f"Last check {_day(r['checked'])}" if r["checked"] else "") if x), "", 10, w=width - side)
    if side:
        y = max(y, 48)
    count = {k: sum(1 for f in r["findings"] if f["kind"] == k) for k in KINDS}
    left_to_do = [a for a in r["tasks"] if not a["done"]]
    y += 3
    text(f"{len(r['findings'])} confirmed findings: " + (", ".join(f"{n} {KINDS[k][0].lower() + KINDS[k][1:] if n > 1 else ONE[k]}" for k, n in count.items() if n) or "none") +
         f". {len(left_to_do)} things to do, {sum(1 for a in left_to_do if a['level'] == 1)} of them now.", "B", 10.5)
    text("Only findings marked as correct are in this report." + (f" {r['unmarked']} more are not looked at yet." if r["unmarked"] else ""), "", 9, color=(110, 110, 110))

    if r["tasks"]:
        head("What to do")
    for lv in (1, 2, 3):
        rows = [a for a in r["tasks"] if a["level"] == lv]
        if rows:
            room(48)  # with its first task
            y += 1
            text(LEVELS[lv], "B", 11.5, color=colors[lv], gap=1)
        for a in rows:
            need = sum(len(lines(s, width - 8, "", 9.5)) for s in (a["why"], *a["steps"])) * 4.6 + 12
            room(min(need, 90))
            p.set_draw_color(*colors[lv])
            p.rect(left, y + 0.5, 4, 4)
            if a["done"]:
                p.line(left + 0.8, y + 2.5, left + 1.8, y + 3.7)
                p.line(left + 1.8, y + 3.7, left + 3.4, y + 1.2)
            text(a["title"] + (f"   (done {_day(a['done'])})" if a["done"] else ""), "B", 10.5, x=left + 8)
            text(_short(a["why"], 400), "", 9.5, x=left + 8)
            if not a["done"]:
                for s in a["steps"]:
                    text("– " + s, "", 9.5, x=left + 8)
            if a["url"]:
                text(_short(a["url"], 110), "", 8.5, x=left + 8, color=(17, 85, 204), link=a["url"])
            y += 2.5

    if r["exposed"]:
        head("What others can find out")
        for what, where in r["exposed"][:30]:
            text(what, "B", 10)
            text(", ".join(where[:12]) + (f" and {len(where) - 12} more" if len(where) > 12 else ""), "", 9.5, gap=1.5)

    on = on_platforms(r["findings"])
    if on["count"]:
        head(f"Where the accounts are ({on['count']} {'platform' if on['count'] == 1 else 'platforms'})")
        for k in on["types"]:
            text(f"{k['name']} ({len(k['platforms'])})", "B", 10)
            text(", ".join(x["name"] for x in k["platforms"][:60]) + (f" and {len(k['platforms']) - 60} more" if len(k["platforms"]) > 60 else ""), "", 9.5, gap=1.5)

    home = household.load() if not inc._person.get() else {"scan": None, "devices": []}
    if home["scan"] or home["devices"]:
        head("Home network and devices")
    if home["scan"]:
        near, w = household.rows(home), home["scan"].get("wifi") or {}
        text(f"{len(near)} devices on the network on {_day(home['scan']['time'])}" + (f", Wi-Fi {w['name']} ({w['security'] or 'no password'})" if w.get("name") else ""), "B", 10, gap=0.5)
        for x in near[:80]:
            text(_short(x["label"], 70) + ("" if x["known"] or x["router"] else "  (not confirmed)"), "", 10, x=left + 4)
            text(_short("  ".join(s for s in (x["ip"], x["mac"], "open: " + ", ".join(f"{o['name']} ({o['port']})" for o in x["doors"]) if x["doors"] else "") if s), 220), "", 8.5, x=left + 4, color=(110, 110, 110), gap=0.7)
    if home["devices"]:
        y += 1.5
        text(f"Smart home devices ({len(home['devices'])})", "B", 10, gap=0.5)
        for x in home["devices"]:
            f = home["flaws"].get(x["id"])
            hot = sum(1 for i in f["items"] if i["attacked"]) if f else 0
            say = "not checked for flaws" if not f else f"no known flaws listed on {_day(f['time'])}" if not f["items"] else f"known flaws: {len(f['items'])}" + (f", used in attacks: {hot}" if hot else "")
            text(_short(f"{x['name']}: {say}", 160), "", 10, x=left + 4)

    names = {n["id"]: _short(n["title"], 60) + {"leak": " (leak)", "account": " (account)"}.get(n["kind"], "") for n in g["nodes"]}
    good = {f["key"]: f for f in r["findings"]}
    ids = [n for n in g["nodes"] if n["kind"] in ("name", "email", "user", "phone", "domain", "plate")]
    rows = [(i, [good[e["b"]] for e in g["edges"] if e["a"] == i["id"] and e["b"] in good and "maybe" not in e["why"]]) for i in ids]
    if any(fs for _, fs in rows):
        head("What each detail leads to")
        for i, fs in rows:
            if fs:
                text(i["title"], "B", 10)
                for k, label in KINDS.items():
                    some = [f["host"] if k == "page" and f["host"] else f["title"] for f in fs if f["kind"] == k]
                    some = list(dict.fromkeys(some))
                    if some:
                        text(f"{label}: {', '.join(some[:25])}" + (f" and {len(some) - 25} more" if len(some) > 25 else ""), "", 9.5, x=left + 4)
                y += 1.5
    sure = {"me", *(i["id"] for i in ids), *good}
    ties = [e for e in g["edges"] if e["why"] and e["a"] in sure and e["b"] in sure]
    if ties:
        head("Connections")
        for e in ties[:60]:
            text(f"{names[e['a']]}  –  {names[e['b']]}: {e['why']}", "", 9.5)

    if r["findings"]:
        head("All confirmed findings")
    for k, label in KINDS.items():
        rows = [f for f in r["findings"] if f["kind"] == k]
        if rows:
            room(16)
            text(f"{label} ({len(rows)})", "B", 11, gap=0.5)
        for f in rows:
            room(14)
            when = "/".join(reversed(f["date"].split("-"))) if re.fullmatch(r"\d{4}-\d\d-\d\d", f.get("date", "")) else f.get("date", "")
            text(_short(f["title"], 160) + (f"  ({when})" if when else ""), "", 10, x=left + 4)
            if f["sub"]:
                text(_short(f["sub"], 220), "", 8.5, x=left + 4, color=(110, 110, 110))
            if f["url"]:
                text(_short(f["url"], 110), "", 8.5, x=left + 4, color=(17, 85, 204), link=f["url"])
            y += 1
        y += 1.5
    if r["removed"]:
        head(f"Removed ({len(r['removed'])})")
        for x in r["removed"][:150]:
            text(_short(x["title"], 140) + f"  ({_day(x['time'])})", "", 10, x=left + 4)
            if x["url"]:
                text(_short(x["url"], 110), "", 8.5, x=left + 4, color=(110, 110, 110), gap=0.7)
    return bytes(p.output())


def notices(now):
    """For the bell: something you marked as removed was found again, for you and the family."""
    out = []
    for pid, who in [("", ""), *((m["id"], m["name"]) for m in inc.family())]:
        with inc.person(pid):
            for k, x in inc.load()["back"].items():
                if 0 <= now.timestamp() - x["time"] < 7 * 86400:
                    out.append({"key": f"back:{pid}:{k}:{x['time']:.0f}", "at": datetime.fromtimestamp(x["time"]), "title": f"↩️ Found again: {_short(x['title'], 80)}" + (f" ({who})" if who else ""),
                                "text": f"You marked it as removed on {_day(x['removed'])}, but the last check found it. Look at it in Incognito.",
                                "kind": "back", "tab": "incognito", "ref": ""})
    return out
