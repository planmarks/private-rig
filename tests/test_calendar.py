from datetime import date, timedelta

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c  # noqa: F401

from private import events, files

ROOT = files.ROOT
TODAY = date.today()


def day(n):
    return (TODAY + timedelta(days=n)).isoformat()


@pytest.fixture()
def empty(c):  # noqa: F811
    def clear():
        for e in events.events():
            c.post("/api/event/remove", json={"id": e["id"]})
        for x in c.get("/api/contacts").json()["contacts"]:
            c.post("/api/contact/remove", json={"id": x["id"]})
    clear()
    yield
    clear()


def items(c, a, b):  # noqa: F811
    return c.get("/api/events", params={"start": a, "end": b}).json()["items"]


def test_add_change_repeat_and_remove(c, empty):  # noqa: F811
    e = c.post("/api/event", json={"title": "Dentist", "date": day(2), "start": "9.30", "end": "10:15", "place": "Tartu"}).json()
    assert e["start"] == "09:30" and e["end"] == "10:15"
    note = (ROOT / "me" / events.NOTE).read_text(encoding="utf-8")
    assert "## Dentist" in note and "09:30–10:15" in note and "Place: Tartu" in note
    c.post("/api/event", json={"title": "Choir", "date": day(0), "start": "7pm", "repeat": "weekly", "until": day(14)})
    c.post("/api/event", json={"title": "Trip", "date": day(3), "end_date": day(5)})
    got = items(c, day(0), day(30))
    assert [x["on"] for x in got if x["title"] == "Choir"] == [day(0), day(7), day(14)]
    assert [x["day_of"] for x in got if x["title"] == "Trip"] == [[1, 3], [2, 3], [3, 3]]
    assert c.post("/api/event", json={**e, "title": "Dentist again"}).json()["id"] == e["id"]
    for bad in ({"title": "", "date": day(1)}, {"title": "X", "date": "soon"}, {"title": "X", "date": day(1), "start": "25:00"},
                {"title": "X", "date": day(1), "start": "10:00", "end": "09:00"}, {"title": "X", "date": day(2), "end_date": day(1)}):
        assert c.post("/api/event", json=bad).status_code == 400, bad
    c.post("/api/event/remove", json={"id": e["id"]})
    assert "Dentist again" not in [x["title"] for x in items(c, day(0), day(30))]


def test_birthdays_come_from_contacts(c, empty):  # noqa: F811
    b = TODAY + timedelta(days=4)
    c.post("/api/contact", json={"first": "Mari", "last": "Tamm", "birthday": f"1950-{b:%m-%d}"})
    [x] = items(c, day(0), day(10))
    assert x["kind"] == "birthday" and x["on"] == b.isoformat() and f"turns {b.year - 1950}" in x["title"]


ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:a1@google.com
DTSTART;TZID=Europe/Tallinn:{d1}T100000
DTEND;TZID=Europe/Tallinn:{d1}T113000
SUMMARY:Meeting with Jaan\\, Mets AS
LOCATION:Pikk 1
DESCRIPTION:Bring the\\ncontract
BEGIN:VALARM
ACTION:DISPLAY
DESCRIPTION:This is an alarm
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:a2@google.com
DTSTART;VALUE=DATE:{d2}
DTEND;VALUE=DATE:{d3}
SUMMARY:Holiday
RRULE:FREQ=YEARLY
END:VEVENT
BEGIN:VEVENT
UID:a3@google.com
DTSTART;VALUE=DATE:20100101
SUMMARY:Long ago
END:VEVENT
BEGIN:VEVENT
UID:a4@google.com
DTSTART;VALUE=DATE:{d2}
SUMMARY:Cancelled one
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR
"""


def test_import(c, empty):  # noqa: F811
    f = lambda n: day(n).replace("-", "")  # noqa: E731
    raw = ICS.format(d1=f(1), d2=f(2), d3=f(4)).replace("\n", "\r\n").encode()
    got = c.post("/api/events/read?name=cal.ics", content=raw).json()
    assert [x["title"] for x in got] == ["Meeting with Jaan, Mets AS", "Holiday"]
    m, h = got
    assert m["date"] == day(1) and m["place"] == "Pikk 1" and m["notes"] == "Bring the\ncontract" and m["uid"] == "a1@google.com"
    assert h["end_date"] == day(3) and h["repeat"] == "yearly" and h["start"] == ""
    assert c.post("/api/events/add", json={"events": got}).json() == {"added": 2}
    assert c.post("/api/events/add", json={"events": got}).json() == {"added": 0}
    e = next(x for x in events.events() if x["uid"])
    c.post("/api/event", json={"id": e["id"], "title": "Renamed"})  # editing keeps where it came from
    assert next(x for x in events.events() if x["id"] == e["id"])["uid"] == e["uid"]
    assert c.post("/api/events/read?name=cal.ics", content=b"BEGIN:VCALENDAR\r\nEND:VCALENDAR").status_code == 400
    assert c.post("/api/events/read?name=cal.txt", content=b"x").status_code == 400


def test_upcoming_is_an_exact_list(c, empty, monkeypatch):  # noqa: F811
    from private import ask
    for n in range(5):
        c.post("/api/event", json={"title": f"Event {n}", "date": day(n * 3), "start": "10:00"})
    c.post("/api/event", json={"title": "Far away", "date": day(200)})
    monkeypatch.setattr(ask, "models", None)  # a plain list needs no model
    _, text, end = asked(c, "What's on my calendar?")
    assert text.count("\n- ") == 5 and "Far away" not in text and end["sources"][0]["path"] == "me/" + events.NOTE
    from private import facts
    found, plain = facts.find("Am I busy tomorrow?", "", "both")
    assert found and not plain  # the model answers, with the list


def test_ask_adds_an_event_after_asking_and_the_click(c, empty, model):  # noqa: F811
    c.post("/api/event", json={"title": "Gym", "date": day(1), "start": "08:00"})
    model.append({"title": "Dentist", "date": day(1)})
    text, end = said(c, "Add dentist tomorrow to my calendar")
    assert end["state"] == "asking" and "time" in text
    model.append({"start": "14:00", "end": "13:00"})
    text, end = said(c, "from 2 pm to 1 pm", end["draft"])
    assert end["state"] == "asking" and "ends before it starts" in text
    model.append({"end": "15:00", "repeat": "Monthly"})
    _, end = said(c, "until 3 pm, every month", end["draft"])
    card = end["card"]
    assert end["state"] == "ready" and card["title"] == "New event" and "Gym at 08:00" in card["note"]
    assert ["Repeats", "every month"] in card["rows"]
    assert "Dentist" not in [e["title"] for e in events.events()]
    assert c.post(f"/api/action/{end['draft']}/do", json={}).status_code == 200
    d = next(e for e in events.events() if e["title"] == "Dentist")
    assert (d["start"], d["end"], d["repeat"]) == ("14:00", "15:00", "monthly")
    model.append({"title": "Party", "date": day(5)})
    _, end = said(c, "Put a party on my calendar on the 5th")
    model.append({})
    _, end = said(c, "it's all day", end["draft"])
    assert end["state"] == "ready"


def test_event_requests_go_to_my_space():
    from app import router
    from private import actions
    assert router.changes_space("Add a meeting with Jaan on Friday at 10 to my calendar")
    assert not router.changes_space("What's on my calendar this week?")
    assert actions.kind_of("Schedule a meeting with Jaan on Friday") == "event"
    assert actions.kind_of("Make an invoice for the meeting with Jaan") == "invoice"
    assert actions.kind_of("When is my next meeting?") is None
