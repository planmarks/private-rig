"""What the desktop notifier (app/notifier.py) may show for Chat: only that something is finished, never its text.

The notifier runs in your desktop session, asks every few seconds with its own key, and works with the browser closed."""
import hmac
import os
import secrets
import threading
import time
from pathlib import Path

from . import config

KINDS = {"answers": "Answers", "news": "News digests", "geonews": "Geonews maps", "downloads": "Downloads"}
SEEN = 4  # seconds: the page asked about the job this recently while you were looking at it
_lock = threading.Lock()
_items, _no, _boot, _asked = [], 0, secrets.token_hex(8), 0.0


def key(name="notify-key"):
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / name).is_file():
        return (Path(d) / name).read_text().strip()
    return os.environ.get("LOCALAI_NOTIFY_KEY", "")


def allowed(got):
    k = key()
    return len(k) >= 32 and hmac.compare_digest(str(got).encode(), k.encode())


def running():
    """True while the notifier is asking; the pages then leave the pop-ups to it."""
    return time.time() - _asked < 45


def finished(j):
    """A job ended. Keeps a line for the notifier, unless you were looking at the page."""
    global _no
    if j.status not in ("done", "failed") or time.time() - getattr(j, "seen", 0) < SEEN:
        return
    tool = j.result.get("tool") if isinstance(j.result, dict) else ""
    if tool == "space":  # My Space's own answer: Chat only passed it on
        return
    ok = j.status == "done"
    what, title = {
        "ask": ("news", "Your news digest is ready" if ok else "") if tool == "news"
        else ("answers", "Your answer is ready" if ok else "An answer could not be finished"),
        "geonews": ("geonews", "The Geonews map is ready" if ok else "The Geonews map could not be made"),
        "download": ("downloads", "A model download is finished" if ok else "A model download failed"),
        "library": ("downloads", "A library download is finished" if ok else "A library download failed"),
    }.get(j.kind, ("", ""))
    if not what or not config.load()["desktop"][what]:
        return
    with _lock:
        _no += 1
        _items.append({"no": _no, "title": title, "at": time.time()})
        del _items[:-20]


def since(boot, after):
    """What is new for the notifier. Its first question (no boot) only learns where to start."""
    global _asked
    _asked = time.time()
    with _lock:
        if not boot:
            items = []
        else:  # after a restart of this program the numbers start again
            items = [x for x in _items if boot != _boot or x["no"] > after]
        return {"boot": _boot, "last": _no, "items": items}
