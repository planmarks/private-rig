import re
import shutil

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c  # noqa: F401

from private import files
from private import notes as nt

DIR = files.ROOT / "notes"


@pytest.fixture()
def empty(c):  # noqa: F811
    DIR.mkdir(exist_ok=True)
    before = {p.name for p in DIR.iterdir()}
    yield
    from private import store
    for p in DIR.iterdir():
        if p.name not in before:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            store.forget("notes/" + p.name, ("files", "docs", "versions"))  # and the old versions kept of it


def test_make_change_and_rename(c, empty):  # noqa: F811
    assert c.post("/api/notes/new", json={"title": " ", "body": "  "}).status_code == 400
    n = c.post("/api/notes/new", json={"title": "Boiler", "tags": ["#House", "repairs", "house"],
                                       "body": "## Service\n\nCall [Toomas](https://example.com/toomas) in May."}).json()
    assert n["path"] == "notes/Boiler.md" and n["tags"] == ["House", "repairs"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", n["created"])  # dated when made
    raw = (DIR / "Boiler.md").read_text(encoding="utf-8")
    assert raw.startswith(f"---\ncreated: {n['created']}\ntags: [House, repairs]\n---\n# Boiler\n\n## Service\n")
    # a second note with the same title gets its own file
    two = c.post("/api/notes/new", json={"title": "Boiler", "body": "x"}).json()
    assert two["path"] == "notes/Boiler (2).md"
    c.post("/api/notes/save", json={"path": two["path"], "hash": two["hash"], "title": "Boiler", "body": "y", "tags": []})
    assert (DIR / "Boiler (2).md").exists()  # still "Boiler": not renamed again
    got = c.post("/api/notes/save", json={"path": n["path"], "hash": n["hash"], "title": "Heating: boiler?", "body": "New text",
                                          "tags": ["house"]}).json()
    assert got["path"] == "notes/Heating boiler.md" and got["created"] == n["created"] and got["body"] == "New text"
    assert not (DIR / "Boiler.md").exists()
    # changed somewhere else since it was opened
    r = c.post("/api/notes/save", json={"path": got["path"], "hash": n["hash"], "title": "x", "body": "", "tags": []})
    assert r.status_code == 400 and "changed somewhere else" in r.json()["detail"]
    assert c.get("/api/versions", params={"path": got["path"]}).json()  # old versions are kept
    for bad in (["a b!"], ["x" * 50]):
        assert c.post("/api/notes/new", json={"title": "t", "tags": bad}).status_code == 400
    assert c.get("/api/notes/one", params={"path": "me/Personal profile.md"}).status_code == 400
    assert c.get("/api/notes/one", params={"path": "notes/../me/x.md"}).status_code == 400


def test_list_tags_and_notes_made_elsewhere(c, empty):  # noqa: F811
    (DIR / "Obsidian").mkdir()
    (DIR / "Obsidian" / "Ideas.md").write_text("---\naliases: [thoughts]\ntags:\n  - Work\n  - garden\n---\nPlant apples.\n", encoding="utf-8")
    (DIR / "plain.md").write_text("# Shopping\nbread", encoding="utf-8")
    (DIR / "skip.txt").write_text("not a note", encoding="utf-8")
    c.post("/api/notes/new", json={"title": "Plan", "body": "Q1 goals", "tags": ["work"]})
    d = c.get("/api/notes").json()
    got = {n["path"]: n for n in d["notes"]}
    assert set(got) >= {"notes/Obsidian/Ideas.md", "notes/plain.md", "notes/Plan.md"} and "notes/skip.txt" not in got
    assert got["notes/Obsidian/Ideas.md"]["tags"] == ["Work", "garden"] and got["notes/Obsidian/Ideas.md"]["folder"] == "Obsidian"
    assert got["notes/plain.md"]["title"] == "Shopping" and got["notes/plain.md"]["preview"] == "bread"
    assert ["Work", 2] in d["tags"] and ["garden", 1] in d["tags"]
    # saving here keeps Obsidian's other settings and adds the date
    one = c.get("/api/notes/one", params={"path": "notes/Obsidian/Ideas.md"}).json()
    assert one["title"] == "Ideas" and one["body"] == "Plant apples."
    c.post("/api/notes/save", json={"path": one["path"], "hash": one["hash"], "title": "", "body": "Plant pears.", "tags": ["garden"]})
    raw = (DIR / "Obsidian" / "Ideas.md").read_text(encoding="utf-8")
    assert raw.startswith("---\ncreated: ") and "aliases: [thoughts]" in raw and "tags: [garden]" in raw and "Plant pears." in raw


def test_parse_and_compose_round_trip():
    text = nt.compose("2026-12-11 14:05", ["a", "b/c"], "Title", "## Head\n\nBody with [x](https://x.example)\nsecond line")
    n = nt.parse(text)
    assert n == {"created": "2026-12-11 14:05", "tags": ["a", "b/c"], "title": "Title",
                 "body": "## Head\n\nBody with [x](https://x.example)\nsecond line", "extra": []}
    assert nt.parse("\ufeffno settings\r\nhere")["body"] == "no settings\nhere"
    assert nt.parse("---\ntags: one, two\n---\n")["tags"] == ["one", "two"]
    assert nt.parse("---\ntags: [ok, bad tag!, #fine]\n---\nx")["tags"] == ["ok", "fine"]


def test_ask_lists_notes_by_tag(c, empty, monkeypatch):  # noqa: F811
    from private import ask
    c.post("/api/notes/new", json={"title": "Roof quote", "body": "Roofer asked 4000 euros.", "tags": ["house"]})
    c.post("/api/notes/new", json={"title": "Paint colours", "body": "Grey for the hall.", "tags": ["house", "ideas"]})
    c.post("/api/notes/new", json={"title": "Q1 plan", "body": "Hire one person.", "tags": ["work"]})
    monkeypatch.setattr(ask, "models", None)  # code answers: no model is asked
    _, text, last = asked(c, "List my notes tagged house")
    assert "2 notes** tagged #house" in text and "Roof quote (#house)" in text and "Q1 plan" not in text
    assert last["sources"][0]["path"] == "notes"
    _, text, _ = asked(c, "How many notes do I have?", "personal")
    assert re.search(r"\*\*\d+ notes\*\*", text)
    _, text, _ = asked(c, "Show my #work notes")
    assert "1 note** tagged #work" in text and "Q1 plan" in text
    from private import facts
    found, plain = facts.find("What did the roofer ask in my house notes?", "", "both")
    assert not plain and found[0][0] == "notes"  # a real question: the list goes to the model with the passages
    assert facts.find("List my notes", "", "business") == ([], False)


def test_notes_questions_go_to_my_space():
    from app import router
    assert "notes and their tags" in router.GUIDE


def test_checkboxes(c, empty):  # noqa: F811
    (DIR / "Packing.md").write_text("---\naliases:\n  - [ ] not a box\n---\nTrip\n- [ ] Passport\n- [x] Tickets\n  * [ ] Charger\n- [y] no\n",
                                    encoding="utf-8")
    one = c.get("/api/notes/one", params={"path": "notes/Packing.md"}).json()
    row = {n["path"]: n for n in c.get("/api/notes").json()["notes"]}["notes/Packing.md"]
    assert row["preview"] == "Trip \u2610 Passport \u2611 Tickets \u2610 Charger - [y] no"
    got = c.post("/api/notes/tick", json={"path": one["path"], "hash": one["hash"], "box": 2, "done": True}).json()
    got = c.post("/api/notes/tick", json={"path": got["path"], "hash": got["hash"], "box": 1, "done": False}).json()
    # only those letters changed: the settings at the top and the rest are as they were
    assert (DIR / "Packing.md").read_text(encoding="utf-8") == \
        "---\naliases:\n  - [ ] not a box\n---\nTrip\n- [ ] Passport\n- [ ] Tickets\n  * [x] Charger\n- [y] no\n"
    r = c.post("/api/notes/tick", json={"path": got["path"], "hash": one["hash"], "box": 0, "done": True})
    assert r.status_code == 400 and "changed somewhere else" in r.json()["detail"]
    r = c.post("/api/notes/tick", json={"path": got["path"], "hash": got["hash"], "box": 3, "done": True})
    assert r.status_code == 400
    assert c.post("/api/notes/tick", json={"path": "me/Personal profile.md", "hash": "x", "box": 0, "done": True}).status_code == 400


MENU = "---\naliases: [menu]\n---\n# New Year's Dinner Menu\n\n## Food\n\n- [ ] Salad\n- [x] Roast\n\nDrinks:\n\nBring ice.\n"


def test_ask_changes_a_note_after_the_click(c, empty, model):  # noqa: F811
    (DIR / "New Year's Dinner Menu.md").write_text(MENU, encoding="utf-8")
    path = "notes/New Year's Dinner Menu.md"
    model.append({"note": "", "section": "Drinks", "add": ["'Vodka'", "- [ ] Champagne"]})
    _, end = said(c, "Add 'Vodka' and Champagne under Drinks in New Year's Dinner Menu.md")
    card = end["card"]
    assert end["state"] == "ready" and card["title"] == "Change New Year's Dinner Menu"
    assert ["Where", "Drinks"] in card["rows"] and ["Add", "Vodka"] in card["rows"] and ["Add", "Champagne"] in card["rows"]
    assert (DIR / "New Year's Dinner Menu.md").read_text(encoding="utf-8") == MENU  # nothing before the click
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    assert r["path"] == path
    # under 'Drinks:', as checkboxes like the others; the title and the settings at the top stay
    assert (DIR / "New Year's Dinner Menu.md").read_text(encoding="utf-8") == MENU.replace(
        "Drinks:\n\nBring ice.", "Drinks:\n- [ ] Vodka\n- [ ] Champagne\n\nBring ice.")
    # tick one, take one out, add under a heading after what is there
    model.append({"note": "dinner menu", "section": "Food", "add": ["Soup"], "done": ["salad"], "remove": ["roast"]})
    _, end = said(c, "In my dinner menu note, tick salad, remove roast and add soup to Food")
    assert end["state"] == "ready" and ["Tick", "Salad"] in end["card"]["rows"] and ["Take out", "Roast"] in end["card"]["rows"]
    c.post(f"/api/action/{end['draft']}/do", json={})
    body = c.get("/api/notes/one", params={"path": path}).json()["body"]
    assert body == "## Food\n\n- [x] Salad\n- [ ] Soup\n\nDrinks:\n- [ ] Vodka\n- [ ] Champagne\n\nBring ice."
    # what is not there is asked, not guessed
    model.append({"note": "New Year's Dinner Menu", "section": "Desserts", "add": ["Cake"]})
    text, end = said(c, "Add cake under Desserts in New Year's Dinner Menu")
    assert end["state"] == "asking" and "can't find Desserts" in text and "Food, Drinks" in text
    model.append({"note": "Holiday plans", "add": ["x"]})
    text, end = said(c, "Add x to my holiday plans note")
    assert end["state"] == "asking" and "can't find a note called Holiday plans" in text
    # changed in Obsidian between the card and the click
    model.append({"note": "", "section": "", "add": ["Bread"]})
    _, end = said(c, "Add bread to New Year's Dinner Menu.md")
    (DIR / "New Year's Dinner Menu.md").write_text(MENU, encoding="utf-8")
    r = c.post(f"/api/action/{end['draft']}/do", json={})
    assert r.status_code == 400 and "changed after I read it" in r.json()["detail"]


def test_note_line_rules(c, empty):  # noqa: F811
    from private import actions
    plain = "Shopping\n- milk\n- eggs"
    (DIR / "Plain.md").write_text(plain, encoding="utf-8")
    d = {"kind": "note", "data": {"add": ["bread"], "section": ""}, "q": "add bread to Plain.md"}
    assert actions._missing(d) == [] and d["note"]["body"] == "Shopping\n- milk\n- eggs\n- bread"  # the list's own style
    d = {"kind": "note", "data": {"add": ["tea"], "section": ""}, "q": "add tea to Plain.md"}
    (DIR / "Plain.md").write_text("Ideas for the garden.", encoding="utf-8")
    assert actions._missing(d) == [] and d["note"]["body"] == "Ideas for the garden.\n\n- tea"  # at the end
    d = {"kind": "note", "data": {"done": ["milk"]}, "q": "tick milk in Plain.md"}
    (DIR / "Plain.md").write_text(plain, encoding="utf-8")
    assert "can't find the checkbox 'milk'" in actions._missing(d)[0]  # a plain list line has no box to tick


def test_note_changes_go_to_my_space():
    from app import router
    from private import actions
    assert router.changes_space("Add 'Vodka' under Drinks in New Year's Dinner Menu.md")
    assert router.changes_space("Tick passport in my packing note")
    assert not router.changes_space("What is in my packing note?")
    assert not router.changes_space("Write a short note to my landlord")
    assert actions.kind_of("Add 'Vodka' under Drinks in New Year's Dinner Menu.md") == "note"
    assert actions.kind_of("What is under Drinks in my menu note?") is None
    assert actions.kind_of("Add eggs to the shopping list") == "todo"
