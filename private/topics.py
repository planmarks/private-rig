"""Topics: pages that gather files, notes and documents about one thing, wherever those are kept.

A topic is a Markdown page in the Topics folder. Its files are the links on it, so Obsidian shows the same topic:

    # House renovation

    What this is about.

    ## Files

    - [[documents/Invoices/Roofer.pdf|Roofer.pdf]]: the quote we chose
    - [[notes/Call with Toomas.md|Call with Toomas]]

The files themselves are never changed, and one file can be in many topics.
"""
import re

from . import files, links, notes, store

DIR = "topics"
HEAD = re.compile(r"^## Files[ \t]*$", re.M)
ITEM = re.compile(r"^[ \t]*[-*+] (?:\[[ xX]\] )?$")
ADD = 200  # files added at once


def _check(path):
    if not str(path).startswith(DIR + "/") or not path.lower().endswith(".md"):
        raise files.Bad("That is not a topic.")
    try:
        p = files.locate(path)
    except files.Bad:
        raise files.Bad("That topic is gone.")
    if not p.is_file():
        raise files.Bad("That is not a topic.")
    return p


def _split(body):
    """(text before, the Files part, text after). The last heading called Files counts."""
    found = list(HEAD.finditer(body))
    if not found:
        return body, "", ""
    start = found[-1].start()
    end = re.compile(r"^#{1,2} ", re.M).search(body, found[-1].end())
    end = end.start() if end else len(body)
    return body[:start], body[start:end], body[end:]


def _own(body):
    """The topic's text without its list of files."""
    a, _, b = _split(body)
    return "\n\n".join(x.strip("\n") for x in (a, b) if x.strip())


def _line(text, x):
    """Where the line of a link is, and what is said about it if the line is a list item for this link: (from, to, why or None)."""
    a = text.rfind("\n", 0, x.start) + 1
    b = text.find("\n", x.end)
    b = len(text) if b < 0 else b
    rest = text[x.end:b]
    if ITEM.match(text[a:x.start]) and re.match(r"\s*(?:$|[:–—-]\s)", rest) and not links.parse(rest):
        return a, b, re.sub(r"^\s*[:–—-]\s+", "", rest).strip()
    return a, b, None


def _members(path, body, names):
    """The files linked on a topic page, each once."""
    out = {}
    for x in links.parse(body):
        p = names.find(x.target, path)
        if p == path:
            continue
        _, _, why = _line(body, x)
        key = p or x.target
        m = out.setdefault(key, {"target": x.target, "path": p, "name": links.name_of(p) if p else x.name, "why": "", "listed": False})
        if why is not None:
            m["listed"], m["why"] = True, m["why"] or why
    return list(out.values())


def _pages():
    for path, st in files.walk(DIR) if files.locate(DIR, exists=False).is_dir() else ():
        if path.lower().endswith(".md") and st.st_size <= notes.BIG:
            try:
                yield path, st, notes._read(files.locate(path))[1]
            except (OSError, files.Bad):
                continue


def topics():
    """Every topic by name: [{path, title, preview, count, missing, changed}]."""
    names = links.Names([p for p, _ in files.walk()])
    out = []
    for path, st, n in _pages():
        m = _members(path, n["body"], names)
        out.append({"path": path, "title": n["title"] or links.name_of(path), "preview": notes._plain(_own(n["body"]))[:160],
                    "count": sum(1 for x in m if x["path"]), "missing": sum(1 for x in m if not x["path"]), "changed": st.st_mtime,
                    "files": [x["path"] for x in m if x["path"]]})
    return sorted(out, key=lambda x: x["title"].lower())


def get(path):
    _check(path)
    n = notes.get(path)
    names, rows = links.everything()
    gone = {t["path"] for t in store.trash_list()}
    got = _members(path, n["body"], names)
    for m in got:
        if m["path"]:
            st = files.locate(m["path"]).stat()
            m.update(size=st.st_size, time=st.st_mtime)
        else:
            m["trash"] = m["target"] in gone
    inside = {m["path"] for m in got}
    back = sorted({s for s, _, dst in rows if dst == path and s != path and s not in inside}, key=str.lower)
    return {**n, "body": _own(n["body"]), "files": got, "from": [{"path": s, "name": links.name_of(s)} for s in back],
            "links": links.of(path, _own(n["body"]), names)}


def _free(title, but=""):
    if not " ".join(title.split()):
        raise files.Bad("Give the topic a name.")
    want = links.name_of(notes._file_name(" ".join(title.split()), "")).lower()
    for path, _, n in _pages():
        if path != but and want in (n["title"].lower(), links.name_of(path).lower()):
            raise files.Bad("There is already a topic with that name.")


def create(title, body=""):
    _free(title)
    return get(notes.create(title, body, [], DIR)["path"])


def save(path, hash_, title, body):
    _check(path)
    _free(title, path)
    old = notes.get(path)
    part = _split(old["body"])[1].strip()
    new = body.replace("\r\n", "\n").strip() + (f"\n\n{part}" if part else "")
    return get(notes.update(path, hash_, title, new, old["tags"])["path"])


def tick(path, hash_, box, done):
    """Ticks a checkbox in the topic's own text; ones in the list of files are not counted on the page."""
    _check(path)
    a, part, _ = _split(notes.get(path)["body"])
    if box >= len(notes.CHECK.findall(a)):
        box += len(notes.CHECK.findall(part))
    notes.tick(path, hash_, box, done)
    return get(path)


def add(path, paths):
    """Puts files in a topic. Ones that are in it already stay as they are. Returns how many are new."""
    _check(path)
    if len(paths) > ADD:
        raise files.Bad(f"Add up to {ADD} files at once.")
    for p in paths:
        if not files.locate(p).is_file():
            raise files.Bad("Only files can be in a topic, not folders.")
    names, n = links.Names([p for p, _ in files.walk()]), 0

    def edit(text):
        nonlocal n
        have = {m["path"] for m in _members(path, text, names) if m["listed"]} | {path}  # one only named in the text gets its line too
        new = [p for p in dict.fromkeys(paths) if p not in have]
        n = len(new)
        if not new:
            return text
        rows = "\n".join("- " + links.text_for(p) for p in new)
        a, part, b = _split(text)
        if not part:
            return text.rstrip("\n") + f"\n\n## Files\n\n{rows}\n"
        part = part.rstrip("\n")
        return a + part + ("\n" if "\n" in part else "\n\n") + rows + "\n" + ("\n" + b if b else "")
    links.change_text(path, edit)
    return n


def _each(path, target, change):
    """Changes every link on the page that means this file. change(text, link) gives (from, to, new text) or None."""
    _check(path)
    names = links.Names([p for p, _ in files.walk()])
    want = names.find(target, path)

    def edit(text):
        for x in reversed(links.parse(text)):
            if (names.find(x.target, path) == want) if want else (x.target == target):
                got = change(text, x)
                if got:
                    text = text[:got[0]] + got[2] + text[got[1]:]
        return text
    if not links.change_text(path, edit):
        raise files.Bad("Nothing changed. Reload the page.")


def remove(path, target):
    """Takes a file out of a topic. The file stays where it is; a link in the middle of a text becomes plain words."""
    def out(text, x):
        a, b, why = _line(text, x)
        return (x.start, x.end, x.name) if why is None else (a, min(b + 1, len(text)), "")
    _each(path, target, out)


def explain(path, target, why):
    """What a file is in the topic for: a few words after its link."""
    why = links.LINK.sub(lambda m: m.group().strip("[]!"), " ".join(why.split()))[:300]
    done = False

    def put(text, x):
        nonlocal done
        _, b, now = _line(text, x)
        if now is None:
            return None
        done = True
        return x.end, b, f": {why}" if why else ""
    try:
        _each(path, target, put)
    except files.Bad:
        if not done:
            raise files.Bad("This file is linked in the topic's text. Write about it there.")


def repoint(path, target, new):
    """A link that leads nowhere gets the right file."""
    p = files.locate(new)
    if not p.is_file():
        raise files.Bad("Choose a file.")
    _each(path, target, lambda text, x: (x.start, x.end, links.text_for(new)))


# ---------- for Ask

def named(question):
    """The topic a question names, such as "in my House renovation topic", or None. The word topic must be there."""
    from . import ask
    t = ask.fold(question)
    if not re.search(r"\btopics?\b", t):
        return None
    found = [(n["title"] or links.name_of(p), p) for p, _, n in _pages()]
    found = [x for x in found if re.search(r"(?<!\w)" + re.escape(ask.fold(x[0])) + r"(?!\w)", t)]
    return max(found, key=lambda x: len(x[0])) if found else None


def paths(path):
    """The files Ask reads for a topic: its page, the files in it and the notes that link to it. Never the Inbox."""
    d = get(path)
    got = [path, *(m["path"] for m in d["files"] if m["path"]), *(x["path"] for x in d["from"])]
    return [p for p in dict.fromkeys(got) if not p.startswith("inbox/")]


def describe(path=""):
    """Lines for a list of all topics, or of the files in one."""
    if not path:
        return [f"{t['title']}: {t['count']} file{'' if t['count'] == 1 else 's'}" for t in topics()]
    return [f"{m['name']} ({m['path'].rpartition('/')[0] or 'top level'})" + (f": {m['why']}" if m["why"] else "")
            for m in get(path)["files"] if m["path"]]
