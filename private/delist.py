"""Asking Google and Bing to stop showing pages when someone searches your name (the right to be forgotten, GDPR Article 17). The page
itself stays. Both take requests only through their own form, so this checks the links, writes the text and counts the time; you send it.
"""
import re
import secrets
import time
from urllib.parse import urlsplit

from . import files, letters
from . import incognito as inc

# Read on the companies' own help pages on 23/12/2026. DuckDuckGo says it takes its links largely from Bing.
ENGINES = {"google": {"name": "Google Search", "host": "google.com", "form": "https://reportcontent.google.com/forms/rtbf?product=websearch"},
           "bing": {"name": "Bing Search", "host": "bing.com", "form": "https://www.bing.com/webmaster/tools/eu-privacy-request"}}
MOST, ROOM = 30, 8000  # links in one request, and letters in all of them; our own limits, the forms name none
REASONS = {"old": ("The information is old and no longer relevant.", "Info on vana ega ole enam asjakohane."),
           "wrong": ("The information is not correct.", "Info ei ole õige."),
           "private": ("It shows private details about me, such as my address, phone number or date of birth.", "Lehel on minu eraelulised andmed, näiteks aadress, telefoninumber või sünniaeg."),
           "sensitive": ("It shows sensitive information about me, such as health, religion or sexual orientation.", "Lehel on minu kohta tundlik info, näiteks tervise, usu või seksuaalse sättumuse kohta."),
           "child": ("It is about a time when I was a child.", "Info on pärit ajast, kui olin laps."),
           "refused": ("I asked the website to remove it, and it did not.", "Palusin veebilehel info eemaldada, kuid seda ei tehtud."),
           "nobody": ("I have no role in public life.", "Mul ei ole avalikus elus rolli.")}
RESULTS = re.compile(r"(^|\.)(google\.[a-z.]{2,6}|bing\.com|duckduckgo\.com|search\.yahoo\.com|yandex\.[a-z.]{2,6})$")


def wrong(link):
    """Why this is not a link that can be sent, or ""."""
    if re.search(r"\s", link):
        return "has a space. Put each link on its own line"
    if not re.match(r"https?://", link, re.I):
        return "does not begin with https:// or http://"
    try:
        u = urlsplit(link)
        host = (u.hostname or "").encode("idna").decode()
    except (ValueError, UnicodeError):
        return "is not a web address"
    if not letters.DOMAIN.fullmatch(host) or u.username is not None:
        return "is not a web address"
    if len(link) > 2000:
        return "is too long"
    if RESULTS.search(host) and (re.match(r"/(search|url|imgres|ck/)", u.path) or (host.endswith("duckduckgo.com") and "q=" in u.query)):
        return "is a page of search results. Open the result and copy the address of the page itself"
    return ""


def links(text):
    """What you wrote, one link on a line -> the links, each once. Says which line is wrong."""
    out = []
    for n, line in enumerate(str(text or "").splitlines(), 1):
        if line := line.strip():
            if why := wrong(line):
                raise files.Bad(f"Line {n} {why}: {line[:80]}")
            out.append(line)
    out = list(dict.fromkeys(out))
    if not out:
        raise files.Bad("Write at least one link.")
    if len(out) > MOST or sum(map(len, out)) > ROOM:
        raise files.Bad(f"That is too much for one request. Send at most {MOST} links at a time.")
    return out


def names():
    """The names people may search for: yours, and the other names in Incognito's settings."""
    with files._lock:
        more = inc.load()["settings"]["pages"]["names"]
    return list(dict.fromkeys(n for n in [inc.targets()["name"], *more] if n))


def _checked(engine, text, who, reasons, note):
    if engine not in ENGINES:
        raise files.Bad("Unknown search engine.")
    rows, who = links(text), list(dict.fromkeys(" ".join(n.split())[:100] for n in who if n.strip()))[:10]
    if not who:
        raise files.Bad("Write the name that people search for.")
    note = "\n".join(x.strip() for x in str(note or "").splitlines() if x.strip())[:2000]
    reasons = [r for r in REASONS if r in reasons]
    if not note and not set(reasons) - {"nobody"}:
        raise files.Bad("Choose a reason, or write your own. The search engine weighs it against the public's interest.")
    return rows, who, reasons, note


def request(engine, text, who, reasons=(), note="", lang="en"):
    """{links, names, text, form}: what goes into the form."""
    rows, who, reasons, note = _checked(engine, text, who, reasons, note)
    et, one = lang == "et", len(rows) == 1
    why = "\n".join("- " + REASONS[r][et] for r in reasons)
    if et:
        body = (f"{'See leht on' if one else 'Need lehed on'} minu kohta ja {'ilmub' if one else 'ilmuvad'}, kui otsida nime {' või '.join(f'„{n}“' for n in who)}.\n\nPõhjused:\n" +
                "\n".join(x for x in (why, note) if x) + f"\n\nPalun ärge näidake {'seda lehte' if one else 'neid lehti'} minu nime otsingutulemustes (isikuandmete kaitse üldmäärus, artikkel 17).")
    else:
        body = (f"{'This page is' if one else 'These pages are'} about me and {'appears' if one else 'appear'} when someone searches for {' or '.join(f'“{n}”' for n in who)}.\n\nReasons:\n" +
                "\n".join(x for x in (why, note) if x) + f"\n\nPlease stop showing {'it' if one else 'them'} in results for my name (Article 17 of the GDPR).")
    return {"links": rows, "names": who, "text": body, "form": ENGINES[engine]["form"]}


def sent(engine, text, who, reasons=(), note="", lang="en", now=None):
    """You sent the form: it goes into the list, and the month they have starts."""
    rows, who, reasons, note = _checked(engine, text, who, reasons, note)
    now, found = now or time.time(), "\n".join(rows)
    with files._lock:
        d = inc.load()
        if any(b.get("engine") == engine and b["status"] == "asked" and b["found"] == found for b in d["asks"].values()):
            raise files.Bad("This request is in the list already.")
        if len(d["asks"]) >= 300:
            raise files.Bad("There are 300 letters in the list. Delete old ones first.")
        bid, e = "s" + secrets.token_hex(5), ENGINES[engine]
        d["asks"][bid] = {"name": e["name"], "host": e["host"], "engine": engine, "status": "asked", "time": now, "letters": [{"kind": "erase", "time": now, "to": ""}], "found": found,
                          "leak": "", "copy": "", "lang": lang, "show": None, "names": who, "reasons": reasons, "note": note}
        inc._save(d)
    return bid


def refused(bid, yes=True):
    """They wrote that they keep showing it: you may complain at once."""
    with files._lock:
        d = inc.load()
        b = d["asks"].get(bid)
        if not b or not b.get("engine") or b["status"] != "asked":
            raise files.Bad("That request is not waiting for an answer any more.")
        b["refused"] = time.time() if yes else 0
        inc._save(d)
