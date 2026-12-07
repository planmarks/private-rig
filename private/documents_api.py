"""Documents: review a file, or fill in a Word template."""
from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import business as biz
from . import contacts as people
from . import documents as dc
from . import files

api = APIRouter(prefix="/api/docs")


@api.get("")
def overview():
    cos = biz.companies()["companies"]
    return {"checklists": dc.checklists(), "files": dc.documents(), "sources": dc.SOURCES,
            "companies": [{"id": c.get("id"), "name": c.get("name", ""),
                           "clients": [{"id": x.get("id"), "name": x.get("name", "")} for x in c.get("clients") or []]} for c in cos],
            "contacts": [{"id": c["id"], "name": people.name(c) or "(no name)"} for c in people.contacts()],
            "job": dc.job()}


class Checklists(BaseModel):
    checklists: dict[str, list[str]]


@api.post("/checklists")
def save_checklists(b: Checklists):
    return {"checklists": dc.save_checklists(b.checklists)}


class Review(BaseModel):
    path: str = Field(max_length=2000)
    checklist: str = Field(max_length=60)
    comments: bool = True


@api.post("/review")
def review(b: Review):
    return dc.review(b.path, b.checklist, b.comments)


@api.get("/job")
def job():
    return dc.job()


@api.post("/stop")
def stop():
    return dc.stop()


class Path_(BaseModel):
    path: str = Field(max_length=2000)


@api.post("/fields")
def fields(b: Path_):
    return dc.fields(b.path)


class Choice(BaseModel):
    source: str = Field("", max_length=40)
    instruction: str = Field("", max_length=300)


class Preview(BaseModel):
    path: str = Field(max_length=2000)
    chosen: dict[str, Choice] = {}
    company: str = Field("", max_length=20)
    client: str = Field("", max_length=20)
    contact: str = Field("", max_length=40)
    notes: str = Field("", max_length=6000)
    typed: dict[str, str] = {}


@api.post("/preview")
async def preview(b: Preview):
    from .ask import Trouble
    if len(b.chosen) > 200 or len(b.typed) > 200:
        raise files.Bad("This template has too many fields.")
    try:
        return await dc.preview(b.path, {k: v.model_dump() for k, v in b.chosen.items()}, b.company, b.client, b.contact,
                                b.notes, b.typed)
    except Trouble as e:
        raise files.Bad(str(e))


class Make(BaseModel):
    path: str = Field(max_length=2000)
    values: dict[str, str] = {}
    name: str = Field("", max_length=150)


@api.post("/make")
async def make(b: Make):
    if len(b.values) > 200:
        raise files.Bad("This template has too many fields.")
    return await run_in_threadpool(dc.make, b.path, b.values, b.name)
