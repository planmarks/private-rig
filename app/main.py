"""The web server."""
import json
import queue
import re
import secrets
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import activity, auth, avatar, chats, config, desktop, docs, geonews, home, jobs, library, llm, places, router, search, speech, status, thumbs, tickers, voice, weather, wiki
from . import netguard
from .netguard import FetchError

WEB = Path(__file__).resolve().parent.parent / "web"
FILES = {"": "index.html", "app.js": "app.js", "style.css": "style.css", "mic.js": "mic.js", "speech.js": "speech.js",
         "geonews.js": "geonews.js", "voice.js": "voice.js", "world.json": "world.json", "visi.js": "visi.js", "waves.js": "waves.js", "avatar.js": "avatar.js",
         "home.js": "home.js"}
ASSETS = WEB.parent / "assets"
LOGOS = {"logo.svg": "LocalAI icon.svg", "favicon.svg": "LocalAI favicon.svg"}
OPEN = {"/", "/logo.svg", "/favicon.svg", "/app.js", "/speech.js", "/geonews.js", "/voice.js", "/visi.js", "/waves.js", "/avatar.js", "/home.js", "/style.css", "/api/login"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,150}(:[A-Za-z0-9._-]{1,80})?")
UPLOAD = "/api/library/upload"
SOUND = re.compile(r"/api/speech/(once|live/[0-9a-f]{32}/audio)")  # plain sound from the microphone


@asynccontextmanager
async def begin(_):
    threading.Thread(target=docs.forever, daemon=True).start()
    yield

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=begin)


@app.middleware("http")
async def guard(req: Request, call_next):
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("origin")
        if origin and urlsplit(origin).netloc != req.headers.get("host"):
            return JSONResponse({"detail": "Wrong origin"}, 403)
        sound = bool(SOUND.fullmatch(req.url.path))
        raw = req.url.path == UPLOAD or sound
        if not req.headers.get("content-type", "").startswith("application/octet-stream" if raw else "application/json"):
            return JSONResponse({"detail": "JSON only"}, 415)
        try:
            size = int(req.headers.get("content-length", ""))
        except ValueError:
            return JSONResponse({"detail": "Length needed"}, 411)
        if size > 200_000 and not raw or sound and size > 40_000_000:  # 40 MB is about 20 minutes of sound
            return JSONResponse({"detail": "Too long"}, 413)
    if req.url.path == "/api/desktop":  # the desktop notifier, with its own key
        if not desktop.allowed(req.headers.get("x-notify-key", "")):
            return JSONResponse({"detail": "Not allowed"}, 403)
    elif req.url.path not in OPEN and not auth.valid(req.cookies.get("session")):
        return JSONResponse({"detail": "Please log in"}, 401)
    r = await call_next(req)
    r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; media-src blob:; "
                                            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
                                            "frame-src http://localhost:8081 http://127.0.0.1:8081 http://localhost:8083 http://127.0.0.1:8083")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    # the map borders do not change, so the browser may keep them for a day
    if req.url.path in ("/world.json", "/logo.svg", "/favicon.svg"):
        r.headers["Cache-Control"] = "private, max-age=86400"
    else:
        r.headers.setdefault("Cache-Control", "no-store")
    return r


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
    r = JSONResponse({"ok": True})
    r.set_cookie("session", t, max_age=auth.AGE, httponly=True, samesite="strict",
                 secure=req.url.scheme == "https")
    return r


@app.post("/api/logout")
def logout(req: Request):
    auth.logout(req.cookies.get("session"))
    return {"ok": True}


class Msg(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=20000)


class Ask(BaseModel):
    text: str = Field(min_length=0, max_length=6000)
    mode: str = Field("auto", pattern="^(auto|chat|news|geonews|weather|wikipedia|web|research)$")
    level: str = Field("quick", pattern="^(quick|deep)$")
    history: list[Msg] = Field([], max_length=40)
    where: str = Field("", max_length=250)  # which part of the library to search
    chat: str = Field("", pattern="^([0-9a-f]{16})?$")  # a saved chat that this belongs to


def _start(kind, fn, line="main"):
    try:
        return {"job": jobs.start(kind, fn, line).id}
    except queue.Full:
        raise HTTPException(429, "Too many requests are waiting.")


@app.post("/api/ask")
def ask(b: Ask):
    text = b.text.strip()
    if not text and b.mode not in ("news", "weather"):
        raise HTTPException(400, "Type a message first.")
    hist = [m.model_dump() for m in b.history]
    jobs.cancel("title")  # a title can wait; it is tried again after the next answer
    if not b.chat:
        return _start("ask", lambda j: router.handle(j, text, b.mode, b.level, hist, b.where))
    _chat(chats.add, b.chat, [{"role": "user", "text": text, "tool": b.mode}])

    def run(j):
        try:
            r = router.handle(j, text, b.mode, b.level, hist, b.where)
        except Exception as e:
            error = "Stopped." if isinstance(e, InterruptedError) else str(e) if isinstance(e, (llm.LLMError, FetchError)) else "Something went wrong."
            chats.answered(b.chat, {"role": "ai", "text": "", "error": error})
            raise
        if r["tool"] != "space":  # the page adds that one, with its key
            chats.answered(b.chat, {"role": "ai", **{k: r[k] for k in ("text", "tool", "tools", "articles", "saved") if r.get(k)}})
        return r
    r = _start("ask", run)
    chats.running(b.chat, r["job"])
    return r


# ---------- saved chats

class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|ai)$")
    text: str = Field("", max_length=100_000)
    tool: str = Field("", max_length=20)
    tools: list[str] = Field([], max_length=4)  # a message with several requests
    error: str = Field("", max_length=1000)
    saved: str = Field("", max_length=500)
    articles: list[dict[str, str]] = Field([], max_length=40)
    key: str = Field("", pattern="^([0-9a-f]{32})?$")
    scope: str = Field("", pattern="^(personal|business|both)?$")


class ChatTurns(BaseModel):
    turns: list[ChatTurn] = Field(min_length=1, max_length=10)

    def plain(self):
        return [{k: v for k, v in t.model_dump().items() if v or k in ("role", "text")} for t in self.turns]


def _chat(fn, *a):
    try:
        return fn(*a)
    except chats.Gone:
        raise HTTPException(404, "This chat was deleted. Start a new one.")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/chats")
def chat_list():
    return {"chats": chats.listed(), "forget": chats.forget()[:1000]}


@app.post("/api/chats")
def chat_new(b: ChatTurns):
    return {"id": chats.create(b.plain())}


class Keys(BaseModel):
    keys: list[str] = Field(max_length=1000)


@app.post("/api/chats/forgotten")
def chat_forgotten(b: Keys):
    chats.forgotten(b.keys)
    return {"ok": True}


@app.get("/api/chats/{i}")
def chat_get(i: str):
    return _chat(chats.get, i)


@app.post("/api/chats/{i}/add")
def chat_add(i: str, b: ChatTurns):
    _chat(chats.add, i, b.plain())
    return {"ok": True}


@app.post("/api/chats/{i}/delete")
def chat_delete(i: str):
    _chat(chats.delete, i)
    return {"ok": True}


@app.get("/api/job/{i}")
def job(i: str, seen: bool = False):
    j = jobs.get(i)
    if not j:
        raise HTTPException(404, "This job is gone. The program may have restarted.")
    if seen:
        import time
        j.seen = time.time()
    return j.view()


@app.post("/api/job/{i}/stop")
def stop(i: str):
    j = jobs.get(i)
    if j:
        j.cancel()
    return {"ok": True}


@app.get("/api/article")
def article(book: str, path: str):
    a = docs.around(path) if book == "documents" else wiki.article(book, path)
    if not a:
        raise HTTPException(404, "Article not found")
    return a


def _hardware():
    """What the installer found about this computer."""
    try:
        return json.loads((WEB.parent / "hardware.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@app.get("/api/options")
def options():
    s = config.load()
    try:
        models, error = llm.models(), None
    except llm.LLMError as e:
        models, error = [], str(e)
    return {"models": models, "error": error, "tools": config.TOOLS, "chosen": s["models"], "context": s["context"], "parallel": s["parallel"],
            "search": search.status(), "search_mode": s["search"]["mode"], "interests": config.load_interests(),
            "library": library.installed(), "documents": docs.listed(),
            "hardware": _hardware(), "library_job": jobs.active("library"), "free": shutil.disk_usage(config.STATE).free}


@app.get("/api/desktop")
def desktop_since(boot: str = "", after: int = 0):
    return desktop.since(boot, after)


class Desktop(BaseModel):
    answers: bool
    news: bool
    geonews: bool
    downloads: bool


@app.get("/api/options/desktop")
def desktop_options():
    return {"show": config.load()["desktop"], "kinds": desktop.KINDS, "running": desktop.running()}


@app.post("/api/options/desktop")
def desktop_save(b: Desktop):
    config.update(lambda s: s.update(desktop=b.model_dump()))
    return desktop_options()


class Parallel(BaseModel):
    parallel: bool


@app.post("/api/options/parallel")
def set_parallel(b: Parallel):
    config.update(lambda s: s.update(parallel=b.parallel))
    return {"parallel": b.parallel}


def _tidy():
    """Speech and voice models that nobody used for 3 minutes leave the memory, and the memory goes back to the system."""
    import ctypes
    import gc
    while True:
        time.sleep(30)
        if speech.release(180) | voice.release(180):
            gc.collect()
            try:
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except (OSError, AttributeError):
                pass  # not Linux


threading.Thread(target=_tidy, daemon=True).start()


class Choice(BaseModel):
    tool: str
    model: str = Field(max_length=250)


@app.post("/api/options/model")
def choose(b: Choice):
    if b.tool not in config.TOOLS:
        raise HTTPException(400, "Unknown tool")
    try:
        names = [m["name"] for m in llm.models()]
    except llm.LLMError as e:
        raise HTTPException(503, str(e))
    if b.model not in names:
        raise HTTPException(400, "That model is not downloaded")
    config.update(lambda s: s["models"].update({b.tool: b.model}))
    return {"ok": True}


class Name(BaseModel):
    name: str = Field(max_length=250)


@app.post("/api/models/pull")
def pull(b: Name):
    n = b.name.strip()
    # only Ollama's own library, or Hugging Face
    ok = NAME.fullmatch(n) and ".." not in n and ("/" not in n or n.startswith("hf.co/") or n.count("/") == 1)
    first = n.split("/")[0]
    if not ok or ("/" in n and "." in first and first != "hf.co"):
        raise HTTPException(400, "Use a name such as qwen3.5:4b or hf.co/user/model:Q4_K_M")
    return _start("download", lambda j: (llm.pull(n, j.step, j.cancelled), {"text": f"Downloaded {n}"})[1], "download")


HF_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
QUANT = re.compile(r"(?i)(?<![A-Za-z0-9])(I?Q\d(?:_[A-Z0-9]+){0,3}|BF16|F16|F32)(?=[.-])")


def hf_repo(text):
    """'https://huggingface.co/user/model', 'hf.co/user/model:Q4_K_M' or 'user/model' -> 'user/model', or ''."""
    t = text.strip()
    t = re.sub(r"(?i)^(https?://)?(www\.)?(huggingface\.co|hf\.co)/", "", t)
    t = t.split("?")[0].split("#")[0].split(":")[0]
    t = "/".join(t.split("/")[:2]).removesuffix(".git")
    return t if HF_REPO.fullmatch(t) and ".." not in t else ""


def hf_files(tree):
    """The model files Ollama can download from a Hugging Face repository: one per size, smallest first."""
    got = {}
    for f in tree if isinstance(tree, list) else []:
        if not isinstance(f, dict):
            continue
        path = str(f.get("path", ""))
        name = path.rsplit("/", 1)[-1]
        if f.get("type") != "file" or not name.lower().endswith(".gguf") or "mmproj" in name.lower():
            continue  # mmproj files are the picture readers; Ollama fetches them with the model
        if re.search(r"-\d{5}-of-\d{5}", name):
            continue  # a model split in parts: far too big for a home computer
        m = QUANT.search(name)
        if not m:
            continue
        q = m.group(1).upper()
        size = int((f.get("lfs") or {}).get("size") or f.get("size") or 0)
        if q not in got or size < got[q]["size"]:
            got[q] = {"quant": q, "file": path, "size": size}
    return sorted(got.values(), key=lambda x: x["size"])


@app.get("/api/models/hf")
def hf_lookup(repo: str):
    r = hf_repo(repo[:300])
    if not r:
        raise HTTPException(400, "Paste a Hugging Face model address, such as https://huggingface.co/unsloth/Qwen3-4B-GGUF")
    try:
        body, _ = netguard.fetch(f"https://huggingface.co/api/models/{r}/tree/main?recursive=true", max_bytes=2_000_000,
                                 kinds=("json",))
        files = hf_files(json.loads(body))
    except FetchError as e:
        if e.status in (401, 403):
            raise HTTPException(400, "This model needs a Hugging Face sign-in or accepting its terms, so it cannot be downloaded here.")
        if e.status == 404:
            raise HTTPException(400, "No such model on Hugging Face. Check the address.")
        raise HTTPException(503, f"Hugging Face could not be reached: {e}")
    except ValueError:
        raise HTTPException(503, "Hugging Face sent an answer that could not be read. Try again.")
    if not files:
        raise HTTPException(400, "This model has no GGUF files, the kind Ollama runs. Search Hugging Face for the same "
                                 "name with GGUF at the end, such as Qwen3-4B-GGUF.")
    return {"repo": r, "files": [{**f, "name": f"hf.co/{r}:{f['quant']}"} for f in files]}


@app.post("/api/models/remove")
def remove(b: Name):
    used = [config.TOOLS[t] for t, m in config.load()["models"].items() if m == b.name]
    if used:
        raise HTTPException(409, "In use by: " + ", ".join(used) + ". Choose another model there first.")
    try:
        llm.delete(b.name)
    except llm.LLMError as e:
        raise HTTPException(503, str(e))
    return {"ok": True}


@app.get("/api/library/catalog")
def library_catalog():
    try:
        return library.catalog()
    except FetchError as e:
        raise HTTPException(503, str(e))


class Files(BaseModel):
    files: list[str] = Field(min_length=1, max_length=60)


@app.post("/api/library/get")
def library_get(b: Files):
    if jobs.active("library"):
        raise HTTPException(409, "A Wikipedia download is already running.")
    return _start("library", lambda j: library.get(j, b.files), "download")


@app.post("/api/library/remove")
def library_remove(b: Name):
    try:
        library.remove(b.name)
    except FetchError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@app.get("/api/library/browse")
def library_browse(q: str = "", group: str = "", searchable: bool = True, offset: int = 0):
    try:
        return library.browse(q[:100], group[:80], searchable, max(0, offset))
    except FetchError as e:
        raise HTTPException(503, str(e))


@app.get("/api/library/names")
def library_names():
    return [{k: x[k] for k in ("file", "base", "label", "size", "docs", "tags")} for x in library.installed()]


@app.get("/api/library/documents")
def documents():
    return docs.listed()


@app.post("/api/library/documents/remove")
def document_remove(b: Name):
    try:
        docs.remove(b.name)
    except (FetchError, OSError) as e:
        raise HTTPException(409, str(e) if isinstance(e, FetchError) else "The file could not be removed.")
    return {"ok": True}


class Rename(BaseModel):
    name: str = Field(max_length=250)
    new: str = Field(max_length=250)


@app.post("/api/library/documents/rename")
def document_rename(b: Rename):
    try:
        return {"name": docs.rename(b.name, b.new)}
    except FetchError as e:
        raise HTTPException(409, str(e))
    except OSError:
        raise HTTPException(500, "The file could not be renamed.")


@app.get("/api/library/documents/text")
def document_text(name: str):
    d = docs.text_of(name[:250])
    if not d:
        raise HTTPException(404, "That document is not in the library, or it is still being read.")
    return d


@app.get("/api/library/documents/cover")
def document_cover(name: str):
    """The document's own picture: an e-book cover, an office file's preview or the first picture in a PDF."""
    c = docs.cover(name[:250])
    if not c:
        raise HTTPException(404, "No picture.")
    return Response(c[0], media_type=c[1], headers={"Cache-Control": "private, max-age=3600"})


SHOWN = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8", "md": "text/plain; charset=utf-8"}


@app.get("/api/library/documents/file")
def document_file(name: str):
    """The file itself. PDFs and text open in the browser; other kinds are downloaded."""
    p = docs._walk().get(name[:250])
    if not p:
        raise HTTPException(404, "That document is not in the library.")
    kind = p.suffix[1:].lower()
    return FileResponse(p, media_type=SHOWN.get(kind, "application/octet-stream"), filename=p.name,
                        content_disposition_type="inline" if kind in SHOWN else "attachment")


class Origin(BaseModel):
    name: str = Field(max_length=250)
    value: str = Field(max_length=20)


@app.post("/api/library/documents/origin")
def document_origin(b: Origin):
    try:
        docs.set_origin(b.name, b.value)
    except FetchError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


class Tags(BaseModel):
    key: str = Field(max_length=300)
    tags: list[str] = Field(max_length=docs.TAG_MOST)


@app.get("/api/library/tags")
def tag_list():
    return docs.tag_names()


@app.post("/api/library/tags")
def tag_set(b: Tags):
    kind, _, name = b.key.partition(":")
    if not (kind == "doc" and name in docs._walk() or kind == "zim" and name in {x["file"] for x in library.installed()}):
        raise HTTPException(404, "That file is not in the library.")
    return {"tags": docs.set_tags(b.key, [t[:60] for t in b.tags])}


@app.post(UPLOAD)
async def upload(req: Request, name: str):
    size, tmp, got = int(req.headers["content-length"]), None, 0
    try:
        to = docs.target(name)
        if not await run_in_threadpool(docs.room, size, name):
            raise HTTPException(507, "Not enough disk space.")
        tmp = to.parent / f".up-{secrets.token_hex(8)}"
        with open(tmp, "xb") as f:
            async for chunk in req.stream():
                got += len(chunk)
                await run_in_threadpool(f.write, chunk)
        if got != size:
            raise HTTPException(400, "The upload stopped early. Try again.")
        if to.suffix.lower() == ".zim":
            if not await run_in_threadpool(wiki.sound, tmp):
                raise HTTPException(400, "This .zim file is damaged, or it is not a .zim file.")
        docs.target(name)  # it may have been added meanwhile
        tmp.chmod(0o644)
        tmp.rename(to)
    except FetchError as e:
        raise HTTPException(409, str(e))
    except OSError:
        raise HTTPException(500, "The file could not be saved.")
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    docs.wake()
    return {"ok": True}


class Service(BaseModel):
    id: str
    enabled: bool
    limit: int = Field(0, ge=0, le=1_000_000)
    key: str | None = Field(None, max_length=200)  # None keeps the saved key, "" removes it


@app.post("/api/search/service")
def search_service(b: Service):
    if b.id not in config.SERVICES:
        raise HTTPException(400, "Unknown search service")
    if b.key is not None and not search.KEY.fullmatch(b.key):
        raise HTTPException(400, "That key has characters that do not belong in a key. Copy it again.")

    def change(s):
        s["search"]["enabled"][b.id] = b.enabled
        s["search"]["limits"][b.id] = b.limit
        if b.key is not None:
            s["search"]["keys"][b.id] = b.key
    config.update(change)
    search.unpause(b.id)
    return {"ok": True}


class Setup(BaseModel):
    mode: str = Field(pattern="^(switch|together)$")
    order: list[str] = Field(max_length=20)


@app.post("/api/search/setup")
def search_setup(b: Setup):
    if sorted(b.order) != sorted(config.SERVICES):
        raise HTTPException(400, "The order is not complete. Reload the page.")
    config.update(lambda s: s["search"].update(mode=b.mode, order=b.order))
    return {"ok": True}


@app.get("/api/thumb/{name}")
def thumb(name: str):
    f = thumbs.folder() / name
    if not thumbs.NAME.fullmatch(name) or not f.is_file():
        raise HTTPException(404, "That picture is gone.")
    return FileResponse(f, media_type=thumbs.TYPES[f.suffix[1:]])


@app.get("/api/now")
def weather_now():
    return weather.now()


@app.get("/api/tickers")
def ticker_prices():
    return tickers.prices()


@app.get("/api/tickers/find")
def ticker_find(q: str):
    try:
        return tickers.find(q) if q.strip() else []
    except FetchError as e:
        raise HTTPException(503, str(e))


class Ticker(BaseModel):
    symbol: str = Field(max_length=20, pattern="^" + tickers.SYMBOL.pattern + "$")
    name: str = Field(min_length=1, max_length=60)


class Tickers(BaseModel):
    tickers: list[Ticker] = Field(max_length=20)


@app.post("/api/tickers")
def ticker_save(b: Tickers):
    new = list({t.symbol: t.model_dump() for t in b.tickers}.values())
    config.update(lambda s: s.update(tickers=new))
    return {"ok": True}


class Id(BaseModel):
    id: str


@app.post("/api/search/test")
def search_test(b: Id):
    if b.id not in config.SERVICES:
        raise HTTPException(400, "Unknown search service")
    if config.SERVICES[b.id]["needs_key"] and not config.load()["search"]["keys"].get(b.id):
        raise HTTPException(400, "Save a key first.")
    search.unpause(b.id)
    try:
        return {"found": len(search.call(b.id, "weather forecast", 3))}
    except FetchError as e:
        raise HTTPException(502, str(e))


@app.get("/api/places")
def find_places(q: str):
    try:
        return places.find(q) if q.strip() else []
    except FetchError as e:
        raise HTTPException(503, str(e))


class Topic(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    keywords: list[str] = Field([], max_length=20)
    angle: str = Field("", max_length=300)
    extract: list[str] = Field([], max_length=6)
    search: bool = False


class Place(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    country: str = Field("", max_length=80)
    code: str = Field("", max_length=2)
    kind: str = Field("city", pattern="^(city|region|country)$")
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    words: list[str] = Field([], max_length=10)
    news: bool = True
    weather: bool = False
    search: bool = False


class Interests(BaseModel):
    places: list[Place] = Field([], max_length=12)
    focus: str = Field("add", pattern="^(add|only)$")
    topics: list[Topic] = Field([], max_length=12)
    show_bias: bool = True
    source_notes: dict[str, str] = Field({}, max_length=200)
    feeds: list[str] = Field([], max_length=100)
    max_items: int = Field(10, ge=1, le=20)


@app.post("/api/options/interests")
def interests(b: Interests):
    return config.save_interests(b.model_dump())


@app.get("/api/status")
def status_now(since: int = 0):
    """For the panel on the right of the page. Read every few seconds while it is open."""
    running = [j for j in list(jobs._jobs.values()) if j.status in ("waiting", "running")]
    return {"cpu": status.cpu(), "ram": status.ram(), "gpu": status.gpu(), "ollama": status.ollama(), "now": activity.now(),
            "jobs": [{"kind": jobs.NAMES.get(j.kind, j.kind), "status": j.status} for j in running], "log": activity.since(since)}


# ---------- Geonews: news events on a world map

@app.get("/api/geonews")
def geonews_view():
    j = jobs._jobs.get(geonews.current["job"] or "")
    running = j if j and j.status in ("waiting", "running") else None
    return {**geonews.view(), "job": running.id if running else None}


@app.post("/api/geonews/update")
def geonews_update():
    j = jobs._jobs.get(geonews.current["job"] or "")
    if j and j.status in ("waiting", "running"):
        return {"job": j.id}
    r = _start("geonews", geonews.build)
    geonews.current["job"] = r["job"]
    return r


@app.get("/api/geonews/markets/{i}")
def geonews_markets(i: str):
    if not re.fullmatch(r"[0-9a-f]{12}", i):
        raise HTTPException(404)
    try:
        return geonews.markets(i)
    except KeyError:
        raise HTTPException(404, "This event is no longer on the map.")


# ---------- speech to text

class SpeechChoice(BaseModel):
    model: str = Field("", max_length=200)
    language: str = Field("", max_length=5)
    preview: str | None = Field(None, max_length=20)  # left out: keep the saved one


def _speech(fn, *a):
    try:
        return fn(*a)
    except speech.Bad as e:
        raise HTTPException(400, str(e))


@app.get("/api/speech")
def speech_status():
    return speech.status()


@app.post("/api/speech/settings")
def speech_settings(b: SpeechChoice):
    if not speech.valid(b.model) or b.language not in speech.LANGS or (b.preview is not None and b.preview not in speech.PREVIEWS):
        raise HTTPException(400, "Unknown speech model or language.")
    config.update(lambda s: s["speech"].update(model=b.model, language=b.language, **({} if b.preview is None else {"preview": b.preview})))
    s = speech.settings()
    speech.prepare(s["model"], speech.preview_for(s["model"], s["preview"]))
    return speech.status()


@app.post("/api/speech/prepare")
def speech_prepare():
    s = speech.settings()
    speech.prepare(s["model"], speech.preview_for(s["model"], s["preview"]))
    return speech.status()


@app.post("/api/speech/once")
async def speech_once(req: Request):
    raw = await req.body()
    return {"text": await run_in_threadpool(_speech, speech.once, raw)}


@app.post("/api/speech/live")
def speech_live(b: SpeechChoice):
    return {"id": _speech(speech.live_start, b.model, b.language, b.preview)}


@app.post("/api/speech/live/{i}/audio")
async def speech_live_audio(i: str, req: Request):
    if len(raw := await req.body()) > 2_000_000:
        raise HTTPException(413, "Too long")
    return _speech(speech.live_add, i, raw)


@app.get("/api/speech/live/{i}")
def speech_live_text(i: str):
    return _speech(speech.live_text, i)


# ---------- the tiles of the dashboard

class Tiles(BaseModel):
    tiles: list[dict] = Field(max_length=20)


@app.get("/api/home")
def home_tiles():
    return {"tiles": config.load()["home"]}


@app.post("/api/home")
def home_save(b: Tiles):
    return {"tiles": config.update(lambda s: s.update(home=home.clean(b.tiles)))["home"]}


# ---------- the avatar's settings (Options → Avatar)

@app.get("/api/avatar")
def avatar_settings():
    return {"settings": config.load()["avatar"], "defaults": avatar.DEFAULTS}


@app.post("/api/avatar")
async def avatar_save(req: Request):
    try:
        given = await req.json()
    except ValueError:
        raise HTTPException(400, "That input was not accepted.")
    if not isinstance(given, dict) or len(given) > 40:
        raise HTTPException(400, "That input was not accepted.")
    if given.get("reset") is True:
        s = config.update(lambda s: s.update(avatar=dict(avatar.DEFAULTS)))
    else:
        s = config.update(lambda s: s.update(avatar=avatar.clean(given, s["avatar"])))
    return {"settings": s["avatar"], "defaults": avatar.DEFAULTS}


# ---------- reading answers aloud (Kokoro)

V_SPEEDS, V_LONGEST = voice.SPEEDS, voice.LONGEST  # a field called voice hides the module inside the classes


class VoiceChoice(BaseModel):
    model: str = Field(max_length=10)
    voice: str = Field("", max_length=40)  # empty: the one this model had
    speed: float = Field(1.0, ge=V_SPEEDS[0], le=V_SPEEDS[1])


class Say(BaseModel):
    text: str = Field(max_length=V_LONGEST)
    voice: str = Field("", max_length=40)  # empty: the chosen one


class Speak(BaseModel):
    text: str = Field(max_length=60000)


def _voice(fn, *a):
    try:
        return fn(*a)
    except voice.Bad as e:
        raise HTTPException(409, str(e))


@app.get("/api/voice")
def voice_status():
    return voice.status()


@app.post("/api/voice/settings")
def voice_settings(b: VoiceChoice):
    try:
        voice.remember(b.model, b.voice, b.speed)
    except voice.Bad as e:
        raise HTTPException(400, str(e))
    voice.prepare(b.model)
    return voice.status()


@app.post("/api/voice/prepare")
def voice_prepare():
    voice.prepare()
    return voice.status()


@app.post("/api/voice/pieces")
def voice_pieces(b: Speak):
    """An answer as plain sentences in pieces; each piece is then spoken on its own, so the first one plays soon."""
    return {"pieces": voice.pieces(b.text)}


@app.post("/api/voice/say")
def voice_say(b: Say):
    wav = _voice(voice.sample, b.voice) if b.text == "" and b.voice else _voice(voice.say, b.text, b.voice)
    return Response(wav, media_type="audio/wav")


class Nothing(BaseModel):
    pass


@app.post("/api/speech/live/{i}/stop")
async def speech_live_stop(i: str, _: Nothing):
    return await run_in_threadpool(_speech, speech.live_stop, i)


@app.post("/api/shutdown")
def shutdown():
    """Stop Local AI, My Space and Ollama. This program may not stop services, so it leaves a note for the system."""
    for j in list(jobs._jobs.values()):
        j.cancel()
    activity.add("job", "Shutting down")

    def later():  # first let this answer reach the page
        import time
        time.sleep(1.5)
        try:
            config.atomic_write(config.STATE / "stop-request", "stop")
        except OSError:
            pass
    threading.Thread(target=later, daemon=True).start()
    return {"ok": True}


# the logo is drawn white; the tab picture follows the browser's light or dark look
FAVICON_LOOK = "<style>path{fill:#10151f}@media(prefers-color-scheme:dark){path{fill:#f6f6f6}}</style>"


@app.get("/logo.svg")
def logo():
    return FileResponse(ASSETS / LOGOS["logo.svg"], media_type="image/svg+xml")


@app.get("/favicon.svg")
def favicon():
    svg = (ASSETS / LOGOS["favicon.svg"]).read_text(encoding="utf-8")
    return Response(re.sub(r"(<svg[^>]*>)", lambda m: m[1] + FAVICON_LOOK, svg, count=1), media_type="image/svg+xml")


@app.get("/{name}")
def page(name: str = ""):
    if name not in FILES:
        raise HTTPException(404)
    return FileResponse(WEB / FILES[name])


@app.get("/")
def front():
    return FileResponse(WEB / "index.html")
