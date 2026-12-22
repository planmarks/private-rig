import json
import shutil

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c, up  # noqa: F401

from private import ask, files, links, store, topics

ROOT = files.ROOT


@pytest.fixture()
def house(c):  # noqa: F811
    """A few files in different places, and a clean Topics folder."""
    before = {n: {p.name for p in (ROOT / n).iterdir()} for n in files.TOP}
    (ROOT / "documents/House").mkdir()
    (ROOT / "documents/House/Roof plan.txt").write_text("The roof is 120 square metres. Tiles are red.", encoding="utf-8")
    (ROOT / "documents/Roofer quote.txt").write_text("The roofer asks 8400 EUR for the roof, with a 5 year warranty.", encoding="utf-8")
    (ROOT / "documents/Other quote.txt").write_text("The painter asks 900 EUR for the boat.", encoding="utf-8")
    (ROOT / "inbox/New.txt").write_text("The roof sensor code is 1234.", encoding="utf-8")
    call = c.post("/api/notes/new", json={"title": "Call with Toomas", "body": "Toomas can start in May. See [[Roofer quote.txt]].", "tags": []}).json()
    store.scan()
    yield call["path"]
    for n, names in before.items():
        for p in (ROOT / n).iterdir():
            if p.name not in names:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                store.forget(f"{n}/{p.name}", (*store.INDEX, *store.KEPT))


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


def new(c, title="House renovation", body="The roof first.", add=()):  # noqa: F811
    t = c.post("/api/topics/new", json={"title": title, "body": body}).json()
    if add:
        assert c.post("/api/topics/add", json={"topic": t["path"], "paths": list(add)}).status_code == 200
    return c.get("/api/topics/one", params={"path": t["path"]}).json()


def test_links_are_read_like_obsidian():
    t = ("See [[notes/A.md|Ann]], ![[pic.png]], [[B#Part one]] and [[C^x|c]].\n`[[code]]`\n```\n[[more code]]\n```\n"
         "[Web](https://x.example) [Mail](mailto:a@b.c) [@T](contact:a1b2c3) [Plan](documents/My%20plan%20%233.txt) \\[[not]] | [[D\\|d]] |")
    assert [(x.target, x.name) for x in links.parse(t)] == [
        ("notes/A.md", "Ann"), ("pic.png", "pic.png"), ("B", "B"), ("C", "c"), ("documents/My plan #3.txt", "Plan"), ("D", "d")]
    n = links.Names(["notes/A.md", "notes/x/A.md", "documents/a.pdf", "work/A.md", "notes/v1.2.md"])
    assert n.find("notes/a") == "notes/A.md" and n.find("a.pdf") == "documents/a.pdf" and n.find("nothing") is None
    assert n.find("A", "work/plan.md") == "work/A.md" and n.find("A", "me/x.md") == "notes/A.md"  # beside it first
    assert n.find("x/A") == "notes/x/A.md" and n.find("../work/A.md", "notes/b.md") == "work/A.md" and n.find("v1.2") == "notes/v1.2.md"
    assert n.find("../../etc/passwd", "notes/b.md") is None
    odd = "documents/Plan [v2] #3.txt"  # signs that cannot be in [[ ]]
    x, = links.parse(links.text_for(odd))
    assert x.target == odd and x.name == "Plan [v2] #3.txt"


def test_make_a_topic_add_explain_remove(c, house):  # noqa: F811
    assert c.post("/api/topics/new", json={"title": " "}).status_code == 400
    odd = up(c, "documents", "Plan (v2) #3.txt", b"odd").json()["path"]
    t = new(c, add=["documents/Roofer quote.txt", house, odd])
    assert t["path"] == "topics/House renovation.md" and t["body"] == "The roof first."
    assert [f["path"] for f in t["files"]] == ["documents/Roofer quote.txt", house, odd] and all(f["listed"] for f in t["files"])
    raw = text(t["path"])
    assert "## Files\n\n- [[documents/Roofer quote.txt|Roofer quote.txt]]\n- [[notes/Call with Toomas.md|Call with Toomas]]\n" in raw
    assert c.post("/api/topics/new", json={"title": "house renovation"}).status_code == 400  # one of each name
    # twice is once; folders and files that are not there are refused
    assert c.post("/api/topics/add", json={"topic": t["path"], "paths": [house]}).json() == {"added": 0}
    for bad in ("documents/House", "documents/none.txt", "../x"):
        assert c.post("/api/topics/add", json={"topic": t["path"], "paths": [bad]}).status_code == 400
    assert c.post("/api/topics/add", json={"topic": house, "paths": [odd]}).status_code == 400  # a note is not a topic

    def item(what, **k):
        return c.post("/api/topics/" + what, json={"topic": t["path"], **k})
    assert item("why", target="documents/Roofer quote.txt", why="the one we chose [[x]]").status_code == 200
    assert "|Roofer quote.txt]]: the one we chose x\n" in text(t["path"])
    assert item("why", target="documents/Roofer quote.txt", why="chosen").status_code == 200
    got = c.get("/api/topics/one", params={"path": t["path"]}).json()
    assert got["files"][0]["why"] == "chosen"
    assert item("remove", target=odd).status_code == 200 and "Plan" not in text(t["path"])
    assert item("remove", target=odd).status_code == 400
    assert (ROOT / odd).exists()  # only the link is gone
    got = c.get("/api/topics/one", params={"path": t["path"]}).json()
    # its own text and name change; the files stay
    r = c.post("/api/topics/save", json={"path": t["path"], "hash": got["hash"], "title": "House", "body": "Now the walls.\n\n- [ ] paint"}).json()
    assert r["path"] == "topics/House.md" and len(r["files"]) == 2 and r["files"][0]["why"] == "chosen" and r["body"].startswith("Now the walls.")
    assert c.post("/api/topics/save", json={"path": r["path"], "hash": got["hash"], "title": "House", "body": "x"}).status_code == 400
    r = c.post("/api/topics/tick", json={"path": r["path"], "hash": r["hash"], "box": 0, "done": True}).json()
    assert "- [x] paint" in r["body"]
    over = c.get("/api/topics").json()
    assert [(x["title"], x["count"], x["missing"]) for x in over] == [("House", 2, 0)] and over[0]["preview"].startswith("Now the walls.")


def test_a_topic_written_in_obsidian(c, house):  # noqa: F811
    (ROOT / "topics/Boat.md").write_bytes(
        "---\naliases: [ship]\n---\nPaint: see [[Other quote.txt]] first.\r\n\r\n## Files\r\n\r\n- [[Roof plan.txt]] - tiles\r\n\r\n## Later\r\n\r\nSell it.\r\n".encode())
    t = c.get("/api/topics/one", params={"path": "topics/Boat.md"}).json()
    assert t["title"] == "Boat" and t["body"] == "Paint: see [[Other quote.txt]] first.\n\n## Later\n\nSell it."
    assert [(f["path"], f["listed"], f["why"]) for f in t["files"]] == [
        ("documents/Other quote.txt", False, ""), ("documents/House/Roof plan.txt", True, "tiles")]
    c.post("/api/topics/add", json={"topic": t["path"], "paths": [house]})
    raw = (ROOT / "topics/Boat.md").read_bytes().decode()
    assert "- tiles\r\n- [[notes/Call with Toomas.md|Call with Toomas]]\r\n\r\n## Later" in raw and "\n" not in raw.replace("\r\n", "").replace("---\naliases: [ship]\n---\n", "")
    # a link inside a sentence becomes words, and cannot get a reason in the list
    assert c.post("/api/topics/why", json={"topic": t["path"], "target": "Other quote.txt", "why": "x"}).status_code == 400
    c.post("/api/topics/remove", json={"topic": t["path"], "target": "documents/Other quote.txt"})
    assert "Paint: see Other quote.txt first." in text(t["path"]) and "aliases: [ship]" in text(t["path"])


def test_moving_and_renaming_keeps_links(c, house):  # noqa: F811
    t = new(c, body="Ask [[Call with Toomas|Toomas]] and look at [[Roof plan.txt]].", add=["documents/Roofer quote.txt", "documents/House/Roof plan.txt"])

    def move(path, dir_, name=""):
        r = c.post("/api/move", json={"path": path, "dir": dir_, "name": name})
        assert r.status_code == 200, r.text
        return r.json()
    r = move("documents/Roofer quote.txt", "documents/House", "Roof 2026.txt")
    assert r == {"path": "documents/House/Roof 2026.txt", "links": 2}  # the topic and the note
    assert "- [[documents/House/Roof 2026.txt|Roof 2026.txt]]" in text(t["path"])
    assert "See [[Roof 2026.txt]]." in text(house)  # was only a name, so it stays only a name
    # a whole folder; the links that still find their file are left alone
    assert move("documents/House", "work")["links"] == 1
    raw = text(t["path"])
    assert "[[work/House/Roof 2026.txt|" in raw and "[[work/House/Roof plan.txt|" in raw and "look at [[Roof plan.txt]]" in raw
    # a note renamed by its title
    n = c.get("/api/notes/one", params={"path": house}).json()
    n = c.post("/api/notes/save", json={"path": house, "hash": n["hash"], "title": "Toomas in May", "body": n["body"], "tags": []}).json()
    assert n["path"] == "notes/Toomas in May.md" and "Ask [[Toomas in May|Toomas]]" in text(t["path"])
    # a new file with the same name must not take over a link that was only a name
    up(c, "me", "Roof plan.txt", b"another")
    move("work/House/Roof plan.txt", "documents")
    got = c.get("/api/topics/one", params={"path": t["path"]}).json()
    assert all(f["path"] for f in got["files"]) and {f["path"] for f in got["files"]} >= {"documents/Roof plan.txt", "work/House/Roof 2026.txt"}
    assert c.get("/api/versions", params={"path": t["path"]}).json()  # earlier versions are kept
    # changed in Obsidian a moment ago, not read yet by the watcher
    (ROOT / "notes/Fresh.md").write_text("[[documents/Roof plan.txt]]", encoding="utf-8")
    assert move("documents/Roof plan.txt", "documents", "Tiles.txt")["links"] >= 2 and text("notes/Fresh.md") == "[[documents/Tiles.txt]]"
    # the topic page itself
    (ROOT / "notes/Fresh.md").write_text("[[House renovation]]", encoding="utf-8")
    assert c.get("/api/topics/one", params={"path": t["path"]}).json()["from"] == [{"path": "notes/Fresh.md", "name": "Fresh"}]
    got = c.get("/api/topics/one", params={"path": t["path"]}).json()
    c.post("/api/topics/save", json={"path": t["path"], "hash": got["hash"], "title": "Our house", "body": got["body"]})
    assert text("notes/Fresh.md") == "[[Our house]]"


def test_missing_files_and_whats_around_a_file(c, house):  # noqa: F811
    q = "documents/Roofer quote.txt"
    t = new(c, add=[q])
    around = c.get("/api/links", params={"path": q}).json()
    assert around == {"topics": [{"path": t["path"], "name": "House renovation"}], "from": [{"path": house, "name": "Call with Toomas"}], "linked": []}
    i = c.post("/api/trash", json={"path": q}).json()["id"]
    one = c.get("/api/topics/one", params={"path": t["path"]}).json()["files"][0]
    assert one["path"] is None and one["trash"] is True and one["name"] == "Roofer quote.txt"
    assert c.get("/api/topics").json()[0]["missing"] == 1
    c.post("/api/restore", json={"id": i})
    assert c.get("/api/topics/one", params={"path": t["path"]}).json()["files"][0]["path"] == q
    # moved outside My Space: shown as missing until the right file is chosen
    (ROOT / q).rename(ROOT / "work/Quote from roofer.txt")
    store.scan()
    assert c.get("/api/topics/one", params={"path": t["path"]}).json()["files"][0]["path"] is None
    found = c.get("/api/choose", params={"q": "quote roofer"}).json()
    assert found[0]["path"] == "work/Quote from roofer.txt" and found[0]["link"] == "[[work/Quote from roofer.txt|Quote from roofer.txt]]"
    assert c.post("/api/topics/repoint", json={"topic": t["path"], "target": q, "new": found[0]["path"]}).status_code == 200
    assert c.get("/api/topics/one", params={"path": t["path"]}).json()["files"][0]["path"] == found[0]["path"]
    assert len(c.get("/api/choose").json()) >= 3  # nothing typed: the ones changed last


def test_notes_show_their_links_and_old_indexes_get_them(c, house):  # noqa: F811
    n = c.get("/api/notes/one", params={"path": house}).json()
    assert n["links"] == [{"target": "Roofer quote.txt", "path": "documents/Roofer quote.txt"}]
    assert next(x for x in c.get("/api/notes").json()["notes"] if x["path"] == house)["preview"].endswith("See Roofer quote.txt.")
    with store.db() as d:
        d.execute("drop table links")
    store.setup()
    assert store.links()[house] == ["Roofer quote.txt"]


def test_ask_within_a_topic(c, house, monkeypatch):  # noqa: F811
    t = new(c, add=["documents/Roofer quote.txt", house, "inbox/New.txt"])
    store.scan()

    def where(q, scope="both"):
        only = ask._topic(q, scope)
        return only, {f["path"] for f in ask.find(q, [], scope, only=only)}
    only, got = where("What does the quote say?", "topic:" + t["path"])
    assert got == {"documents/Roofer quote.txt", t["path"], house} and "inbox/New.txt" not in only  # the painter's quote is not in the topic
    assert where("What does the quote say in my house renovation topic?")[1] == got
    assert "documents/Other quote.txt" in where("What does the quote say?")[1]
    assert where("quote in my House renovation topic", "business")[0] == []
    rows, _, end = asked(c, "What does the roofer ask?", "topic:" + t["path"])
    assert end["done"] and {s["path"] for s in end["sources"]} <= {"documents/Roofer quote.txt", house, t["path"]}
    # code lists them, without a model
    monkeypatch.setattr(ask, "_model", None)
    said_ = asked(c, "List the files in my House renovation topic")[1]
    assert "**3 files**" in said_ and "Roofer quote.txt (documents)" in said_
    assert "**1 topic**" in asked(c, "How many topics do I have?")[1]
    assert "**3 files**" in asked(c, "Which files are in this topic?", "topic:" + t["path"])[1]
    assert "gone" in json.dumps(asked(c, "x", "topic:topics/None.md")[0])
    assert c.post("/api/ask", json={"question": "x", "scope": "topic:me/x.md"}).status_code == 422
    assert "error" in asked(c, "x", "topic:topics/../me/Rent.md")[2]
    assert topics.named("What topic is best for my blog?") is None
