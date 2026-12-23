"""Web addresses for the password vault and the Incognito tab."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import business as biz
from . import company, delist, dossier, household, letters, mailbox, newsletters, vault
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
    return {"targets": t, "queries": inc.queries(t), "parts": inc.parts(), "details": dossier.details(), "dossier": dossier.graph(d, t), "new": dossier.new(d, t), "subs": newsletters.counts(), "platforms": dossier.on_platforms(dossier.findings(d, t)), "report": dossier.report(d, t), "person": inc._person.get(), "family": inc.family(), "social_names": biz.SOCIAL, "results": d["results"], "progress": inc.progress(),
            "settings": {"auto": bool(d["settings"].get("auto")), "hibp": bool(d["settings"].get("hibp_key")), "tools": d["settings"]["tools"],
                         "pages": d["settings"]["pages"], "search_key": bool(d["settings"].get("search_key"))},
            "marks": d["marks"], "copies": [x["url"] for x in inc.old_copies(d)], "back": {k: x["time"] for k, x in d["back"].items()}, "plan": len(inc.searches(t, d["settings"]["pages"], d)),
            "browser": list(dict.fromkeys(q for q, _ in inc.searches(t, d["settings"]["pages"], d))),
            "installed": inc.installed(), "summary": inc.summary(d["results"], d["marks"]), "history": d["history"][-12:],
            "brokers": letters.brokers(), "asks": letters.asks(), "delist": {"names": delist.names(), "reasons": {k: v[0] for k, v in delist.REASONS.items()}}, "statuses": inc.STATUS, "vault": vault.state()}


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
    found: str = Field("", max_length=8000)
    leak: str = Field("", max_length=300)  # the name of a leak: ask its company what it lost about you
    copy_of: str = Field("", max_length=500)  # a removed page: ask the Internet Archive to take down its old copies
    name: str = Field("", max_length=300)  # the website or company, as you wrote it


@api.post("/incognito/letter")
def incognito_letter(b: Letter):
    return letters.letter(b.kind, b.id, b.lang, b.show, b.found, b.leak, b.copy_of, b.name)


class Sent(Letter):
    to: str = Field("", max_length=200)


@api.post("/incognito/letter/sent")
def incognito_letter_sent(b: Sent):
    return {"ok": True, "id": letters.sent(b.id, b.kind, b.to, None, b.name, b.found, b.leak, b.lang, b.show, b.copy_of)}


class Settle(BaseModel):
    id: str = Field(max_length=40)
    what: Literal["done", "asked", "delete"]


@api.post("/incognito/letter/settle")
def incognito_letter_settle(b: Settle):
    letters.settle(b.id, b.what)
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


# ---------- removal from search results

class Delist(BaseModel):
    engine: Literal["google", "bing"]
    links: str = Field(max_length=20000)  # one on a line
    names: list[Annotated[str, Field(max_length=200)]] = Field(max_length=20)
    reasons: list[Annotated[str, Field(max_length=20)]] = Field([], max_length=20)
    note: str = Field("", max_length=2000)
    lang: Literal["en", "et"] = "en"


@api.post("/incognito/delist")
def incognito_delist(b: Delist):
    return delist.request(b.engine, b.links, b.names, b.reasons, b.note, b.lang)


@api.post("/incognito/delist/sent")
def incognito_delist_sent(b: Delist):
    return {"ok": True, "id": delist.sent(b.engine, b.links, b.names, b.reasons, b.note, b.lang)}


@api.post("/incognito/delist/refused")
def incognito_delist_refused(b: BrokerId):
    delist.refused(b.id, b.yes)
    return {"ok": True}


# ---------- forgotten accounts: the browser reads the mailbox file itself and sends a list of senders and a few mails

DAY = Field(pattern=r"^(19|20)\d\d-\d\d-\d\d$")


class Sender(BaseModel):
    host: str = Field(max_length=200)
    name: str = Field("", max_length=200)
    first: str = DAY
    last: str = DAY
    n: int = Field(ge=1, le=10_000_000)
    why: list[Literal["welcome", "confirm", "reset", "login", "order"]] = Field([], max_length=10)
    to: list[Annotated[str, Field(max_length=200)]] = Field([], max_length=50)


class Senders(BaseModel):
    items: list[Sender] = Field(max_length=20_000)
    mails: int = Field(ge=0, le=1_000_000_000)
    name: str = Field("", max_length=200)  # of the file, to tell several mailboxes apart
    size: int = Field(0, ge=0, le=10**13)
    owner: str = Field("", max_length=320)


@api.post("/incognito/mailbox")
def incognito_mailbox(b: Senders):
    return mailbox.add([x.model_dump() for x in b.items], b.mails, b.name, b.size, b.owner)


class Mail(BaseModel):
    host: str = Field(max_length=200)
    date: str = DAY
    kind: Literal["welcome", "confirm", "reset", "login"]
    sender: str = Field("", max_length=400)
    subject: str = Field("", max_length=1000)
    text: str = Field("", max_length=12_000)
    to: list[Annotated[str, Field(max_length=200)]] = Field([], max_length=5)


class Mails(BaseModel):
    items: list[Mail] = Field(max_length=5_000)


class Host(BaseModel):
    host: str = Field(max_length=200)


@api.post("/incognito/mailbox/keep")
def incognito_mailbox_keep(b: Mails):
    return mailbox.keep([x.model_dump() for x in b.items])


@api.post("/incognito/mailbox/read")
def incognito_mailbox_read(b: Host):
    return {"mails": mailbox.read(b.host)}


@api.post("/incognito/mailbox/clear")
def incognito_mailbox_clear(_: Nothing):
    mailbox.clear()
    return {"ok": True}


# ---------- newsletters: which senders offer a way to unsubscribe, and leaving those you do not want

class Subscription(BaseModel):
    sender: str = Field(max_length=320)
    to: str = Field("", max_length=320)
    name: str = Field("", max_length=300)
    subject: str = Field("", max_length=1000)
    n: int = Field(ge=1, le=10_000_000)
    first: str = DAY
    last: str = DAY
    at: str = DAY  # the day of the mail the link is from
    forged: bool = False  # the mail server could not prove who sent it
    post: str = Field("", max_length=4000)
    link: str = Field("", max_length=4000)
    mail: str = Field("", max_length=4000)


class Subscriptions(BaseModel):
    items: list[Subscription] = Field(max_length=5_000)


SubIds = Annotated[list[Annotated[str, Field(max_length=16)]], Field(min_length=1, max_length=10_000)]


class SubTag(BaseModel):
    ids: SubIds
    tag: Literal["", "keep", "unwanted"]


class SubDone(BaseModel):
    ids: SubIds
    done: bool


class SubLeave(BaseModel):
    ids: Annotated[list[Annotated[str, Field(max_length=16)]], Field(min_length=1, max_length=10)]


@api.get("/incognito/subs")
def subs_state():
    return newsletters.state()


@api.post("/incognito/subs")
def subs_add(b: Subscriptions):
    return newsletters.add([x.model_dump() for x in b.items])


@api.post("/incognito/subs/tag")
def subs_tag(b: SubTag):
    newsletters.tag(b.ids, b.tag)
    return {"ok": True}


@api.post("/incognito/subs/done")
def subs_done(b: SubDone):
    newsletters.done(b.ids, b.done)
    return {"ok": True}


@api.post("/incognito/subs/leave")
def subs_leave(b: SubLeave):
    return {"said": newsletters.leave(b.ids)}


@api.post("/incognito/subs/clear")
def subs_clear(_: Nothing):
    newsletters.clear()
    return {"ok": True}


# ---------- your own companies, from public lists

@api.get("/incognito/company")
def company_state():
    return company.state()


class Domains(BaseModel):
    domains: list[Annotated[str, Field(max_length=100)]] = Field(min_length=1, max_length=20)


@api.post("/incognito/company/run")
def company_run(b: Domains):
    company.start(b.domains)
    return company.progress()


class Fine(BaseModel):
    domain: str = Field(max_length=100)
    items: list[Annotated[str, Field(max_length=500)]] = Field(min_length=1, max_length=2000)
    yes: bool = True


@api.post("/incognito/company/fine")
def company_fine(b: Fine):
    company.fine(b.domain, b.items, b.yes)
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
