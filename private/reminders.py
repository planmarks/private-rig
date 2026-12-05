"""Reminders: something to be told about at a set time. They sit in a hidden file in About me; a readable note,
Reminders.md, is made from them for you and for Ask. notify.py tells you when they are due."""
import json
import secrets
import time
from datetime import date, datetime, timedelta

from . import business as biz
from . import files

FILE, NOTE = ".reminders.json", "Reminders.md"
REPEATS = {"": "Once", "daily": "Every day", "weekly": "Every week", "monthly": "Every month", "yearly": "Every year"}
MOST = 2000


def _folder():
    return biz._dir(files.ROOT / "me")


def _all():
    d = biz._load(_folder() / FILE, [])
    return [r for r in d if isinstance(r, dict) and r.get("id")]


def reminders():
    return sorted(_all(), key=lambda r: (r["done"], r["when"]))


def at(r):
    return datetime.fromisoformat(r["when"])


def clean(d, old=None):
    from .events import clock, day
    old = old or {}
    get = lambda k: d.get(k, old.get(k, ""))  # noqa: E731
    text = biz.line(get("text"), 200)
    if not text:
        raise files.Bad("Write what to remind you about.")
    when = str(get("when") or "")
    on = day(when[:10] or get("date"), "Day")
    t = clock(when[11:16] if len(when) > 10 else get("time"), "Time") or "09:00"
    repeat = get("repeat") if get("repeat") in REPEATS else ""
    return {"id": old.get("id") or secrets.token_hex(6), "text": text, "when": f"{on}T{t}", "repeat": repeat,
            "note": str(get("note") or "").replace("\r", "").strip()[:1000], "done": bool(get("done")), "made": old.get("made") or time.time()}


def next_time(r, after=None):
    """The next time a repeating reminder is due, later than after (now)."""
    after = after or datetime.now()
    t, step = at(r), r["repeat"]
    n = 0
    while t <= after and n < 5000:
        n += 1
        if step == "daily":
            t += timedelta(days=1)
        elif step == "weekly":
            t += timedelta(days=7)
        elif step in ("monthly", "yearly"):
            y, m = (t.year, t.month + 1) if step == "monthly" else (t.year + 1, t.month)
            y, m = (y + 1, 1) if m == 13 else (y, m)
            first = date.fromisoformat(r["when"][:10])
            for dd in (first.day, 30, 29, 28):  # the 31st in a short month: the month's last day
                try:
                    t = t.replace(year=y, month=m, day=dd)
                    break
                except ValueError:
                    continue
        else:
            break
    return t


# ---------- saving

def save(d):
    with files._lock:
        rows = _all()
        i = next((n for n, x in enumerate(rows) if d.get("id") and x["id"] == d["id"]), None)
        if d.get("id") and i is None:
            raise files.Bad("That reminder is gone. Reload the page.")
        r = clean(d, rows[i] if i is not None else None)
        if i is None:
            if len(rows) >= MOST:
                raise files.Bad(f"You can keep up to {MOST} reminders.")
            rows.append(r)
        else:
            rows[i] = r
        _store(rows)
    return r


def remove(i):
    with files._lock:
        _store([r for r in _all() if r["id"] != i])


def complete(i):
    """Done: a repeating reminder moves to its next time, the others are ticked off. Returns it, or None."""
    with files._lock:
        rows = _all()
        r = next((x for x in rows if x["id"] == i), None)
        if not r:
            return None
        if r["repeat"]:
            r["when"] = next_time(r, max(datetime.now(), at(r))).isoformat(timespec="minutes")
        else:
            r["done"] = True
        _store(rows)
    return r


def when_text(r):
    t = at(r)
    return f"{t:%a} {t.day} {t:%b %Y}, {t:%H:%M}" + (f" ({REPEATS[r['repeat']].lower()})" if r["repeat"] else "")


def _store(rows):
    rows.sort(key=lambda r: (r["done"], r["when"]))
    biz._write(_folder() / FILE, json.dumps(rows, ensure_ascii=False, indent=1))
    t = "# Reminders\n"
    for r in rows:
        t += f"\n## {r['text']}\n- When: {when_text(r)}\n" + ("- Done\n" if r["done"] else "") \
            + (f"- Note: {r['note']}\n".replace("\n", " ").rstrip() + "\n" if r["note"] else "")
    biz._note(_folder(), NOTE, t)
