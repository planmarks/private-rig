"""The web addresses for reminders and notifications."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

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


@api.get("/notifications")
def notifications():
    return {"items": notify.refresh()}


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


@api.get("/notify/settings")
def notify_settings():
    return {**notify.settings(), "leads": notify.LEADS}


@api.post("/notify/settings")
def notify_settings_save(b: Settings):
    return {**notify.save_settings(b.model_dump(exclude_unset=True)), "leads": notify.LEADS}
