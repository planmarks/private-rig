"""Letters to data brokers: the text, what is told to the company, the deadlines and the reminders."""
import time
from datetime import datetime

import pytest
from test_incognito import clean, me  # noqa: F401
from test_private import c  # noqa: F401

from private import files, letters, notify
from private import incognito as inc

DAY = 86400


@pytest.fixture()
def kim(c, clean):  # noqa: F811
    me(c)
    return c


def write(c, **k):  # noqa: F811
    return c.post("/api/incognito/letter", json=k)


def sent(c, bid, kind="erase", to="", ago=0):  # noqa: F811
    r = c.post("/api/incognito/letter/sent", json={"id": bid, "kind": kind, "to": to})
    if ago:
        with files._lock:
            d = inc.load()
            d["brokers"][bid]["letters"][-1]["time"] = time.time() - ago * DAY
            inc._save(d)
    return r


def firm(c, bid):  # noqa: F811
    return next(b for b in c.get("/api/incognito").json()["brokers"] if b["id"] == bid)


def test_companies():
    ids = {b[0] for b in inc.BROKERS}
    assert set(letters.MAIL) <= ids and all(letters.ADDRESS.fullmatch(m) for m in letters.MAIL.values())
    assert all(r == "" or r.startswith("https://") for *_, r in inc.BROKERS)


def test_letter_text(kim):
    r = write(kim, kind="erase", id="spokeo").json()
    assert r["to"] == "privacy@spokeo.com" and r["lang"] == "en" and "Article 17" in r["body"] and "two@y.com" in r["body"]
    assert "+372 5123 4567" not in r["body"]  # a phone number only when you choose it
    assert "Phone: +372 5123 4567" in write(kim, kind="erase", id="spokeo", show=["Kim Õun", "+372 5123 4567", "someone else"]).json()["body"]
    assert "someone else" not in write(kim, kind="erase", id="spokeo", show=["someone else"]).json()["body"]
    r = write(kim, kind="access", id="inforegister", found="  https://www.inforegister.ee/kim \n\n my phone").json()
    assert r["lang"] == "et" and r["to"] == "andmekaitse@ir.ee" and "artikli 15" in r["body"] and "järgmisi andmeid:\nhttps://www.inforegister.ee/kim\nmy phone\n" in r["body"]
    assert "Article 15" in write(kim, kind="access", id="inforegister", lang="en").json()["body"]
    assert write(kim, kind="erase").json()["to"] == ""  # to any website
    for bad in ({"kind": "remind"}, {"kind": "erase", "id": "nobody"}):
        assert write(kim, **bad).status_code == 400
    assert write(kim, kind="erase", show=[]).json()["body"].count("@") == 0


def test_months():
    at = lambda *a: datetime(*a, 12).timestamp()  # noqa: E731
    assert letters.months(at(2027, 1, 31), 1) == at(2027, 2, 28) and letters.months(at(2026, 12, 5), 1) == at(2027, 1, 5) and letters.months(at(2026, 11, 30), 3) == at(2027, 2, 28)


def test_deadlines(kim):
    assert sent(kim, "spokeo", "remind").status_code == 400 and sent(kim, "spokeo", to="nope").status_code == 400 and sent(kim, "nobody").status_code == 400
    assert sent(kim, "spokeo", to="privacy@spokeo.com").status_code == 200
    b = firm(kim, "spokeo")
    assert b["status"] == "asked" and not b["late"] and b["next"] == "remind" and 27 * DAY < b["due"] - time.time() < 32 * DAY
    kim.post("/api/incognito/broker", json={"id": "spokeo", "status": "asked", "note": "wrote again"})
    assert firm(kim, "spokeo")["due"] == b["due"] and len(firm(kim, "spokeo")["letters"]) == 1  # a note does not restart the clock
    kim.post("/api/incognito/letter/undo", json={"id": "spokeo"})
    assert firm(kim, "spokeo")["status"] == "found"
    sent(kim, "spokeo", ago=40)
    assert firm(kim, "spokeo")["late"]
    kim.post("/api/incognito/letter/more", json={"id": "spokeo"})
    assert not firm(kim, "spokeo")["late"]
    kim.post("/api/incognito/letter/more", json={"id": "spokeo", "yes": False})
    day = time.strftime("%d/%m/%Y", time.localtime(time.time() - 40 * DAY))
    assert f"On {day} I sent" in write(kim, kind="remind", id="spokeo").json()["body"]
    sent(kim, "spokeo", "remind")
    b = firm(kim, "spokeo")
    assert not b["late"] and b["next"] == "complain" and 13 * DAY < b["due"] - time.time() < 15 * DAY
    with files._lock:
        d = inc.load()
        d["brokers"]["spokeo"]["letters"][-1]["time"] -= 20 * DAY / 2 + 5 * DAY
        inc._save(d)
    assert firm(kim, "spokeo")["late"]
    assert "broker/spokeo/complain" in [a["key"] for a in kim.get("/api/incognito").json()["report"]["tasks"]]
    r = write(kim, kind="complain", id="spokeo", lang="en").json()
    assert r["lang"] == "et" and r["form"].startswith("https://www.aki.ee/") and "Spokeo" in r["body"] and "meeldetuletus" in r["body"] and "taotlus isikuandmete kustutamiseks" in r["body"]
    sent(kim, "spokeo", "complain")
    assert not firm(kim, "spokeo")["due"]  # nothing more to count
    kim.post("/api/incognito/broker", json={"id": "spokeo", "status": "removed"})
    assert not any(a["key"].startswith("broker/spokeo") for a in kim.get("/api/incognito").json()["report"]["tasks"])


def test_marked_before_letters_existed(kim):
    with files._lock:
        d = inc.load()
        d["brokers"]["pipl"] = {"status": "asked", "note": "", "time": time.time() - 50 * DAY}
        inc._save(d)
    assert firm(kim, "pipl")["late"] and sent(kim, "pipl", "remind").status_code == 200
    assert [x["kind"] for x in firm(kim, "pipl")["letters"]] == ["erase", "remind"] and firm(kim, "pipl")["next"] == "complain"


def test_own_address_and_bell(kim):
    sent(kim, "mylife", to="help@mylife.example", ago=33)
    assert firm(kim, "mylife")["to"] == "help@mylife.example"
    a = kim.post("/api/incognito/family", json={"name": "Mari Maasikas", "agreed": True}).json()["id"]
    try:
        with inc.person(a):
            letters.sent("pipl", "erase", now=time.time() - 33 * DAY)
        titles = [n["title"] for n in letters.notices(datetime.now())]
        assert titles == ["✉️ MyLife has not answered", "✉️ Pipl has not answered Mari Maasikas"]
        assert titles[0] in [x["title"] for x in notify.refresh()]
        assert not letters.notices(datetime.fromtimestamp(time.time() + 30 * DAY))  # told once, not for ever
    finally:
        kim.post("/api/incognito/family/remove", json={"id": a})


def test_ask_what_leaked(kim):
    shop = {"name": "Shop", "domain": "shop.com", "date": "2021-04-01", "data": ["Emails", "Passwords"]}
    with files._lock:
        d = inc.load()
        d["results"]["breaches"] = {"time": 5, "items": [{"email": "two@y.com", "source": "X", "breaches": [shop, {"name": "Pood", "domain": "pood.ee", "date": "", "data": []}, {"name": "Big list", "domain": "", "date": "2019-01-01", "data": []}]}]}
        inc._save(d)
    r = write(kim, kind="access", leak="Shop").json()
    assert r["company"] == "Shop" and r["form"] == "https://shop.com" and r["to"] == "" and "Shop" in r["subject"] and r["lang"] == "en"
    for part in ("Article 15", "(shop.com), dated 01/04/2021.", "Emails, Passwords", "Exactly which of my data", "Email: two@y.com"):
        assert part in r["body"]
    assert r["body"].count("@") == 1  # the emails that were not in the leak stay out
    r = write(kim, kind="access", leak="Pood").json()
    assert r["lang"] == "et" and "andmelekkes" in r["body"] and "kuupäev" not in r["body"] and "artikli 15" in r["body"]
    for bad in ({"kind": "access", "leak": "Big list"}, {"kind": "access", "leak": "Never"}, {"kind": "erase", "leak": "Shop"}, {"kind": "access", "leak": "Shop", "id": "spokeo"}):
        assert write(kim, **bad).status_code == 400
