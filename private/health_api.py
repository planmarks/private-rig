"""The web addresses for Fitness: food, lab tests, body metrics and medical records."""
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import files, store
from . import health as hl

api = APIRouter(prefix="/api/health")
S = Field("", max_length=500)
Num = float | str


class Id(BaseModel):
    id: str = Field(max_length=40)


def _done(x):
    store.wake()
    return x


async def _model_call(coro):
    from .ask import Trouble
    try:
        return await coro
    except Trouble as e:
        raise files.Bad(str(e))


@api.get("")
def overview():
    return {"markers": [{k: m[k] for k in ("key", "name", "unit", "low", "high")} for m in hl.MARKER.values()],
            "metrics": list(hl.METRIC.values()), "nutrients": [{"key": k, "name": n, "unit": u} for k, n, u in hl.NUTRIENTS],
            "meals": list(hl.MEALS), "records": list(hl.RECORDS)}


# ---------- food

@api.get("/food")
def food(day: str = ""):
    on = hl._day(day)
    d = hl.data()
    week = []
    for n in range(13, -1, -1):
        x = (date.fromisoformat(on) - timedelta(days=n)).isoformat()
        week.append({"date": x, **hl.day_totals(d["meals"], x)})
    rows = [m for m in d["meals"] if m["date"] == on]
    return {"date": on, "meals": [{**m, "totals": hl.totals(m["items"])} for m in rows], "totals": hl.day_totals(rows, on),
            "goals": d["goals"], "days": week}


class Item(BaseModel):
    name: str = Field("", max_length=200)
    amount: str = Field("", max_length=100)
    kcal: Num = ""
    protein: Num = ""
    carbs: Num = ""
    fat: Num = ""
    fibre: Num = ""
    sugar: Num = ""
    salt: Num = ""


class Meal(BaseModel):
    id: str = Field("", max_length=40)
    date: str = Field("", max_length=20)
    time: str = Field("", max_length=20)
    meal: str = Field("", max_length=20)
    text: str = S
    items: list[Item] = Field([], max_length=60)
    photo: str = Field("", max_length=500)
    estimated: bool = False
    note: str = Field("", max_length=1000)


@api.post("/meal")
def meal_save(b: Meal):
    return _done(hl.save_meal(b.model_dump(exclude_unset=True)))


@api.post("/meal/remove")
def meal_remove(b: Id):
    hl.remove("meals", b.id)
    return _done({"ok": True})


class Estimate(BaseModel):
    text: str = S
    photo: str = Field("", max_length=500)


@api.post("/meal/estimate")
async def meal_estimate(b: Estimate):
    return await _model_call(hl.estimate(b.text, b.photo))


class Goals(BaseModel):
    kcal: Num = ""
    protein: Num = ""
    carbs: Num = ""
    fat: Num = ""
    fibre: Num = ""
    sugar: Num = ""
    salt: Num = ""


@api.post("/goals")
def goals(b: Goals):
    return hl.set_goals(b.model_dump())


# ---------- lab tests

@api.get("/labs")
def labs():
    return hl.labs_view()


class Lab(BaseModel):
    id: str = Field("", max_length=40)
    date: str = Field("", max_length=20)
    marker: str = Field("", max_length=120)
    value: Num = ""
    unit: str = Field("", max_length=20)
    low: Num = ""
    high: Num = ""
    lab: str = Field("", max_length=100)
    source: str = Field("", max_length=500)
    note: str = S


@api.post("/lab")
def lab_save(b: Lab):
    return _done(hl.save_lab(b.model_dump(exclude_unset=True)))


class Labs(BaseModel):
    results: list[Lab] = Field(max_length=200)


@api.post("/labs")
def labs_save(b: Labs):
    return _done({"saved": hl.save_labs([r.model_dump() for r in b.results])})


@api.post("/lab/remove")
def lab_remove(b: Id):
    hl.remove("labs", b.id)
    return _done({"ok": True})


class Report(BaseModel):
    path: str = Field(max_length=500)


@api.post("/labs/read")
async def labs_read(b: Report):
    return await _model_call(hl.read_report(b.path))


# ---------- body metrics

@api.get("/metrics")
def metrics():
    return hl.metrics_view()


class Metric(BaseModel):
    id: str = Field("", max_length=40)
    date: str = Field("", max_length=20)
    key: str = Field("", max_length=20)
    value: Num = ""
    note: str = S


@api.post("/metric")
def metric_save(b: Metric):
    return _done(hl.save_metric(b.model_dump(exclude_unset=True)))


@api.post("/metric/remove")
def metric_remove(b: Id):
    hl.remove("metrics", b.id)
    return _done({"ok": True})


# ---------- medical records

@api.get("/records")
def records():
    return hl.data()["records"][::-1]


class Record(BaseModel):
    id: str = Field("", max_length=40)
    date: str = Field("", max_length=20)
    kind: str = Field("", max_length=20)
    title: str = S
    place: str = S
    text: str = Field("", max_length=20000)
    files: list[str] = Field([], max_length=30)


@api.post("/record")
def record_save(b: Record):
    return _done(hl.save_record(b.model_dump(exclude_unset=True)))


@api.post("/record/remove")
def record_remove(b: Id):
    hl.remove("records", b.id)
    return _done({"ok": True})


# ---------- photos and reports

@api.post("/upload")
async def upload(req: Request, kind: Literal["meal", "lab", "record"], name: str):
    from .business_api import _raw
    raw = await _raw(req, 25_000_000)
    return _done({"path": await run_in_threadpool(hl.put_file, kind, name.strip()[:150], raw)})
