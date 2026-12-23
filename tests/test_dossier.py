"""Incognito's dossier: marking findings, more details, connections, the report and its PDF."""
import base64
import io
import time
from datetime import datetime, timedelta

import pytest
from test_incognito import ANNA, clean, me  # noqa: F401
from test_private import c  # noqa: F401

from private import dossier, files
from private import incognito as inc

LEAK = {"name": "Shop", "domain": "shop.ee", "date": "2021-04-01", "data": ["Email addresses", "Passwords"]}
RESULTS = {
    "passwords": {"time": 5, "items": [{"where": "mail", "count": 42}, {"where": "bank", "count": 0}]},
    "breaches": {"time": 5, "items": [{"email": "kim@x.ee", "source": "X", "breaches": [LEAK, {"name": "Old", "domain": "", "date": "", "data": []}]},
                                      {"email": "two@y.com", "source": "X", "breaches": [LEAK]}]},
    "google": {"time": 5, "items": [{"email": "kim@x.ee", "found": True, "name": "Kim", "calendar": True, "maps_reviews": 3, "maps_photos": 1, "maps": "https://maps.google.com/k"}]},
    "accounts": {"time": 5, "items": [{"email": "kim@x.ee", "accounts": [{"site": "Gravatar", "found": True, "url": "https://gravatar.com/x"}]}]},
    "usernames": {"time": 5, "items": [{"username": "kimo", "by_hand": [], "checked": {}, "sites": [
        {"site": "Shop", "url": "https://www.shop.ee/u/kimo", "found": True, "info": {"bio": "write to two@y.com, see github.com/kimo"}},
        {"site": "GitHub", "url": "https://github.com/kimo", "found": True, "info": {}}, {"site": "Nope", "url": "https://nope.ee", "found": False}]}]},
    "mentions": {"time": 5, "who": ["Kim Õun"], "items": [{"query": '"Kim Õun"', "results": [
        {"url": "https://news.ee/1", "title": "News", "on": "yes", "quote": "Kim Õun", "shows": ["date of birth"], "also": ["kimo"], "date": "2020-02-03"},
        {"url": "https://news.ee/2", "title": "Other", "on": "no"}, {"url": "https://news.ee/3", "title": "Closed", "on": "unknown"}]}]},
}


@pytest.fixture()
def full(c, clean):  # noqa: F811
    me(c, usernames=["kimo"], other_emails=["two@y.com"], social={})
    with files._lock:
        d = inc.load()
        d["results"] = RESULTS
        inc._save(d)
    return c


def say(c, keys, value="me", **k):  # noqa: F811
    return c.post("/api/incognito/mark", json={"keys": keys, "value": value}, **k)


def test_marks(full):
    r = full.get("/api/incognito").json()
    assert r["summary"] == {"passwords": 1, "passwords_total": 2, "breaches": 2, "stealers": 0, "accounts": 3, "google": 1, "pages": 2, "pages_new": 0}
    assert r["report"]["unmarked"] == 8 and r["report"]["tasks"] == [] and r["report"]["findings"] == []
    assert say(full, ["leak/Old", "account/https://github.com/kimo", "google/kim@x.ee", "password/mail"], "not").status_code == 200
    r = full.get("/api/incognito").json()
    assert (r["summary"]["breaches"], r["summary"]["accounts"], r["summary"]["google"], r["summary"]["passwords"]) == (1, 2, 0, 0)
    assert r["report"]["false"] == 4 and "leak/Old" not in {n["id"] for n in r["dossier"]["nodes"]}
    assert say(full, ["leak/Old"], "").status_code == 200 and "leak/Old" not in inc.load()["marks"]
    # a page that could not be opened counts once you say so
    assert say(full, ["page/https://news.ee/3"]).status_code == 200
    assert "page/https://news.ee/3" in {n["id"] for n in full.get("/api/incognito").json()["dossier"]["nodes"]}
    for bad in (["leak/Never"], ["page/https://zzz.ee"], ["leak/Shop", "x"]):
        assert say(full, bad).status_code == 400
    assert say(full, []).status_code == 422


def test_connections(full):
    g = full.get("/api/incognito").json()["dossier"]
    edges = {(e["a"], e["b"]): e["why"] for e in g["edges"]}
    assert ("email:kim@x.ee", "leak/Shop") in edges and ("email:two@y.com", "leak/Shop") in edges  # one leak, two emails
    assert edges["leak/Shop", "account/https://www.shop.ee/u/kimo"] == "same site, shop.ee"
    assert "says it" in edges["email:two@y.com", "account/https://www.shop.ee/u/kimo"]
    assert "links to it" in edges["account/https://www.shop.ee/u/kimo", "account/https://github.com/kimo"]
    assert ("user:kimo", "page/https://news.ee/1") in edges and ("name:Kim Õun", "page/https://news.ee/1") in edges
    ids = {n["id"] for n in g["nodes"]}
    assert all(a in ids and b in ids for a, b in edges) and "password" not in {n["kind"] for n in g["nodes"]}
    assert dossier._site("m.shop.co.uk") == "shop.co.uk" and dossier._site("a.b.example.ee") == "example.ee"


def test_report(full):
    everything = [f["key"] for f in dossier.findings(inc.load(), inc.targets())]
    say(full, everything)
    full.post("/api/incognito/broker", json={"id": "acxiom", "status": "found"})
    full.post("/api/incognito/broker", json={"id": "pipl", "status": "asked"})
    with files._lock:
        d = inc.load()
        d["brokers"]["pipl"]["letters"][0]["time"] = time.time() - 40 * 86400
        inc._save(d)
    r = full.get("/api/incognito").json()["report"]
    level = {a["key"]: a["level"] for a in r["tasks"]}
    assert level["password/mail"] == level["leak/Shop"] == level["google/kim@x.ee/calendar"] == level["page/https://news.ee/1"] == 1
    assert level["leak/Old"] == 3 and level["broker/acxiom"] == 1 and level["broker/pipl/late"] == 1
    assert [a["level"] for a in r["tasks"]] == sorted(a["level"] for a in r["tasks"])
    assert dict(map(tuple, ((k, tuple(v)) for k, v in r["exposed"])))["Date of birth"] == ("news.ee",)
    # ticked off: it goes last and stays ticked
    assert full.post("/api/incognito/done", json={"key": "leak/Shop"}).status_code == 200
    assert full.post("/api/incognito/done", json={"key": "nothing"}).status_code == 400
    last = full.get("/api/incognito").json()["report"]["tasks"][-1]
    assert last["key"] == "leak/Shop" and last["done"]
    # the PDF is A4 and says the same
    raw = full.post("/api/incognito/report", json={})
    assert raw.headers["content-type"] == "application/pdf"
    from pypdf import PdfReader
    pdf = PdfReader(io.BytesIO(raw.content))
    text = "\n".join(p.extract_text() for p in pdf.pages)
    assert [round(float(x)) for x in pdf.pages[0].mediabox[2:]] == [595, 842]
    for want in ("Kim Õun", "Do now", "Change the password of mail", "same site, shop.ee", "news.ee/1", "03/02/2020"):
        assert want in text
    # only what is correct
    say(full, everything, "not")
    say(full, ["account/https://gravatar.com/x"])
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(full.post("/api/incognito/report", json={}).content)).pages)
    assert "Gravatar" in text and "GitHub" not in text and "shop.ee" not in text


def test_a_long_report_and_an_empty_one(full):
    raw = full.post("/api/incognito/report", json={}).content
    assert raw.startswith(b"%PDF")
    with files._lock:
        d = inc.load()
        d["results"] = {"mentions": {"time": 5, "items": [{"query": '"Kim Õun"', "results": [
            {"url": f"https://n{i}.ee/" + "x" * 200, "title": "Long title 你好 " * 20, "on": "yes", "quote": "q " * 200} for i in range(300)]}]}}
        d["marks"] = {f"https://n{i}.ee/" + "x" * 200: "me" for i in range(300)}
        inc._save(d)
    g = full.get("/api/incognito").json()["dossier"]
    assert g["more"] == 140
    assert full.post("/api/incognito/report", json={}).content.startswith(b"%PDF")


def test_details(full, monkeypatch):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (320, 320), "red").save(b, "JPEG")
    photo = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    good = {"born": "1990-05-07", "birthplace": "Rannaküla", "nationality": "Estonian", "national_id": "39005070000", "domains": ["https://www.Kimo.ee/x"],
            "macs": ["0a-1b-2c-3d-4e-5f"], "photo": photo}
    save = lambda **k: full.post("/api/incognito/details", json={**good, **k})  # noqa: E731
    for bad in ({"born": "2990-01-01"}, {"born": "x"}, {"national_id": "!"}, {"domains": ["not a domain"]}, {"macs": ["12:34"]}, {"photo": "data:image/jpeg;base64,AAAA"},
                {"photo": "https://x.ee/a.jpg"}):
        assert save(**bad).status_code == 400, bad
    assert save().json()["domains"] == ["kimo.ee"]
    d = full.get("/api/incognito").json()
    assert d["details"]["macs"] == ["0A:1B:2C:3D:4E:5F"] and d["details"]["photo"] == photo
    # what is searched for: the domain and the place of birth, never the rest
    q = " ".join(d["queries"] + d["browser"])
    assert '"kimo.ee" -site:kimo.ee' in q and "Rannaküla" in q
    assert not any(x in q for x in ("39005070000", "1990", "0A:1B", "Estonian"))
    # the pages found are looked through for them on this computer, and the values themselves are not kept with the page
    sent = []

    def call(path, body, seconds=180):
        sent.append((path, body))
        return {"on": "yes", "title": "T", "quote": "", "where": "text", "also": ["07.05.1990", "39005070000", "kimo"], "date": "", "gone": False, "why": ""}
    monkeypatch.setattr(inc, "call", call)
    t = inc.targets()
    got = inc._look(["https://p.ee/1"], ["Kim Õun"], t, inc.load()["settings"]["pages"], tell=False)["https://p.ee/1"]
    assert got["shows"] == ["date of birth", "national ID number"] and got["also"] == ["kimo"]
    assert sent[0][0] == "/page" and "39005070000" in sent[0][1]["also"] and "39005070000" not in sent[0][1]["terms"]
    assert full.post("/api/incognito/report", json={}).content.startswith(b"%PDF")  # with the photo


def test_each_person_has_their_own(full):
    a = full.post("/api/incognito/family", json=ANNA).json()["id"]
    say(full, ["leak/Shop"])
    d = full.get("/api/incognito", params={"person": a}).json()
    assert d["marks"] == {} and d["report"]["findings"] == [] and d["report"]["name"] == "Anna Maria Kask"
    assert say(full, ["leak/Shop"], params={"person": a}).status_code == 400
    full.post("/api/incognito/details", params={"person": a}, json={"nationality": "Finnish"})
    assert full.get("/api/incognito").json()["details"]["nationality"] == ""
    assert full.get("/api/incognito", params={"person": a}).json()["details"]["nationality"] == "Finnish"


def test_number_plates(full):
    save = lambda p: full.post("/api/incognito/details", json={"plates": p})  # noqa: E731
    for bad in ("ABC", "1", '12"34', "x" * 20):
        assert save([bad]).status_code == 400
    assert save(["123abc", "123 ABC", "AB-1234", ""]).json()["plates"] == ["123 ABC", "AB-1234"]
    t = inc.targets()
    assert {'"123 ABC"', '"123ABC"', '"AB-1234"', '"AB1234"'} <= set(inc.queries(t)) and "123-ABC" in inc._terms(t)
    with files._lock:
        d = inc.load()
        d["results"]["mentions"] = {"time": 5, "who": [], "items": [{"query": '"123ABC"', "results": [{"url": "https://cars.ee/1", "title": "For sale", "on": "yes", "also": ["123ABC"]}]}]}
        inc._save(d)
    g = full.get("/api/incognito").json()["dossier"]
    assert ("plate:123 ABC", "page/https://cars.ee/1") in {(e["a"], e["b"]) for e in g["edges"]}
    save([])


def test_removed(full):
    hub, page = "account/https://github.com/kimo", "page/https://news.ee/1"
    get = lambda: full.get("/api/incognito").json()  # noqa: E731
    for bad in ("leak/Shop", "password/mail"):
        assert say(full, [bad], "gone").status_code == 400
    say(full, [hub, page])
    full.post("/api/incognito/done", json={"key": hub, "done": True})
    before = get()
    assert say(full, [hub, page], "gone").status_code == 200
    r = get()
    assert (r["summary"]["accounts"], r["summary"]["pages"]) == (before["summary"]["accounts"] - 1, before["summary"]["pages"] - 1)
    assert not {hub, page} & ({n["id"] for n in r["dossier"]["nodes"]} | {a["key"] for a in r["report"]["tasks"]} | {f["key"] for f in r["report"]["findings"]})
    assert [(x["title"], x["url"]) for x in r["report"]["removed"]] == [("GitHub", "https://github.com/kimo"), ("News", "https://news.ee/1")]
    assert full.post("/api/incognito/report", json={}).content[:4] == b"%PDF"
    site = {"items": [{"username": "kimo", "sites": [{"site": "GitHub", "url": "https://github.com/kimo", "found": True}]}]}
    read = lambda **k: {"items": [{"query": "x", "results": [{"url": "https://news.ee/1", "title": "News", "on": "yes", **k}]}]}  # noqa: E731
    now = time.time()
    with files._lock:
        d = inc.load()
        inc._again(d, "usernames", site, now - 60)  # a check that began before you said so proves nothing
        inc._again(d, "mentions", read(read=now - 60), now + 5)  # read before
        inc._again(d, "mentions", read(read=now + 60, where="search"), now + 5)  # only the search result still has it
        inc._again(d, "usernames", {"items": [{"username": "kimo", "sites": [{"site": "GitHub", "url": "https://github.com/kimo", "found": None}]}]}, now + 5)
        assert not d["back"] and len(d["removed"]) == 2
        inc._again(d, "usernames", site, now + 5)
        inc._again(d, "mentions", read(read=now + 60), now + 5)
        inc._save(d)
    r = get()
    tasks = {a["key"]: a for a in r["report"]["tasks"]}
    assert set(r["back"]) == {"account/https://github.com/kimo", "https://news.ee/1"} and r["marks"]["https://news.ee/1"] == "me" and r["report"]["removed"] == []
    assert tasks["back/" + hub]["level"] == 1 and not tasks[hub]["done"]  # the old tick is gone
    assert sum(n["kind"] == "back" for n in dossier.notices(datetime.now())) == 2 and not dossier.notices(datetime.now() + timedelta(days=8))
    say(full, [hub], "gone")
    with files._lock:  # the account really disappears: the record stays, and can be undone
        d = inc.load()
        d["results"]["usernames"] = {"time": now, "items": []}
        inc._save(d)
    assert [x["key"] for x in get()["report"]["removed"]] == [hub] and "account/https://github.com/kimo" not in get()["back"]
    assert say(full, [hub], "").status_code == 200 and get()["report"]["removed"] == []


def test_removed_page_is_read_again(full, monkeypatch):
    page, opened = "https://news.ee/1", []
    say(full, ["page/" + page], "gone")
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=0: opened.append(body["url"]) or {"on": "no", "gone": True, "title": "", "also": []})
    d = inc.load()
    t = inc.targets()
    who = inc.names(t, d["settings"]["pages"])
    rows = [{"url": page, "title": "News", "text": "", "on": "yes"}]
    inc._look([page], who, t, d["settings"]["pages"], tell=False)
    sig = inc._look([page], who, t, d["settings"]["pages"], tell=False)[page]["sig"]
    opened.clear()
    d["results"]["mentions"]["items"][0]["results"][0].update(read=time.time() - 100, sig=sig)
    inc._check(rows, [page], d, t, who, [])
    assert opened == [page]  # not taken from what was read before


def test_platforms(full):
    with files._lock:
        d = inc.load()
        d["results"]["usernames"]["items"][0]["sites"] += [
            {"site": "Steam", "url": "https://steamcommunity.com/id/kimo", "found": True, "info": {}}, {"site": "Steam (shop)", "url": "https://store.steampowered.com/kimo", "found": True},
            {"site": "Tiny board", "url": "https://kimo.tiny.example", "found": True, "tags": ["forum", "gaming"]}]
        inc._save(d)
    def types():
        r = full.get("/api/incognito").json()["platforms"]
        return r["count"], {k["name"]: [x["name"] for x in k["platforms"]] for k in r["types"]}
    n, was = types()
    assert n == 6 and was == {"Games": ["Steam", "Tiny board"], "Code and tech": ["GitHub"], "Email and cloud": ["Google"], "Social media and chat": ["Gravatar"], "Other": ["Shop"]}
    steam = full.get("/api/incognito").json()["platforms"]["types"][0]["platforms"][0]["finds"]
    assert [f["with"] for f in steam] == [["kimo"], ["kimo"]] and steam[0]["key"] == "account/https://steamcommunity.com/id/kimo"  # two addresses, one platform
    say(full, ["account/https://github.com/kimo"], "not")
    say(full, ["google/kim@x.ee"], "gone")
    assert types()[0] == 4 and "Code and tech" not in types()[1]
    say(full, ["account/https://steamcommunity.com/id/kimo"])
    assert dossier.make(inc.load())[:4] == b"%PDF"
    assert dossier.on_platforms([]) == {"count": 0, "types": []}


def test_platform_list_is_sound():
    from private import platforms as p
    hosts = [h for text in p.KNOWN.values() for x in text.split(";") for h in x.split("=")[1].split()]
    assert len(hosts) == len(set(hosts)) and all(dossier._site(h) == h for h in hosts)  # none twice, and each can be matched
    assert {k for k, _ in p.TAGS} <= set(p.KNOWN)
    assert p.which("x.com", "Twitter") == ("X (Twitter)", "Social media and chat") and p.which("a.example", "A", ["ru"]) == ("A", "Other")
