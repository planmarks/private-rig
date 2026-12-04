import hashlib

import pytest
from fastapi.testclient import TestClient
from test_private import c  # noqa: F401

from app import check
from private import files
from private import incognito as inc
from private import vault

ROOT = files.ROOT
KEY = "k" * 40


@pytest.fixture()
def clean():
    yield
    vault.lock()
    vault._tries.update(n=0, until=0.0)
    for f in (vault.path(), inc._file(), ROOT / "me/.settings.json", ROOT / "me/Personal profile.md"):
        f.unlink(missing_ok=True)


def test_vault(c, clean):  # noqa: F811
    assert c.get("/api/vault").json()["exists"] is False
    assert c.post("/api/vault/unlock", json={"password": "x" * 12}).status_code == 400
    assert c.post("/api/vault/create", json={"password": "short"}).status_code == 400
    assert c.post("/api/vault/create", json={"password": "vault pass 1"}).json() == {"entries": []}
    assert c.post("/api/vault/create", json={"password": "vault pass 1"}).status_code == 400  # only one vault
    rows = [{"where": "  mail   site ", "password": "Secret-Hunter-77"}, {"where": "", "password": ""}, {"where": "bank", "password": "pw2"}]
    assert c.post("/api/vault/save", json={"entries": rows}).json()["entries"] == [
        {"where": "mail site", "password": "Secret-Hunter-77"}, {"where": "bank", "password": "pw2"}]
    raw = vault.path().read_bytes()
    assert b"Secret-Hunter-77" not in raw and b"mail site" not in raw  # the file is encrypted
    assert c.get("/api/vault/entries").json()["entries"][1]["where"] == "bank"
    c.post("/api/vault/lock", json={})
    assert c.get("/api/vault").json() == {"exists": True, "open": False, "idle_minutes": 15}
    assert c.get("/api/vault/entries").status_code == 400
    assert c.post("/api/vault/save", json={"entries": []}).status_code == 400
    assert "Wrong" in c.post("/api/vault/unlock", json={"password": "vault pass 2"}).json()["detail"]
    assert len(c.post("/api/vault/unlock", json={"password": "vault pass 1"}).json()["entries"]) == 2
    # a new vault password; the old one stops working
    assert c.post("/api/vault/password", json={"old": "nope nope nope", "new": "vault pass 2"}).status_code == 400
    assert c.post("/api/vault/password", json={"old": "vault pass 1", "new": "vault pass 2"}).status_code == 200
    vault.lock()
    assert c.post("/api/vault/unlock", json={"password": "vault pass 1"}).status_code == 400
    assert len(c.post("/api/vault/unlock", json={"password": "vault pass 2"}).json()["entries"]) == 2
    # signing out locks it
    c.post("/api/logout", json={})
    assert vault.state()["open"] is False
    c.headers["Authorization"] = "Bearer " + c.post("/api/login", json={"password": "private test pw"}).json()["token"]


def test_vault_waits_after_wrong_tries(clean):
    vault.create("vault pass 1")
    vault.lock()
    for _ in range(5):
        with pytest.raises(files.Bad, match="Wrong"):
            vault.unlock("bad password")
    with pytest.raises(files.Bad, match="Wait"):
        vault.unlock("vault pass 1")  # even the right one, for a minute


def test_vault_locks_by_itself(clean, monkeypatch):
    vault.create("vault pass 1")
    monkeypatch.setattr(vault, "IDLE", -1)
    with pytest.raises(files.Bad, match="locked"):
        vault.entries()


def me(c, **k):  # noqa: F811
    d = {"name": "Kim Õun", "email": "Kim@X.ee", "phone": "+372 5123 4567", "other_emails": ["two@y.com", "bad", ""],
         "other_phones": ["5555 1234"], "usernames": ["@kimoun", "kim oun!"], "other_links": ["https://blog.kim.ee"],
         "social": {"github": "https://github.com/kimgit", "linkedin": "https://www.linkedin.com/in/kim-oun/", "nope": "x"}, **k}
    assert c.post("/api/me", json=d).status_code == 200


def test_more_personal_fields(c, clean):  # noqa: F811
    me(c)
    m = c.get("/api/me").json()
    assert m["other_emails"] == ["two@y.com", "bad"] and m["other_phones"] == ["5555 1234"] and m["other_links"] == ["https://blog.kim.ee"]
    assert {k: v for k, v in m["social"].items() if v} == {"github": "https://github.com/kimgit", "linkedin": "https://www.linkedin.com/in/kim-oun/"}
    assert m["social_names"]["linkedin"] == "LinkedIn"
    profile = (ROOT / "me/Personal profile.md").read_text(encoding="utf-8")
    assert "two@y.com" not in profile and "kimgit" not in profile  # not in the profile or the CV
    t = inc.targets()
    assert t["emails"] == ["kim@x.ee", "two@y.com"] and t["phones"] == ["+372 5123 4567", "5555 1234"]
    assert sorted(t["usernames"]) == ["kim-oun", "kimgit", "kimoun"]
    q = inc.queries(t)
    assert '"Kim Õun"' in q and '"37251234567"' in q and '"kimgit"' in q


def test_handles():
    assert inc.handle("https://x.com/@kim_1") == "kim_1"
    assert inc.handle("https://www.facebook.com/profile.php?id=1") == ""
    assert inc.handle("https://www.youtube.com/channel/UCabc") == ""
    assert inc.handle("not a link") == ""


def fake(calls, page="a"):
    sha = hashlib.sha1(b"Secret-Hunter-77").hexdigest().upper()

    def call(path, body):
        calls.append((path, body))
        return {"/pwned-range": lambda: {sha[:5]: {sha[5:]: 42}},
                "/email-breaches": lambda: {"source": "XposedOrNot", "breaches": [{"name": "Big", "domain": "big.com", "date": "2020", "data": ["Emails"]}]},
                "/email-accounts": lambda: {"accounts": [{"site": "Gravatar", "found": False, "url": "https://g"}]},
                "/username": lambda: {"sites": [{"site": "GitHub", "url": "https://github.com/" + body.get("username", ""), "found": True}], "by_hand": []},
                "/mentions": lambda: {"results": [{"url": "https://a.ee/" + page, "title": "A", "text": ""}]}}[path]()
    return call


def test_checks(c, clean, monkeypatch):  # noqa: F811
    me(c)
    vault.create("vault pass 1")
    vault.save([{"where": "mail", "password": "Secret-Hunter-77"}, {"where": "bank", "password": "something else 9"}])
    calls = []
    monkeypatch.setattr(inc, "call", fake(calls))
    inc._all(list(inc.PARTS))
    r = c.get("/api/incognito").json()
    assert not r["progress"]["running"] and not r["progress"]["errors"]
    assert r["results"]["passwords"]["items"] == [{"where": "mail", "count": 42}, {"where": "bank", "count": 0}]
    sent = [b for p, b in calls if p == "/pwned-range"][0]["prefixes"]
    assert all(len(x) == 5 for x in sent) and "Secret" not in str(calls)  # only 5 letters of each fingerprint
    assert [x["email"] for x in r["results"]["breaches"]["items"]] == ["kim@x.ee", "two@y.com"]
    assert len(r["results"]["usernames"]["items"]) == 3
    assert all(not x["new"] for row in r["results"]["mentions"]["items"] for x in row["results"])  # the first check has nothing new
    monkeypatch.setattr(inc, "call", fake(calls, "b"))
    inc._all(["mentions"])
    rows = [x for row in inc.load()["results"]["mentions"]["items"] for x in row["results"]]
    assert rows and all(x["new"] and x["url"] == "https://a.ee/b" for x in rows)
    # the passwords part asks for the vault
    vault.lock()
    inc._run["errors"] = []
    inc._all(["passwords", "breaches"])
    errs = inc.progress()["errors"]
    assert errs and "unlock the password vault" in errs[0]
    # the helper is off: stop and say so
    def off(path, body):
        raise inc.Off("The online check helper is not running.")
    monkeypatch.setattr(inc, "call", off)
    inc._run["errors"] = []  # start() does this
    inc._all(["breaches", "usernames"])
    assert inc.progress()["errors"] == ["The online check helper is not running."]


def test_brokers_and_letter(c, clean):  # noqa: F811
    me(c)
    b = c.get("/api/incognito").json()["brokers"]
    assert {x["id"] for x in b} >= {"inforegister", "spokeo"} and all(x["status"] == "" for x in b)
    assert next(x for x in b if x["id"] == "spokeo")["search"] == "https://www.spokeo.com/Kim-%C3%95un"
    assert c.post("/api/incognito/broker", json={"id": "spokeo", "status": "asked", "note": "sent 5.12"}).status_code == 200
    assert c.post("/api/incognito/broker", json={"id": "spokeo", "status": "maybe"}).status_code == 400
    assert c.post("/api/incognito/broker", json={"id": "nobody", "status": "asked"}).status_code == 400
    x = next(x for x in c.get("/api/incognito").json()["brokers"] if x["id"] == "spokeo")
    assert x["status"] == "asked" and x["note"] == "sent 5.12"
    t = c.get("/api/incognito/letter?kind=erase").json()["text"]
    assert "Article 17" in t and "two@y.com" in t and "+372 5123 4567" in t
    assert "Article 15" in c.get("/api/incognito/letter?kind=access").json()["text"]


def test_incognito_settings(c, clean):  # noqa: F811
    assert c.post("/api/incognito/settings", json={"auto": True, "hibp_key": "abc123"}).status_code == 200
    assert c.get("/api/incognito").json()["settings"] == {"auto": True, "hibp": True}
    c.post("/api/incognito/settings", json={"auto": False})  # no key given: the key stays
    assert inc.load()["settings"]["hibp_key"] == "abc123"
    c.post("/api/incognito/settings", json={"auto": False, "hibp_key": ""})
    assert c.get("/api/incognito").json()["settings"] == {"auto": False, "hibp": False}
    assert c.post("/api/incognito/settings", json={"hibp_key": "a b"}).status_code == 422


def test_check_helper_needs_the_key(monkeypatch):
    t = TestClient(check.app)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", "short")
    assert t.post("/pwned-range", json={"prefixes": []}, headers={"x-check-key": "short"}).status_code == 403  # too short a key is no key
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    assert t.post("/pwned-range", json={"prefixes": []}).status_code == 403
    assert t.post("/pwned-range", json={"prefixes": []}, headers={"x-check-key": "x" * 40}).status_code == 403
    assert t.get("/pwned-range", headers={"x-check-key": KEY}).status_code == 415
    assert t.post("/pwned-range", content=b"prefixes", headers={"x-check-key": KEY, "content-type": "text/plain"}).status_code == 415
    assert t.post("/pwned-range", json={"prefixes": ["ZZZZZ"]}, headers={"x-check-key": KEY}).status_code == 400
    got = []

    def fetch(url, **k):
        got.append((url, k.get("headers")))
        return b"0018A45C4D1DEF81644B54AB7F969B88D65:3\r\n00D4F6E8FA6EECAD2A3AA415EEC418D38EC:0\r\n", None
    monkeypatch.setattr(check, "fetch", fetch)
    r = t.post("/pwned-range", json={"prefixes": ["abcde"]}, headers={"x-check-key": KEY}).json()
    assert r == {"ABCDE": {"0018A45C4D1DEF81644B54AB7F969B88D65": 3}}  # padding lines (:0) dropped
    assert got == [("https://api.pwnedpasswords.com/range/ABCDE", {"Add-Padding": "true"})]


def test_username_check(monkeypatch):
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check, "_get", lambda url, headers=None, kinds=None: (404, b""))
    r = TestClient(check.app).post("/username", json={"username": "kimoun"}, headers={"x-check-key": KEY}).json()
    assert r["sites"] and all(s["found"] in (False, None) for s in r["sites"]) and r["by_hand"]
    assert TestClient(check.app).post("/username", json={"username": "../etc"}, headers={"x-check-key": KEY}).status_code == 422
