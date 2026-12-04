import hashlib
from pathlib import Path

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


def fake(calls, page="a", signed_in=True):
    sha = hashlib.sha1(b"Secret-Hunter-77").hexdigest().upper()

    def call(path, body, seconds=180):
        calls.append((path, body))
        u = body.get("username", "")
        return {"/tools": lambda: {"sherlock": True, "maigret": True, "ghunt": True, "ghunt_signed_in": signed_in},
                "/sherlock": lambda: {"checked": 400, "sites": [{"site": "GitHub", "url": "https://www.github.com/" + u, "found": True},
                                                                 {"site": "Odd", "url": "https://odd.io/" + u, "found": None}]},
                "/maigret": lambda: {"sites": [{"site": "Keybase", "url": "https://keybase.io/" + u, "found": True, "info": {"fullname": "Kim"}}]},
                "/ghunt": lambda: {"found": body["email"] == "kim@x.ee", "name": "Kim", "id": "123"},
                "/pwned-range": lambda: {sha[:5]: {sha[5:]: 42}},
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
    names = r["results"]["usernames"]["items"]
    assert len(names) == 3 and not names[0]["errors"]
    s = {x["site"]: x for x in names[0]["sites"]}
    assert s["GitHub"]["by"] == ["Built-in check", "Sherlock"]  # the same page from two programs is one row
    assert s["Keybase"]["info"] == {"fullname": "Kim"} and s["Odd"]["found"] is None
    assert names[0]["checked"] == {"Built-in check": "1 sites", "Sherlock": "400 sites", "Maigret": "500 sites"}
    assert [x["found"] for x in r["results"]["google"]["items"]] == [True, False]
    assert r["summary"] == {"passwords": 1, "passwords_total": 2, "breaches": 1, "accounts": 6, "google": 1, "pages": 1, "pages_new": 0}
    assert r["history"][-1]["accounts"] == 6
    assert all(not x["new"] for row in r["results"]["mentions"]["items"] for x in row["results"])  # the first check has nothing new
    monkeypatch.setattr(inc, "call", fake(calls, "b"))
    inc._all(["mentions"])
    rows = [x for row in inc.load()["results"]["mentions"]["items"] for x in row["results"]]
    assert rows and all(x["new"] and x["url"] == "https://a.ee/b" for x in rows)
    # the passwords part asks for the vault
    vault.lock()
    inc._run["errors"] = []
    monkeypatch.setattr(inc, "call", fake(calls, "b", signed_in=False))
    c.post("/api/incognito/settings", json={"tools": {"sherlock": False, "maigret_all": True}})
    n = len(calls)
    inc._all(["usernames"])
    assert {p for p, b in calls[n:] if p in ("/sherlock", "/maigret")} == {"/maigret"} and calls[-1][1]["all"] is True
    inc._all(["passwords", "breaches", "google"])
    errs = inc.progress()["errors"]
    assert errs and "unlock the password vault" in errs[0] and "GHunt is not signed in" in errs[1]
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
    assert c.get("/api/incognito").json()["settings"] == {"auto": True, "hibp": True, "tools": inc.TOOLS}
    c.post("/api/incognito/settings", json={"auto": False})  # no key given: the key stays
    assert inc.load()["settings"]["hibp_key"] == "abc123"
    c.post("/api/incognito/settings", json={"auto": False, "hibp_key": ""})
    assert c.get("/api/incognito").json()["settings"] == {"auto": False, "hibp": False, "tools": inc.TOOLS}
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


def test_tool_programs(monkeypatch, tmp_path):
    import json as js
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(check, "OSINT", tmp_path / "osint")
    t, h = TestClient(check.app), {"x-check-key": KEY}
    assert t.post("/tools", json={}, headers=h).json() == {"sherlock": False, "maigret": False, "ghunt": False, "ghunt_signed_in": False}
    assert t.post("/sherlock", json={"username": "kim"}, headers=h).status_code == 409
    for n in ("sherlock", "maigret", "ghunt"):
        (tmp_path / "osint" / n / "bin").mkdir(parents=True)
        (tmp_path / "osint" / n / "bin" / n).write_text("")
    assert t.post("/sherlock", json={"username": "-o"}, headers=h).status_code == 422  # never an option
    assert t.post("/ghunt", json={"email": "-x@y.com"}, headers=h).status_code == 422
    ran = []

    def run(cmd, out, seconds):
        ran.append([str(x) for x in cmd])
        d = Path(out)
        if cmd[0].name == "sherlock":
            (d / "out").mkdir()
            (d / "out/kim.csv").write_text("username,name,url_main,url_user,exists,http_status,response_time_s\n"
                                          "kim,GitHub,https://github.com/,https://github.com/kim,Claimed,200,1\n"
                                          "kim,GitLab,https://gitlab.com/,https://gitlab.com/kim,Available,200,1\n"
                                          "kim,Odd,https://odd.io/,https://odd.io/kim,WAF,403,1\n", encoding="utf-8")
        if cmd[0].name == "maigret":
            (d / "out").mkdir()
            (d / "out/report_kim_simple.json").write_text(js.dumps({
                "GitHub": {"url_user": "https://github.com/kim", "status": {"status": "Claimed", "url": "https://github.com/kim", "ids": {"fullname": "Kim", "_extractor": "x"}}},
                "Nope": {"status": {"status": "Available"}}, "Bad": "x"}), encoding="utf-8")
        if cmd[0].name == "ghunt":
            if "nobody" in cmd[-1]:
                return 1, "[-] The target wasn't found."
            (d / "out.json").write_text(js.dumps({"PROFILE_CONTAINER": {"profile": {"personId": "42", "names": {"PROFILE": {"fullname": "Kim"}},
                "profilePhotos": {"PROFILE": {"isDefault": False, "url": "https://p"}}}, "maps": {"reviews": [1, 2], "photos": []}, "calendar": {"x": 1}}}))
        return 0, ""
    monkeypatch.setattr(check, "_run", run)
    r = t.post("/sherlock", json={"username": "kim"}, headers=h).json()
    assert r == {"checked": 3, "sites": [{"site": "GitHub", "url": "https://github.com/kim", "found": True}, {"site": "Odd", "url": "https://odd.io/kim", "found": None}]}
    assert ran[-1][-2:] == ["--", "kim"] and "--cloudflare-bypass" not in ran[-1]
    r = t.post("/maigret", json={"username": "kim", "all": True}, headers=h).json()
    assert r == {"sites": [{"site": "GitHub", "url": "https://github.com/kim", "found": True, "info": {"fullname": "Kim"}}]}
    assert "-a" in ran[-1] and ran[-1][-2:] == ["--", "kim"] and "--cloudflare-bypass" not in ran[-1] and "--use-disabled-sites" not in ran[-1]
    assert t.post("/ghunt", json={"email": "kim@x.ee"}, headers=h).status_code == 409  # not signed in
    (tmp_path / ".malfrats/ghunt").mkdir(parents=True)
    (tmp_path / ".malfrats/ghunt/creds.m").write_text("x")
    assert t.post("/tools", json={}, headers=h).json()["ghunt_signed_in"] is True
    r = t.post("/ghunt", json={"email": "Kim@X.ee"}, headers=h).json()
    assert r["found"] and r["id"] == "42" and r["name"] == "Kim" and r["own_photo"] and r["maps_reviews"] == 2 and r["calendar"]
    assert ran[-1][-2:] == ["--", "kim@x.ee"]
    assert t.post("/ghunt", json={"email": "nobody@x.ee"}, headers=h).json() == {"found": False}


def test_username_check(monkeypatch):
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check, "_get", lambda url, headers=None, kinds=None: (404, b""))
    r = TestClient(check.app).post("/username", json={"username": "kimoun"}, headers={"x-check-key": KEY}).json()
    assert r["sites"] and all(s["found"] in (False, None) for s in r["sites"]) and r["by_hand"]
    assert TestClient(check.app).post("/username", json={"username": "../etc"}, headers={"x-check-key": KEY}).status_code == 422
