"""Search index, earlier versions and trash list. The index can always be rebuilt from the files."""
import hashlib
import re
import sqlite3
import subprocess
import sys
import threading
import time
import zlib
from contextlib import contextmanager
from pathlib import Path

from app import config

from . import files

PLAIN = {"md", "txt", "csv", "json", "yaml", "yml", "html", "htm", "xml", "log", "tex", "rtf"}
DOCS = {"pdf", "epub", "docx", "xlsx", "pptx", "odt", "ods", "odp"}
KEEP = 50  # versions per file
SMALL = 1_000_000  # biggest text file that gets versions
_scan = threading.Lock()
_wake = threading.Event()


@contextmanager
def db():
    c = sqlite3.connect(config.STATE / "private.db", timeout=30)
    try:
        c.execute("pragma secure_delete=on")
        with c:
            yield c
    finally:
        c.close()


def setup():
    with db() as c:
        c.execute("pragma journal_mode=wal")
        c.executescript("""
        create table if not exists files(path text primary key, size int, mtime int, state text);
        create virtual table if not exists docs using fts5(path unindexed, name, body, tokenize='unicode61 remove_diacritics 2');
        create table if not exists versions(id integer primary key, path text, time real, hash text, data blob);
        create index if not exists versions_path on versions(path);
        create table if not exists trash(id text primary key, path text, time real);
        """)


def kind(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


# ---------- versions

def keep(path, raw):
    """Remember this content of a text file, unless it is the newest one already."""
    if len(raw) > SMALL:
        return
    h = sha(raw)
    with db() as c:
        last = c.execute("select hash from versions where path=? order by id desc limit 1", (path,)).fetchone()
        if last and last[0] == h:
            return
        c.execute("insert into versions(path,time,hash,data) values(?,?,?,?)", (path, time.time(), h, zlib.compress(raw)))
        c.execute("delete from versions where path=? and id not in "
                  "(select id from versions where path=? order by id desc limit ?)", (path, path, KEEP))


def versions(path):
    with db() as c:
        return [{"id": i, "time": t, "size": len(zlib.decompress(d))}
                for i, t, d in c.execute("select id,time,data from versions where path=? order by id desc", (path,))]


def version(path, i):
    with db() as c:
        r = c.execute("select data from versions where path=? and id=?", (path, i)).fetchone()
    return zlib.decompress(r[0]) if r else None


def _under(path):
    return "(path=? or substr(path,1,?)=?)", (path, len(path) + 1, path + "/")


def moved(old, new, tables=("files", "docs", "versions")):
    """A file or folder has a new place."""
    cond, args = _under(old)
    with db() as c:
        for t in tables:
            c.execute(f"update {t} set path=?||substr(path,?) where {cond}", (new, len(old) + 1, *args))


def forget(path, tables):
    cond, args = _under(path)
    with db() as c:
        for t in tables:
            c.execute(f"delete from {t} where {cond}", args)


# ---------- index

def _text(p: Path, ext):
    """Returns (text, state)."""
    if ext in PLAIN:
        with open(p, "rb") as f:
            raw = f.read(2_000_000)
        t = raw.decode("utf-8", "replace")
        if ext in ("html", "htm", "xml"):
            t = re.sub(r"<[^>]*>", " ", t)
        return t, "ok"
    if ext in DOCS:
        try:
            r = subprocess.run([sys.executable, "-m", "app.extract", str(p)], capture_output=True, timeout=90,
                               cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return "", "failed"
        t = r.stdout.decode("utf-8", "replace")
        return (t, "ok" if t.strip() else "empty") if r.returncode == 0 else ("", "failed")
    return "", "name"


def index(path):
    """Read one file into the index."""
    p = files.locate(path)
    st = p.stat()
    ext, raw = kind(p.name), None
    try:
        body, state = _text(p, ext)
        if ext in files.EDIT and st.st_size <= SMALL:
            raw = p.read_bytes()
    except OSError:
        body, state = "", "denied"
    with _scan:  # reading may take long, so only the last step waits for moves and deletes
        now = files.locate(path).stat()
        if (now.st_size, now.st_mtime_ns) != (st.st_size, st.st_mtime_ns):
            return  # changed while reading; the next round picks it up
        if state == "ok" and raw is not None:
            keep(path, raw)
        with db() as c:
            c.execute("delete from docs where path=?", (path,))
            c.execute("insert into docs(path,name,body) values(?,?,?)", (path, path.replace("/", " "), body[:1_000_000]))
            c.execute("insert or replace into files values(?,?,?,?)", (path, st.st_size, st.st_mtime_ns, state))


def scan():
    """Find files that are new, changed or gone, also when they changed outside this program."""
    with db() as c:
        known = {p: (s, m) for p, s, m in c.execute("select path,size,mtime from files")}
    seen = set()
    for path, st in files.walk():
        seen.add(path)
        if known.get(path) != (st.st_size, st.st_mtime_ns):
            try:
                index(path)
            except (OSError, files.Bad, sqlite3.Error):
                continue
    for path in set(known) - seen:
        with _scan:
            try:
                files.locate(path)
            except files.Bad:
                forget(path, ("files", "docs"))


def forever():
    while True:
        try:
            scan()
            files.tidy()
        except Exception as e:  # the watcher must survive one bad file
            print("scan:", type(e).__name__, file=sys.stderr)
        _wake.wait(60)
        _wake.clear()


def wake():
    _wake.set()


def state(path):
    with db() as c:
        r = c.execute("select state from files where path=?", (path,)).fetchone()
    return r[0] if r else "waiting"


def body(path):
    with db() as c:
        r = c.execute("select body from docs where path=?", (path,)).fetchone()
    return r[0] if r else ""


def _in(tops):
    """Anything inside these top folders."""
    if not tops:
        return "", []
    return " and (" + " or ".join("substr(path,1,?)=?" for _ in tops) + ")", [x for t in tops for x in (len(t) + 1, t + "/")]


def passages_from(words, tops, limit=25):
    """The files that match any of the words best, as (path, text)."""
    if not words:
        return []
    cond, args = _in(tops)
    with db() as c:
        return c.execute("select path, substr(body,1,300000) from docs where docs match ?" + cond
                         + " order by bm25(docs,0,4,1) limit ?", (" OR ".join(f'"{w}"*' for w in words), *args, limit)).fetchall()


def named(tops, names):
    """Notes with one of these names, in the chosen folders."""
    cond, args = _in(tops)
    with db() as c:
        rows = c.execute("select path, substr(body,1,5000) from docs where path like '%.md'" + cond, args).fetchall()
    return [(p, b) for p, b in rows if p.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() in names]


def unread(tops):
    """How many files have text that could not be read."""
    cond, args = _in(tops)
    with db() as c:
        return c.execute("select count(*) from files where state != 'ok'" + cond, args).fetchone()[0]


def search(text, tops=None, limit=40):
    words = re.findall(r"\w+", text)[:10]
    if not words:
        return []
    q = " ".join(f'"{w}"*' for w in words)
    cond, args = _in(tops)
    with db() as c:
        rows = c.execute("select path, snippet(docs,2,char(2),char(3),' … ',24) from docs where docs match ?"
                         + cond + " order by bm25(docs,0,6,1) limit ?", (q, *args, limit)).fetchall()
    return [{"path": p, "snippet": re.sub(r"\s+", " ", s or "")[:400]} for p, s in rows]


# ---------- trash list

def trash_add(i, path):
    with db() as c:
        c.execute("insert into trash values(?,?,?)", (i, path, time.time()))


def trash_list():
    with db() as c:
        return [{"id": i, "path": p, "time": t} for i, p, t in c.execute("select id,path,time from trash order by time desc")]


def trash_path(i):
    with db() as c:
        r = c.execute("select path from trash where id=?", (i,)).fetchone()
    return r[0] if r else None


def trash_remove(i):
    with db() as c:
        c.execute("delete from trash where id=?", (i,))
