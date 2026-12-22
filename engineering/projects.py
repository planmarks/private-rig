"""Engineering projects: one ordinary folder each, so they open in any editor, a file manager or Claude Code.

Inside a project the program keeps its own things in .eng: the project card, the chat, the text read from sources and
earlier versions of the files it wrote. Deleted projects go to .trash first.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from app import config

META = ".eng"
KINDS = {"part": "Mechanical part", "enclosure": "Device enclosure", "device": "Electronic device", "other": "Other"}
EDIT = {"md", "txt", "csv", "json", "yaml", "yml", "toml", "ini", "cfg", "c", "h", "cpp", "hpp", "ino", "py", "s", "ld", "scad"}
READ = {"pdf", "docx", "odt", "epub", "txt", "md", "csv"}
IMAGES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
SMALL = 2_000_000  # biggest file that opens as text
BIG = 200_000_000  # biggest upload
MOST = 3000  # files listed in one project
_lock = threading.RLock()


class Bad(Exception):
    """Something the user should read."""


def root():
    return config.WORKSPACE / "engineering"


def trash():
    return root() / ".trash"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def kind(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def name_ok(n):
    return bool(n) and len(n) <= 120 and n == n.strip() and not n.startswith(".") and n not in (".", "..") \
        and not re.search(r"[\x00-\x1f/\\:*?\"<>|]", n)


def _no_links(p):
    """Every folder on the way, and the file, must be a real one: a link could lead out of the project."""
    r = root()
    for q in [p, *p.parents]:
        if q == r or r not in q.parents and q != r:
            break
        if q.is_symlink():
            raise Bad("Links are not followed here.")


def project_dir(name):
    if not name_ok(name):
        raise Bad("That project name is not allowed.")
    p = root() / name
    _no_links(p)
    if not (p / META / "project.json").is_file():
        raise Bad("That project is gone. Reload the page.")
    return p


def locate(project, path=""):
    """A file or folder inside a project. Paths use /, and nothing may start with a dot (.eng is the program's)."""
    base = project_dir(project)
    parts = [x for x in str(path).split("/")] if path else []
    if any(not name_ok(x) for x in parts):
        raise Bad("That path is not allowed.")
    p = base.joinpath(*parts)
    _no_links(p)
    return p


def card(name):
    try:
        d = json.loads((root() / name / META / "project.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_card(name, d):
    config.atomic_write(root() / name / META / "project.json", json.dumps(d, ensure_ascii=False, indent=1), 0o660)


def projects():
    out = []
    if not root().is_dir():
        return out
    for p in root().iterdir():
        if p.name.startswith(".") or p.is_symlink() or not p.is_dir() or not (p / META / "project.json").is_file():
            continue
        c = card(p.name)
        out.append({"name": p.name, "kind": c.get("kind", "other"), "created": c.get("created", 0),
                    "updated": max(c.get("updated", 0), p.stat().st_mtime), "description": str(c.get("description", ""))[:300]})
    return sorted(out, key=lambda x: -x["updated"])


def create(name, kind_, description):
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name_ok(name):
        raise Bad("Give the project a name without / \\ : * ? \" < > | and not starting with a dot.")
    if kind_ not in KINDS:
        raise Bad("Pick what kind of project it is.")
    if name.lower() in ("datasheets", "libraries"):
        raise Bad(f"That name is kept for the shared {name.title()} folder. Pick another.")
    with _lock:
        root().mkdir(parents=True, exist_ok=True)
        p = root() / name
        if p.exists():
            raise Bad("A project with this name already exists.")
        for d in (p / META / "texts", p / META / "versions", p / "sources"):
            d.mkdir(parents=True)
        now = time.time()
        _write_card(name, {"name": name, "kind": kind_, "description": str(description or "").strip()[:20_000], "created": now,
                           "updated": now, "written": {}})
    return name


def update_card(name, **changes):
    with _lock:
        project_dir(name)
        d = card(name)
        d.update(changes, updated=time.time())
        _write_card(name, d)
        return d


ORIGINS = ("obtained", "me", "ai")  # obtained, created by the owner, created by AI
MADE = ("kicad", "cad", "firmware", "art")  # folders the AI tools here write to


def origin(path, c):
    """Who made a file: what the owner chose, else what is known from where it came from."""
    chosen = c.get("origins") if isinstance(c.get("origins"), dict) else {}
    if chosen.get(path) in ORIGINS:
        return chosen[path]
    top = path.partition("/")[0]
    if top == "sources":
        return "obtained"
    return "ai" if top in MADE or path in (c.get("written") or {}) else "me"


def set_origin(project, path, value):
    if value not in ORIGINS:
        raise Bad("Choose Obtained, Created by me or Created by AI.")
    if not locate(project, path).is_file():
        raise Bad("That file is gone.")
    with _lock:
        c = card(project)
        update_card(project, origins={**(c.get("origins") or {}), path: value})


def tree(project):
    """Every file and folder, as [{path, folder, size, time, origin}], folders first."""
    base = project_dir(project)
    c = card(project)
    out = []
    for dirpath, dirs, names in os.walk(base):
        here = Path(dirpath)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (here / d).is_symlink())
        rel = here.relative_to(base).as_posix()
        for d in dirs:
            out.append({"path": f"{rel}/{d}".lstrip("./") if rel != "." else d, "folder": True, "size": 0, "time": 0})
        for n in sorted(names):
            f = here / n
            if n.startswith(".") or f.is_symlink():
                continue
            st = f.stat()
            out.append({"path": n if rel == "." else f"{rel}/{n}", "folder": False, "size": st.st_size, "time": st.st_mtime,
                        "origin": origin(n if rel == "." else f"{rel}/{n}", c)})
        if len(out) > MOST:
            break
    def order(x):  # folders first at each level, and what is in a folder right after it
        parts = x["path"].split("/")
        return [(i == len(parts) - 1 and not x["folder"], p.lower()) for i, p in enumerate(parts)]
    return sorted(out[:MOST], key=order)


def read(project, path):
    p = locate(project, path)
    if not p.is_file():
        raise Bad("That file is gone.")
    st, k = p.stat(), kind(p.name)
    out = {"path": path, "name": p.name, "size": st.st_size, "time": st.st_mtime, "kind": k, "text": None, "edit": False,
           "origin": origin(path, card(project))}
    if k in EDIT and st.st_size <= SMALL:
        raw = p.read_bytes()
        out.update(text=raw.decode("utf-8", "replace"), edit=True, hash=sha(raw))
    elif k in READ or k in IMAGES:
        t = source_text(project, path)
        out["text"] = t
    return out


def keep_version(project, path, raw):
    """A copy before the program or a save changes a file. The 10 newest stay."""
    d = project_dir(project) / META / "versions" / path.replace("/", "~")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{time.time():.3f}").write_bytes(raw)
    for old in sorted(d.iterdir())[:-10]:
        old.unlink(missing_ok=True)


def save(project, path, text, hash_=None):
    """Saves a text file. With a hash, the file must not have changed since it was opened."""
    p = locate(project, path)
    if kind(p.name) not in EDIT:
        raise Bad("Only text files (Markdown, CSV, code) can be written here.")
    data = str(text).replace("\r\n", "\n").encode("utf-8")
    if len(data) > SMALL:
        raise Bad("The file is too long.")
    with _lock:
        if p.exists():
            old = p.read_bytes()
            if hash_ is not None and sha(old) != hash_:
                raise Bad("This file changed somewhere else after you opened it. Copy your text, then open it again.")
            keep_version(project, path, old)
        elif hash_:
            raise Bad("This file was removed somewhere else.")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{secrets.token_hex(4)}")
        tmp.write_bytes(data)
        os.replace(tmp, p)
    update_card(project)
    return sha(data)


def remove_file(project, path):
    p = locate(project, path)
    if not p.is_file():
        raise Bad("That file is gone.")
    with _lock:
        keep_version(project, path, p.read_bytes()) if p.stat().st_size <= SMALL else None
        p.unlink()
        (project_dir(project) / META / "texts" / (path.replace("/", "~") + ".txt")).unlink(missing_ok=True)
        update_card(project, origins={k: v for k, v in (card(project).get("origins") or {}).items() if k != path})


def upload_target(project, name):
    """Where an uploaded source goes: sources/, with a new name if one is taken."""
    if not name_ok(name):
        raise Bad("That file name is not allowed.")
    k = kind(name)
    if k not in READ and k not in IMAGES:
        raise Bad("Add documents (.pdf, .docx, .odt, .epub, .txt, .md, .csv) or pictures (.png, .jpg, .webp).")
    d = locate(project, "sources")
    d.mkdir(exist_ok=True)
    p, n = d / name, 2
    while p.exists():
        stem, _, ext = name.rpartition(".")
        p, n = d / f"{stem} ({n}).{ext}", n + 1
    return p


# ---------- text of the sources: read once, kept in .eng/texts

def _text_file(project, path):
    return project_dir(project) / META / "texts" / (path.replace("/", "~") + ".txt")


def source_text(project, path):
    """The text read from a document, or a picture's description. None if it was not read yet."""
    f = _text_file(project, path)
    p = locate(project, path)
    try:
        if f.stat().st_mtime >= p.stat().st_mtime:
            return f.read_text(encoding="utf-8")
    except OSError:
        pass
    return None


def set_source_text(project, path, text):
    config.atomic_write(_text_file(project, path), str(text), 0o660)


def read_document(project, path):
    """Reads a document's text in a separate process (the Library's reader), and keeps it."""
    from app import docs
    p = locate(project, path)
    k = kind(p.name)
    if k in ("txt", "md", "csv"):
        text = p.read_bytes()[:SMALL].decode("utf-8", "replace")
    else:
        parts, state = docs.read_parts(p, k)
        text = "\n\n".join((f"[{place}]\n" if place else "") + t for place, t in parts) if parts else \
            {"locked": "(This document is locked with a password, so it could not be read.)",
             "empty": "(No text was found inside. It may be a scan.)"}.get(state, "(The text could not be read.)")
    set_source_text(project, path, text)
    return text


def unread_sources(project):
    out = []
    for x in tree(project):
        if not x["folder"] and x["path"].startswith("sources/") and (kind(x["path"]) in READ or kind(x["path"]) in IMAGES) \
                and source_text(project, x["path"]) is None:
            out.append(x["path"])
    return out


# ---------- deleting: to .trash first

def delete(name):
    with _lock:
        p = project_dir(name)
        trash().mkdir(parents=True, exist_ok=True)
        to = trash() / f"{name}~{int(time.time())}"
        os.replace(p, to)
    return to.name


def deleted():
    if not trash().is_dir():
        return []
    out = []
    for p in sorted(trash().iterdir(), key=lambda x: -x.stat().st_mtime):
        if p.is_dir() and not p.is_symlink() and "~" in p.name:
            out.append({"id": p.name, "name": p.name.rsplit("~", 1)[0], "time": p.stat().st_mtime})
    return out


def _trashed(i):
    if not re.fullmatch(r"[^/\\]{1,120}~\d{1,12}", i or "") or i.startswith("."):
        raise Bad("That project is not in the deleted list.")
    p = trash() / i
    if not p.is_dir() or p.is_symlink():
        raise Bad("That project is not in the deleted list.")
    return p


def restore(i):
    with _lock:
        p = _trashed(i)
        name = i.rsplit("~", 1)[0]
        if (root() / name).exists():
            raise Bad(f"A project called {name} exists now. Rename it first.")
        os.replace(p, root() / name)
    return name


def purge(i):
    with _lock:
        shutil.rmtree(_trashed(i))
