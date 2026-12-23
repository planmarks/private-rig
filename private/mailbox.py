"""Forgotten accounts: which websites have written to you. The browser reads the mailbox file and sends a list of senders here
(website, dates, how many, and what kind of mail), and the text of a few mails about each account, so you can read what they say.
Passwords and the secret parts of links are taken out before anything is saved. Nothing leaves this computer.
"""
import json
import re
import time

from . import business as biz
from . import files
from . import incognito as inc

# people write from these, so mail from them says nothing about an account
PEOPLE = set("""gmail.com googlemail.com outlook.com hotmail.com live.com msn.com yahoo.com ymail.com icloud.com me.com mac.com aol.com gmx.com gmx.de gmx.net web.de
 proton.me protonmail.com pm.me tutanota.com fastmail.com mail.com zoho.com yandex.ru yandex.com ya.ru mail.ru bk.ru list.ru inbox.ru rambler.ru inbox.lv one.lv
 hot.ee mail.ee online.ee neti.ee infonet.ee solo.ee suhtlus.ee t-online.de orange.fr free.fr laposte.net libero.it seznam.cz wp.pl o2.pl""".split())
WHY = {"welcome": "a welcome mail", "confirm": "a request to confirm your email", "reset": "a password mail", "login": "a sign-in notice", "order": "an order or a bill"}
SURE = {"welcome", "confirm", "reset", "login"}  # an order can be made without an account


KEEP = 4  # mails for each website
RANK = list(WHY)
URL = re.compile(r"https?://[^\s<>\"'\])]+", re.I)
WORD = r"(?:pass ?word|pass ?code|parool|salas[oõ]na|пароль|passwort|kennwort|salasana|lösenord|mot de passe)"
PASSWORD = re.compile(rf"(\b{WORD}\b[^\S\n]*(?:(?:is|on|ist|är|est)\b)?[^\S\n]*[:=][^\S\n]*\n{{0,2}}[^\S\n]*)(?!https?://)(\S+)(?=[^\S\n]*(?:\n|$|\||[,;]))|(\b{WORD}\b[^\S\n]*(?:(?:is|on|ist|är|est)\b[^\S\n]*:?|[:=])[^\S\n]*)(?!https?://)(?=\S*\d)(\S+)", re.I)

# where a mail says your username. You decide if it is right, so a wrong guess costs one click
NAME = r"[\"'“”„«*]{0,2}@?([A-Za-z0-9_][A-Za-z0-9._-]{1,39})(?![\w@-]|\.\w)"
LABEL = r"(?:user[ -]?name|user[ -]?id|log-?in(?: name)?|nick ?name|screen ?name|kasutajanimi|kasutajanimeks|kasutajatunnus|имя пользователя|логин|никнейм|benutzername|käyttäjätunnus|käyttäjänimi|användarnamn|nom d[’']utilisateur|identifiant)"
SAID = re.compile(rf"\b{LABEL}\b[^\S\n]*(?:(?:(?:is|on|ist|är|est)\b)?[^\S\n]*[:=][^\S\n]*\n{{0,2}}[^\S\n]*|(?:is|on|ist|är|est)\b[^\S\n]*){NAME}", re.I)
HELLO = re.compile(rf"^[^\S\n]*(?:hi|hello|hey|dear|welcome|tere|tere tulemast|привет|здравствуйте|hallo|moi|hei|hej|bonjour)[^\S\n]*,?[^\S\n]+{NAME}[^\S\n]*[,!.:]*[^\S\n]*$", re.I | re.M)
PROFILE = re.compile(r"/(?:u|user|users|profile|profiles|member|members|people)/@?([A-Za-z0-9._-]{2,40})(?=[/?#]|$)|^https?://[^/]+/@([A-Za-z0-9._-]{2,40})(?=[/?#]|$)", re.I)
QUERY = re.compile(r"[?&](?:username|login|nick|nickname)=([A-Za-z0-9._-]{2,40})(?=[&#]|$)", re.I)
NOT_NAMES = set("""a an and the you your yours is are was not no now or if to for in on of at it this that there here all everyone everybody friend friends team again back
 aboard home member members user users username customer client sir madam reader subscriber guest admin player gamer traveler traveller shopper valued new account accounts
 required needed incorrect invalid wrong missing available taken case same with has have will can must should please click below above http https www mail email password login
 signin signup sign register registration verify verification confirm confirmation activate activation settings edit view profile index home help support unsubscribe reset
 logout preferences notifications me my kasutaja klient sõber kõik kõigile taas tagasi""".split())


def usernames(text, host, person):
    """The usernames a mail of this website names. person: the words of your own name, which are no usernames."""
    found = {}

    def add(name, sure=True):
        name = name.strip("._-") if not name.startswith("_") else name.rstrip(".-")
        low = name.lower()
        if len(name) < 2 or low in NOT_NAMES or not re.search(r"[a-z]", low):
            return
        if len(name) >= 16 and sum(ch.isdigit() for ch in name) >= 4 or re.fullmatch(r"[0-9a-f]{12,}", low):
            return  # a code, not a name
        if not sure and (low in person or not (re.search(r"[0-9_]", name) or name == low)):
            return  # "Hi Anna," is a first name
        found.setdefault(low, name)
    plain = URL.sub(" ", text)
    for m in SAID.finditer(plain):
        add(m[1])
    for m in HELLO.finditer(plain):
        add(m[1], False)
    for u in URL.findall(text):
        h = re.match(r"https?://([^/:?#]+)", u, re.I)
        if h and site(h[1].lower()) == host:
            for m in (PROFILE.search(u), QUERY.search(u)):
                if m:
                    add(m[1] or m[2] if m.re is PROFILE else m[1])
    return list(found.values())[:5]


EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?:[a-z0-9-]{1,63}\.){1,5}[a-z]{2,24}(?![\w-])", re.I)
ABOUT = re.compile(r"mail|log-?in|user|account|regist|address|konto|aadress|kasutaja|почт|логин|аккаунт", re.I)
SHARED = set("noreply no-reply donotreply do-not-reply support info help helpdesk contact admin privacy abuse sales hello service team security postmaster webmaster newsletter legal billing press klienditugi".split())


def same_email(e):
    """One address can be written in several ways: kim.tamm+shop@googlemail.com is kimtamm@gmail.com."""
    name, _, host = e.lower().partition("@")
    name = name.split("+")[0] or name
    return name.replace(".", "") + "@gmail.com" if host in ("gmail.com", "googlemail.com") else f"{name}@{host}"


def addresses(text, to, host):
    """The email addresses an account mail was sent to, or says the account has. The website's own ones are left out."""
    out = [e.lower() for e in to if EMAIL.fullmatch(e) and site(e.split("@")[1].lower()) != host]
    plain = URL.sub(" ", text)
    for m in EMAIL.finditer(plain):
        e = m[0].lower().strip(".-")
        if e.split("@")[0] not in SHARED and site(e.split("@")[1]) != host and ABOUT.search(re.split(r"[.!?]\s", plain[max(0, m.start() - 50):m.start()])[-1]):
            out.append(e)
    return list({same_email(e): e for e in reversed(out)}.values())[::-1][:5]


def _link(m):
    """A link as text: where it goes stays, what could sign somebody in does not."""
    u = re.match(r"(https?://[^/?#]*)([^?#]*)(.*)", m[0], re.I | re.S)
    parts, cut = [], bool(u[3])
    for p in u[2].split("/"):
        if len(p) > 24 or len(p) > 9 and sum(ch.isdigit() for ch in p) > 2:
            cut = True
            break
        parts.append(p)
    return (u[1].rsplit("@", 1)[-1] if "@" in u[1] else u[1]) + "/".join(parts) + ("…" if cut else "")


def clean(text):
    """What is safe to keep of a mail."""
    text = PASSWORD.sub(lambda m: (m[1] or m[3]) + "••••••", URL.sub(_link, text))
    return re.sub(r"\n{3,}", "\n\n", "".join(ch for ch in text if ch == "\n" or ch.isprintable())).strip()


def site(host):
    from .dossier import _site
    return _site(host)


def own():
    """Your own domains: mail from them is from yourself or your colleagues."""
    from . import company
    return {site(d) for d in company.domains()} if not inc._person.get() else set()


def _boxes(was, total, name, size, owner):
    """The mailboxes read so far. The same file again takes the place of its first reading."""
    rows = was.get("boxes") or ([{"name": "", "size": 0, "owner": "", "mails": was["mails"], "time": was["time"]}] if was.get("mails") else [])
    new = {"name": biz.line(name, 120), "size": size, "owner": owner if EMAIL.fullmatch(owner) else "", "mails": total, "time": time.time()}
    return [x for x in rows if (x["name"], x["size"]) != (new["name"], size) and not (not x["name"] and x["mails"] == total)][-49:] + [new]


def add(rows, total, name="", size=0, owner=""):
    """Adds what one mailbox showed to the list. Reading the same mailbox twice changes nothing."""
    mine, emails = own(), inc.targets()["emails"]
    with files._lock:
        d = inc.load()
        old = {x["host"]: x for x in (d["results"].get("mailbox") or {}).get("items", [])}
        seen = {}
        for r in rows:
            host = site(r["host"].lower().strip("."))
            if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host) or host in PEOPLE or host in mine:
                continue
            x = seen.setdefault(host, {"host": host, "name": "", "first": r["first"], "last": r["last"], "n": 0, "why": [], "emails": [], "most": 0})
            if r["n"] > x["most"]:  # several senders of one company: the name of the busiest one
                x["most"], x["name"] = r["n"], biz.line(r["name"], 60)
            x["n"] += r["n"]
            x["first"], x["last"] = min(x["first"], r["first"]), max(x["last"], r["last"])
            x["why"] = [w for w in WHY if w in {*x["why"], *r["why"]}]
            x["emails"] = list(dict.fromkeys([*x["emails"], *(e for e in r["to"] if e in emails)]))[:10]
        for host, x in seen.items():
            x.pop("most")
            o = old.get(host)
            if o:
                x.update(first=min(o["first"], x["first"]), last=max(o["last"], x["last"]), n=max(o["n"], x["n"]), name=x["name"] or o["name"],
                         why=[w for w in WHY if w in {*x["why"], *o["why"]}], emails=list(dict.fromkeys([*o["emails"], *x["emails"]]))[:10])
                x.update({k: o[k] for k in ("users", "sent", "kept") if o.get(k)})
            x["sure"] = bool(SURE & set(x["why"]))
            old[host] = x
        items = sorted(old.values(), key=lambda x: (not x["sure"], x["last"]))[:3000]
        boxes = _boxes(d["results"].get("mailbox") or {}, total, name, size, owner)
        d["results"]["mailbox"] = {"time": time.time(), "mails": sum(x["mails"] for x in boxes), "boxes": boxes, "items": items}
        inc._save(d)
    return {"sites": len(seen), "sure": sum(1 for x in items if x["sure"])}


def _file():
    p = inc._person.get()
    return files.ROOT / "me" / (f".incognito-mails-{p}.json" if p else ".incognito-mails.json")


def keep(rows):
    """The mails about your accounts, a few for each website: the welcome and the confirmation first."""
    t = inc.targets()
    person = {w for n in [t["name"], *t.get("names", [])] for w in re.findall(r"\w+", n.lower())}
    with files._lock:
        d, all_ = inc.load(), biz._load(_file(), {})
        items = {x["host"]: x for x in (d["results"].get("mailbox") or {}).get("items", []) if x["sure"]}
        for r in rows:
            host = site(r["host"].lower().strip("."))
            x = items.get(host)
            if not x:
                continue
            users = {u.lower(): u for u in [*x.get("users", []), *usernames(r["subject"] + "\n" + r["text"], host, person)]}
            if users:
                x["users"] = list(users.values())[:8]
            sent = {same_email(e): e for e in [*x.get("sent", []), *addresses(r["subject"] + "\n" + r["text"], r["to"], host)]}
            if sent:
                x["sent"] = list(sent.values())[:8]
            m = {"date": r["date"], "kind": r["kind"], "sender": biz.line(r["sender"], 200), "subject": biz.line(clean(r["subject"]), 300), "text": clean(r["text"])[:4000]}
            same = {(y["date"], y["subject"], y["kind"]): y for y in [*all_.get(host, []), m]}
            all_[host] = sorted(same.values(), key=lambda y: (RANK.index(y["kind"]), y["date"]))[:KEEP]
            x["kept"] = len(all_[host])
        biz._write(_file(), json.dumps(all_, ensure_ascii=False))
        inc._save(d)
    yours = {same_email(e) for e in t["emails"]}
    return {"users": len({u.lower() for x in items.values() for u in x.get("users", [])} - {u.lower() for u in t["usernames"]}),
            "emails": len({same_email(e) for x in items.values() for e in x.get("sent", [])} - yours)}


def read(host):
    rows = biz._load(_file(), {}).get(host)
    if not rows:
        raise files.Bad("There are no saved mails of this website. Read the mailbox again.")
    return rows


def clear():
    with files._lock:
        d = inc.load()
        _file().unlink(missing_ok=True)
        d["results"].pop("mailbox", None)
        inc._save(d)
