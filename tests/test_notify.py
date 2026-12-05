from datetime import date, datetime, time, timedelta

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c  # noqa: F401

from app import config
from private import events, files, notify, reminders, todo

ROOT = files.ROOT
TODAY = date.today()
TEN = datetime.combine(TODAY, time(10, 0))
TOMORROW = (TODAY + timedelta(days=1)).isoformat()


@pytest.fixture()
def empty(c):  # noqa: F811
    def clear():
        for r in reminders.reminders():
            reminders.remove(r["id"])
        for e in events.events():
            events.remove(e["id"])
        for x in todo.lists():
            todo.remove_list(x["id"])
        for x in c.get("/api/contacts").json()["contacts"]:
            c.post("/api/contact/remove", json={"id": x["id"]})
        (config.STATE / "notifications.json").unlink(missing_ok=True)
        (ROOT / "me" / notify.SETTINGS).unlink(missing_ok=True)
    clear()
    yield
    clear()


def test_reminders(c, empty):  # noqa: F811
    r = c.post("/api/reminder", json={"text": "Call the bank", "date": TOMORROW, "time": "9.30", "note": "about the card"}).json()
    assert r["when"] == TOMORROW + "T09:30" and not r["done"]
    assert "## Call the bank" in (ROOT / "me" / reminders.NOTE).read_text(encoding="utf-8")
    got = c.get("/api/events", params={"start": TOMORROW, "end": TOMORROW}).json()["items"]
    assert [(x["title"], x["kind"], x["start"]) for x in got] == [("Call the bank", "reminder", "09:30")]
    r2 = c.post("/api/reminder", json={"id": r["id"], "text": "Call the bank again"}).json()
    assert r2["when"] == r["when"]  # only the text was changed
    c.post("/api/reminder/done", json={"id": r["id"]})
    assert reminders.reminders()[0]["done"]
    w = c.post("/api/reminder", json={"text": "Water plants", "date": "2026-01-31", "time": "08:00", "repeat": "monthly"}).json()
    c.post("/api/reminder/done", json={"id": w["id"]})
    nxt = next(x for x in reminders.reminders() if x["id"] == w["id"])
    assert not nxt["done"] and nxt["when"] > datetime.now().isoformat()[:16] and nxt["when"][11:] == "08:00"
    for bad in ({"text": ""}, {"text": "x", "date": "soon"}, {"text": "x", "date": TOMORROW, "time": "26:00"}):
        assert c.post("/api/reminder", json=bad).status_code == 400, bad


def test_notifications_come_once_and_can_wait(c, empty):  # noqa: F811
    notify.save_settings({"lead": 15, "morning": "09:00", "checkins": ["08:00", "20:00"]})
    reminders.save({"text": "Take pills", "date": TODAY.isoformat(), "time": "09:30"})
    reminders.save({"text": "Later thing", "date": TODAY.isoformat(), "time": "11:00"})
    events.save({"title": "Dentist", "date": TODAY.isoformat(), "start": "10:10", "place": "Tartu"})
    events.save({"title": "Lunch", "date": TODAY.isoformat(), "start": "13:00"})
    events.save({"title": "Yesterday's thing", "date": (TODAY - timedelta(days=1)).isoformat(), "start": "09:00"})
    c.post("/api/contact", json={"first": "Mari", "last": "Tamm", "birthday": f"1950-{TODAY:%m-%d}"})
    s = todo.save_list({"name": "Home"})
    todo.save_item(s["id"], {"text": "Pay rent", "due": TODAY.isoformat()})
    got = notify.refresh(TEN)
    titles = sorted(x["title"] for x in got)
    assert titles == sorted(["⏰ Take pills", "📅 Dentist", f"🎂 Mari Tamm's birthday today (turns {TODAY.year - 1950})", "☐ Pay rent",
                             "☀️ Your day, 08:00"]), titles
    day = next(x for x in got if x["kind"] == "checkin")["text"]
    assert "Dentist at 10:10" in day and "Lunch at 13:00" in day and "Mari Tamm" in day and "To do: 1 due today" in day and "Take pills at 09:30" in day
    assert "Starts at 10:10, Tartu" in next(x for x in got if x["title"] == "📅 Dentist")["text"]
    assert len(notify.refresh(TEN)) == 5  # not twice
    pills = next(x for x in got if x["kind"] == "reminder")
    c.post("/api/notification/done", json={"id": pills["id"]})
    assert next(r for r in reminders.reminders() if r["text"] == "Take pills")["done"]  # the reminder is done too
    dentist = next(x for x in got if x["title"] == "📅 Dentist")
    assert c.post("/api/notification/snooze", json={"id": dentist["id"], "tomorrow": True}).status_code == 200
    assert "📅 Dentist" not in [x["title"] for x in notify.refresh(TEN)]
    assert "📅 Dentist" in [x["title"] for x in notify.refresh(TEN + timedelta(days=1, hours=2))]  # back after the wait
    assert "📅 Lunch" in [x["title"] for x in notify.refresh(TEN.replace(hour=12, minute=50))]
    c.post("/api/notifications/done", json={})
    assert notify.refresh(TEN.replace(hour=12, minute=55)) == []
    assert c.post("/api/notification/done", json={"id": "nope"}).status_code == 400


def test_settings(c, empty):  # noqa: F811
    s = c.get("/api/notify/settings").json()
    assert s["lead"] == 15 and s["checkins"] == ["08:00"] and 30 in s["leads"]
    s = c.post("/api/notify/settings", json={"lead": 60, "checkins": ["21:00", "7:30", "7.30"], "birthdays": False}).json()
    assert s["lead"] == 60 and s["checkins"] == ["07:30", "21:00"] and not s["birthdays"] and s["events"]
    assert c.post("/api/notify/settings", json={"lead": 7}).status_code == 422
    assert c.post("/api/notify/settings", json={"checkins": ["noon"]}).status_code == 400


def test_bell_page_is_only_framed_by_chat(c):  # noqa: F811
    assert "frame-ancestors http://localhost:8080" in c.get("/bell").headers["content-security-policy"]
    assert "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]
    assert c.get("/bell.js").status_code == 200 and c.get("/reminders.js").status_code == 200


def test_ask_sets_a_reminder_after_the_click(c, empty, model, monkeypatch):  # noqa: F811
    model.append({"text": "Call grandma", "date": TOMORROW})
    text, end = said(c, "Remind me to call grandma tomorrow")
    t = datetime.fromisoformat(TOMORROW)
    assert end["state"] == "ready" and ["When", f"{t:%a} {t.day} {t:%b %Y}, 09:00"] in end["card"]["rows"] and "9:00" in end["card"]["note"]
    model.append({"time": "10:00"})
    _, end = said(c, "make it 10", end["draft"])
    assert ["Remind me to", "Call grandma"] in end["card"]["rows"] and not end["card"]["note"]
    assert not reminders.reminders()
    assert c.post(f"/api/action/{end['draft']}/do", json={}).status_code == 200
    [r] = reminders.reminders()
    assert r["when"] == TOMORROW + "T10:00"
    model.append({"text": "Stretch", "date": "2020-01-01", "time": "10:00"})
    text, end = said(c, "Remind me to stretch on 1 January 2020 at 10")
    assert end["state"] == "asking" and "already passed" in text
    monkeypatch.setattr("private.ask.models", None)
    _, text, _ = asked(c, "What reminders do I have?")
    assert "1 reminder" in text and "Call grandma" in text


def test_reminder_requests_go_to_my_space():
    from app import router
    from private import actions
    assert router.changes_space("Remind me to call grandma tomorrow at 10")
    assert not router.changes_space("What reminders do I have?")
    assert actions.kind_of("Remind me to buy milk at 6") == "reminder"
    assert actions.kind_of("Remind me to add milk to my shopping list") == "reminder"
    assert actions.kind_of("Add milk to my shopping list") == "todo"
    assert actions.kind_of("Which reminders are left?") is None
