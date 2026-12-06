"""Calendar events. They sit in a hidden file in About me; a readable note, Calendar.md, is made from them for you and for
Ask. Birthdays are not stored here: they come from Contacts.

My Space cannot go online, so events from Google Calendar come in as an exported .ics file."""
import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone

from . import business as biz
from . import contacts as people
from . import files

FILE, NOTE = ".events.json", "Calendar.md"
REPEATS = {"": "Does not repeat", "daily": "Every day", "weekly": "Every week", "monthly": "Every month", "yearly": "Every year"}
TEXT = {"title": 150, "place": 300, "notes": 2000, "uid": 300}
MOST = 5000
WIDEST = 400  # days shown at once


def _folder():
    return biz._dir(files.ROOT / "me")


def _all():
    d = biz._load(_folder() / FILE, [])
    return [e for e in d if isinstance(e, dict) and e.get("id")]


def events():
    return sorted(_all(), key=lambda e: (e["date"], e["start"], e["title"].lower()))


# ---------- checking what is typed

def day(v, what="Date"):
    t = biz.line(v, 40)
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", t) or re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", t)
    try:
        if m and len(m[1]) == 4:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        elif m:
            d = date(int(m[3]), int(m[2]), int(m[1]))
        else:
            raise ValueError
    except ValueError:
        raise files.Bad(f"{what}: choose a date, such as 2026-12-24.")
    if not 1990 <= d.year <= 2100:
        raise files.Bad(f"{what}: check the year.")
    return d.isoformat()


def clock(v, what="Time"):
    """'09:30' from 9, 9.30, 930, 9:30 pm. '' if empty."""
    t = biz.line(v, 20).lower().replace(" ", "")
    if not t:
        return ""
    m = re.fullmatch(r"(\d{1,2})(?:[:.]?(\d\d))?(am|pm)?", t)
    if not m:
        raise files.Bad(f"{what}: write a time such as 9:30 or 14:00.")
    h, mi = int(m[1]), int(m[2] or 0)
    if m[3] == "pm" and h < 12:
        h += 12
    if m[3] == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        raise files.Bad(f"{what}: that time does not exist.")
    return f"{h:02d}:{mi:02d}"


def clean(d, old=None):
    old = old or {}
    get = lambda k: d.get(k, old.get(k, ""))  # noqa: E731
    out = {"id": old.get("id") or secrets.token_hex(6)}
    for k, n in TEXT.items():
        out[k] = biz.line(get(k), n) if k != "notes" else str(get(k) or "").replace("\r", "").strip()[:n]
    if not out["title"]:
        raise files.Bad("Write what the event is.")
    out["date"] = day(get("date"))
    out["end_date"] = day(get("end_date"), "Last day") if get("end_date") else ""
    if out["end_date"] and out["end_date"] < out["date"]:
        raise files.Bad("The last day is before the first day.")
    if out["end_date"] == out["date"]:
        out["end_date"] = ""
    out["start"] = clock(get("start"), "Start")
    out["end"] = clock(get("end"), "End") if out["start"] else ""
    if out["end"] and out["end"] <= out["start"] and not out["end_date"]:
        raise files.Bad("The event ends before it starts.")
    out["repeat"] = get("repeat") if get("repeat") in REPEATS else ""
    out["until"] = day(get("until"), "Repeats until") if out["repeat"] and get("until") else ""
    return out


# ---------- saving

def save(d):
    with files._lock:
        rows = _all()
        at = next((n for n, x in enumerate(rows) if d.get("id") and x["id"] == d["id"]), None)
        if d.get("id") and at is None:
            raise files.Bad("That event is gone. Reload the page.")
        e = clean(d, rows[at] if at is not None else None)
        if at is None:
            if len(rows) >= MOST:
                raise files.Bad(f"You can keep up to {MOST} events.")
            rows.append(e)
        else:
            rows[at] = e
        _store(rows)
    return e


def remove(i):
    with files._lock:
        _store([e for e in _all() if e["id"] != i])


def add_many(found):
    """Adds events that are not there yet: the same calendar entry (uid) or the same title, day and time is skipped."""
    with files._lock:
        rows, n = _all(), 0
        uids = {e["uid"] for e in rows if e.get("uid")}
        same = {(e["title"].lower(), e["date"], e["start"]) for e in rows}
        for d in found:
            try:
                e = clean(d)
            except files.Bad:
                continue
            if e["uid"] and e["uid"] in uids or (e["title"].lower(), e["date"], e["start"]) in same or len(rows) >= MOST:
                continue
            uids.add(e["uid"])
            same.add((e["title"].lower(), e["date"], e["start"]))
            rows.append(e)
            n += 1
        _store(rows)
    return n


# ---------- what happens on which day

def _on(e, d, first):
    """Does a repeating event fall on day d? first is its first day."""
    if d < first or e["until"] and d.isoformat() > e["until"]:
        return False
    r = e["repeat"]
    return (r == "daily" or r == "weekly" and (d - first).days % 7 == 0 or r == "monthly" and d.day == first.day
            or r == "yearly" and (d.month, d.day) == (first.month, first.day))


def occurrences(a, b):
    """Everything from day a to day b (dates), birthdays included, in order."""
    b = min(b, a + timedelta(days=WIDEST))
    out = []
    for e in _all():
        first = date.fromisoformat(e["date"])
        if not e["repeat"]:
            last = date.fromisoformat(e["end_date"]) if e["end_date"] else first
            d = max(first, a)
            while d <= min(last, b):
                out.append({**e, "on": d.isoformat(), "kind": "event", "day_of": [(d - first).days + 1, (last - first).days + 1]})
                d += timedelta(days=1)
            continue
        if e["repeat"] == "yearly" and first.month == 2 and first.day == 29:
            first = first.replace(day=28)
        d = max(first, a)
        while d <= b:
            if _on(e, d, first):
                out.append({**e, "on": d.isoformat(), "kind": "event", "day_of": [1, 1]})
            d += timedelta(days=1)
    from . import reminders, todo
    for r in reminders.reminders():
        if r["done"]:
            continue
        first, hm = date.fromisoformat(r["when"][:10]), r["when"][11:]
        d = max(first, a)
        while d <= b:
            if d == first or r["repeat"] and _on({**r, "until": ""}, d, first):
                out.append({"id": r["id"], "title": r["text"], "on": d.isoformat(), "start": hm, "end": "", "place": "", "notes": r["note"],
                            "repeat": r["repeat"], "kind": "reminder", "day_of": [1, 1]})
            if not r["repeat"]:
                break
            d += timedelta(days=1)
    for lst in todo.lists():
        for it in lst["items"]:
            if it["due"] and not it["done"] and a.isoformat() <= it["due"] <= b.isoformat():
                out.append({"id": it["id"], "title": it["text"], "on": it["due"], "start": "", "end": "", "place": "", "notes": it["note"],
                            "repeat": "", "kind": "todo", "list": lst["name"], "list_id": lst["id"], "day_of": [1, 1]})
    for c in people.contacts():
        if not c["birthday"]:
            continue
        y, m, dd = (None, *map(int, c["birthday"][2:].split("-"))) if c["birthday"].startswith("--") else map(int, c["birthday"].split("-"))
        for year in range(a.year, b.year + 1):
            try:
                d = date(year, m, dd)
            except ValueError:
                d = date(year, 2, 28)
            if a <= d <= b:
                age = f" turns {year - y}" if y else ""
                out.append({"id": c["id"], "title": f"{people.name(c)}'s birthday" + (f" ({age.strip()})" if age else ""), "on": d.isoformat(),
                            "start": "", "end": "", "place": "", "notes": "", "repeat": "yearly", "kind": "birthday", "day_of": [1, 1]})
    return sorted(out, key=lambda x: (x["on"], x["start"] or "", x["title"].lower()))


def when(e, on=None):
    d = date.fromisoformat(on or e["date"])
    t = f"{d:%a} {d.day} {d:%b %Y}"
    if e.get("end_date") and not on:
        last = date.fromisoformat(e["end_date"])
        t += f" to {last:%a} {last.day} {last:%b %Y}"
    if e["start"]:
        t += f", {e['start']}" + (f"–{e['end']}" if e["end"] else "")
    return t


def line(x):
    """One occurrence as text, for lists."""
    t = when(x, x["on"]) + ": " + {"todo": "To do: ", "reminder": "Reminder: "}.get(x.get("kind"), "") + x["title"]
    if x.get("day_of", [1, 1])[1] > 1:
        t += f" (day {x['day_of'][0]} of {x['day_of'][1]})"
    return t + (f" ({x['place']})" if x.get("place") else "")


def describe(e):
    rows = [("When", when(e))]
    if e["repeat"]:
        rows.append(("Repeats", REPEATS[e["repeat"]].lower() + (f", until {e['until']}" if e["until"] else "")))
    return rows + [(a, b) for a, b in (("Place", e["place"]), ("Notes", e["notes"])) if b]


def _store(rows):
    rows.sort(key=lambda e: (e["date"], e["start"], e["title"].lower()))
    biz._write(_folder() / FILE, json.dumps(rows, ensure_ascii=False, indent=1))
    t = "# Calendar\n\nMy events. Birthdays are in Contacts.\n"
    for e in rows:
        t += f"\n## {e['title']}\n" + "\n".join(f"- {a}: {b}".replace("\n", " ") for a, b in describe(e)) + "\n"
    biz._note(_folder(), NOTE, t)


# ---------- import from an .ics file (Google Calendar: Settings, Import and export, Export)

def _unescape(v):
    return re.sub(r"\\([,;:\\nN])", lambda m: "\n" if m[1] in "nN" else m[1], v)


def _moment(v, params):
    """(date, 'HH:MM') in this computer's time, from an .ics value."""
    v = v.strip()
    if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", v):
        return date(int(v[:4]), int(v[4:6]), int(v[6:8])), ""
    dt = datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    if v.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    elif m := re.search(r"TZID=([^;:]+)", params):
        try:
            from zoneinfo import ZoneInfo
            dt = dt.replace(tzinfo=ZoneInfo(m[1].strip('"'))).astimezone().replace(tzinfo=None)
        except Exception:  # an unknown zone: the time as it is written
            pass
    return dt.date(), f"{dt:%H:%M}"


def read_ics(raw):
    text = raw.decode("utf-8-sig", "replace")
    out, e, old = [], None, (date.today() - timedelta(days=365)).isoformat()
    for line_ in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        if ":" not in line_:
            continue
        head, v = line_.split(":", 1)
        key, params = head.split(";")[0].upper(), ";".join(head.split(";")[1:])
        if key == "BEGIN" and v.strip().upper() == "VEVENT":
            e = {"title": "", "place": "", "notes": "", "uid": "", "repeat": "", "until": "", "end_date": "", "end": "", "_skip": False}
        elif e is None:
            continue
        elif key == "END" and v.strip().upper() == "VEVENT":
            if e.pop("_skip") or not e.get("date"):
                e = None
                continue
            if not e["repeat"] and (e["end_date"] or e["date"]) < old:
                e = None  # long past: not brought in
                continue
            out.append(e)
            e = None
        elif key == "BEGIN":  # an alarm inside the event: its lines are not the event's
            e["_skip"] = e["_skip"] or v.strip().upper() not in ("VALARM",)
            e["_alarm"] = True
        elif e.get("_alarm"):
            if key == "END":
                e.pop("_alarm")
        elif key == "SUMMARY":
            e["title"] = _unescape(v).strip() or "(no title)"
        elif key == "LOCATION":
            e["place"] = _unescape(v).strip()
        elif key == "DESCRIPTION":
            e["notes"] = _unescape(v).strip()[:2000]
        elif key == "UID":
            e["uid"] = v.strip()[:300]
        elif key == "STATUS" and v.strip().upper() == "CANCELLED":
            e["_skip"] = True
        elif key in ("DTSTART", "DTEND"):
            try:
                d, t = _moment(v, params)
            except ValueError:
                e["_skip"] = True
                continue
            if key == "DTSTART":
                e["date"], e["start"] = d.isoformat(), t
            else:
                e["_end"] = (d, t)
        elif key == "RRULE":
            r = dict(x.split("=", 1) for x in v.upper().split(";") if "=" in x)
            if r.get("FREQ", "").lower() in REPEATS and r.get("INTERVAL", "1") == "1" and "BYSETPOS" not in r \
                    and not (r.get("FREQ") == "WEEKLY" and len(r.get("BYDAY", "").split(",")) > 1):
                e["repeat"] = r["FREQ"].lower()
                if "UNTIL" in r:
                    e["until"] = f"{r['UNTIL'][:4]}-{r['UNTIL'][4:6]}-{r['UNTIL'][6:8]}"
            else:  # a rule this calendar cannot show: only the first time is brought in
                e["notes"] = (e["notes"] + "\n(Repeats in a way My Space cannot show. Only the first time is here.)").strip()
    for e in out:
        end = e.pop("_end", None)
        if end:
            d, t = end
            if not e["start"]:  # an all-day event ends the day before its end
                d -= timedelta(days=1)
            if d.isoformat() > e["date"]:
                e["end_date"] = d.isoformat()
            e["end"] = t if e["start"] and t else ""
    return out


def read(raw):
    got = read_ics(raw)
    out = []
    for d in got[:MOST]:
        try:
            out.append(clean(d))
        except files.Bad:
            continue
    if not out:
        raise files.Bad("No events were found in this file. In Google Calendar, use Settings, Import and export, Export.")
    return out
