"""Contacts: people you know. They sit in a hidden file in About me; a readable note, Contacts.md, is made from them
for you and for Ask."""
import calendar
import csv
import io
import json
import quopri
import re
import secrets
from datetime import date

from . import business as biz
from . import files, origins

FILE, NOTE = ".contacts.json", "Contacts.md"
TEXT = {"first": 80, "last": 80, "relationship": 80, "address": 300}
LISTS = {"companies": 10, "personal_emails": 10, "business_emails": 10, "phones": 10, "social": 20}
NAMES = {"first": "First name", "last": "Last name", "companies": "Company", "relationship": "Relationship", "birthday": "Birthday",
         "personal_emails": "Personal email", "business_emails": "Business email", "phones": "Phone", "address": "Address",
         "social": "Social profile"}
FIELDS = list(NAMES)
MOST = 5000


def _folder():
    return biz._dir(files.ROOT / "me")


def _all():
    d = biz._load(_folder() / FILE, [])
    return [{**c, "origin": c["origin"] if c.get("origin") in origins.NAMES else "me"} for c in d if isinstance(c, dict) and c.get("id")]


def name(c):
    return " ".join(x for x in (c.get("first", ""), c.get("last", "")) if x)


def _order(c):
    return ((c.get("last") or c.get("first") or "").lower(), (c.get("first") or "").lower())


def contacts():
    return sorted(_all(), key=_order)


# ---------- checking what is typed

def birthday(v):
    """'1950-03-12', or '--03-12' when the year is not known. Also takes 12.03.1950, 19500312, 03-12 and 12 March."""
    t = biz.line(v, 40).strip().lower()
    if not t:
        return ""
    m = (re.fullmatch(r"(\d{4})-?(\d\d)-?(\d\d)", t) or re.fullmatch(r"(?:--|-)?()(\d\d)-?(\d\d)", t))
    if m:
        y, mo, d = m[1], int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\.?", t):
        y, mo, d = m[3] or "", int(m[2]), int(m[1])
    elif m := re.fullmatch(r"(\d{1,2})\.? ?([a-z]+)\.?,? ?(\d{4})?|([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?,? ?(\d{4})?", t):
        word, d, y = (m[2], m[1], m[3]) if m[1] else (m[4], m[5], m[6])
        mo = next((n for n in range(1, 13) if calendar.month_name[n].lower().startswith(word[:3]) and len(word) >= 3), 0)
        y, d = y or "", int(d)
    else:
        raise files.Bad("Birthday: write it as 1950-03-12, or 03-12 if you don't know the year.")
    try:
        date(int(y) if y else 2000, mo, d)  # 2000 is a leap year, so 29 February is allowed
    except ValueError:
        raise files.Bad("Birthday: that day does not exist.")
    if y and not 1900 <= int(y) <= date.today().year:
        raise files.Bad("Birthday: check the year.")
    return f"{y}-{mo:02d}-{d:02d}" if y else f"--{mo:02d}-{d:02d}"


def pretty_birthday(b):
    if not b:
        return ""
    y, mo, d = b.lstrip("-").split("-") if not b.startswith("--") else ("", *b[2:].split("-"))
    return f"{int(d)} {calendar.month_name[int(mo)]}" + (f" {y}" if y else "")


def _list(v, size=200):
    if isinstance(v, str):
        v = re.split(r"\s*(?:[;\n]|:::)\s*", v)
    return list(dict.fromkeys(x for x in (biz.line(x, size) for x in v or []) if x))


def clean(d, old=None):
    old = old or {}
    out = {"id": old.get("id") or secrets.token_hex(6)}
    for k, n in TEXT.items():
        out[k] = biz.line(d.get(k, old.get(k, "")), n)
    out["birthday"] = birthday(d.get("birthday", old.get("birthday", "")))
    for k, most in LISTS.items():
        out[k] = _list(d.get(k, old.get(k, [])), 300)[:most]
    for k in ("personal_emails", "business_emails"):
        bad = [x for x in out[k] if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", x)]
        if bad:
            raise files.Bad(f"{bad[0]} does not look like an email address.")
    for x in out["phones"]:
        if not re.fullmatch(r"[+(]?[\d\s()./-]{3,30}(\s*(ext|x)\.?\s*\d{1,6})?", x, re.I):
            raise files.Bad(f"{x} does not look like a phone number.")
    who = d.get("origin") or old.get("origin")
    out["origin"] = who if who in origins.NAMES else "me"  # who made this card, see origins.py
    if not out["first"] and not out["last"]:
        raise files.Bad("Write a first or last name.")
    return out


# ---------- saving

def save(d):
    """Adds a contact, or changes the one with d['id']. Returns it."""
    with files._lock:
        rows = _all()
        at = next((n for n, x in enumerate(rows) if d.get("id") and x["id"] == d["id"]), None)
        if d.get("id") and at is None:
            raise files.Bad("That contact is gone. Reload the page.")
        c = clean(d, rows[at] if at is not None else None)
        if at is None:
            if len(rows) >= MOST:
                raise files.Bad(f"You can keep up to {MOST} contacts.")
            rows.append(c)
        else:
            rows[at] = c
        _store(rows)
    return c


def remove(i):
    with files._lock:
        _store([c for c in _all() if c["id"] != i])


def add_many(found):
    """Adds the contacts that are not there yet. Someone with the same name and nothing new is skipped."""
    with files._lock:
        rows, n = _all(), 0
        for d in found:
            try:
                c = clean({"origin": "obtained", **{k: v for k, v in d.items() if k != "origin" or v}})
            except files.Bad:
                continue
            same = [x for x in rows if name(x).lower() == name(c).lower()]
            new = {v for k in ("personal_emails", "business_emails", "phones") for v in c[k]}
            if same and not new - {v for x in same for k in ("personal_emails", "business_emails", "phones") for v in x[k]}:
                continue
            if len(rows) >= MOST:
                break
            rows.append(c)
            n += 1
        _store(rows)
    return n


def find(text):
    """Contacts whose whole first or last name is in the text."""
    t = biz.line(text, 2000).lower()
    out = []
    for c in contacts():
        full = name(c).lower()
        if full and full in t or any(x and re.search(r"(?<!\w)" + re.escape(x.lower()) + r"(?!\w)", t) for x in (c["first"], c["last"])):
            out.append(c)
    return out


def describe(c):
    """Lines about one contact, for the note and for the card in Ask."""
    rows = [("Relationship", c["relationship"]), ("Company", ", ".join(c["companies"])), ("Birthday", pretty_birthday(c["birthday"])),
            ("Personal email", ", ".join(c["personal_emails"])), ("Business email", ", ".join(c["business_emails"])),
            ("Phone", ", ".join(c["phones"])), ("Address", c["address"]), ("Social profiles", ", ".join(c["social"]))]
    return [(a, b) for a, b in rows if b]


def _store(rows):
    rows.sort(key=_order)
    biz._write(_folder() / FILE, json.dumps(rows, ensure_ascii=False, indent=1))
    t = "# Contacts\n\nPeople I know, with their details.\n"
    for c in rows:
        t += f"\n## {name(c)}\n" + "\n".join(f"- {a}: {b}" for a, b in describe(c)) + "\n"
    biz._note(_folder(), NOTE, t)


# ---------- import: vCard (.vcf) from phones and Google Contacts, CSV or Excel

def _unescape(v):
    return re.sub(r"\\([,;:\\nN])", lambda m: "\n" if m[1] in "nN" else m[1], v)


def _parts(v):
    return [_unescape(x) for x in re.split(r"(?<!\\);", v)]


def read_vcf(text):
    out, c = [], None
    text = re.sub(r"=\r?\n", "", text) if "QUOTED-PRINTABLE" in text.upper() else text
    for raw in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        if ":" not in raw:
            continue
        head, v = raw.split(":", 1)
        bits = head.split(";")
        key, params = bits[0].split(".")[-1].upper(), ";".join(bits[1:]).upper()
        if "QUOTED-PRINTABLE" in params:
            v = quopri.decodestring(v.encode()).decode("utf-8", "replace")
        if key == "BEGIN" and v.strip().upper() == "VCARD":
            c = {"first": "", "last": "", "companies": [], "birthday": "", "personal_emails": [], "business_emails": [], "phones": [],
                 "address": "", "social": [], "relationship": "", "full": ""}
        elif c is None:
            continue
        elif key == "X-ABSHOWAS" and v.strip().upper() == "COMPANY":
            c["company_card"] = True
        elif key == "END":
            if c.pop("company_card", False) and not c["first"] and not c["last"]:  # a company: its whole name, not first and last
                c["first"] = c["full"] or (c["companies"] or [""])[0]
            if not c["first"] and not c["last"] and c["full"]:
                c["first"], _, c["last"] = c["full"].rpartition(" ") if " " in c["full"] else (c["full"], "", "")
            c.pop("full")
            out.append(c)
            c = None
        elif key == "N":
            p = _parts(v) + ["", ""]
            c["last"], c["first"] = p[0].strip(), " ".join(x for x in (p[1], p[2]) if x.strip()).strip()
        elif key == "FN":
            c["full"] = _unescape(v).strip()
        elif key == "ORG" and _parts(v)[0].strip():
            c["companies"].append(_parts(v)[0].strip())
        elif key == "BDAY":
            v = v.strip()
            if "X-APPLE-OMIT-YEAR" in params or re.match(r"1604-?\d\d-?\d\d", v):  # Apple's way of saying 'year not known'
                v = "--" + re.sub(r"\D", "", v)[4:8]
            try:
                c["birthday"] = birthday(v[:10] if not v.startswith("--") else v)
            except files.Bad:
                pass
        elif key == "EMAIL":
            c["business_emails" if "WORK" in params else "personal_emails"].append(v.strip())
        elif key == "TEL":
            c["phones"].append(v.strip().removeprefix("tel:"))
        elif key == "ADR" and not c["address"]:
            c["address"] = ", ".join(x.strip() for x in _parts(v) if x.strip())
        elif key in ("URL", "X-SOCIALPROFILE", "IMPP"):
            c["social"].append(_unescape(v).strip())
    return out


# headings in Google, Outlook and Apple CSV files, folded to letters and digits
def _head(h):
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


def read_table(sheets):
    """The contacts in a spreadsheet: [[row, row...], ...]."""
    for rows in sheets:
        for n, row in enumerate(rows[:5]):
            head = [_head(x) for x in row]
            if not any(h in ("firstname", "givenname", "lastname", "familyname", "name", "fullname", "displayname", "eesnimi", "nimi")
                       for h in head):
                continue
            out = []
            for r in rows[n + 1:n + 1 + MOST]:
                c = {"first": "", "last": "", "companies": [], "birthday": "", "personal_emails": [], "business_emails": [], "phones": [],
                     "address": "", "social": [], "relationship": ""}
                full, labels = "", {}
                for i, h in enumerate(head):
                    v = str(r[i]).strip() if i < len(r) else ""
                    if h.endswith(("label", "type")):
                        labels[h[:-5] if h.endswith("label") else h[:-4]] = v.lower()
                for i, h in enumerate(head):
                    v = str(r[i]).strip() if i < len(r) else ""
                    if not v:
                        continue
                    base = h.removesuffix("value")
                    if h in ("firstname", "givenname", "first", "eesnimi"):
                        c["first"] = v
                    elif h in ("lastname", "familyname", "surname", "last", "perekonnanimi"):
                        c["last"] = v
                    elif h in ("name", "fullname", "displayname", "nimi"):
                        full = v
                    elif h in ("company", "organization", "organisation", "organizationname", "organization1name", "companies", "firma"):
                        c["companies"] += _list(v)
                    elif h in ("relationship", "relation", "relation1value", "suhe"):
                        c["relationship"] = c["relationship"] or v
                    elif h in ("birthday", "birthdate", "dateofbirth", "sunnipaev"):
                        try:
                            c["birthday"] = birthday(v)
                        except files.Bad:
                            pass
                    elif ("email" in h or "epost" in h) and not h.endswith(("label", "type", "displayname")):
                        work = "business" in h or "work" in h or "work" in labels.get(base, "")
                        c["business_emails" if work else "personal_emails"] += _list(v)
                    elif ("phone" in h or "mobile" in h or "telefon" in h) and not h.endswith(("label", "type")):
                        c["phones"] += _list(v)
                    elif h in ("address", "address1formatted", "homeaddress", "aadress") and not c["address"]:
                        c["address"] = v.replace("\n", ", ")
                    elif any(w in h for w in ("website", "social", "profile", "url", "linkedin", "facebook", "instagram")) \
                            and not h.endswith(("label", "type")):
                        c["social"] += _list(v)
                if not c["first"] and not c["last"] and full:
                    c["first"], _, c["last"] = full.rpartition(" ") if " " in full else (full, "", "")
                if c["first"] or c["last"]:
                    out.append(c)
            if out:
                return out
    raise files.Bad("No contacts were found. The first row needs headings such as First Name, Last Name, E-mail and Phone.")


PHOTO = re.compile(rb"(?im)^(?:[\w-]+\.)?(?:PHOTO|LOGO)[;:][^\r\n]*(?:\r?\n[ \t][^\r\n]*)*(?:\r?\n)?")


def read(raw, kind):
    """Contacts in an uploaded file, checked but not saved."""
    if kind == "vcf":
        raw = PHOTO.sub(b"", raw)  # photos are not kept, and they are most of an iCloud file
        t = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
        got = read_vcf(t)
        if not got:
            raise files.Bad("No contacts were found in this file.")
    else:
        from .business_api import _table
        got = read_table(_table(raw, kind))
    out = []
    for d in got[:MOST]:
        # a field the checks refuse is dropped, so one odd phone number does not lose the whole person
        for k in ("personal_emails", "business_emails", "phones"):
            d[k] = [x for x in _list(d[k]) if _ok(k, x)]
        try:
            out.append(clean(d))
        except files.Bad:
            continue
    if not out:
        raise files.Bad("No contacts with a name were found in this file.")
    return out


def _ok(k, v):
    try:
        clean({"first": "x", k: [v]})
        return True
    except files.Bad:
        return False
