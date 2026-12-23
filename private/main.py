"""My Space: the web server for private files. The system blocks this program from the internet."""
import json
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import auth, config

from . import ask, files, links, origins, store
from .business_api import api
from .documents_api import api as documents_api
from .incognito_api import api as incognito_api
from .health_api import api as health_api
from .home_api import api as home_api
from .notes_api import api as notes_api
from .maps_api import api as maps_api
from .market_api import api as market_api
from .notify_api import api as notify_api
from .topics_api import api as topics_api

auth.AGE = 12 * 3600
HERE = Path(__file__).resolve().parent
PAGES = {"": HERE / "web/index.html", "space.js": HERE / "web/space.js", "space.css": HERE / "web/space.css",
         "business.js": HERE / "web/business.js", "contacts.js": HERE / "web/contacts.js", "calendar.js": HERE / "web/calendar.js", "todo.js": HERE / "web/todo.js", "reminders.js": HERE / "web/reminders.js", "market.js": HERE / "web/market.js", "health.js": HERE / "web/health.js", "maps.js": HERE / "web/maps.js", "bell.js": HERE / "web/bell.js", "bell": HERE / "web/bell.html", "today": HERE / "web/today.html", "today.js": HERE / "web/today.js", "models": HERE / "web/models.html", "models.js": HERE / "web/models.js", "incognito.js": HERE / "web/incognito.js", "dossier.js": HERE / "web/dossier.js", "household.js": HERE / "web/household.js", "letters.js": HERE / "web/letters.js", "mailbox.js": HERE / "web/mailbox.js", "company.js": HERE / "web/company.js", "delist.js": HERE / "web/delist.js", "newsletters.js": HERE / "web/newsletters.js", "documents.js": HERE / "web/documents.js", "home.js": HERE / "web/home.js", "notes.js": HERE / "web/notes.js", "topics.js": HERE / "web/topics.js", "topicmap.js": HERE / "web/topicmap.js", "links.js": HERE / "web/links.js", "tag": HERE / "web/tag.html", "tag.js": HERE / "web/tag.js", "embed": HERE / "web/index.html",
         "style.css": HERE.parent / "web/style.css"}
HOSTS = {"localhost", "127.0.0.1"}
# files that arrive as they are; the rest must be JSON
RAW = re.compile(r"/api/upload|/api/contacts/read|/api/events/read|/api/market/read|/api/health/upload|/api/company/[0-9a-f]{12}/(logo|clients/read)")


@asynccontextmanager
async def start(_):
    store.setup()
    threading.Thread(target=store.forever, daemon=True).start()
    from . import household, incognito
    threading.Thread(target=incognito.forever, daemon=True).start()
    threading.Thread(target=household.forever, daemon=True).start()
    yield

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=start)


def token(req):
    return req.headers.get("authorization", "").removeprefix("Bearer ")


@app.middleware("http")
async def guard(req: Request, call_next):
    host = (urlsplit("//" + req.headers.get("host", "")).hostname or "")
    if host not in HOSTS:
        return JSONResponse({"detail": "Open this page on the computer at http://localhost:8081"}, 403)
    if req.method not in ("GET", "HEAD", "POST"):
        return JSONResponse({"detail": "Not allowed"}, 405)
    path = req.url.path
    if path.startswith("/api/"):
        # the key travels in a header, not a cookie, so the chat program can never receive it
        if path == "/api/engineering/find":  # Engineering, with its own key: see engineering_find below
            if not _engineering_ok(req):
                return JSONResponse({"detail": "Not allowed"}, 403)
        elif path == "/api/desktop":  # the desktop notifier, with its own key: titles of what is due, nothing else
            from app import desktop
            if not desktop.allowed(req.headers.get("x-notify-key", "")):
                return JSONResponse({"detail": "Not allowed"}, 403)
        elif path != "/api/login" and not auth.valid(token(req)):
            return JSONResponse({"detail": "Please log in"}, 401)
        if req.method == "POST" and not RAW.fullmatch(path):
            size = req.headers.get("content-length", "")
            if not size.isdigit() or int(size) > 3_000_000:
                return JSONResponse({"detail": "Too long"}, 413)
            if not req.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"detail": "JSON only"}, 415)
    r = await call_next(req)
    # the chat page may show the Ask window in a frame. The browser keeps the chat page from reading inside it.
    frame = "http://localhost:8080 http://127.0.0.1:8080" if path in ("/embed", "/bell", "/today", "/models") else "'none'"
    if path == "/tag":  # the topics of a Library book or an Engineering project, chosen on those pages
        frame = " ".join(f"http://{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (8080, 8083))
    r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; worker-src 'self'; "
                                            f"img-src blob: data:; base-uri 'none'; form-action 'none'; frame-ancestors {frame}")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(files.Bad)
async def bad(_, e):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(PermissionError)
async def denied(_, e):
    return JSONResponse({"detail": "This program may not open or change that. Run the installer again to fix file permissions."}, 403)


@app.exception_handler(OSError)
async def broken(_, e):
    return JSONResponse({"detail": f"The disk refused: {e.strerror or type(e).__name__}"}, 500)


# ---------- Engineering (port 8083) may search a few folders, with a key only the two programs know

ENGINEERING = {"documents", "projects", "work", "notes", "portfolio"}


def engineering_key():
    import os
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "engineering-key").is_file():
        return (Path(d) / "engineering-key").read_text().strip()
    return os.environ.get("LOCALAI_ENGINEERING_KEY", "")


def _engineering_ok(req):
    import hmac
    k = engineering_key()
    return len(k) >= 32 and hmac.compare_digest(req.headers.get("x-engineering-key", ""), k)


class EngFind(BaseModel):
    q: str = Field(min_length=1, max_length=500)
    folders: list[str] = Field(max_length=10)


@app.post("/api/engineering/find")
def engineering_find(b: EngFind):
    """Passages for Engineering's AI, only from the folders it may read. Never About me, Companies, Inbox or Essays."""
    tops = sorted(set(b.folders) & ENGINEERING)
    if not tops:
        return []
    return [{"path": x["path"], "text": x["text"]} for x in ask.find(b.q, [], "", 6000, tops)]


class Login(BaseModel):
    password: str = Field(max_length=500)


@app.post("/api/login")
def login(b: Login, req: Request):
    try:
        t = auth.login(b.password, req.client.host)
    except PermissionError:
        raise HTTPException(429, "Too many wrong tries. Wait 5 minutes.")
    if not t:
        raise HTTPException(401, "Wrong password")
    return {"token": t}


@app.post("/api/logout")
def logout(req: Request):
    from . import vault
    auth.logout(token(req))
    vault.lock()
    return {"ok": True}


@app.get("/api/list")
def list_(path: str = "", space: str = ""):
    if space in files.SPACES and not path:
        tops = files.SPACES[space]
        if len(tops) == 1:
            return _with_origin(files.listing(tops[0]))
        return [x for x in files.listing("") if x["name"] in tops]
    return _with_origin(files.listing(path))


def _with_origin(rows):
    known = store.origins()
    for x in rows:
        if not x["folder"]:
            x["origin"] = origins.of(x["path"], known)["value"]
    return rows


@app.get("/api/stats")
def stats():
    return files.stats()


@app.get("/api/folders")
def folders():
    return files.folders()


@app.get("/api/origin/files")
def by_origin(value: str, path: str = "", space: str = ""):
    """Every file with this origin in a folder or a part of My Space, newest first."""
    if value not in origins.NAMES:
        raise files.Bad("Choose Obtained, Created by me or Created by AI.")
    tops = [path] if path else files.SPACES.get(space, [""])
    known, out = store.origins(), []
    for top in tops:
        if files.locate(top, exists=False).is_dir():
            out += [(p, st) for p, st in files.walk(top) if origins.of(p, known)["value"] == value]
    out.sort(key=lambda x: -x[1].st_mtime)
    return [{"path": p, "name": p.rsplit("/", 1)[-1], "folder": False, "size": st.st_size, "time": st.st_mtime, "origin": value} for p, st in out[:500]]


@app.get("/api/search")
def search(q: str, space: str = "", origin: str = ""):
    out, known = [], store.origins()
    for r in store.search(q[:200], files.SPACES.get(space), 400 if origin else 40):
        try:
            st = files.locate(r["path"]).stat()
        except (files.Bad, OSError):
            continue  # removed a moment ago
        if origin and origins.of(r["path"], known)["value"] != origin:
            continue
        out.append({**r, "name": r["path"].rsplit("/", 1)[-1], "folder": False, "size": st.st_size, "time": st.st_mtime,
                    "origin": origins.of(r["path"], known)["value"]})
    return out


@app.post("/api/upload")
async def upload(req: Request, dir: str, name: str):
    folder = files.locate(dir)
    if not folder.is_dir() or not files.name_ok(name):
        raise files.Bad("That file name is not allowed.")
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > files.MAX:
        raise HTTPException(413, "Files can be up to 500 MB.")
    if not files.room(int(size)):
        raise HTTPException(507, "The disk is almost full.")
    tmp, got = files._temp(folder), 0
    try:
        with files.open_new(tmp) as f:
            async for chunk in req.stream():
                got += len(chunk)
                if got > int(size):
                    raise HTTPException(413, "The file is bigger than it said.")
                await run_in_threadpool(f.write, chunk)
        if got != int(size):
            raise HTTPException(400, "The upload stopped early. Try again.")
        path = await run_in_threadpool(files.put, tmp, folder, name)
    finally:
        tmp.unlink(missing_ok=True)
    origins.mark(path, "obtained", sure=False)  # until you say it is yours
    store.wake()
    return {"path": path}


def _file(path):
    p = files.locate(path)
    if not p.is_file():
        raise files.Bad("That is a folder.")
    return p


@app.get("/api/file")
def file(path: str):
    """What the preview shows."""
    p = _file(path)
    st, ext = p.stat(), store.kind(p.name)
    out = {"path": path, "name": p.name, "size": st.st_size, "time": st.st_mtime, "kind": ext, "edit": False, "text": "",
           "origin": origins.of(path), "state": store.state(path)}
    if ext in store.PLAIN and st.st_size <= store.SMALL:
        raw = p.read_bytes()
        out["state"] = "ok"
        try:
            out["text"], out["edit"] = raw.decode("utf-8"), ext in files.EDIT
        except UnicodeDecodeError:
            out["text"] = raw.decode("utf-8", "replace")
        out["hash"] = store.sha(raw)
    else:
        out["text"] = store.body(path)[:200_000]
    return out


@app.get("/api/raw")
def raw(path: str):
    return FileResponse(_file(path), media_type="application/octet-stream")


class Save(BaseModel):
    path: str = Field(max_length=2000)
    text: str = Field(max_length=store.SMALL)
    hash: str


@app.post("/api/save")
def save(b: Save):
    p = _file(b.path)
    if store.kind(p.name) not in files.EDIT:
        raise files.Bad("This kind of file cannot be changed here.")
    with files._lock:
        old = p.read_bytes()
        if store.sha(old) != b.hash:
            raise HTTPException(409, "This file changed somewhere else, for example in Obsidian. Copy your text, then open it again.")
        new = b.text.replace("\r\n", "\n")
        if b"\r\n" in old:
            new = new.replace("\n", "\r\n")  # keep the file's own line ends
        store.keep(b.path, old)
        files.save(b.path, new.encode())
        store.keep(b.path, new.encode())
    if store.kind(p.name) == "md":
        store.set_links(b.path, new)
    store.wake()
    return {"hash": store.sha(new.encode())}


@app.get("/api/versions")
def versions(path: str):
    _file(path)
    return store.versions(path)


@app.get("/api/version")
def version(path: str, id: int):
    v = store.version(path, id)
    if v is None:
        raise HTTPException(404, "That version is gone.")
    return {"text": v.decode("utf-8", "replace")}


class New(BaseModel):
    dir: str = Field("", max_length=2000)
    name: str = Field(min_length=1, max_length=150)
    text: str = Field("", max_length=store.SMALL)  # a transcript from the chat page comes with its text


@app.post("/api/folder")
def folder(b: New):
    return {"path": files.new_folder(b.dir, b.name.strip())}


@app.post("/api/note")
def note(b: New):
    path = files.new_note(b.dir, b.name.strip(), b.text.replace("\r\n", "\n"))
    store.forget(path, ("origins",))
    store.wake()
    return {"path": path}


class Move(BaseModel):
    path: str = Field(max_length=2000)
    dir: str = Field(max_length=2000)
    name: str = Field("", max_length=150)


@app.post("/api/move")
def move(b: Move):
    new, changed = links.move(b.path, b.dir, b.name.strip() or None)
    store.wake()
    return {"path": new, "links": changed}  # how many files had links to it that were put right


class Path_(BaseModel):
    path: str = Field(max_length=2000)


@app.post("/api/trash")
def trash(b: Path_):
    with store._scan:
        i = files.to_trash(b.path)
        store.trash_add(i, b.path)
        store.forget(b.path, store.INDEX)
        store.moved(b.path, "trash:" + i, store.KEPT)
    return {"id": i}


@app.get("/api/trash")
def trash_list():
    return store.trash_list()


class Item(BaseModel):
    id: str = Field(max_length=40)


@app.post("/api/restore")
def restore(b: Item):
    old = store.trash_path(b.id)
    if old is None:
        raise files.Bad("That item is gone.")
    with store._scan:
        new = files.restore(b.id, old)
        store.trash_remove(b.id)
        store.moved("trash:" + b.id, new, store.KEPT)
    store.wake()
    return {"path": new}


@app.post("/api/purge")
def purge(b: Item):
    if store.trash_path(b.id) is None:
        raise files.Bad("That item is gone.")
    with store._scan:
        files.purge(b.id)
        store.forget("trash:" + b.id, store.KEPT)
        store.trash_remove(b.id)
    return {"ok": True}


class Turn(BaseModel):
    q: str = Field(max_length=1000)
    a: str = Field(max_length=10_000)


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    scope: str = Field(max_length=1000, pattern=r"^(personal|business|both|company:[0-9a-f]{12}|topic:topics/.+)$")
    before: list[Turn] = Field([], max_length=2)
    draft: str = Field("", pattern=r"^([0-9a-f]{24})?$")  # a change being prepared, see actions.py
    embed: bool = False  # asked inside the chat page's frame: a typed yes cannot save there


@app.post("/api/ask")
def ask_(b: Ask):
    if not b.question.strip():
        raise files.Bad("Write a question first.")

    async def lines():
        async for d in ask.answer(b.question.strip(), b.scope, [(t.q, t.a) for t in b.before], b.draft, b.embed):
            yield json.dumps(d) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson")


# answers shown in a saved chat. The chat program knows only the key.
KEY = r"^[0-9a-f]{32}$"


class Source(BaseModel):
    n: int
    path: str = Field(max_length=2000)
    time: float
    old: bool
    used: bool
    text: str = Field(max_length=1000)
    name: str = Field("", max_length=600)


class Kept(BaseModel):
    key: str = Field(pattern=KEY)
    q: str = Field(max_length=1000)
    scope: str = Field(max_length=40)
    text: str = Field(max_length=100_000)
    sources: list[Source] = Field([], max_length=200)
    cut: bool = False
    unread: int = 0


def _kept(key):
    return config.STATE / "answers" / f"{key}.json"


@app.post("/api/kept")
def keep(b: Kept):
    config.atomic_write(_kept(b.key), b.model_dump_json())
    return {"ok": True}


@app.get("/api/kept/{key}")
def kept(key: str):
    if not re.fullmatch("[0-9a-f]{32}", key) or not _kept(key).is_file():
        raise HTTPException(404, "This answer was not saved.")
    return json.loads(_kept(key).read_text(encoding="utf-8"))


class Keys(BaseModel):
    keys: list[Annotated[str, Field(pattern=KEY)]] = Field(max_length=1000)


@app.post("/api/kept/forget")
def forget(b: Keys):
    for k in b.keys:
        _kept(k).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/models")
async def models():
    try:
        names = await ask.models()
    except ask.Trouble as e:
        raise HTTPException(503, str(e))
    # per tool: its own choice, or "" when it follows Ask
    return {"models": names, "chosen": ask.choose(names), "tools": ask.TOOLS, "per": ask.chosen_per_tool(names), "parallel": ask.parallel()}


class Parallel(BaseModel):
    parallel: bool


@app.get("/api/parallel")
def get_parallel():
    return {"parallel": ask.parallel()}


@app.post("/api/parallel")
def set_parallel(b: Parallel):
    ask.save_parallel(b.parallel)
    return {"parallel": b.parallel}


class Model(BaseModel):
    name: str = Field(max_length=200)
    tool: str = Field("ask", max_length=40)


@app.post("/api/model")
async def model(b: Model):
    if b.tool not in ask.TOOLS:
        raise HTTPException(400, "Unknown tool")
    try:
        if (b.name or b.tool == "ask") and b.name not in await ask.models():
            raise files.Bad("That model is not on this computer.")
    except ask.Trouble as e:
        raise HTTPException(503, str(e))
    ask.save_model(b.name, b.tool)
    return {"ok": True}


app.include_router(api)
app.include_router(documents_api)
app.include_router(incognito_api)
app.include_router(notify_api)
app.include_router(market_api)
app.include_router(health_api)
app.include_router(maps_api)
app.include_router(home_api)
app.include_router(notes_api)
app.include_router(topics_api)

MAPS = HERE / "web/maps"
KIND = {".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png",
        ".pbf": "application/x-protobuf", ".md": "text/plain", ".txt": "text/plain"}


@app.get("/maps/{name:path}")
def map_file(name: str):
    """The map viewer, its look, symbols and letters. Public files, the same for everyone."""
    parts = name.split("/")
    if not all(files.name_ok(p) for p in parts) or Path(name).suffix not in KIND:
        raise HTTPException(404, "Not found")
    p = MAPS.joinpath(*parts)
    if not p.is_file():
        if parts[0] == "fonts" and p.suffix == ".pbf":
            return Response(b"", media_type=KIND[".pbf"])  # letters not kept here: the map shows the rest
        raise HTTPException(404, "Not found")
    return FileResponse(p, media_type=KIND[p.suffix])


@app.get("/{name:path}")
def page(name: str):
    if name not in PAGES:
        raise HTTPException(404, "Not found")
    return FileResponse(PAGES[name])
