"""Forgotten accounts: which websites have written to you. The browser reads the mailbox file and sends only a list of senders
here (website, dates, how many, and what kind of mail). The mails themselves are never saved or sent anywhere.
"""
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


def site(host):
    from .dossier import _site
    return _site(host)


def own():
    """Your own domains: mail from them is from yourself or your colleagues."""
    from . import company
    return {site(d) for d in company.domains()} if not inc._person.get() else set()


def add(rows, total):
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
            x["sure"] = bool(SURE & set(x["why"]))
            old[host] = x
        items = sorted(old.values(), key=lambda x: (not x["sure"], x["last"]))[:3000]
        d["results"]["mailbox"] = {"time": time.time(), "mails": total, "items": items}
        inc._save(d)
    return {"sites": len(seen), "sure": sum(1 for x in items if x["sure"])}


def clear():
    with files._lock:
        d = inc.load()
        d["results"].pop("mailbox", None)
        inc._save(d)
