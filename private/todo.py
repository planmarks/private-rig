"""To-do lists. They sit in a hidden file in About me; a readable note, To-do lists.md, is made from them for you and for
Ask. Items with a due day also show in the Calendar."""
import json
import re
import secrets
import time

from . import business as biz
from . import files

FILE, NOTE = ".todo.json", "To-do lists.md"
LISTS, ITEMS = 50, 500  # most lists, most items in one list


def _folder():
    return biz._dir(files.ROOT / "me")


def lists():
    d = biz._load(_folder() / FILE, [])
    return [x for x in d if isinstance(x, dict) and x.get("id") and isinstance(x.get("items"), list)]


def _list(rows, i):
    x = next((x for x in rows if x["id"] == i), None)
    if not x:
        raise files.Bad("That list is gone. Reload the page.")
    return x


def _name(v):
    n = biz.line(v, 80)
    if not n:
        raise files.Bad("Give the list a name.")
    return n


def _item(d, old=None):
    from .events import day
    old = old or {}
    get = lambda k: d.get(k, old.get(k, ""))  # noqa: E731
    text = biz.line(get("text"), 300)
    if not text:
        raise files.Bad("Write what is to be done.")
    return {"id": old.get("id") or secrets.token_hex(6), "text": text, "done": bool(get("done")),
            "due": day(get("due"), "Due") if get("due") else "", "note": str(get("note") or "").replace("\r", "").strip()[:1000],
            "time": old.get("time") or time.time()}


def by_name(rows, name):
    n = biz.line(name, 80).lower()
    n2 = re.sub(r"\s*(to-?do\s*)?list$", "", n)
    return next((x for x in rows if x["name"].lower() in (n, n2) or re.sub(r"\s*list$", "", x["name"].lower()) == n2), None)


# ---------- saving

def save_list(d):
    with files._lock:
        rows = lists()
        name = _name(d.get("name"))
        if any(x["name"].lower() == name.lower() and x["id"] != d.get("id") for x in rows):
            raise files.Bad("You already have a list with that name.")
        if d.get("id"):
            x = _list(rows, d["id"])
            x["name"] = name
            if "home" in d:
                x["home"] = bool(d["home"])
        else:
            if len(rows) >= LISTS:
                raise files.Bad(f"You can keep up to {LISTS} lists.")
            x = {"id": secrets.token_hex(6), "name": name, "items": [], "home": bool(d.get("home"))}
            rows.append(x)
        _store(rows)
    return x


def pin(name, on):
    """Shows a list on Chat's home screen, or stops. Returns the list."""
    with files._lock:
        rows = lists()
        x = by_name(rows, name)
        if not x:
            raise files.Bad(f"You have no list called {name}.")
        x["home"] = bool(on)
        _store(rows)
    return x


def remove_list(i):
    with files._lock:
        _store([x for x in lists() if x["id"] != i])


def save_item(list_id, d):
    with files._lock:
        rows = lists()
        x = _list(rows, list_id)
        at = next((n for n, it in enumerate(x["items"]) if d.get("id") and it["id"] == d["id"]), None)
        if d.get("id") and at is None:
            raise files.Bad("That item is gone. Reload the page.")
        it = _item(d, x["items"][at] if at is not None else None)
        if at is None:
            if len(x["items"]) >= ITEMS:
                raise files.Bad(f"A list can have up to {ITEMS} items.")
            x["items"].append(it)
        else:
            x["items"][at] = it
        _store(rows)
    return it


def remove_item(list_id, i):
    with files._lock:
        rows = lists()
        x = _list(rows, list_id)
        x["items"] = [it for it in x["items"] if it["id"] != i]
        _store(rows)


def clear_done(list_id):
    with files._lock:
        rows = lists()
        x = _list(rows, list_id)
        x["items"] = [it for it in x["items"] if not it["done"]]
        _store(rows)


def change(name, add=(), done=(), remove=(), due=""):
    """What Ask asked for, all at once: makes the list if needed. done and remove are item ids. Returns the list."""
    with files._lock:
        rows = lists()
        x = by_name(rows, name)
        if not x:
            if len(rows) >= LISTS:
                raise files.Bad(f"You can keep up to {LISTS} lists.")
            x = {"id": secrets.token_hex(6), "name": _name(name), "items": []}
            rows.append(x)
        for it in x["items"]:
            if it["id"] in done:
                it["done"] = True
        x["items"] = [it for it in x["items"] if it["id"] not in remove]
        for t in add:
            if len(x["items"]) < ITEMS:
                x["items"].append(_item({"text": t, "due": due}))
        _store(rows)
    return x


def due_items():
    """Open items with a due day: [(list name, item)]."""
    return [(x["name"], it) for x in lists() for it in x["items"] if it["due"] and not it["done"]]


def _store(rows):
    for x in rows:  # open first, in the order they were added; done last
        x["items"].sort(key=lambda it: (it["done"], it["time"]))
    biz._write(_folder() / FILE, json.dumps(rows, ensure_ascii=False, indent=1))
    t = "# To-do lists\n"
    for x in rows:
        t += f"\n## {x['name']}\n"
        for it in x["items"]:
            t += f"- [{'x' if it['done'] else ' '}] {it['text']}" + (f" (due {it['due']})" if it["due"] else "") \
                + (f": {it['note']}".replace("\n", " ") if it["note"] else "") + "\n"
        if not x["items"]:
            t += "Nothing on this list.\n"
    biz._note(_folder(), NOTE, t)
