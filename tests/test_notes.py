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


@pytest.fixture()
def people(c, empty):  # noqa: F811
    from private import events, reminders

    def clear():
        for r in reminders.reminders():
            reminders.remove(r["id"])
        for e in events.events():
            events.remove(e["id"])
        for x in c.get("/api/contacts").json()["contacts"]:
            c.post("/api/contact/remove", json={"id": x["id"]})
    clear()
    rows = [c.post("/api/contact", json=x).json() for x in (
        {"first": "Tristan", "last": "Tamm", "phones": ["+372 5555 0001"], "personal_emails": ["tristan@example.com"]},
        {"first": "Mari", "last": "Kask", "companies": ["ACME"]},
        {"first": "Mari", "last": "Tamm"})]
    yield {r["first"] + " " + r["last"]: r for r in rows}
    clear()


def test_people_linked_in_notes(c, people):  # noqa: F811
    t = people["Tristan Tamm"]
    text = f"Call {nt.link(t)} at 14:00 on Monday.\n\nAsk [@Gone](contact:abcdef123456) too."
    assert nt.people_in(text) == [("Tristan Tamm", t["id"]), ("Gone", "abcdef123456")]
    seen = nt.for_model(text)
    assert seen.startswith("Call @Tristan Tamm at 14:00 on Monday.") and "Phone +372 5555 0001" in seen
    assert "tristan@example.com" in seen and "Gone: not in Contacts any more" in seen
    n = c.post("/api/notes/new", json={"title": "Call Tristan", "body": text}).json()
    row = {x["path"]: x for x in c.get("/api/notes").json()["notes"]}[n["path"]]
    assert row["preview"].startswith("Call @Tristan Tamm at 14:00")
    # Ask reads the note with Tristan's details
    from private import ask, store
    store.scan()
    found = ask.find("What is Tristan's phone number from my call note?", [], "personal")
    assert any(f["path"] == n["path"] and "+372 5555 0001" in f["text"] for f in found)


def test_reminder_and_event_from_a_note(c, people, model):  # noqa: F811
    from private import events, reminders
    t = people["Tristan Tamm"]
    c.post("/api/notes/new", json={"title": "Call Tristan", "body": f"Call {nt.link(t)} at 14:00 on Monday about the roof."})
    from datetime import date, timedelta
    monday = (date.today() + timedelta(days=(7 - date.today().weekday()) or 7)).isoformat()
    model.append({"text": "Call Tristan about the roof", "date": monday, "time": "14:00"})
    _, end = said(c, "Make a reminder from my note about calling Tristan")
    assert end["state"] == "ready"
    note = dict(end["card"]["rows"])["Note"]
    assert "From note: Call Tristan" in note and "Tristan Tamm, +372 5555 0001, tristan@example.com" in note
    c.post(f"/api/action/{end['draft']}/do", json={})
    [r] = reminders.reminders()
    assert r["text"] == "Call Tristan about the roof" and r["when"] == monday + "T14:00" and "From note: Call Tristan" in r["note"]
    model.append({"title": "Call with Tristan", "date": monday, "start": "14:00", "end": "14:30"})
    _, end = said(c, "Put the call from my Call Tristan note in my calendar")
    assert end["state"] == "ready" and end["card"]["title"] == "New event"
    c.post(f"/api/action/{end['draft']}/do", json={})
    [e] = events.events()
    assert e["title"] == "Call with Tristan" and "From note: Call Tristan" in e["notes"]
    # no note named: nothing is added
    model.append({"text": "Water plants", "date": monday})
    _, end = said(c, "Remind me to water plants on Monday")
    assert "From note" not in str(end["card"]["rows"])


def test_new_note_from_ask(c, people, model):  # noqa: F811
    model.append({"title": "Email Tristan", "text": "Send an email to Tristan about the contract.", "tags": ["work"],
                  "people": ["Tristan"]})
    _, end = said(c, "Make a note to send an email to Tristan about the contract, tag it work")
    card = end["card"]
    assert end["state"] == "ready" and card["title"] == "New note" and ["People", "Tristan Tamm"] in card["rows"]
    assert ["Tags", "#work"] in card["rows"] and not c.get("/api/notes").json()["notes"]
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    n = c.get("/api/notes/one", params={"path": r["path"]}).json()
    t = people["Tristan Tamm"]
    assert n["title"] == "Email Tristan" and n["tags"] == ["work"] and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", n["created"])
    assert n["body"] == f"Send an email to [@Tristan Tamm](contact:{t['id']}) about the contract.\n\n" \
                        "Tristan Tamm: tristan@example.com, +372 5555 0001"
    # two Maris: asked; a person not in Contacts stays plain text
    model.append({"title": "Lunch", "text": "Lunch with Mari and Jaan.", "people": ["Mari", "Jaan"]})
    text, end = said(c, "Take a note: lunch with Mari and Jaan")
    assert end["state"] == "asking" and "Which Mari?" in text and "Mari Kask (ACME)" in text
    model.append({"people": ["Mari Kask", "Jaan"]})
    _, end = said(c, "Mari Kask", end["draft"])
    assert ["People", "Mari Kask"] in end["card"]["rows"] and "Jaan is not in Contacts" in end["card"]["note"]
    c.post(f"/api/action/{end['draft']}/do", json={})
    body = next(n for n in c.get("/api/notes").json()["notes"] if n["title"] == "Lunch")
    assert body["preview"] == "Lunch with @Mari Kask and Jaan."


def test_note_requests_go_to_my_space():
    from app import router
    from private import actions
    for q in ("Make a note to send an email to Tristan", "Take a note: buy paint", "Create a new note about the trip",
              "Make a reminder from my note about calling Tristan"):
        assert router.changes_space(q), q
    assert actions.kind_of("Make a note to send an email to Tristan") == "newnote"
    assert actions.kind_of("Take a note: buy paint") == "newnote"
    assert actions.kind_of("Make a reminder from my note about calling Tristan") == "reminder"
    assert actions.kind_of("Put the call from my note in my calendar") == "event"
    assert not router.changes_space("Write a short note to my landlord")
