"""Letters to data brokers, and when they must have answered. Nothing is sent from here: a letter opens in your own mail
program, or you copy it. The GDPR gives a company one month, and up to two more if it tells you why (Article 12(3)).
"""
import calendar
import re
import time
from datetime import datetime, timedelta

from . import files
from . import incognito as inc

# Where each company takes privacy requests, read from its own privacy page on 23/12/2026. The others have only a form.
MAIL = {"inforegister": "andmekaitse@ir.ee", "ekrediidiinfo": "andmekaitse@creditinfo.ee", "creditinfo": "andmekaitse@creditinfo.ee", "1182": "info@1182.ee",
        "lusha": "privacy@lusha.com", "apollo": "privacy@apollo.io", "rocketreach": "privacy@rocketreach.co", "cognism": "privacy@cognism.com",
        "hunter": "privacy@hunter.io", "kaspr": "privacy@kaspr.io", "experian": "uk.dpo@experian.com", "liveramp": "cil@liveramp.com",
        "pimeyes": "dpo@pimeyes.com", "clearview": "privacy-requests@clearview.ai", "pipl": "privacy@pipl.com", "spokeo": "privacy@spokeo.com",
        "beenverified": "privacy@beenverified.com"}
COMPLAIN = "https://www.aki.ee/meist/vota-uhendust/kaebus-isikuandmete-kaitse-asjas"  # Estonia's Data Protection Inspectorate
KINDS = {"erase": "Removal letter", "access": "Ask what they have", "remind": "Reminder", "complain": "Complaint"}
PATIENCE = 14  # days after the reminder; our own choice, no law sets it
DOMAIN = re.compile(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", re.I)
ADDRESS = re.compile(r"[^@\s<>,;?&]+@[^@\s<>,;?&]+\.[A-Za-z]{2,}")


def months(t, n):
    """The same day n months later, or the last day of a shorter month."""
    d = datetime.fromtimestamp(t)
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return d.replace(year=y, month=m + 1, day=min(d.day, calendar.monthrange(y, m + 1)[1])).timestamp()


def _asked(b):
    """The letter the deadline counts from: the newest request. A company marked by hand counts from that day."""
    return next((x for x in reversed(b.get("letters", [])) if x["kind"] in ("erase", "access")), None) or {"kind": "erase", "time": b.get("time", 0), "to": ""}


def stage(b, now=None):
    """{due, late, next}: when an answer is due, and what to write if it does not come. Empty when nothing is waited for."""
    if b.get("status") != "asked":
        return {"due": 0, "late": False, "next": ""}
    first = _asked(b)
    later = [x for x in b.get("letters", []) if x["time"] >= first["time"]]
    if any(x["kind"] == "complain" for x in later):
        return {"due": 0, "late": False, "next": ""}
    due, then = months(first["time"], 3 if b.get("more") else 1), "remind"
    reminded = next((x for x in reversed(later) if x["kind"] == "remind"), None)
    if reminded:
        due, then = max(due, (datetime.fromtimestamp(reminded["time"]) + timedelta(days=PATIENCE)).timestamp()), "complain"
    return {"due": due, "late": (now or time.time()) > due, "next": then}


def brokers():
    return [{**b, "letters": b.get("letters", []), "more": bool(b.get("more")), "to": b.get("to") or MAIL.get(b["id"], ""), **stage(b)} for b in inc.brokers()]


def sent(bid, kind, to="", now=None):
    """You sent it: the clock starts."""
    if bid not in {b[0] for b in inc.BROKERS} or kind not in KINDS:
        raise files.Bad("Unknown company or letter.")
    to = to.strip()[:200]
    if to and not ADDRESS.fullmatch(to):
        raise files.Bad("That is not an email address.")
    with files._lock:
        d = inc.load()
        b = d["brokers"].setdefault(bid, {"status": "", "note": "", "time": 0})
        now = now or time.time()
        if kind in ("remind", "complain") and b["status"] != "asked":
            raise files.Bad("Send the first letter before this one.")
        if b["status"] == "asked" and not b.get("letters"):  # marked by hand earlier: that day is the first letter's
            b["letters"] = [{"kind": "erase", "time": b["time"], "to": ""}]
        b["letters"] = [*b.get("letters", []), {"kind": kind, "time": now, "to": to}][-30:]
        if kind in ("erase", "access"):
            b["more"] = False
        if b["status"] != "asked":
            b.update(status="asked", time=now)
        if to and to != MAIL.get(bid):
            b["to"] = to
        inc._save(d)


def undo(bid):
    """The last letter was not sent after all."""
    with files._lock:
        d = inc.load()
        b = d["brokers"].get(bid) or {}
        if not b.get("letters"):
            raise files.Bad("There is no letter to take back.")
        b["letters"].pop()
        if not b["letters"]:
            b.update(status="found", time=time.time())
        inc._save(d)


def more_time(bid, yes=True):
    """They wrote that they need up to two more months."""
    with files._lock:
        d = inc.load()
        b = d["brokers"].get(bid) or {}
        if b.get("status") != "asked":
            raise files.Bad("No answer is waited for from this company.")
        b["more"] = bool(yes)
        inc._save(d)


# ---------- the text

LABELS = {"en": {"name": "Name", "email": "Email", "phone": "Phone", "username": "Username", "address": "Address"},
          "et": {"name": "Nimi", "email": "E-post", "phone": "Telefon", "username": "Kasutajanimi", "address": "Aadress"}}


def choices(t=None):
    """The details a letter can show the company: [{kind, value, on}]. Only the name and emails are on from the start."""
    t = t or inc.targets()
    out = [("name", t["name"])] + [("email", e) for e in t["emails"]] + [("phone", p) for p in t["phones"]] + [("username", u) for u in t["usernames"]]
    return [{"kind": k, "value": v, "on": k in ("name", "email")} for k, v in [*out, ("address", " ".join((t["address"] or "").split()))] if v]


def _day(t):
    return time.strftime("%d/%m/%Y", time.localtime(t))


def _dot(t):
    return time.strftime("%d.%m.%Y", time.localtime(t))


SUBJECTS = {"en": {"erase": "Request to delete my personal data", "access": "Request for access to my personal data", "remind": "Reminder: my GDPR request of {day} has no answer"},
            "et": {"erase": "Taotlus isikuandmete kustutamiseks", "access": "Taotlus isikuandmetega tutvumiseks", "remind": "Meeldetuletus: minu {day} taotlusele ei ole vastatud",
                   "complain": "Kaebus isikuandmete kaitse asjas"}}


def _leak(name):
    """A leak that the last check found your emails in: {name, domain, date, data, emails}. Lists that belong to no company cannot be asked."""
    rows = [(x["email"], b) for x in (inc.load()["results"].get("breaches") or {}).get("items", []) for b in x.get("breaches", []) if b["name"] == name]
    if not rows or not DOMAIN.fullmatch(str(rows[0][1].get("domain") or "")):
        raise files.Bad("There is no company to ask about this leak.")
    b = rows[0][1]
    day = str(b.get("date") or "")
    return {"name": name, "domain": b["domain"].lower(), "data": b.get("data") or [], "emails": {e for e, _ in rows},
            "date": "/".join(reversed(day.split("-"))) if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else day[:20]}


def letter(kind, bid="", lang="", show=None, found="", leak=""):
    """{to, subject, body, lang, choices, company, form, kind}. show: the details to put in; None is the usual ones.
    leak: ask the company of this leak what it lost about you."""
    k = _leak(leak) if leak else None
    if k and (bid or kind != "access"):
        raise files.Bad("Unknown company or letter.")
    b = next((x for x in brokers() if x["id"] == bid), None)
    if kind not in KINDS or (bid and not b) or (not b and kind in ("remind", "complain")):
        raise files.Bad("Unknown company or letter.")
    t = inc.targets()
    name = t["name"]
    lang = "et" if kind == "complain" else lang if lang in LABELS else "et" if (b and b["where"] == "Estonia") or (k and k["domain"].endswith(".ee")) else "en"
    have = choices(t)
    if k:  # only the emails that were in the leak: the company need not learn the others
        for e in sorted(k["emails"] - {c["value"] for c in have}):
            have.append({"kind": "email", "value": e, "on": True})
        for c in have:
            c["on"] = c["kind"] == "name" or c["value"] in k["emails"]
    on = [c for c in have if (c["on"] if show is None else c["value"] in show)]
    for c in have:
        c["on"] = c in on
    who = "\n".join(f"{LABELS[lang][c['kind']]}: {c['value']}" for c in on)
    found = "\n".join(x.strip() for x in str(found or "").splitlines() if x.strip())[:3000]
    first = _asked(b) if b else {"kind": "erase", "time": 0}
    et, day = lang == "et", (_dot if lang == "et" else _day)(first["time"])
    subject = SUBJECTS[lang][kind].format(day=day)
    if k:
        subject = f"{k['name']} andmeleke: taotlus isikuandmetega tutvumiseks" if et else f"{k['name']} data breach: request for access to my personal data"
    if kind == "complain":
        body = _complaint(b, first, who, found, name)
    elif et:
        what = {"erase": "Palun kustutage isikuandmete kaitse üldmääruse (IKÜM) artikli 17 alusel minu kohta käivad isikuandmed ja kinnitage, kui see on tehtud.\n\n"
                         "Artikli 21 alusel esitan vastuväite minu andmete kasutamisele otseturunduseks ning nende müümisele ja jagamisele. "
                         "Palun teavitage kustutamisest ka neid, kellele olete minu andmeid edastanud (artikkel 19).\n\n"
                         "Kui jätate mingid andmed alles, palun nimetage need andmed, nende säilitamise õiguslik alus ja tähtaeg.",
                "access": "Palun teatage isikuandmete kaitse üldmääruse (IKÜM) artikli 15 alusel, kas töötlete minu isikuandmeid. Kui jah, saatke mulle nende koopia ning teave selle kohta, "
                          "kust andmed pärinevad, milleks ja mis õiguslikul alusel te neid kasutate, kui kaua säilitate ja kellele olete neid edastanud.",
                "remind": f"Saatsin teile {day} taotluse " + ("oma isikuandmetega tutvumiseks (IKÜM artikkel 15)" if first["kind"] == "access" else "oma isikuandmete kustutamiseks (IKÜM artikkel 17)") +
                          f". IKÜM artikli 12 lõike 3 järgi tuleb vastata ühe kuu jooksul. Ma ei ole vastust saanud.\n\nPalun vastake taotlusele {PATIENCE} päeva jooksul. "
                          "Kui vastust ei tule, esitan kaebuse Andmekaitse Inspektsioonile."}[kind]
        if k:
            what = (f"Minu e-posti aadress on teadaolevas andmelekkes, mis puudutab teie teenust {k['name']} ({k['domain']})" + (f", lekke kuupäev {k['date'].replace('/', '.')}" if k["date"] else "") + "." +
                    (f" Avalike andmete järgi lekkisid: {', '.join(k['data'])}." if k["data"] else "") + "\n\n" + what +
                    "\n\nPalun vastake ka järgmistele küsimustele:\n- Millised minu andmed täpselt lekkisid?\n- Millal leke toimus ja millal te sellest teada saite?\n"
                    "- Kui lekkis minu parool, siis kuidas see oli kaitstud (näiteks millise räsialgoritmiga)?\n- Kas teatasite lekkest järelevalveasutusele ja mida olete pärast seda teinud?")
        body = ("Tere\n\n" + what + (f"\n\nTaotlus puudutab eelkõige järgmisi andmeid:\n{found}" if found else "") + (f"\n\nMinu leidmiseks oma andmetest kasutage palun neid andmeid:\n{who}" if who else "") +
                "\n\nPalun kasutage siin esitatud andmeid ainult selle taotluse täitmiseks." + ("" if kind == "remind" else " Ootan vastust ühe kuu jooksul (IKÜM artikli 12 lõige 3).") +
                f"\n\nLugupidamisega\n{name}")
    else:
        what = {"erase": "Under Article 17 of the GDPR, please delete the personal data you hold about me, and confirm when it is done.\n\n"
                         "Under Article 21, I object to any use of my data for marketing and to any sale or sharing of it. Please also tell anyone you have shared my data with to delete it (Article 19).\n\n"
                         "If you keep any of it, please tell me which data, on what legal basis and for how long.",
                "access": "Under Article 15 of the GDPR, please tell me whether you hold personal data about me. If you do, send me a copy of it, and tell me where you got it from, "
                          "why and on what legal basis you use it, how long you keep it and who you have shared it with.",
                "remind": f"On {day} I sent you a request to " + ("see the personal data you hold about me (Article 15 of the GDPR)" if first["kind"] == "access" else "delete my personal data (Article 17 of the GDPR)") +
                          f". Article 12(3) requires an answer within one month. I have not received one.\n\nPlease answer my request within {PATIENCE} days. "
                          "If you do not, I will complain to the data protection authority."}[kind]
        if k:
            what = (f"My email address is in a known data breach of your service {k['name']} ({k['domain']})" + (f", dated {k['date']}" if k["date"] else "") + "." +
                    (f" According to public sources, these kinds of data leaked: {', '.join(k['data'])}." if k["data"] else "") + "\n\n" + what +
                    "\n\nPlease also answer these questions:\n- Exactly which of my data was in the breach?\n- When did the breach happen, and when did you learn of it?\n"
                    "- If my password was in it, how was it protected (for example, with which hashing method)?\n- Did you report the breach to the supervisory authority, and what have you done since?")
        body = ("Hello,\n\n" + what + (f"\n\nMy request is above all about this:\n{found}" if found else "") + (f"\n\nTo find me in your records, please use these details:\n{who}" if who else "") +
                "\n\nPlease use the details in this letter only to handle this request." + ("" if kind == "remind" else " Please answer within one month, as Article 12(3) requires.") + f"\n\nKind regards,\n{name}")
    to = "" if kind == "complain" or not b else b["to"]
    return {"kind": kind, "title": KINDS[kind], "company": b["name"] if b else k["name"] if k else "", "to": to, "subject": subject, "body": body, "lang": lang, "choices": have,
            "form": COMPLAIN if kind == "complain" else (b["removal"] or b["site"]) if b else "https://" + k["domain"] if k else ""}


def _complaint(b, first, who, found, name):
    """For the Estonian Data Protection Inspectorate. It wants to see that you turned to the company first."""
    said = {"erase": "taotlus isikuandmete kustutamiseks (IKÜM artikkel 17)", "access": "taotlus isikuandmetega tutvumiseks (IKÜM artikkel 15)", "remind": "meeldetuletus"}
    rows = [x for x in b["letters"] if x["time"] >= first["time"] and x["kind"] in said] or [first]
    wish = "andmaks mulle minu isikuandmete koopia ja nõutud teabe" if first["kind"] == "access" else "kustutaks minu isikuandmed"
    return ("Andmekaitse Inspektsioonile\n\nKaebuse esitaja:\n" + (who or f"Nimi: {name}") + f"\n\nAndmetöötleja:\n{b['name']}, {b['site']}" + (f", {b['to']}" if b["to"] else "") +
            "\n\nMis juhtus:\n" + "\n".join(f"- {_dot(x['time'])}: {said[x['kind']]}" + (f", saadetud aadressile {x['to']}" if x["to"] else "") for x in rows) +
            ("\nEttevõte teatas, et vajab vastamiseks rohkem aega." if b["more"] else "") + "\nMa ei ole taotlusele sisulist vastust saanud." +
            (f"\n\nAndmed, mida kaebus puudutab:\n{found}" if found else "") +
            "\n\nMinu hinnangul on rikutud IKÜM artikli 12 lõiget 3, mille järgi tuleb taotlusele vastata ühe kuu jooksul, ja artiklit " + ("15" if first["kind"] == "access" else "17") + "."
            f"\n\nPalun kontrollida andmetöötleja tegevust ja nõuda, et ta {wish}.\n\nLisad: kirjavahetus andmetöötlejaga.\n\n{name}\n(allkirjastatud digitaalselt)")


def notices(now):
    """For the bell: answers that are overdue, for you and the family."""
    out = []
    for pid, who in [("", ""), *((m["id"], m["name"]) for m in inc.family())]:
        with inc.person(pid):
            for b in brokers():
                if b["late"] and now.timestamp() - b["due"] < 7 * 86400:
                    out.append({"key": f"letter:{pid}:{b['id']}:{b['due']:.0f}", "at": datetime.fromtimestamp(b["due"]), "title": f"✉️ {b['name']} has not answered" + (f" {who}" if who else ""),
                                "text": "The time to answer is over. " + ("Send the reminder." if b["next"] == "remind" else "You can complain now.") + " It is ready in Incognito.",
                                "kind": "letter", "tab": "incognito", "ref": ""})
    return out


