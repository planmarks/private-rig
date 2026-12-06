"""Downloads public web pages safely. It refuses addresses on the home network."""
import ipaddress
import socket
import time
import zlib
from urllib.parse import quote, urljoin, urlsplit

import httpcore

AGENT = "Mozilla/5.0 (compatible; LocalAI-reader/1.0)"
NAT64 = ipaddress.ip_network("64:ff9b::/96")


class FetchError(Exception):
    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


def public_ip(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if a.version == 6:
        if a.ipv4_mapped:
            return public_ip(str(a.ipv4_mapped))
        if a.sixtofour or a.teredo or a in NAT64:
            return False
    return a.is_global and not a.is_multicast


class _Backend(httpcore.SyncBackend):
    """Looks up the address once, checks it, and connects to that same address."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            ips = [i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        except (OSError, UnicodeError):
            raise FetchError(f"Cannot find {host}")
        if not ips or not all(public_ip(i) for i in ips):
            raise FetchError(f"Blocked a private address: {host}")
        ips.sort(key=lambda i: ":" in i)  # prefer IPv4
        return super().connect_tcp(ips[0], port, timeout, local_address, socket_options)


_pool = httpcore.ConnectionPool(
    network_backend=_Backend(), max_connections=8, max_keepalive_connections=2, keepalive_expiry=10)


def _clean(u):
    host = u.hostname.encode("idna").decode() if not u.hostname.isascii() else u.hostname
    if ":" in host:
        host = f"[{host}]"
    net = f"{host}:{u.port}" if u.port else host
    keep = "/%:@!$&'()*+,;=-._~"
    return u._replace(netloc=net, path=quote(u.path, safe=keep),
                      query=quote(u.query, safe=keep + "?"), fragment="").geturl()


def fetch(url, headers=None, max_bytes=3_000_000, kinds=("text/", "xml", "json"), redirects=4, seconds=25,
          body=None):
    """Return (bytes, final address). With a body, it sends that (POST)."""
    sent = body
    end = time.monotonic() + seconds
    for _ in range(redirects + 1):
        try:
            u = urlsplit(url)
            ok = u.scheme in ("http", "https") and u.hostname and not u.username and not u.password \
                and u.port in (None, 80, 443)
            clean = _clean(u) if ok else ""
        except (ValueError, UnicodeError):
            ok = False
        if not ok:
            raise FetchError("Only normal web addresses are allowed")
        h = {"User-Agent": AGENT, "Accept-Encoding": "gzip, identity", **(headers or {})}
        t = {"connect": 8, "read": 12, "write": 8, "pool": 15}
        try:
            with _pool.stream("POST" if sent is not None else "GET", clean, headers=h, content=sent,
                              extensions={"timeout": t}) as r:
                rh = {k.decode().lower(): v.decode("latin1") for k, v in r.headers}
                if sent is not None and 300 <= r.status < 400:
                    raise FetchError("Redirect refused")
                if r.status in (301, 302, 303, 307, 308) and "location" in rh:
                    nxt = urljoin(url, rh["location"])
                    if headers and urlsplit(nxt).netloc != u.netloc:
                        raise FetchError("Redirect refused")  # never pass a key to another site
                    if u.scheme == "https" and urlsplit(nxt).scheme == "http":
                        raise FetchError("Unsafe redirect refused")
                    url = nxt
                    continue
                if r.status != 200:
                    raise FetchError(f"{u.hostname} answered {r.status}", r.status)
                ct = rh.get("content-type", "").lower()
                if not any(k in ct for k in kinds):
                    raise FetchError(f"Not a readable page ({ct[:40]})")
                enc = rh.get("content-encoding", "").lower()
                if enc not in ("", "identity", "gzip"):
                    raise FetchError("Unknown page compression")
                un = zlib.decompressobj(31) if enc == "gzip" else None
                body = b""
                for chunk in r.iter_stream():
                    body += un.decompress(chunk, max_bytes + 1 - len(body)) if un else chunk
                    if len(body) > max_bytes:
                        raise FetchError("Page is too big")
                    if time.monotonic() > end:
                        raise FetchError("Page is too slow")
                return body, url
        except FetchError:
            raise
        except Exception as e:
            raise FetchError(f"Could not open {u.hostname} ({type(e).__name__})")
    raise FetchError("Too many redirects")


def download(url, path, progress, room=lambda: True, tries=6):
    """Download a big file to disk over HTTPS. Continues a part that is already there."""
    last = "unknown error"
    for attempt in range(tries):
        if attempt:
            time.sleep(min(30, 3 * attempt))
        try:
            if _download_once(url, path, progress, room):
                return
            last = "the connection closed early"
        except (httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProtocolError) as e:
            last = type(e).__name__
    raise FetchError(f"The download stopped ({last}). Start it again to continue.")


def _download_once(url, path, progress, room):
    for _ in range(6):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.port not in (None, 443):
            raise FetchError("Unsafe download address")
        have = path.stat().st_size if path.exists() else 0
        h = {"User-Agent": AGENT, "Accept-Encoding": "identity"}
        if have:
            h["Range"] = f"bytes={have}-"
        t = {"connect": 15, "read": 60, "write": 15, "pool": 30}
        with _pool.stream("GET", _clean(u), headers=h, extensions={"timeout": t}) as r:
            rh = {k.decode().lower(): v.decode("latin1") for k, v in r.headers}
            if r.status in (301, 302, 303, 307, 308) and "location" in rh:
                url = _moved(url, rh["location"])
                continue
            if r.status == 416 and rh.get("content-range", "") == f"bytes */{have}":
                return True  # already complete
            if r.status not in (200, 206):
                raise FetchError(f"{u.hostname} answered {r.status}")
            if r.status == 206 and not rh.get("content-range", "").startswith(f"bytes {have}-"):
                raise FetchError("The server sent the wrong part of the file")
            if r.status == 200:
                have = 0
            total = have + int(rh.get("content-length") or 0)
            if total <= have:
                raise FetchError("The server gave no file size")
            told = 0.0
            with open(path, "ab" if have else "wb") as f:
                for chunk in r.iter_stream():
                    f.write(chunk)
                    have += len(chunk)
                    if have > total:
                        raise FetchError("The file is bigger than expected")
                    if time.monotonic() - told > 1:
                        told = time.monotonic()
                        progress(have, total)
                        if not room():
                            raise FetchError("The disk is almost full")
            return have == total
    raise FetchError("Too many redirects")


def _moved(url, location):
    """Where a redirect goes. A big file host may send an https address on to http on the same site (Geofabrik does):
    stay on https there; anything else that leaves https is refused by the caller."""
    nxt = urljoin(url, location)
    a, b = urlsplit(url), urlsplit(nxt)
    if a.scheme == "https" and b.scheme == "http" and b.hostname == a.hostname and b.port in (None, 80) and not b.username:
        nxt = "https://" + b.hostname + nxt.split(b.netloc, 1)[1]
    return nxt


def part(url, start, length, seconds=120):
    """One piece of a big public file: (bytes, size of the whole file). Over HTTPS only."""
    end = time.monotonic() + seconds
    for _ in range(4):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
            raise FetchError("Unsafe download address")
        h = {"User-Agent": AGENT, "Accept-Encoding": "identity", "Range": f"bytes={start}-{start + length - 1}"}
        t = {"connect": 15, "read": 60, "write": 15, "pool": 30}
        try:
            with _pool.stream("GET", _clean(u), headers=h, extensions={"timeout": t}) as r:
                rh = {k.decode().lower(): v.decode("latin1") for k, v in r.headers}
                if r.status in (301, 302, 303, 307, 308) and "location" in rh:
                    url = _moved(url, rh["location"])
                    continue
                if r.status == 416:
                    raise FetchError("That part is past the end of the file", 416)
                if r.status != 206:
                    raise FetchError(f"{u.hostname} answered {r.status}", r.status)
                got = rh.get("content-range", "")
                if not got.startswith(f"bytes {start}-") or "/" not in got or not got.rsplit("/", 1)[1].isdigit():
                    raise FetchError("The server sent the wrong part of the file")
                body = bytearray()
                for chunk in r.iter_stream():
                    body += chunk
                    if len(body) > length:
                        raise FetchError("The server sent too much")
                    if time.monotonic() > end:
                        raise FetchError("The download is too slow")
                return bytes(body), int(got.rsplit("/", 1)[1])
        except FetchError:
            raise
        except Exception as e:
            raise FetchError(f"Could not download from {u.hostname} ({type(e).__name__})")
    raise FetchError("Too many redirects")
