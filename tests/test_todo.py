from datetime import date, timedelta

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c  # noqa: F401

from private import files, todo

ROOT = files.ROOT
DAY = (date.today() + timedelta(days=3)).isoformat()


@pytest.fixture()
def empty(c):  # noqa: F811
    for x in c.get("/api/todo").json():
        c.post("/api/todo/list/remove", json={"id": x["id"]})
    yield
    for x in c.get("/api/todo").json():
        c.post("/api/todo/list/remove", json={"id": x["id"]})


def shop(c):  # noqa: F811
    return next(x for x in c.get("/api/todo").json() if x["name"] == "Shopping")


def test_lists_and_items(c, empty):  # noqa: F811
    s = c.post("/api/todo/list", json={"name": "Shopping"}).json()
    assert c.post("/api/todo/list", json={"name": "shopping"}).status_code == 400  # the same name twice
    milk = c.post("/api/todo/item", json={"list": s["id"], "text": "Milk"}).json()
    c.post("/api/todo/item", json={"list": s["id"], "text": "Batteries", "due": DAY, "note": "AA"})
    c.post("/api/todo/item", json={"list": s["id"], "id": milk["id"], "done": True})
    items = shop(c)["items"]
    assert [(i["text"], i["done"]) for i in items] == [("Batteries", False), ("Milk", True)]  # done goes last
    assert items[1]["text"] == "Milk"  # a tick keeps the text
    note = (ROOT / "me" / todo.NOTE).read_text(encoding="utf-8")
    assert "## Shopping" in note and "- [x] Milk" in note and f"- [ ] Batteries (due {DAY}): AA" in note
    got = c.get("/api/events", params={"start": DAY, "end": DAY}).json()["items"]
    assert [(x["title"], x["kind"], x["list"]) for x in got] == [("Batteries", "todo", "Shopping")]
    c.post("/api/todo/clear", json={"list": s["id"]})
    assert [i["text"] for i in shop(c)["items"]] == ["Batteries"]
    for bad in ({"list": s["id"], "text": ""}, {"list": s["id"], "text": "x", "due": "soon"}, {"list": "gone", "text": "x"}):
        assert c.post("/api/todo/item", json=bad).status_code == 400, bad
    c.post("/api/todo/list", json={"id": s["id"], "name": "Groceries"})
    assert [x["name"] for x in c.get("/api/todo").json()] == ["Groceries"]
    assert c.get("/api/raw", params={"path": "me/" + todo.FILE}).status_code == 400


def test_open_items_are_an_exact_list(c, empty, monkeypatch):  # noqa: F811
    from private import ask
    s = c.post("/api/todo/list", json={"name": "Shopping"}).json()
    h = c.post("/api/todo/list", json={"name": "Home"}).json()
    for t in ("Milk", "Eggs", "Bread"):
        c.post("/api/todo/item", json={"list": s["id"], "text": t})
    c.post("/api/todo/item", json={"list": h["id"], "text": "Fix the door"})
    monkeypatch.setattr(ask, "models", None)
    _, text, _ = asked(c, "What's on my shopping list?")
    assert "3 open items" in text and "Fix the door" not in text and "- Eggs" in text
    _, text, _ = asked(c, "Show my to-do lists")
    assert "4 open items" in text and "- Fix the door" in text


def test_ask_changes_a_list_after_the_click(c, empty, model):  # noqa: F811
    s = c.post("/api/todo/list", json={"name": "Shopping"}).json()
    for t in ("Milk", "Eggs"):
        c.post("/api/todo/item", json={"list": s["id"], "text": t})
    model.append({"list": "shopping list", "add": ["Bread", "Butter"], "done": ["milk"], "remove": []})
    _, end = said(c, "Add bread and butter to my shopping list and mark milk as done")
    card = end["card"]
    assert end["state"] == "ready" and card["title"] == "Change Shopping"
    assert ["Add", "Bread"] in card["rows"] and ["Done", "Milk"] in card["rows"]
    assert len(shop(c)["items"]) == 2  # nothing before the click
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    assert "3 things left" in r["text"]
    assert [(i["text"], i["done"]) for i in shop(c)["items"]] == [("Eggs", False), ("Bread", False), ("Butter", False), ("Milk", True)]
    model.append({"list": "Shopping", "remove": ["cheese"]})
    text, end = said(c, "Take cheese off the shopping list")
    assert end["state"] == "asking" and "can't find 'cheese'" in text
    model.append({"list": "Hardware", "add": ["Screws"], "due": DAY})
    _, end = said(c, "Add screws to a new hardware list, due in 3 days")
    assert end["card"]["title"] == "New list: Hardware" and ["Add", f"Screws (due {DAY})"] in end["card"]["rows"]
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert [x["name"] for x in c.get("/api/todo").json()] == ["Shopping", "Hardware"]


def test_todo_requests_go_to_my_space():
    from app import router
    from private import actions
    assert router.changes_space("Add milk to my shopping list")
    assert router.changes_space("Mark 'call the bank' as done on my to-do list")
    assert not router.changes_space("What's on my to-do list?")
    assert actions.kind_of("Add eggs to the shopping list") == "todo"
    assert actions.kind_of("Add eggs to the list") == "todo"
    assert actions.kind_of("Add client Mets OÜ to the list") == "client"
    assert actions.kind_of("Add a meeting to my to-do list") == "todo"
    assert actions.kind_of("What is on my shopping list?") is None
