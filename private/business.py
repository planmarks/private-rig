"""Personal details, companies, clients and the invoice list.

The details sit in hidden files inside the private folder. Readable notes are made from them, for you and for Ask.
"""
import json
import os
import re
import secrets
import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import files, store

PROFILE, INVOICES, LOGO = ".company.json", ".invoices.json", ".logo.png"
DOCS, SENT, RECEIVED, PORTFOLIO = "Documents", "Invoices sent", "Invoices received", "Portfolio"
TONES = {"": "No preference", "friendly": "Friendly", "direct": "Short and direct", "formal": "Formal",
         "detailed": "Detailed and patient", "own": "My own words"}
TEXT = {"name": 100, "reg": 40, "website": 200, "email": 200, "phone": 50, "address": 300, "vat_nr": 40, "vat_text": 100,
        "bank_name": 100, "bank": 100, "iban": 50, "swift": 20, "last_number": 11}
CLIENT = {"name": 150, "contact": 100, "address": 300, "reg": 40, "vat": 40, "email": 200, "phone": 50}
MADE = "> Made by My Space from Settings. Change it there: edits here are replaced.\n\n"
LIMIT = Decimal(40000)  # Estonia: VAT registration threshold per calendar year
WARN = (Decimal(36000), Decimal(30000))


class Ask(Exception):
    """The user must agree first."""


# ---------- small helpers

def line(v, size=200):
    return " ".join(str(v or "").split())[:size]


def cell(v):
    """Text for a table in a note."""
    return line(v, 400).replace("|", "/")


def number(v, places, what, most=Decimal(1_000_000)):
    """A number as people type it: 1200, 0,5 or 1 200,50. Anything unclear is refused."""
    t = re.sub(r"[\s  €]", "", str(v if v is not None else "")).replace(",", ".")
    if not re.fullmatch(r"\d{1,9}(\.\d{1,%d})?" % places, t):
        raise files.Bad(f"{what}: write a number such as 1200 or 0,5, with up to {places} decimals.")
    n = Decimal(t)
    if n > most:
        raise files.Bad(f"{what} is too big.")
    return n


def cents(n):
    return n.quantize(Decimal("0.01"), ROUND_HALF_UP)


def day(v, what):
    try:
        d = date.fromisoformat(str(v))
    except ValueError:
        raise files.Bad(f"{what}: choose a date.")
    if not 2000 <= d.year <= date.today().year + 1:
        raise files.Bad(f"{what}: check the year.")
    return d


def safe_name(text, size=80):
    t = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|#^\[\]]', " ", text)
    t = " ".join(t.split()).strip(". ")
    while len(t.encode()) > size:
        t = t[:-1].strip(". ")
    return t or "Untitled"


def _write(p: Path, text):
    tmp = files._temp(p.parent)
    try:
        with files.open_new(tmp) as f:
            f.write(text.encode())
            f.flush()
            files.os.fsync(f.fileno())
        files.os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _note(folder: Path, name, text):
    """A readable note. What was there before stays in Earlier versions."""
    p = folder / name
    if p.is_symlink():
        raise files.Bad("Links to other places are not used.")
    new = MADE + text.strip() + "\n"
    if p.is_file():
        old = p.read_bytes()
        if old == new.encode():
            return
        store.keep(files.rel(p), old)
    _write(p, new)


def _load(p: Path, empty):
    if p.is_symlink():
        raise files.Bad("Links to other places are not used.")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except (OSError, ValueError):
        d = None
    if type(d) is not type(empty):
        raise files.Bad(f"The saved details in {p.parent.name} cannot be read, so nothing was changed.")
    return d


def _dir(p: Path):
    if p.is_symlink():
        raise files.Bad("Links to other places are not used.")
    p.mkdir(exist_ok=True)
    return p


# ---------- personal

# profiles you can link in Settings. They are for Incognito, not for the CV.
SOCIAL = {"facebook": "Facebook", "instagram": "Instagram", "x": "X (Twitter)", "linkedin": "LinkedIn", "tiktok": "TikTok",
          "youtube": "YouTube", "threads": "Threads", "bluesky": "Bluesky", "mastodon": "Mastodon", "reddit": "Reddit",
          "pinterest": "Pinterest", "snapchat": "Snapchat", "telegram": "Telegram", "discord": "Discord", "twitch": "Twitch",
          "github": "GitHub", "gitlab": "GitLab", "stackoverflow": "Stack Overflow", "medium": "Medium", "behance": "Behance",
          "dribbble": "Dribbble", "upwork": "Upwork", "fiverr": "Fiverr", "xing": "XING"}
LISTS = {"other_emails": 20, "other_phones": 20, "usernames": 40, "other_links": 30}  # most entries in each list


def me():
    d = _load(files.ROOT / "me" / ".settings.json", {})
    social = d.get("social") if isinstance(d.get("social"), dict) else {}
    return {**{k: d.get(k, "") for k in ("name", "email", "phone", "address", "tone", "tone_own", "headline", "links", "about")},
            **{k: d.get(k, []) for k in ("interests", "education", "experience", "skills", *LISTS)},
            "social": {k: social.get(k, "") for k in SOCIAL}}


def save_me(d):
    """Fields that are left out keep their saved value."""
    from . import cv
    with files._lock:
        return _save_me({**me(), **d}, cv)


def _save_me(d, cv):
    out = {k: line(d.get(k), 300) for k in ("name", "email", "phone", "address", "tone_own")}
    out["tone"] = d.get("tone") if d.get("tone") in TONES else ""
    out["interests"] = [{"name": line(i.get("name"), 80), "keywords": [line(k, 60) for k in i.get("keywords", []) if line(k)][:20]}
                        for i in d.get("interests", []) if line(i.get("name"))][:40]
    out.update(cv.clean(d))
    for k, most in LISTS.items():
        out[k] = list(dict.fromkeys(x for x in (line(v, 300) for v in d.get(k) or []) if x))[:most]
    social = d.get("social") if isinstance(d.get("social"), dict) else {}
    out["social"] = {k: line(social.get(k), 300) for k in SOCIAL if line(social.get(k), 300)}
    _write(files.ROOT / "me" / ".settings.json", json.dumps(out, ensure_ascii=False, indent=1))
    rows = [("Name", out["name"]), ("Email", out["email"]), ("Phone", out["phone"]), ("Address", out["address"]), ("Links", out["links"])]
    text = "# Personal profile\n\n" + "\n".join(f"- {a}: {b}" for a, b in rows if b) + cv.note(out)
    if out["interests"]:
        text += "\n\n## Interests\n\n" + "\n".join(
            f"- {i['name']}" + (f": {', '.join(i['keywords'])}" if i["keywords"] else "") for i in out["interests"])
    _note(files.ROOT / "me", "Personal profile.md", text)
    return out


def tone():
    """How Ask should sound."""
    try:
        d = me()
    except files.Bad:
        return ""
    if d["tone"] == "own":
        return line(d["tone_own"], 300)
    return TONES[d["tone"]] if d["tone"] in TONES and d["tone"] else ""


# ---------- companies

def _top():
    return files.ROOT / "business"


def _folders():
    for p in sorted(_top().iterdir(), key=lambda p: p.name.lower()):
        if not p.is_symlink() and p.is_dir() and not p.name.startswith(".") and (p / PROFILE).is_file() and not (p / PROFILE).is_symlink():
            yield p


def _find(i):
    if re.fullmatch(r"[0-9a-f]{12}", str(i)):
        for p in _folders():
            try:
                d = _load(p / PROFILE, {})
            except files.Bad:
                continue
            if d.get("id") == i:
                return p, d
    raise files.Bad("That company is gone. Reload the page.")


def folder(i):
    return files.rel(_find(i)[0])


def companies():
    out, broken = [], []
    for p in _folders():
        try:
            d = _load(p / PROFILE, {})
        except files.Bad:
            broken.append(p.name)
            continue
        out.append({**d, "folder": files.rel(p), "has_logo": (p / LOGO).is_file()})
    return {"companies": out, "broken": broken}


def _clean(d, old):
    out = {**old, **{k: line(d.get(k, old.get(k, "")), n) for k, n in TEXT.items()}}
    if not out["name"]:
        raise files.Bad("Write the company name.")
    if out["last_number"] and not _valid_number(out["last_number"]):
        raise files.Bad("The last invoice number has 11 digits: year, month and five more, such as 20260910002.")
    out["vat_registered"] = bool(d.get("vat_registered", old.get("vat_registered", False)))
    rate = d.get("vat_rate", old.get("vat_rate", ""))
    out["vat_rate"] = str(number(rate, 2, "VAT rate", Decimal(50))) if out["vat_registered"] else "0"
    out["outside"] = str(cents(number(d.get("outside", old.get("outside")) or "0", 2, "Invoiced elsewhere")))
    y = str(d.get("outside_year", old.get("outside_year", "")) or "")
    out["outside_year"] = y if re.fullmatch(r"20\d\d", y) else str(date.today().year)
    svc = []
    for s in d.get("services", old.get("services", []))[:300]:
        if not line(s.get("name")):
            continue
        price = str(s.get("price", "") or "").strip()
        svc.append({"name": line(s.get("name"), 150), "description": line(s.get("description"), 1000), "unit": line(s.get("unit"), 20),
                    "price": str(cents(number(price, 2, f"Price of {line(s.get('name'), 60)}"))) if price else ""})
    out["services"] = svc
    return out


def _store(p, d):
    _write(p / PROFILE, json.dumps(d, ensure_ascii=False, indent=1))
    rows = [("Registration number", d["reg"]), ("Website", d["website"]), ("Email", d["email"]), ("Phone", d["phone"]),
            ("Address", d["address"]), ("VAT number", d["vat_nr"])]
    t = f"# {d['name']}\n\nThis is one of my companies.\n\n" + "\n".join(f"- {a}: {b}" for a, b in rows if b)
    if d["services"]:
        t += "\n\n## Services, products and prices\n"
        for s in d["services"]:
            price = f"{s['price']} EUR" + (f" per {s['unit']}" if s["unit"] else "") if s["price"] else "no fixed price"
            t += f"\n### {s['name']}\nPrice: {price}\n" + (s["description"] + "\n" if s["description"] else "")
    _note(p, "Company profile.md", t)
    t = f"# Clients of {d['name']}\n"
    for c in d["clients"]:
        rows = [("Contact person", c["contact"]), ("Address", c["address"]), ("Registration number", c["reg"]), ("VAT number", c["vat"]),
                ("Email", c["email"]), ("Phone", c["phone"])]
        t += f"\n## {c['name']}\n" + "\n".join(f"- {a}: {b}" for a, b in rows if b) + "\n"
    _note(p, "Clients.md", t)


def add_company(d):
    with files._lock:
        new = _clean(d, {"id": secrets.token_hex(6), "rev": 1, "services": [], "clients": [], "vat_text": "Exempt from VAT"})
        if any(c["name"].lower() == new["name"].lower() for c in companies()["companies"]):
            raise files.Bad("You already have a company with that name.")
        p = _top() / files.free_name(_top(), safe_name(new["name"]))
        p.mkdir()
        for n in (DOCS, SENT, RECEIVED, PORTFOLIO):
            (p / n).mkdir()
        _store(p, new)
    return new["id"]


def save_company(i, d):
    with files._lock:
        p, old = _find(i)
        if d.get("rev") != old["rev"]:
            raise files.Bad("These details changed in another tab. Reload the page, then try again.")
        new = _clean(d, old)
        new["rev"] += 1
        _store(p, new)
    return new["rev"]


def set_logo(i, raw):
    import io

    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 20_000_000
    if raw[:8] != b"\x89PNG\r\n\x1a\n" and raw[:3] != b"\xff\xd8\xff":
        raise files.Bad("Use a PNG or JPG picture.")
    try:
        im = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG"))
        if im.width * im.height > 20_000_000:
            raise ValueError
        im = im.convert("RGBA")
        im.thumbnail((1600, 800))
        out = io.BytesIO()
        im.save(out, "PNG")
    except Exception:  # whatever is wrong with the picture, the answer is the same
        raise files.Bad("That picture could not be read.")
    with files._lock:
        p = _find(i)[0] / LOGO
        tmp = files._temp(p.parent)
        with files.open_new(tmp) as f:
            f.write(out.getvalue())
        files.os.replace(tmp, p)


def logo(i):
    p = _find(i)[0] / LOGO
    return p if p.is_file() and not p.is_symlink() else None


# ---------- clients

def _client(d, i=None):
    c = {k: line(d.get(k), n) for k, n in CLIENT.items()}
    if not c["name"]:
        raise files.Bad("Write the client's name.")
    return {"id": i or secrets.token_hex(6), **c}


def save_client(i, d):
    with files._lock:
        p, co = _find(i)
        c = _client(d, d.get("id") or None)
        if any(x["name"].lower() == c["name"].lower() and x["id"] != c["id"] for x in co["clients"]):
            raise files.Bad("You already have a client with that name.")
        old = next((n for n, x in enumerate(co["clients"]) if x["id"] == c["id"]), None)
        if d.get("id") and old is None:
            raise files.Bad("That client is gone. Reload the page.")
        if old is None:
            co["clients"].append(c)
        else:
            co["clients"][old] = c
        co["clients"].sort(key=lambda x: x["name"].lower())
        _store(p, co)
    return c


def remove_client(i, cid):
    with files._lock:
        p, co = _find(i)
        co["clients"] = [c for c in co["clients"] if c["id"] != cid]
        _store(p, co)


HEADS = {"name": ("ettevõte", "company", "klient", "client", "customer", "nimi", "name"), "address": ("aadress", "address"),
         "reg": ("reg nr", "reg nr.", "registrikood", "registration", "registration nr", "reg"), "vat": ("vat", "kmkr", "km nr", "vat nr"),
         "email": ("email", "e-mail", "e-post"), "phone": ("tel", "tel.", "phone", "telefon"), "contact": ("kontakt", "contact")}


def read_clients(sheets):
    """Finds the client table in a spreadsheet: [[row, row...], ...]. Returns clean clients."""
    for rows in sheets:
        for n, row in enumerate(rows[:5]):
            head = [line(x).lower() for x in row]
            at = {k: next((head.index(w) for w in ws if w in head), None) for k, ws in HEADS.items()}
            if at["name"] is None or at["address"] is None and at["reg"] is None:
                continue
            out, seen = [], set()
            for r in rows[n + 1:]:
                get = {k: line(r[i], CLIENT[k]).strip(" ,;") if i is not None and i < len(r) else "" for k, i in at.items()}
                if get["name"] and get["name"].lower() not in seen:
                    seen.add(get["name"].lower())
                    out.append(get)
            if out:
                return out[:1000]
    raise files.Bad("No client table was found. The first row needs headings such as Klient, Aadress, Reg nr., VAT, EMAIL and Tel.")


def add_clients(i, rows):
    """Adds the clients that are not there yet."""
    with files._lock:
        p, co = _find(i)
        names, regs = {c["name"].lower() for c in co["clients"]}, {c["reg"] for c in co["clients"] if c["reg"]}
        n = 0
        for r in rows:
            c = _client(r)
            if c["name"].lower() in names or c["reg"] and c["reg"] in regs:
                continue
            names.add(c["name"].lower())
            co["clients"].append(c)
            n += 1
        co["clients"].sort(key=lambda x: x["name"].lower())
        _store(p, co)
    return n


# ---------- invoices

def _valid_number(n):
    return bool(re.fullmatch(r"20\d\d(0[1-9]|1[0-2])\d{5}", n or ""))


def _next(p, co, d: date, done):
    """YYYYMM and five digits. Each month starts at 10001. Numbers are never used twice."""
    month = d.strftime("%Y%m")
    used = {x["number"] for x in done} | {co["last_number"]}
    for sub in (SENT, DOCS):
        if (p / sub).is_dir() and not (p / sub).is_symlink():
            used |= {n for path, _ in files.walk(files.rel(p / sub)) for n in re.findall(r"(?<!\d)(20\d{9})(?!\d)", path.rsplit("/", 1)[-1])}
    last = max((int(n[6:]) for n in used if _valid_number(n) and n.startswith(month)), default=10000)
    if last < 10000:
        last = 10000
    if last >= 99999:
        raise files.Bad("There are no invoice numbers left this month.")
    return f"{month}{last + 1:05d}"


def build(i, b):
    """Checks everything and does the math. Returns (folder, company, invoice without a number)."""
    p, co = _find(i)
    client = next((c for c in co["clients"] if c["id"] == b.get("client")), None)
    if not client:
        raise files.Bad("Choose a client.")
    when = day(b.get("date"), "Invoice date")
    due = day(b["due"], "Due date") if b.get("due") else None
    if due and due < when:
        raise files.Bad("The due date is before the invoice date.")
    lines, total = [], Decimal(0)
    for n, x in enumerate(b.get("lines") or [], 1):
        text, link = line(x.get("text"), 300), line(x.get("link"), 500)
        if not text:
            raise files.Bad(f"Line {n}: write a description.")
        if link and not re.match(r"https?://[^\s]+$", link):
            raise files.Bad(f"Line {n}: the link must start with https://")
        out = {"heading": bool(x.get("heading")), "text": text, "link": link, "date": day(x["date"], f"Line {n}").isoformat() if x.get("date") else ""}
        if out["heading"]:
            out["note"] = line(x.get("note"), 20)
        else:
            qty, price = number(x.get("qty"), 3, f"Line {n} quantity"), cents(number(x.get("price"), 2, f"Line {n} price"))
            if not qty:
                raise files.Bad(f"Line {n}: the quantity is 0.")
            sum_ = cents(qty * price)
            total += sum_
            out.update(qty=format(qty.normalize(), "f"), unit=line(x.get("unit"), 20), price=str(price), sum=str(sum_))
        lines.append(out)
    if not any(not x["heading"] for x in lines):
        raise files.Bad("Add at least one service.")
    off = number(b.get("discount") or "0", 2, "Discount", Decimal(100))
    net = cents(total * (100 - off) / 100)
    rate = number(b.get("vat") if b.get("vat") not in (None, "") else co["vat_rate"], 2, "VAT", Decimal(50)) if co["vat_registered"] else Decimal(0)
    vat = cents(net * rate / 100)
    seller = {k: co[k] for k in ("name", "reg", "address", "email", "phone", "vat_nr", "vat_text", "vat_registered", "bank_name", "bank", "iban", "swift")}
    return p, co, {"date": when.isoformat(), "due": due.isoformat() if due else "", "lang": "en" if b.get("lang") == "en" else "et",
                   "note": line(b.get("note"), 500), "seller": seller, "client": client, "lines": lines, "subtotal": str(cents(total)),
                   "discount": format(off.normalize(), "f"), "net": str(net), "vat_rate": format(rate.normalize(), "f"), "vat": str(vat),
                   "total": str(net + vat)}


def year_total(co, done, year):
    t = sum((Decimal(x["net"]) for x in done if x["date"][:4] == year and not x.get("cancelled")), Decimal(0))
    return t + (Decimal(co["outside"]) if co["outside_year"] == year else 0)


def limit_note(co, done, inv):
    """What to tell a company that is not registered for VAT. (text, must agree)"""
    if co["vat_registered"]:
        return "", False
    t = year_total(co, done, inv["date"][:4]) + Decimal(inv["net"])
    if t > LIMIT:
        return f"With this invoice, {inv['date'][:4]} reaches {t} EUR. Over 40 000 EUR, VAT registration may be needed. Ask your accountant.", True
    for w in WARN:
        if t >= w:
            return f"With this invoice, {inv['date'][:4]} reaches {t} EUR. The VAT limit is 40 000 EUR.", False
    return "", False


def check(i, b):
    with files._lock:
        p, co, inv = build(i, b)
        done = _load(p / INVOICES, [])
        note, must = limit_note(co, done, inv)
        return {**inv, "number": _next(p, co, date.fromisoformat(inv["date"]), done), "warning": note, "must_agree": must}


def preview(i, b):
    from . import pdf
    inv = check(i, b)
    return pdf.make({**inv, "number": inv["number"]}, _find(i)[0] / LOGO, draft=True)


def _place(p, inv):
    """Put the PDF in its folder, unless it is there already."""
    from . import pdf
    box = _dir(_dir(p / SENT) / inv["date"][:4])
    name = inv["file"]
    if not (box / name).exists():
        raw = pdf.make(inv, p / LOGO)
        tmp = files._temp(box)
        try:
            with files.open_new(tmp) as f:
                f.write(raw)
                f.flush()
                files.os.fsync(f.fileno())
            files.put(tmp, box, name)
        finally:
            tmp.unlink(missing_ok=True)
    return files.rel(box / name)


def export(i, b):
    from . import pdf
    with files._lock:
        p, co, inv = build(i, b)
        done = _load(p / INVOICES, [])
        key = line(b.get("key"), 40)
        if len(key) < 16:
            raise files.Bad("Reload the page and try again.")
        old = next((x for x in done if x.get("key") == key), None)
        if old:  # the same click arrived twice
            return {"number": old["number"], "path": _place(p, old)}
        note, must = limit_note(co, done, inv)
        if must and not b.get("agree"):
            raise Ask(note)
        inv["number"] = _next(p, co, date.fromisoformat(inv["date"]), done)
        inv["key"], inv["made"] = key, time.time()
        word = "Invoice" if inv["lang"] == "en" else "Arve"
        inv["file"] = f"{word} {inv['number']} {safe_name(inv['client']['name'], 100)}.pdf"
        pdf.make(inv, p / LOGO)  # if it cannot be made, no number is used
        # the list is saved first: a number can be lost in a power cut, but never used twice
        done.append(inv)
        _write(p / INVOICES, json.dumps(done, ensure_ascii=False, indent=1))
        path = _place(p, inv)
        _list_note(p, co, done)
    return {"number": inv["number"], "path": path}


def reissue(i, num, b):
    """Change an invoice that was made already. It keeps its number. The old PDF is kept in a 'Replaced' folder."""
    from . import pdf
    with files._lock:
        p, co, inv = build(i, b)
        done = _load(p / INVOICES, [])
        old = next((x for x in done if x["number"] == num), None)
        if not old:
            raise files.Bad("That invoice is not in the list.")
        if inv["date"][:7].replace("-", "") != num[:6]:
            raise files.Bad(f"The date must stay in {num[:4]}-{num[4:6]}, because the number {num} belongs to that month.")
        note, must = limit_note(co, [x for x in done if x is not old], inv)
        if must and not b.get("agree"):
            raise Ask(note)
        word = "Invoice" if inv["lang"] == "en" else "Arve"
        inv.update(number=num, key=old.get("key", ""), made=old.get("made", 0), changed=time.time(),
                   file=f"{word} {num} {safe_name(inv['client']['name'], 100)}.pdf")
        if old.get("cancelled"):
            inv["cancelled"] = True
        pdf.make(inv, p / LOGO)  # if it cannot be made, nothing changes
        was = p / SENT / old["date"][:4] / old["file"]
        if was.is_file() and not was.is_symlink():
            box = _dir(was.parent / "Replaced")
            stem = was.name[:-4] if was.name.lower().endswith(".pdf") else was.name
            os.rename(was, box / files.free_name(box, f"{stem} replaced {time.strftime('%Y-%m-%d %H%M')}.pdf"))
        done[done.index(old)] = inv
        _write(p / INVOICES, json.dumps(done, ensure_ascii=False, indent=1))
        path = _place(p, inv)
        _list_note(p, co, done)
    return {"number": num, "path": path}


def _list_note(p, co, done):
    t = f"# Invoices sent by {co['name']}\n\n| Number | Date | Client | Total EUR | Status |\n|---|---|---|---|---|\n"
    for x in sorted(done, key=lambda x: x["number"], reverse=True):
        t += f"| {x['number']} | {x['date']} | {cell(x['client']['name'])} | {x['total']} | {'cancelled' if x.get('cancelled') else 'sent'} |\n"
    _note(p, "Invoices.md", t)


def invoices(i):
    p, co = _find(i)
    done = _load(p / INVOICES, [])
    year = str(date.today().year)
    out = [{**{k: x[k] for k in ("number", "date", "total", "lines", "discount", "lang", "note", "file")}, "client": x["client"]["id"],
            "client_name": x["client"]["name"], "cancelled": bool(x.get("cancelled")), "path": f"{files.rel(p)}/{SENT}/{x['date'][:4]}/{x['file']}"}
           for x in sorted(done, key=lambda x: x["number"], reverse=True)]
    return {"invoices": out, "year": year, "year_total": str(year_total(co, done, year)),
            "received": f"{files.rel(p)}/{RECEIVED}", "folder": files.rel(p)}


def cancel(i, num, on):
    with files._lock:
        p, co = _find(i)
        done = _load(p / INVOICES, [])
        x = next((x for x in done if x["number"] == num), None)
        if not x:
            raise files.Bad("That invoice is not in the list.")
        x["cancelled"] = bool(on)
        _write(p / INVOICES, json.dumps(done, ensure_ascii=False, indent=1))
        _list_note(p, co, done)


# ---------- portfolio

def add_portfolio(d):
    title = line(d.get("title"), 120)
    if not title:
        raise files.Bad("Write a title.")
    pics = [(x.get("name", ""), line(x.get("about"), 200)) for x in d.get("pictures", [])][:30]
    if any(not files.name_ok(n) for n, _ in pics) or len({n.lower() for n, _ in pics}) < len(pics):
        raise files.Bad("Two files have the same name, or a name is not allowed.")
    long = lambda k: re.sub(r"\n{3,}", "\n\n", str(d.get(k) or "").replace("\r", "").strip())[:5000]  # noqa: E731
    with files._lock:
        if d.get("company"):
            p, co = _find(d["company"])
            top, owner = _dir(p / PORTFOLIO), co["name"]
        else:
            top, owner = files.locate("portfolio"), ""
        box = top / files.free_name(top, safe_name(title))
        rows = [("Company", owner), ("Client", line(d.get("client"))), ("Date", line(d.get("date"), 40)), ("My role", line(d.get("role"))),
                ("Skills and tools", line(d.get("skills"), 400)), ("Link", line(d.get("link"), 500)),
                ("Can be shown publicly", "yes" if d.get("public") else "no")]
        t = f"# {title}\n\n" + "\n".join(f"- {a}: {b}" for a, b in rows if b) + "\n"
        for k, h in (("problem", "Problem"), ("did", "What I did"), ("result", "Result")):
            if long(k):
                t += f"\n## {h}\n\n{long(k)}\n"
        if pics:
            t += "\n## Files\n\n" + "\n".join(f"- [[{n}]]" + (f": {a}" if a else "") for n, a in pics) + "\n"
        box.mkdir()
        path = files.new_note(files.rel(box), safe_name(title) + ".md", t)
    return {"dir": files.rel(box), "path": path}
