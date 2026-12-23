"""Asking Google and Bing to stop showing pages for a name: the links, the text, the deadline, a refusal and the complaint."""
import time

import pytest
from test_incognito import clean, me  # noqa: F401
from test_private import c  # noqa: F401

from private import delist, dossier, files, letters
from private import incognito as inc

A, B = "https://news.example.ee/1", "http://forum.example.com/user?id=45"


@pytest.fixture()
def kim(c, clean):  # noqa: F811
    me(c)
    return c


def ask(c, path="", **k):  # noqa: F811
    return c.post("/api/incognito/delist" + path, json={"engine": "google", "links": A, "names": ["Kim Tamm"], "reasons": ["old"], **k})


def test_links():
    assert delist.links(f"  {A}\n\n{B}\r\n{A}\n") == [A, B]  # empty lines and doubles go
    for good in ("https://õun.ee/leht", "https://www.google.com/maps/contrib/1", "https://sites.google.com/view/kim", "https://example.ee", "https://example.ee:8443/a%20b"):
        assert delist.links(good) == [good]
    for bad, why in (("www.example.ee/1", "https://"), ("example.ee", "https://"), ("ftp://example.ee/1", "https://"), (f"{A} {B}", "own line"), (f"{A}, {B}", "own line"), ("https://localhost/x", "not a web"),
                     ("https://", "not a web"), ("https://a:b@example.ee/", "not a web"), ("https://[x/", "not a web"), ("https://www.google.com/search?q=Kim", "search results"),
                     ("https://www.google.co.uk/url?q=x", "search results"), ("https://www.bing.com/search?q=Kim", "search results"), ("https://duckduckgo.com/?q=Kim", "search results"), ("javascript:alert(1)", "https://")):
        with pytest.raises(files.Bad, match="Line 2 .*" + why):
            delist.links(f"{A}\n{bad}")
    for bad in ("", " \n ", "\n".join(f"https://example.ee/{i}" for i in range(31))):
        with pytest.raises(files.Bad):
            delist.links(bad)


def test_text(kim):
    r = ask(kim).json()
    assert r["links"] == [A] and r["form"].startswith("https://reportcontent.google.com/") and "This page is about me" in r["text"] and "“Kim Tamm”" in r["text"] and "no longer relevant" in r["text"]
    r = ask(kim, engine="bing", links=f"{A}\n{B}", lang="et", names=["Kim Tamm", "Kim Õun"], note="Minu vana aadress").json()
    assert "bing.com" in r["form"] and "Need lehed on" in r["text"] and "„Kim Õun“" in r["text"] and "Minu vana aadress" in r["text"]
    for bad in ({"reasons": []}, {"reasons": ["nobody"]}, {"names": [" "]}, {"links": "news.example.ee"}):
        assert ask(kim, **bad).status_code == 400 and ask(kim, "/sent", **bad).status_code == 400
    assert ask(kim, engine="yahoo").status_code == 422 and ask(kim, reasons=[], note="My old address").status_code == 200
    assert not inc.load()["asks"]  # writing the text saves nothing
    assert kim.get("/api/incognito").json()["delist"]["names"][0]


def test_deadline_refusal_and_complaint(kim):
    bid = ask(kim, "/sent", links=f"{A}\n{B}").json()["id"]
    assert ask(kim, "/sent", links=f"{A}\n{B}").status_code == 400 and ask(kim, "/sent", engine="bing", links=f"{A}\n{B}").status_code == 200
    one = lambda: next(b for b in kim.get("/api/incognito").json()["asks"] if b["id"] == bid)  # noqa: E731
    keys = lambda: {a["key"]: a["title"] for a in dossier.report(inc.load())["tasks"]}  # noqa: E731
    b = one()
    assert b["engine"] == "google" and not b["late"] and b["next"] == "complain" and b["due"] == letters.months(b["letters"][0]["time"], 1) and f"ask/{bid}/wait" in keys()
    for kind in ("erase", "remind", "access"):  # only the form, never a letter
        assert kim.post("/api/incognito/letter", json={"kind": kind, "id": bid}).status_code == 400 and kim.post("/api/incognito/letter/sent", json={"kind": kind, "id": bid}).status_code == 400
    assert kim.post("/api/incognito/delist/refused", json={"id": bid}).status_code == 200
    b = one()
    assert b["refused"] and b["next"] == "complain" and "refused" in keys()[f"ask/{bid}/complain"]
    r = kim.post("/api/incognito/letter", json={"kind": "complain", "id": bid, "found": b["found"]}).json()
    assert "otsingumootor keeldus" in r["body"] and "artikli 12" not in r["body"] and A in r["body"] and B in r["body"] and "Google Search" in r["body"]
    kim.post("/api/incognito/delist/refused", json={"id": bid, "yes": False})
    with files._lock:
        d = inc.load()
        d["asks"][bid]["letters"][0]["time"] = time.time() - 40 * 86400
        inc._save(d)
    assert one()["late"] and "no answer in time" in keys()[f"ask/{bid}/complain"]
    r = kim.post("/api/incognito/letter", json={"kind": "complain", "id": bid}).json()
    assert "artikli 12 lõiget 3" in r["body"] and "keeldus" not in r["body"]
    assert kim.post("/api/incognito/letter/sent", json={"kind": "complain", "id": bid}).status_code == 200 and not one()["next"]
    assert kim.post("/api/incognito/letter/settle", json={"id": bid, "what": "done"}).status_code == 200
    assert not [k for k in keys() if bid in k] and kim.post("/api/incognito/delist/refused", json={"id": bid}).status_code == 400
    assert kim.post("/api/incognito/delist/refused", json={"id": "spokeo"}).status_code == 400
