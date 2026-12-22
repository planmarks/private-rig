"""Topics and links between files: the web addresses."""
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import files, links, notes, topics as tp

api = APIRouter(prefix="/api")
P = Annotated[str, Field(max_length=2000)]


@api.get("/topics")
def overview():
    return tp.topics()


@api.get("/topics/one")
def one(path: str):
    return tp.get(path)


class New(BaseModel):
    title: str = Field("", max_length=150)
    body: str = Field("", max_length=notes.BIG)


@api.post("/topics/new")
def new(b: New):
    return tp.create(b.title, b.body)


class Change(New):
    path: P
    hash: str = Field(max_length=100)


@api.post("/topics/save")
def save(b: Change):
    return tp.save(b.path, b.hash, b.title, b.body)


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
    files.locate(path)
    return links.around(path)


@api.get("/choose")
def choose(q: str = ""):
    return links.choose(q[:200])
