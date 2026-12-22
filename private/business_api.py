"""The web addresses for personal details, companies, clients, invoices and portfolio."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import business as biz
from . import contacts as people
from . import cv, events, files, store, todo

api = APIRouter(prefix="/api")
S = Field("", max_length=1000)


class Interest(BaseModel):
    name: str = S
    keywords: list[str] = Field([], max_length=20)


class Period(BaseModel):
    start: str = S
    end: str = S
    now: bool = False
    place: str = S
    text: str = Field("", max_length=5000)


class Education(Period):
    school: str = S
    degree: str = S


class Experience(Period):
    kind: str = S
    title: str = S
    org: str = S
    link: str = S


class Skill(BaseModel):
    name: str = S
    detail: str = S


class Me(BaseModel):
    name: str = S
    email: str = S
    phone: str = S
    address: str = S
    tone: str = S
    tone_own: str = S
    interests: list[Interest] = Field([], max_length=40)
    headline: str = S
    links: str = S
    about: str = Field("", max_length=4000)
    education: list[Education] = Field([], max_length=50)
    experience: list[Experience] = Field([], max_length=100)
    skills: list[Skill] = Field([], max_length=150)
    other_emails: list[str] = Field([], max_length=biz.LISTS["other_emails"])
    other_phones: list[str] = Field([], max_length=biz.LISTS["other_phones"])
    usernames: list[str] = Field([], max_length=biz.LISTS["usernames"])
    other_links: list[str] = Field([], max_length=biz.LISTS["other_links"])
    social: dict[str, str] = Field({}, max_length=len(biz.SOCIAL))


@api.get("/me")
def me():
    return {**biz.me(), "tones": biz.TONES, "kinds": cv.KINDS, "social_names": biz.SOCIAL}


@api.post("/me")
def me_save(b: Me):
    biz.save_me(b.model_dump(exclude_unset=True))
    store.wake()
    return {"ok": True}


class Cv(BaseModel):
    lang: Literal["en", "et"] = "en"
    address: bool = True
    interests: bool = True


@api.post("/me/cv")
def me_cv(b: Cv):
    path = cv.export(b.lang, b.address, b.interests)
    store.wake()
    return {"path": path}


class Service(BaseModel):
    name: str = S
    description: str = Field("", max_length=2000)
    unit: str = S
    price: str = S


class Company(BaseModel):
    """Fields that are left out keep their saved value."""
    rev: int = 0
    name: str = S
    reg: str = S
    website: str = S
    email: str = S
    phone: str = S
    address: str = S
    vat_registered: bool = False
    vat_nr: str = S
    vat_text: str = S
    vat_rate: str = S
    bank_name: str = S
    bank: str = S
    iban: str = S
    swift: str = S
    last_number: str = S
    outside: str = S
    outside_year: str = S
    services: list[Service] = Field([], max_length=300)


@api.get("/companies")
def companies():
    return biz.companies()


@api.post("/companies")
def company_add(b: Company):
    i = biz.add_company(b.model_dump(exclude_unset=True))
    store.wake()
    return {"id": i}


@api.post("/company/{i}")
def company_save(i: str, b: Company):
    rev = biz.save_company(i, b.model_dump(exclude_unset=True))
    store.wake()
    return {"rev": rev}


async def _raw(req, most):
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > most:
        raise HTTPException(413, f"The file can be up to {most // 1_000_000} MB.")
    out = bytearray()
    async for x in req.stream():
        out += x
        if len(out) > most:
            raise HTTPException(413, "The file is too big.")
    return bytes(out)


@api.post("/company/{i}/logo")
async def logo_save(i: str, req: Request):
    raw = await _raw(req, 5_000_000)
    await run_in_threadpool(biz.set_logo, i, raw)
    return {"ok": True}


@api.get("/company/{i}/logo")
def logo(i: str):
    p = biz.logo(i)
    if not p:
        raise HTTPException(404, "No logo yet")
    return FileResponse(p, media_type="image/png")


class Client(BaseModel):
    id: str = S
    name: str = S
    contact: str = S
    address: str = S
    reg: str = S
    vat: str = S
    email: str = S
    phone: str = S


@api.post("/company/{i}/client")
def client_save(i: str, b: Client):
    c = biz.save_client(i, b.model_dump())
    store.wake()
    return c


class Id(BaseModel):
    id: str = Field(max_length=40)


@api.post("/company/{i}/client/remove")
def client_remove(i: str, b: Id):
    biz.remove_client(i, b.id)
    store.wake()
    return {"ok": True}


def _table(raw, kind):
    """Spreadsheets can be broken or harmful, so a short separate process reads them."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ("table." + kind)
        p.write_bytes(raw)
        try:
            r = subprocess.run([sys.executable, "-m", "app.extract", str(p), "--table"], capture_output=True, timeout=90,
                               cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONUTF8": "1"})
            return json.loads(r.stdout) if r.returncode == 0 else []
        except (subprocess.TimeoutExpired, ValueError):
            return []


@api.post("/company/{i}/clients/read")
async def clients_read(i: str, req: Request, name: str = ""):
    kind = store.kind(name)
    if kind not in ("xlsx", "csv"):
        raise files.Bad("Choose an Excel (.xlsx) or CSV file.")
    raw = await _raw(req, 5_000_000)
    return biz.read_clients(await run_in_threadpool(_table, raw, kind))


class Clients(BaseModel):
    clients: list[Client] = Field(max_length=1000)


@api.post("/company/{i}/clients/add")
def clients_add(i: str, b: Clients):
    n = biz.add_clients(i, [c.model_dump() for c in b.clients])
    store.wake()
    return {"added": n}


class Line(BaseModel):
    heading: bool = False
    text: str = S
    date: str = S
    qty: str = S
    unit: str = S
    price: str = S
    link: str = S
    note: str = S


class Invoice(BaseModel):
    key: str = S
    client: str = S
    date: str = S
    due: str = S
    lang: str = "et"
    discount: str = S
    vat: str = S
    note: str = S
    agree: bool = False
    lines: list[Line] = Field(max_length=200)


@api.get("/company/{i}/invoices")
def invoices(i: str):
    return biz.invoices(i)


@api.post("/company/{i}/invoice/check")
def invoice_check(i: str, b: Invoice):
    return biz.check(i, b.model_dump())


@api.post("/company/{i}/invoice/preview")
def invoice_preview(i: str, b: Invoice):
    return Response(biz.preview(i, b.model_dump()), media_type="application/pdf")


@api.post("/company/{i}/invoice")
def invoice(i: str, b: Invoice):
    try:
        r = biz.export(i, b.model_dump())
    except biz.Ask as e:
        raise HTTPException(409, str(e))
    store.wake()
    return r


class Cancel(BaseModel):
    number: str = Field(max_length=20)
    on: bool


@api.post("/company/{i}/invoice/cancel")
def invoice_cancel(i: str, b: Cancel):
    biz.cancel(i, b.number, b.on)
    store.wake()
    return {"ok": True}


class Picture(BaseModel):
    name: str = Field(max_length=200)
    about: str = S


class Entry(BaseModel):
    title: str = S
    company: str = S
    client: str = S
    date: str = S
    role: str = S
    skills: str = S
    link: str = S
    public: bool = False
    problem: str = Field("", max_length=6000)
    did: str = Field("", max_length=6000)
    result: str = Field("", max_length=6000)
    pictures: list[Picture] = Field([], max_length=30)


@api.post("/portfolio")
def portfolio(b: Entry):
    r = biz.add_portfolio(b.model_dump())
    store.wake()
    return r


class Contact(BaseModel):
    id: str = Field("", max_length=40)
    origin: str = Field("", pattern="^(obtained|me|ai|)$")
    first: str = S
    last: str = S
    relationship: str = S
    birthday: str = S
    address: str = S
    companies: list[str] = Field([], max_length=people.LISTS["companies"])
    personal_emails: list[str] = Field([], max_length=people.LISTS["personal_emails"])
    business_emails: list[str] = Field([], max_length=people.LISTS["business_emails"])
    phones: list[str] = Field([], max_length=people.LISTS["phones"])
    social: list[str] = Field([], max_length=people.LISTS["social"])


@api.get("/contacts")
def contacts():
    return {"contacts": people.contacts(), "lists": people.LISTS}


@api.post("/contact")
def contact_save(b: Contact):
    c = people.save(b.model_dump())
    store.wake()
    return c


@api.post("/contact/remove")
def contact_remove(b: Id):
    people.remove(b.id)
    store.wake()
    return {"ok": True}


@api.post("/contacts/read")
async def contacts_read(req: Request, name: str = ""):
    kind = store.kind(name)
    if kind not in ("vcf", "csv", "xlsx"):
        raise files.Bad("Choose a contacts file: vCard (.vcf), CSV or Excel (.xlsx).")
    raw = await _raw(req, 100_000_000 if kind == "vcf" else 5_000_000)  # iCloud puts every photo in the file
    return await run_in_threadpool(people.read, raw, kind)


class Contacts(BaseModel):
    contacts: list[Contact] = Field(max_length=people.MOST)


@api.post("/contacts/add")
def contacts_add(b: Contacts):
    n = people.add_many([c.model_dump(exclude={"id"}) for c in b.contacts])
    store.wake()
    return {"added": n}


class Event(BaseModel):
    id: str = Field("", max_length=40)
    title: str = S
    date: str = S
    end_date: str = S
    start: str = S
    end: str = S
    repeat: str = S
    until: str = S
    place: str = S
    notes: str = Field("", max_length=2000)
    uid: str = S


@api.get("/events")
def events_list(start: str, end: str):
    from datetime import date
    a, b = date.fromisoformat(events.day(start)), date.fromisoformat(events.day(end))
    return {"items": events.occurrences(a, b), "repeats": events.REPEATS}


@api.post("/event")
def event_save(b: Event):
    e = events.save(b.model_dump(exclude_unset=True, exclude={"uid"}))  # an imported event keeps its uid
    store.wake()
    return e


@api.post("/event/remove")
def event_remove(b: Id):
    events.remove(b.id)
    store.wake()
    return {"ok": True}


@api.post("/events/read")
async def events_read(req: Request, name: str = ""):
    if store.kind(name) != "ics":
        raise files.Bad("Choose a calendar file (.ics). In Google Calendar: Settings, Import and export, Export.")
    return await run_in_threadpool(events.read, await _raw(req, 5_000_000))


class Events(BaseModel):
    events: list[Event] = Field(max_length=events.MOST)


@api.post("/events/add")
def events_add(b: Events):
    n = events.add_many([e.model_dump(exclude={"id"}) for e in b.events])
    store.wake()
    return {"added": n}


class TodoList(BaseModel):
    id: str = Field("", max_length=40)
    name: str = S
    home: bool = None


class TodoItem(BaseModel):
    list: str = Field(max_length=40)
    id: str = Field("", max_length=40)
    text: str = S
    done: bool = False
    due: str = S
    note: str = Field("", max_length=1000)


class TodoRef(BaseModel):
    list: str = Field(max_length=40)
    id: str = Field("", max_length=40)


@api.get("/todo")
def todo_lists():
    return todo.lists()


@api.post("/todo/list")
def todo_list_save(b: TodoList):
    x = todo.save_list(b.model_dump(exclude_none=True))
    store.wake()
    return x


@api.post("/todo/list/remove")
def todo_list_remove(b: Id):
    todo.remove_list(b.id)
    store.wake()
    return {"ok": True}


@api.post("/todo/item")
def todo_item_save(b: TodoItem):
    it = todo.save_item(b.list, b.model_dump(exclude_unset=True, exclude={"list"}))
    store.wake()
    return it


@api.post("/todo/item/remove")
def todo_item_remove(b: TodoRef):
    todo.remove_item(b.list, b.id)
    store.wake()
    return {"ok": True}


@api.post("/todo/clear")
def todo_clear(b: TodoRef):
    todo.clear_done(b.list)
    store.wake()
    return {"ok": True}


# the buttons on a card that Ask made (see actions.py). Only a click inside My Space reaches these: the chat page has no key.
class Nothing(BaseModel):
    pass


def _draft(i):
    if not re.fullmatch(r"[0-9a-f]{24}", i):
        raise files.Bad("This draft is gone. Ask again.")
    from . import actions
    return actions


@api.post("/action/{i}/preview")
def action_preview(i: str, _: Nothing):
    return Response(_draft(i).preview(i), media_type="application/pdf")


@api.post("/action/{i}/do")
def action_do(i: str, _: Nothing):
    try:
        return _draft(i).save(i)
    except biz.Ask as e:
        raise files.Bad(str(e))


@api.post("/action/{i}/cancel")
def action_cancel(i: str, _: Nothing):
    _draft(i)._drafts.pop(i, None)
    return {"ok": True}
