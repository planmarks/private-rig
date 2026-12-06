"""Address search for My Maps, without internet.

The road data of each country (OpenStreetMap, from Geofabrik) also holds addresses, streets, towns and villages, and
named places such as shops and cafés. They are copied once into a small search file per country. Searching reads only
those files, so what you look for never leaves the computer.

Building runs as its own process (python -m private.maps_search ROAD_DATA SEARCH_FILE), so the memory it needs is
given back when it ends.
"""
import math
import re
import sqlite3
import sys
from pathlib import Path

# where a word is shortened in addresses: both forms are found
SHORT = {"maantee": "mnt", "tänav": "tn", "puiestee": "pst", "street": "st", "avenue": "ave", "road": "rd",
         "boulevard": "blvd", "katu": "k", "tie": "t", "iela": "iela", "gatan": "g", "strasse": "str", "straße": "str"}
PLACES = {"city": 1, "town": 2, "borough": 3, "suburb": 3, "quarter": 4, "village": 4, "municipality": 4, "island": 4,
          "neighbourhood": 5, "hamlet": 6, "isolated_dwelling": 7, "locality": 7, "islet": 7}
TOWNS = ("city", "town", "village", "suburb", "borough", "hamlet")  # what other things are said to be in
ROADS = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
         "pedestrian", "road", "service", "track", "footway", "cycleway", "path"}
THINGS = ("amenity", "shop", "tourism", "leisure", "office", "craft", "historic", "healthcare", "sport", "aeroway",
          "railway", "public_transport", "natural", "waterway", "building", "man_made", "club")
WEIGHT = {"street": 5, "address": 6, "thing": 6}
MOST = 10


def _label(v):
    return v.replace("_", " ").replace(";", ", ").capitalize()


def _alt(name):
    """Short forms of the words in a name, so 'Narva mnt' finds 'Narva maantee'."""
    words = re.findall(r"\w+", name.lower())
    return " ".join(SHORT[w] for w in words if w in SHORT)


def build(pbf, out):
    """Make the search file for one country's road data."""
    import osmium
    out, tmp = Path(out), Path(str(out) + ".part")
    tmp.unlink(missing_ok=True)
    rows, towns, streets = [], [], set()

    def where(o):
        if o.is_node():
            return (o.location.lon, o.location.lat) if o.location.valid() else None
        pts = [(n.location.lon, n.location.lat) for n in o.nodes if n.location.valid()]
        if not pts:
            return None
        if o.is_closed():  # a building or an area: its middle
            return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        return pts[len(pts) // 2]  # a street: somewhere along it
    keys = ("addr:housenumber", "place", "name")
    fp = osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY).with_locations().with_filter(osmium.filter.KeyFilter(*keys))
    for o in fp:
        t = o.tags
        at = where(o)
        if not at:
            continue
        name = t.get("name", "")
        hn = t.get("addr:housenumber", "")
        if hn:
            street = t.get("addr:street") or t.get("addr:place") or ""
            city = t.get("addr:city") or (t.get("addr:place") if t.get("addr:street") else "") or ""
            if street:
                detail = ", ".join(x for x in (city, t.get("addr:postcode", "")) if x)
                rows.append((f"{street} {hn}", detail, _alt(street), "address", at, WEIGHT["address"], city))
        if not name:
            continue
        p = t.get("place", "")
        if p in PLACES and o.is_node():
            rows.append((name, _label(p), "", "place", at, PLACES[p], ""))
            if p in TOWNS:
                towns.append((at, name))
            continue
        hw = t.get("highway", "")
        if hw in ROADS and o.is_way():
            k = (name.lower(), round(at[0], 2), round(at[1], 2))  # one per street and about 1 km
            if k not in streets:
                streets.add(k)
                rows.append((name, "Street", _alt(name), "street", at, WEIGHT["street"] + (hw in ("service", "track", "footway", "cycleway", "path")), ""))
            continue
        kind = next((k for k in THINGS if t.get(k) and t.get(k) != "yes"), None) or ("building" if t.get("building") else None)
        if kind:
            what = _label(t.get(kind) if t.get(kind) != "yes" else kind)
            addr = " ".join(x for x in (t.get("addr:street", ""), hn) if x)
            rows.append((name, ", ".join(x for x in (what, addr, t.get("addr:city", "")) if x), "", "thing", at, WEIGHT["thing"], t.get("addr:city", "")))
    # say which town each street and place is in, when the data does not
    grid = {}
    for (lon, lat), n in towns:
        grid.setdefault((int(lon * 10), int(lat * 10)), []).append((lon, lat, n))

    def near(lon, lat):
        best, far = "", 0.0004  # about 2 km
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for x, y, n in grid.get((int(lon * 10) + dx, int(lat * 10) + dy), ()):
                    d = (x - lon) ** 2 * math.cos(math.radians(lat)) ** 2 + (y - lat) ** 2
                    if d < far:
                        best, far = n, d
        return best
    db = sqlite3.connect(tmp)
    try:
        db.execute("CREATE VIRTUAL TABLE s USING fts5(name, detail, alt, kind UNINDEXED, lon UNINDEXED, lat UNINDEXED, w UNINDEXED,"
                   " tokenize='unicode61 remove_diacritics 2')")
        out_rows = []
        for name, detail, alt, kind, (lon, lat), w, city in rows:
            if kind in ("street", "thing", "address") and not city:
                town = near(lon, lat)
                if town:
                    detail = f"{detail}, {town}" if detail else town
            out_rows.append((name[:200], detail[:200], alt, kind, round(lon, 6), round(lat, 6), w))
        db.executemany("INSERT INTO s VALUES (?,?,?,?,?,?,?)", out_rows)
        db.execute("INSERT INTO s(s) VALUES ('optimize')")
        db.commit()
    finally:
        db.close()
    tmp.replace(out)
    return len(rows)


def _query(q):
    words = [w for w in re.findall(r"\w+", q.lower()) if w][:8]
    return " ".join(f'"{w}"*' for w in words)


def search(files, q, near=None):
    """The best matches in these search files: [{name, detail, kind, lon, lat}]."""
    fts = _query(q)
    if not fts:
        return []
    got = []
    for f in files:
        try:
            db = sqlite3.connect(f"file:{Path(f).as_posix()}?mode=ro", uri=True)
        except sqlite3.Error:
            continue
        try:
            got += db.execute("SELECT name, detail, kind, lon, lat, w, bm25(s, 10.0, 2.0, 5.0) FROM s WHERE s MATCH ? ORDER BY rank LIMIT 300",
                              (fts,)).fetchall()
        except sqlite3.Error:
            pass
        finally:
            db.close()
    words = re.findall(r"\w+", q.lower())

    def score(r):
        name, detail, kind, lon, lat, w, rank = r
        s = rank + w * 0.6  # lower is better
        low = name.lower()
        if low == q.strip().lower():
            s -= 6
        elif words and low.startswith(words[0]):
            s -= 2
        if near:
            km = math.hypot((lon - near[0]) * math.cos(math.radians(lat)), lat - near[1]) * 111
            s += min(6, math.log1p(km) * 0.8)
        return s
    out, seen = [], set()
    for r in sorted(got, key=score):
        k = (r[0].lower(), r[1].lower(), round(r[3], 3), round(r[4], 3))
        if k in seen:
            continue
        seen.add(k)
        out.append({"name": r[0], "detail": r[1], "kind": r[2], "lon": r[3], "lat": r[4]})
        if len(out) >= MOST:
            break
    return out


if __name__ == "__main__":
    print(build(sys.argv[1], sys.argv[2]))
