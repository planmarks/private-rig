"""Documents in the offline library: files the user added, and documents packed inside ZIM files.

Their text is split into short passages in a search index. The index can always be rebuilt from the files.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from . import config
from .netguard import FetchError

KINDS = {"pdf", "epub", "docx", "odt", "txt", "md"}
MIMES = {"application/pdf": "pdf", "application/epub+zip": "epub",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx"}
PASSAGE = 1400  # letters
MOST = 3000  # documents read from one ZIM file
BIG = 200_000_000  # biggest document inside a ZIM file
_wake = threading.Event()
_scan = threading.Lock()
STOP = set("""a about all also am an and any are as at be been but by can could did do does for from had has have he her his how i if in
into is it its just like make me more my of on or our out she should so some than that the their them then there these they this those to
up us was we were what when where which who whom whose why will with would you your tell explain describe say says said show give find
please according article articles book books document documents file files pdf epub wikipedia library libraries offline downloaded
summarise summarize summary summaries sum short briefly information info know page pages chapter text see
kas mis kes kus kuidas miks millal on ja ning või et see ma sa ta""".split())


def fold(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))


def stem(w):
    """Crude, but the same for English and Estonian: compare the start of a word."""
    return (w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)[:7]


def words(text):
    """The words that carry meaning, in order."""
    return list(dict.fromkeys(w for w in re.findall(r"[^\W_]+", fold(text)) if w not in STOP and (len(w) > 1 or w.isdigit())))


def stems(text):
    return {stem(w) for w in words(text)}


def folder():
    return config.LIBRARY / "documents"


@contextmanager
def db():
    c = sqlite3.connect(config.STATE / "library.db", timeout=60)
    try:
        c.executescript("""
        create table if not exists files(key text primary key, stamp text, title text, state text, parts int);
        create table if not exists zims(book text primary key, stamp text);
        create table if not exists origins(key text primary key, value text);
        create table if not exists tags(key text, tag text, primary key(key, tag));
        create virtual table if not exists passages using fts5(doc unindexed, n unindexed, place unindexed, title, body,
            tokenize='porter unicode61 remove_diacritics 2');
        """)
        with c:
            yield c
    finally:
        c.close()


# ---------- reading

def title_of(name):
    return re.sub(r"[\s_]+", " ", Path(name).stem).strip()[:150] or name


def read_parts(path, kind):
    """Read a document in a separate process. Returns ([(place, text)], state)."""
    try:
        r = subprocess.run([sys.executable, "-m", "app.extract", str(path), "--parts", kind], capture_output=True, timeout=1300,
                           cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return [], "failed"
    if r.returncode:
        return [], "locked" if r.returncode == 3 else "failed"
    try:
        parts = [(str(p), str(t)) for p, t in json.loads(r.stdout)]
    except ValueError:
        return [], "failed"
    return parts, "ready" if sum(len(t.strip()) for _, t in parts) > 20 else "empty"


def split(text):
    """Pieces of whole paragraphs or sentences."""
    out, now = [], ""
    for para in re.split(r"\n+", text):
        for s in re.split(r"(?<=[.!?;])\s+", para.strip()) if len(para) > PASSAGE // 2 else [para.strip()]:
            while len(s) > PASSAGE:
                cut = s.rfind(" ", PASSAGE // 2, PASSAGE)
                cut = cut if cut > 0 else PASSAGE
                if now.strip():
                    out.append(now)
                out.append(s[:cut])
                now, s = "", s[cut:].strip()
            if len(now) + len(s) > PASSAGE and now.strip():
                out.append(now)
                now = ""
            now += s + " "
        now = now.rstrip() + "\n"
    if now.strip():
        out.append(now)
    return [x.strip() for x in out if x.strip()]


def _save(key, stamp, title, parts, state):
    rows = [(place, x) for place, t in parts for x in split(t)]
    with db() as c:
        if c.execute("select 1 from files where key=?", (key,)).fetchone():
            c.execute("delete from passages where doc=?", (key,))
        c.executemany("insert into passages(doc,n,place,title,body) values(?,?,?,?,?)",
                      [(key, n, place, title, x) for n, (place, x) in enumerate(rows)])
        c.execute("insert or replace into files values(?,?,?,?,?)", (key, stamp, title, state, len(rows)))


def _walk():
    """The user's own documents, as {name: path}. Links are not followed."""
    out = {}
    for d, dirs, names in os.walk(folder()):
        dirs[:] = [x for x in dirs if not x.startswith(".") and not (Path(d) / x).is_symlink()]
        for n in names:
            p = Path(d) / n
            if p.suffix[1:].lower() in KINDS and not n.startswith(".") and not p.is_symlink() and p.is_file():
                out[p.relative_to(folder()).as_posix()] = p
    return out


def _stamp(p):
    st = p.stat()
    return f"{st.st_size}-{st.st_mtime_ns}"


def _zim_stamp(p):
    return "2-" + _stamp(p)  # a new number makes older indexes read the file again


def scan():
    """Read what is new or changed, and forget what is gone."""
    with _scan:
        with db() as c:
            known = dict(c.execute("select key,stamp from files"))
            zims = dict(c.execute("select book,stamp from zims"))
        mine = _walk()
        gone = [k for k in known if k.startswith("doc:") and k[4:] not in mine]
        for name, p in mine.items():
            try:
                stamp = _stamp(p)
                if known.get("doc:" + name) != stamp:
                    parts, state = read_parts(p, p.suffix[1:].lower())
                    if p.exists():
                        _save("doc:" + name, stamp, title_of(name), parts, state)
            except (OSError, sqlite3.Error) as e:
                print("document:", type(e).__name__, file=sys.stderr)
        from . import wiki
        books = {p.name: p for p in config.LIBRARY.glob("*.zim") if p.is_file() and not p.is_symlink()}
        for book in set(zims) | {k[4:].split("/", 1)[0] for k in known if k.startswith("zim:")}:
            if book not in books or (book in zims and zims[book] != _zim_stamp(books[book])):
                pre = f"zim:{book}/"
                with db() as c:
                    c.execute("delete from passages where substr(doc,1,?)=?", (len(pre), pre))
                    c.execute("delete from files where substr(key,1,?)=?", (len(pre), pre))
                    c.execute("delete from zims where book=?", (book,))
                known = {k: v for k, v in known.items() if not k.startswith(pre)}
                zims.pop(book, None)
        with db() as c:
            for k in gone:
                c.execute("delete from passages where doc=?", (k,))
                c.execute("delete from files where key=?", (k,))
                c.execute("delete from tags where key=?", (k,))
                known.pop(k, None)
            for (k,) in c.execute("select distinct key from tags where key like 'zim:%'").fetchall():
                if k[4:] not in books:
                    c.execute("delete from tags where key=?", (k,))
        _tag_cache.clear()
        for book, p in books.items():
            if book not in zims and wiki.books().get(book):
                stamp = _zim_stamp(p)
                _read_zim(book, stamp, known)
                with db() as c:
                    c.execute("insert or replace into zims values(?,?)", (book, stamp))


def _read_zim(book, stamp, known):
    from . import wiki
    for path, title, kind in wiki.documents(book, MOST):
        key = f"zim:{book}/{path}"
        if known.get(key) == stamp:
            continue
        if kind == "page":
            a = wiki.article(book, path)
            if a:
                _save(key, stamp, a["title"], [("", a["text"])], "page")
            continue
        raw = wiki.raw(book, path, BIG)
        if raw is None:
            continue
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ("a." + kind)
            f.write_bytes(raw)
            parts, state = read_parts(f, kind)
        _save(key, stamp, title or title_of(path), parts, state)


def forever():
    for d in (config.LIBRARY, folder()):
        for p in d.glob(".up-*"):  # uploads cut off by a restart
            p.unlink(missing_ok=True)
    while True:
        try:
            scan()
        except Exception as e:  # one bad file must not stop the rest
            print("library scan:", type(e).__name__, file=sys.stderr)
        _wake.wait(60)
        _wake.clear()


def wake():
    _wake.set()


# ---------- list, add, remove

def listed():
    with db() as c:
        known = {k[4:]: (stamp, s, n) for k, stamp, s, n in c.execute("select key,stamp,state,parts from files where key like 'doc:%'")}
    out, tags, who = [], all_tags(), origins()
    for name, p in sorted(_walk().items(), key=lambda x: x[0].lower()):
        try:
            stamp, state, n = known.get(name, ("", "waiting", 0))
            st = p.stat()
            out.append({"name": name, "size": st.st_size, "time": st.st_mtime, "state": state if stamp == _stamp(p) else "waiting", "parts": n,
                        "kind": p.suffix[1:].lower(), "tags": tags.get("doc:" + name, []), "origin": who.get("doc:" + name, "obtained")})
        except OSError:
            continue
    return out


def inside():
    """How many documents were read from each ZIM file."""
    out = {}
    with db() as c:
        for (k,) in c.execute("select key from files where key like 'zim:%' and state='ready'"):
            b = k[4:].split("/", 1)[0]
            out[b] = out.get(b, 0) + 1
    return out


def titles():
    """[(key, title)] of everything that could be read."""
    with db() as c:
        return c.execute("select key,title from files where state='ready' order by key").fetchall()


def name_ok(name):
    return bool(name) and name == name.strip() and len(name.encode()) <= 200 and not name.startswith(".") \
        and not re.search(r'[\x00-\x1f/\\:*?"<>|]', name) and "." in name and name.rsplit(".", 1)[-1].lower() in KINDS | {"zim"}


def target(name):
    """Where an added file goes."""
    if not name_ok(name):
        raise FetchError("This kind of file or name cannot be used. Use .pdf, .epub, .docx, .odt, .txt, .md or .zim.")
    d = folder()
    if name.lower().endswith(".zim"):
        d, name = config.LIBRARY, name[:-4] + ".zim"
    d.mkdir(parents=True, exist_ok=True)
    if (d / name).exists():
        raise FetchError(f"{name} is already in the library. Remove it first.")
    return d / name


def room(size, name):
    spare = 10 * 10**9 if name.lower().endswith(".zim") else 2 * 10**9
    return size + spare < shutil.disk_usage(config.LIBRARY).free


def remove(name):
    p = _walk().get(name)
    if not p:
        raise FetchError("That document is not in the library.")
    p.unlink(missing_ok=True)
    with db() as c:
        c.execute("delete from passages where doc=?", ("doc:" + name,))
        c.execute("delete from files where key=?", ("doc:" + name,))
        c.execute("delete from tags where key=?", ("doc:" + name,))
        c.execute("delete from origins where key=?", ("doc:" + name,))
    _tag_cache.clear()


def rename(name, new):
    """Give a document a new name in the same folder. What was read from it, and its tags, stay."""
    with _scan:
        p = _walk().get(name)
        if not p:
            raise FetchError("That document is not in the library.")
        new = new.strip()
        if not name_ok(new) or new.lower().endswith(".zim"):
            raise FetchError("This name cannot be used. Keep the ending, such as .pdf, and leave out / \\ : * ? \" < > |")
        if Path(new).suffix.lower() != p.suffix.lower():
            raise FetchError(f"Keep the ending {p.suffix}.")
        to = p.with_name(new)
        if to.exists() and to.name.lower() != p.name.lower():
            raise FetchError(f"{new} is already in the library.")
        os.rename(p, to)
        old, key = "doc:" + name, "doc:" + to.relative_to(folder()).as_posix()
        with db() as c:
            c.execute("update passages set doc=?, title=? where doc=?", (key, title_of(to.name), old))
            c.execute("update files set key=?, title=? where key=?", (key, title_of(to.name), old))
            c.execute("update or replace tags set key=? where key=?", (key, old))
            c.execute("update or replace origins set key=? where key=?", (key, old))
        _tag_cache.clear()
        return key[4:]


def cover(name):
    """(bytes, type) of the document's own picture, or None. Kept, so each file is opened once."""
    p = _walk().get(name)
    if not p:
        return None
    keep = config.STATE / "covers"
    key = hashlib.sha1(f"{name}|{_stamp(p)}".encode()).hexdigest()
    for f in keep.glob(key + ".*"):
        b = f.read_bytes()
        return (b, "image/png" if f.suffix == ".png" else "image/jpeg") if b else None
    b = b""
    try:
        r = subprocess.run([sys.executable, "-m", "app.extract", str(p), "--cover", p.suffix[1:].lower()], capture_output=True, timeout=60,
                           cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL)
        b = r.stdout if not r.returncode else b""
    except subprocess.TimeoutExpired:
        pass
    png = b[:4] == b"\x89PNG"
    keep.mkdir(parents=True, exist_ok=True)
    (keep / (key + (".png" if png else ".jpg" if b else ".none"))).write_bytes(b)
    return (b, "image/png" if png else "image/jpeg") if b else None


def text_of(name):
    """The text read from a document, for reading on the page."""
    key = "doc:" + name
    with db() as c:
        row = c.execute("select title,state from files where key=?", (key,)).fetchone()
        rows = c.execute("select place,body from passages where doc=? order by n", (key,)).fetchall()
    if not row:
        return None
    out, last = [], None
    for place, body in rows:
        out.append(("\n" + place + "\n" if place and place != last else "") + body)
        last = place
    return {"title": row[0], "state": row[1], "text": "\n\n".join(out).strip()}


# ---------- origins: obtained, created by the user ("me"), or created by AI. Not set: obtained

ORIGINS = ("obtained", "me", "ai")


def origins():
    with db() as c:
        return dict(c.execute("select key,value from origins").fetchall())


def set_origin(name, value):
    if value not in ORIGINS:
        raise FetchError("Choose Obtained, Created by me or Created by AI.")
    if name not in _walk():
        raise FetchError("That document is not in the library.")
    with db() as c:
        c.execute("insert or replace into origins values(?,?)", ("doc:" + name, value))


# ---------- tags: words the user gives a file, such as 'recipe' or 'manual', so the right files are found first
# A document's tags are under 'doc:<name>', a ZIM file's under 'zim:<file>'.

TAG_MOST = 12


def clean_tags(tags):
    out = []
    for t in tags:
        t = " ".join(re.sub(r"[^\w\s-]", " ", str(t).lower()).split())[:30].strip(" -")
        if t and t not in out:
            out.append(t)
    return out[:TAG_MOST]


def set_tags(key, tags):
    tags = clean_tags(tags)
    with db() as c:
        c.execute("delete from tags where key=?", (key,))
        c.executemany("insert into tags values(?,?)", [(key, t) for t in tags])
    _tag_cache.clear()
    return tags


_tag_cache: dict = {}


def all_tags():
    """{key: [tags]}. Read often while searching, so it is kept for a moment."""
    import time
    if _tag_cache.get("time", 0) > time.time() - 3:
        return _tag_cache["map"]
    with db() as c:
        rows = c.execute("select key,tag from tags order by tag").fetchall()
    m = {}
    for k, t in rows:
        m.setdefault(k, []).append(t)
    _tag_cache.update(time=time.time(), map=m)
    return m


def tag_names():
    """Every tag once, with how many files have it."""
    n = {}
    for ts in all_tags().values():
        for t in ts:
            n[t] = n.get(t, 0) + 1
    return dict(sorted(n.items()))


def owner(key):
    """The key that tags are kept under: 'zim:book/path' belongs to 'zim:book'."""
    return key if key.startswith("doc:") else "zim:" + key[4:].split("/", 1)[0]


def has_tag(key, tag):
    return tag in all_tags().get(owner(key), [])


def tagged(text):
    """{key: [tags]} of files with a tag that the text names, such as 'recipe' in 'a recipe for soup'."""
    have = {stem(w) for w in re.findall(r"[^\W_]+", fold(text))}
    out = {}
    for key, ts in all_tags().items():
        hit = [t for t in ts if (s := {stem(w) for w in re.findall(r"[^\W_]+", fold(t))}) and s <= have]
        if hit:
            out[key] = hit
    return out


# ---------- finding

def search(ws, limit=16, within=()):
    """The passages that match any of the words best. 'within' keeps only these keys; 'zim:book' means all of that file."""
    ws = [w for w in ws if w][:24]
    if not ws:
        return []
    where, args = "", []
    if within:
        parts = []
        for k in list(within)[:200]:
            if k.startswith("zim:") and "/" not in k:
                parts.append("substr(doc,1,?)=?")
                args += [len(k) + 1, k + "/"]
            else:
                parts.append("doc=?")
                args.append(k)
        where = " and (" + " or ".join(parts) + ")"
    with db() as c:
        return c.execute("select doc,n,place,title,body from passages where passages match ?" + where
                         + " order by bm25(passages,0,0,0,2,1) limit ?", (" OR ".join(f'"{w}"*' for w in ws), *args, limit)).fetchall()


def whole(key):
    """All text of one document, as pieces."""
    with db() as c:
        return [b for (b,) in c.execute("select body from passages where doc=? order by n", (key,))]


def around(path):
    """The place an answer came from, with the text before and after it."""
    key, _, n = path.rpartition("#")
    if not n.isdigit() or len(n) > 9:
        return None
    n = int(n)
    with db() as c:
        rows = c.execute("select n,place,title,body from passages where doc=? and n between ? and ? order by n", (key, n - 4, n + 8)).fetchall()
    if not rows:
        return None
    out, last = [], None
    for _, place, _, body in rows:
        out.append(("\n" + place + "\n" if place and place != last else "") + body)
        last = place
    return {"title": rows[0][2], "text": "\n\n".join(out).strip()}


def label(key):
    from . import library
    if key.startswith("doc:"):
        return "Your document: " + key[4:]
    return library.describe(key[4:].split("/", 1)[0])


def named(text, least=2):
    """The document whose title the text names, or None."""
    want, best = stems(text), None
    for key, title in titles():
        have = stems(title)
        hit = len(want & have)
        if hit >= least and hit / max(1, len(have)) >= 0.6 or hit and least == 1 and want <= have:
            if not best or (hit, -len(have)) > best[0]:
                best = ((hit, -len(have)), key, title)
    return best and best[1:]
