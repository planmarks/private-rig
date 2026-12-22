"""Where something comes from: obtained, created by you, or created by AI.

It is kept in My Space's own list, never written into the file. Until you choose, the program assumes: Markdown and text
files are yours, other files are obtained, and what an AI tool here writes is marked when it is made.
"""
from . import files, links, store

NAMES = {"obtained": "Obtained", "me": "Created by me", "ai": "Created by AI"}


def guess(path):
    top = path.partition("/")[0]
    if top == "inbox":
        return "obtained"
    if top == "business" or path.startswith("me/CV/"):
        return "me"
    return "me" if store.kind(path) in ("md", "txt") else "obtained"


def of(path, known=None):
    """{value, sure}: sure when you chose it or a tool here made the file."""
    known = store.origins() if known is None else known
    v, sure = known.get(path, (None, False))
    return {"value": v or guess(path), "sure": bool(v and sure)}


def mark(path, value, sure=True):
    store.set_origin(path, value, sure)


def change(path, value):
    if value not in NAMES:
        raise files.Bad("Choose Obtained, Created by me or Created by AI.")
    if not links.REF.match(path):
        if not files.locate(path).is_file():
            raise files.Bad("Only files have this, not folders.")
        return mark(path, value)
    kind, _, rest = path.partition(":")
    if kind == "contact":
        from . import contacts
        contacts.save({"id": rest, "origin": value})
    elif kind == "map" and "/" in rest:
        from . import maps
        maps.set_origin(*rest.split("/", 1), value)
    else:
        raise files.Bad("This cannot be changed here.")
