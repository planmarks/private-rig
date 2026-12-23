"""Incognito's newsletters: tags, the ways to unsubscribe, and the one request that is sent."""
import time

import pytest
from fastapi.testclient import TestClient
from test_incognito import KEY, clean, me  # noqa: F401
from test_private import c  # noqa: F401

from app import check, netguard
from private import files, newsletters
from private import incognito as inc


@pytest.fixture()
def kim(c, clean):  # noqa: F811
    me(c, usernames=[], social={})
    newsletters._file().unlink(missing_ok=True)
    yield c
    newsletters._file().unlink(missing_ok=True)


def sub(sender="news@shop.example", **k):
    return {"sender": sender, "to": "kim@x.ee", "name": "Shop", "subject": "Sale", "n": 5, "first": "2024-01-01", "last": "2026-01-02", "at": "2026-01-02", "post": "", "link": "", "mail": "", **k}


ONE = {"post": "https://u.shop.example/x?t=SECRET", "link": "https://u.shop.example/x?t=SECRET"}


def post(c, path="", who="", **k):  # noqa: F811
    return c.post("/api/incognito/subs" + path + (f"?person={who}" if who else ""), json=k)


def items(c, who=""):  # noqa: F811
    return {x["sender"]: x for x in c.get("/api/incognito/subs" + (f"?person={who}" if who else "")).json()["items"]}


def test_ways_to_leave(kim):
    rows = [sub(**ONE), sub("a@page.example", link="https://page.example/out"), sub("b@mail.example", mail="mailto:stop@mail.example?subject=stop%20me&cc=x@evil.example&body=hi"),
            sub("c@none.example"), sub("d@bad.example", link="javascript:alert(1)"), sub("e@bad.example", link="https://me:pw@bad.example/"), sub("f@bad.example", mail="mailto:a@b.ee,c@d.ee"),
            sub("g@plain.example", post="http://plain.example/x", link="http://plain.example/x"), sub("h@forged.example", forged=True, **ONE), sub("not an address", **ONE)]
    assert post(kim, items=rows).json() == {"subs": 5}
    got = items(kim)
    assert {k: v["way"] for k, v in got.items()} == {"news@shop.example": "auto", "a@page.example": "page", "b@mail.example": "mail", "g@plain.example": "page", "h@forged.example": "page"}
    assert got["b@mail.example"]["mail"] == "mailto:stop@mail.example?subject=stop%20me&body=hi"
    assert got["news@shop.example"]["link"] == "" and got["news@shop.example"]["goes"] == "u.shop.example"
    assert "SECRET" not in kim.get("/api/incognito").text


def test_only_unwanted_ones_are_left(kim, monkeypatch):
    asked = []
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=0: asked.append((path, body["url"])) or {"why": "no.example answered 404" if "no." in body["url"] else ""})
    post(kim, items=[sub(**ONE), sub("a@no.example", post="https://no.example/x", link="https://no.example/x"), sub("k@keep.example", **ONE), sub("p@page.example", link="https://page.example/")])
    ids = {k: v["id"] for k, v in items(kim).items()}
    assert post(kim, "/leave", ids=[ids["news@shop.example"]]).status_code == 400 and not asked  # not tagged
    post(kim, "/tag", ids=[ids["k@keep.example"]], tag="keep")
    post(kim, "/tag", ids=[ids["news@shop.example"], ids["a@no.example"], ids["p@page.example"]], tag="unwanted")
    assert post(kim, "/leave", ids=list(ids.values())).status_code == 400 and not asked  # one of them is to be kept
    said = post(kim, "/leave", ids=[ids["news@shop.example"], ids["a@no.example"], ids["p@page.example"]]).json()["said"]
    assert said == {ids["news@shop.example"]: "", ids["a@no.example"]: "no.example answered 404"} and len(asked) == 2 and asked[0][0] == "/unsubscribe"
    got = items(kim)
    assert newsletters.counts() == {"total": 4, "keep": 1, "unwanted": 2, "done": 1, "open": 0}
    assert got["news@shop.example"]["done"] and got["news@shop.example"]["how"] == "auto" and got["a@no.example"]["way"] == "page" and got["a@no.example"]["link"]
    assert post(kim, "/leave", ids=[ids["news@shop.example"]]).json()["said"] == {} and len(asked) == 2  # not twice
    post(kim, "/done", ids=[ids["p@page.example"]], done=True)
    assert items(kim)["p@page.example"]["how"] == "page"
    post(kim, "/done", ids=[ids["p@page.example"]], done=False)
    assert not items(kim)["p@page.example"]["done"] and items(kim)["p@page.example"]["tag"] == "unwanted"
    assert post(kim, "/tag", ids=["nope"], tag="keep").status_code == 400 and post(kim, "/tag", ids=[ids["p@page.example"]], tag="x").status_code == 422


def test_reading_again(kim, monkeypatch):
    monkeypatch.setattr(inc, "call", lambda *a, **k: {"why": ""})
    post(kim, items=[sub(**ONE), sub(to="two@y.com", **ONE)])
    assert [x["to"] for x in kim.get("/api/incognito/subs").json()["items"]] == ["kim@x.ee", "two@y.com"]  # each address has its own
    k = next(x["id"] for x in kim.get("/api/incognito/subs").json()["items"] if x["to"] == "kim@x.ee")
    post(kim, "/tag", ids=[k], tag="unwanted")
    post(kim, "/leave", ids=[k])

    def now():
        return next(x for x in kim.get("/api/incognito/subs").json()["items"] if x["id"] == k)
    post(kim, items=[sub(n=2, last="2025-01-01", at="2025-01-01", post="https://old.example/", link="https://old.example/")])  # an older mailbox
    assert now()["done"] and now()["n"] == 5 and now()["last"] == "2026-01-02" and now()["goes"] == "u.shop.example"
    soon = time.strftime("%Y-%m-%d", time.localtime(time.time() + 5 * 86400))
    post(kim, items=[sub(last=soon, at=soon, **ONE)])
    assert now()["done"] and not now()["again"]
    with files._lock:
        import json
        d = json.loads(newsletters._file().read_text(encoding="utf-8"))
        d[k]["done"] -= 20 * 86400
        newsletters._file().write_text(json.dumps(d), encoding="utf-8")
    assert kim.get("/api/incognito").json()["subs"] == {"total": 2, "keep": 0, "unwanted": 1, "done": 0, "open": 1}  # to leave once more
    assert now()["again"] and not now()["done"] and now()["tag"] == "unwanted"
    assert post(kim, "/leave", ids=[k]).json()["said"] == {k: ""} and now()["done"]


def test_helper_off_says_nothing_about_the_sender(kim, monkeypatch):
    def off(*a, **k):
        raise inc.Off("The online check helper is not running.")
    monkeypatch.setattr(inc, "call", off)
    post(kim, items=[sub(**ONE)])
    k = items(kim)["news@shop.example"]["id"]
    post(kim, "/tag", ids=[k], tag="unwanted")
    r = post(kim, "/leave", ids=[k])
    assert r.status_code == 400 and "helper" in r.json()["detail"]
    x = items(kim)["news@shop.example"]
    assert not x["fail"] and not x["done"] and x["way"] == "auto"


def test_a_failed_one_may_work_with_a_newer_link(kim, monkeypatch):
    monkeypatch.setattr(inc, "call", lambda *a, **k: {"why": "gone"})
    post(kim, items=[sub(**ONE)])
    k = items(kim)["news@shop.example"]["id"]
    post(kim, "/tag", ids=[k], tag="unwanted")
    post(kim, "/leave", ids=[k])
    post(kim, items=[sub(**ONE)])
    assert items(kim)["news@shop.example"]["fail"] == "gone"
    post(kim, items=[sub(last="2026-02-01", at="2026-02-01", **ONE)])
    assert items(kim)["news@shop.example"]["way"] == "auto"


def test_family_has_its_own(kim):
    pid = inc.save_member({"id": "", "name": "Mari Maasikas", "emails": ["mari@x.ee"], "phones": [], "usernames": [], "about": [], "social": {}, "address": "", "agreed": True})
    pid = pid if isinstance(pid, str) else pid["id"]
    post(kim, who=pid, items=[sub(**ONE)])
    assert not items(kim) and items(kim, pid)
    with inc.person(pid):
        f = newsletters._file()
    inc.remove_member(pid)
    assert not f.exists()
    post(kim, items=[sub(**ONE)])
    post(kim, "/clear")
    assert not items(kim) and not newsletters._file().exists()


def test_the_request(monkeypatch):
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    sent, t, h = [], TestClient(check.app), {"x-check-key": KEY}

    def fetch(url, **k):
        sent.append((url, k))
        if "202" in url:
            raise netguard.FetchError("answered 202", 202)
        if "bad" in url:
            raise netguard.FetchError("bad.example answered 500", 500)
        return b"", url
    monkeypatch.setattr(check, "fetch", fetch)
    ask = lambda url: t.post("/unsubscribe", json={"url": url}, headers=h)  # noqa: E731
    assert ask("https://a.example/x").json() == {"why": ""} and ask("https://a.example/202").json() == {"why": ""}
    assert ask("https://bad.example/").json() == {"why": "bad.example answered 500"}
    assert sent[0][1]["body"] == b"List-Unsubscribe=One-Click" and sent[0][1]["headers"] == {"Content-Type": "application/x-www-form-urlencoded"}
    assert ask("http://a.example/x").status_code == 422 and t.post("/unsubscribe", json={"url": "https://a.example/x"}).status_code == 403
    monkeypatch.setattr(check, "fetch", netguard.fetch)
    assert "private address" in ask("https://127.0.0.1/x").json()["why"]  # never into the home network


def test_mails_are_parsed_without_their_styles():
    """The page's rules make the browser report every style in a parsed mail; 50 newsletters were enough to crash it."""
    from pathlib import Path
    web = Path(__file__).resolve().parent.parent / "private" / "web"
    used = {f.name: f.read_text(encoding="utf-8").count("new DOMParser()") for f in web.glob("*.js")}
    assert {k: n for k, n in used.items() if n} == {"mailbox.js": 1}  # only in mbxDoc, which takes the styles out


def test_several_mailboxes(kim):
    def read(mails, **k):
        return kim.post("/api/incognito/mailbox", json={"items": [], "mails": mails, **k})

    def boxes():
        r = kim.get("/api/incognito").json()["results"]["mailbox"]
        return r["mails"], [(x["name"], x["owner"], x["mails"]) for x in r["boxes"]]
    with files._lock:  # a list from before mailboxes were counted one by one
        d = inc.load()
        d["results"]["mailbox"] = {"time": 5, "mails": 100, "items": []}
        inc._save(d)
    read(200, name="Mail.mbox", size=7, owner="two@y.com")
    assert boxes() == (300, [("", "", 100), ("Mail.mbox", "two@y.com", 200)])
    read(100, name="Mail.mbox", size=9, owner="kim@x.ee")  # the old one once more, now with its name
    read(200, name="Mail.mbox", size=7, owner="not an address")
    assert boxes() == (300, [("Mail.mbox", "kim@x.ee", 100), ("Mail.mbox", "", 200)])
    post(kim, items=[sub(**ONE)])
    k = items(kim)["news@shop.example"]["id"]
    post(kim, "/tag", ids=[k], tag="keep")
    assert post(kim, items=[sub("b@other.example", to="two@y.com", **ONE)]).json() == {"subs": 2}
    assert items(kim)["news@shop.example"]["tag"] == "keep" and items(kim)["b@other.example"]["to"] == "two@y.com"
