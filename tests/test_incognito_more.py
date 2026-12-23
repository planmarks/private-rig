"""Incognito's later checks: letters to any website, infected computers, email accounts, old copies, a mailbox and the own company."""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_dossier import RESULTS, say
from test_incognito import KEY, clean, me  # noqa: F401
from test_private import c  # noqa: F401

from app import check, emailscan
from private import business as biz
from private import company, dossier, files, letters, mailbox
from private import incognito as inc

DAY = 86400
PC = {"date": "2023-04-02", "virus": "RedLine", "computer": "KIM-PC", "system": "Windows 10", "sites": 40, "work": 2}


@pytest.fixture()
def kim(c, clean, monkeypatch):  # noqa: F811
    me(c, usernames=["kimo"], other_emails=["two@y.com"], social={})
    monkeypatch.setattr(inc, "GAP", 0)
    with files._lock:
        d = inc.load()
        d["results"] = json.loads(json.dumps(RESULTS))
        inc._save(d)
    company._file().unlink(missing_ok=True)
    return c


def state(c):  # noqa: F811
    return c.get("/api/incognito").json()


def post(c, path, **k):  # noqa: F811
    return c.post("/api/incognito" + path, json=k)


def back(bid, days):
    with files._lock:
        d = inc.load()
        d["asks"][bid]["letters"][-1]["time"] -= days * DAY
        inc._save(d)


# ---------- deadlines for every letter

def test_letter_to_a_website_is_counted(kim):
    page = "https://news.ee/1"
    assert post(kim, "/letter/sent", kind="erase", found=page).status_code == 400  # to whom?
    assert post(kim, "/letter/sent", kind="remind", name="news.ee").status_code == 400
    r = post(kim, "/letter/sent", kind="erase", name="https://www.News.ee/contact", found=page, to="info@news.ee", lang="et", show=["Kim Õun"]).json()
    a = state(kim)["asks"][0]
    assert a["id"] == r["id"] and (a["name"], a["site"], a["to"]) == ("news.ee", "https://news.ee", "info@news.ee") and 27 * DAY < a["due"] - time.time() < 32 * DAY
    assert post(kim, "/letter/sent", kind="erase", name="news.ee", found=page).json()["id"] == r["id"]  # the same request again
    post(kim, "/letter/undo", id=r["id"])
    assert len(state(kim)["asks"][0]["letters"]) == 1
    back(r["id"], 40)
    s = state(kim)
    assert s["asks"][0]["late"] and f"ask/{r['id']}/late" in [t["key"] for t in s["report"]["tasks"]]
    assert "✉️ news.ee has not answered" in [n["title"] for n in letters.notices(datetime.fromtimestamp(s["asks"][0]["due"] + 60))]
    # the reminder is in the same language and tells no more than the first letter did
    x = post(kim, "/letter", kind="remind", id=r["id"], found=page).json()
    assert x["lang"] == "et" and x["to"] == "info@news.ee" and page in x["body"] and "Kim Õun" in x["body"] and "kim@x.ee" not in x["body"]
    post(kim, "/letter/more", id=r["id"])
    assert not state(kim)["asks"][0]["late"]
    post(kim, "/letter/sent", kind="remind", id=r["id"])
    x = post(kim, "/letter", kind="complain", id=r["id"]).json()
    assert "news.ee, https://news.ee" in x["body"] and "meeldetuletus" in x["body"]
    post(kim, "/letter/settle", id=r["id"], what="done")
    s = state(kim)
    assert s["asks"][0]["status"] == "done" and not s["asks"][0]["due"] and not any(t["key"].startswith("ask/") for t in s["report"]["tasks"])
    assert post(kim, "/letter/settle", id=r["id"], what="delete").status_code == 200 and state(kim)["asks"] == []
    assert post(kim, "/letter/settle", id=r["id"], what="done").status_code == 400


def test_company_without_a_website(kim):
    r = post(kim, "/letter/sent", kind="access", name="Kask & Pojad OÜ").json()
    a = state(kim)["asks"][0]
    assert a["name"] == "Kask & Pojad OÜ" and a["site"] == ""
    assert "Andmetöötleja:\nKask & Pojad OÜ\n" in post(kim, "/letter", kind="complain", id=r["id"]).json()["body"]
    post(kim, "/letter/undo", id=r["id"])
    assert state(kim)["asks"] == []  # the only letter was taken back


def test_leak_letter_is_counted(kim):
    r = post(kim, "/letter/sent", kind="access", leak="Shop", to="privacy@shop.ee", show=["Kim Õun", "two@y.com"]).json()
    a = state(kim)["asks"][0]
    assert (a["name"], a["site"], a["letters"][0]["kind"]) == ("Shop", "https://shop.ee", "access")
    x = post(kim, "/letter", kind="remind", id=r["id"], lang="en").json()
    assert "Article 15" in x["body"] and "two@y.com" in x["body"] and "kim@x.ee" not in x["body"]


def test_removed_page_closes_its_letter(kim):
    page = "https://news.ee/1"
    post(kim, "/letter/sent", kind="erase", name="news.ee", found=page)
    say(kim, ["page/" + page], "gone")
    assert state(kim)["asks"][0]["status"] == "done"
    say(kim, ["page/" + page], "me")
    assert state(kim)["asks"][0]["status"] == "asked"


# ---------- infected computers and accounts of an email

def test_infected_computer(kim, monkeypatch):
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=0: {"computers": [PC] if body.get("email") == "kim@x.ee" else []})
    inc._all(["stealers"])
    s, key = state(kim), "stealer/kim@x.ee|2023-04-02|KIM-PC|RedLine"
    assert s["summary"]["stealers"] == 1 and key in {n["id"] for n in s["dossier"]["nodes"]}
    assert say(kim, [key], "gone").status_code == 400  # it cannot be taken back
    say(kim, [key])
    t = next(t for t in state(kim)["report"]["tasks"] if t["key"] == key)
    assert t["level"] == 1 and "02/04/2023" in t["why"] and "KIM-PC" in t["title"] and dossier.make(inc.load())[:4] == b"%PDF"
    say(kim, [key], "not")
    assert state(kim)["summary"]["stealers"] == 0
    post(kim, "/settings", tools={"hudson": False})
    assert "stealers" not in state(kim)["parts"]
    post(kim, "/settings", tools={"hudson": True})


def test_email_accounts_with_user_scanner(kim, monkeypatch):
    def call(path, body, seconds=0):
        if path == "/tools":
            return {"userscanner": True}
        if path == "/user-scanner":
            if body["email"] == "two@y.com":
                raise files.Bad("It took too long and was stopped.")
            return {"checked": 140, "unsure": 9, "left_out": 60, "sites": [{"site": "Gravatar", "url": "https://gravatar.com/x/", "found": True}, {"site": "Shop", "url": "https://shop.ee/", "found": True}]}
        return {"accounts": [{"site": "Gravatar", "found": True, "url": "https://gravatar.com/x"}]}
    monkeypatch.setattr(inc, "call", call)
    inc._all(["accounts"])
    a, b = inc.load()["results"]["accounts"]["items"]
    assert [x["url"] for x in a["accounts"]] == ["https://gravatar.com/x", "https://shop.ee"] and "140" in a["checked"] and b["error"].startswith("user-scanner:")


# ---------- old copies

def test_old_copies(kim, monkeypatch):
    page, asked = "https://news.ee/1", []
    copy = {"found": True, "first": "2015-02-01", "last": "2024-03-04", "link": "https://web.archive.org/web/2024/https://news.ee/1"}
    answer = {"now": copy}
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=0: {} if path == "/tools" else asked.append(body["url"]) or answer["now"])
    inc._all(["copies"])
    assert asked == [] and state(kim)["copies"] == []  # nothing is removed yet
    say(kim, ["page/" + page, "account/https://github.com/kimo"], "gone")
    inc._all(["copies"])
    assert sorted(asked) == ["https://github.com/kimo", page]
    assert "copy/" + page in [t["key"] for t in state(kim)["report"]["tasks"]]
    answer["now"] = {"found": None}  # the Archive did not say: what is known stays
    inc._all(["copies"])
    assert page in state(kim)["copies"]
    x = post(kim, "/letter", kind="erase", copy_of=page).json()
    assert x["to"] == "info@archive.org" and page in x["body"] and "Time period" in x["body"] and "Kim Õun" in x["body"]
    assert post(kim, "/letter", kind="erase", copy_of="https://news.ee/2").status_code == 400
    r = post(kim, "/letter/sent", kind="erase", copy_of=page, to=x["to"]).json()
    s = state(kim)
    assert s["asks"][0]["name"] == "Internet Archive" and "copy/" + page not in [t["key"] for t in s["report"]["tasks"]]
    back(r["id"], 40)
    post(kim, "/letter/sent", kind="remind", id=r["id"])
    assert state(kim)["asks"][0]["next"] == ""  # no complaint in Estonia about the Archive
    say(kim, ["page/" + page], "")
    assert page not in state(kim)["copies"]


# ---------- a mailbox

def sender(host, first="2012-01-02", last="2015-03-04", n=3, why=("welcome",), **k):
    return {"host": host, "name": k.get("name", ""), "first": first, "last": last, "n": n, "why": list(why), "to": k.get("to", ["kim@x.ee"])}


def test_mailbox(kim):
    rows = [sender("mail.spotify.com", name="Spotify"), sender("news.spotify.com", n=90, last="2016-01-01", why=(), name="Spotify News"), sender("gmail.com"),
            sender("shop.example.co.uk", last=time.strftime("%Y-%m-%d"), why=("order",)), sender("bad host")]
    assert post(kim, "/mailbox", items=rows, mails=1200).json() == {"sites": 2, "sure": 1}
    post(kim, "/mailbox", items=rows, mails=1200)  # once more: the same numbers
    got = inc.load()["results"]["mailbox"]["items"]
    assert [(x["host"], x["name"], x["n"], x["first"], x["last"], x["sure"]) for x in got][0] == ("spotify.com", "Spotify News", 93, "2012-01-02", "2016-01-01", True)
    assert got[1]["host"] == "example.co.uk" and not got[1]["sure"]
    s, key = state(kim), "account/https://spotify.com"
    assert s["summary"]["accounts"] == 4 and key in {n["id"] for n in s["dossier"]["nodes"]} and "account/https://example.co.uk" not in {n["id"] for n in s["dossier"]["nodes"]}
    say(kim, [key, "account/https://example.co.uk"])
    t = {t["key"]: t for t in state(kim)["report"]["tasks"]}
    assert t[key]["level"] == 2 and "01/01/2016" in t[key]["why"] and t["account/https://example.co.uk"]["level"] == 3
    assert post(kim, "/mailbox", items=[sender("a.ee", first="yesterday")], mails=1).status_code == 422
    post(kim, "/mailbox/clear")
    assert "mailbox" not in state(kim)["results"]


def mail(host, text, kind="welcome", date="2012-01-02", subject="Welcome", to=()):
    return {"host": host, "date": date, "kind": kind, "sender": f"Forum <no-reply@{host}>", "subject": subject, "text": text, "to": list(to)}


def test_mails_are_kept_and_their_usernames_go_to_the_dossier(kim):
    rows = [sender("mail.oldforum.ee", name="Old Forum"), sender("game.example"), sender("shop.example", why=("order",))]
    post(kim, "/mailbox", items=rows, mails=9)
    first = mail("mail.oldforum.ee", "Hi there,\nUsername: Night_Owl77\nPassword: hunter2x\nConfirm: https://oldforum.ee/verify/a8f7e6d5c4b3a2918273?token=SECRET1\n")
    assert post(kim, "/mailbox/keep", items=[first, mail("game.example", "Hello night_owl77,\nyour login: KIMO"), mail("shop.example", "Username: buyer1")]).json() == {"users": 1, "emails": 0}
    post(kim, "/mailbox/keep", items=[first, *(mail("oldforum.ee", "Reset", "reset", f"2013-01-0{i}", f"Password {i}") for i in range(1, 7))])
    got = post(kim, "/mailbox/read", host="oldforum.ee").json()["mails"]
    assert [m["kind"] for m in got] == ["welcome", "reset", "reset", "reset"] and got[0]["sender"].endswith("<no-reply@mail.oldforum.ee>")
    assert "hunter2x" not in got[0]["text"] and "https://oldforum.ee/verify…" in got[0]["text"]
    saved = mailbox._file().read_text(encoding="utf-8")
    assert "SECRET1" not in saved and "a8f7e6d5" not in saved and "buyer1" not in saved
    assert post(kim, "/mailbox/read", host="shop.example").status_code == 400

    s, key = state(kim), "username/night_owl77"
    assert key not in {n["id"] for n in s["dossier"]["nodes"]}  # only once you said it is yours
    assert {"a": "user:kimo", "b": "account/https://game.example", "why": ""} in s["dossier"]["edges"]  # a username you gave
    say(kim, [key, "account/https://oldforum.ee"])
    post(kim, "/mailbox", items=rows, mails=9)  # reading again keeps it
    s = state(kim)
    node = next(n for n in s["dossier"]["nodes"] if n["id"] == key)
    assert node["title"] == "Night_Owl77" and "Old Forum" in node["sub"] and "game.example" in node["sub"]
    assert {(e["a"], e["b"]) for e in s["dossier"]["edges"]} >= {("email:kim@x.ee", key), (key, "account/https://oldforum.ee"), (key, "account/https://game.example")}
    assert {"username", "account"} <= {f["kind"] for f in s["report"]["findings"]}
    assert "with Night_Owl77" in next(f for f in s["report"]["findings"] if f["key"] == "account/https://oldforum.ee")["sub"]
    assert kim.post("/api/incognito/report", json={}).content.startswith(b"%PDF")
    many = [sender(f"a{i}.example", last="2010-01-01", first="2009-01-01") for i in range(200)]
    post(kim, "/mailbox", items=many, mails=9)
    assert {"account/https://game.example", key} <= {n["id"] for n in state(kim)["dossier"]["nodes"]}  # drawn before the other 200
    say(kim, [key], "not")
    assert key not in {n["id"] for n in state(kim)["dossier"]["nodes"]}
    assert post(kim, "/mark", keys=[key], value="gone").status_code == 400 and post(kim, "/mark", keys=["username/other"], value="me").status_code == 400
    post(kim, "/mailbox/clear")
    assert not mailbox._file().exists()


def ties(s):
    return {(e["a"], e["b"]): e["why"] for e in s["dossier"]["edges"]}


def test_an_account_is_tied_to_its_username_and_email(kim):
    """github.com/kimo and shop.ee/u/kimo were found by username; now emails lead to the same websites."""
    git, shop = "account/https://github.com/kimo", "account/https://www.shop.ee/u/kimo"
    with files._lock:
        d = inc.load()
        d["results"]["accounts"]["items"].append({"email": "two@y.com", "accounts": [{"site": "GitHub", "found": True, "url": "https://github.com"}]})
        inc._save(d)
    post(kim, "/mailbox", items=[sender("shop.ee", name="Shop")], mails=1)
    post(kim, "/mailbox/keep", items=[mail("shop.ee", "Username: kimo", to=["kim@x.ee"])])
    e = ties(state(kim))
    assert ("user:kimo", git) in e and "maybe" in e["email:two@y.com", git] and "maybe" in e["account/https://github.com", git]
    assert "names the username" in e["email:kim@x.ee", shop] and e["account/https://shop.ee", shop] == "same account"
    assert ("user:kimo", "account/https://shop.ee") in e and ("email:kim@x.ee", "account/https://shop.ee") in e
    # a mail that names another username is about another account
    post(kim, "/mailbox/clear")
    post(kim, "/mailbox", items=[sender("shop.ee", name="Shop")], mails=1)
    post(kim, "/mailbox/keep", items=[mail("shop.ee", "Username: somebody", to=["kim@x.ee"])])
    assert ("account/https://shop.ee", shop) not in ties(state(kim)) and ("email:kim@x.ee", shop) not in ties(state(kim))


def test_an_unknown_email_is_reported_and_marked(kim):
    with files._lock:
        d = inc.load()
        d["results"]["usernames"]["items"][0]["sites"][1]["info"] = {"email": "old.kim@firm.example", "contact": "support@github.com"}
        inc._save(d)
    post(kim, "/mailbox", items=[sender("game.example", name="Game", to=[]), sender("b.example", to=[])], mails=2)
    r = post(kim, "/mailbox/keep", items=[mail("game.example", "Username: kimo\nNickname: owl_7", to=["Old.Kim+game@firm.example"]), mail("b.example", "Your email: k.i.m@gmail.com")])
    assert r.json() == {"users": 1, "emails": 2}
    s = state(kim)
    key = "address/old.kim@firm.example"
    got = {x["key"]: x for x in s["new"]}
    assert got["username/owl_7"]["with"] == ["kimo", got[key]["title"]] and got[key]["with"] == ["kimo", "owl_7"]
    assert set(got) == {key, "address/kim@gmail.com", "username/owl_7"} and got[key]["mark"] == "" and got[key]["by"] == ["user:kimo"]
    assert {k for k, _, _ in got[key]["links"]} == {"account/https://game.example", "account/https://github.com/kimo"}
    e = ties(s)
    assert key not in {n["id"] for n in s["dossier"]["nodes"]} and ("user:kimo", "account/https://game.example") in e
    assert ("email:kim@x.ee", "account/https://game.example") not in e and ("name:Kim Õun", "account/https://b.example") in e  # not said to be your first email
    say(kim, [key])
    s = state(kim)
    e = ties(s)
    assert {("user:kimo", key), (key, "account/https://game.example"), (key, "account/https://github.com/kimo")} <= set(e)
    assert key in {f["key"] for f in s["report"]["findings"]} and kim.post("/api/incognito/report", json={}).content.startswith(b"%PDF")
    say(kim, [key], "not")
    s = state(kim)
    assert key not in {n["id"] for n in s["dossier"]["nodes"]} and next(x for x in s["new"] if x["key"] == key)["mark"] == "not"
    # an account that is not yours tells nothing about you
    say(kim, [key], "")
    say(kim, ["account/https://game.example", "account/https://github.com/kimo"], "not")
    assert key not in {x["key"] for x in state(kim)["new"]}
    # once it is in the settings, it is one of yours
    say(kim, ["account/https://game.example", "account/https://github.com/kimo"], "")
    me(kim, usernames=["kimo"], other_emails=["old.kim@firm.example"], social={})
    s = state(kim)
    assert key not in {x["key"] for x in s["new"]} and ("email:old.kim@firm.example", "account/https://game.example") in ties(s)


@pytest.mark.parametrize("text, to, out", [
    ("", ["kim@old.ee"], ["kim@old.ee"]), ("", ["info@a.example"], []), ("Your account kim@old.ee is ready. Questions: ask@b.ee", [], ["kim@old.ee"]),
    ("Write to our account team support@b.ee", [], []), ("Login: kim@old.ee", ["KIM@old.ee"], ["kim@old.ee"]), ("https://a.example/?email=x@y.ee", [], []),
    ("E-posti aadress: k.t@gmail.com", ["kt+a@googlemail.com"], ["kt+a@googlemail.com"]), ("", ["not an address"], []),
])
def test_addresses_in_a_mail(text, to, out):
    assert mailbox.addresses(text, to, "a.example") == out


def test_a_removed_family_member_leaves_no_mails(kim):
    pid = inc.save_member({"id": "", "name": "Mari Maasikas", "emails": ["mari@x.ee"], "phones": [], "usernames": [], "about": [], "social": {}, "address": "", "agreed": True})
    pid = pid if isinstance(pid, str) else pid["id"]
    ask = lambda path, **k: kim.post(f"/api/incognito{path}?person={pid}", json=k)  # noqa: E731
    ask("/mailbox", items=[sender("a.example")], mails=1)
    assert ask("/mailbox/keep", items=[mail("a.example", "Username: marimari")]).json() == {"users": 1, "emails": 0}
    with inc.person(pid):
        f = mailbox._file()
    assert f.exists() and not mailbox._file().exists()
    inc.remove_member(pid)
    assert not f.exists()


@pytest.mark.parametrize("text, names", [
    ("Your username is kimtamm.", ["kimtamm"]), ("Username:\nkim.tamm\n", ["kim.tamm"]), ("Kasutajanimi: ööbik1 või öö", []), ("Sinu kasutajanimi: kask77", ["kask77"]),
    ("Логин: kimka", ["kimka"]), ("Login: https://a.example/x", []), ("Your username is required.", []), ("Username: kim@old.ee", []), ("Username: kim.tamm@old.ee", []),
    ("Hi Kim,\nwelcome", []), ("Hi Anna,", []), ("Hello kimt99!", ["kimt99"]), ("Dear customer,", []), ("Welcome aboard!", []), ("Hi kim,", []), ("Hello and good day", []),
    ("See https://www.a.example/user/Kimster/", ["Kimster"]), ("https://a.example/@kimster?x=1", ["kimster"]), ("https://other.example/user/kimster", []),
    ("https://a.example/users/confirm?username=kimq&t=1", ["kimq"]), ("https://a.example/u/8812345", []), ("Username: 9f8e7d6c5b4a3f2e", []), ("Username: \"kim_t\" Password: x", ["kim_t"]),
])
def test_usernames_in_a_mail(text, names):
    assert mailbox.usernames(text, "a.example", {"kim", "tamm"}) == names


@pytest.mark.parametrize("text, left", [
    ("Password: abc", "Password: ••••••"), ("Your password is abc12.", "Your password is ••••••"), ("Parool:\nsalajane\nTere", "Parool:\n••••••\nTere"),
    ("Password: the one you chose", "Password: the one you chose"), ("Forgot your password? Click below", "Forgot your password? Click below"),
    ("https://user:pw@a.example/in/x?k=1#z", "a.example/in/x…"), ("https://a.example/help/start", "https://a.example/help/start"),
])
def test_what_is_kept_of_a_mail(text, left):
    assert mailbox.clean(text) == left


def test_a_long_mail_is_read_quickly():
    t = time.time()
    for text in ("user name " * 1200, "password" + " " * 12000 + "x", "hi " * 4000, "https://a.example/" + "u/" * 6000, "\n" * 12000, "a" * 12000):
        mailbox.usernames(text, "a.example", set())
        mailbox.addresses(text, [], "a.example")
        mailbox.clean(text)
    assert time.time() - t < 3


def test_mailbox_does_not_start_the_weekly_check(kim, monkeypatch):
    now, started = time.time(), []
    with files._lock:
        d = inc.load()
        d["settings"]["auto"] = True
        d["results"] = {"google": {"time": now, "items": []}, "mailbox": {"time": 5, "mails": 0, "items": []}}
        inc._save(d)
    monkeypatch.setattr(inc, "start_all", lambda *a: started.append(a))
    inc.weekly()
    assert started == []


# ---------- the own company

@pytest.fixture()
def firm(kim, monkeypatch):
    rows = [{"name": "Kask OÜ", "website": "https://www.kask.example/en", "email": "kim@gmail.com"}, {"name": "Tamm OÜ", "website": "facebook.com/tamm", "email": "info@tamm.example"}]
    monkeypatch.setattr(biz, "companies", lambda: {"companies": rows, "broken": []})
    return kim


def wait():
    for _ in range(100):
        if not company.progress()["running"]:
            return
        time.sleep(0.05)


def test_company(firm, monkeypatch):
    asked, has = [], {"harvester": True, "spiderfoot": True}

    def call(path, body, seconds=0):
        if path == "/tools":
            return has
        asked.append((path, body["domain"]))
        if path == "/harvester":
            return {"hosts": ["kask.example", "old.kask.example", "www.kask.example", "contest.kask.example"], "emails": [], "links": []}
        return {"hosts": ["test2.kask.example"], "emails": ["mari@kask.example", "x@other.example"], "similar": ["kaask.example"], "code": [], "late": False}
    monkeypatch.setattr(inc, "call", call)
    assert company.domains() == {"kask.example": "Kask OÜ", "tamm.example": "Tamm OÜ"}  # never gmail.com or facebook.com
    assert post(firm, "/company/run", domains=["someone-else.example"]).status_code == 400
    assert post(firm, "/company/run", domains=["kask.example"]).status_code == 200
    wait()
    s = firm.get("/api/incognito/company").json()
    r = s["domains"][0]
    assert not s["progress"]["error"] and r["odd"] == ["old.kask.example", "test2.kask.example"] and r["result"]["emails"] == ["mari@kask.example"] and r["result"]["by"] == ["theHarvester", "SpiderFoot"]
    assert {p for p, _ in asked} == {"/harvester", "/spiderfoot"} and {d for _, d in asked} == {"kask.example"}
    keys = lambda: [t["key"] for t in state(firm)["report"]["tasks"] if t["key"].startswith("company/")]  # noqa: E731
    assert sorted(keys()) == ["company/kask.example/emails", "company/kask.example/hosts", "company/kask.example/similar"]
    post(firm, "/company/fine", domain="kask.example", items=["old.kask.example", "test2.kask.example"])
    assert "company/kask.example/hosts" not in keys()
    has.update(harvester=False)  # one program is gone: what it found stays
    company.start(["kask.example"])
    wait()
    assert "old.kask.example" in company.load()["domains"]["kask.example"]["hosts"]
    has.update(spiderfoot=False)
    company.start(["kask.example"])
    wait()
    assert "installed" in company.progress()["error"]


# ---------- the online helper

@pytest.fixture()
def helper(monkeypatch, tmp_path):
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check, "OSINT", tmp_path / "osint")
    monkeypatch.setattr(check.time, "sleep", lambda s: None)
    for n, f in (("user-scanner", "bin/user-scanner"), ("theHarvester", "bin/theHarvester"), ("spiderfoot", "venv/bin/python"), ("spiderfoot", "app/sf.py")):
        (tmp_path / "osint" / n / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "osint" / n / f).write_text("")
    return TestClient(check.app, headers={"x-check-key": KEY})


def test_stealers_helper(helper, monkeypatch):
    answer = {"now": (200, {"stealers": [{"date_compromised": "2023-04-02T01:02:03.000Z", "stealer_family": "RedLine", "computer_name": "KIM-PC", "operating_system": "Windows 10",
                                          "total_user_services": 40, "total_corporate_services": 2, "ip": "198.51.100.*", "top_passwords": ["s****t"], "top_logins": ["k**@x.ee"]}]})}
    monkeypatch.setattr(check, "_json", lambda url, h=None: answer["now"])
    r = helper.post("/stealers", json={"email": "kim@x.ee"})
    assert r.json() == {"computers": [PC]} and "s****t" not in r.text and "198.51" not in r.text
    for now, code in (((200, {"stealers": []}), 200), ((404, None), 200), ((429, None), 409), ((403, None), 502), ((0, None), 502)):
        answer["now"] = now
        assert helper.post("/stealers", json={"email": "kim@x.ee"}).status_code == code


def test_archive_helper(helper, monkeypatch):
    urls = []

    def snap(when):
        return (200, {"archived_snapshots": {"closest": {"available": True, "url": f"http://web.archive.org/web/{when}/http://news.ee/1", "timestamp": when}}})

    def answer(url, h=None):
        urls.append(url)
        return snap("20150201101010") if "19960101" in url else snap("20240304101010")
    monkeypatch.setattr(check, "_json", answer)
    r = helper.post("/archive", json={"url": "https://news.ee/1?a=b&c=d"}).json()
    assert r == {"found": True, "first": "2015-02-01", "last": "2024-03-04", "link": "https://web.archive.org/web/20240304101010/http://news.ee/1"}
    assert "a%3Db%26c%3Dd&timestamp=" in urls[0]
    monkeypatch.setattr(check, "_json", lambda url, h=None: (200, {"archived_snapshots": {}}))
    assert helper.post("/archive", json={"url": "https://news.ee/1"}).json() == {"found": False}
    # its own time limit looks like "nothing", but is not
    monkeypatch.setattr(check, "_json", lambda url, h=None: (200, {"archived_snapshots": {}, "error": {"code": "timeout"}}))
    assert helper.post("/archive", json={"url": "https://news.ee/1"}).json() == {"found": None}
    assert helper.post("/archive", json={"url": "file:///etc/passwd"}).status_code == 422


def test_programs(helper, monkeypatch):
    ran = []
    assert {k: v for k, v in helper.post("/tools", json={}).json().items() if v} == {"userscanner": True, "harvester": True, "spiderfoot": True}

    def run(cmd, out, seconds):
        cmd = [str(x) for x in cmd]
        ran.append(cmd)
        if "emailscan.py" in cmd[2]:
            Path(cmd[-1]).write_text(json.dumps({"left_out": 60, "sites": [{"site": "Shop", "url": "https://shop.ee", "status": "Registered"}, {"site": "B", "url": "https://b.ee", "status": "Not Registered"},
                                                                       {"site": "C", "url": "", "status": "Error"}]}))
        else:
            Path(cmd[-1]).write_text(json.dumps({"hosts": ["*.kask.example", "old.kask.example:192.0.2.1, 192.0.2.2", "evilkask.example"], "interesting_urls": ["https://kask.example/a", "ftp://x"], "shodan": []}))
        return 0, ""
    monkeypatch.setattr(check, "_run", run)
    assert helper.post("/user-scanner", json={"email": "Kim@x.ee"}).json() == {"checked": 2, "unsure": 1, "left_out": 60, "sites": [{"site": "Shop", "url": "https://shop.ee", "found": True}]}
    assert ran[-1][1] == "-I" and ran[-1][3] == "kim@x.ee"
    r = helper.post("/harvester", json={"domain": "kask.example"}).json()
    assert r == {"hosts": ["kask.example", "old.kask.example"], "emails": [], "links": ["https://kask.example/a"]}
    for on in ("-c", "-t", "-a", "-r", "-n", "-s", "--screenshot"):  # these would touch the company's own servers
        assert on not in ran[-1]
    for bad in ("-x.example", "kask", "kask.example/x", "KASK.example", "a b.example", "kask.example;id"):
        assert helper.post("/harvester", json={"domain": bad}).status_code == 422 and helper.post("/spiderfoot", json={"domain": bad}).status_code == 422


def test_spiderfoot_helper(helper, monkeypatch):
    def ev(kind, data):
        return json.dumps({"generated": 1, "type": kind, "data": data, "module": "m", "source": "kask.example"})
    text = "[" + ",\n".join([ev("Internet Name", "Old.kask.example"), ev("Email Address", "Mari@kask.example"), ev("Similar Domain", "kaask.example"), ev("Public Code Repository", "Name: k\nURL: https://github.com/x/kask\nDescription: {odd"),
                             ev("Internet Name", "other.example")]) + ',\n{"generated": 1, "ty'  # stopped in the middle
    out = {"now": (text, True)}
    monkeypatch.setattr(check, "_run_all", lambda *a: out["now"])
    r = helper.post("/spiderfoot", json={"domain": "kask.example"}).json()
    assert r == {"hosts": ["old.kask.example"], "emails": ["mari@kask.example"], "similar": ["kaask.example"], "code": ["https://github.com/x/kask"], "late": True}
    out["now"] = ("[]", False)
    assert helper.post("/spiderfoot", json={"domain": "kask.example"}).status_code == 502


def test_run_all_keeps_what_was_printed(tmp_path):
    env = {"SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")}
    text, late = check._run_all([sys.executable, "-c", "print('one', flush=True); import time; time.sleep(30)"], tmp_path, 4, env)
    assert text.strip() == "one" and late
    assert check._run_all([sys.executable, "-c", "print('two')"], tmp_path, 20, env) == ("two" + ("\r\n" if sys.platform == "win32" else "\n"), False)


def test_emailscan_leaves_out(tmp_path):
    """Site checks that message the person or pose as a browser are never run."""
    import asyncio
    import contextlib
    import types
    mods = []
    for name, src in (("shop", ""), ("canva", "from user_scanner.core.impersonate import x"), ("loud", ""), ("broken", "")):
        f = tmp_path / f"{name}.py"
        f.write_text(src)
        m = types.ModuleType(name)
        m.__file__ = str(f)
        mods.append(m)
    ran = []

    class Engine:
        @staticmethod
        async def check(m, email):
            ran.append(m.__name__)
            if m.__name__ == "broken":
                raise ValueError("x")
            return types.SimpleNamespace(to_dict=lambda: {"site_name": "Shop", "url": "https://shop.ee", "status": "Registered"})

    def cats(is_email, no_nsfw):
        assert is_email and no_nsfw
        return {"shopping": tmp_path}
    helpers = types.SimpleNamespace(load_categories=cats, load_modules=lambda f: mods, get_site_name=lambda m: m.__name__.capitalize(), is_loud=lambda n, is_email: n.lower() == "loud")
    got = asyncio.run(emailscan.scan("kim@x.ee", Engine, helpers, contextlib.nullcontext))
    assert sorted(ran) == ["broken", "shop"] and got["left_out"] == 2 and [x["status"] for x in got["sites"]] == ["Registered", "Error"]


def test_own_domains_are_not_accounts(firm):
    assert post(firm, "/mailbox", items=[sender("mail.kask.example")], mails=5).json() == {"sites": 0, "sure": 0}
    assert mailbox.own() == {"kask.example", "tamm.example"}
