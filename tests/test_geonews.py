import json

import pytest
from fastapi.testclient import TestClient

from app import auth, config, geonews, jobs, main, netguard, news, router


class J(jobs.Job):
    def __init__(self):
        super().__init__("test", None)


@pytest.fixture(scope="module")
def client():
    auth.set_password("correct horse battery")
    c = TestClient(main.app)
    auth._fails.clear()
    assert c.post("/api/login", json={"password": "correct horse battery"}).status_code == 200
    return c


def it(title, url, src, age=2.0):
    return {"title": title, "text": title + ". More words about it follow here.", "url": url, "source": src, "age": age}


ITEMS = [
    it("Missile strike hits Odesa port warehouse overnight", "https://bbc.example/1", "BBC", 3.0),
    it("Overnight missile strike on Odesa port warehouse kills two", "https://dw.example/1", "DW", 2.0),
    it("Strong earthquake shakes eastern Turkey villages", "https://aj.example/2", "Al Jazeera"),
    it("Online missile game scam spreads quickly", "https://verge.example/3", "Verge"),
]


@pytest.fixture
def fake(monkeypatch):
    config.save_interests({**config.INTERESTS, "places": [], "source_notes": {"bbc.example": "UK public broadcaster."},
                           "topics": [{"name": "Conflict", "keywords": ["missile", "earthquake"]}]})
    monkeypatch.setattr(news, "collect", lambda *a: ([dict(x) for x in ITEMS], []))
    monkeypatch.setattr(news, "ask", lambda tool, system, user, *a, **k: {"ratings": [
        {"id": int(line.split(".")[0]), "topic": 1, "score": 8} for line in user.split("\n")]})
    monkeypatch.setattr(geonews.web, "read_page", lambda u: (_ for _ in ()).throw(netguard.FetchError("no")))
    calls = {"facts": 0, "media": 0, "osm": []}

    def ask(tool, system, user, schema=None, *a, **k):
        p = schema["properties"]
        if "event" in p:
            calls["facts"] += 1
            if "Odesa" in user:
                return {"event": "Missile strike on Odesa port", "summary": "BBC says two died.", "country": "Ukraine",
                        "city": "Odesa", "spot": "Odesa port", "affected": "Port workers", "profits": "", "loses": "Ukraine",
                        "hashtags": ["#Odesa!", "Odesa", "<b>x</b>"]}
            if "earthquake" in user:
                return {"event": "Earthquake in eastern Türkiye", "summary": "S", "country": "Türkiye", "city": "", "spot": "",
                        "affected": "Villagers", "profits": "Builders", "loses": "Farmers", "hashtags": []}
            return {"event": "Game scam", "summary": "S", "country": "", "city": "", "spot": "", "affected": "", "profits": "",
                    "loses": "", "hashtags": []}
        if "portrayal" in p:
            calls["media"] += 1
            assert "UK public broadcaster" in user or "BBC" not in user  # the user's own note is used
            return {"portrayal": "As an attack.", "consensus": "All agree.", "leaning": "Western mainstream.",
                    "articles": [{"id": 1, "outlet": "Centre", "writing": "Calm."}, {"id": 9, "outlet": "x", "writing": "x"}]}
        if "events" in p:
            return {"events": [1, 1, 99]}
        raise AssertionError(p)
    monkeypatch.setattr(geonews, "ask", ask)

    def osm(**q):
        calls["osm"].append(q)
        if "port" in q.get("q", ""):
            return {"lat": "46.49", "lon": "30.74", "address": {"country_code": "ua"}, "geojson": {"type": "Point"}}
        return None
    monkeypatch.setattr(geonews, "_osm", osm)
    geonews._places_file().unlink(missing_ok=True)
    geonews._file().unlink(missing_ok=True)
    yield calls
    (config.WORKSPACE / "digests/interests.yaml").unlink()


def test_events_are_placed_on_the_map(fake, client):
    r = geonews.build(J())
    assert r["events"] == 3
    d = geonews.load()
    assert d["done"]
    ev = {e["event"]: e for e in d["events"]}
    odesa = ev["Missile strike on Odesa port"]
    assert odesa["count"] == 2 and len(odesa["articles"]) == 2  # two outlets, one event
    assert odesa["where"] == {"kind": "spot", "name": "Odesa port, Odesa, Ukraine", "code": "UA", "lat": 46.49, "lon": 30.74}
    assert odesa["hashtags"] == ["Odesa", "bxb"] and odesa["profits"] == geonews.UNCLEAR
    assert odesa["first"] and odesa["media"] and odesa["consensus"] == "All agree."
    assert odesa["articles"][0]["writing"] == "Calm." and not odesa["articles"][1]["writing"]
    assert odesa["articles"][0]["note"] == "UK public broadcaster."
    assert ev["Earthquake in eastern Türkiye"]["where"] == {"kind": "country", "name": "Turkey", "code": "TR"}
    assert ev["Game scam"]["where"]["kind"] == ""
    # the same events again: the model and the place search are not asked twice
    before, looked = fake["facts"], len(fake["osm"])
    geonews.build(J())
    assert fake["facts"] == before and len(fake["osm"]) == looked
    v = client.get("/api/geonews").json()
    assert len(v["events"]) == 3 and "text" not in v["events"][0]["articles"][0] and v["job"] is None


def test_city_outline_and_country_names(monkeypatch):
    geonews._places_file().unlink(missing_ok=True)
    ring = [[24.7, 59.4], [24.8, 59.4], [24.8, 59.5], [24.7, 59.5], [24.7, 59.4]]
    monkeypatch.setattr(geonews, "_osm", lambda **q: {"lat": "59.43", "lon": "24.75", "address": {"country_code": "ee"},
                                                      "geojson": {"type": "Polygon", "coordinates": [ring]}})
    w = geonews.locate("Estonia", "Tallinn", "")
    assert w["kind"] == "city" and w["code"] == "EE" and w["rings"] == [ring]
    # a place found in another country is not used
    monkeypatch.setattr(geonews, "_osm", lambda **q: {"lat": "1", "lon": "2", "address": {"country_code": "us"}})
    assert geonews.locate("Estonia", "Paide", "Old church")["kind"] == "country"

    def down(**q):
        raise netguard.FetchError("no")
    monkeypatch.setattr(geonews, "_osm", down)
    monkeypatch.setattr(geonews.places, "find", lambda t: [{"kind": "city", "code": "LV", "lat": 56.9, "lon": 24.1}])
    assert geonews.locate("Latvia", "Riga", "")["rings"] == []  # weather place search, without an outline
    for name, code in [("the United States", "US"), ("UK", "GB"), ("Estonia", "EE"), ("Gaza", "PS"), ("ee", "EE")]:
        assert geonews.country_code(name) == code


def test_markets_and_chat(fake, client, monkeypatch):
    geonews.build(J())
    e = next(e for e in geonews.load()["events"] if e["where"]["kind"] == "spot")
    t0 = e["first"]

    def series(sym, start, end):
        if sym == "^GSPC":
            return [(t0 - 4 * 3600, 100.0), (t0, 100.2), (t0 + 3600, 98.0)]
        if sym == "UAH=X":
            return [(t0 - 4 * 3600, 40.0), (t0, 40.0), (t0 + 3600, 40.1)]
        raise netguard.FetchError("no")
    monkeypatch.setattr(geonews, "_series", series)
    geonews._markets.clear()
    r = client.get(f"/api/geonews/markets/{e['id']}").json()
    moves = {m["symbol"]: m for m in r["moves"]}
    assert set(moves) == {"^GSPC", "UAH=X"} and moves["^GSPC"]["big"] and not moves["UAH=X"]["big"]
    assert moves["^GSPC"]["before"] == 0.2 and r["moves"][0]["symbol"] == "^GSPC"
    assert client.get("/api/geonews/markets/000000000000").status_code == 404
    assert client.get("/api/geonews/markets/x'").status_code == 404

    monkeypatch.setattr(geonews, "chat", lambda *a, **k: "Two died in **Odesa**.")
    out = router.handle(J(), "What happened in Odesa?", "geonews", "quick", [])
    assert out["tool"] == "geonews" and out["events"] == [geonews.load()["events"][0]["id"]]
    assert "Two died" in out["text"] and "(https://bbc.example/1)" in out["text"]


def test_world_map_file(client):
    r = client.get("/world.json")
    assert r.status_code == 200 and "max-age" in r.headers["cache-control"]
    d = json.loads(r.content)
    ids = [c["id"] for c in d["countries"]]
    assert len(ids) == len(set(ids)) and "EE" in ids and "AQ" not in ids
    html = client.get("/").text
    assert 'id="to-geo"' in html and "/geonews.js" in html and client.get("/geonews.js").status_code == 200
