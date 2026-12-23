"""Incognito for the home: the network check (app/lan.py), known flaws (app/check.py) and what My Space makes of them."""
import io
import json
import struct
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_incognito import KEY, clean, me  # noqa: F401
from test_private import c  # noqa: F401

from app import check, lan
from private import files, household, notify
from private import incognito as inc

ROUTER, CAM, PHONE = "50:c7:bf:00:00:01", "10:27:f5:00:00:02", "aa:bb:cc:00:00:03"


# ---------- the network program

@pytest.fixture()
def proc(tmp_path, monkeypatch):
    (tmp_path / "net").mkdir()
    for card, kind in (("wlan0", "1"), ("docker0", "1"), ("tun0", "65534")):
        (tmp_path / "sys" / card).mkdir(parents=True)
        (tmp_path / "sys" / card / "type").write_text(kind + "\n")
        (tmp_path / "sys" / card / "address").write_text("12:34:56:78:9a:bc\n")
    head = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
    (tmp_path / "net/route").write_text(head + "tun0 00000000 0100080A 0003 0 0 1 00000000 0 0 0\nwlan0 00000000 0132A8C0 0003 0 0 600 00000000 0 0 0\n"
                                        "docker0 000011AC 00000000 0001 0 0 0 0000FFFF 0 0 0\nwlan0 0032A8C0 00000000 0001 0 0 600 00FFFFFF 0 0 0\n")
    (tmp_path / "net/arp").write_text("IP address HW type Flags HW address Mask Device\n"
                                      f"192.168.50.1 0x1 0x2 {ROUTER} * wlan0\n192.168.50.7 0x1 0x2 {CAM.upper()} * wlan0\n192.168.50.9 0x1 0x0 00:00:00:00:00:00 * wlan0\n172.17.0.2 0x1 0x2 {PHONE} * docker0\n")
    monkeypatch.setattr(lan, "NET", tmp_path / "net")
    monkeypatch.setattr(lan, "SYS", tmp_path / "sys")
    monkeypatch.setattr(lan, "_own", lambda g: "192.168.50.20")
    monkeypatch.setattr(lan, "poke", lambda ips: None)
    return tmp_path


def test_finds_the_home_network(proc):
    n = lan.network()
    assert (n["card"], n["gateway"], str(n["range"])) == ("wlan0", "192.168.50.1", "192.168.50.0/24")  # past the VPN and Docker
    assert lan.neighbours("wlan0") == {"192.168.50.1": ROUTER, "192.168.50.7": CAM}
    route = proc / "net/route"
    route.write_text(route.read_text().replace("0132A8C0", "010010AC").replace("0032A8C0 00000000 0001 0 0 600 00FFFFFF", "000010AC 00000000 0001 0 0 600 0000F0FF"))
    assert str(lan.network()["range"]) == "192.168.50.0/24"  # a /12 is cut to the part around this computer
    route.write_text(route.read_text().replace("010010AC", "01020308").replace("000010AC", "00020308"))
    with pytest.raises(HTTPException):  # a public network is never looked at
        lan.network()


def test_wifi(monkeypatch):
    out = "no:Home:WPA2:AA\\:BB\\:CC\\:DD\\:EE\\:01\nyes:Home:WPA2 WPA3:AA\\:BB\\:CC\\:DD\\:EE\\:02\nno:Home::AA\\:BB\\:CC\\:DD\\:EE\\:03\nno:Ca\\:fe::AA\\:BB\\:CC\\:DD\\:EE\\:04\n"
    monkeypatch.setattr(lan.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": out}))
    assert lan.wifi() == {"name": "Home", "security": "WPA2 WPA3", "bssid": "aa:bb:cc:dd:ee:02", "twins": ["aa:bb:cc:dd:ee:03"]}

    def gone(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(lan.subprocess, "run", gone)
    assert lan.wifi() == {}


def test_reads_dns_answers():
    q = lan.question(["_hue._tcp.local"])
    at = 12  # the question's name, pointed at by the answers
    txt = b"\x0bmd=BSB002 X" + b"\x07fn=Lamp"
    ptr = struct.pack(">HHHIH", 0xC000 | at, 12, 1, 9, 7) + b"\x04Lamp" + struct.pack(">H", 0xC000 | at)
    rec = struct.pack(">HHHIH", 0xC000 | at, 16, 1, 9, len(txt) + 0) + txt
    d = struct.pack(">HHHHHH", 7, 0x8400, 1, 2, 0, 0) + q[12:] + ptr + rec
    assert lan.answers(d) == [("_hue._tcp.local", "PTR", "Lamp._hue._tcp.local"), ("_hue._tcp.local", "TXT", {"md": "BSB002 X", "fn": "Lamp"})]
    loop = struct.pack(">HHHHHH", 7, 0x8400, 0, 1, 0, 0) + b"\xc0\x0c" + b"\0" * 10  # a name that points at itself
    for bad in (loop, d[:40], b"", b"\xff" * 60):
        assert isinstance(lan.answers(bad), list)


class Router(BaseHTTPRequestHandler):
    def _say(self, text):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self):
        self._say("<root><device><friendlyName>Archer</friendlyName><manufacturer>TP-Link</manufacturer><modelName>Archer C7</modelName><modelNumber>5.0</modelNumber>"
                  "<service><serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType><controlURL>/ctl</controlURL></service></device></root>")

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        assert "GetGenericPortMappingEntry" in self.headers["SOAPAction"]  # only reads
        self._say("<NewExternalPort>8443</NewExternalPort><NewInternalPort>443</NewInternalPort><NewInternalClient>192.168.50.7</NewInternalClient><NewProtocol>TCP</NewProtocol>"
                  "<NewPortMappingDescription>cam &amp; co</NewPortMappingDescription>" if "<NewPortMappingIndex>0<" in body else "<e/>")

    def log_message(self, *a):
        pass


def test_asks_devices(monkeypatch):
    s = HTTPServer(("127.0.0.1", 0), Router)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        port = s.server_port
        said = lambda url: f"HTTP/1.1 200 OK\r\nLOCATION: {url}\r\n\r\n".encode()  # noqa: E731
        monkeypatch.setattr(lan, "_ask", lambda *a: [("127.0.0.1", said(f"http://127.0.0.1:{port}/d.xml")), ("127.0.0.1", said("http://10.9.9.9/x")), ("10.1.1.1", said("http://10.1.1.1/"))])
        got = lan.upnp(["127.0.0.1"], "")  # an address elsewhere, or from a device not on the list, is never opened
        assert got == {"127.0.0.1": {"name": "Archer", "maker": "TP-Link", "model": "Archer C7 5.0", "router": (port, "/ctl", "urn:schemas-upnp-org:service:WANIPConnection:1")}}
        assert lan.forwards("127.0.0.1", got["127.0.0.1"]["router"]) == [{"outside": 8443, "ip": "192.168.50.7", "port": 443, "kind": "TCP", "name": "cam & co"}]
        assert lan.doors(["127.0.0.1"], [port, 1]) == {"127.0.0.1": [port]}
    finally:
        s.shutdown()
        s.server_close()


def test_scan_needs_the_key_and_the_home(proc, monkeypatch):
    t = TestClient(lan.app)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_LAN_KEY", KEY)
    head = {"x-lan-key": KEY}
    assert t.post("/where", json={}).status_code == 403 and t.get("/where", headers=head).status_code == 415
    monkeypatch.setattr(lan.time, "sleep", lambda s: None)
    monkeypatch.setattr(lan, "wifi", lambda: {})
    assert t.post("/where", json={}, headers=head).json() == {"ip": "192.168.50.20", "gateway": "192.168.50.1", "mac": ROUTER, "range": "192.168.50.0/24", "wifi": {}}
    looked = []
    monkeypatch.setattr(lan, "doors", lambda ips, ports=None: looked.append(ips) or {"192.168.50.1": [80], "192.168.50.7": [23, 554]})
    monkeypatch.setattr(lan, "bonjour", lambda ips, own: {})
    monkeypatch.setattr(lan, "upnp", lambda ips, own: {"192.168.50.1": {"name": "", "maker": "TP-Link", "model": "C7", "router": (1, "/c", "x")}})
    monkeypatch.setattr(lan, "forwards", lambda ip, at: [])
    monkeypatch.setattr(lan, "router_names", lambda g, ips: {"192.168.50.7": "cam"})
    monkeypatch.setattr(lan, "http_get", lambda *a, **k: ({"server": "x"}, "<title>Login</title>"))
    oui = proc / "oui.txt"
    oui.write_text("10-27-F5   (hex)\t\tTP-Link Systems Inc.\n50C7BF     (base 16)\t\tTP-LINK TECHNOLOGIES CO.,LTD.\n")
    monkeypatch.setattr(lan, "OUI", oui)
    assert t.post("/scan", json={"mac": PHONE}, headers=head).status_code == 409 and not looked  # another network: nothing is touched
    r = t.post("/scan", json={"mac": ROUTER}, headers=head).json()
    assert [(x["ip"], x["name"], x["card"], x["ports"]) for x in r["devices"]] == [
        ("192.168.50.20", "", "", []), ("192.168.50.1", "", "TP-LINK TECHNOLOGIES CO.,LTD.", [80]), ("192.168.50.7", "cam", "TP-Link Systems Inc.", [23, 554])]
    assert r["upnp"] and r["devices"][1]["title"] == "Login" and r["devices"][1]["router"] and r["devices"][0]["self"]


# ---------- known flaws

def cve(i, text, score=9.8, attacked="", fixed="1.2.3", cpe="tp-link:tapo_c200_firmware"):
    return {"cve": {"id": i, "published": f"{i[4:8]}-01-02T00:00:00", "descriptions": [{"lang": "es", "value": "no"}, {"lang": "en", "value": text}],
                    "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": score}}]}, **({"cisaExploitAdd": attacked} if attacked else {}),
                    "configurations": [{"nodes": [{"cpeMatch": [{"criteria": f"cpe:2.3:o:{cpe}:*", "versionEndExcluding": fixed}]}]}]}}


def test_flaws(monkeypatch):
    t = TestClient(check.app)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check, "NVD_GAP", 0)
    monkeypatch.setitem(check._kev, "time", 0)
    asked = []
    kev = {"vulnerabilities": [{"cveID": "CVE-1", "vendorProject": "TP-Link", "product": "Archer AX21", "dateAdded": "2023-05-01"}, {"cveID": "CVE-2", "vendorProject": "D-Link", "product": "x", "dateAdded": "2024-01-01"}]}

    def fetch(url, **k):
        asked.append(url)
        if "cisa" in url:
            return json.dumps(kev).encode(), url
        if "tp-link%20tapo%20c200" in url:
            rows = [cve("CVE-2021-1", "Tapo C200 camera has a hole", 7.5), cve("CVE-2024-2", "TP-Link Tapo C200 before 1.2.3", attacked="2024-05-05"), cve("CVE-2022-3", "Tapo C2001 is another", 5)]
        else:
            rows = [cve("CVE-2020-9", "wr841n overflow", cpe="tp-link:tl-wr841n_firmware")] if "Search=wr841n" in url else []
        return json.dumps({"totalResults": len(rows), "vulnerabilities": rows}).encode(), url
    monkeypatch.setattr(check, "fetch", fetch)
    r = t.post("/flaws", json={"maker": "TP-Link", "model": "TP-Link Tapo C200"}, headers={"x-check-key": KEY}).json()
    assert [(i["id"], i["attacked"], i["fixed"]) for i in r["items"]] == [("CVE-2024-2", "2024-05-05", ["fixed in 1.2.3"]), ("CVE-2021-1", "", ["fixed in 1.2.3"])]  # C2001 is not C200
    assert [m["id"] for m in r["maker"]] == ["CVE-1"] and not r["broad"] and r["attack_list"]
    r = t.post("/flaws", json={"maker": "Tee Pee", "model": "WR841N"}, headers={"x-check-key": KEY}).json()
    assert r["broad"] and r["total"] == 1
    r = t.post("/flaws", json={"maker": "Nobody", "model": "Lamp"}, headers={"x-check-key": KEY}).json()
    assert r["items"] == [] and not r["broad"]
    assert sum("cisa" in u for u in asked) == 1 and not any("tapo" in u.lower() for u in asked if "cisa" in u)  # the whole list, once


def test_outside(monkeypatch):
    t = TestClient(check.app)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    say = {"ipify": (200, {"ip": "198.51.100.7"}), "shodan": (404, None)}
    monkeypatch.setattr(check, "_json", lambda url, headers=None: next(v for k, v in say.items() if k in url))
    ask = lambda: t.post("/outside", json={}, headers={"x-check-key": KEY})  # noqa: E731
    assert ask().json() == {"ip": "198.51.100.7", "known": False, "ports": [], "flaws": [], "names": []}
    say["shodan"] = (200, {"ports": [80], "vulns": ["CVE-9"], "hostnames": ["x.ee"]})
    assert ask().json()["flaws"] == ["CVE-9"]
    say["ipify"] = (200, {"ip": "evil/../x"})
    assert ask().status_code == 502


# ---------- My Space

SCAN = {"time": 0, "range": "192.168.50.0/24", "gateway": "192.168.50.1", "mac": ROUTER, "wifi": {"name": "Home", "security": "WPA1 WPA2", "bssid": "", "twins": []}, "upnp": True,
        "forwards": [{"outside": 8443, "ip": "192.168.50.7", "port": 554, "kind": "TCP", "name": "cam"}],
        "devices": [{"ip": ip, "mac": m, "random": m == PHONE, "card": card, "name": "", "maker": "", "model": "", "ports": p, "services": [], "self": ip.endswith(".20"), "router": ip.endswith(".1")}
                    for ip, m, card, p in (("192.168.50.20", "12:34:56:78:9a:bc", "", [8080]), ("192.168.50.1", ROUTER, "TP-Link Systems Inc.", [80]), ("192.168.50.7", CAM, "TP-Link Systems Inc.", [23, 554]), ("192.168.50.9", PHONE, "", []))]}
FLAW = {"id": "CVE-2024-2", "text": "t", "score": 9.8, "published": "2024-01-02", "attacked": "2024-05-05", "fixed": ["fixed in 1.2.3"], "url": "https://nvd.nist.gov/vuln/detail/CVE-2024-2"}
OLD = {**FLAW, "id": "CVE-2021-1", "published": "2021-01-02", "attacked": "", "score": 5}


@pytest.fixture()
def home(c, clean, monkeypatch):  # noqa: F811
    household._file().unlink(missing_ok=True)
    say = {"mac": ROUTER, "scan": SCAN, "items": [OLD], "calls": []}

    def lan_(path, body, seconds=30):
        say["calls"].append((path, body))
        return {"ip": "192.168.50.20", "gateway": "192.168.50.1", "mac": say["mac"], "range": "x", "wifi": {"name": "Home"}} if path == "/where" else json.loads(json.dumps({**say["scan"], "time": time.time()}))

    def call(path, body, seconds=180):
        say["calls"].append((path, body))
        return {"items": say["items"], "total": 1, "more": False, "broad": False, "maker": [], "attack_list": True} if path == "/flaws" else {"ip": "198.51.100.7", "known": True, "ports": [8443], "flaws": ["CVE-9"], "names": []}
    monkeypatch.setattr(household, "lan", lan_)
    monkeypatch.setattr(inc, "call", call)
    yield c, say
    household._file().unlink(missing_ok=True)


def run(c, **k):  # noqa: F811
    r = c.post("/api/incognito/home/run", json=k)
    settle()
    return r


def settle():
    for _ in range(200):
        if not household.progress()["running"]:
            return
        time.sleep(0.02)
    raise AssertionError("did not end")


def test_only_the_home_is_looked_at(home):
    c, say = home  # noqa: F811
    assert run(c, what="scan", mac=ROUTER).status_code == 400  # not called home yet
    assert run(c, what="scan", mac=CAM, mine=True).status_code == 400  # the network changed since the question
    assert not [x for x in say["calls"] if x[0] == "/scan"]
    assert run(c, what="scan", mac=ROUTER, mine=True).status_code == 200
    r = c.get("/api/incognito/home").json()
    assert [(x["label"], x["kind"], x["known"]) for x in r["scan"]["devices"]] == [
        ("TP-Link", "Router", False), ("TP-Link", "Camera", False), ("Phone or computer that hides its address", "", False), ("This computer", "Computer", True)]
    assert c.get("/api/incognito/home/where").json()["home"]
    say["mac"] = PHONE  # now in a café
    assert not c.get("/api/incognito/home/where").json()["home"] and run(c, what="scan").status_code == 400


def test_tasks_and_report(home):
    c, say = home  # noqa: F811
    me(c)
    run(c, what="scan", mac=ROUTER, mine=True)
    run(c, what="outside")
    tasks = {a["key"]: a for a in c.get("/api/incognito").json()["report"]["tasks"]}
    unknown = next(k for k in tasks if k.startswith("home/unknown/"))
    assert {k: a["level"] for k, a in tasks.items() if k != unknown} == {"home/wifi/mixed": 2, "home/upnp": 2, "home/forward/TCP8443/192.168.50.7:554": 1, f"home/door/{CAM}/23": 1,
                                                                        "home/router/http": 3, "home/outside/flaws/CVE-9": 1, "home/outside/ports/8443": 2}
    assert "2 devices" in tasks[unknown]["title"]
    for m, name in ((CAM, "Hall camera"), (PHONE, "My phone")):
        assert c.post("/api/incognito/home/known", json={"mac": m, "name": name}).status_code == 200
    r = c.get("/api/incognito").json()["report"]["tasks"]
    assert not any(a["key"].startswith("home/unknown/") for a in r) and any(a["title"].startswith("Hall camera: old remote control") for a in r)
    assert c.post("/api/incognito/done", json={"key": "home/upnp"}).status_code == 200
    assert next(a for a in c.get("/api/incognito").json()["report"]["tasks"] if a["key"] == "home/upnp")["done"]
    pytest.importorskip("pypdf")
    from pypdf import PdfReader
    c.post("/api/incognito/home/device", json={"maker": "TP-Link", "model": "Tapo C200"})
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(c.post("/api/incognito/report", json={}).content)).pages)
    assert "Home network and devices" in text and "Hall camera" in text and "TP-Link Tapo C200: not checked for flaws" in text
    # a family member's report is about that person only
    kim = c.post("/api/incognito/family", json={"name": "Mari Maasikas", "agreed": True}).json()["id"]
    assert not c.get(f"/api/incognito?person={kim}").json()["report"]["tasks"]
    c.post("/api/incognito/family/remove", json={"id": kim})


def test_devices_and_flaws(home):
    c, say = home  # noqa: F811
    add = lambda **k: c.post("/api/incognito/home/device", json=k)  # noqa: E731
    assert add(note="x").status_code == 400 and add(name="x", mac="12").status_code == 400 and run(c, what="flaws").status_code == 200
    assert "Add a device" in household.progress()["error"]
    x = add(maker="TP-Link", model="Tapo C200", kind="Camera", bt_name="Tapo", bt_id="77:88", mac="10-27-F5-00-00-02", note="private note").json()
    assert (x["name"], x["mac"]) == ("TP-Link Tapo C200", CAM)
    run(c, what="flaws")
    assert say["calls"][-1] == ("/flaws", {"maker": "TP-Link", "model": "Tapo C200"})  # nothing else goes online
    t = household.tasks()
    assert [(a["level"], a["key"]) for a in t] == [(3, f"home/flaw/{x['id']}/0/CVE-2021-1")]
    say["items"] = [FLAW, OLD]
    run(c, what="flaws")
    assert household.load()["flaws"][x["id"]]["new"] == ["CVE-2024-2"]
    t = household.tasks()
    assert t[0]["level"] == 1 and "used in attacks" in t[0]["title"] and "fixed in 1.2.3" in t[0]["steps"][0]
    assert add(id=x["id"], name="Cam", maker="TP-Link", model="Tapo C210").json()["id"] == x["id"]
    assert household.load()["flaws"] == {}  # another model: checked anew
    c.post("/api/incognito/home/device/remove", json={"id": x["id"]})
    assert household.load()["devices"] == [] and add(id=x["id"], name="Cam").status_code == 400


def test_wigle(home, monkeypatch):
    c, say = home  # noqa: F811
    assert run(c, what="wigle").status_code == 200 and "BSSID" in household.progress()["error"]
    save = lambda **k: c.post("/api/incognito/home/wifi", json=k)  # noqa: E731
    assert save(bssids=["12"]).status_code == 400 and save(bssids=[ROUTER], key="a b").status_code == 400
    assert save(bssids=[ROUTER.upper(), CAM], key="AIDkim:secret").status_code == 200
    r = c.get("/api/incognito/home")
    assert r.json()["wigle_key"] is True and "QUlE" not in r.text  # the key never comes back to the page
    got = {"found": True, "name": "Home", "first": "2019-05-01", "last": "2026-08-17", "lat": 59.1, "lon": 25.2, "place": "Pine 1, Rannaküla, EE"}
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=0: say["calls"].append((path, body)) or (got if body["bssid"] == ROUTER else {"found": False}))
    run(c, what="wigle")
    assert say["calls"][-2] == ("/wigle", {"bssid": ROUTER, "key": "QUlEa2ltOnNlY3JldA=="})
    t = [a for a in household.tasks() if a["key"].startswith("home/wigle/")]
    assert len(t) == 1 and "17/08/2026" in t[0]["why"] and ROUTER.upper() in t[0]["steps"][0]
    assert save(bssids=[CAM]).status_code == 200 and list(household.load()["wigle"]) == [CAM] and household.load()["wigle_key"]


def test_wigle_answers(monkeypatch):
    t = TestClient(check.app)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    say, asked = {}, []
    monkeypatch.setattr(check, "_json", lambda url, headers=None: asked.append((url, headers)) or say["r"])
    ask = lambda: t.post("/wigle", json={"bssid": ROUTER, "key": "QUlEa2lt"}, headers={"x-check-key": KEY})  # noqa: E731
    say["r"] = (200, {"success": True, "results": [{"netid": CAM.upper(), "ssid": "x"}, {"netid": ROUTER.upper(), "ssid": "Home", "firsttime": "2019-05-01T10:00:00.000Z", "lasttime": "2026-08-17T01:00:00.000Z", "trilat": 1.0, "road": "Pine", "housenumber": "1", "city": "Rannaküla", "country": "EE"}]})
    r = ask().json()
    assert (r["name"], r["first"], r["last"], r["place"]) == ("Home", "2019-05-01", "2026-08-17", "Pine 1, Rannaküla, EE")
    assert asked[0][0].startswith("https://api.wigle.net/api/v2/network/search?netid=") and asked[0][1] == {"Authorization": "Basic QUlEa2lt"}
    for s, d, code in ((404, None, 200), (200, {"success": True, "results": []}, 200), (401, None, 409), (429, None, 409), (0, None, 502)):
        say["r"] = (s, d)
        assert ask().status_code == code


def test_weekly(home):
    c, say = home  # noqa: F811
    c.post("/api/incognito/home/device", json={"maker": "TP-Link", "model": "Tapo C200", "name": "Cam"})
    run(c, what="scan", mac=ROUTER, mine=True)
    run(c, what="flaws")
    say["calls"].clear()
    household.weekly()
    assert not say["calls"]  # off until chosen
    c.post("/api/incognito/home/auto", json={"auto": True})
    household.weekly()
    assert not say["calls"]  # checked just now

    def age():
        with files._lock:
            d = household.load()
            d["scan"]["time"] = 1
            for f in d["flaws"].values():
                f["time"] = 1
            household._save(d)
    age()
    say["scan"] = {**SCAN, "devices": [*SCAN["devices"], {**SCAN["devices"][3], "ip": "192.168.50.30", "mac": "de:ad:be:00:00:01"}]}
    say["items"] = [FLAW, OLD]
    household.weekly()
    settle()
    household.weekly()
    settle()
    assert [n["title"] for n in household.load()["news"]] == ["A new device is on your home network", "Cam: a flaw is used in attacks"]
    assert [n["title"] for n in household.notices(datetime.now())] == ["🏠 A new device is on your home network", "🏠 Cam: a flaw is used in attacks"]
    assert any(x["title"].startswith("🏠 Cam") for x in notify.refresh())
    age()
    say["mac"] = PHONE  # away from home: the network is left alone, the flaws are still looked up
    say["calls"].clear()
    household.weekly()
    settle()
    assert [p for p, _ in say["calls"]] == ["/where", "/flaws"]
