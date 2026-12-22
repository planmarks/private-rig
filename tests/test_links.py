"""Sub-topics, topics for things that are not files, who made a file, and links between files."""
import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c, up  # noqa: F401
from test_topics import ROOT, house, new, text  # noqa: F401

from app import config
from private import ask, connect, files, incognito as inc, links, origins, refs, store, topics


def one(c, path):  # noqa: F811
    return c.get("/api/topics/one", params={"path": path}).json()


@pytest.fixture()
def books():
    d = config.LIBRARY / "documents"
    d.mkdir(exist_ok=True)
    p = d / "Roof guide (2).txt"
    p.write_text("Slate needs a steep slope. Copper nails hold slate for a hundred years.", encoding="utf-8")
    yield p
    for x in d.glob("Roof*"):
        x.unlink()
    with store.db() as d:
        for t in store.INDEX:
            d.execute(f"delete from {t} where path like 'library:%'")


def test_sub_topics(c, house):  # noqa: F811
    top = new(c, add=[house])["path"]
    r = c.post("/api/topics/new", json={"title": "Roof", "body": "Tiles.", "parent": top}).json()
    assert r["parent"] == top and r["over"] == [{"path": top, "title": "House renovation"}] and r["files"] == [] and r["body"] == "Tiles."
    assert 'parent: "[[topics/House renovation.md|House renovation]]"' in text(r["path"])
    c.post("/api/topics/add", json={"topic": r["path"], "paths": ["documents/Roofer quote.txt"]})
    small = c.post("/api/topics/new", json={"title": "Gutters", "parent": r["path"]}).json()
    assert [x["title"] for x in small["over"]] == ["House renovation", "Roof"]
    got = one(c, top)
    assert got["subs"] == [{"path": r["path"], "title": "Roof"}] and got["from"] == [] and [f["path"] for f in got["files"]] == [house]
    assert c.get("/api/links", params={"path": top}).json()["topics"] == []  # being above is not being in it
    # never inside itself
    for under in (r["path"], small["path"], top):
        assert c.post("/api/topics/save", json={"path": top, "hash": got["hash"], "title": got["title"], "body": "", "parent": under}).status_code == 400
    # the name above changes: the sub-topic follows. Saving text without a parent leaves it
    s = c.post("/api/topics/save", json={"path": top, "hash": got["hash"], "title": "Our house", "body": got["body"]}).json()
    r = one(c, r["path"])
    assert r["parent"] == s["path"] == "topics/Our house.md"
    r = c.post("/api/topics/save", json={"path": r["path"], "hash": r["hash"], "title": "Roof", "body": "Slate."}).json()
    assert r["parent"] == s["path"] and len(r["files"]) == 1
    # Ask within the topic above reads what is below too, and lists say where
    assert "documents/Roofer quote.txt" in topics.paths(s["path"])
    assert any("in Roof" in x and "Roofer quote" in x for x in topics.describe(s["path"]))
    assert {t["title"]: t["parent"] for t in c.get("/api/topics").json()} == {"Our house": None, "Roof": s["path"], "Gutters": r["path"]}
    # taking a file with the parent's name out does not touch the settings at the top
    c.post("/api/topics/add", json={"topic": r["path"], "paths": [s["path"]]})
    assert c.post("/api/topics/remove", json={"topic": r["path"], "target": s["path"]}).status_code == 200
    assert one(c, r["path"])["parent"] == s["path"]
    # to the top again; the topic above goes to the trash
    r = one(c, r["path"])
    r = c.post("/api/topics/save", json={"path": r["path"], "hash": r["hash"], "title": "Roof", "body": "Slate.", "parent": ""}).json()
    assert r["parent"] is None and "parent" not in text(r["path"])
    c.post("/api/trash", json={"path": r["path"]})
    assert one(c, small["path"])["parent"] is None and "Roof" in text(small["path"])


def test_a_circle_made_elsewhere(c, house):  # noqa: F811
    for a, b in (("A", "B"), ("B", "C"), ("C", "A")):
        (ROOT / f"topics/{a}.md").write_text(f"---\nparent: '[[{b}]]'\n---\n# {a}\n", encoding="utf-8")
    got = {t["title"]: t["parent"] for t in c.get("/api/topics").json()}
    assert list(got.values()).count(None) == 1
    assert one(c, "topics/A.md")["title"] == "A" and topics.paths("topics/A.md") and c.get("/api/topics/map").status_code == 200


def test_people_places_and_findings_in_a_topic(c, house, monkeypatch):  # noqa: F811
    man = c.post("/api/contact", json={"first": "Toomas", "last": "Katus [x]", "relationship": "Roofer", "phones": ["+372 5551234"]}).json()
    assert man["origin"] == "me"
    d = c.post("/api/maps/item", json={"map": "main", "item": {"kind": "place", "name": "Tile shop", "lat": 59.4, "lon": 24.7, "note": "open late"}}).json()
    with files._lock:
        x = inc.load()
        old = x["results"]
        x["results"] = {"mentions": {"time": 1, "items": [{"what": "me", "results": [{"url": "https://a.ee/p?x=1&y=(2)#z", "title": "My old roof ad", "text": "for sale"}]}]},
                        "passwords": {"time": 1, "items": [{"where": "Secret bank", "count": 3}]}}
        inc._save(x)
    try:
        person, place, page = "contact:" + man["id"], "map:main/" + d["id"], "incognito:page/https://a.ee/p?x=1&y=(2)#z"
        t = new(c, add=[person, place, page, "engineering:Weather station"])
        got = {f["path"]: f for f in t["files"]}
        assert [got[k]["kind"] for k in (person, place, page, "engineering:Weather station")] == ["contact", "map", "incognito", "engineering"]
        assert got[person]["name"] == "Toomas Katus [x]" and got[page]["name"] == "My old roof ad" and "Place" in got[place]["sub"]
        assert "](contact:" in text(t["path"]) and " " not in text(t["path"]).split("incognito:")[1].split(")")[0]
        assert c.get("/api/links", params={"path": page}).json()["topics"][0]["name"] == "House renovation"
        for bad in ("contact:zz", "contact:abcdef123456", "map:none/x", "incognito:page/https://no.ee", "incognito:password/x", "library:doc/none.pdf", "library:../x"):
            assert c.post("/api/topics/add", json={"topic": t["path"], "paths": [bad]}).status_code == 400, bad
        assert "Secret bank" not in str(refs.Known().findings)
        # why, remove, and a person who is deleted
        assert c.post("/api/topics/why", json={"topic": t["path"], "target": place, "why": "cheap tiles"}).status_code == 200
        assert c.post("/api/topics/remove", json={"topic": t["path"], "target": page}).status_code == 200
        # Ask in the topic knows them; outside the personal part it does not
        found = ask.find("What is the roofer's phone?", [], "topic:" + t["path"], only=topics.paths(t["path"]))
        assert any(x["path"] == person and "+372 5551234" in x["text"] for x in found)
        assert person not in ask._topic("phone in my House renovation topic", "business")
        assert person in ask._topic("phone in my House renovation topic", "personal")
        _, _, end = asked(c, "Which phone does the roofer have?", "topic:" + t["path"])
        assert person in {s["path"] for s in end["sources"]}
        c.post("/api/contact/remove", json={"id": man["id"]})
        gone = next(f for f in one(c, t["path"])["files"] if f["target"] == person)
        assert gone["path"] is None and gone["trash"] is False and gone["name"] == "Toomas Katus [x]"
        # @Name in a text mentions a person, as before
        assert links.parse("[@T](contact:a1b2c3)") == []
        got = c.get("/api/choose", params={"q": "tile shop", "what": ""}).json()
        assert got[0]["path"] == place and c.get("/api/choose", params={"q": "tile shop"}).json() == []
    finally:
        with files._lock:
            x = inc.load()
            x["results"] = old
            inc._save(x)
        c.post("/api/maps/item/remove", json={"map": "main", "id": d["id"]})


def test_library_books(c, house, books):  # noqa: F811
    ref = "library:doc/Roof guide (2).txt"
    t = new(c, add=[ref, "documents/Roofer quote.txt"])
    assert "](library:doc/Roof%20guide%20%282%29.txt)" in text(t["path"])
    refs.read_books()
    found = ask.find("What holds slate?", [], "topic:" + t["path"], only=topics.paths(t["path"]))
    assert found[0]["path"] == ref and "Copper nails" in found[0]["text"]
    # only in its topic, never in a search of the files
    assert ref not in {x["path"] for x in ask.find("What holds slate?", [], "both")} and store.search("slate copper") == []
    store.scan()
    assert store.body(ref)
    # a new name in the Library is followed
    books.rename(books.with_name("Roofing.txt"))
    refs.read_books()
    assert [f["path"] for f in one(c, t["path"])["files"]] == ["library:doc/Roofing.txt", "documents/Roofer quote.txt"]
    assert store.body("library:doc/Roofing.txt")
    c.post("/api/topics/remove", json={"topic": t["path"], "target": "library:doc/Roofing.txt"})
    refs.read_books()
    assert store.body("library:doc/Roofing.txt") == ""


def test_who_made_it(c, house):  # noqa: F811
    q = "documents/Roofer quote.txt"

    def of(path):
        return c.get("/api/file", params={"path": path}).json()["origin"]
    assert of(house) == {"value": "me", "sure": False}
    p = up(c, "documents", "Terms.txt", b"terms").json()["path"]
    assert of(p) == {"value": "obtained", "sure": False} and origins.guess("documents/a.pdf") == "obtained" and origins.guess("business/X/Invoices/1.pdf") == "me"
    assert c.post("/api/origin", json={"paths": [q, p], "value": "ai"}).status_code == 200
    assert of(q) == {"value": "ai", "sure": True}
    assert c.post("/api/origin", json={"paths": [q], "value": "stolen"}).status_code == 400
    assert c.post("/api/origin", json={"paths": ["documents"], "value": "me"}).status_code == 400
    # it goes with the file: to another folder, to the trash and back
    c.post("/api/move", json={"path": q, "dir": "documents/House", "name": "Q.txt"})
    assert of("documents/House/Q.txt")["value"] == "ai" and store.origins().get(q) is None
    i = c.post("/api/trash", json={"path": "documents/House"}).json()["id"]
    c.post("/api/restore", json={"id": i})
    assert of("documents/House/Q.txt")["value"] == "ai"
    assert next(x for x in c.get("/api/list", params={"path": "documents/House"}).json() if x["name"] == "Q.txt")["origin"] == "ai"
    i = c.post("/api/trash", json={"path": p}).json()["id"]
    c.post("/api/purge", json={"id": i})
    assert not [x for x in store.origins() if x.startswith("trash:" + i)]
    # people: typed by you, imported, or changed
    a = c.post("/api/contact", json={"first": "Ann"}).json()
    c.post("/api/contacts/add", json={"contacts": [{"first": "Bob", "phones": ["123456"]}]})
    b = next(x for x in c.get("/api/contacts").json()["contacts"] if x["first"] == "Bob")
    assert (a["origin"], b["origin"]) == ("me", "obtained")
    assert c.post("/api/origin", json={"paths": ["contact:" + a["id"]], "value": "ai"}).status_code == 200
    a2 = next(x for x in c.get("/api/contacts").json()["contacts"] if x["id"] == a["id"])
    assert a2["origin"] == "ai" and a2["first"] == "Ann"
    for x in (a, b):
        c.post("/api/contact/remove", json={"id": x["id"]})


def test_linking_two_files(c, house, books):  # noqa: F811
    q, plan, book = "documents/Roofer quote.txt", "documents/House/Roof plan.txt", "library:doc/Roof guide (2).txt"

    def add(**k):
        return c.post("/api/links/add", json=k)

    def linked(path):
        return c.get("/api/links", params={"path": path}).json()["linked"]
    assert add(a=q, b=q).status_code == 400 and add(a=q, b="documents/none.pdf").status_code == 400 and add(a=q, b="../x").status_code == 400
    assert add(a=q, b=plan, why="the plan [[x]] for this quote").status_code == 200
    assert add(a=q, b=plan).status_code == 400  # already
    assert add(a=q, b=plan, quote="The roof is 120 [square] metres.\n\nTiles are red.", quoted=plan, place="page 3").status_code == 200
    assert add(a=book, b=q, why="same roof", ai=True).status_code == 200
    first, second, third = linked(q)
    assert (first["path"], first["why"], first["quote"], first["ai"]) == (plan, "the plan x for this quote", "", False)
    assert second["quote"] == "The roof is 120 [square] metres.\nTiles are red." and second["from"]["path"] == plan and second["place"] == "page 3"
    assert (third["path"], third["ai"], third["why"]) == (book, True, "same roof")
    assert [x["path"] for x in linked(plan)] == [q, q] and linked(book)[0]["path"] == q
    raw = text(connect.FILE)
    assert raw.startswith("# Connections") and "#by-ai" in raw and "  > (second file, page 3)" in raw
    # the page itself is not shown as something that links here
    assert c.get("/api/links", params={"path": q}).json()["from"] == [{"path": house, "name": "Call with Toomas"}]
    # moves are followed
    c.post("/api/move", json={"path": plan, "dir": "work", "name": "Plan.txt"})
    assert [x["path"] for x in linked(q)][:2] == ["work/Plan.txt"] * 2 and linked(q)[1]["quote"].startswith("The roof is 120 [square]")
    # change the words, take one away
    a, b, d = linked(q)
    assert c.post("/api/links/why", json={"id": d["id"], "why": "new words"}).status_code == 200
    assert c.post("/api/links/remove", json={"id": a["id"]}).status_code == 200
    assert c.post("/api/links/remove", json={"id": a["id"]}).status_code == 400
    b, d = linked(q)
    assert b["quote"] and d["why"] == "new words" and d["ai"] is True
    # Ask within a topic knows them
    t = new(c, add=[q])
    assert any("is linked to" in x["text"] and "new words" in x["text"] for x in ask.find("What belongs to the quote?", [], "topic:" + t["path"], only=topics.paths(t["path"])))
    g = c.get("/api/topics/map").json()
    ids = {n["id"] for n in g["nodes"]}
    assert {q, "work/Plan.txt", book, t["path"], house} <= ids and connect.FILE not in ids and g["left"] == 0
    kinds = {(e["a"], e["b"]): e["kind"] for e in g["edges"]}
    assert kinds[(q, t["path"])] == "in" and kinds[(house, q)] == "mention" and "link" in kinds.values()
    assert all(e["a"] in ids and e["b"] in ids for e in g["edges"])


def test_text_to_quote(c, house, books):  # noqa: F811
    r = c.get("/api/links/text", params={"path": "documents/Roofer quote.txt"}).json()
    assert r["parts"] == [{"place": "", "text": "The roofer asks 8400 EUR for the roof, with a 5 year warranty."}] and r["more"] == 0
    assert c.get("/api/links/text", params={"path": "documents/Roofer quote.txt", "q": "boat"}).json()["parts"] == []
    assert "Copper" in c.get("/api/links/text", params={"path": "library:doc/Roof guide (2).txt", "q": "copper NAILS"}).json()["parts"][0]["text"]
    up(c, "documents", "Scan.jpg", b"x")
    assert c.get("/api/links/text", params={"path": "documents/Scan.jpg"}).status_code == 400
    assert c.get("/api/links/text", params={"path": "../x"}).status_code == 400


def test_the_ai_suggests_links(c, house):  # noqa: F811
    q = "documents/Roofer quote.txt"
    (ROOT / "documents/Invoice.txt").write_text("Invoice of the roofer: 8400 EUR for the roof.", encoding="utf-8")
    store.scan()
    got = c.post("/api/links/suggest", json={"path": q}).json()
    near = [p for p, _ in connect.candidates(q)[1]]
    assert "documents/Invoice.txt" in near and q not in near
    # the stand-in model picks the first file and a number that does not exist: made-up numbers are dropped
    assert got == [{"path": near[0], "name": links.name_of(near[0]), "why": "the invoice for this offer"}]
    assert c.get("/api/links", params={"path": q}).json()["linked"] == []  # nothing is saved by itself
    c.post("/api/links/add", json={"a": q, "b": got[0]["path"], "why": got[0]["why"], "ai": True})
    assert near[0] not in [x["path"] for x in c.post("/api/links/suggest", json={"path": q}).json()]
    assert c.post("/api/links/suggest", json={"path": "inbox/New.txt"}).status_code == 400


def test_files_by_origin_and_the_frame_for_topics(c):  # noqa: F811
    up(c, "documents", "Mine list.txt", b"mine")
    up(c, "documents", "Got list.txt", b"got")
    c.post("/api/origin", json={"paths": ["documents/Mine list.txt"], "value": "me"})

    def paths(**q):
        return [x["path"] for x in c.get("/api/origin/files", params=q).json()]
    assert "documents/Mine list.txt" in paths(value="me") and "documents/Got list.txt" not in paths(value="me")
    assert "documents/Got list.txt" in paths(value="obtained", path="documents")
    assert c.get("/api/origin/files", params={"value": "x"}).status_code == 400
    assert c.get("/api/origin/files", params={"value": "me", "path": "../.."}).status_code in (400, 404)
    # the frame the Library and Engineering show: only they may hold it, and it holds nothing by itself
    r = c.get("/tag", headers={"Authorization": ""})
    csp = r.headers["content-security-policy"]
    assert r.status_code == 200 and "frame-ancestors http://localhost:8080" in csp and ":8083" in csp and "*" not in csp.split("frame-ancestors")[1]
    assert c.get("/tag.js", headers={"Authorization": ""}).status_code == 200
    assert ":8083" not in c.get("/").headers["content-security-policy"].split("frame-ancestors")[1]


def test_quotes_can_come_from_files_and_books(c, books):  # noqa: F811
    up(c, "documents", "Roof offer.txt", b"price")
    got = [x["path"] for x in c.get("/api/choose", params={"q": "roof", "what": "text"}).json()]
    assert "documents/Roof offer.txt" in got and "library:doc/Roof guide (2).txt" in got
    assert not [p for p in got if p.startswith(("contact:", "map:", "library:zim"))]
