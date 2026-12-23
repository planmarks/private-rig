"""Incognito for the home: what is on the home network, and known flaws of smart home devices. Shared by the whole family.

The network is looked at by app/lan.py, which has no internet. The flaw lists are read by app/check.py, which gets only a
device's maker and model. This program compares the answers and keeps them in the hidden file .incognito-home.json.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx

from . import business as biz
from . import files
from . import incognito as inc

LAN = os.environ.get("LOCALAI_LAN", "http://127.0.0.1:8085")
WEEK = 7 * 86400
KINDS = ["Router", "Camera", "Doorbell or lock", "Light or plug", "Speaker", "TV or player", "Heating or air", "Vacuum or appliance", "Sensor or hub", "Printer",
         "Storage (NAS)", "Phone or tablet", "Computer", "Other"]
FIELDS = {"name": 80, "maker": 80, "model": 80, "kind": 30, "firmware": 60, "mac": 17, "bt_name": 80, "bt_id": 80, "note": 300}
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
_run = {"running": False, "what": "", "step": "", "error": "", "time": 0.0}
_lock = threading.Lock()


def _file():
    return files.ROOT / "me" / ".incognito-home.json"


def load():
    d = biz._load(_file(), {})
    for k, v in (("homes", {}), ("scan", None), ("known", {}), ("devices", []), ("flaws", {}), ("outside", None), ("wifi", []), ("wigle", {}), ("wigle_key", ""), ("auto", False), ("news", [])):
        d.setdefault(k, v)
    return d


def _save(d):
    _file().parent.mkdir(parents=True, exist_ok=True)
    biz._write(_file(), json.dumps(d, ensure_ascii=False))


def _key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "lan-key").is_file():
        return (Path(d) / "lan-key").read_text().strip()
    return os.environ.get("LOCALAI_LAN_KEY", "")


def lan(path, body, seconds=30):
    try:
        r = httpx.post(LAN + path, json=body, headers={"x-lan-key": _key()}, timeout=seconds, trust_env=False)
    except httpx.HTTPError:
        raise files.Bad("The home network check is not running. Run the installer again, or restart the computer.")
    if r.status_code != 200:
        try:
            raise files.Bad(str(r.json().get("detail", "The network check failed."))[:300])
        except ValueError:
            raise files.Bad("The network check failed.")
    return r.json()


# ---------- your devices

def save_device(v):
    x = {k: " ".join(str(v.get(k) or "").split())[:n] for k, n in FIELDS.items()}
    x["mac"] = x["mac"].lower().replace("-", ":")
    if x["mac"] and not MAC.fullmatch(x["mac"]):
        raise files.Bad("A hardware (MAC) address looks like 12:34:56:78:9a:bc.")
    if x["kind"] not in KINDS:
        x["kind"] = "Other"
    if not (x["name"] or x["maker"] or x["model"]):
        raise files.Bad("Write a name, or the maker and model.")
    x["name"] = x["name"] or f"{x['maker']} {x['model']}".strip()
    with files._lock:
        d = load()
        old = next((o for o in d["devices"] if o["id"] == v.get("id")), None)
        if v.get("id") and not old:
            raise files.Bad("That device is not in the list any more.")
        if not old and len(d["devices"]) >= 200:
            raise files.Bad("There is room for 200 devices.")
        if old and (old["maker"], old["model"]) != (x["maker"], x["model"]):
            d["flaws"].pop(old["id"], None)  # another device now: its flaws are not known
        x["id"] = old["id"] if old else secrets.token_hex(5)
        d["devices"] = [x if o is old else o for o in d["devices"]] if old else [*d["devices"], x]
        if x["mac"]:
            d["known"][x["mac"]] = x["name"]
        _save(d)
    return x


def remove_device(i):
    with files._lock:
        d = load()
        d["devices"] = [o for o in d["devices"] if o["id"] != i]
        d["flaws"].pop(i, None)
        _save(d)


def know(mac, name, yes=True):
    """A device on the network is yours, or not any more."""
    if not MAC.fullmatch(mac):
        raise files.Bad("That device is not in the list any more.")
    with files._lock:
        d = load()
        d["known"].pop(mac, None)
        if yes:
            d["known"][mac] = " ".join(name.split())[:80]
        _save(d)


# ---------- the checks, one at a time and out of the way

def where():
    """The network this computer is on, and if you said it is your home."""
    w = lan("/where", {})
    return {**w, "home": w["mac"] in load()["homes"]}


def _news(d, key, title, text):
    if not any(n["key"] == key for n in d["news"]):
        d["news"] = [*d["news"], {"key": key, "at": time.time(), "title": title, "text": text}][-30:]


def _scan(mac, auto):
    _step("Looking for devices and open doors. This takes about a minute.")
    got = lan("/scan", {"mac": mac}, 300)
    with files._lock:
        d = load()
        before = {x["mac"] for x in (d["scan"] or {}).get("devices", [])}
        seen = d.setdefault("seen", {})
        for x in got["devices"]:
            x["since"] = seen.setdefault(x["mac"], time.time())
            if auto and before and x["mac"] and x["mac"] not in d["known"] and x["mac"] not in before and x["since"] > time.time() - 600:
                _news(d, "home:new:" + x["mac"], "A new device is on your home network", _label(x))
        d["scan"] = got
        _save(d)


def _flaws(ids, auto):
    todo = [x for x in load()["devices"] if x["model"] and (not ids or x["id"] in ids)]
    if not todo:
        raise files.Bad("Add a device with its maker and model first.")
    for i, x in enumerate(todo):
        _step(f"Looking up {x['name']} ({i + 1} of {len(todo)})")
        got = inc.call("/flaws", {"maker": x["maker"], "model": x["model"]}, 400)
        with files._lock:
            d = load()
            if not any(o["id"] == x["id"] and (o["maker"], o["model"]) == (x["maker"], x["model"]) for o in d["devices"]):
                continue  # changed or removed meanwhile
            old = d["flaws"].get(x["id"])
            had = {f["id"]: f["attacked"] for f in old["items"]} if old else {}
            fresh = [f["id"] for f in got["items"] if f["id"] not in had]
            d["flaws"][x["id"]] = {"time": time.time(), **got, "new": fresh if old else []}
            hot = [f["id"] for f in got["items"] if f["attacked"] and not had.get(f["id"])]
            if auto and old and (hot or fresh):
                _news(d, f"home:flaw:{x['id']}:{(hot or fresh)[0]}", f"{x['name']}: " + ("a flaw is used in attacks" if hot else "a new flaw was published"),
                      "See what to do in Incognito.")
            _save(d)


def _outside():
    _step("Asking how your home looks from the internet")
    got = inc.call("/outside", {}, 90)
    with files._lock:
        d = load()
        d["outside"] = {"time": time.time(), **got}
        _save(d)


def save_wifi(bssids, key=None):
    """The hardware addresses of your Wi-Fi and the WiGLE key. key: None keeps the saved one, "" removes it."""
    out = []
    for x in bssids:
        m = x.strip().lower().replace("-", ":")
        if m and not MAC.fullmatch(m):
            raise files.Bad("A BSSID looks like 12:34:56:78:9a:bc.")
        if m and m not in out:
            out.append(m)
    if key:
        key = key.strip().removeprefix("Basic ").strip()
        if ":" in key:  # the name and the token, not yet put together
            key = base64.b64encode(key.encode()).decode()
        if not re.fullmatch(r"[A-Za-z0-9+/]{8,290}={0,2}", key):
            raise files.Bad("That does not look like WiGLE's “Encoded for use”.")
    with files._lock:
        d = load()
        d["wifi"] = out[:10]
        d["wigle"] = {k: v for k, v in d["wigle"].items() if k in out}
        if key is not None:
            d["wigle_key"] = key
        _save(d)


def _wigle():
    d = load()
    if not d["wifi"] or not d["wigle_key"]:
        raise files.Bad("Write your Wi-Fi's BSSID and your WiGLE key first.")
    for i, m in enumerate(d["wifi"]):
        _step(f"Asking WiGLE about your Wi-Fi ({i + 1} of {len(d['wifi'])})")
        got = inc.call("/wigle", {"bssid": m, "key": d["wigle_key"]}, 60)
        with files._lock:
            now = load()
            if m in now["wifi"]:
                now["wigle"][m] = {"time": time.time(), **got}
                _save(now)


def _step(t):
    with _lock:
        _run["step"] = t


def _go(jobs):
    problems = []
    for fn, *args in jobs:
        try:
            fn(*args)
        except (files.Bad, inc.Off) as e:
            problems.append(str(e))
        except Exception as e:  # the page must always learn that it ended
            print("household:", type(e).__name__)
            problems.append("Something went wrong. Try again.")
    with _lock:
        _run.update(running=False, step="", error=" ".join(dict.fromkeys(problems)), time=time.time())


def start(what, ids=(), mac="", mine=False, auto=False):
    """what: "scan", "flaws", "outside", "wigle" or "week" (both of the first two)."""
    jobs = []
    if what in ("scan", "week"):
        w = where()
        if mac and w["mac"] != mac:
            raise files.Bad("This computer is on another network now. Look again.")
        if not w["home"]:
            if not mine:
                raise files.Bad("Say first that this is your home network.")
            with files._lock:
                d = load()
                d["homes"][w["mac"]] = {"name": (w.get("wifi") or {}).get("name", ""), "time": time.time()}
                _save(d)
        jobs.append((_scan, w["mac"], auto))
    if what in ("flaws", "week") and (what == "flaws" or any(x["model"] for x in load()["devices"])):
        jobs.append((_flaws, list(ids), auto))
    if what == "outside":
        jobs.append((_outside,))
    if what == "wigle":
        jobs.append((_wigle,))
    with _lock:
        if _run["running"]:
            raise files.Bad("A check is already running.")
        _run.update(running=True, what=what, step="Starting", error="")
    threading.Thread(target=_go, args=(jobs,), daemon=True).start()


def progress():
    with _lock:
        return dict(_run)


def set_auto(on):
    with files._lock:
        d = load()
        d["auto"] = bool(on)
        _save(d)


def weekly():
    """With the weekly check on: the network when at home, and the flaws from anywhere."""
    d = load()
    if not d["auto"] or progress()["running"]:
        return
    old = time.time() - WEEK
    if (d["scan"] or {}).get("time", 0) < old:
        try:
            if where()["home"]:
                start("scan", auto=True)
                return  # the flaws next hour
        except files.Bad:
            pass  # not at home, or offline
    ids = [x["id"] for x in d["devices"] if x["model"] and d["flaws"].get(x["id"], {}).get("time", 0) < old]
    if ids:
        start("flaws", ids, auto=True)


def forever():
    while True:
        time.sleep(3600)
        try:
            weekly()
        except Exception as e:
            print("household weekly:", type(e).__name__)


def notices(now):
    """New findings of the weekly check, for the bell."""
    return [{"key": n["key"], "at": datetime.fromtimestamp(n["at"]), "title": "🏠 " + n["title"], "text": n["text"], "kind": "home check", "tab": "incognito", "ref": ""}
            for n in load()["news"] if now.timestamp() - n["at"] < 5 * 86400]


# ---------- what it means, and what to do

DOORS = {  # port: (level, name, why, what to do); level 0 is only shown, not a task
    21: (2, "file transfer (FTP)", "It sends passwords in the open.", "Turn off FTP in the device's settings."),
    22: (0, "remote control (SSH)", "", ""),
    23: (1, "old remote control (Telnet)", "It is not encrypted, and networks of hacked devices look for it.", "Turn off Telnet in the device's settings. If you cannot, replace the device."),
    53: (0, "name lookups (DNS)", "", ""), 80: (0, "web page", "", ""), 443: (0, "web page, encrypted", "", ""),
    139: (0, "shared folders", "", ""), 445: (0, "shared folders", "", ""), 548: (0, "shared folders", "", ""), 2049: (2, "shared folders (NFS)", "It often lets anyone at home in without a password.", "Limit it to the computers that need it."),
    554: (0, "camera picture (RTSP)", "", ""), 8554: (0, "camera picture (RTSP)", "", ""),
    1433: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
    1883: (2, "smart home messages (MQTT), not encrypted", "Anyone on the network may be able to read or send commands.", "Give MQTT a user name and password, or use its encrypted port 8883."),
    2323: (1, "old remote control (Telnet)", "It is not encrypted, and networks of hacked devices look for it.", "Turn off Telnet in the device's settings. If you cannot, replace the device."),
    2375: (1, "Docker, without a password", "Anyone on the network can take over the whole computer.", "Close this port in Docker's settings."),
    3306: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
    3389: (2, "Windows remote desktop", "It is a common way in when a password is weak.", "Turn it off if you do not use it, or keep Windows updated and the password long."),
    5432: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
    5555: (1, "Android debugging (ADB)", "Anyone on the network can install programs on it.", "On the device, open Developer options and turn off ADB or network debugging."),
    5900: (2, "remote screen (VNC)", "It often has a weak password or none.", "Turn it off if you do not use it, or set a long password."),
    6379: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
    8291: (0, "router settings (Winbox)", "", ""), 9100: (0, "printing", "", ""), 631: (0, "printing", "", ""), 515: (0, "printing", "", ""),
    8883: (0, "smart home messages, encrypted", "", ""), 8123: (0, "Home Assistant", "", ""), 8009: (0, "casting", "", ""), 8008: (0, "casting", "", ""),
    7000: (0, "AirPlay", "", ""), 1400: (0, "Sonos", "", ""), 6668: (0, "Tuya smart device", "", ""), 62078: (0, "iPhone or iPad", "", ""), 32400: (0, "Plex", "", ""),
    9200: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
    11434: (2, "Ollama (AI models)", "Anyone on the network can use, download or delete your models.", "Let Ollama listen only on 127.0.0.1."),
    27017: (2, "database", "A database is rarely meant for the whole network.", "Let it listen only on its own computer."),
}


def _label(x):
    made = re.sub(r"[,.]?\s+(co|inc|ltd|llc|corp|corporation|gmbh|limited|technologies|technology|systems|electronics|international)\b.*", "", x.get("maker") or x.get("card") or "", flags=re.I)
    what = " ".join(dict.fromkeys(f"{made} {x.get('model') or ''}".split()))
    return x.get("name") or what or ("Phone or computer that hides its address" if x.get("random") else "Unknown device")


def rows(d):
    """The devices on the network, with your names, a guess of what each is, and what stands out."""
    mine = {x["mac"]: x for x in d["devices"] if x["mac"]}
    out = []
    for x in (d["scan"] or {}).get("devices", []):
        own, ports, said = mine.get(x["mac"]), set(x["ports"]), set(x.get("services", []))
        kind = own["kind"] if own else "Computer" if x["self"] else "Router" if x["router"] else "Camera" if {554, 8554} & ports or "axis-video" in said else \
            "Printer" if {9100, 515} & ports or {"ipp", "printer"} & said else "Speaker" if 1400 in ports or "sonos" in said else \
            "TV or player" if {"googlecast", "airplay", "androidtvremote2"} & said or 8009 in ports else \
            "Light or plug" if {"shelly", "esphomelib"} & said or 6668 in ports else "Phone or tablet" if 62078 in ports else "Sensor or hub" if {"hue", "hap", "matter", "home-assistant"} & said else ""
        out.append({**x, "label": (own or {}).get("name") or d["known"].get(x["mac"]) or ("This computer" if x["self"] else _label(x)), "kind": kind,
                    "known": x["self"] or x["mac"] in d["known"], "device": own["id"] if own else "",
                    "doors": [{"port": p, "name": DOORS.get(p, (0, "open door"))[1], "level": DOORS.get(p, (0,))[0]} for p in x["ports"]]})
    return sorted(out, key=lambda x: (not x["router"], x["known"], tuple(int(n) for n in x["ip"].split("."))))


def tasks(d=None):
    """What to do, in the form of the report's tasks: {key, level, title, why, steps, url}."""
    d = d or load()
    out, s = [], d["scan"]

    def task(key, level, title, why, steps, url=""):
        out.append({"key": "home/" + key, "level": level, "title": title, "why": why, "steps": steps, "url": url})
    if s:
        w, near = s.get("wifi") or {}, rows(d)
        names = {x["ip"]: x["label"] for x in near}
        safe = (w.get("security") or "").upper()
        better = ["Open the router's settings and choose WPA3, or WPA2/WPA3 when older devices need it.", "Set a long password."]
        if w.get("name") and not safe:
            task("wifi/open", 1, f"Wi-Fi {w['name']}: turn on a password", "Your Wi-Fi is open: anyone near can join and listen.", better)
        elif w.get("name") and not re.search(r"WPA[23]|OWE|802\.1X", safe):
            task("wifi/old", 1, f"Wi-Fi {w['name']}: use newer protection", f"It uses {w['security']}, which can be broken.", better)
        elif "WPA1" in safe:
            task("wifi/mixed", 2, f"Wi-Fi {w['name']}: turn off the old WPA1", "It still allows WPA1 next to the newer kind.", better)
        if w.get("twins"):
            task("wifi/twin/" + w["twins"][0], 1, f"Another Wi-Fi called {w['name']} has no password", "Someone may be imitating your Wi-Fi, or one of your own access points is open.",
                 ["Check your own access points and repeaters.", "If none is open, do not join the open one, and delete it from your phones."])
        if s.get("upnp"):
            task("upnp", 2, "Router: turn off UPnP", "Any program at home can open a door from the internet without asking.",
                 ["Turn off UPnP in the router's settings.", "If a game or a call stops working, open only the port it needs."])
        for f in s.get("forwards", []):
            bad = DOORS.get(f["port"], (0,))[0] or f["port"] in (22, 80, 139, 445, 554, 8000, 8080, 8123, 8554)
            task(f"forward/{f['kind']}{f['outside']}/{f['ip']}:{f['port']}", 1 if bad else 2, f"Router: port {f['outside']} is open to the internet",
                 f"It leads to {names.get(f['ip'], f['ip'])}, port {f['port']}" + (f" ({f['name']})" if f["name"] else "") + ".",
                 ["Close it in the router if you do not know what it is for.", "To reach home from outside, use the router's VPN instead."])
        for x in near:
            for p in x["doors"]:
                level, name, why, fix = DOORS.get(p["port"], (0, "", "", ""))
                if level and not (x["self"] and p["port"] == 53):
                    task(f"door/{x['mac'] or x['ip']}/{p['port']}", level, f"{x['label']}: {name} is open", f"{why} Address {x['ip']}, port {p['port']}.", [fix])
            if x["router"] and 80 in x["ports"] and not {443, 8443} & set(x["ports"]):
                task("router/http", 3, "Router: its settings page is not encrypted", "Someone on your network could read the router's password when you sign in.",
                     ["Turn on HTTPS for the settings page if the router has it.", "Sign in only from your own devices, and keep visitors on the guest Wi-Fi."], f"http://{x['ip']}")
        strange = [x for x in near if not x["known"] and not x["router"]]
        if strange:
            mark = hashlib.sha256(" ".join(sorted(x["mac"] for x in strange)).encode()).hexdigest()[:10]
            task("unknown/" + mark, 2, f"Look through {len(strange)} {'device' if len(strange) == 1 else 'devices'} you have not confirmed",
                 ", ".join(x["label"] for x in strange[:8]) + (f" and {len(strange) - 8} more" if len(strange) > 8 else "") + ".",
                 ["Press “I know it” next to the ones that are yours.", "If one stays strange, change the Wi-Fi password. Only your own devices get the new one."])
    o = d["outside"]
    if o and o.get("flaws"):
        task("outside/flaws/" + o["flaws"][0], 1, "Your home has known flaws that can be seen from the internet", "Shodan lists " + ", ".join(o["flaws"][:6]) + " for your address.",
             ["Update the router and anything that is open to the internet, or close the ports."], f"https://www.shodan.io/host/{o['ip']}")
    if o and o.get("ports"):
        task("outside/ports/" + "-".join(map(str, sorted(o["ports"])[:12])), 2, f"Open to the internet: port {', '.join(map(str, o['ports'][:12]))}",
             "This is what Shodan saw at your internet address. If your provider shares one address between homes, it may not be yours.",
             ["Compare with the port list in your router, and close what you do not need."], f"https://www.shodan.io/host/{o['ip']}")
    for m, x in d["wigle"].items():
        if x["found"]:
            when = "/".join(reversed(x["last"].split("-")))
            task("wigle/" + m, 3, f"Wi-Fi {x['name'] or m}: it is on WiGLE's public map", f"Last recorded on {when}" + (f" near {x['place']}" if x["place"] else "") + ". Anyone who knows its hardware address can look up where it is.",
                 [f"Ask WiGLE to delete it: email WiGLE-admin@WiGLE.net and give the BSSID {m.upper()}.",
                  "To keep it off Google's map as well, end the Wi-Fi's name with _nomap. All your devices must then join it again."], "https://wigle.net/faq")
    for x in d["devices"]:
        items = d["flaws"].get(x["id"], {}).get("items", [])
        if not items:
            continue
        hot, top = [f for f in items if f["attacked"]], max((f["score"] or 0 for f in items), default=0)
        first = (hot or sorted(items, key=lambda f: -(f["score"] or 0)))[0]
        fixed = list(dict.fromkeys(t for f in [*hot, *items] for t in f["fixed"]))[:3]
        task(f"flaw/{x['id']}/{len(hot)}/{max(items, key=lambda f: f['published'])['id']}", 1 if hot else 2 if top >= 7 else 3,
             f"{x['name']}: update it" + (", a flaw is used in attacks" if hot else ""),
             f"{len(items)} known {'flaw' if len(items) == 1 else 'flaws'}, the worst is {top:g} of 10." + (f" Your version: {x['firmware']}." if x["firmware"] else ""),
             ["Look for a firmware update in the device's app or settings" + (f" ({'; '.join(fixed)})" if fixed else "") + ".",
              "If the maker gives no more updates, replace it or keep it off the internet.", "Put smart devices on the guest Wi-Fi, away from your computers."], first["url"])
    return out


def state():
    d = load()
    return {"scan": {**d["scan"], "devices": rows(d)} if d["scan"] else None, "devices": d["devices"], "flaws": d["flaws"], "outside": d["outside"], "auto": d["auto"],
            "kinds": KINDS, "wifi": d["wifi"], "wigle": d["wigle"], "wigle_key": bool(d["wigle_key"]), "wifi_now": ((d["scan"] or {}).get("wifi") or {}).get("bssid", ""), "homes": len(d["homes"]), "progress": progress(), "tasks": len(tasks(d))}
