"""News pictures. The computer fetches and keeps them, so your browser never contacts the news sites."""
import hashlib
import os
import re
import tempfile
import time
from urllib.parse import urljoin

import lxml.html

from . import config
from .netguard import FetchError, fetch
from .text import clean_url

NAME = re.compile(r"[0-9a-f]{32}\.(jpg|png|webp|gif)")
LINE = re.compile(r"(?m)^!\[\]\(/api/thumb/[0-9a-f]{32}\.[a-z]+\)\n\n?")
TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}
DAYS, MOST = 7, 200


def folder():
    return config.STATE / "thumbs"


def kind(b):
    """Look at the file itself; what the website says about it is not trusted."""
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def from_page(raw, url):
    """The picture a page offers for sharing."""
    try:
        doc = lxml.html.fromstring(raw)
    except (ValueError, lxml.etree.LxmlError):
        return ""
    for want in ("og:image:secure_url", "og:image", "twitter:image"):
        for m in doc.iter("meta"):
            if (m.get("property") or m.get("name") or "").lower() == want and m.get("content"):
                return clean_url(urljoin(url, m.get("content").strip()))
    return ""


def from_feed(e):
    """The biggest picture in a feed entry."""
    found = []
    for x in [*(e.get("media_content") or []), *(e.get("media_thumbnail") or [])]:
        if x.get("url") and (x.get("medium") or x.get("type") or "image").startswith("image"):
            w = str(x.get("width") or "")
            found.append((int(w) if w.isdigit() else 0, x["url"]))
    for x in e.get("links") or []:
        if x.get("rel") == "enclosure" and str(x.get("type", "")).startswith("image") and x.get("href"):
            found.append((0, x["href"]))
    return clean_url(max(found, key=lambda f: f[0])[1]) if found else ""


def keep(*urls):
    """Save the first picture that works. Returns its file name, or nothing."""
    for u in dict.fromkeys(u for u in urls if u):
        name = hashlib.sha256(u.encode()).hexdigest()[:32]
        for ext in TYPES:
            f = folder() / f"{name}.{ext}"
            if f.exists():
                os.utime(f)
                return f.name
        try:
            raw = fetch(u, max_bytes=3_000_000, kinds=("image/", "octet-stream"), seconds=12)[0]
        except FetchError:
            continue
        ext = kind(raw)
        if not ext or len(raw) < 1500:  # very small pictures are only counters
            continue
        try:
            folder().mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=folder())
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.replace(tmp, folder() / f"{name}.{ext}")
        except OSError:
            return ""
        return f"{name}.{ext}"
    return ""


def tidy():
    """Remove old pictures."""
    try:
        files = sorted(((f.stat().st_mtime, f) for f in folder().iterdir()), key=lambda x: x[0], reverse=True)
        for i, (when, f) in enumerate(files):
            if i >= MOST or time.time() - when > DAYS * 86400:
                f.unlink(missing_ok=True)
    except OSError:
        pass
