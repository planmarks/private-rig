from datetime import date, timedelta

import pytest
from test_business import model, said  # noqa: F401
from test_private import c  # noqa: F401

from private import events, reminders, todo

TODAY = date.today()


def day(n):
    return (TODAY + timedelta(days=n)).isoformat()


@pytest.fixture()
def empty(c):  # noqa: F811
    def clear():
        for r in reminders.reminders():
            reminders.remove(r["id"])
        for e in events.events():
            events.remove(e["id"])
        for x in todo.lists():
            todo.remove_list(x["id"])
    clear()
    yield
    clear()


def test_today_shows_the_day_and_pinned_lists(c, empty):  # noqa: F811
    events.save({"title": "Dentist", "date": day(0), "start": "15:00"})
    events.save({"title": "Trip", "date": day(3)})
    events.save({"title": "Far", "date": day(20)})
    reminders.save({"text": "Call grandma", "date": day(0), "time": "18:00"})
    s = todo.save_list({"name": "Shopping"})
    h = todo.save_list({"name": "Home"})
    todo.save_item(s["id"], {"text": "Milk"})
    late = todo.save_item(h["id"], {"text": "Pay rent", "due": day(-2)})
    todo.save_item(h["id"], {"text": "Fix door", "due": day(0)})
    d = c.get("/api/today").json()
    assert [(x["kind"], x["title"]) for x in d["today"]] == [("todo", "Fix door"), ("event", "Dentist"), ("reminder", "Call grandma")]
    assert d["today"][0]["list_id"] == h["id"]  # so it can be ticked off from Chat's home screen
    assert [x["title"] for x in d["next"]] == ["Trip"] and [x["text"] for x in d["late"]] == ["Pay rent"]
    assert d["lists"] == [] and d["any_lists"]
    r = c.post("/api/todo/list", json={"id": s["id"], "name": "Shopping", "home": True}).json()
    assert r["home"]
    assert c.post("/api/todo/list", json={"id": s["id"], "name": "Groceries"}).json()["home"]  # renaming keeps it pinned
    [lst] = c.get("/api/today").json()["lists"]
    assert lst["name"] == "Groceries" and [it["text"] for it in lst["items"]] == ["Milk"]
    c.post("/api/todo/item", json={"list": h["id"], "id": late["id"], "done": True})
    assert c.get("/api/today").json()["late"] == []


def test_today_page_is_only_framed_by_chat(c):  # noqa: F811
    assert "frame-ancestors http://localhost:8080" in c.get("/today").headers["content-security-policy"]
    assert c.get("/today.js").status_code == 200


def test_ask_pins_a_list_after_the_click(c, empty, model):  # noqa: F811
    todo.save_list({"name": "Shopping"})
    todo.save_list({"name": "Home"})
    model.append({})  # the model missed the name: it is found in the message
    text, end = said(c, "Show my shopping list on the home screen")
    assert end["state"] == "ready" and end["card"]["title"] == "Show Shopping on Chat's home screen", text
    assert not todo.by_name(todo.lists(), "Shopping").get("home")
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert todo.by_name(todo.lists(), "Shopping")["home"]
    model.append({"list": "Shopping"})
    _, end = said(c, "Take the shopping list off the dashboard")
    assert end["card"]["ok"] == "Take it off"
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert not todo.by_name(todo.lists(), "Shopping")["home"]
    model.append({})
    text, end = said(c, "Put a list on the dashboard")
    assert end["state"] == "asking" and "Shopping" in text and "Home" in text


def test_pin_requests_go_to_my_space():
    from app import router
    from private import actions
    assert router.changes_space("Show my shopping list on the home screen")
    assert actions.kind_of("Show my shopping list on the dashboard") == "pin"
    assert actions.kind_of("Add milk to my shopping list") == "todo"
