"""Topics: pages that gather files, notes and documents about one thing, wherever those are kept.

A topic is a Markdown page in the Topics folder. Its files are the links on it, so Obsidian shows the same topic:

    # House renovation

    What this is about.

    ## Files

    - [[documents/Invoices/Roofer.pdf|Roofer.pdf]]: the quote we chose
    - [[notes/Call with Toomas.md|Call with Toomas]]

The files themselves are never changed, and one file can be in many topics. People, places, Library books, Incognito
findings and Engineering projects can be in a topic too: they have an address instead of a path (see refs.py).

A sub-topic says at its top which topic it belongs to:

    ---
    parent: "[[topics/House renovation.md|House renovation]]"
    ---
"""
import re

from . import files, links, notes, origins, refs, store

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


TOP = re.compile(r"\ufeff?---\n.*?\n---[ \t]*(?:\n|\Z)", re.S)  # the settings at the top of a page
PARENT = re.compile(r"\s*parent\s*:", re.I)


def _under(path, extra, names):
    """The topic a page says it belongs to, or None."""
    for line in extra:
        if PARENT.match(line):
            for x in links.parse(line):
                p = names.find(x.target, path)
                if p and p != path and p.startswith(DIR + "/") and p.lower().endswith(".md"):
                    return p
    return None


def _tree(rows):
    """{topic: its parent or None} with circles made in another program cut open."""
    out = {}
    for path in rows:
        seen, p = {path}, rows[path]
        while p in rows and p not in seen:
            seen.add(p)
            p = out[p] if p in out else rows[p]
        out[path] = rows[path] if rows[path] in rows and p not in seen else None
    return out


def _parents(names):
    return _tree({path: _under(path, n["extra"], names) for path, _, n in _pages()})


def _below(path, tree):
    """The sub-topics of a topic, and theirs."""
    out = [p for p in tree if tree[p] == path]
    return out + [y for x in out for y in _below(x, tree)]


def holds(topic, path, names):
    """True if the topic page itself links to the file, not only as the topic above it."""
    try:
        n = notes._read(files.locate(topic))[1]
    except (OSError, files.Bad):
        return False
    return any(names.find(x.target, topic) == path for x in links.parse(n["body"]))


def _members(path, body, names, known=None):
    """The files and other things linked on a topic page, each once."""
    out, known = {}, known or refs.Known()
    for x in links.parse(body):
        p = names.find(x.target, path)
        if p == path:
            continue
        _, _, why = _line(body, x)
        key = p or x.target
        if key not in out:
            m = {"target": x.target, "path": p, "name": links.name_of(p) if p else x.name, "why": "", "listed": False, "kind": "file", "sub": ""}
            if p and links.REF.match(p):
                i = known.info(p, x.name)
                m.update(path=p if i["exists"] is not False else None, name=i["name"], kind=i["kind"], sub=i["sub"])
            out[key] = m
        m = out[key]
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
    """Every topic by name: [{path, title, parent, preview, count, missing, changed, files}]."""
    names = links.Names([p for p, _ in files.walk()])
    out, known, under = [], refs.Known(), {}
    for path, st, n in _pages():
        m = _members(path, n["body"], names, known)
        under[path] = _under(path, n["extra"], names)
        out.append({"path": path, "title": n["title"] or links.name_of(path), "preview": notes._plain(_own(n["body"]))[:160],
                    "count": sum(1 for x in m if x["path"]), "missing": sum(1 for x in m if not x["path"]), "changed": st.st_mtime,
                    "files": [x["path"] for x in m if x["path"]]})
    tree = _tree(under)
    for t in out:
        t["parent"] = tree[t["path"]]
    return sorted(out, key=lambda x: x["title"].lower())


def get(path):
    _check(path)
    n = notes.get(path)
    names, rows = links.everything()
    gone = {t["path"] for t in store.trash_list()}
    got = _members(path, n["body"], names)
    who = store.origins()
    for m in got:
        if m["path"] and m["kind"] == "file":
            m["origin"] = origins.of(m["path"], who)["value"]
        if m["kind"] != "file":
            m["trash"] = False
        elif m["path"]:
            st = files.locate(m["path"]).stat()
            m.update(size=st.st_size, time=st.st_mtime)
        else:
            m["trash"] = m["target"] in gone
    inside = {m["path"] for m in got}
    back = sorted({s for s, _, dst in rows if dst == path and s not in inside | {path, connect.FILE}}, key=str.lower)
    tree = _parents(names)
    over, p = [], tree.get(path)
    while p:
        over.insert(0, {"path": p, "title": links.name_of(p)})
        p = tree.get(p)
    subs = sorted((p for p in tree if tree[p] == path), key=str.lower)
    back = [s for s in back if s not in subs or holds(s, path, names)]
    n.pop("extra", None)
    return {**n, "body": _own(n["body"]), "files": got, "from": [{"path": s, "name": links.name_of(s)} for s in back],
            "parent": tree.get(path), "over": over, "subs": [{"path": p, "title": links.name_of(p)} for p in subs],
            "linked": connect.of(path, names),
            "links": links.of(path, _own(n["body"]), names)}


def _free(title, but=""):
    if not " ".join(title.split()):
        raise files.Bad("Give the topic a name.")
    want = links.name_of(notes._file_name(" ".join(title.split()), "")).lower()
    for path, _, n in _pages():
        if path != but and want in (n["title"].lower(), links.name_of(path).lower()):
            raise files.Bad("There is already a topic with that name.")


def _parent_line(parent, path=""):
    """The settings line for a sub-topic. A topic cannot be under itself or under its own sub-topics."""
    if not parent:
        return []
    _check(parent)
    if path:
        tree = _parents(links.Names([p for p, _ in files.walk()]))
        if parent == path or parent in _below(path, tree):
            raise files.Bad("A topic cannot be inside itself or inside one of its own sub-topics.")
    return ["parent: '" + links.text_for(parent).replace("'", "''") + "'" if '"' in parent else f'parent: "{links.text_for(parent)}"']


def create(title, body="", parent=""):
    _free(title)
    return get(notes.create(title, body, [], DIR, _parent_line(parent))["path"])


def save(path, hash_, title, body, parent=None):
    """parent: the topic this one is under, "" for none, None to leave it as it is."""
    _check(path)
    _free(title, path)
    old = notes.get(path)
    extra = old["extra"] if parent is None else [x for x in old["extra"] if not PARENT.match(x)] + _parent_line(parent, path)
    part = _split(old["body"])[1].strip()
    new = body.replace("\r\n", "\n").strip() + (f"\n\n{part}" if part else "")
    return get(notes.update(path, hash_, title, new, old["tags"], extra)["path"])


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
        refs.check(p)
    names, n = links.Names([p for p, _ in files.walk()]), 0

    def edit(text):
        nonlocal n
        have = {m["path"] for m in _members(path, text, names) if m["listed"]} | {path}  # one only named in the text gets its line too
        new = [p for p in dict.fromkeys(paths) if p not in have]
        n = len(new)
        if not new:
            return text
        rows = "\n".join("- " + refs.text_for(p) for p in new)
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
        top = TOP.match(text)  # there, a link is the topic above
        for x in reversed(links.parse(text)):
            if x.start >= (top.end() if top else 0) and (names.find(x.target, path) == want) if want else (x.target == target):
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
    refs.check(new)
    _each(path, target, lambda text, x: (x.start, x.end, refs.text_for(new)))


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
    """What Ask reads for a topic: its page, what is in it and the notes that link to it, then the same for its
    sub-topics. Never the Inbox."""
    names, got = links.Names([p for p, _ in files.walk()]), []
    for t in [path, *_below(path, _parents(names))]:
        d = get(t)
        got += [t, *(m["path"] for m in d["files"] if m["path"]), *(x["path"] for x in d["from"])]
    return [p for p in dict.fromkeys(got) if not p.startswith("inbox/")]


def describe(path=""):
    """Lines for a list of all topics, or of the files in one."""
    if not path:
        return [f"{t['title']}: {t['count']} file{'' if t['count'] == 1 else 's'}"
                + (f", inside {links.name_of(t['parent'])}" if t["parent"] else "") for t in topics()]
    names, out, seen = links.Names([p for p, _ in files.walk()]), [], set()
    for t in [path, *_below(path, _parents(names))]:
        for m in get(t)["files"]:
            if m["path"] and m["path"] not in seen:
                seen.add(m["path"])
                place = m["path"].rpartition("/")[0] or "top level" if m["kind"] == "file" else m["sub"]
                out.append(f"{m['name']} ({place}" + (f", in {links.name_of(t)}" if t != path else "") + ")" + (f": {m['why']}" if m["why"] else ""))
    return out


# ---------- the picture of everything: topics, what is in them, and what is linked to what

MAP = 1500  # things drawn


def graph():
    """{nodes: [{id, name, kind, sub, parent}], edges: [{a, b, kind: sub | in | link | mention, why}], left}."""
    names, rows = links.everything()
    known, nodes, edges = refs.Known(), {}, {}

    def node(p, name=""):
        if p not in nodes:
            if links.REF.match(p):
                i = known.info(p, name)
                if i["exists"] is False:
                    return False
                nodes[p] = {"id": p, "name": i["name"], "kind": i["kind"], "sub": i["sub"]}
            else:
                top = p.partition("/")[0]
                nodes[p] = {"id": p, "name": links.name_of(p), "kind": "topic" if _is(p) else "note" if top in ("notes", "essays") else "file",
                            "sub": p.rpartition("/")[0]}
        return True

    def edge(a, b, kind, why=""):
        edges.setdefault((a, b) if kind != "link" else (*sorted((a, b)), "link"), {"a": a, "b": b, "kind": kind, "why": why})
    tree = _parents(names)
    for path, _, n in _pages():
        node(path)
        nodes[path].update(name=n["title"] or links.name_of(path), parent=tree.get(path))
        if tree.get(path):
            edge(path, tree[path], "sub")
        for m in _members(path, n["body"], names, known):
            if m["path"] and node(m["path"], m["name"]):
                edge(m["path"], path, "in", m["why"])
    for r in connect.everything(names):
        a, b = r["a"], r["b"]
        if a["path"] and b["path"] and node(a["path"], a["name"]) and node(b["path"], b["name"]):
            edge(a["path"], b["path"], "link", r["why"])
    for src, _, dst in rows:  # [[links]] written in notes and other pages
        if dst and dst != src and not _is(src) and src != connect.FILE and (src, dst) not in edges and node(src) and node(dst):
            edge(src, dst, "mention")
    keep = set(list(nodes)[:MAP])
    return {"nodes": [nodes[p] for p in keep], "edges": [e for e in edges.values() if e["a"] in keep and e["b"] in keep],
            "left": len(nodes) - len(keep)}


def _is(p):
    return p.startswith(DIR + "/") and p.lower().endswith(".md")


from . import connect  # noqa: E402 (it needs refs and links, which are ready now)
