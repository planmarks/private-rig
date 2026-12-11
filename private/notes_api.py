"""Notes: the web addresses."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import notes as nt

api = APIRouter(prefix="/api/notes")


@api.get("")
def overview():
    return {"notes": nt.notes(), "tags": nt.tags()}


@api.get("/one")
def one(path: str):
    return nt.get(path)


class New(BaseModel):
    title: str = Field("", max_length=300)
    body: str = Field("", max_length=nt.BIG)
    tags: list[str] = Field([], max_length=40)


@api.post("/new")
def new(b: New):
    return nt.create(b.title, b.body, b.tags)


class Change(New):
    path: str = Field(max_length=2000)
    hash: str = Field(max_length=100)


@api.post("/save")
def save(b: Change):
    return nt.update(b.path, b.hash, b.title, b.body, b.tags)


class Tick(BaseModel):
    path: str = Field(max_length=2000)
    hash: str = Field(max_length=100)
    box: int = Field(ge=0, le=100_000)  # which checkbox, counted from the top of the text
    done: bool


@api.post("/tick")
def tick(b: Tick):
    return nt.tick(b.path, b.hash, b.box, b.done)
