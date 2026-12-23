"""Looks at your home network for My Space's Incognito tab, as a small program of its own.

It can reach the home network but not the internet and not your files, so what it learns about your devices can only go
back to My Space. It asks devices what they are and which doors (ports) are open. It never signs in and never tries a password.

It looks only at the network My Space names, by the router's hardware address, so a laptop in a café scans nothing.
"""
import asyncio
import hmac
import http.client
import ipaddress
import os
import re
import socket
import struct
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
NET, SYS = Path("/proc/net"), Path("/sys/class/net")
OUI = Path("/usr/share/ieee-data/oui.txt")  # who made a network card, from Ubuntu's package ieee-data
HOME = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
PORTS = [21, 22, 23, 53, 80, 81, 139, 443, 445, 515, 548, 554, 631, 1400, 1433, 1883, 2049, 2323, 2375, 3000, 3306, 3389, 5000, 5432, 5555, 5900,
         6379, 6668, 7000, 7547, 8000, 8008, 8009, 8080, 8081, 8123, 8291, 8443, 8554, 8883, 9000, 9100, 9200, 11434, 27017, 32400, 49152, 62078]
MOST = 1024  # addresses looked at in one go


def key():
    """From systemd (LoadCredential), or from the environment when testing."""
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "lan-key").is_file():
        return (Path(d) / "lan-key").read_text().strip()
    return os.environ.get("LOCALAI_LAN_KEY", "")


@app.middleware("http")
async def guard(req: Request, call_next):
    k = key()
    if len(k) < 32 or not hmac.compare_digest(req.headers.get("x-lan-key", ""), k):
        return JSONResponse({"detail": "Not allowed"}, 403)
    if req.method != "POST" or not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"detail": "JSON only"}, 415)
    return await call_next(req)


# ---------- which network this is

def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _hex(h):  # /proc/net/route writes addresses backwards
    return ipaddress.ip_address(struct.pack("<I", int(h, 16)))


def network():
    """{card, ip, gateway, range}: the home network of this computer's main connection. A VPN on top is looked past."""
    rows = [r.split() for r in _read(NET / "route").splitlines()[1:]]
    rows = [r for r in rows if len(r) >= 8 and _read(SYS / r[0] / "type").strip() == "1" and not re.match(r"docker|veth|virbr|br-|tun|tap|wg", r[0])]
    for r in sorted((r for r in rows if r[1] == "00000000" and r[2] != "00000000"), key=lambda r: int(r[6])):
        gate = _hex(r[2])
        for o in rows:
            if o[0] == r[0] and o[2] == "00000000" and o[7] != "00000000":
                n = ipaddress.ip_network(f"{_hex(o[1])}/{_hex(o[7])}", strict=False)
                if gate in n and n.prefixlen < 31 and any(n.subnet_of(h) for h in HOME):
                    ip = _own(gate)
                    if n.num_addresses > MOST:  # a very large range: only the part around this computer
                        n = ipaddress.ip_network(f"{ip}/24", strict=False)
                    return {"card": r[0], "ip": ip, "gateway": str(gate), "range": n}
    raise HTTPException(409, "This computer is not on a home network now.")


def _own(gate):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((str(gate), 9))  # nothing is sent: it only picks the card
        return s.getsockname()[0]


def neighbours(card):
    """{ip: hardware address} of the devices that answered lately."""
    out = {}
    for r in (x.split() for x in _read(NET / "arp").splitlines()[1:]):
        if len(r) >= 6 and r[5] == card and int(r[2], 16) & 2 and r[3] != "00:00:00:00:00:00":
            out[r[0]] = r[3].lower()
    return out


def poke(ips):
    """A tiny packet to each address, so that the system asks who has it. Works without special rights."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for i, ip in enumerate(ips):
            try:
                s.sendto(b"\0", (ip, 9))
            except OSError:
                pass
            if i % 32 == 31:
                time.sleep(0.1)


def gateway_mac(n):
    for _ in range(3):
        mac = neighbours(n["card"]).get(n["gateway"], "")
        if mac:
            return mac
        poke([n["gateway"]])
        time.sleep(0.7)
    raise HTTPException(409, "The router did not answer. Try again.")


def wifi():
    """{name, security, twins} from Ubuntu's NetworkManager; empty on a cable or when it is not there."""
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "ACTIVE,SSID,SECURITY,BSSID", "device", "wifi", "list", "--rescan", "no"],
                             capture_output=True, text=True, timeout=10, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    rows = [[c.replace("\\:", ":").replace("\\\\", "\\") for c in re.split(r"(?<!\\):", x)] for x in out.splitlines()]
    rows = [r for r in rows if len(r) == 4]
    mine = next((r for r in rows if r[0] == "yes"), None)
    if not mine or not mine[1]:
        return {}
    return {"name": mine[1][:64], "security": mine[2].strip("- "), "bssid": mine[3].lower(),
            "twins": sorted({r[3].lower() for r in rows if r[1] == mine[1] and not r[2].strip("- ")} - {mine[3].lower()})}  # same name, no password


class Nothing(BaseModel):
    pass


@app.post("/where")
def where(_: Nothing):
    n = network()
    return {"ip": n["ip"], "gateway": n["gateway"], "mac": gateway_mac(n), "range": str(n["range"]), "wifi": wifi()}


# ---------- asking devices for their names: mDNS ("Bonjour"), SSDP (UPnP) and the router's name list

def question(names, kind=12):
    q = b"".join(b"".join(bytes([len(p)]) + p for p in n.encode().split(b".")) + b"\0" + struct.pack(">HH", kind, 1) for n in names)
    return struct.pack(">HHHHHH", 7, 0x0100, len(names), 0, 0, 0) + q


def _name(d, i, depth=0):
    """(name, next place) in a DNS packet; follows its shortcuts, but never in circles."""
    out = []
    while i < len(d):
        n = d[i]
        if n == 0:
            return ".".join(out), i + 1
        if n & 0xC0 == 0xC0:
            if depth > 8 or i + 1 >= len(d):
                break
            rest = _name(d, (n & 0x3F) << 8 | d[i + 1], depth + 1)[0]
            return ".".join([*out, rest] if rest else out), i + 2
        out.append(d[i + 1:i + 1 + n].decode("utf-8", "replace"))
        if len(out) > 40:
            break
        i += n + 1
    return ".".join(out), i + 1


def answers(d):
    """[(name, kind, value)] of a DNS answer. Broken packets give what could be read."""
    out = []
    try:
        _, _, qs, *more = struct.unpack(">HHHHHH", d[:12])
        i = 12
        for _ in range(min(qs, 50)):
            i = _name(d, i)[1] + 4
        for _ in range(min(sum(more), 200)):
            name, i = _name(d, i)
            kind, _, _, size = struct.unpack(">HHIH", d[i:i + 10])
            i += 10
            raw = d[i:i + size]
            if kind == 12:
                out.append((name, "PTR", _name(d, i)[0]))
            elif kind == 33:
                out.append((name, "SRV", _name(d, i + 6)[0]))
            elif kind == 16:
                pairs, k = {}, 0
                while k < len(raw):
                    a, _, b = raw[k + 1:k + 1 + raw[k]].decode("utf-8", "replace").partition("=")
                    pairs[a.lower()] = b
                    k += raw[k] + 1
                out.append((name, "TXT", pairs))
            i += size
    except (struct.error, IndexError):
        pass
    return out


def _ask(sends, seconds, own=""):
    """Sends packets and collects [(ip, bytes)] of what comes back."""
    got, end = [], time.monotonic() + seconds
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        if own:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
        for data, to in sends:
            try:
                s.sendto(data, to)
            except OSError:
                pass
        while (left := end - time.monotonic()) > 0 and len(got) < 3000:
            s.settimeout(left)
            try:
                data, at = s.recvfrom(9000)
                got.append((at[0], data))
            except TimeoutError:
                break
            except OSError:
                continue
    return got


SERVICES = ["_services._dns-sd._udp", "_googlecast._tcp", "_airplay._tcp", "_raop._tcp", "_hap._tcp", "_matter._tcp", "_hue._tcp", "_ipp._tcp", "_printer._tcp",
            "_http._tcp", "_shelly._tcp", "_esphomelib._tcp", "_sonos._tcp", "_spotify-connect._tcp", "_home-assistant._tcp", "_smb._tcp", "_workstation._tcp",
            "_device-info._tcp", "_companion-link._tcp", "_axis-video._tcp", "_miio._udp", "_androidtvremote2._tcp"]


def bonjour(ips, own):
    """{ip: {name, maker, model, services}}. Asked of everyone at once and of each device alone: a firewall lets only the second kind back in."""
    asks = [question([x + ".local" for x in SERVICES[i:i + 6]]) for i in range(0, len(SERVICES), 6)]
    out = {}
    for ip, data in _ask([(q, (to, 5353)) for q in asks for to in ("224.0.0.251", *ips)], 3.5, own):
        if ip not in ips:
            continue
        x = out.setdefault(ip, {"name": "", "maker": "", "model": "", "services": set()})
        for name, kind, v in answers(data):
            m = re.search(r"(_[a-z0-9-]+)\._(tcp|udp)", f"{v if kind == 'PTR' else name}".lower())
            if m and m[1] not in ("_services", "_dns-sd"):
                x["services"].add(m[1][1:])
            if kind == "SRV" and not x["name"]:
                x["name"] = v.removesuffix(".local")
            if kind == "TXT":
                x["name"] = v.get("fn") or x["name"]
                x["model"] = x["model"] or v.get("md") or v.get("usb_mdl") or v.get("ty") or v.get("model") or v.get("am") or ""
                x["maker"] = x["maker"] or v.get("usb_mfg") or v.get("manufacturer") or v.get("mf") or ""
    return out


def http_get(ip, port, path="/", body=None, headers=None, most=200_000):
    """(headers, text) from a device; ("", "") when it says nothing. Never follows it elsewhere."""
    c = http.client.HTTPConnection(ip, port, timeout=3)
    try:
        c.request("POST" if body else "GET", path, body, {"User-Agent": "LocalAI-home-check", **(headers or {})})
        r = c.getresponse()
        return {k.lower(): v for k, v in r.getheaders()}, r.read(most).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException, ValueError):
        return {}, ""
    finally:
        c.close()


def _tag(xml, tag):
    m = re.search(rf"<{tag}>\s*([^<]{{1,300}}?)\s*</{tag}>", xml)
    return unescape(m[1]).strip() if m else ""


def upnp(ips, own):
    """{ip: {name, maker, model, router}}. router: where the device takes requests to open ports, if it does."""
    def ask(what, to):
        return f"M-SEARCH * HTTP/1.1\r\nHOST: {to}:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: {what}\r\n\r\n".encode()
    sends = [(ask(w, to), (to, 1900)) for w in ("upnp:rootdevice", "urn:schemas-upnp-org:device:InternetGatewayDevice:1") for to in ("239.255.255.250", *ips)]
    pages = {}
    for ip, data in _ask(sends, 4, own):
        m = re.search(rb"(?im)^location:\s*(\S+)", data)
        try:
            u = urlsplit(m[1].decode()) if m else None
            if u and u.scheme == "http" and u.hostname == ip and ip in ips:  # only the device's own page
                pages.setdefault(ip, {})[u.geturl()] = (u.port or 80, u.path + ("?" + u.query if u.query else ""))
        except ValueError:
            pass

    def one(ip):
        x = {"name": "", "maker": "", "model": "", "router": None}
        for url, (port, path) in list(pages[ip].items())[:4]:
            xml = http_get(ip, port, path)[1]
            for k, tag in (("name", "friendlyName"), ("maker", "manufacturer"), ("model", "modelName")):
                x[k] = x[k] or _tag(xml, tag)
            number = _tag(xml, "modelNumber")
            if number and x["model"] and number.lower() not in x["model"].lower() and re.search(r"\d", number) and len(number) < 20:
                x["model"] += " " + number
            for s in re.findall(r"<service>(.*?)</service>", xml, re.S):
                kind, at = _tag(s, "serviceType"), _tag(s, "controlURL")
                if re.search(r":WAN(IP|PPP)Connection:", kind) and at and urlsplit(urljoin(url, at)).hostname == ip:
                    u = urlsplit(urljoin(url, at))
                    x["router"] = (u.port or 80, u.path, kind)
        return ip, x
    with ThreadPoolExecutor(8) as pool:
        return dict(pool.map(one, pages))


def forwards(ip, at):
    """The doors programs have opened in the router, as the router lists them. Only read, never changed."""
    port, path, kind = at
    out = []
    for i in range(60):
        body = (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                f'<s:Body><u:GetGenericPortMappingEntry xmlns:u="{kind}"><NewPortMappingIndex>{i}</NewPortMappingIndex></u:GetGenericPortMappingEntry></s:Body></s:Envelope>')
        xml = http_get(ip, port, path, body, {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{kind}#GetGenericPortMappingEntry"'})[1]
        outside = _tag(xml, "NewExternalPort")
        if not outside.isdigit():
            break
        inside = _tag(xml, "NewInternalPort")
        out.append({"outside": int(outside), "ip": _tag(xml, "NewInternalClient")[:40], "port": int(inside) if inside.isdigit() else 0,
                    "kind": _tag(xml, "NewProtocol")[:5], "name": _tag(xml, "NewPortMappingDescription")[:80]})
    return out


def router_names(gate, ips):
    """{ip: name} from the router's own list."""
    want = {".".join(reversed(ip.split("."))) + ".in-addr.arpa": ip for ip in ips}
    out = {}
    for ip, data in _ask([(question([n]), (gate, 53)) for n in want], 2):
        for name, kind, v in answers(data) if ip == gate else []:
            if kind == "PTR" and name.lower() in want:
                out[want[name.lower()]] = re.sub(r"\.(lan|local|home|localdomain|home\.arpa|fritz\.box)$", "", v)
    return out


# ---------- open doors

async def _open(ip, port, gate, own):
    async with gate, own:
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 1.5)
            w.close()
            return port
        except (OSError, asyncio.TimeoutError):
            return None


async def _doors(ips, ports):
    gate = asyncio.Semaphore(200)
    slow = {ip: asyncio.Semaphore(8) for ip in ips}  # small devices are asked gently
    got = await asyncio.gather(*(_open(ip, p, gate, slow[ip]) for ip in ips for p in ports))
    n = len(ports)
    return {ip: [p for p in got[i * n:(i + 1) * n] if p] for i, ip in enumerate(ips)}


def doors(ips, ports=PORTS):
    return asyncio.run(_doors(list(ips), ports)) if ips else {}


def makers(macs):
    """{mac: who made its network card}, from the public IEEE list. Made-up addresses, as phones use, have none."""
    want = {m.replace(":", "")[:6].upper() for m in macs if m and not int(m[:2], 16) & 2}
    found = {}
    try:
        with OUI.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"([0-9A-F]{2})-?([0-9A-F]{2})-?([0-9A-F]{2})\s+\((?:hex|base 16)\)\s+(.+)", line)
                if m and m[1] + m[2] + m[3] in want:
                    found[m[1] + m[2] + m[3]] = m[4].strip()[:80]
    except OSError:
        pass
    return {m: found[p] for m in macs if (p := m.replace(":", "")[:6].upper()) in found}


class Scan(BaseModel):
    mac: str = Field(pattern=r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")  # the router of the network you called home


@app.post("/scan")
def scan(b: Scan):
    n = network()
    if gateway_mac(n) != b.mac:
        raise HTTPException(409, "This computer is on another network now, so nothing was looked at.")
    own, gate = n["ip"], n["gateway"]
    every = [str(i) for i in n["range"].hosts() if str(i) != own]
    poke(every)
    time.sleep(1.5)
    poke([i for i in every if i not in neighbours(n["card"])])  # some devices sleep and need a second knock
    time.sleep(2)
    near = {i: m for i, m in neighbours(n["card"]).items() if i in set(every)}
    ips = sorted(near, key=lambda i: int(ipaddress.ip_address(i)))
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(bonjour, ips, own), pool.submit(upnp, ips, own), pool.submit(router_names, gate, ips), pool.submit(doors, [own, *ips])]
        said, plug, names, ports = (j.result() for j in jobs)
    # the system remembers devices that have left for a while: keep those that answered now
    still = neighbours(n["card"])
    ips = [i for i in ips if i in still or ports.get(i) or i in said or i in plug]

    def title(ip):
        for p in (80, 8080, 8123, 8081):
            if p in ports.get(ip, []):
                h, page = http_get(ip, p, most=60_000)
                m = re.search(r"<title[^>]*>\s*([^<]{1,120}?)\s*</title>", page, re.I)
                if m or h.get("server"):
                    return ip, {"title": unescape(m[1]) if m else "", "server": h.get("server", "")[:80]}
        return ip, {}
    with ThreadPoolExecutor(8) as pool:
        pages = dict(pool.map(title, ips))
    cards = {i: near[i] for i in ips} | {own: _read(SYS / n["card"] / "address").strip().lower()}
    made = makers([m for m in cards.values() if m])
    out = []
    for ip in [own, *ips]:
        a, u, mac = said.get(ip, {}), plug.get(ip, {}), cards[ip]
        out.append({"ip": ip, "mac": mac, "random": bool(mac) and bool(int(mac[:2], 16) & 2), "card": made.get(mac, ""),
                    "name": (u.get("name") or a.get("name") or names.get(ip) or "")[:100], "maker": (u.get("maker") or a.get("maker") or "")[:80],
                    "model": (u.get("model") or a.get("model") or "")[:80], "ports": ports.get(ip, []), "services": sorted(a.get("services", []))[:20],
                    **{k: v[:120] for k, v in pages.get(ip, {}).items()}, "self": ip == own, "router": ip == gate})
    open_, on = [], False
    for ip, u in plug.items():
        if u["router"]:
            on = True
            open_ += forwards(ip, u["router"])
    return {"time": time.time(), "range": str(n["range"]), "gateway": gate, "mac": b.mac, "wifi": wifi(), "devices": out, "upnp": on, "forwards": open_[:100]}
