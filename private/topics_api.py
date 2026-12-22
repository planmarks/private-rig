"""Topics and links between files: the web addresses."""
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import ask, connect, files, links, notes, origins, refs, topics as tp

api = APIRouter(prefix="/api")
P = Annotated[str, Field(max_length=2000)]


@api.get("/topics")
def overview():
    return tp.topics()


@api.get("/topics/map")
def graph():
    return tp.graph()


@api.get("/topics/one")
def one(path: str):
    return tp.get(path)


class New(BaseModel):
    title: str = Field("", max_length=150)
    body: str = Field("", max_length=notes.BIG)
    parent: P | None = None  # the topic this one is under; "" for none


@api.post("/topics/new")
def new(b: New):
    return tp.create(b.title, b.body, b.parent or "")


class Change(New):
    path: P
    hash: str = Field(max_length=100)


@api.post("/topics/save")
def save(b: Change):
    return tp.save(b.path, b.hash, b.title, b.body, b.parent)


class Tick(BaseModel):
    path: P
    hash: str = Field(max_length=100)
    box: int = Field(ge=0, le=100_000)
    done: bool


@api.post("/topics/tick")
def tick(b: Tick):
    return tp.tick(b.path, b.hash, b.box, b.done)


class Add(BaseModel):
    topic: P
    paths: list[P] = Field(max_length=1000)


@api.post("/topics/add")
def add(b: Add):
    return {"added": tp.add(b.topic, b.paths)}


class Item(BaseModel):
    topic: P
    target: P  # the link as written on the topic page, or the file's path
    why: str = Field("", max_length=1000)
    new: P = ""


@api.post("/topics/remove")
def remove(b: Item):
    tp.remove(b.topic, b.target)
    return {"ok": True}


@api.post("/topics/why")
def why(b: Item):
    tp.explain(b.topic, b.target, b.why)
    return {"ok": True}


@api.post("/topics/repoint")
def repoint(b: Item):
    tp.repoint(b.topic, b.target, b.new)
    return {"ok": True}


@api.get("/links")
def around(path: str):
    """What a file or thing belongs to: its topics, the pages that link to it, and what it is linked to."""
    if not links.REF.match(path):
        files.locate(path)
    return {**links.around(path), "linked": connect.of(path)}


@api.get("/choose")
def choose(q: str = "", what: str = "file"):
    """what: file, contact, map, library, incognito, or empty for all of them."""
    return refs.choose(q[:200], what)


@api.get("/thing")
def thing(path: str):
    """One person, place, Library book, finding or project: its name and what is known about it."""
    if not links.REF.match(path) or not refs.good(path):
        raise files.Bad("That is not something here.")
    return refs.Known().info(path)


class Pair(BaseModel):
    a: P
    b: P
    why: str = Field("", max_length=1000)
    quote: str = Field("", max_length=10_000)
    quoted: P = ""  # which of the two the quote is from
    place: str = Field("", max_length=200)
    ai: bool = False


@api.post("/links/add")
def link_add(b: Pair):
    connect.add(b.a, b.b, b.why, b.quote, b.quoted, b.place, b.ai)
    return {"ok": True}


class One(BaseModel):
    id: str = Field(max_length=40)
    why: str = Field("", max_length=1000)


@api.post("/links/remove")
def link_remove(b: One):
    connect.remove(b.id)
    return {"ok": True}


@api.post("/links/why")
def link_why(b: One):
    connect.explain(b.id, b.why)
    return {"ok": True}


class Path_(BaseModel):
    path: P


@api.post("/links/suggest")
async def link_suggest(b: Path_):
    """Files that may belong with this one. Nothing is saved: the owner picks."""
    try:
        return await connect.suggest(b.path)
    except ask.Trouble as e:
        raise files.Bad(str(e))


@api.get("/links/text")
def link_text(path: str, q: str = ""):
    """The text of a file in pieces, to choose a quote from."""
    return connect.quotable(path, q[:200])


class Origin(BaseModel):
    paths: list[P] = Field(max_length=1000)
    value: str = Field(max_length=20)


@api.post("/origin")
def origin(b: Origin):
    for p in b.paths:
        origins.change(p, b.value)
    return {"ok": True}
