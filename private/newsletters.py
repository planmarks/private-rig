"""Newsletters and other mail with an unsubscribe link, found while the browser reads the mailbox file. You tag each one Keep or Unwanted.

Three ways out, as the sender offers them:
auto: the sender takes a "one-click" request (RFC 8058, the same as the button in Gmail). The online helper sends it, when you press the button.
page: a page of the sender that you open and confirm yourself.
mail: a mail that you send yourself.
The links hold a code that belongs to you, so they are kept in a hidden file and only sent to the sender they came from.
"""
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import business as biz
from . import files
from . import incognito as inc
from .mailbox import EMAIL

MOST = 10_000
PATIENCE = 10  # days a sender gets to stop


def _file():
    p = inc._person.get()
    return files.ROOT / "me" / (f".incognito-subs-{p}.json" if p else ".incognito-subs.json")


def web(u, kinds=("https", "http")):
    """The address if it is a normal web address, else nothing."""
    try:
        x = urlsplit(u)
        ok = x.scheme.lower() in kinds and x.hostname and "." in x.hostname and not x.username and not x.password and x.port in (None, 80, 443)
    except ValueError:
        return ""
    return u if ok and u.isprintable() and not re.search(r"[\s<>\"\\]", u) else ""


def mailto(u):
    """A mail that asks to stop, with nothing else in it than the address, the subject and the text the sender wants."""
    if not u.lower().startswith("mailto:"):
        return ""
    to, _, q = u[7:].partition("?")
    to, q = unquote(to).strip(), {k.lower(): v[0] for k, v in parse_qs(q).items()}
    if not EMAIL.fullmatch(to):
        return ""
    body = biz.line(q.get("body"), 500)
    return f"mailto:{quote(to, safe='@+')}?subject={quote(biz.line(q.get('subject'), 300) or 'unsubscribe')}" + (f"&body={quote(body)}" if body else "")


def add(rows):
    """What one mailbox showed. Tags stay, and the newest link of a sender counts, because old ones stop working."""
    with files._lock:
        all_ = biz._load(_file(), {})
        for r in rows:
            sender = r["sender"].lower()
            ways = {"post": web(r["post"], ("https",)), "link": web(r["link"]), "mail": mailto(r["mail"])}
            if not EMAIL.fullmatch(sender) or not any(ways.values()):
                continue
            to = r["to"].lower() if EMAIL.fullmatch(r["to"]) else ""
            k = hashlib.sha256(f"{sender}|{to}".encode()).hexdigest()[:16]
            o = all_.get(k)
            x = {"sender": sender, "to": to, "name": biz.line(r["name"], 80), "subject": biz.line(r["subject"], 200), "n": r["n"], "first": r["first"], "last": r["last"],
                 "at": r["at"], "forged": r["forged"], **ways}
            if o:
                if o["at"] > x["at"]:
                    x.update({f: o[f] for f in ("at", "forged", *ways)})
                if o["last"] > x["last"]:
                    x.update({f: o[f] for f in ("last", "name", "subject")})
                x.update(n=max(o["n"], x["n"]), first=min(o["first"], x["first"]))
                x.update({f: o[f] for f in ("tag", "done", "how") if o.get(f)})
                if o.get("fail") and o["at"] >= x["at"]:  # a newer link may work
                    x["fail"] = o["fail"]
            all_[k] = x
        if len(all_) > MOST:
            all_ = dict(sorted(all_.items(), key=lambda t: (bool(t[1].get("tag")), t[1]["last"]), reverse=True)[:MOST])
        biz._write(_file(), json.dumps(all_, ensure_ascii=False))
    return {"subs": len(all_)}


def _again(x):
    """Did they write after they had time to stop?"""
    return bool(x.get("done")) and x["last"] > date.fromtimestamp(x["done"] + PATIENCE * 86400).isoformat()


def _way(x):
    return "auto" if x["post"] and not x["forged"] and not x.get("fail") else "page" if x["link"] or x["post"] else "mail"


def state():
    out = []
    for k, x in biz._load(_file(), {}).items():
        way, again = _way(x), _again(x)
        link = x["link"] or x["post"]
        out.append({"id": k, **{f: x[f] for f in ("sender", "to", "name", "subject", "n", "first", "last", "forged")}, "tag": x.get("tag", ""), "way": way, "link": link if way != "auto" else "", "mail": x["mail"],
                    "goes": (urlsplit(link).hostname or "").removeprefix("www.") if link else "", "done": 0 if again else x.get("done", 0), "how": x.get("how", ""), "again": again, "fail": x.get("fail", "")})
    return {"items": sorted(out, key=lambda x: (-x["n"], x["sender"], x["to"]))}


def counts():
    """For the statistics. unwanted: still to leave; done: left, and they have not written again since."""
    n = {"total": 0, "keep": 0, "unwanted": 0, "done": 0, "open": 0}
    for x in biz._load(_file(), {}).values():
        n["total"] += 1
        n["done" if x.get("tag") == "unwanted" and x.get("done") and not _again(x) else x.get("tag") or "open"] += 1
    return n


def _change(ids, fn):
    with files._lock:
        all_ = biz._load(_file(), {})
        if not ids or not set(ids) <= set(all_):
            raise files.Bad("That subscription is not in the list any more.")
        for k in ids:
            fn(all_[k])
        biz._write(_file(), json.dumps(all_, ensure_ascii=False))


def tag(ids, value):
    if value not in ("", "keep", "unwanted"):
        raise files.Bad("Choose Keep or Unwanted.")

    def one(x):
        x.pop("tag", None)
        if value:
            x["tag"] = value
    _change(ids, one)


def done(ids, yes):
    """You unsubscribed on their page or by mail, or take that back."""
    def one(x):
        x.pop("done", None)
        x.pop("how", None)
        if yes:
            x.update(tag="unwanted", done=time.time(), how=_way(x) if _way(x) != "auto" else "page")
    _change(ids, one)


def leave(ids):
    """Sends the one-click request for each. Never for one that is not tagged Unwanted. {id: "" or why it did not work}"""
    all_ = biz._load(_file(), {})
    if not ids or not all(k in all_ and all_[k].get("tag") == "unwanted" for k in ids):
        raise files.Bad("Tag it Unwanted first.")
    todo = [k for k in dict.fromkeys(ids) if _way(all_[k]) == "auto" and (not all_[k].get("done") or _again(all_[k]))]
    if not todo:
        return {}

    def ask(k):
        try:
            return k, inc.call("/unsubscribe", {"url": all_[k]["post"]}, 60)["why"]
        except (files.Bad, inc.Off) as e:
            return k, e
    with ThreadPoolExecutor(5) as pool:
        got = dict(pool.map(ask, todo))
    said = {k: v for k, v in got.items() if isinstance(v, str)}
    if said:
        def one(k, x):
            x.pop("fail", None)
            if said[k]:
                x["fail"] = biz.line(said[k], 200)
            else:
                x.update(done=time.time(), how="auto")
        with files._lock:
            now = biz._load(_file(), {})
            for k in said:
                if k in now:
                    one(k, now[k])
            biz._write(_file(), json.dumps(now, ensure_ascii=False))
    for v in got.values():
        if not isinstance(v, str):  # the helper is not there: this says nothing about the sender
            raise files.Bad(str(v))
    return said


def clear():
    with files._lock:
        _file().unlink(missing_ok=True)
