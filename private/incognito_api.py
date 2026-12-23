"""Web addresses for the password vault and the Incognito tab."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import business as biz
from . import dossier, household, letters, vault
from . import incognito as inc

async def whose(person: str = ""):
    """?person= says whose details and results a request is about; without it, yours."""
    with inc.person(person[:20]):
        yield


api = APIRouter(prefix="/api", dependencies=[Depends(whose)])


# ---------- password vault

class VaultPassword(BaseModel):
    password: str = Field(min_length=1, max_length=500)


class Entry(BaseModel):
    where: str = Field("", max_length=200)
    password: str = Field("", max_length=500)


class Entries(BaseModel):
    entries: list[Entry] = Field([], max_length=1000)


class NewPassword(BaseModel):
    old: str = Field(min_length=1, max_length=500)
    new: str = Field(min_length=1, max_length=500)


@api.get("/vault")
def vault_state():
    return vault.state()


@api.get("/vault/entries")
def vault_entries():
    return {"entries": vault.entries()}  # only while open


@api.post("/vault/create")
async def vault_create(b: VaultPassword):
    return {"entries": await run_in_threadpool(vault.create, b.password)}  # scrypt takes a moment


@api.post("/vault/unlock")
async def vault_unlock(b: VaultPassword):
    return {"entries": await run_in_threadpool(vault.unlock, b.password)}


@api.post("/vault/save")
def vault_save(b: Entries):
    return {"entries": vault.save([e.model_dump() for e in b.entries])}


@api.post("/vault/password")
async def vault_password(b: NewPassword):
    await run_in_threadpool(vault.change, b.old, b.new)
    return {"ok": True}


class Nothing(BaseModel):
    pass


@api.post("/vault/lock")
def vault_lock(_: Nothing):
    vault.lock()
    return {"ok": True}


# ---------- Incognito

@api.get("/incognito")
def incognito():
    d = inc.load()
    t = inc.targets()
    return {"targets": t, "queries": inc.queries(t), "parts": inc.parts(), "details": dossier.details(), "dossier": dossier.graph(d, t), "report": dossier.report(d, t), "person": inc._person.get(), "family": inc.family(), "social_names": biz.SOCIAL, "results": d["results"], "progress": inc.progress(),
            "settings": {"auto": bool(d["settings"].get("auto")), "hibp": bool(d["settings"].get("hibp_key")), "tools": d["settings"]["tools"],
                         "pages": d["settings"]["pages"], "search_key": bool(d["settings"].get("search_key"))},
            "marks": d["marks"], "back": {k: x["time"] for k, x in d["back"].items()}, "plan": len(inc.searches(t, d["settings"]["pages"], d)),
            "browser": list(dict.fromkeys(q for q, _ in inc.searches(t, d["settings"]["pages"], d))),
            "installed": inc.installed(), "summary": inc.summary(d["results"], d["marks"]), "history": d["history"][-12:],
            "brokers": letters.brokers(), "statuses": inc.STATUS, "vault": vault.state()}


class Run(BaseModel):
    parts: list[str] = Field([], max_length=10)
    people: list[str] = Field([], max_length=20)  # several, one after another; empty: the one the request is about


@api.post("/incognito/run")
def incognito_run(b: Run):
    inc.start_all(b.people or [inc._person.get()], b.parts)
    return inc.progress()


@api.get("/incognito/progress")
def incognito_progress(after: int = 0):
    return inc.progress(after)


class PageSettings(BaseModel):
    region: Literal["wt-wt", "ee-et", "lv-lv", "lt-lt", "fi-fi", "se-sv", "ru-ru", "de-de", "uk-en", "us-en"] = "ee-et"
    names: list[str] = Field([], max_length=20)
    words: list[str] = Field([], max_length=50)
    sites: list[str] = Field([], max_length=50)
    podcasts: bool = True
    profile: bool = True
    service: Literal["", "brave", "serper"] = ""


class Settings(BaseModel):
    auto: bool = False
    hibp_key: str | None = Field(None, max_length=100, pattern=r"^[A-Za-z0-9]*$")  # None keeps the saved key, "" removes it
    tools: dict[str, bool] | None = None
    pages: PageSettings | None = None
    search_key: str | None = Field(None, max_length=200, pattern=r"^[A-Za-z0-9_.:-]*$")  # as hibp_key


@api.post("/incognito/settings")
def incognito_settings(b: Settings):
    from . import files
    with files._lock:
        if b.pages is not None:
            d = inc.load()
            d["settings"]["pages"] = inc.page_settings(b.pages.model_dump())
            inc._save(d)
    with files._lock, inc.person(""):  # the rest is shared by everyone
        d = inc.load()
        d["settings"]["auto"] = b.auto
        if b.hibp_key is not None:
            d["settings"]["hibp_key"] = b.hibp_key
        if b.tools is not None:
            d["settings"]["tools"] = {k: bool(b.tools.get(k, v)) for k, v in inc.TOOLS.items()}
        if b.search_key is not None:
            d["settings"]["search_key"] = b.search_key
        inc._save(d)
    return {"ok": True}


class Member(BaseModel):
    id: str = Field("", max_length=20)
    name: str = Field("", max_length=200)
    emails: list[str] = Field([], max_length=50)
    phones: list[str] = Field([], max_length=50)
    usernames: list[str] = Field([], max_length=80)
    about: list[str] = Field([], max_length=50)
    social: dict[str, str] = {}
    address: str = Field("", max_length=500)
    agreed: bool = False


@api.post("/incognito/family")
def incognito_member(b: Member):
    return inc.save_member(b.model_dump())


class MemberId(BaseModel):
    id: str = Field(min_length=1, max_length=20)


@api.post("/incognito/family/remove")
def incognito_member_remove(b: MemberId):
    inc.remove_member(b.id)
    return {"ok": True}


class PageMark(BaseModel):
    url: str = Field(min_length=4, max_length=500)
    value: str = Field("", max_length=5)


class Mark(BaseModel):
    keys: list[Annotated[str, Field(max_length=600)]] = Field(min_length=1, max_length=2000)  # finding keys, see dossier.findings
    value: Literal["", "me", "not", "gone"] = ""


@api.post("/incognito/mark")
def incognito_mark(b: Mark):
    dossier.mark(b.keys, b.value)
    return {"ok": True}


class Done(BaseModel):
    key: str = Field(max_length=600)
    done: bool = True


@api.post("/incognito/done")
def incognito_done(b: Done):
    dossier.done(b.key, b.done)
    return {"ok": True}


@api.post("/incognito/report")
def incognito_report():
    return Response(dossier.make(inc.load()), media_type="application/pdf")


class Details(BaseModel):
    born: str = Field("", max_length=10)
    birthplace: str = Field("", max_length=200)
    nationality: str = Field("", max_length=200)
    national_id: str = Field("", max_length=60)
    domains: list[str] = Field([], max_length=50)
    macs: list[str] = Field([], max_length=100)
    plates: list[str] = Field([], max_length=30)
    photo: str = Field("", max_length=1_500_000)


@api.post("/incognito/details")
def incognito_details(b: Details):
    return dossier.save_details(b.model_dump())


@api.post("/incognito/page/add")
def incognito_page_add(b: PageMark):
    return inc.add_page(b.url)


class Result(BaseModel):
    url: str = Field(max_length=2000)
    title: str = Field("", max_length=1000)
    text: str = Field("", max_length=2000)


class Results(BaseModel):
    label: str = Field("", max_length=100)
    rows: list[Result] = Field(max_length=200)


@api.post("/incognito/pages")
def incognito_pages(b: Results):
    n = inc.bring(b.label, [r.model_dump() for r in b.rows])
    return {"count": n, "progress": inc.progress()}


class Broker(BaseModel):
    id: str = Field(max_length=40)
    status: str = Field("", max_length=20)
    note: str = Field("", max_length=300)


@api.post("/incognito/broker")
def incognito_broker(b: Broker):
    inc.set_broker(b.id, b.status, b.note)
    return {"ok": True}


class Letter(BaseModel):
    kind: Literal["erase", "access", "remind", "complain"] = "erase"
    id: str = Field("", max_length=40)  # the company; empty: a letter for any website
    lang: Literal["", "en", "et"] = ""
    show: list[Annotated[str, Field(max_length=500)]] | None = Field(None, max_length=300)  # which of your details go in; None: the usual ones
    found: str = Field("", max_length=3000)
    leak: str = Field("", max_length=300)  # the name of a leak: ask its company what it lost about you


@api.post("/incognito/letter")
def incognito_letter(b: Letter):
    return letters.letter(b.kind, b.id, b.lang, b.show, b.found, b.leak)


class Sent(BaseModel):
    id: str = Field(max_length=40)
    kind: Literal["erase", "access", "remind", "complain"]
    to: str = Field("", max_length=200)


@api.post("/incognito/letter/sent")
def incognito_letter_sent(b: Sent):
    letters.sent(b.id, b.kind, b.to)
    return {"ok": True}


class BrokerId(BaseModel):
    id: str = Field(max_length=40)
    yes: bool = True


@api.post("/incognito/letter/undo")
def incognito_letter_undo(b: BrokerId):
    letters.undo(b.id)
    return {"ok": True}


@api.post("/incognito/letter/more")
def incognito_letter_more(b: BrokerId):
    letters.more_time(b.id, b.yes)
    return {"ok": True}


# ---------- the home: shared by the whole family

@api.get("/incognito/home")
def home_state():
    return household.state()


@api.get("/incognito/home/where")
def home_where():
    return household.where()


class HomeRun(BaseModel):
    what: Literal["scan", "flaws", "outside", "wigle"]
    ids: list[str] = Field([], max_length=200)
    mac: str = Field("", max_length=17)
    mine: bool = False  # "this is my home network"


@api.post("/incognito/home/run")
def home_run(b: HomeRun):
    household.start(b.what, b.ids, b.mac, b.mine)
    return household.progress()


class HomeDevice(BaseModel):
    id: str = Field("", max_length=20)
    name: str = Field("", max_length=80)
    maker: str = Field("", max_length=80)
    model: str = Field("", max_length=80)
    kind: str = Field("", max_length=30)
    firmware: str = Field("", max_length=60)
    mac: str = Field("", max_length=17)
    bt_name: str = Field("", max_length=80)
    bt_id: str = Field("", max_length=80)
    note: str = Field("", max_length=300)


@api.post("/incognito/home/device")
def home_device(b: HomeDevice):
    return household.save_device(b.model_dump())


@api.post("/incognito/home/device/remove")
def home_device_remove(b: MemberId):
    household.remove_device(b.id)
    return {"ok": True}


class Known(BaseModel):
    mac: str = Field(max_length=17)
    name: str = Field("", max_length=80)
    known: bool = True


@api.post("/incognito/home/known")
def home_known(b: Known):
    household.know(b.mac, b.name, b.known)
    return {"ok": True}


class HomeWifi(BaseModel):
    bssids: list[Annotated[str, Field(max_length=40)]] = Field([], max_length=10)
    key: str | None = Field(None, max_length=300)  # None keeps the saved key, "" removes it


@api.post("/incognito/home/wifi")
def home_wifi(b: HomeWifi):
    household.save_wifi(b.bssids, b.key)
    return {"ok": True}


class HomeAuto(BaseModel):
    auto: bool


@api.post("/incognito/home/auto")
def home_auto(b: HomeAuto):
    household.set_auto(b.auto)
    return {"ok": True}


__all__ = ["api", "biz"]
