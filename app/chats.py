"""Saved chats. My Space answers are not here: this program only keeps a key that My Space understands."""
import json
import re
import secrets
import threading
import time

from . import config, jobs, llm, voice

ID = re.compile(r"[0-9a-f]{16}")
MAX = 600  # messages in one chat
SCHEMA = {"type": "object", "required": ["title"], "properties": {"title": {"type": "string"}}}
WAIT, LONGEST = 3, 900  # seconds before a chat gets its title, and at most while an answer is read aloud
_lock = threading.RLock()
_running: dict = {}


class Gone(Exception):
    pass


def _dir():
    return config.STATE / "chats"


def _path(i):
    if not ID.fullmatch(i):
        raise Gone
    return _dir() / f"{i}.json"


def _read(i):
    try:
        return json.loads(_path(i).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Gone


def _write(d):
    config.atomic_write(_dir() / f"{d['id']}.json", json.dumps(d, ensure_ascii=False))


def listed():
    out = []
    for p in _dir().glob("*.json") if _dir().is_dir() else []:
        try:
            d = _read(p.stem)
            out.append({k: d[k] for k in ("id", "title", "time")})
        except (Gone, KeyError, TypeError):
            continue
    return sorted(out, key=lambda x: -x["time"])


def create(turns):
    first = next((t["text"] for t in turns if t["role"] == "user" and t["text"].strip()), "Chat")
    d = {"id": secrets.token_hex(8), "title": " ".join(first.split())[:60], "titled": False, "time": time.time(), "turns": turns}
    with _lock:
        _write(d)
    return d["id"]


def get(i):
    job = jobs.get(_running.get(i, ""))
    busy = job and job.status in ("waiting", "running")  # looked at before the file, so an answer is never shown twice
    with _lock:
        d = _read(i)
    d["job"] = job.id if busy and d["turns"] and d["turns"][-1]["role"] == "user" else None
    return d


def add(i, turns):
    with _lock:
        d = _read(i)
        if len(d["turns"]) + len(turns) > MAX:
            raise ValueError("This chat is full. Start a new one.")
        d["turns"] += turns
        d["time"] = time.time()
        _write(d)
    if not d["titled"] and turns[-1]["role"] == "ai":
        threading.Thread(target=_title_later, args=(i,), daemon=True).start()


def _title_later(i):
    """The title needs the AI model, which would slow the voice down or push it out of memory. So the answer is read first."""
    until = time.monotonic() + LONGEST
    time.sleep(WAIT)  # the page asks for the voice a moment after the answer
    while voice.busy() and time.monotonic() < until:
        time.sleep(1)
    try:
        jobs.start("title", lambda j: make_title(i, j))
    except jobs.queue.Full:
        pass


def running(i, job):
    for k, v in list(_running.items()):
        j = jobs.get(v)
        if not j or j.status not in ("waiting", "running"):
            _running.pop(k, None)
    _running[i] = job


def answered(i, turn):
    try:
        add(i, [turn])
    except (Gone, ValueError):  # deleted meanwhile
        pass


def make_title(i, job):
    """From the user's own messages only, so text from web pages cannot choose the title."""
    try:
        d = _read(i)
    except Gone:
        return {}
    if d["titled"]:
        return {}
    said = "\n".join("- " + t["text"][:400] for t in d["turns"] if t["role"] == "user" and t["text"])[:1500]
    r = llm.ask("routing", "Give this chat a short title of 2 to 6 words that says what it is about. Use the language of the messages. "
                "Do not answer the messages.", said, SCHEMA, 40, job.cancelled) or {}
    title = " ".join(llm.plain(r.get("title", "")).split()).strip("\"'“”.# ")[:60]
    with _lock:
        try:
            d = _read(i)
        except Gone:
            return {}
        d["titled"] = True
        d["title"] = title or d["title"]
        _write(d)
    return {}


def delete(i):
    job = jobs.get(_running.pop(i, ""))
    if job:
        job.cancel()
    with _lock:
        keys = [t["key"] for t in _read(i)["turns"] if t.get("key")]
        if keys:
            _save_forget(forget() + keys)
        _path(i).unlink()


# My Space deletes its answers the next time it is open in the chat page
def forget():
    try:
        d = json.loads((config.STATE / "forget.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _save_forget(keys):
    config.atomic_write(config.STATE / "forget.json", json.dumps(keys))


def forgotten(keys):
    with _lock:
        _save_forget([k for k in forget() if k not in keys])
