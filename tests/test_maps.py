import json

import pytest
from fastapi.testclient import TestClient
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from test_private import c  # noqa: F401

from app import check
from private import files, maps

KEY = "k" * 40
PLANET = "https://build.protomaps.com/20260101.pmtiles"
LAND = {"id": "testland", "name": "Testland", "in": "", "pbf": "", "boxes": [[20, 55, 30, 60]], "zoom": 7}
EDGE = {"id": "edgeland", "name": "Edgeland", "in": "", "pbf": "", "boxes": [[-10, 40, -5, 45]], "zoom": 7}


@pytest.fixture(scope="module")
def planet(tmp_path_factory):
    """A small whole-world map, zoom 0 to 7. Sea tiles are all the same, as in the real one."""
    p = tmp_path_factory.mktemp("planet") / "planet.pmtiles"

    def tiles():
        for t in range(zxy_to_tileid(8, 0, 0)):
            yield t, b"sea" if t % 3 == 0 else f"land {t}".encode()
    head = {"tile_compression": Compression.GZIP, "tile_type": TileType.MVT}
    maps._write(p, head, {"vector_layers": [{"id": "roads"}], "attribution": "test"}, tiles(), [[-180, -85, 180, 85]])
    return p.read_bytes()


def fake_get(planet, calls=None):
    def get(url, start, length):
        assert url == PLANET
        if calls is not None:
            calls.append(length)
        return planet[start:start + length], len(planet)
    return get


@pytest.fixture()
def clean(c, monkeypatch, tmp_path):  # noqa: F811
    (files.ROOT / "me" / maps.FILE).unlink(missing_ok=True)
    monkeypatch.setattr(maps, "DATA", tmp_path / "maps")
    monkeypatch.setitem(maps.REGIONS, "testland", LAND)
    monkeypatch.setitem(maps.REGIONS, "edgeland", EDGE)
    yield c


def want(boxes, top):
    return set(maps.tiles_in(boxes, top))


def test_extract_takes_only_the_tiles_of_the_region(planet, tmp_path):
    calls = []
    out = tmp_path / "testland.pmtiles"
    assert maps.extract(PLANET, LAND, out, get=fake_get(planet, calls), gap=0) == 7
    got = dict(maps._tiles_of(out))
    assert set(got) == want(LAND["boxes"], 7)
    assert all(v == (b"sea" if t % 3 == 0 else f"land {t}".encode()) for t, v in got.items())
    assert sum(calls) < len(planet) / 3  # it did not download the whole world
    assert out.stat().st_size < len(planet) / 5


def test_regions_are_joined_into_one_map(planet, tmp_path):
    a, b = tmp_path / "testland.pmtiles", tmp_path / "edgeland.pmtiles"
    maps.extract(PLANET, LAND, a, get=fake_get(planet))
    maps.extract(PLANET, EDGE, b, get=fake_get(planet))
    maps.join([a, b], tmp_path / "map.pmtiles")
    got = dict(maps._tiles_of(tmp_path / "map.pmtiles"))
    assert set(got) == want(LAND["boxes"], 7) | want(EDGE["boxes"], 7)
    assert got[0] == b"sea"


def test_big_countries_get_less_detail():
    assert maps.zoom_for(maps.REGIONS["estonia"]) == 15
    assert maps.zoom_for(maps.REGIONS["russia"]) < 15
    assert maps.zoom_for(maps.REGIONS["world"]) == 6


def test_downloading_a_country_and_serving_the_map(clean, planet, monkeypatch):
    monkeypatch.setattr(maps, "_latest", lambda: PLANET)
    monkeypatch.setattr(maps, "_piece", fake_get(planet))
    assert clean.get("/api/maps/tiles").status_code == 404
    maps._apply(["testland"])
    st = clean.get("/api/maps/status").json()
    assert st["map"] and [r["id"] for r in st["regions"]] == ["testland"] and st["regions"][0]["from"] == "20260101"
    assert st["bounds"] == LAND["boxes"][0]
    r = clean.get("/api/maps/tiles", headers={"Range": "bytes=0-126"})
    assert r.status_code == 206 and r.content[:7] == b"PMTiles"
    assert TestClient(clean.app, base_url="http://localhost:8081").get("/api/maps/tiles").status_code == 401  # only after logging in
    maps._apply(["testland", "edgeland"])
    assert set(dict(maps._tiles_of(maps.map_file()))) == want(LAND["boxes"], 7) | want(EDGE["boxes"], 7)
    maps._apply(["edgeland"])
    assert not (maps.DATA / "regions" / "testland.pmtiles").exists()
    assert [r["id"] for r in maps.status()["regions"]] == ["edgeland"]
    maps._apply([])
    assert not maps.map_file()


def test_places_routes_and_areas(clean):
    c = clean  # noqa: F811
    d = c.get("/api/maps").json()
    assert d["maps"][0]["name"] == "My map" and "📍" in d["icons"]
    mid = d["maps"][0]["id"]
    home = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "place", "name": "Home", "lon": 24.7536, "lat": 59.437, "icon": "🏠", "color": "#ef4444"}}).json()
    assert home["icon"] == "🏠" and home["lat"] == 59.437
    walk = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "route", "name": "Walk", "mode": "line",
                                                               "stops": [{"lon": 24.75, "lat": 59.43}, {"lon": 24.76, "lat": 59.44, "name": "Park"}]}}).json()
    assert 1.1 < walk["km"] < 1.3 and walk["line"] == [[24.75, 59.43], [24.76, 59.44]]
    ring = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "zone", "shape": "circle", "lon": 24.7, "lat": 59.4, "radius": 500}}).json()
    field = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "zone", "shape": "polygon", "name": "Field",
                                                                "points": [[24.0, 59.0], [24.01, 59.0], [24.01, 59.01]]}}).json()
    assert ring["name"] == "Area" and ring["radius"] == 500 and len(field["points"]) == 3
    note = (files.ROOT / "me" / maps.NOTE).read_text(encoding="utf-8")
    assert "Place: Home (59.43700, 24.75360)" in note and "Route (straight line): Walk" in note and "Park" in note
    assert "500 m around" in note and "Field, 3 corners" in note
    # changing keeps the id; the kind cannot change
    moved = c.post("/api/maps/item", json={"map": mid, "item": {"id": home["id"], "kind": "zone", "name": "Home", "lon": 24.8, "lat": 59.5}}).json()
    assert moved["id"] == home["id"] and moved["kind"] == "place" and moved["lon"] == 24.8
    for bad in ({"kind": "place", "lon": 500, "lat": 1}, {"kind": "route", "mode": "line", "stops": [{"lon": 1, "lat": 1}]},
                {"kind": "zone", "shape": "polygon", "points": [[1, 1], [2, 2]]}, {"kind": "zone", "shape": "circle", "lon": 1, "lat": 1, "radius": 0},
                {"kind": "nothing"}):
        assert c.post("/api/maps/item", json={"map": mid, "item": bad}).status_code == 400
    # road routes need road data
    r = c.post("/api/maps/route", json={"stops": [{"lon": 24.75, "lat": 59.43}, {"lon": 24.76, "lat": 59.44}], "mode": "auto"})
    assert r.status_code == 400 and ("road data" in r.json()["detail"] or "Valhalla" in r.json()["detail"])
    assert c.post("/api/maps/item/remove", json={"map": mid, "id": ring["id"]}).json()["ok"]
    assert len(c.get("/api/maps").json()["maps"][0]["items"]) == 3
    # more maps
    trips = c.post("/api/maps/map", json={"name": "Trips"}).json()
    assert [m["name"] for m in c.get("/api/maps").json()["maps"]] == ["My map", "Trips"]
    c.post("/api/maps/map/remove", json={"id": trips["id"]})
    assert c.post("/api/maps/view", json={"lon": 24.7, "lat": 59.4, "zoom": 12}).json()["ok"]
    assert c.get("/api/maps").json()["view"]["zoom"] == 12
    assert "Field" in json.dumps(maps.describe()[0])


def test_route_lines_are_decoded():
    assert maps.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@", 1e5) == [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]]


def test_road_route_from_valhalla(monkeypatch):
    class Actor:
        def route(self, req):
            assert req["costing"] == "bicycle" and len(req["locations"]) == 2
            return {"trip": {"summary": {"length": 3.2, "time": 600}, "legs": [
                {"shape": "_p~iF~ps|U_ulLnnqC", "maneuvers": [{"instruction": "Go north.", "length": 3.2}]}]}}
    monkeypatch.setitem(maps._roads, "actor", Actor())
    got = maps.route([{"lon": 1, "lat": 1}, {"lon": 2, "lat": 2}], "bicycle")
    assert got["km"] == 3.2 and got["minutes"] == 10 and got["steps"] == [{"text": "Go north.", "km": 3.2}] and len(got["line"]) == 2


def test_other_route_options_between_two_stops(clean, monkeypatch):
    c = clean  # noqa: F811
    asked = []

    def trip(km, minutes):
        return {"trip": {"summary": {"length": km, "time": minutes * 60}, "legs": [{"shape": "_p~iF~ps|U_ulLnnqC", "maneuvers": []}]}}

    class Actor:
        def route(self, req):
            asked.append(req.get("alternates"))
            return {**trip(10, 12), "alternates": [trip(9, 15), trip(12, 13)]}
    monkeypatch.setitem(maps._roads, "actor", Actor())
    two = [{"lon": 24.75, "lat": 59.43}, {"lon": 24.76, "lat": 59.44}]
    got = c.post("/api/maps/route", json={"stops": two, "mode": "auto"}).json()["options"]
    assert [(o["km"], o["minutes"]) for o in got] == [(10, 12), (9, 15), (12, 13)] and asked == [2]
    assert len(c.post("/api/maps/route", json={"stops": two + [{"lon": 24.77, "lat": 59.45}], "mode": "auto"}).json()["options"]) == 3
    assert asked[-1] is None  # Valhalla gives other ways only between two stops
    mid = c.get("/api/maps").json()["maps"][0]["id"]
    saved = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "route", "mode": "auto", "stops": two, "choice": 1}}).json()
    assert saved["choice"] == 1 and saved["km"] == 9
    n = len(asked)
    again = c.post("/api/maps/item", json={"map": mid, "item": {**saved, "name": "Other way"}}).json()
    assert again["km"] == 9 and len(asked) == n  # nothing changed in the route: not worked out again
    assert c.post("/api/maps/item", json={"map": mid, "item": {**saved, "choice": 0}}).json()["km"] == 10
    assert c.post("/api/maps/item", json={"map": mid, "item": {**saved, "choice": 7}}).json()["choice"] == 0
    assert c.post("/api/maps/item", json={"map": mid, "item": {"kind": "route", "mode": "line", "stops": two, "choice": 2}}).json()["choice"] == 0


def test_map_viewer_files(c):  # noqa: F811
    r = c.get("/maps/maplibre-gl.mjs")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert "worker-src 'self'" in r.headers["content-security-policy"]
    assert c.get("/maps/sprites/dark.json").json()
    assert c.get("/maps/fonts/Noto Sans Regular/0-255.pbf").content
    gone = c.get("/maps/fonts/Noto Sans Regular/65024-65279.pbf")
    assert gone.status_code == 200 and gone.content == b""
    for bad in ("/maps/../main.py", "/maps/..%2Fmain.py", "/maps/fonts/x.py", "/maps/nothing.js"):
        assert c.get(bad).status_code == 404


def test_check_helper_gives_only_map_files(monkeypatch):
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    t, h = TestClient(check.app), {"x-check-key": KEY}
    monkeypatch.setattr(check, "part", lambda url, start, length: (b"abc", 99))
    for url in ("https://example.com/x.pmtiles", "https://build.protomaps.com/../x", "http://build.protomaps.com/20260101.pmtiles"):
        assert t.post("/map/part", json={"url": url, "start": 0, "length": 3}, headers=h).status_code == 400
    r = t.post("/map/part", json={"url": "https://download.geofabrik.de/europe/estonia-latest.osm.pbf", "start": 0, "length": 3}, headers=h)
    assert r.content == b"abc" and r.headers["x-total"] == "99"
    assert t.post("/map/part", json={"url": PLANET, "start": 0, "length": 3}).status_code == 403


def test_groups(clean):
    c = clean  # noqa: F811
    mid = c.get("/api/maps").json()["maps"][0]["id"]
    shops = c.post("/api/maps/group", json={"map": mid, "name": "Shops"}).json()
    trips = c.post("/api/maps/group", json={"map": mid, "name": "Trips"}).json()
    assert shops["hidden"] is False
    assert c.post("/api/maps/group", json={"map": mid, "name": "shops"}).status_code == 400  # the same name twice
    a = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "place", "name": "Market", "lon": 24.7, "lat": 59.4, "group": shops["id"]}}).json()
    b = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "zone", "shape": "circle", "name": "Lake", "lon": 24.8, "lat": 59.3, "radius": 300, "group": trips["id"]}}).json()
    loose = c.post("/api/maps/item", json={"map": mid, "item": {"kind": "place", "name": "Bench", "lon": 24.6, "lat": 59.4}}).json()
    assert (a["group"], b["group"], loose["group"]) == (shops["id"], trips["id"], "")
    assert c.post("/api/maps/item", json={"map": mid, "item": {"kind": "place", "lon": 1, "lat": 1, "group": "nope"}}).status_code == 400
    note = (files.ROOT / "me" / maps.NOTE).read_text(encoding="utf-8")
    assert note.index("### Shops") < note.index("Market") < note.index("### Trips") < note.index("Lake") < note.index("### Not in a group") < note.index("Bench")
    # hiding is kept
    assert c.post("/api/maps/group/show", json={"map": mid, "id": shops["id"], "shown": False}).json()["ok"]
    c.post("/api/maps/group/show", json={"map": mid, "id": "", "shown": False})
    m = c.get("/api/maps").json()["maps"][0]
    assert [g["hidden"] for g in m["groups"]] == [True, False] and m["loose_hidden"]
    # order, rename, moving an item, delete
    c.post("/api/maps/group/move", json={"map": mid, "id": trips["id"], "step": -1})
    c.post("/api/maps/group", json={"map": mid, "id": trips["id"], "name": "Day trips"})
    c.post("/api/maps/item", json={"map": mid, "item": {**loose, "group": trips["id"]}})
    m = c.get("/api/maps").json()["maps"][0]
    assert [g["name"] for g in m["groups"]] == ["Day trips", "Shops"]
    assert {x["name"]: x["group"] for x in m["items"]}["Bench"] == trips["id"]
    assert c.post("/api/maps/group/remove", json={"map": mid, "id": trips["id"]}).json()["ok"]
    m = c.get("/api/maps").json()["maps"][0]
    assert [g["name"] for g in m["groups"]] == ["Shops"] and len(m["items"]) == 3
    assert {x["name"]: x["group"] for x in m["items"]} == {"Market": shops["id"], "Lake": "", "Bench": ""}
    assert any("Shops: Place: Market" in line for line in maps.describe()[0])


OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6" generator="test">
 <node id="1" lat="59.4370" lon="24.7536"><tag k="place" v="city"/><tag k="name" v="Tallinn"/></node>
 <node id="2" lat="59.4300" lon="24.7600"/><node id="3" lat="59.4320" lon="24.7700"/><node id="4" lat="59.4340" lon="24.7800"/>
 <node id="5" lat="59.4330" lon="24.7650"><tag k="addr:street" v="Narva maantee"/><tag k="addr:housenumber" v="7"/>
  <tag k="addr:city" v="Tallinn"/><tag k="addr:postcode" v="10117"/></node>
 <node id="6" lat="59.4335" lon="24.7660"><tag k="amenity" v="cafe"/><tag k="name" v="Kohvik Päike"/></node>
 <node id="7" lat="58.3850" lon="24.4970"><tag k="place" v="city"/><tag k="name" v="Pärnu"/></node>
 <node id="8" lat="58.3800" lon="24.5000"/><node id="9" lat="58.3810" lon="24.5100"/>
 <node id="11" lat="59.4400" lon="24.7400"/><node id="12" lat="59.4410" lon="24.7410"/><node id="13" lat="59.4420" lon="24.7400"/>
 <way id="10"><nd ref="2"/><nd ref="3"/><nd ref="4"/><tag k="highway" v="primary"/><tag k="name" v="Narva maantee"/></way>
 <way id="20"><nd ref="8"/><nd ref="9"/><tag k="highway" v="residential"/><tag k="name" v="Narva maantee"/></way>
 <way id="30"><nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="11"/><tag k="building" v="yes"/>
  <tag k="addr:street" v="Pikk"/><tag k="addr:housenumber" v="3a"/></way>
</osm>
"""


@pytest.fixture()
def roads_file(tmp_path):
    p = tmp_path / "tiny.osm"
    p.write_text(OSM, encoding="utf-8")
    return p


def test_address_search_is_made_from_road_data(roads_file, tmp_path):
    from private import maps_search as ms
    db = tmp_path / "s.db"
    maps._build_search(roads_file, db)  # as its own process, as on the computer
    find = lambda q, near=None: ms.search([db], q, near)  # noqa: E731
    top = find("narva mnt 7")[0]
    assert (top["name"], top["detail"], top["kind"]) == ("Narva maantee 7", "Tallinn, 10117", "address")
    assert find("parnu")[0]["name"] == "Pärnu" and find("päike")[0]["detail"] == "Cafe, Tallinn"
    assert find("pikk 3a")[0]["detail"] == "Tallinn"  # the town from the nearest town, as the data has none
    streets = [r for r in find("narva maantee") if r["kind"] == "street"]
    assert [s["detail"] for s in streets] == ["Street, Tallinn", "Street, Pärnu"]
    near_parnu = [r for r in find("narva maantee", near=(24.5, 58.38)) if r["kind"] == "street"]
    assert near_parnu[0]["detail"] == "Street, Pärnu"  # nearer first
    assert find("zzzz") == [] and find("   ") == [] and find('"; DROP') == []


def test_search_through_the_page(clean, roads_file, monkeypatch, planet):
    from private import maps_search as ms
    c = clean  # noqa: F811
    assert "needs a country" in c.get("/api/maps/search", params={"q": "narva"}).json()["why"]
    land = {**LAND, "pbf": "https://download.geofabrik.de/europe/testland-latest.osm.pbf"}
    monkeypatch.setitem(maps.REGIONS, "testland", land)
    monkeypatch.setattr(maps, "_latest", lambda: PLANET)
    monkeypatch.setattr(maps, "_piece", fake_get(planet))
    monkeypatch.setattr(maps, "_download", lambda url, p: p.write_bytes(b"x"))
    monkeypatch.setattr(maps, "_build_search", lambda pbf, out: ms.build(roads_file, out))
    monkeypatch.setattr(maps, "_has", lambda name: name == "osmium")
    maps._apply(["testland"])
    st = c.get("/api/maps/status").json()
    assert st["regions"][0]["search"] and st["searching"] == ""
    r = c.get("/api/maps/search", params={"q": "kohvik", "lon": 24.7, "lat": 59.4}).json()
    assert r["why"] == "" and r["results"][0]["name"] == "Kohvik Päike"
    maps._apply([])
    assert not list((maps.DATA / "search").glob("*.db"))


def test_geofabrik_redirect_to_http_stays_on_https():
    from app import netguard
    u = "https://download.geofabrik.de/europe/estonia/estonia-latest.osm.pbf"
    assert netguard._moved(u, "http://download.geofabrik.de/europe/estonia/estonia-261205.osm.pbf") == \
        "https://download.geofabrik.de/europe/estonia/estonia-261205.osm.pbf"
    assert netguard._moved(u, "estonia-261205.osm.pbf").startswith("https://download.geofabrik.de/europe/estonia/")
    assert netguard._moved(u, "http://evil.example/x").startswith("http://")  # another site: still refused later
    assert netguard._moved(u, "http://download.geofabrik.de:8080/x").startswith("http://")


def test_road_data_download_starts_again_when_a_newer_file_is_out(tmp_path, monkeypatch):
    old, new = b"A" * 25, b"B" * 30
    served = {"file": old}

    def piece(url, start, length):
        f = served["file"]
        if start >= 10 and f is old:
            served["file"] = f = new  # the next day's file comes out in the middle of the download
        return f[start:start + 10], len(f)
    monkeypatch.setattr(maps, "_piece", piece)
    monkeypatch.setattr(maps, "_room", lambda: None)
    p = tmp_path / "x.osm.pbf"
    maps._download("https://download.geofabrik.de/x-latest.osm.pbf", p)
    assert p.read_bytes() == new and not (tmp_path / "x.osm.size").exists()
    # a part left from before, without its size, is not trusted
    (tmp_path / "y.osm.download").write_bytes(b"old")
    maps._download("https://download.geofabrik.de/y-latest.osm.pbf", tmp_path / "y.osm.pbf")
    assert (tmp_path / "y.osm.pbf").read_bytes() == new
