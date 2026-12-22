"""Links between files: [[notes/Call.md|Call]] as Obsidian writes them, or [Call](notes/Call.md).

A link is only text inside a Markdown file. It is followed by looking its words up in the list of files that exist,
so a link can never open something outside the private folder. store.py keeps which file links to what.
"""
import posixpath
import re
from urllib.parse import quote, unquote

from . import files, store

# code is matched first, so [[ inside code is not a link
LINK = re.compile(r"```.*?(?:```|\Z)|`[^`\n]+`"
                  r"|(?<!\\)!?\[\[(?P<t>[^\[\]|\n#^]*)(?P<h>[#^][^\[\]|\n]*)?(?:\|(?P<a>[^\[\]\n]*))?\]\]"
                  r"|(?<!\\)\[(?P<l>(?:\\.|[^\[\]\\\n])*)\]\((?P<u>[^)\s]+)\)", re.S)
# things that are not files: a person, a place, a book in the Library… (see refs.py)
REF = re.compile(r"(?:contact|map|library|incognito|engineering):")
SCHEME = re.compile(r"[a-z][\w+.-]*:|#|/", re.I)


class Link:
    """One link in a text: target is the file as written, label the words shown."""

    def __init__(self, m):
        self.m, self.start, self.end = m, m.start(), m.end()
        self.wiki = m["t"] is not None
        if self.wiki:
            self.target, self.label = m["t"].rstrip("\\").strip(), (m["a"] or "").strip()
        else:
            self.target, self.label = unquote(m["u"].partition("#")[0]), re.sub(r"\\(.)", r"\1", m["l"]).strip()
        self.name = self.label or name_of(self.target)

    def to(self, target, old, new):
        """This link's text with another target. A label that was only the old file's name becomes the new name."""
        label = self.label
        if label and label in (old.rsplit("/", 1)[-1], name_of(old)):
            label = new.rsplit("/", 1)[-1] if label == old.rsplit("/", 1)[-1] else name_of(new)
        if not self.wiki or re.search(r"[\[\]#^|]", target):
            hash_ = (self.m["h"] or "") if self.wiki else "".join(self.m["u"].partition("#")[1:])
            return markdown(target, label or name_of(new), hash_)
        text = self.m.group()
        bang, slash = "!" if text.startswith("!") else "", "\\" if self.m["t"].endswith("\\") else ""
        return f"{bang}[[{target}{self.m['h'] or ''}" + (f"{slash}|{label}" if self.m["a"] is not None else "") + "]]"


def name_of(path):
    n = path.rsplit("/", 1)[-1]
    return n[:-3] if n.lower().endswith(".md") else n


def markdown(path, label, hash_=""):
    return "[" + re.sub(r"([\\\[\]])", r"\\\1", label) + f"]({quote(path, safe='/:' if REF.match(path) else '/')}{hash_})"


def text_for(path, label=""):
    """How a link to this file is written. Names with [ ] # ^ | cannot be in [[ ]]."""
    label = label or name_of(path)
    if REF.match(path) or re.search(r"[\[\]#^|]", path + label):
        return markdown(path, label)
    return f"[[{path}|{label}]]"


def parse(text):
    out = []
    for m in LINK.finditer(text or ""):
        if m["t"] is None and (m["u"] is None or SCHEME.match(m["u"]) and (not REF.match(m["u"]) or m["l"].startswith("@"))):
            continue  # [@Name](contact:…) only mentions a person
        x = Link(m)
        if x.target:
            out.append(x)
    return out


class Names:
    """The files that exist, for finding what a link means."""

    def __init__(self, paths):
        self.all = {p.lower(): p for p in paths}
        self.by = {}
        for p in paths:
            self.by.setdefault(p.rsplit("/", 1)[-1].lower(), []).append(p)

    def find(self, target, src=""):
        """The path a link in the file src leads to, or None. The full path first, then beside src, then the name anywhere."""
        if REF.match(target):
            return target
        t = target.strip().lower()
        here = src.rpartition("/")[0].lower()
        for full in (t.strip("/"), posixpath.normpath(posixpath.join(here, t))):
            for x in (full, full + ".md"):
                if x in self.all:
                    return self.all[x]
        t = t.strip("/").removeprefix("./")
        for x in (t, t + ".md"):
            got = [p for p in self.by.get(x.rsplit("/", 1)[-1], []) if ("/" + p.lower()).endswith("/" + x)]
            if got:
                return min(got, key=lambda p: (p.rpartition("/")[0].lower() != here, p.count("/"), p))
        return None


def everything():
    """(Names, [(file, target, path or None)]) for every link there is."""
    seen = dict(files.walk())
    rows, known = store.links(), store.known()
    for p, st in seen.items():  # changed a moment ago, for example in Obsidian: read it now
        if p.lower().endswith(".md") and known.get(p) != (st.st_size, st.st_mtime_ns) and st.st_size <= store.SMALL:
            try:
                rows[p] = [x.target for x in parse(files.locate(p).read_bytes().decode("utf-8", "replace"))]
            except (OSError, files.Bad):
                continue
    names = Names(list(seen))
    return names, [(src, t, names.find(t, src)) for src, ts in rows.items() if src in seen for t in ts]


def around(path):
    """What links to a file: {topics: [{path, name}], from: [{path, name}]}."""
    from . import connect, topics
    names, rows = everything()
    out = {"topics": [], "from": []}
    for src in sorted({s for s, _, dst in rows if dst == path and s not in (path, connect.FILE)}, key=lambda s: name_of(s).lower()):
        if src.startswith("topics/") and path.startswith("topics/") and not topics.holds(src, path, names):
            continue  # only its sub-topic
        out["topics" if src.startswith("topics/") else "from"].append({"path": src, "name": name_of(src)})
    return out


def of(path, text, names=None):
    """The links in one file's text, for the page: [{target, path or None}]."""
    found = parse(text)
    if not found:
        return []
    names = names or Names([p for p, _ in files.walk()])
    return [{"target": t, "path": names.find(t, path)} for t in dict.fromkeys(x.target for x in found)]


# ---------- moving

def move(path, folder, name=None):
    """Moves or renames a file or folder, and puts right the links to it. Returns (new path, files with changed links)."""
    with store._scan:  # so the watcher does not see the file in two places
        names, rows = everything()
        new = files.move(path, folder, name)
        if new != path:
            store.forget(new, (*store.INDEX, "origins"))
            store.moved(path, new)
    if new == path:
        return new, 0

    def now(p):
        return new + p[len(path):] if p == path or p.startswith(path + "/") else p
    after = Names([now(p) for p in names.all.values()])
    change = {}
    for src, target, dst in rows:
        if dst and after.find(target, now(src)) != now(dst):
            change.setdefault(now(src), {})[target] = (dst, now(dst))
    done = 0
    for src, wrong in change.items():
        try:
            done += _repoint(src, wrong, after)
        except (OSError, files.Bad, UnicodeDecodeError):
            continue  # that one file shows the link as missing
    return new, done


def _short(target, new, src, names):
    """The new target: only a name if it was only a name and that still finds the file, else the full path."""
    if "/" not in target:
        n = new.rsplit("/", 1)[-1] if target.lower().endswith("." + store.kind(new)) else name_of(new)
        if names.find(n, src) == new:
            return n
    return new


def _repoint(src, wrong, names):
    def edit(text):
        out, at = "", 0
        for x in parse(text):
            if x.target in wrong:
                old, new = wrong[x.target]
                out += text[at:x.start] + x.to(_short(x.target, new, src, names), old, new)
                at = x.end
        return out + text[at:]
    return change_text(src, edit)


def change_text(path, edit):
    """Changes a Markdown file's text and keeps the old version. The file's own line ends stay. True if it changed."""
    with files._lock:
        old = files.locate(path).read_bytes()
        if len(old) > store.SMALL:
            raise files.Bad("This file is too big to change here.")
        text = old.decode("utf-8")
        lines = "\r\n" if "\r\n" in text else "\n"
        new = edit(text.replace("\r\n", "\n")).replace("\n", lines).encode()
        if new.replace(b"\r\n", b"\n") == old.replace(b"\r\n", b"\n"):
            return False
        store.keep(path, old)
        files.save(path, new)
        store.keep(path, new)
    store.set_links(path, new.decode())
    store.wake()
    return True


# ---------- choosing a file

def choose(q, limit=40):
    """Files whose place or name holds all the words, best first; without words, the ones changed last."""
    words = [w for w in re.split(r"[\s/]+", q.lower()) if w]
    got = []
    for p, st in files.walk():
        low, name = p.lower(), p.rsplit("/", 1)[-1].lower()
        if all(w in low for w in words):
            got.append((sum(w not in name for w in words), not name.startswith(words[0]) if words else 0, -st.st_mtime, p))
    return [{"path": p, "name": name_of(p), "link": text_for(p)} for *_, p in sorted(got)[:limit]]
