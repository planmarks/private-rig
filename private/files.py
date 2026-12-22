"""Everything that touches private files. Every path is checked here."""
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from app import config

ROOT = config.WORKSPACE / "knowledge"
TRASH = ".trash"
# folders the page is built around; they cannot be moved or deleted
TOP = {"inbox": "Inbox", "me": "About me", "documents": "Documents", "essays": "Essays", "notes": "Notes",
       "topics": "Topics", "portfolio": "Portfolio", "business": "Companies", "work": "Work", "projects": "Projects"}
SPACES = {"inbox": ["inbox"], "personal": ["me", "documents", "essays", "notes", "topics"],
          "business": ["business", "portfolio", "work", "projects"]}
EDIT = {"md", "txt", "csv"}
MAX = 500_000_000
FREE = 2_000_000_000  # always leave this much disk space
_lock = threading.RLock()


class Bad(Exception):
    """Something the user should read."""


def name_ok(n):
    return bool(n) and len(n.encode()) <= 200 and not n.startswith(".") and n == n.strip() \
        and not re.search(r'[\x00-\x1f\x7f/\\]', n)


def locate(rel, exists=True) -> Path:
    """Turn a path from the page into a real path inside the private folder."""
    rel = str(rel or "")
    p = ROOT
    for part in rel.split("/") if rel else []:
        if not name_ok(part):
            raise Bad("That name is not allowed.")
        p = p / part
        if p.is_symlink() or getattr(p, "is_junction", lambda: False)():
            raise Bad("Links to other places are not opened.")
    if exists and not p.exists():
        raise Bad("That file or folder is gone. Reload the page.")
    if exists and not (p.is_dir() or p.is_file()):
        raise Bad("That is not a normal file.")
    return p


def rel(p: Path):
    return p.relative_to(ROOT).as_posix() if p != ROOT else ""


def _skip(e):
    return not name_ok(e.name) or e.is_symlink() or not (e.is_dir(follow_symlinks=False) or e.is_file(follow_symlinks=False))


def walk(top=""):
    """Every normal file as (path, stat). Hidden files and links are left out."""
    stack = [locate(top)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if _skip(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(Path(e.path))
                    else:
                        yield rel(Path(e.path)), Path(e.path).stat()
        except OSError:
            continue


def stats():
    """How many folders and files there are, and how much room the files take. Hidden ones and the trash are left out."""
    dirs = docs = used = 0
    stack = [ROOT]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if _skip(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        dirs += 1
                        stack.append(Path(e.path))
                    else:
                        docs += 1
                        used += e.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return {"folders": dirs, "files": docs, "bytes": used}


def folders():
    out, stack = [], [ROOT]
    while stack and len(out) < 3000:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if not _skip(e) and e.is_dir(follow_symlinks=False):
                        out.append(rel(Path(e.path)))
                        stack.append(Path(e.path))
        except OSError:
            continue
    return sorted(out, key=str.lower)


def listing(path):
    p = locate(path)
    if not p.is_dir():
        raise Bad("That is not a folder.")
    out = []
    with os.scandir(p) as it:
        for e in it:
            if _skip(e):
                continue
            st, folder = e.stat(follow_symlinks=False), e.is_dir(follow_symlinks=False)
            out.append({"name": e.name, "path": rel(Path(e.path)), "folder": folder,
                        "size": 0 if folder else st.st_size, "time": st.st_mtime,
                        "label": TOP.get(e.name, e.name) if not path else e.name, "fixed": not path and e.name in TOP})
    return sorted(out, key=lambda x: (not x["folder"], x["name"].lower()))


def free_name(folder: Path, name):
    """Never overwrite: 'plan.pdf' becomes 'plan (2).pdf'."""
    if not (folder / name).exists():
        return name
    stem, dot, ext = name.rpartition(".")
    stem, end = (stem, dot + ext) if stem else (name, "")
    for i in range(2, 1000):
        n = f"{stem} ({i}){end}"
        if not (folder / n).exists():
            return n
    raise Bad("There are too many files with this name.")


def _temp(folder: Path):
    return folder / f".tmp-{secrets.token_hex(8)}"


def open_new(p: Path):
    return os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                             | getattr(os, "O_NOFOLLOW", 0), 0o660), "wb")


def room(size=0):
    return shutil.disk_usage(ROOT).free - size > FREE


def put(tmp: Path, folder: Path, name):
    """Give a finished temporary file its real name."""
    with _lock:
        n = free_name(folder, name)
        os.rename(tmp, folder / n)
    return rel(folder / n)


def new_folder(path, name):
    parent = locate(path)
    if not name_ok(name):
        raise Bad("That name is not allowed.")
    with _lock:
        if (parent / name).exists():
            raise Bad("There is already something with that name.")
        (parent / name).mkdir()
    return rel(parent / name)


def new_note(path, name, text=""):
    parent = locate(path)
    if not name.lower().endswith((".md", ".txt")):
        name += ".md"
    if not name_ok(name) or not parent.is_dir():
        raise Bad("That name is not allowed.")
    tmp = _temp(parent)
    with open_new(tmp) as f:
        f.write(text.encode())
    return put(tmp, parent, name)


def save(path, raw):
    """Replace a file in one step, so a power cut cannot leave half a file."""
    p = locate(path)
    tmp = _temp(p.parent)
    try:
        with open_new(tmp) as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _movable(path):
    if not path or path in TOP:
        raise Bad("This main folder cannot be moved, renamed or deleted.")
    return locate(path)


def move(path, folder, name=None):
    """Move or rename. Returns the new path."""
    p, to = _movable(path), locate(folder)
    name = name or p.name
    if not to.is_dir() or not name_ok(name):
        raise Bad("That name is not allowed.")
    if p.is_dir() and (to == p or p in to.parents):
        raise Bad("A folder cannot go inside itself.")
    with _lock:
        if (to / name).exists() and not ((to / name) == p):
            raise Bad("There is already something with that name there.")
        os.rename(p, to / name)
    return rel(to / name)


def _trash():
    t = ROOT / TRASH
    if t.is_symlink():
        raise Bad("The trash folder is not safe to use.")
    t.mkdir(exist_ok=True)
    return t


def to_trash(path):
    p, i = _movable(path), secrets.token_hex(8)
    box = _trash() / i
    box.mkdir()
    try:
        os.rename(p, box / p.name)
    except OSError:
        box.rmdir()
        raise
    return i


def _box(i):
    if not re.fullmatch(r"[0-9a-f]{16}", i):
        raise Bad("That item is gone.")
    b = _trash() / i
    if b.is_symlink() or not b.is_dir():
        raise Bad("That item is gone.")
    return b


def restore(i, path):
    box = _box(i)
    parent, name = path.rpartition("/")[::2]
    folder = locate(parent, exists=False)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock:
        n = free_name(folder, name)
        os.rename(box / name, folder / n)
    box.rmdir()
    return rel(folder / n)


def purge(i):
    shutil.rmtree(_box(i))


def tidy():
    """Remove half-finished uploads older than a day."""
    for path in ["", *folders()]:
        try:
            for f in locate(path).glob(".tmp-*"):
                if re.fullmatch(r"\.tmp-[0-9a-f]{16}", f.name) and time.time() - f.lstat().st_mtime > 86400:
                    f.unlink()
        except (OSError, Bad):
            continue
