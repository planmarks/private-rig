"""The web addresses for Markets: holdings, prices, charts and imports."""
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import files, store
from . import market as mk

api = APIRouter(prefix="/api")
S = Field("", max_length=200)
Num = float | str


class Holding(BaseModel):
    id: str = Field("", max_length=40)
    symbol: str = Field("", max_length=20)
    name: str = S
    kind: str = Field("stock", max_length=20)
    platform: str = S
    amount: Num = 0
    cost: Num = ""
    currency: str = Field("", max_length=8)
    value: Num = ""
    note: str = Field("", max_length=1000)


class Id(BaseModel):
    id: str = Field(max_length=40)


@api.get("/market")
def market_values(online: bool = True):
    return mk.values(online=online)


@api.post("/market/holding")
def market_save(b: Holding):
    h = mk.save(b.model_dump(exclude_unset=True))
    store.wake()
    return h


@api.post("/market/holding/remove")
def market_remove(b: Id):
    mk.remove(b.id)
    store.wake()
    return {"ok": True}


class Trade(BaseModel):
    id: str = Field(max_length=40)
    op: Literal["buy", "sell", "set"]
    amount: Num
    price: Num = ""


@api.post("/market/trade")
def market_trade(b: Trade):
    h = next((x for x in mk.holdings() if x["id"] == b.id), None)
    if not h:
        raise files.Bad("That holding is gone. Reload the page.")
    amount = mk.number(b.amount, "Amount")
    if amount is None or amount <= 0 and b.op != "set":
        raise files.Bad("Give an amount above zero.")
    x = mk.trade(b.op, h, amount, mk.number(b.price, "Price", ""))
    store.wake()
    return {"holding": x}


class Base(BaseModel):
    base: str = Field(max_length=3)


@api.post("/market/base")
def market_base(b: Base):
    mk.set_base(b.base)
    store.wake()
    return {"ok": True}


@api.get("/market/find")
def market_find(q: str):
    from .incognito import Off
    if not q.strip():
        return []
    try:
        return mk.search(q)
    except Off as e:
        raise files.Bad(str(e))


@api.get("/market/chart")
def market_chart(span: Literal["1mo", "6mo", "1y", "5y"] = "1y", symbol: str = ""):
    return mk.chart(span, symbol)


@api.post("/market/read")
async def market_read(req: Request, name: str = "", platform: str = ""):
    from .business_api import _raw
    kind = store.kind(name)
    if kind not in ("csv", "xlsx"):
        raise files.Bad("Choose a CSV or Excel (.xlsx) file, as your platform exports its holdings.")
    raw = await _raw(req, 5_000_000)
    return await run_in_threadpool(mk.read, raw, kind, platform)


class Mirror(BaseModel):
    platform: str = S
    replace: bool = True
    holdings: list[Holding] = Field(max_length=mk.MOST)


@api.post("/market/import")
def market_import(b: Mirror):
    r = mk.mirror(b.platform, [h.model_dump(exclude={"id"}) for h in b.holdings], b.replace)
    store.wake()
    return r
