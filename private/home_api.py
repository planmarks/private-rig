"""Home: the web addresses for Home Assistant."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import files
from . import home as hm

api = APIRouter(prefix="/api/home")
EID = Field(max_length=255, pattern=r"^(automation|script)\.[a-z0-9_]+$")


@api.get("")
def overview():
    return hm.settings()


class Connect(BaseModel):
    url: str = Field(max_length=200)
    token: str = Field("", max_length=1000)
    insecure: bool = False


@api.post("/connect")
def connect(b: Connect):
    return hm.connect(b.url, b.token, b.insecure)


@api.post("/forget")
def forget():
    return hm.forget()


@api.post("/sync")
def sync():
    return hm.sync()


class Rule(BaseModel):
    entity_id: str = EID
    hidden: bool | None = None
    conditions: bool | None = None


@api.post("/rule")
def rule(b: Rule):
    return hm.rule(b.entity_id, b.hidden, b.conditions)


class Run(BaseModel):
    entity_id: str = EID
    by: str = Field("button", pattern=r"^(button|ai)$")


@api.post("/run")
def run(b: Run):
    return hm.run(b.entity_id, b.by)


class Switch(BaseModel):
    entity_id: str = EID
    on: bool


@api.post("/switch")
def switch(b: Switch):
    return hm.switch(b.entity_id, b.on)


class Pick(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@api.post("/pick")
async def pick(b: Pick):
    from .ask import Trouble
    try:
        return await hm.pick(b.text)
    except Trouble as e:
        raise files.Bad(str(e))
