"""The web server."""
import queue
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import auth, config, jobs, library, llm, router, wiki
from .netguard import FetchError

WEB = Path(__file__).resolve().parent.parent / "web"
FILES = {"": "index.html", "app.js": "app.js", "style.css": "style.css"}
OPEN = {"/", "/app.js", "/style.css", "/api/login"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,150}(:[A-Za-z0-9._-]{1,80})?")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(req: Request, call_next):
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("origin")
        if origin and urlsplit(origin).netloc != req.headers.get("host"):
            return JSONResponse({"detail": "Wrong origin"}, 403)
        if not req.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "JSON only"}, 415)
        try:
            size = int(req.headers.get("content-length", ""))
        except ValueError:
            return JSONResponse({"detail": "Length needed"}, 411)
        if size > 200_000:
            return JSONResponse({"detail": "Too long"}, 413)
    if req.url.path not in OPEN and not auth.valid(req.cookies.get("session")):
        return JSONResponse({"detail": "Please log in"}, 401)
    r = await call_next(req)
    r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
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
    mode: str = Field("auto", pattern="^(auto|chat|news|weather|wikipedia|web|research)$")
    level: str = Field("quick", pattern="^(quick|deep)$")
    history: list[Msg] = Field([], max_length=40)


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
    return _start("ask", lambda j: router.handle(j, text, b.mode, b.level, hist))


@app.get("/api/job/{i}")
def job(i: str):
    j = jobs.get(i)
    if not j:
        raise HTTPException(404, "This job is gone. The program may have restarted.")
    return j.view()


@app.post("/api/job/{i}/stop")
def stop(i: str):
    j = jobs.get(i)
    if j:
        j.cancel()
    return {"ok": True}


@app.get("/api/article")
def article(book: str, path: str):
    a = wiki.article(book, path)
    if not a:
        raise HTTPException(404, "Article not found")
    return a


@app.get("/api/options")
def options():
    s = config.load()
    try:
        models, error = llm.models(), None
    except llm.LLMError as e:
        models, error = [], str(e)
    return {"models": models, "error": error, "tools": config.TOOLS, "chosen": s["models"], "context": s["context"],
            "has_key": bool(s["brave_key"]), "engine": s["engine"], "engines": config.ENGINES, "interests": config.load_interests(),
            "library": library.installed(),
            "library_job": jobs.active("library"), "free": shutil.disk_usage(config.STATE).free}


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


class Key(BaseModel):
    key: str = Field(max_length=200, pattern=r"^[A-Za-z0-9_-]*$")


class Engine(BaseModel):
    engine: str


@app.post("/api/options/engine")
def engine(b: Engine):
    if b.engine not in config.ENGINES:
        raise HTTPException(400, "Unknown search service")
    config.update(lambda s: s.update(engine=b.engine))
    return {"ok": True}


@app.post("/api/options/key")
def key(b: Key):
    config.update(lambda s: s.update(brave_key=b.key))
    return {"ok": True}


class Topic(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    keywords: list[str] = Field([], max_length=20)
    angle: str = Field("", max_length=300)
    extract: list[str] = Field([], max_length=6)
    search: bool = False


class Interests(BaseModel):
    location: str = Field("", max_length=100)
    topics: list[Topic] = Field([], max_length=12)
    show_bias: bool = True
    source_notes: dict[str, str] = Field({}, max_length=60)
    feeds: list[str] = Field([], max_length=40)
    max_items: int = Field(10, ge=1, le=20)


@app.post("/api/options/interests")
def interests(b: Interests):
    return config.save_interests(b.model_dump())


@app.get("/{name}")
def page(name: str = ""):
    if name not in FILES:
        raise HTTPException(404)
    return FileResponse(WEB / FILES[name])


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")
