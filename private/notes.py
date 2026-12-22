"""Notes: dated notes with tags, headings and links.

Each note is a Markdown file in the Notes folder, so Ask finds it, Obsidian shows it, and its old versions are kept:

    ---
    created: 2026-12-11 14:05
    tags: [work, house]
    ---
    # Title

    ## A heading

    Body text with a [link](https://example.com).

Notes made elsewhere (in Obsidian, or uploaded) are listed too. Their date is the file's date until they are saved here.
"""
import re
import time
from datetime import datetime

from . import files, links, origins, store

DIR = "notes"
PLACES = ("notes/", "topics/")  # topic pages are read and saved like notes, see topics.py
MOST = 3000  # notes listed
BIG = store.SMALL  # the largest note
TAG = re.compile(r"[^\W_][\w/-]{0,39}")
STAMP = "%Y-%m-%d %H:%M"


def clean_tags(tags):
    """'#Work, house' or ['work'] as ['Work', 'house']: no repeats (ignoring case), at most 20."""
    if isinstance(tags, str):
        tags = re.split(r"[,\s]+", tags)
    out, seen = [], set()
    for t in tags or []:
        t = str(t).strip().lstrip("#").strip()
        if not t:
            continue
        if not TAG.fullmatch(t):
            raise files.Bad(f"A tag can have letters, numbers, - and / only: {t[:40]}")
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    if len(out) > 20:
        raise files.Bad("A note can have up to 20 tags.")
    return out


# ---------- reading and writing the file

def parse(text):
    """{created, tags, title, body, extra}: extra keeps other settings lines (from Obsidian) as they were."""
    text = text.replace("\r\n", "\n").lstrip("﻿")
    created, tags, extra = "", [], []
    m = re.match(r"---\n(.*?)\n---[ \t]*(\n|$)", text, re.S)
    if m:
        text = text[m.end():]
        lines = m.group(1).split("\n")
        i = 0
        while i < len(lines):
            k, _, v = lines[i].partition(":")
            k, v = k.strip().lower(), v.strip()
            if k == "created" and v:
                created = v.strip("\"'")
            elif k == "tags":
                if v.startswith("["):
                    tags = [x.strip().strip("\"'") for x in v.strip("[]").split(",")]
                elif v:
                    tags = re.split(r"[,\s]+", v)
                else:  # a list on the next lines: "  - work"
                    while i + 1 < len(lines) and re.match(r"\s*-\s", lines[i + 1]):
                        i += 1
                        tags.append(lines[i].split("-", 1)[1].strip().strip("\"'"))
            else:
                extra.append(lines[i])
            i += 1
    try:
        tags = clean_tags(tags)
    except files.Bad:
        tags = [t for t in (str(x).strip().lstrip("#") for x in tags) if TAG.fullmatch(t)][:20]
    title = ""
    body = text.lstrip("\n")
    first = re.match(r"# (.+)\n?", body)
    if first:
        title, body = first.group(1).strip(), body[first.end():].lstrip("\n")
    return {"created": created, "tags": tags, "title": title, "body": body.rstrip(), "extra": extra}


def compose(created, tags, title, body, extra=()):
    head = ["---", f"created: {created}"]
    if tags:
        head.append("tags: [" + ", ".join(tags) + "]")
    head += [x for x in extra if x.strip()]
    head.append("---")
    out = "\n".join(head) + "\n"
    if title:
        out += f"# {title}\n"
    if body.strip():
        out += "\n" + body.strip() + "\n"
    return out


def _date(created, p):
    """The creation time as a number, from the note or else from the file."""
    try:
        return datetime.strptime(created[:16].replace("T", " "), STAMP).timestamp()
    except ValueError:
        return p.stat().st_mtime


def _plain(body):
    """Body text without Markdown marks, for previews."""
    for x in reversed(links.parse(body)):
        body = body[:x.start] + x.name + body[x.end:]
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
    t = re.sub(r"^#{1,6} ", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+] \[ \] ?", "\u2610 ", t, flags=re.M)  # checkboxes as boxes
    t = re.sub(r"^\s*[-*+] \[[xX]\] ?", "\u2611 ", t, flags=re.M)
    return " ".join(t.replace("\\", "").split())


def _read(p):
    raw = p.read_bytes()
    if len(raw) > BIG:
        raise files.Bad("This note is too big to open here. Open it in the file browser.")
    return raw, parse(raw.decode("utf-8", "replace"))


def notes():
    """Every note, newest first: [{path, title, created, time, changed, tags, preview}]."""
    top = files.locate(DIR, exists=False)
    if not top.is_dir():
        return []
    out, who = [], store.origins()
    for path, st in files.walk(DIR):
        if not path.lower().endswith(".md") or st.st_size > BIG:
            continue
        p = files.locate(path)
        try:
            _, n = _read(p)
        except (OSError, files.Bad):
            continue
        made = _date(n["created"], p)
        out.append({"path": path, "title": n["title"] or p.stem, "created": n["created"] or time.strftime(STAMP, time.localtime(made)),
                    "time": made, "changed": st.st_mtime, "tags": n["tags"], "preview": _plain(n["body"])[:160], "origin": origins.of(path, who)["value"],
                    "folder": path[len(DIR) + 1:].rpartition("/")[0]})
        if len(out) >= MOST:
            break
    return sorted(out, key=lambda x: -x["time"])


def tags():
    """Every tag with how many notes have it."""
    count = {}
    for n in notes():
        for t in n["tags"]:
            k = next((x for x in count if x.lower() == t.lower()), t)
            count[k] = count.get(k, 0) + 1
    return sorted(([k, v] for k, v in count.items()), key=lambda x: x[0].lower())


def _check(path):
    if not path.startswith(PLACES) or not path.lower().endswith(".md"):
        raise files.Bad("That is not a note.")
    p = files.locate(path)
    if not p.is_file():
        raise files.Bad("That is not a note.")
    return p


def get(path):
    p = _check(path)
    raw, n = _read(p)
    made = _date(n["created"], p)
    return {"path": path, "title": n["title"] or p.stem, "created": n["created"] or time.strftime(STAMP, time.localtime(made)),
            "tags": n["tags"], "body": n["body"], "hash": store.sha(raw), "changed": p.stat().st_mtime,
            "links": links.of(path, n["body"]), "extra": n["extra"], "origin": origins.of(path)}


def _title(v):
    t = " ".join(str(v or "").split())[:150]
    return t


def _file_name(title, created):
    """A file name from the title: letters a file name may not have become spaces."""
    t = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|#^\[\]]', " ", title)
    t = " ".join(t.split()).strip(" .")[:100]
    return (t or "Note " + created.replace(":", "")) + ".md"


def _body(v):
    b = str(v or "").replace("\r\n", "\n").replace("\r", "\n")
    if len(b.encode()) > BIG - 10_000:
        raise files.Bad("This note is too long.")
    return b


def create(title, body, tags_, folder=DIR, extra=()):
    title, body, tg = _title(title), _body(body), clean_tags(tags_)
    if not title and not body.strip():
        raise files.Bad("Write a title or some text first.")
    created = time.strftime(STAMP)
    files.locate(folder, exists=False).mkdir(exist_ok=True)
    text = compose(created, tg, title, body, extra)
    path = files.new_note(folder, _file_name(title, created), text)
    store.keep(path, files.locate(path).read_bytes())
    store.set_links(path, text)
    store.wake()
    return get(path)


def update(path, hash_, title, body, tags_, extra=None):
    """Saves a changed note, unless it changed somewhere else since it was opened. A new title renames the file.
    extra, if given, are the other settings lines at the top; else they stay."""
    p = _check(path)
    title, body, tg = _title(title), _body(body), clean_tags(tags_)
    if not title and not body.strip():
        raise files.Bad("Write a title or some text, or delete the note.")
    with files._lock:
        old = p.read_bytes()
        if store.sha(old) != hash_:
            raise files.Bad("This note changed somewhere else, for example in Obsidian. Copy your text, then open it again.")
        n = parse(old.decode("utf-8", "replace"))
        created = n["created"] or time.strftime(STAMP, time.localtime(p.stat().st_mtime))
        new = compose(created, tg, title, body, n["extra"] if extra is None else extra).encode()
        store.keep(path, old)
        files.save(path, new)
        store.keep(path, new)
    store.set_links(path, new.decode())
    want = _file_name(title, created)
    same = re.sub(r" \(\d+\)$", "", p.stem).lower() == want[:-3].lower()  # "Title (2).md" is still "Title"
    if title and not same:
        path, _ = links.move(path, path.rpartition("/")[0], files.free_name(p.parent, want))
    store.wake()
    return get(path)


def _write(path, old, new):
    if new != old:
        store.keep(path, old)
        files.save(path, new)
        store.keep(path, new)
        store.set_links(path, new.decode("utf-8", "replace"))


def set_body(path, hash_, body):
    """Puts new text in a note made earlier, for a change Ask prepared. The title and the settings at the top stay as they are."""
    p = _check(path)
    with files._lock:
        old = p.read_bytes()
        if store.sha(old) != hash_:
            raise files.Bad("This note changed after I read it. Ask again.")
        text = old.decode("utf-8", "replace").replace("\r\n", "\n").lstrip("\ufeff")
        m = re.match(r"---\n.*?\n---[ \t]*(\n|$)", text, re.S)
        at = m.end() if m else 0
        at += len(text[at:]) - len(text[at:].lstrip("\n"))
        first = re.match(r"# .+\n?", text[at:])
        if first:
            at += first.end()
        head = text[:at]
        if head and not head.endswith("\n"):
            head += "\n"
        if first and body.strip():
            head += "\n"  # a blank line between the title and the text
        _write(path, old, (head + body.strip("\n") + "\n").encode())
    store.wake()
    return get(path)


CHECK = re.compile(r"^([ \t]*[-*+] \[)([ xX])(\])", re.M)


def tick(path, hash_, box, done):
    """Ticks or unticks one checkbox. Only that one letter of the file changes, so notes from Obsidian stay as they are."""
    p = _check(path)
    with files._lock:
        old = p.read_bytes()
        if store.sha(old) != hash_:
            raise files.Bad("This note changed somewhere else. Open it again.")
        text = old.decode("utf-8", "replace")
        top = re.match(r"\ufeff?---\r?\n.*?\r?\n---[ \t]*(\r?\n|$)", text, re.S)  # the settings at the top are not text
        found = list(CHECK.finditer(text, top.end() if top else 0))
        if box >= len(found):
            raise files.Bad("That checkbox is not there any more. Open the note again.")
        m = found[box]
        _write(path, old, (text[:m.start(2)] + ("x" if done else " ") + text[m.end(2):]).encode())
    store.wake()
    return get(path)


# ---------- people from Contacts: [@Tristan Tamm](contact:a1b2c3)

PERSON = re.compile(r"\[@((?:\\.|[^\]\\])+)\]\(contact:([0-9a-f]{6,32})\)")


def link(c):
    from . import contacts as ppl
    name = re.sub(r"([\\\[\]])", r"\\\1", ppl.name(c))
    return f"[@{name}](contact:{c['id']})"


def people_in(text):
    """The contacts linked in a text, each once: [(name as written, id)]."""
    out = {}
    for m in PERSON.finditer(text or ""):
        out.setdefault(m.group(2), m.group(1).replace("\\", ""))
    return [(n, i) for i, n in out.items()]


def for_model(text):
    """A note's text as the model reads it: people as @Name, and what Contacts knows about them at the end."""
    found = people_in(text)
    if not found:
        return text
    from . import contacts as ppl
    try:
        rows = {c["id"]: c for c in ppl.contacts()}
    except (files.Bad, OSError):
        rows = {}
    t = PERSON.sub(lambda m: "@" + (ppl.name(rows[m.group(2)]) if m.group(2) in rows else m.group(1).replace("\\", "")), text)
    lines = []
    for name, i in found[:10]:
        c = rows.get(i)
        lines.append(ppl.name(c) + ": " + ("; ".join(f"{a} {b}" for a, b in ppl.describe(c)) or "no details") if c
                     else f"{name}: not in Contacts any more")
    return t + "\n(People linked in this note, from Contacts: " + " | ".join(lines) + ")"


# ---------- for Ask: exact lists of notes

def describe(tag=""):
    """Lines for a list of notes, newest first, only those with this tag if one is given."""
    out = []
    for n in notes():
        if tag and tag.lower() not in (t.lower() for t in n["tags"]):
            continue
        when = datetime.fromtimestamp(n["time"]).strftime("%d %b %Y %H:%M")
        out.append(f"{when}: {n['title']}" + (" (" + ", ".join("#" + t for t in n["tags"]) + ")" if n["tags"] else ""))
    return out
