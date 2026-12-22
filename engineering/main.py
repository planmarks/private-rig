"""Engineering: projects for parts, enclosures and devices, with an AI model that writes their documentation.

Like My Space, this program is closed off from the internet; it talks only to Ollama and My Space on this computer.
"""
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import auth, config

from . import brain, cad, design, firmware, jobs, scan
from . import art, choices
from . import commands as cmd
from . import debug as dbg
from . import datasheets as ds
from . import parts
from . import kicad as kc
from . import projects as pj

auth.AGE = 12 * 3600
HERE = Path(__file__).resolve().parent
PAGES = {"": HERE / "web/index.html", "eng.js": HERE / "web/eng.js", "eng.css": HERE / "web/eng.css",
         "style.css": HERE.parent / "web/style.css", "embed": HERE / "web/embed.html", "embed.js": HERE / "web/embed.js"}
CHAT_FRAME = "http://localhost:8080 http://127.0.0.1:8080"  # only the chat page may show /embed, in its frame
HOSTS = {"localhost", "127.0.0.1"}
RAW = {"/api/upload", "/api/datasheets/upload", "/api/parts/upload", "/api/scan/photo"}


@asynccontextmanager
async def start(_):
    from app import docs  # its own index of the Library, kept in this program's folder
    threading.Thread(target=docs.forever, daemon=True).start()
    yield

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=start)


def token(req):
    return req.headers.get("authorization", "").removeprefix("Bearer ")


@app.middleware("http")
async def guard(req: Request, call_next):
    host = urlsplit("//" + req.headers.get("host", "")).hostname or ""
    if host not in HOSTS:
        return JSONResponse({"detail": "Open this page on the computer at http://localhost:8083"}, 403)
    if req.method not in ("GET", "HEAD", "POST"):
        return JSONResponse({"detail": "Not allowed"}, 405)
    path = req.url.path
    if path.startswith("/api/"):
        if path != "/api/login" and not auth.valid(token(req)):
            return JSONResponse({"detail": "Please log in"}, 401)
        if req.method == "POST" and path not in RAW:
            size = req.headers.get("content-length", "")
            if not size.isdigit() or int(size) > 3_000_000:
                return JSONResponse({"detail": "Too long"}, 413)
            if not req.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"detail": "JSON only"}, 415)
    r = await call_next(req)
    if "Content-Security-Policy" not in r.headers:  # a file may bring a stricter one (art: sandbox)
        frame = CHAT_FRAME if path == "/embed" else "'none'"
        r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                                f"img-src blob: data:; frame-src blob: http://localhost:8081 http://127.0.0.1:8081; base-uri 'none'; form-action 'none'; frame-ancestors {frame}")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(pj.Bad)
async def bad(_, e):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(brain.Trouble)
async def trouble(_, e):
    return JSONResponse({"detail": str(e)}, 503)


@app.exception_handler(PermissionError)
async def denied(_, e):
    return JSONResponse({"detail": "This program may not open or change that. Run the installer again to fix file permissions."}, 403)


@app.exception_handler(OSError)
async def broken(_, e):
    return JSONResponse({"detail": f"The disk refused: {e.strerror or type(e).__name__}"}, 500)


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
    auth.logout(token(req))
    return {"ok": True}


# ---------- projects

Name = Field(max_length=120)


@app.get("/api/projects")
def project_list():
    return {"projects": pj.projects(), "kinds": pj.KINDS, "root": str(pj.root())}


class NewProject(BaseModel):
    name: str = Name
    kind: str = Field(max_length=20)
    description: str = Field("", max_length=20_000)
    write: bool = False  # write the documentation as soon as the sources are read


@app.post("/api/projects")
def project_new(b: NewProject):
    name = pj.create(b.name, b.kind, b.description)
    return {"name": name}


class One(BaseModel):
    name: str = Name


@app.post("/api/projects/delete")
def project_delete(b: One):
    if jobs.running(b.name):
        raise pj.Bad("The AI is working on this project. Wait for it, or stop it, first.")
    return {"id": pj.delete(b.name)}


@app.get("/api/deleted")
def deleted():
    return pj.deleted()


class Id(BaseModel):
    id: str = Field(max_length=200)


@app.post("/api/deleted/restore")
def restore(b: Id):
    return {"name": pj.restore(b.id)}


@app.post("/api/deleted/purge")
def purge(b: Id):
    pj.purge(b.id)
    return {"ok": True}


@app.get("/api/project")
def project(name: str):
    pj.project_dir(name)
    c = pj.card(name)
    docs = brain.doc_list(name)
    sheets = [{k: x[k] for k in ("path", "why", "shelf") if k in x} | {"rel": x.get("rel", "")} for x in ds.used(name)]
    return {"card": {k: v for k, v in c.items() if k not in ("written", "origins", "plan", "plan_key", "sheets")}, "files": pj.tree(name),
            "docs": docs, "sheets": sheets,
            "plan": brain.plan(name), "jobs": jobs.running(name), "unread": pj.unread_sources(name), "path": str(pj.root() / name),
            "hand": [n for n in docs if brain._changed_by_hand(name, n)]}


class Card(BaseModel):
    name: str = Name
    kind: str = Field(max_length=20)
    description: str = Field(max_length=20_000)


@app.post("/api/project/edit")
def project_edit(b: Card):
    if b.kind not in pj.KINDS:
        raise pj.Bad("Pick what kind of project it is.")
    pj.update_card(b.name, kind=b.kind, description=b.description.strip())
    return {"ok": True}


class Choice(BaseModel):
    name: str = Name
    doc: str = Field(max_length=40)
    needed: bool | None = None  # None: let the model decide again


@app.post("/api/project/plan")
def project_plan(b: Choice):
    brain.choose_doc(b.name, b.doc, b.needed)
    return brain.plan(b.name)


# ---------- files

@app.get("/api/file")
def file(project: str, path: str):
    return pj.read(project, path)


@app.get("/api/raw")
def raw(project: str, path: str):
    p = pj.locate(project, path)
    if not p.is_file():
        raise pj.Bad("That file is gone.")
    k = pj.kind(p.name)
    media = pj.IMAGES.get(k) or ("application/pdf" if k == "pdf" else "application/octet-stream")
    return FileResponse(p, media_type=media)


class Save(BaseModel):
    project: str = Name
    path: str = Field(max_length=1000)
    text: str = Field(max_length=pj.SMALL)
    hash: str | None = Field(None, max_length=64)


@app.post("/api/file/save")
def file_save(b: Save):
    return {"hash": pj.save(b.project, b.path, b.text, b.hash)}


class NewFile(BaseModel):
    project: str = Name
    path: str = Field(max_length=1000)


@app.post("/api/file/new")
def file_new(b: NewFile):
    if pj.locate(b.project, b.path).exists():
        raise pj.Bad("That file exists already.")
    h = pj.save(b.project, b.path, "")
    pj.set_origin(b.project, b.path, "me")
    return {"hash": h}


class FileOrigin(NewFile):
    value: str = Field(max_length=20)


@app.post("/api/file/origin")
def file_origin(b: FileOrigin):
    pj.set_origin(b.project, b.path, b.value)
    return {"ok": True}


@app.post("/api/file/remove")
def file_remove(b: NewFile):
    pj.remove_file(b.project, b.path)
    return {"ok": True}


@app.post("/api/upload")
async def upload(req: Request, project: str, name: str):
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > pj.BIG:
        raise HTTPException(413, "Files can be up to 200 MB.")
    to = pj.upload_target(project, name)
    tmp, got = to.with_name(f".up-{secrets.token_hex(6)}"), 0
    try:
        with open(tmp, "xb") as f:
            async for chunk in req.stream():
                got += len(chunk)
                if got > int(size):
                    raise HTTPException(413, "The file is bigger than it said.")
                await run_in_threadpool(f.write, chunk)
        if got != int(size):
            raise HTTPException(400, "The upload stopped early. Try again.")
        to = pj.upload_target(project, to.name)  # it may have been added meanwhile
        tmp.rename(to)
    finally:
        tmp.unlink(missing_ok=True)
    pj.update_card(project)
    return {"path": "sources/" + to.name}


# ---------- the AI's work, as jobs

class Project(BaseModel):
    project: str = Name


def _read_sources(project):
    def work(progress, stop):
        todo, pics = pj.unread_sources(project), 0
        for n, path in enumerate(todo, 1):
            if stop():
                raise brain.Trouble("Stopped.")
            progress(f"Reading {path.split('/', 1)[1]} ({n} of {len(todo)})")
            if pj.kind(path) in pj.IMAGES:
                if not brain.chosen()["vision"]:
                    pics += 1
                    continue
                brain.describe_picture(project, path, stop)
            else:
                pj.read_document(project, path)
        return {"read": len(todo) - pics, "pictures_waiting": pics}
    return work


@app.post("/api/read")
def read_sources(b: Project):
    pj.project_dir(b.project)
    return {"job": jobs.start("read", b.project, _read_sources(b.project))}


class Docs(Project):
    only: list[str] = Field([], max_length=20)


@app.post("/api/docs")
def write_docs(b: Docs):
    pj.project_dir(b.project)
    reader = _read_sources(b.project)

    def work(progress, stop):
        reader(progress, stop)  # what was added and not read yet comes first
        return brain.write_docs(b.project, progress, stop, set(b.only) or None)
    return {"job": jobs.start("docs", b.project, work)}


@app.post("/api/plan")
def make_plan(b: Project):
    pj.project_dir(b.project)
    reader = _read_sources(b.project)

    def work(progress, stop):
        reader(progress, stop)
        progress("Deciding which documents are needed")
        return brain.make_plan(b.project, stop)
    return {"job": jobs.start("plan", b.project, work)}


class Rewrite(Project):
    path: str = Field(max_length=1000)
    instruction: str = Field(min_length=1, max_length=2000)


@app.post("/api/rewrite")
def rewrite(b: Rewrite):
    pj.read(b.project, b.path)
    return {"job": jobs.start("rewrite:" + b.path, b.project, lambda progress, stop: (
        progress(f"Changing {b.path}…"), brain.rewrite(b.project, b.path, b.instruction.strip(), stop))[1])}


class Ask(Project):
    q: str = Field(min_length=1, max_length=4000)


@app.post("/api/chat")
def chat(b: Ask):
    pj.project_dir(b.project)

    def work(progress, stop):
        progress("Reading the project…")
        text = []

        def each(t):
            text.append(t)
            progress("Writing…", "".join(text))
        return brain.answer(b.project, b.q.strip(), each, stop)
    return {"job": jobs.start("chat", b.project, work)}


@app.get("/api/chat")
def chat_list(project: str):
    pj.project_dir(project)
    return brain.chats(project)


@app.post("/api/chat/clear")
def chat_clear(b: Project):
    pj.project_dir(b.project)
    brain.clear_chat(b.project)
    return {"ok": True}


# ---------- KiCad

@app.get("/api/kicad")
def kicad_view(project: str):
    pj.project_dir(project)
    st = kc.status()
    out = {"status": st, "library": st["installed"] and kc.library_ready(), "files": None, "proposal": design.proposal(project)}
    f = kc.files(project) if st["installed"] else None
    if not f:
        return out
    base = pj.project_dir(project)
    out["files"] = {k: v.relative_to(base).as_posix() for k, v in f.items() if v.exists()}
    out["open"] = kc.open_in_kicad(project)
    try:
        net = kc.netlist(project)
        out["parts"] = [p for p in net["parts"] if not p["ref"].startswith("#")]
        out["nets"] = [{"name": n["name"], "nodes": n["nodes"]} for n in net["nets"] if not n["name"].startswith("unconnected-")]
        out["board"] = kc.board_summary(project)
        out["changes"] = kc.changes(project)
    except kc.Trouble as e:
        out["problem"] = str(e)
    out["checks"] = kc.checks(project)
    return out


@app.post("/api/kicad/start")
def kicad_start(b: Project):
    with kc.busy(b.project):
        kc.start(b.project)
        kc.mark_seen(b.project)
    return {"ok": True}


@app.post("/api/kicad/library")
def kicad_library(_: dict = None):
    kc.need()
    return {"job": jobs.start("kicad-library", "", lambda progress, stop: kc.build_library(progress, stop), gpu=False)}


@app.get("/api/kicad/search")
def kicad_search(q: str, kind: str = "symbols"):
    if len(q) > 200:
        raise pj.Bad("Search with fewer words.")
    if not kc.library_ready():
        raise pj.Bad("KiCad's libraries are not indexed yet.")
    if kind == "footprints":
        return kc.search_footprints(q, 30)
    return [{**x, "footprints": kc.footprint_options(x)} for x in kc.search_symbols(q, 30)]


def _kicad_job(what, project, fn):
    pj.project_dir(project)
    kc.need()

    def work(progress, stop):
        with kc.busy(project):
            return fn(progress)
    return {"job": jobs.start("kicad:" + what, project, work, gpu=False)}


class Check(Project):
    what: str = Field(pattern="^(erc|drc)$")


@app.post("/api/kicad/check")
def kicad_check(b: Check):
    return _kicad_job(b.what, b.project, lambda progress: (progress("Checking…"), (kc.erc if b.what == "erc" else kc.drc)(b.project))[1])


@app.post("/api/kicad/board")
def kicad_board(b: Project):
    def fn(progress):
        got = kc.update_board(b.project, progress)
        kc.mark_seen(b.project)
        progress("Checking the board")
        got["drc"] = kc.drc(b.project)
        return got
    return _kicad_job("board", b.project, fn)


@app.post("/api/kicad/outputs")
def kicad_outputs(b: Project):
    return _kicad_job("outputs", b.project, lambda progress: kc.outputs(b.project, progress))


@app.get("/api/kicad/preview")
def kicad_preview(project: str, sheet: int = 0):
    with kc.busy(project):
        got = kc.preview(project)
    if not 0 <= sheet < len(got):
        raise pj.Bad("There is no such sheet.")
    return Response(got[sheet][1], media_type="image/svg+xml", headers={"x-sheets": str(len(got))})


class Draft(Project):
    request: str = Field("", max_length=4000)


@app.post("/api/kicad/draft")
def kicad_draft(b: Draft):
    pj.project_dir(b.project)
    kc.need()
    return {"job": jobs.start("kicad:draft", b.project, lambda progress, stop: design.draft(b.project, b.request, progress, stop))}


class Apply(Project):
    anyway: bool = False


@app.post("/api/kicad/apply")
def kicad_apply(b: Apply):
    pj.project_dir(b.project)
    kc.need()
    return {"job": jobs.start("kicad:apply", b.project,
                              lambda progress, stop: design.apply_proposal(b.project, progress, b.anyway), gpu=False)}


@app.post("/api/kicad/discard")
def kicad_discard(b: Project):
    design.drop_proposal(b.project)
    return {"ok": True}


class Steps(Project):
    steps: list[dict] = Field(max_length=50)


@app.post("/api/kicad/edit")
def kicad_edit(b: Steps):
    """A change the person asks for on the page (such as adding a part from the library search)."""
    with kc.busy(b.project):
        got = kc.apply(b.project, b.steps)
        kc.mark_seen(b.project)
    return got


@app.post("/api/kicad/undo")
def kicad_undo(b: Project):
    with kc.busy(b.project):
        got = kc.undo(b.project)
        kc.mark_seen(b.project)
    return got


@app.post("/api/kicad/seen")
def kicad_seen(b: Project):
    kc.mark_seen(b.project)
    return {"ok": True}


class Sheet(Project):
    url: str = Field(max_length=2000)
    name: str = Field("", max_length=120)


@app.post("/api/kicad/datasheet")
def kicad_datasheet(b: Sheet):
    pj.project_dir(b.project)
    return {"job": jobs.start("datasheet", b.project, lambda progress, stop: (
        progress("Downloading the datasheet"), design.datasheet(b.project, b.url, b.name))[1], gpu=False)}


@app.get("/api/job")
def job(id: str):
    return jobs.get(id)


@app.post("/api/job/stop")
def job_stop(b: Id):
    jobs.stop(b.id)
    return {"ok": True}


# ---------- 3D models: OpenSCAD code made into STL files

@app.get("/api/cad")
def cad_list(project: str):
    pj.project_dir(project)
    return {**cad.status(), "choice": choices.view(project), "shapes": art.helper_status().get("shapes") or {"ready": False, "missing": "TripoSR"},
            "models": cad.models(project),
            "jobs": [j for j in jobs.running(project) if j["what"].startswith("cad")]}


@app.get("/api/cad/model")
def cad_model(project: str, name: str):
    return cad.model(project, cad._check_name(name))


@app.get("/api/cad/stl")
def cad_stl(project: str, name: str):
    return FileResponse(cad.stl_file(project, name), media_type="model/stl", filename=f"{cad._check_name(name)}.stl")


class CadMake(Project):
    name: str = Field(max_length=60)
    request: str = Field(max_length=4000)


@app.post("/api/cad/make")
def cad_make(b: CadMake):
    pj.project_dir(b.project)
    name = cad._check_name(b.name)
    if not cad.status()["installed"]:
        raise pj.Bad("OpenSCAD is not installed on this computer. Run the installer with --cad: sudo bash install.sh --cad")
    return {"job": jobs.start("cad", b.project, lambda progress, stop: cad.make(b.project, name, b.request, progress, stop))}


class CadParams(Project):
    name: str = Field(max_length=60)
    values: dict[str, str | float | bool] = Field(max_length=60)


@app.post("/api/cad/params")
def cad_params(b: CadParams):
    pj.project_dir(b.project)
    values = {k: ("true" if v else "false") if isinstance(v, bool) else v for k, v in b.values.items()}
    return {"job": jobs.start("cad", b.project, lambda progress, stop: cad.set_params(b.project, b.name, values), gpu=False)}


class CadCode(Project):
    name: str = Field(max_length=60)
    code: str = Field(max_length=cad.MAX_CODE)


@app.post("/api/cad/code")
def cad_code(b: CadCode):
    pj.project_dir(b.project)
    cad._check_name(b.name)
    return {"job": jobs.start("cad", b.project, lambda progress, stop: cad.set_code(b.project, b.name, b.code), gpu=False)}


class CadName(Project):
    name: str = Field(max_length=60)


@app.post("/api/cad/remove")
def cad_remove(b: CadName):
    cad.remove(b.project, b.name)
    return {"ok": True}


# ---------- firmware: PlatformIO builds, uploads and the serial port

@app.get("/api/fw")
def fw_view(project: str):
    pj.project_dir(project)
    return {**firmware.view(project), "jobs": [j for j in jobs.running(project) if j["what"].startswith("fw")]}


@app.get("/api/fw/ports")
def fw_ports():
    return firmware.ports()


class FwSetup(Project):
    board: str = Field(max_length=40)
    framework: str = Field("", max_length=20)
    upload: str = Field("", max_length=20)


@app.post("/api/fw/setup")
def fw_setup(b: FwSetup):
    pj.project_dir(b.project)
    return firmware.setup(b.project, b.board, b.framework, b.upload)


class FwWrite(Project):
    request: str = Field(max_length=4000)


@app.post("/api/fw/write")
def fw_write(b: FwWrite):
    pj.project_dir(b.project)
    if not firmware.status()["installed"]:
        raise pj.Bad("PlatformIO is not installed on this computer. Run the installer with --firmware: sudo bash install.sh --firmware")
    return {"job": jobs.start("fw", b.project, lambda progress, stop: firmware.write(b.project, b.request, progress, stop))}


@app.post("/api/fw/build")
def fw_build(b: Project):
    pj.project_dir(b.project)
    return {"job": jobs.start("fw", b.project, lambda progress, stop: firmware.build(b.project, progress, stop), gpu=False)}


class FwCode(Project):
    code: str = Field(max_length=firmware.MAX_SOURCE)


@app.post("/api/fw/code")
def fw_code(b: FwCode):
    """Saves the main file and builds it."""
    pj.project_dir(b.project)
    firmware.save_code(b.project, b.code)
    return {"job": jobs.start("fw", b.project, lambda progress, stop: firmware.build(b.project, progress, stop), gpu=False)}


class FwPort(Project):
    port: str = Field("", max_length=240)


@app.post("/api/fw/upload")
def fw_upload(b: FwPort):
    pj.project_dir(b.project)
    return {"job": jobs.start("fw", b.project, lambda progress, stop: firmware.upload(b.project, b.port, progress, stop), gpu=False)}


class FwMonitor(FwPort):
    baud: int = 115200
    seconds: int = Field(20, ge=3, le=300)


@app.post("/api/fw/monitor")
def fw_monitor(b: FwMonitor):
    pj.project_dir(b.project)
    return {"job": jobs.start("fw:monitor", b.project,
                              lambda progress, stop: firmware.monitor(b.project, b.port, b.baud, b.seconds, progress, stop), gpu=False)}


# ---------- debugging: with a probe, and crashes from the serial output

@app.get("/api/fw/debug")
def fw_debug(project: str):
    pj.project_dir(project)
    return dbg.view(project)


class DbgProbe(Project):
    probe: str = Field(max_length=20)


class DbgBreak(Project):
    file: str = Field(max_length=300)
    line: int


class DbgWatch(Project):
    watches: list[str] = Field(max_length=10)


class DbgAct(Project):
    what: str = Field(max_length=10)
    level: int = 0


class DbgExplain(Project):
    what: str = Field(max_length=10)
    question: str = Field("", max_length=1000)


@app.post("/api/fw/debug/probe")
def fw_debug_probe(b: DbgProbe):
    return dbg.set_probe(b.project, b.probe)


@app.post("/api/fw/debug/break")
def fw_debug_break(b: DbgBreak):
    return dbg.toggle_break(b.project, b.file, b.line)


@app.post("/api/fw/debug/watch")
def fw_debug_watch(b: DbgWatch):
    return dbg.set_watches(b.project, b.watches)


@app.post("/api/fw/debug/start")
def fw_debug_start(b: Project):
    pj.project_dir(b.project)
    if not firmware.status()["installed"]:
        raise pj.Bad("PlatformIO is not installed on this computer. Run the installer with --firmware: sudo bash install.sh --firmware")
    return {"job": jobs.start("fw", b.project, lambda progress, stop: dbg.start(b.project, progress, stop), gpu=False)}


@app.post("/api/fw/debug/act")
def fw_debug_act(b: DbgAct):
    pj.project_dir(b.project)
    return dbg.act(b.project, b.what, b.level)


@app.post("/api/fw/debug/explain")
def fw_debug_explain(b: DbgExplain):
    pj.project_dir(b.project)
    return {"job": jobs.start("fw:explain", b.project, lambda progress, stop: dbg.explain(b.project, b.what, b.question, progress, stop))}


class Shape(Project):
    name: str = Field(max_length=60)
    picture: str = Field(max_length=2_900_000)
    longest: float = Field(100, ge=5, le=1000)
    detail: str = Field("fine", pattern="^(quick|fine)$")
    note: str = Field("", max_length=300)


@app.post("/api/cad/picture")
def cad_picture(b: Shape):
    pj.project_dir(b.project)
    name = cad._check_name(b.name)
    return {"job": jobs.start("cad", b.project, lambda progress, stop: cad.from_picture(
        b.project, name, b.picture, b.longest, b.detail, b.note, progress, stop))}


class ProjectModels(Project):
    logo: str | None = Field(None, max_length=200)
    image: str | None = Field(None, pattern="^(|z-image|sd-turbo)$")
    cad: str | None = Field(None, max_length=200)
    shape: str | None = Field(None, max_length=10)


@app.post("/api/choices")
def choose(b: ProjectModels):
    """Which models this project uses for logos, pictures and 3D."""
    pj.project_dir(b.project)
    return choices.save(b.project, b.model_dump(exclude={"project"}, exclude_none=True))


# ---------- art: logos, pictures, renders

@app.get("/api/art")
def art_view(project: str):
    pj.project_dir(project)
    return art.view(project)


@app.get("/api/art/file")
def art_file(project: str, name: str):
    p = art.file(project, name)
    return FileResponse(p, media_type="image/svg+xml" if p.suffix == ".svg" else "image/png",
                        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


class ArtLogo(Project):
    request: str = Field("", max_length=2000)
    count: int = Field(1, ge=1, le=3)


class ArtPicture(Project):
    request: str = Field(max_length=2000)
    size: str = Field("768x768", max_length=12)
    enrich: bool = True
    seed: int = Field(-1, ge=-1, le=2**31 - 1)
    start: str = Field("", max_length=2_900_000)
    strength: float = Field(0.6, ge=0.2, le=0.95)
    model: str = Field("", max_length=20)


class ArtName(Project):
    name: str = Field(max_length=90)


class ArtSvg(ArtName):
    svg: str = Field(max_length=300_000)


class ArtPng(Project):
    png: str = Field(max_length=2_900_000)
    source: str = Field("", max_length=200)


@app.post("/api/art/logo")
def art_logo(b: ArtLogo):
    pj.project_dir(b.project)
    return {"job": jobs.start("art", b.project, lambda progress, stop: art.logos(b.project, b.request, b.count, progress, stop))}


@app.post("/api/art/picture")
def art_picture(b: ArtPicture):
    pj.project_dir(b.project)
    if b.size not in art.SIZES:
        raise pj.Bad("Choose a size from the list.")
    return {"job": jobs.start("art", b.project, lambda progress, stop: art.picture(
        b.project, b.request, progress, stop, b.size, b.enrich, b.seed, b.start, b.strength, b.model))}


@app.post("/api/art/svg")
def art_svg(b: ArtSvg):
    return art.save_svg(b.project, b.name, b.svg)


@app.post("/api/art/render")
def art_render(b: ArtPng):
    return art.save_png(b.project, b.png, "render", b.source)


@app.post("/api/art/remove")
def art_remove(b: ArtName):
    art.remove(b.project, b.name)
    return art.view(b.project)


# ---------- parts that are not in KiCad's own library

@app.get("/api/parts")
def parts_list():
    sheets = []
    for x in ds.shelf():
        f = ds.facts_of((ds._index().get(x["path"]) or {}).get("hash")) if x["read"] else None
        sheets.append({"path": x["path"], "names": x["names"], "pins": len((f or {}).get("pins") or []) if f else None})
    return {"folder": str(kc.extra_dir()), "list": parts.listing(), "sheets": sheets,
            "jobs": [j for j in jobs.running("") if j["what"].startswith("parts:")]}


@app.post("/api/parts/upload")
async def parts_upload(req: Request, name: str):
    """A zip downloaded from SnapMagic, Ultra Librarian, Mouser and the like. It is read in a job, then deleted."""
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > parts.MAX_ZIP:
        raise HTTPException(413, "That file is too big.")
    if not name.lower().endswith(".zip"):
        raise pj.Bad("Add the zip file you downloaded.")
    tmp, got = config.STATE / f"parts-{secrets.token_hex(8)}.zip", 0
    try:
        with open(tmp, "xb") as f:
            async for chunk in req.stream():
                got += len(chunk)
                if got > int(size):
                    raise HTTPException(413, "The file is bigger than it said.")
                await run_in_threadpool(f.write, chunk)
        if got != int(size):
            raise HTTPException(400, "The upload stopped early. Try again.")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

    def work(progress, stop):
        try:
            with kc.busy("parts"):
                return parts.import_zip(tmp.read_bytes(), name[:120], progress)
        finally:
            tmp.unlink(missing_ok=True)
    return {"job": jobs.start("parts:import", "", work, gpu=False)}


class Lcsc(BaseModel):
    code: str = Field(max_length=20)


@app.post("/api/parts/lcsc")
def parts_lcsc(b: Lcsc):
    def work(progress, stop):
        with kc.busy("parts"):
            return parts.from_lcsc(b.code, progress)
    return {"job": jobs.start("parts:lcsc", "", work, gpu=False)}


class Draw(BaseModel):
    path: str = Field(max_length=1000)


@app.post("/api/parts/draw")
def parts_draw(b: Draw):
    ds.locate(b.path)

    def work(progress, stop):
        with kc.busy("parts"):
            return parts.make_symbol(b.path, progress, stop)
    return {"job": jobs.start("parts:draw", "", work)}


class LibId(BaseModel):
    lib_id: str = Field(max_length=300)


@app.post("/api/parts/check")
def parts_check(b: LibId):
    if b.lib_id.split(":")[0] not in parts.SOURCES:
        raise pj.Bad("Only parts added here are checked here.")
    return parts.recheck(b.lib_id)


@app.post("/api/parts/remove")
def parts_remove(b: LibId):
    with kc.busy("parts"):
        parts.remove(b.lib_id)
    return {"ok": True}


# ---------- the shared datasheet shelf

@app.get("/api/datasheets")
def datasheets(q: str = ""):
    return {"folder": str(ds.folder()), "list": ds.search(q[:200]) if q.strip() else ds.shelf(), "unread": len(ds.unread()),
            "jobs": [j for j in jobs.running("") if j["what"].startswith(("datasheets", "facts:"))]}


@app.post("/api/datasheets/read")
def datasheets_read(_: dict = None):
    return {"job": jobs.start("datasheets", "", lambda progress, stop: {"read": ds.read_new(progress, stop)}, gpu=False)}


# ---------- scanning: photos of a part on the printed sheet

@app.get("/api/scan")
def scan_list():
    return {**scan.status(), "scans": scan.scans(), "cad": cad.status()["installed"]}


@app.get("/api/scan/sheet")
def scan_sheet():
    return Response(scan.sheet_pdf(), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="scan-sheet.pdf"'})


@app.post("/api/scan/photo")
async def scan_photo(req: Request, view: str, scan_id: str = ""):
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > scan.MAX_PHOTO:
        raise HTTPException(413, "Photos can be up to 25 MB.")
    raw = bytearray()
    async for chunk in req.stream():
        raw += chunk
        if len(raw) > int(size):
            raise HTTPException(413, "The photo is bigger than it said.")
    if len(raw) != int(size):
        raise HTTPException(400, "The upload stopped early. Try again.")
    return await run_in_threadpool(scan.add_photo, bytes(raw), view, scan_id or None)


@app.get("/api/scan/image")
def scan_image(scan_id: str, n: int, kind: str = "found"):
    p = scan.image(scan_id, n, kind)
    return FileResponse(p, media_type="image/png" if p.suffix == ".png" else "image/jpeg")


class ScanId(BaseModel):
    scan_id: str = Field(max_length=16)


class ScanHeight(ScanId):
    height: str = Field(max_length=20)


class ScanPhoto(ScanId):
    n: int


class ScanProject(ScanId):
    project: str = Name
    new: bool = True
    kind: str = Field("part", max_length=20)
    description: str = Field("", max_length=4000)


@app.post("/api/scan/height")
def scan_height(b: ScanHeight):
    return scan.set_height(b.scan_id, b.height)


@app.post("/api/scan/photo/remove")
def scan_photo_remove(b: ScanPhoto):
    return scan.remove_photo(b.scan_id, b.n)


@app.post("/api/scan/remove")
def scan_remove(b: ScanId):
    scan.remove(b.scan_id)
    return {"ok": True}


@app.post("/api/scan/project")
def scan_project(b: ScanProject):
    scan.load(b.scan_id)
    if not b.new:
        pj.project_dir(b.project)
    return {"job": jobs.start("scan", b.project, lambda progress, stop: scan.to_project(
        b.scan_id, b.project, progress, b.kind, b.description, b.new), gpu=False)}


@app.post("/api/datasheets/upload")
async def datasheet_upload(req: Request, name: str):
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > 100_000_000:
        raise HTTPException(413, "Datasheets can be up to 100 MB.")
    to = ds.upload_target(name)
    tmp, got = to.with_name(f".up-{secrets.token_hex(6)}"), 0
    try:
        with open(tmp, "xb") as f:
            async for chunk in req.stream():
                got += len(chunk)
                if got > int(size):
                    raise HTTPException(413, "The file is bigger than it said.")
                if got == len(chunk) and not chunk.startswith(b"%PDF"):
                    raise HTTPException(415, "That is not a PDF.")
                await run_in_threadpool(f.write, chunk)
        if got != int(size):
            raise HTTPException(400, "The upload stopped early. Try again.")
        to = ds.upload_target(to.name)
        tmp.rename(to)
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": to.relative_to(ds.folder()).as_posix()}


class ShelfFile(BaseModel):
    path: str = Field(max_length=1000)


@app.get("/api/datasheets/file")
def datasheet_file(path: str):
    return FileResponse(ds.locate(path), media_type="application/pdf")


@app.get("/api/datasheets/facts")
def datasheet_facts(path: str):
    ds.locate(path)
    h = (ds._index().get(path) or {}).get("hash")
    return {"facts": ds.facts_of(h)}


@app.post("/api/datasheets/facts")
def datasheet_take_facts(b: ShelfFile):
    ds.locate(b.path)

    def work(progress, stop):
        if b.path in ds.unread():
            ds.read_new(progress, stop)
        h = (ds._index().get(b.path) or {}).get("hash")
        if not h:
            raise pj.Bad("That datasheet could not be read.")
        progress("Reading the key facts")
        ds.forget_facts(h)
        return ds.take_facts(h, ds.text_of(h), ds.FOLDER + "/" + b.path, stop)
    return {"job": jobs.start("facts:" + b.path, "", work)}


@app.post("/api/datasheets/remove")
def datasheet_remove(b: ShelfFile):
    ds.remove(b.path)
    return {"ok": True}


class UseSheet(Project):
    path: str = Field(max_length=1000)
    use: bool | None = None


@app.post("/api/project/sheet")
def project_sheet(b: UseSheet):
    pj.project_dir(b.project)
    ds.choose(b.project, b.path, b.use)
    return {"ok": True}


# ---------- settings

@app.get("/api/settings")
def settings_get():
    s = brain.settings()
    try:
        ms, problem = brain.models(), ""
    except brain.Trouble as e:
        ms, problem = [], str(e)
    names = [m["name"] for m in ms]
    return {**s, "tasks": brain.TASKS, "folders": brain.SPACE_FOLDERS, "available": ms, "problem": problem,
            "chosen": brain.chosen(names) if names else {t: "" for t in brain.TASKS}, "linked": len(brain.space_key()) >= 32,
            "suggested": brain._suggested() or config.DEFAULT_MODEL}


class Settings(BaseModel):
    models: dict[str, str] | None = None
    library: bool | None = None
    space: list[str] | None = Field(None, max_length=10)
    context: int | None = None
    parallel: bool | None = None


@app.post("/api/settings")
def settings_set(b: Settings):
    ch = {}
    if b.models is not None:
        names = [m["name"] for m in brain.models()]
        bad = [v for k, v in b.models.items() if k not in brain.TASKS or v and v not in names]
        if bad:
            raise pj.Bad("That model is not on this computer.")
        ch["models"] = {k: v for k, v in b.models.items() if v}
    if b.library is not None:
        ch["library"] = b.library
    if b.parallel is not None:
        ch["parallel"] = b.parallel
    if b.space is not None:
        ch["space"] = [x for x in b.space if x in brain.SPACE_FOLDERS]
    if b.context is not None:
        if b.context not in (4096, 8192, 16384, 32768):
            raise pj.Bad("Pick one of the sizes offered.")
        ch["context"] = b.context
    return brain.save_settings(**ch)


class Pull(BaseModel):
    name: str = Field(max_length=200)


@app.post("/api/pull")
def pull(b: Pull):
    name = b.name.strip()
    return {"job": jobs.start("pull:" + name, "", lambda progress, stop: brain.pull(name, progress), gpu=False)}


# ---------- from the chat page: words or /commands become one action (engineering/commands.py)

class Said(BaseModel):
    text: str = Field(min_length=1, max_length=cmd.LONGEST)


def _act(action, args, name):
    """Runs one action now. Returns {text} for what is answered at once, or {job, action} for work that goes on."""
    a = args
    job = lambda r: {"job": r["job"], "action": action}  # noqa: E731
    if action == "help":
        return {"text": cmd.help_text()}
    if action == "projects":
        ps = pj.projects()
        if not ps:
            return {"text": "There are no projects yet. Make one: /new device Lamp: a USB-C desk lamp"}
        return {"text": "\n".join(f"- {p['name']} · {pj.KINDS.get(p.get('kind'), 'Other')}" + (" (open)" if p["name"] == name else "") for p in ps)}
    if action == "open":
        cmd.set_current(a["project"])
        return {"text": f"Working on {a['project']} now.", "project": a["project"]}
    if action == "status":
        return {"text": cmd.status_text(name, project(name), jobs.running(name))}
    if action == "ask":
        return job(chat(Ask(project=name, q=a["text"][:4000])))
    if action in ("erc", "drc"):
        return job(kicad_check(Check(project=name, what=action)))
    if action == "stop":
        running = jobs.running(name)
        for j in running:
            jobs.stop(j["id"])
        return {"text": f"Stopping {len(running)} job{'s' if len(running) != 1 else ''}." if running else "Nothing is running on it."}
    if action == "new":
        made = project_new(NewProject(name=a["name"], kind=a["kind"], description=a.get("text", "")))["name"]
        cmd.set_current(made)
        return {"text": f"Made the project {made}, and it is open now." + ("" if a.get("text") else " Describe it: /describe and a few sentences."),
                "project": made}
    if action == "describe":
        project_edit(Card(name=name, kind=pj.card(name).get("kind", "other"), description=a["text"]))
        return {"text": "The description is changed."}
    if action == "delete":
        project_delete(One(name=a["project"]))
        if cmd.current() == a["project"] or name == a["project"]:
            cmd.set_current("")
        return {"text": f"{a['project']} is in Deleted. /restore {a['project']} brings it back.", "project": cmd.current()}
    if action == "restore":
        return {"text": f"{restore(Id(id=a['id']))['name']} is back."}
    if action == "setup":
        v = fw_setup(FwSetup(project=name, board=a["name"], framework=a.get("text", "")))
        return {"text": f"The board is {firmware.BOARDS[a['name']][0]}, with {v.get('framework') or 'its usual framework'}. Next, say what the firmware should do."}
    runs = {
        "read": lambda: read_sources(Project(project=name)), "plan": lambda: make_plan(Project(project=name)),
        "docs": lambda: write_docs(Docs(project=name)), "firmware": lambda: fw_write(FwWrite(project=name, request=a["text"])),
        "build": lambda: fw_build(Project(project=name)), "upload": lambda: fw_upload(FwPort(project=name, port=a.get("port", ""))),
        "monitor": lambda: fw_monitor(FwMonitor(project=name, seconds=a["seconds"])),
        "board": lambda: kicad_board(Project(project=name)), "outputs": lambda: kicad_outputs(Project(project=name)),
        "3d": lambda: cad_make(CadMake(project=name, name=a["name"], request=a["text"])),
        "logo": lambda: art_logo(ArtLogo(project=name, request=a.get("text", ""))),
        "picture": lambda: art_picture(ArtPicture(project=name, request=a["text"])),
        "datasheets": lambda: datasheets_read(), "lcsc": lambda: parts_lcsc(Lcsc(code=a["code"].upper())),
    }
    return job(runs[action]())


def _handle(action, args, name, reply="", rest=()):
    """Looking runs now; a change waits for Run. The rest are the steps after this one: the frame asks for them in turn."""
    action, args, name, what = cmd.prepare(action, args, name)
    if action in cmd.NEEDS_PROJECT and name != cmd.current():
        cmd.set_current(name)  # "build the lamp", then "now upload it"
    following = cmd.later(list(rest))
    more = {"next": following, "later": [cmd.ACTIONS[a][0].split(":")[0].split(" (")[0] for a, _ in rest]} if following else {}
    if cmd.ACTIONS[action][1]:
        return {"propose": cmd.propose(action, args, name, what, following), "what": what, "reply": reply, "project": name, **more}
    return {"project": name, "reply": reply, **_act(action, args, name), **more}


def _steps(said, steps, reply, name):
    """Plain words: the first step now. When something is missing, the answer is a question, and the next message can fill it in."""
    if not steps:
        cmd.remember(said, "nothing fitted")
        return {"text": reply or "I am not sure what to do with that. Say it another way, or type /help.", "project": name}
    (action, args), rest = steps[0], steps[1:]
    try:
        r = _handle(action, args, name, reply, rest)
    except pj.Bad as e:
        cmd.remember(said, f"not done ({action}), asked: {e}")
        return {"text": str(e), "project": name}
    cmd.remember(said, ", then ".join([r.get("what") or cmd.ACTIONS[action][0]] + r.get("later", [])))
    return r


@app.get("/api/cmd")
def cmd_state():
    return {"project": cmd.current(), "projects": [p["name"] for p in pj.projects()]}


@app.post("/api/cmd")
def cmd_say(b: Said):
    """A /command or an everyday phrase is understood here at once. Other words go to the model, as a job."""
    text, name = b.text.strip(), cmd.current()
    got = cmd.parse(text)
    if got:
        r = _handle(*got, name)
        cmd.remember(text, r.get("what") or cmd.ACTIONS[got[0]][0])
        return r
    got = cmd.quick(text)
    if got and got[0] == "yes" and (p := cmd.newest()):  # words never run a change: Run is shown again
        return {"propose": cmd.propose(p["action"], p["args"], p["project"], p["what"], p["next"]), "what": p["what"],
                "reply": "Click Run to start it.", "project": p["project"], **({"next": p["next"]} if p["next"] else {})}
    if got and got[0] == "no" and cmd.drop_all():
        return {"text": "All right, it will not run.", "project": name}
    if got and got[0] not in ("yes", "no"):
        return _steps(text, [got], "", name)

    def work(progress, stop):
        progress("Working out what you mean…")
        steps, reply = cmd.interpret(text, name, stop)
        if len(steps) == 1 and steps[0][0] == "ask" and name and not steps[0][1].get("project"):  # answered in this same turn of the model
            progress("Reading the project…")
            parts = []
            r = brain.answer(name, text, lambda t: (parts.append(t), progress("Writing…", "".join(parts))), stop)
            cmd.remember(text, "answered: " + r["text"][:300])
            return {"text": r["text"], "project": name}
        return _steps(text, steps, reply, name)
    return {"job": jobs.start("command", name, work), "action": "command"}


@app.post("/api/cmd/run")
def cmd_run(b: Id):
    """Run was clicked inside Engineering's frame."""
    p = cmd.take(b.id)
    return {"project": p["project"], **_act(p["action"], p["args"], p["project"])}


@app.post("/api/cmd/next")
def cmd_next(b: Id):
    """The step after one that went well. A change waits for its own Run."""
    steps = cmd.take_later(b.id)
    return _handle(*steps[0], cmd.current(), "", steps[1:])


class Done(BaseModel):
    job: str = Field(max_length=40)
    action: str = Field(max_length=20)


@app.post("/api/cmd/done")
def cmd_done(b: Done):
    """A finished job in a few lines."""
    j = jobs.get(b.job)
    if j["state"] == "failed":
        return {"text": j["error"] or "It did not work.", "failed": True}
    if j["state"] != "done":
        return {"text": j["step"], "waiting": True}
    r = j["result"]
    if b.action in ("command", "ask") or (isinstance(r, dict) and "text" in r and "sources" in r):
        return r if b.action == "command" else {"text": r.get("text", "")}
    return {"text": cmd.summary(b.action, r)}


class Kept(BaseModel):
    key: str = Field(pattern="^[0-9a-f]{32}$")
    entry: dict = Field(default_factory=dict)


@app.get("/api/cmd/log")
def cmd_log(key: str):
    return {"entry": cmd.log_get(key) if re.fullmatch(r"[0-9a-f]{32}", key) else None}


@app.post("/api/cmd/log")
def cmd_log_put(b: Kept):
    lines = b.entry.get("lines")
    if not isinstance(lines, list) or len(lines) > 40 or not all(isinstance(x, dict) for x in lines):
        raise pj.Bad("That cannot be kept.")
    keep = [{"kind": str(x.get("kind", ""))[:10], "text": str(x.get("text", ""))[:20000]} for x in lines]
    cmd.log_put(b.key, {"q": str(b.entry.get("q", ""))[:4000], "lines": keep, "time": time.time()})
    return {"ok": True}


@app.get("/{name:path}")
def page(name: str):
    if name not in PAGES:
        raise HTTPException(404, "Not found")
    return FileResponse(PAGES[name])


@app.head("/")
def head():
    return Response()
