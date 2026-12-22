"""Things that are not files but can be in a topic or linked to a file: people, places, Library books, Incognito
findings and Engineering projects.

Each has an address that is written like a web link in Markdown, so it survives in Obsidian as text:

    [Mari Tamm](contact:a1b2c3)                 [Summer house](map:main/9f8e7d)
    [Wiring guide.pdf](library:doc/Wiring%20guide.pdf)   [Wikipedia](library:zim/wikipedia_en_all_maxi)
    [A page about me](incognito:page/https%3A//…)         [Weather station](engineering:Weather station)

My Space reads the Library folder but never writes there. It cannot see Engineering's projects at all: Engineering's page
sends the name when you choose topics for a project.
"""
import os
import re
from functools import cached_property

from . import files, links, store

KINDS = {"contact": "Person", "map": "My Maps", "library": "Library", "incognito": "Incognito", "engineering": "Engineering"}
FORM = {"contact": r"[0-9a-f]{6,32}", "map": r"[\w-]{1,40}(?:/[\w-]{1,40})?", "library": r"(?:doc|zim)/[^\x00-\x1f]{1,300}",
        "incognito": r"(?:account|page|leak|google|broker)/[^\x00-\x1f]{1,1500}", "engineering": r"[^\x00-\x1f/\\.][^\x00-\x1f/\\]{0,119}"}
PERSONAL = ("contact:", "map:", "incognito:")  # not used when only business files are asked about
BIG = 1_000_000  # letters kept of one book for Ask


def kind(ref):
    return ref.partition(":")[0]


def good(ref):
    k, _, rest = ref.partition(":")
    return k in FORM and bool(re.fullmatch(FORM[k], rest))


def _zim_base(name):
    from app import library
    m = library.ANY.fullmatch(name)
    return m[1] if m else name.removesuffix(".zim")


def _zim_label(base):
    from app import library
    if base in library.NAMES:
        return library.NAMES[base]
    m = re.fullmatch(r"wikipedia_en_([a-z0-9-]+)(?:_(maxi|nopic|mini|full))?", base)
    return "Wikipedia: " + library.label(m[1]) if m else base


class Known:
    """What exists now. Each part is read only when something asks for it."""

    @cached_property
    def contacts(self):
        from . import contacts
        return {c["id"]: c for c in contacts.contacts()}

    @cached_property
    def maps(self):
        from . import maps
        return {m["id"]: m for m in maps.data()["maps"]}

    @cached_property
    def books(self):
        """{ref: path} of the Library, or None if this program may not read it."""
        from app import config, docs
        try:
            os.listdir(config.LIBRARY)
        except OSError:
            return None
        out = {"library:doc/" + n: p for n, p in docs._walk().items()}
        out.update({"library:zim/" + _zim_base(p.name): p for p in sorted(config.LIBRARY.glob("*.zim")) if p.is_file() and not p.is_symlink()})
        return out

    @cached_property
    def findings(self):
        """{ref: (name, what is known)} from the newest Incognito checks. Never the password check."""
        from . import incognito as inc
        out = self._found(inc)
        for m in inc.family():
            with inc.person(m["id"]):
                for ref, (name, text) in self._found(inc).items():
                    if not ref.startswith("incognito:broker/"):
                        out.setdefault(ref, (f"{name} ({m['name']})", f"About {m['name']}: {text}"))
        return out

    @staticmethod
    def _found(inc):
        out, res = {}, inc.load()["results"]

        def items(p):
            return (res.get(p) or {}).get("items") or []
        for x in items("accounts"):
            for a in x.get("accounts", []):
                if a.get("found") is True:
                    out["incognito:account/" + a["url"]] = (f"{a['site']}: {x['email']}", f"{x['email']} shows at {a['site']}: {a['url']}")
        for x in items("usernames"):
            for s in x.get("sites", []):
                if s.get("found") is True:
                    more = "; ".join(f"{k}: {v}" for k, v in (s.get("info") or {}).items())
                    out["incognito:account/" + s["url"]] = (f"{s['site']}: {x['username']}", f"An account called {x['username']} is at {s['site']}: {s['url']}"
                                                            + (f". {more}" if more else ""))
        for x in items("breaches"):
            for b in x.get("breaches", []):
                out["incognito:leak/" + b["name"]] = ("Leak: " + b["name"], f"The leak {b['name']} ({b.get('date') or 'date not known'}) held "
                                                      f"{x['email']}. It holds: {', '.join(b.get('data') or []) or 'not known'}")
        for x in items("google"):
            if x.get("found"):
                out["incognito:google/" + x["email"]] = ("Google account: " + x["email"], f"There is a Google account behind {x['email']}"
                                                         + (f", shown as {x['name']}" if x.get("name") else ""))
        for x in items("mentions"):
            for y in x.get("results", []):
                out["incognito:page/" + y["url"]] = (y.get("title") or y["url"], f"{y.get('title') or ''} {y['url']}. {y.get('quote') or y.get('text') or ''}".strip())
        for b in inc.brokers():
            state = inc.STATUS.get(b["status"], "")
            out["incognito:broker/" + b["id"]] = ("Data broker: " + b["name"], f"{b['name']} ({b['kind']}, {b['where']}). {state}. {b['note']}".strip())
        return out

    def info(self, ref, label=""):
        """{path, kind, name, sub, exists, text, origin}. exists is None when this program cannot know."""
        k, _, rest = ref.partition(":")
        out = {"path": ref, "kind": k, "name": label.lstrip("@") or rest.rsplit("/", 1)[-1], "sub": KINDS.get(k, ""), "exists": False, "text": "", "origin": None}
        if not good(ref):
            return out
        try:
            if k == "contact":
                from . import contacts
                c = self.contacts.get(rest)
                if c:
                    rows = contacts.describe(c)
                    out.update(name=contacts.name(c), exists=True, origin=c["origin"], text=contacts.name(c) + "\n" + "\n".join(f"{a}: {b}" for a, b in rows),
                               sub="Person" + "".join(f" · {b}" for a, b in rows if a in ("Relationship", "Company")))
            elif k == "map":
                from . import maps
                mid, _, iid = rest.partition("/")
                m = self.maps.get(mid)
                x = next((x for x in m["items"] if x["id"] == iid), None) if m and iid else None
                if x:
                    out.update(name=x["name"], exists=True, origin=x["origin"], sub=f"{maps.KINDS[x['kind']]} · {m['name']}", text=maps.describe_item(x))
                elif m and not iid:
                    out.update(name=m["name"], exists=True, origin="me", sub=f"Map · {len(m['items'])} marked",
                               text=f"Map {m['name']}\n" + "\n".join(maps.describe_item(x) for x in m["items"]))
            elif k == "library":
                zim = rest.startswith("zim/")
                out["name"] = _zim_label(rest[4:]) if zim else rest.rsplit("/", 1)[-1]
                out["sub"] = "Library" + (" · offline library, not read by Ask" if zim else "")
                out["exists"] = None if self.books is None else ref in self.books
            elif k == "incognito":
                got = self.findings.get(ref)
                out.update(exists=got is not None, origin="obtained")
                if got:
                    out.update(name=got[0], text=got[1])
            else:
                out.update(name=rest, sub="Engineering project", exists=None)
        except (files.Bad, OSError):
            out["exists"] = None
        return out


def check(path):
    """A file that exists, or one of the things above. Anything else is refused."""
    if links.REF.match(path):
        if not good(path):
            raise files.Bad("That cannot be in a topic.")
        if Known().info(path)["exists"] is False:
            raise files.Bad("That is gone. Reload the page.")
    elif not files.locate(path).is_file():
        raise files.Bad("Only files can be in a topic, not folders.")


def text_for(path):
    """How a link to a file or a thing is written."""
    return links.text_for(path, Known().info(path)["name"]) if links.REF.match(path) else links.text_for(path)


# ---------- choosing

def choose(q, what="", limit=40):
    """Files, people, places and books whose name or place holds all the words. what limits it to one kind.
    "text" is what a quote can come from: files and the documents in the Library."""
    words = [w for w in re.split(r"[\s/]+", q.lower()) if w]
    out = links.choose(q, limit) if what in ("", "file", "text") else []
    if what == "file" or not words and not what:
        return out
    known, rows = Known(), []
    if what in ("", "contact"):
        rows += [known.info("contact:" + i) for i in known.contacts]
    if what in ("", "map"):
        for m in known.maps.values():
            rows += [known.info("map:" + m["id"]), *(known.info(f"map:{m['id']}/{x['id']}") for x in m["items"])]
    if what in ("", "library", "text"):
        rows += [known.info(r) for r in known.books or {} if what != "text" or r.startswith("library:doc/")]
    if what == "incognito":
        rows += [known.info(r) for r in known.findings]
    got = [x for x in rows if all(w in f"{x['name']} {x['sub']} {x['text']}".lower() for w in words)]
    got.sort(key=lambda x: (sum(w not in x["name"].lower() for w in words), x["name"].lower()))
    # a name that fits comes before a file that only sits in a folder with that name
    first = [x for x in got if all(w in x["name"].lower() for w in words)] if words else got
    rest = [x for x in got if x not in first]

    def row(x):
        return {"path": x["path"], "name": x["name"], "sub": x["sub"], "link": links.text_for(x["path"], x["name"])}
    head = [f for f in out if all(w in f["name"].lower() for w in words)]
    return [*head, *map(row, first), *(f for f in out if f not in head), *map(row, rest)][:limit]


# ---------- the text of Library books that are in a topic or linked, so Ask and Quote can use them

def _stamp(p):
    st = p.stat()
    return st.st_size, st.st_mtime_ns


def read_books():
    """Keeps the text of the Library documents that something here links to, and forgets the others."""
    from app import docs
    want = {t for ts in store.links().values() for t in ts if t.startswith("library:doc/")}
    known = {p: s for p, s in store.known().items() if p.startswith("library:")}
    books = Known().books if want else {}
    if books is None:
        return
    want = {r for r in want if good(r)}
    _renamed(want, known, books)
    for ref in want & set(books):
        try:
            stamp = _stamp(books[ref])
            if known.get(ref) == stamp:
                continue
            parts, state = docs.read_parts(books[ref], store.kind(ref))
        except OSError:
            continue
        store.put_book(ref, stamp, "\n\n".join(t for _, t in parts)[:BIG], "ok" if state == "ready" else state)
    for ref in set(known) - want:
        store.forget(ref, store.INDEX)


def _renamed(want, known, books):
    """A book renamed in the Library keeps its size and date. The links to it get the new name."""
    lost = {known[r]: r for r in want if r not in books and r in known}
    if not lost:
        return
    for ref, p in books.items():
        try:
            old = lost.get(_stamp(p)) if ref.startswith("library:doc/") else None
        except OSError:
            continue
        if not old:
            continue
        for src, targets in store.links().items():
            if old in targets and not src.startswith("library:"):
                try:
                    links._repoint(src, {old: (old, ref)}, links.Names([]))
                except (OSError, files.Bad, UnicodeDecodeError):
                    continue
        store.moved(old, ref, store.INDEX)
        want.discard(old)
        want.add(ref)
