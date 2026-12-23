"""Notifications: reminders that are due, events about to start, birthdays and to-dos of the day, and check-ins at set
times. The bell asks for them every half minute; nothing is sent anywhere else.

What was shown, ticked off or snoozed is kept in this program's own state folder."""
import json
import secrets
import threading
import time as clock_
from datetime import date, datetime, time, timedelta

from app import config

from . import business as biz
from . import dossier, events, files, household, letters, reminders

SETTINGS = ".notify.json"
DEFAULTS = {"lead": 15, "morning": "09:00", "checkins": ["08:00"], "events": True, "birthdays": True, "todos": True, "desktop": "titles"}
DESKTOP = ("titles", "plain", "off")  # what the desktop notifier may show
PLAIN = {"reminder": "⏰ A reminder", "event": "📅 An event", "birthday": "🎂 A birthday", "todo": "☐ A to-do", "checkin": "☀️ Your day", "home check": "🏠 Your home check", "letter": "✉️ A letter has no answer", "back": "↩️ Something was found again"}
LEADS = [0, 5, 10, 15, 30, 60, 120, 1440]  # minutes before an event
STALE = timedelta(hours=12)  # when the computer was off, older things are not brought up
KEEP = 300
_lock = threading.Lock()


def _state_file():
    return config.STATE / "notifications.json"


def settings():
    d = biz._load(biz._dir(files.ROOT / "me") / SETTINGS, {})
    out = {**DEFAULTS, **{k: d[k] for k in DEFAULTS if k in d}}
    if out["lead"] not in LEADS:
        out["lead"] = DEFAULTS["lead"]
    if out["desktop"] not in DESKTOP:
        out["desktop"] = "off"  # a broken file: show nothing
    return out


def save_settings(d):
    from .events import clock
    s = settings()
    if "lead" in d:
        if d["lead"] not in LEADS:
            raise files.Bad("Choose how early to be told about events.")
        s["lead"] = d["lead"]
    if "morning" in d:
        s["morning"] = clock(d["morning"], "Time for birthdays and to-dos") or DEFAULTS["morning"]
    if "checkins" in d:
        s["checkins"] = sorted({clock(t, "Check-in time") for t in d["checkins"][:8] if str(t).strip()})
    if d.get("desktop") in DESKTOP:
        s["desktop"] = d["desktop"]
    for k in ("events", "birthdays", "todos"):
        if k in d:
            s[k] = bool(d[k])
    biz._write(biz._dir(files.ROOT / "me") / SETTINGS, json.dumps(s, indent=1))
    return s


def _at(day, hhmm):
    return datetime.combine(day, time.fromisoformat(hhmm))


def summary(today):
    """The day in a few lines, for a check-in."""
    got = events.occurrences(today, today)
    ev = [x["title"] + (f" at {x['start']}" if x["start"] else "") for x in got if x["kind"] == "event"]
    bd = [x["title"] for x in got if x["kind"] == "birthday"]
    from . import todo
    due = [it for _, it in todo.due_items() if it["due"] <= today.isoformat()]
    late = sum(1 for it in due if it["due"] < today.isoformat())
    rem = [r["text"] + f" at {r['when'][11:]}" for r in reminders.reminders() if not r["done"] and r["when"][:10] == today.isoformat()]
    parts = []
    if ev:
        parts.append("Events: " + "; ".join(ev))
    if bd:
        parts.append("Birthdays: " + "; ".join(bd))
    if due:
        parts.append(f"To do: {len(due) - late} due today" + (f", {late} overdue" if late else ""))
    if rem:
        parts.append("Reminders: " + "; ".join(rem))
    return "\n".join(parts) or "Nothing is planned for today."


def _due(now):
    """What should be shown by now: [{key, at, title, text, kind, tab, ref}]."""
    s, out, today = settings(), [], now.date()
    for r in reminders.reminders():
        if not r["done"] and reminders.at(r) <= now:
            out.append({"key": f"rem:{r['id']}:{r['when']}", "at": reminders.at(r), "title": "⏰ " + r["text"],
                        "text": r["note"] or reminders.when_text(r), "kind": "reminder", "tab": "reminders", "ref": r["id"]})
    for x in events.occurrences(today - timedelta(days=1), today + timedelta(days=1)):
        on = date.fromisoformat(x["on"])
        if x["kind"] == "event" and s["events"]:
            if x["start"]:
                fire = _at(on, x["start"]) - timedelta(minutes=s["lead"])
                text = (f"Starts at {x['start']}" if x["day_of"][0] == 1 else f"Day {x['day_of'][0]} of {x['day_of'][1]}")
            else:
                fire, text = _at(on, s["morning"]), "Today" if x["day_of"][1] == 1 else f"Today, day {x['day_of'][0]} of {x['day_of'][1]}"
            item = {"title": "📅 " + x["title"], "text": text + (f", {x['place']}" if x["place"] else ""), "tab": "calendar"}
        elif x["kind"] == "birthday" and s["birthdays"]:
            fire = _at(on, s["morning"])
            item = {"title": "🎂 " + x["title"].replace("'s birthday", "'s birthday today"),
                    "text": "A good day to call or send a message.", "tab": "contacts"}
        elif x["kind"] == "todo" and s["todos"]:
            fire = _at(on, s["morning"])
            item = {"title": "☐ " + x["title"], "text": f"Due today, on {x['list']}", "tab": "todo"}
        else:
            continue
        if fire <= now < fire + STALE:
            out.append({**item, "key": f"{x['kind']}:{x['id']}:{x['on']}", "at": fire, "kind": x["kind"], "ref": x["id"]})
    for c in s["checkins"]:
        fire = _at(today, c)
        if fire <= now < fire + STALE:
            out.append({"key": f"checkin:{today}:{c}", "at": fire, "title": f"☀️ Your day, {c}", "text": summary(today), "kind": "checkin",
                        "tab": "calendar", "ref": ""})
    return out + household.notices(now) + letters.notices(now) + dossier.notices(now)


def _load():
    try:
        d = json.loads(_state_file().read_text(encoding="utf-8"))
        if isinstance(d.get("items"), list) and isinstance(d.get("seen"), dict):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"items": [], "seen": {}}


def _save(d):
    config.atomic_write(_state_file(), json.dumps(d, ensure_ascii=False))


def refresh(now=None):
    """Makes the new notifications. Returns the ones to show now, newest first."""
    now = now or datetime.now()
    with _lock:
        d = _load()
        try:
            due = _due(now)
        except files.Bad:  # a broken settings file: show what there was
            due = []
        for x in due:
            if x["key"] in d["seen"]:
                continue
            d["seen"][x["key"]] = clock_.time()
            d["items"].append({"id": secrets.token_hex(8), **{k: x[k] for k in ("key", "title", "text", "kind", "tab", "ref")},
                               "at": x["at"].timestamp(), "snooze": 0, "done": False})
        week = clock_.time() - 8 * 86400
        d["seen"] = {k: v for k, v in d["seen"].items() if v > week}
        d["items"] = [x for x in d["items"] if not x["done"] or x["at"] > week][-KEEP:]
        _save(d)
    t = now.timestamp()
    show = [x for x in d["items"] if not x["done"] and x["snooze"] <= t]
    return sorted(show, key=lambda x: -max(x["at"], x["snooze"]))


def desktop():
    """For the desktop notifier: titles, or only the kind of thing. Never notes, places or the day's summary."""
    how = settings()["desktop"]
    if how == "off":
        return []
    return [{"key": f"{x['id']}:{x['snooze']:g}", "tab": x["tab"], "title": x["title"] if how == "titles" else PLAIN.get(x["kind"], "Something")}
            for x in refresh()]


def _change(i, fn):
    with _lock:
        d = _load()
        x = next((x for x in d["items"] if x["id"] == i), None)
        if not x:
            raise files.Bad("That notification is gone.")
        fn(x)
        _save(d)
    return x


def done(i):
    x = _change(i, lambda x: x.update(done=True))
    if x["kind"] == "reminder":  # the reminder itself is done too, or moves to its next time
        reminders.complete(x["ref"])
    return x


def snooze(i, minutes=0, tomorrow=False):
    if tomorrow:
        t = _at(date.today() + timedelta(days=1), settings()["morning"]).timestamp()
    else:
        t = clock_.time() + minutes * 60
    return _change(i, lambda x: x.update(snooze=t))


def done_all():
    with _lock:
        d = _load()
        refs = [x["ref"] for x in d["items"] if not x["done"] and x["kind"] == "reminder"]
        for x in d["items"]:
            x["done"] = True
        _save(d)
    for r in refs:
        reminders.complete(r)


def forget(ref):
    """A reminder was changed or removed: its open notification goes."""
    with _lock:
        d = _load()
        d["items"] = [x for x in d["items"] if x["done"] or x["ref"] != ref]
        _save(d)
