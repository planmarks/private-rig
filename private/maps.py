"""My Maps: your own places, routes and areas on a dark map that works without internet.

What you mark is kept in a hidden file in About me, with a readable note, My maps.md, for you and for Ask.

The map and the road data are public. They are kept in My Space's own folder, not with your files: one map file per
country, joined into one, and a road graph for Valhalla, which works out road routes here on the computer.
My Space has no internet, so the online check helper downloads them. It is only told which public file and which part
of it, never your places or routes.
"""
import bisect
import gc
import gzip
import hashlib
import heapq
import json
import math
import mmap
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from pmtiles.tile import Compression, Entry, deserialize_directory, deserialize_header, tileid_to_zxy, zxy_to_tileid
from pmtiles.writer import finalize_header

from app import config

from . import business as biz
from . import files, origins
from .incognito import CHECK, Off, _key

FILE, NOTE = ".maps.json", "My maps.md"
HERE = Path(__file__).resolve().parent
REGIONS = {r["id"]: r for r in json.loads((HERE / "maps_regions.json").read_text(encoding="utf-8"))}
REGIONS["world"] = {"id": "world", "name": "Whole world (less detail)", "in": "", "pbf": "", "boxes": [[-180, -85, 180, 85]], "zoom": 6}
DATA = config.STATE / "maps"  # public map files only
ZOOM = 15  # the most detail Protomaps has
MOST_TILES = 3_000_000  # a bigger country gets less detail, so the list of tiles fits in memory
MOST_MAPS, MOST_ITEMS, MOST_STOPS, MOST_CORNERS, MOST_GROUPS = 50, 2000, 25, 500, 50
ROUTES = 3  # the best route and up to two other ways
ICONS = ("📍", "🏠", "💼", "⭐", "❤️", "🍽️", "☕", "🍺", "🛒", "⛽", "🅿️", "🏥", "💊", "🏫", "🏨", "⛺", "✈️", "🚉", "🚗",
         "🚲", "🚶", "⛰️", "🌲", "🏖️", "🎣", "🏋️", "⛪", "🏛️", "🎭", "📷", "🐾", "🛠️", "⚠️", "🚩")
COLORS = ("#ef4444", "#f97316", "#eab308", "#22c55e", "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899", "#e5e7eb")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MODES = {"auto": "Car", "bicycle": "Bike", "pedestrian": "Walk", "line": "Straight line"}
KINDS = {"place": "Place", "route": "Route", "zone": "Area"}

_lock = threading.Lock()  # one download or build at a time
_job = {"running": False, "step": "", "done": 0, "total": 0, "error": "", "started": 0.0, "finished": 0.0}
_roads = {"actor": None, "lock": threading.Lock()}


# ---------- your maps

def _folder():
    return biz._dir(files.ROOT / "me")


def _id():
    return secrets.token_hex(6)


def data():
    d = biz._load(_folder() / FILE, {})
    maps = [m for m in d.get("maps", []) if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"]]
    for m in maps:
        m["name"] = str(m.get("name") or "My map")[:80]
        m["groups"] = [{"id": g["id"], "name": str(g.get("name") or "Group")[:80], "hidden": bool(g.get("hidden"))}
                       for g in m.get("groups", []) if isinstance(g, dict) and isinstance(g.get("id"), str) and g["id"]]
        ids = {g["id"] for g in m["groups"]}
        m["items"] = [x for x in m.get("items", []) if isinstance(x, dict) and x.get("id") and x.get("kind") in KINDS]
        for x in m["items"]:
            x["group"] = x.get("group") if x.get("group") in ids else ""
            x["origin"] = x.get("origin") if x.get("origin") in origins.NAMES else "me"  # who made it, see origins.py
        m["loose_hidden"] = bool(m.get("loose_hidden"))  # the things in no group
    if not maps:
        maps = [{"id": "main", "name": "My map", "items": [], "groups": [], "loose_hidden": False}]
    view = d.get("view") if isinstance(d.get("view"), dict) else None
    return {"maps": maps, "view": view}


def _store(d):
    biz._write(_folder() / FILE, json.dumps(d, ensure_ascii=False, indent=1))
    biz._note(_folder(), NOTE, _note(d))


def _at(lat, lon):
    return f"{lat:.5f}, {lon:.5f}"


def describe_item(x):
    if x["kind"] == "place":
        t = f"Place: {x['name']} ({_at(x['lat'], x['lon'])})"
    elif x["kind"] == "route":
        names = [s.get("name") or _at(s["lat"], s["lon"]) for s in x["stops"]]
        t = f"Route ({MODES[x['mode']].lower()}): {x['name']}, {' → '.join(names)}, {x['km']} km"
        if x.get("minutes"):
            t += f", about {_duration(x['minutes'])}"
    elif x["shape"] == "circle":
        t = f"Area: {x['name']}, {_distance(x['radius'])} around {_at(x['lat'], x['lon'])}"
    else:
        t = f"Area: {x['name']}, {len(x['points'])} corners, {area_text(x['points'])}"
    return t + (f". {x['note']}" if x.get("note") else "")


def _note(d):
    t = "# My maps\nYour places, routes and areas. Change them in My Space, Tools, My Maps.\n"
    for m in d["maps"]:
        t += f"\n## {m['name']}\n"
        if not m["items"]:
            t += "Nothing marked yet.\n"
        for g in [*m["groups"], {"id": "", "name": "Not in a group"}]:
            got = [x for x in m["items"] if x["group"] == g["id"]]
            if got and (m["groups"] or g["id"]):
                t += f"\n### {g['name']}\n"
            t += "".join(f"- {describe_item(x)}\n" for x in got)
    return t


def _duration(minutes):
    h, m = divmod(round(minutes), 60)
    return f"{h} h {m} min" if h else f"{m} min"


def _distance(m):
    return f"{m / 1000:.1f} km" if m >= 1000 else f"{round(m)} m"


def _num(v, what, low, high):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise files.Bad(f"{what} is not a number.")
    if not math.isfinite(f) or not low <= f <= high:
        raise files.Bad(f"{what} is out of range.")
    return f


def _point(p, what="A point"):
    if isinstance(p, dict):
        p = (p.get("lon"), p.get("lat"))
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise files.Bad(f"{what} has no place on the map.")
    return [round(_num(p[0], "Longitude", -180, 180), 6), round(_num(p[1], "Latitude", -85.06, 85.06), 6)]


def _text(v, most):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(v or "")).strip()[:most]


def km_between(a, b):
    """a and b are [lon, lat]."""
    la1, la2, dl = math.radians(a[1]), math.radians(b[1]), math.radians(b[0] - a[0])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(h)))


def area_m2(points):
    """Of a shape on the earth's surface, roughly; fine for anything up to a country."""
    lat0 = math.radians(sum(p[1] for p in points) / len(points))
    xy = [(math.radians(p[0]) * 6371008.8 * math.cos(lat0), math.radians(p[1]) * 6371008.8) for p in points]
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))) / 2


def area_text(points):
    a = area_m2(points)
    return f"{a / 1e6:,.2f} km²" if a >= 1e6 else f"{a / 1e4:,.2f} ha" if a >= 1e4 else f"{round(a):,} m²"


def clean(x, old=None, groups=()):
    kind = x.get("kind") if not old else old["kind"]
    if kind not in KINDS:
        raise files.Bad("Choose a place, a route or an area.")
    out = {"id": old["id"] if old else _id(), "kind": kind, "name": _text(x.get("name"), 120) or KINDS[kind],
           "note": _text(x.get("note"), 2000), "color": x.get("color") if COLOR.fullmatch(str(x.get("color") or "")) else COLORS[5]}
    if x.get("group") and x["group"] not in groups:
        raise files.Bad("That group is gone. Reload the page.")
    out["group"] = x.get("group") or ""
    who = x.get("origin") or (old or {}).get("origin")
    out["origin"] = who if who in origins.NAMES else "me"
    if kind == "place":
        out["lon"], out["lat"] = _point(x, "The place")
        out["icon"] = x.get("icon") if x.get("icon") in ICONS else ICONS[0]
    elif kind == "route":
        stops = x.get("stops") or []
        if not isinstance(stops, list) or not 2 <= len(stops) <= MOST_STOPS:
            raise files.Bad(f"A route needs 2 to {MOST_STOPS} stops.")
        out["stops"] = [dict(zip(("lon", "lat"), _point(s, "A stop")), name=_text(s.get("name") if isinstance(s, dict) else "", 80)) for s in stops]
        out["mode"] = x.get("mode") if x.get("mode") in MODES else "auto"
        choice = x.get("choice")
        out["choice"] = choice if isinstance(choice, int) and not isinstance(choice, bool) and 0 <= choice < ROUTES else 0
        same = old and old.get("mode") == out["mode"] and old.get("choice", 0) == out["choice"]             and [(s["lon"], s["lat"]) for s in old["stops"]] == [(s["lon"], s["lat"]) for s in out["stops"]]
        if same:
            out.update({k: old[k] for k in ("line", "km", "minutes", "steps")})
        else:
            options = routes(out["stops"], out["mode"])
            out["choice"] = min(out["choice"], len(options) - 1)
            out.update(options[out["choice"]])
    else:
        out["shape"] = "circle" if x.get("shape") == "circle" else "polygon"
        if out["shape"] == "circle":
            out["lon"], out["lat"] = _point(x, "The middle")
            out["radius"] = round(_num(x.get("radius"), "The radius", 1, 2_000_000), 1)
        else:
            pts = x.get("points") or []
            if not isinstance(pts, list) or not 3 <= len(pts) <= MOST_CORNERS:
                raise files.Bad(f"An area needs 3 to {MOST_CORNERS} corners.")
            out["points"] = [_point(p, "A corner") for p in pts]
    return out


def save_map(m):
    with files._lock:
        d = data()
        name = _text(m.get("name"), 80)
        if not name:
            raise files.Bad("Give the map a name.")
        got = next((x for x in d["maps"] if x["id"] == m.get("id")), None)
        if m.get("id") and not got:
            raise files.Bad("That map is gone. Reload the page.")
        if got:
            got["name"] = name
        else:
            if len(d["maps"]) >= MOST_MAPS:
                raise files.Bad(f"You can keep up to {MOST_MAPS} maps.")
            got = {"id": _id(), "name": name, "items": [], "groups": [], "loose_hidden": False}
            d["maps"].append(got)
        _store(d)
        return got


def remove_map(mid):
    with files._lock:
        d = data()
        if not any(m["id"] == mid for m in d["maps"]):
            raise files.Bad("That map is gone. Reload the page.")
        d["maps"] = [m for m in d["maps"] if m["id"] != mid]
        _store(d)


def _map(d, mid):
    m = next((m for m in d["maps"] if m["id"] == mid), None)
    if not m:
        raise files.Bad("That map is gone. Reload the page.")
    return m


def save_item(mid, x):
    with files._lock:
        d = data()
        m = _map(d, mid)
        at = next((n for n, y in enumerate(m["items"]) if x.get("id") and y["id"] == x["id"]), None)
        if x.get("id") and at is None:
            raise files.Bad("That was removed meanwhile. Reload the page.")
        if at is None and sum(len(y["items"]) for y in d["maps"]) >= MOST_ITEMS:
            raise files.Bad(f"You can keep up to {MOST_ITEMS} places, routes and areas.")
        got = clean(x, m["items"][at] if at is not None else None, {g["id"] for g in m["groups"]})
        if at is None:
            m["items"].append(got)
        else:
            m["items"][at] = got
        _store(d)
        return got


def set_origin(mid, iid, value):
    with files._lock:
        d = data()
        x = next((x for x in _map(d, mid)["items"] if x["id"] == iid), None)
        if not x:
            raise files.Bad("That was removed meanwhile. Reload the page.")
        x["origin"] = value
        _store(d)


def remove_item(mid, iid):
    with files._lock:
        d = data()
        m = _map(d, mid)
        if not any(y["id"] == iid for y in m["items"]):
            raise files.Bad("That was removed already.")
        m["items"] = [y for y in m["items"] if y["id"] != iid]
        _store(d)


def save_group(mid, g):
    """A new group, or a new name for one."""
    with files._lock:
        d = data()
        m = _map(d, mid)
        name = _text(g.get("name"), 80)
        if not name:
            raise files.Bad("Give the group a name.")
        got = next((x for x in m["groups"] if x["id"] == g.get("id")), None)
        if g.get("id") and not got:
            raise files.Bad("That group is gone. Reload the page.")
        if any(x["name"].lower() == name.lower() and x is not got for x in m["groups"]):
            raise files.Bad("This map has a group with that name already.")
        if got:
            got["name"] = name
        else:
            if len(m["groups"]) >= MOST_GROUPS:
                raise files.Bad(f"A map can have up to {MOST_GROUPS} groups.")
            got = {"id": _id(), "name": name, "hidden": False}
            m["groups"].append(got)
        _store(d)
        return got


def remove_group(mid, gid):
    """The group goes; what was in it stays, in no group."""
    with files._lock:
        d = data()
        m = _map(d, mid)
        if not any(g["id"] == gid for g in m["groups"]):
            raise files.Bad("That group was removed already.")
        m["groups"] = [g for g in m["groups"] if g["id"] != gid]
        for x in m["items"]:
            if x["group"] == gid:
                x["group"] = ""
        _store(d)


def show_group(mid, gid, shown):
    """Show or hide a group on the map. '' is everything in no group."""
    with files._lock:
        d = data()
        m = _map(d, mid)
        if gid:
            g = next((g for g in m["groups"] if g["id"] == gid), None)
            if not g:
                raise files.Bad("That group is gone. Reload the page.")
            g["hidden"] = not shown
        else:
            m["loose_hidden"] = not shown
        biz._write(_folder() / FILE, json.dumps(d, ensure_ascii=False, indent=1))  # the note does not change


def move_group(mid, gid, step):
    """Move a group up (-1) or down (1) in the list."""
    with files._lock:
        d = data()
        m = _map(d, mid)
        at = next((n for n, g in enumerate(m["groups"]) if g["id"] == gid), None)
        if at is None:
            raise files.Bad("That group is gone. Reload the page.")
        to = at + (1 if step > 0 else -1)
        if 0 <= to < len(m["groups"]):
            m["groups"][at], m["groups"][to] = m["groups"][to], m["groups"][at]
            _store(d)


def save_view(v):
    with files._lock:
        d = data()
        lon, lat = _point(v)
        d["view"] = {"lon": lon, "lat": lat, "zoom": round(_num(v.get("zoom"), "The zoom", 0, 22), 2)}
        biz._write(_folder() / FILE, json.dumps(d, ensure_ascii=False, indent=1))  # the note does not change


def describe():
    """For Ask: (lines, extra)."""
    d = data()
    names = {g["id"]: g["name"] for m in d["maps"] for g in m["groups"]}
    items = [f"{m['name']}" + (f", {names[x['group']]}" if x["group"] else "") + f": {describe_item(x)}" for m in d["maps"] for x in m["items"]]
    return items, ""


# ---------- road routes, worked out here by Valhalla

def _roads_dir():
    return DATA / "roads"


def routing():
    """'' when road routes work, otherwise why not."""
    try:
        import valhalla  # noqa: F401
    except ImportError:
        return "Road routes need Valhalla, which is not installed. Run the installer again (it needs Python 3.12 or newer)."
    if not (_roads_dir() / "valhalla.json").is_file():
        return "Road routes need road data. Add a country in Map settings."
    return ""


def _actor():
    if _roads["actor"] is None:
        why = routing()
        if why:
            raise files.Bad(why)
        import valhalla
        _roads["actor"] = valhalla.Actor(str(_roads_dir() / "valhalla.json"))
    return _roads["actor"]


def _drop_actor():
    _roads["actor"] = None
    gc.collect()  # lets go of the road files, so they can be replaced


def decode(s, precision=1e6):
    """Valhalla's route line: an encoded polyline, 6 decimals. [[lon, lat], ...]"""
    out, i, lat, lon = [], 0, 0, 0
    while i < len(s):
        got = []
        for _ in range(2):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            got.append(~(res >> 1) if res & 1 else res >> 1)
        lat += got[0]
        lon += got[1]
        out.append([round(lon / precision, 6), round(lat / precision, 6)])
    return out


def route(stops, mode):
    """{line, km, minutes, steps} for stops [{lon, lat}, ...]: the best route."""
    return routes(stops, mode)[0]


def routes(stops, mode):
    """The best route and, between two stops, up to two other ways: [{line, km, minutes, steps}, ...]."""
    pts = [[s["lon"], s["lat"]] for s in stops]
    if mode == "line":
        return [{"line": pts, "km": round(sum(km_between(a, b) for a, b in zip(pts, pts[1:])), 2), "minutes": None, "steps": []}]
    req = {"locations": [{"lon": s["lon"], "lat": s["lat"], "type": "break"} for s in stops], "costing": mode,
           "units": "kilometers", "directions_options": {"units": "kilometers", "language": "en-US"}}
    if len(stops) == 2:  # Valhalla gives other ways only between two stops
        req["alternates"] = ROUTES - 1
    with _roads["lock"]:
        try:
            got = _actor().route(req)
        except files.Bad:
            raise
        except Exception as e:
            t = str(e)
            if "171" in t or "No suitable edges" in t:
                raise files.Bad("A stop is too far from a road in the countries you have. Move it closer to a road.")
            if "442" in t or "No path could be found" in t:
                raise files.Bad("There is no road route between these stops. Try another way of travel, or a straight line.")
            if "154" in t or "exceeds" in t.lower():
                raise files.Bad("The route is too long for this way of travel.")
            raise files.Bad("Valhalla could not work out the route.")
    trips = [got["trip"]] + [a["trip"] for a in got.get("alternates") or [] if isinstance(a, dict) and a.get("trip")]
    return [_trip(t) for t in trips[:ROUTES]]


def _trip(trip):
    line, steps = [], []
    for leg in trip["legs"]:
        part = decode(leg["shape"])
        line += part[1:] if line else part
        for m in leg.get("maneuvers", []):
            steps.append({"text": m.get("instruction", ""), "km": round(m.get("length", 0), 2)})
    if len(line) > 20000:  # keep the saved file small
        line = line[::math.ceil(len(line) / 20000)] + [line[-1]]
    return {"line": line, "km": round(trip["summary"]["length"], 2), "minutes": round(trip["summary"]["time"] / 60, 1), "steps": steps[:400]}


# ---------- the map files

def installed():
    try:
        d = json.loads((DATA / "regions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def map_file():
    p = DATA / "map.pmtiles"
    return p if p.is_file() else None


def catalog():
    have = installed()
    return [{"id": r["id"], "name": r["name"], "in": r["in"], "roads": bool(r["pbf"]), "have": r["id"] in have} for r in REGIONS.values()]


def status():
    have = installed()
    f = map_file()
    return {"regions": [{"id": k, "name": REGIONS[k]["name"] if k in REGIONS else k, **v, "search": (DATA / "search" / f"{k}.db").is_file()}
                        for k, v in have.items()],
            "map": bool(f), "version": int(f.stat().st_mtime) if f else 0, "routing": routing(), "searching": searching(),
            "job": dict(_job), "bounds": _bounds(have)}


def _bounds(have):
    bs = [b for k in have if k in REGIONS and k != "world" for b in REGIONS[k]["boxes"]]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)] if bs else None


def _piece(url, start, length):
    """A part of a public file, through the online check helper."""
    for attempt in range(5):
        try:
            r = httpx.post(CHECK + "/map/part", json={"url": url, "start": start, "length": length},
                           headers={"x-check-key": _key()}, timeout=300, trust_env=False)
        except httpx.HTTPError:
            if attempt == 4:
                raise Off("The online check helper is not running. Run the installer again, or restart the computer.")
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r.content, int(r.headers.get("x-total", 0))
        if r.status_code == 403:
            raise Off("The online check helper did not accept My Space. Run the installer again.")
        if r.status_code == 502 and attempt < 4:
            time.sleep(5 * (attempt + 1))
            continue
        try:
            raise files.Bad(str(r.json().get("detail", "The download failed."))[:300])
        except ValueError:
            raise files.Bad("The download failed.")


def _latest():
    try:
        r = httpx.post(CHECK + "/map/latest", json={}, headers={"x-check-key": _key()}, timeout=60, trust_env=False)
    except httpx.HTTPError:
        raise Off("The online check helper is not running. Run the installer again, or restart the computer.")
    if r.status_code != 200:
        raise files.Bad("Protomaps, where the map comes from, did not answer. Try again later.")
    return r.json()["url"]


def _room(need=0):
    DATA.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(DATA).free - need < files.FREE:
        raise files.Bad("The disk is almost full, so the map was not downloaded.")


def _say(step, done=0, total=0):
    _job.update(step=step, done=done, total=total)


def tiles_in(boxes, top):
    """The tile numbers, in order, that cover the boxes from zoom 0 to top."""
    got = set()
    for z in range(top + 1):
        n = 1 << z
        for w, s, e, nn in boxes:
            x0, x1 = _tx(w, n), _tx(e, n)
            y0, y1 = _ty(nn, n), _ty(s, n)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    got.add(zxy_to_tileid(z, x, y))
    return sorted(got)


def _tx(lon, n):
    return min(n - 1, max(0, int((lon + 180) / 360 * n)))


def _ty(lat, n):
    lat = math.radians(max(-85.0511, min(85.0511, lat)))
    return min(n - 1, max(0, int((1 - math.log(math.tan(lat) + 1 / math.cos(lat)) / math.pi) / 2 * n)))


def _count(boxes, z):
    n = 1 << z
    return sum((_tx(e, n) - _tx(w, n) + 1) * (_ty(s, n) - _ty(nn, n) + 1) for w, s, e, nn in boxes)


def zoom_for(region):
    top = region.get("zoom", ZOOM)
    while top > 8 and sum(_count(region["boxes"], z) for z in range(top + 1)) > MOST_TILES:
        top -= 1
    return top


def _ranges(parts, gap, most):
    """Join nearby (offset, length) parts into fewer downloads: [(start, length, [parts])]."""
    out = []
    for off, ln in sorted(set(parts)):
        if out and off - (out[-1][0] + out[-1][1]) <= gap and out[-1][1] < most:
            s, l, ps = out[-1]
            out[-1] = (s, max(l, off + ln - s), ps + [(off, ln)])
        else:
            out.append((off, ln, [(off, ln)]))
    return out


def extract(url, region, out, get=None, gap=256_000):
    """Cut one region out of the whole-world map: only the parts it needs are downloaded."""
    get = get or _piece
    top = zoom_for(region)
    need = tiles_in(region["boxes"], top)
    head = get(url, 0, 16384)[0]
    h = deserialize_header(head[:127])
    meta = get(url, h["metadata_offset"], h["metadata_length"])[0] if h["metadata_length"] else b"{}"
    if h["internal_compression"] == Compression.GZIP:
        meta = gzip.decompress(meta)
    # walk the directories: only the parts that hold tiles we need
    found, level = [], [(h["root_offset"], h["root_length"], 1 << 62)]
    while level:
        blobs = _fetch(url, [(o, ln) for o, ln, _ in level], get, gap=min(gap, 64_000))
        nxt = []
        for off, ln, hi in level:
            entries = deserialize_directory(blobs[(off, ln)])
            for i, e in enumerate(entries):
                end = entries[i + 1].tile_id if i + 1 < len(entries) else hi
                if e.run_length == 0:
                    a = bisect.bisect_left(need, e.tile_id)
                    if a < len(need) and need[a] < end:
                        nxt.append((h["leaf_directory_offset"] + e.offset, e.length, end))
                else:
                    a = bisect.bisect_left(need, e.tile_id)
                    b = bisect.bisect_left(need, e.tile_id + e.run_length)
                    found += [(t, e.offset, e.length) for t in need[a:b]]
        level = nxt
    if not found:
        raise files.Bad("The map has nothing for that place.")
    # download the tiles, in as few pieces as is sensible, into a temporary file
    parts = sorted({(o, ln) for _, o, ln in found})
    total = sum(ln for _, ln in parts)
    _room(total * 2)
    tmp = out.with_suffix(".download")
    where, done = {}, 0
    try:
        with open(tmp, "wb") as f:
            for start, length, ps in _ranges(parts, gap, 16_000_000):
                blob = get(url, h["tile_data_offset"] + start, length)[0]
                for o, ln in ps:
                    where[(o, ln)] = f.tell()
                    f.write(blob[o - start:o - start + ln])
                done += sum(ln for _, ln in ps)
                _say(_job["step"], done, total)
                _room()
        with open(tmp, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            tiles = ((t, mm[where[(o, ln)]:where[(o, ln)] + ln]) for t, o, ln in sorted(found))
            _write(out, h, json.loads(meta), tiles, region["boxes"])
    finally:
        tmp.unlink(missing_ok=True)
    return top


def _fetch(url, parts, get, gap):
    out = {}
    for start, length, ps in _ranges(parts, gap, 16_000_000):
        blob = get(url, start, length)[0]
        for o, ln in ps:
            out[(o, ln)] = blob[o - start:o - start + ln]
    return out


def _write(out, h, meta, tiles, boxes):
    """A PMTiles file from (tile number, bytes) in order. The same tile is kept once (the sea is mostly the same)."""
    tmp, part = out.with_suffix(".part"), out.with_suffix(".tiles")
    seen, entries, n, size = {}, [], 0, 0
    try:
        with open(part, "wb") as f:
            for t, blob in tiles:
                k = hashlib.blake2b(blob, digest_size=16).digest()
                if k not in seen:
                    seen[k] = size
                    f.write(blob)
                    size += len(blob)
                off = seen[k]
                last = entries[-1] if entries else None
                if last and last.offset == off and last.tile_id + last.run_length == t:
                    last.run_length += 1
                else:
                    entries.append(Entry(t, off, len(blob), 1))
                n += 1
        if not entries:
            raise files.Bad("The map has nothing for that place.")
        head = {k: h[k] for k in ("tile_compression", "tile_type")}
        w, s = min(b[0] for b in boxes), min(b[1] for b in boxes)
        e, nn = max(b[2] for b in boxes), max(b[3] for b in boxes)
        top = tileid_to_zxy(entries[-1].tile_id)[0]
        head.update(min_lon_e7=int(w * 1e7), min_lat_e7=int(s * 1e7), max_lon_e7=int(e * 1e7), max_lat_e7=int(nn * 1e7),
                    center_zoom=min(top, 8), center_lon_e7=int((w + e) / 2 * 1e7), center_lat_e7=int((s + nn) / 2 * 1e7))
        hb, root, m, leaves = finalize_header(head, n, entries, len(seen), meta, False, size)
        with open(tmp, "wb") as f:
            f.write(hb + root + m + leaves)
            with open(part, "rb") as g:
                shutil.copyfileobj(g, f, 1 << 20)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


def _tiles_of(path):
    """(tile number, bytes) of a PMTiles file, in order."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        h = deserialize_header(mm[:127])

        def walk(off, ln):
            for e in deserialize_directory(mm[off:off + ln]):
                if e.run_length == 0:
                    yield from walk(h["leaf_directory_offset"] + e.offset, e.length)
                else:
                    blob = mm[h["tile_data_offset"] + e.offset:h["tile_data_offset"] + e.offset + e.length]
                    for i in range(e.run_length):
                        yield e.tile_id + i, blob
        yield from walk(h["root_offset"], h["root_length"])


def join(paths, out):
    """Many regions as one map file. Where they overlap, the first one's tile is kept."""
    with open(paths[0], "rb") as f:
        h = deserialize_header(f.read(127))
        f.seek(h["metadata_offset"])
        meta = f.read(h["metadata_length"])
    meta = json.loads(gzip.decompress(meta) if h["internal_compression"] == Compression.GZIP else meta)

    def merged():
        last = None
        for t, blob in heapq.merge(*(_tiles_of(p) for p in paths), key=lambda x: x[0]):
            if t != last:
                yield t, blob
                last = t
    boxes = [b for p in paths for b in REGIONS.get(p.stem, {"boxes": [[-180, -85, 180, 85]]})["boxes"]]
    _write(out, h, meta, merged(), boxes)


def _download(url, path):
    """A whole public file in pieces; a part that is already there is kept, so a stopped download continues."""
    tmp, size = path.with_suffix(".download"), path.with_suffix(".size")
    have = tmp.stat().st_size if tmp.exists() else 0
    try:
        was = int(size.read_text())
    except (OSError, ValueError):
        was, have = None, 0  # a part without its size cannot be trusted
    total = None
    with open(tmp, "ab") as f:
        while total is None or have < total:
            try:
                blob, total = _piece(url, have, 16_000_000)
            except files.Bad as e:
                if have and "past the end" in str(e):
                    break
                raise
            if total != was:  # a newer file is out (Geofabrik makes one a day): start it from the beginning
                f.seek(0)
                f.truncate()
                size.write_text(str(total))
                was = total
                if have:
                    have = 0
                    continue
            f.write(blob)
            have += len(blob)
            _say(_job["step"], have, total)
            _room()
    tmp.replace(path)
    size.unlink(missing_ok=True)


def _build_roads(pbfs):
    """Valhalla's road graph from the road data of every region. Takes minutes; the old graph works meanwhile."""
    import valhalla
    work, old, now = DATA / "roads-new", DATA / "roads-old", _roads_dir()
    shutil.rmtree(work, ignore_errors=True)
    (work / "tiles").mkdir(parents=True)

    def setup(where):
        c = valhalla.get_config(tile_extract="", tile_dir=where / "tiles")
        c["mjolnir"]["concurrency"] = 2
        for k in ("admin", "timezone", "transit_dir", "transit_feeds_dir", "landmarks"):
            c["mjolnir"].pop(k, None)
        c["additional_data"] = {"elevation": ""}
        return c
    (work / "build.json").write_text(json.dumps(setup(work)), encoding="utf-8")
    from valhalla import _scripts  # the program comes inside the package; the service has no PATH to it
    exe = _scripts.PYVALHALLA_BIN_DIR / ("valhalla_build_tiles.exe" if _scripts.IS_WIN else "valhalla_build_tiles")
    p = subprocess.run([str(exe), "-c", str(work / "build.json"), *map(str, pbfs)], capture_output=True, text=True, timeout=12 * 3600,
                       env=dict(os.environ, PATH=_scripts.WIN_LIB_DIR) if _scripts.IS_WIN else None)
    if p.returncode or not any((work / "tiles").iterdir()):
        shutil.rmtree(work, ignore_errors=True)
        tail = " ".join((p.stderr or p.stdout or "").strip().splitlines()[-2:])[:300]
        raise files.Bad("Building the road routes failed." + (f" Valhalla said: {tail}" if tail else ""))
    with _roads["lock"]:
        _drop_actor()
        shutil.rmtree(old, ignore_errors=True)
        if now.exists():
            now.rename(old)
        work.rename(now)
        (now / "build.json").unlink(missing_ok=True)
        (now / "valhalla.json").write_text(json.dumps(setup(now)), encoding="utf-8")
    shutil.rmtree(old, ignore_errors=True)


def change(want):
    """Start downloading and building for exactly these regions. Returns at once; status() shows how it goes."""
    want = list(dict.fromkeys(want))
    bad = [w for w in want if w not in REGIONS]
    if bad:
        raise files.Bad("Unknown country or region.")
    if len(want) > 20:
        raise files.Bad("Choose up to 20 countries and regions.")
    if not _lock.acquire(blocking=False):
        raise files.Bad("A map download is running already. Wait for it to finish.")
    _job.update(running=True, step="Starting", done=0, total=0, error="", started=time.time(), finished=0.0)
    threading.Thread(target=_run, args=(want,), daemon=True).start()


def _run(want):
    try:
        _apply(want)
        _say("Ready")
    except (files.Bad, Off) as e:
        _job["error"] = str(e)
    except OSError as e:
        _job["error"] = f"The disk refused: {e.strerror or type(e).__name__}"
    except Exception as e:  # keep My Space running whatever happens
        _job["error"] = f"The map download stopped ({type(e).__name__})."
    finally:
        _job.update(running=False, finished=time.time())
        _lock.release()


def _apply(want):
    _room()
    (DATA / "regions").mkdir(parents=True, exist_ok=True)
    (DATA / "roads-data").mkdir(parents=True, exist_ok=True)
    have = installed()
    url = None
    for rid in want:
        f = DATA / "regions" / f"{rid}.pmtiles"
        if f.is_file() and rid in have:
            continue
        url = url or _latest()
        _say(f"Downloading the map of {REGIONS[rid]['name']}")
        top = extract(url, REGIONS[rid], f)
        have[rid] = {"map": f.stat().st_size, "zoom": top, "from": url.rsplit("/", 1)[-1][:8], "roads": 0}
        _keep(have, want)
    for rid in [k for k in have if k not in want]:
        (DATA / "regions" / f"{rid}.pmtiles").unlink(missing_ok=True)
        (DATA / "roads-data" / f"{rid}.osm.pbf").unlink(missing_ok=True)
        have.pop(rid)
    _say("Joining the maps")
    keep = [DATA / "regions" / f"{rid}.pmtiles" for rid in want]
    if keep:
        join([p for p in keep if p.stem != "world"] + [p for p in keep if p.stem == "world"], DATA / "map.pmtiles")
    else:
        (DATA / "map.pmtiles").unlink(missing_ok=True)
    _keep(have, want)
    roads = [rid for rid in want if REGIONS[rid]["pbf"]]
    (DATA / "search").mkdir(parents=True, exist_ok=True)
    for f in (DATA / "search").glob("*.db"):
        if f.stem not in roads:
            f.unlink(missing_ok=True)
    can_route, can_find = _has("valhalla"), _has("osmium")
    if not can_route and not can_find:
        return  # the map works; road routes and address search need their programs
    for rid in roads:
        p = DATA / "roads-data" / f"{rid}.osm.pbf"
        if not p.is_file():
            _say(f"Downloading the roads and addresses of {REGIONS[rid]['name']}")
            _download(REGIONS[rid]["pbf"], p)
            have[rid]["roads"] = p.stat().st_size
            _keep(have, want)
        if can_find and not (DATA / "search" / f"{rid}.db").is_file():
            _say(f"Making the address search for {REGIONS[rid]['name']}")
            _build_search(p, DATA / "search" / f"{rid}.db")
            have[rid]["search"] = True
            _keep(have, want)
    if not can_route:
        return
    try:
        before = json.loads((_roads_dir() / "built.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = None
    if sorted(roads) == before:
        return
    if roads:
        _say("Building road routes. This can take a while.")
        _build_roads([DATA / "roads-data" / f"{rid}.osm.pbf" for rid in roads])
        (_roads_dir() / "built.json").write_text(json.dumps(sorted(roads)), encoding="utf-8")
    else:
        with _roads["lock"]:
            _drop_actor()
            shutil.rmtree(_roads_dir(), ignore_errors=True)


def _has(name):
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def _build_search(pbf, out):
    """In a process of its own, so its memory is given back."""
    p = subprocess.run([sys.executable, "-m", "private.maps_search", str(pbf), str(out)], cwd=str(HERE.parent),
                       capture_output=True, text=True, timeout=4 * 3600)
    if p.returncode or not out.is_file():
        tail = " ".join((p.stderr or "").strip().splitlines()[-1:])[:200]
        raise files.Bad("Making the address search failed." + (f" ({tail})" if tail else ""))


def searching():
    """'' when address search works, otherwise why not."""
    if not installed():
        return "Address search needs a country. Add one in Map settings."
    if not _has("osmium"):
        return "Address search needs pyosmium, which is not installed. Run the installer again."
    if not list((DATA / "search").glob("*.db")):
        return "Address search is not made yet. Open Map settings and click Make address search."
    return ""


def find(q, near=None):
    from . import maps_search
    return maps_search.search(sorted((DATA / "search").glob("*.db")), q, near)


def _keep(have, want):
    order = {k: n for n, k in enumerate(want)}
    d = dict(sorted(have.items(), key=lambda kv: order.get(kv[0], 99)))
    tmp = DATA / "regions.json.part"
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(DATA / "regions.json")
