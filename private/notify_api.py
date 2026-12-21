"""The web addresses for reminders and notifications."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import desktop

from . import notify, reminders, store

api = APIRouter(prefix="/api")
S = Field("", max_length=1000)


class Reminder(BaseModel):
    id: str = Field("", max_length=40)
    text: str = S
    date: str = S
    time: str = S
    repeat: str = S
    note: str = Field("", max_length=1000)


class Id(BaseModel):
    id: str = Field(max_length=40)


@api.get("/reminders")
def reminder_list():
    return {"reminders": reminders.reminders(), "repeats": reminders.REPEATS}


@api.post("/reminder")
def reminder_save(b: Reminder):
    d = b.model_dump(exclude_unset=True)
    if "date" in d or "time" in d:  # the form sends the day and the time apart
        d["when"] = ""
    r = reminders.save(d)
    notify.forget(r["id"])
    store.wake()
    return r


@api.post("/reminder/remove")
def reminder_remove(b: Id):
    reminders.remove(b.id)
    notify.forget(b.id)
    store.wake()
    return {"ok": True}


@api.post("/reminder/done")
def reminder_done(b: Id):
    r = reminders.complete(b.id)
    notify.forget(b.id)
    store.wake()
    return r or {}


@api.get("/today")
def today():
    """What Chat's home screen shows, inside My Space's own frame."""
    from datetime import date, timedelta

    from . import events, todo
    now = date.today()
    got = events.occurrences(now, now + timedelta(days=6))
    late = [{"list": x["name"], "list_id": x["id"], **it} for x in todo.lists() for it in x["items"]
            if it["due"] and not it["done"] and it["due"] < now.isoformat()]
    homes = [{"id": x["id"], "name": x["name"], "open": sum(1 for it in x["items"] if not it["done"]),
              "items": [it for it in x["items"] if not it["done"]][:8]} for x in todo.lists() if x.get("home")]
    return {"date": now.isoformat(), "today": [x for x in got if x["on"] == now.isoformat()],
            # an event of several days is listed once, on the day it starts
            "next": [x for x in got if x["on"] != now.isoformat() and x["kind"] != "todo" and x["day_of"][0] == 1][:8], "late": late[:10],
            "lists": homes,
            "any_lists": bool(todo.lists())}


@api.get("/notifications")
def notifications():
    return {"items": notify.refresh(), "desktop": desktop.running() and notify.settings()["desktop"] != "off"}


@api.get("/desktop")
def for_the_desktop():
    """The desktop notifier asks here with its own key (see the guard in main.py)."""
    desktop.since("", 0)  # notes that it is running
    return {"items": notify.desktop()}


class Snooze(BaseModel):
    id: str = Field(max_length=40)
    minutes: int = Field(0, ge=0, le=7 * 24 * 60)
    tomorrow: bool = False


@api.post("/notification/done")
def notification_done(b: Id):
    notify.done(b.id)
    store.wake()
    return {"items": notify.refresh()}


@api.post("/notification/snooze")
def notification_snooze(b: Snooze):
    notify.snooze(b.id, b.minutes, b.tomorrow)
    return {"items": notify.refresh()}


class Nothing(BaseModel):
    pass


@api.post("/notifications/done")
def notifications_done(_: Nothing):
    notify.done_all()
    store.wake()
    return {"items": notify.refresh()}


class Settings(BaseModel):
    lead: Literal[tuple(notify.LEADS)] = None  # type: ignore[valid-type]
    morning: str = Field(None, max_length=20)
    checkins: list[str] = Field(None, max_length=8)
    events: bool = None
    birthdays: bool = None
    todos: bool = None
    desktop: Literal["titles", "plain", "off"] = None  # type: ignore[assignment]


@api.get("/notify/settings")
def notify_settings():
    return {**notify.settings(), "leads": notify.LEADS, "running": desktop.running()}


@api.post("/notify/settings")
def notify_settings_save(b: Settings):
    return {**notify.save_settings(b.model_dump(exclude_unset=True)), "leads": notify.LEADS, "running": desktop.running()}
