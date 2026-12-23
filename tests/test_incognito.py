import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_private import c  # noqa: F401

from app import check, pages
from private import contacts, files
from private import incognito as inc
from private import vault

ROOT = files.ROOT
KEY = "k" * 40


@pytest.fixture()
def clean():
    yield
    vault.lock()
    vault._tries.update(n=0, until=0.0)
    inc._queue.clear()
    for f in (vault.path(), *(ROOT / "me").glob(".incognito*.json"), ROOT / "me/.settings.json", ROOT / "me/Personal profile.md"):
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
        return {"/tools": lambda: {"sherlock": True, "maigret": True, "ghunt": True, "ghunt_signed_in": signed_in, "userscanner": True},
                "/stealers": lambda: {"computers": []},
                "/user-scanner": lambda: {"checked": 140, "unsure": 9, "left_out": 60, "sites": []},
                "/sherlock": lambda: {"checked": 400, "sites": [{"site": "GitHub", "url": "https://www.github.com/" + u, "found": True},
                                                                 {"site": "Odd", "url": "https://odd.io/" + u, "found": None}]},
                "/maigret": lambda: {"sites": [{"site": "Keybase", "url": "https://keybase.io/" + u, "found": True, "info": {"fullname": "Kim"}}]},
                "/ghunt": lambda: {"found": body["email"] == "kim@x.ee", "name": "Kim", "id": "123"},
                "/pwned-range": lambda: {sha[:5]: {sha[5:]: 42}},
                "/email-breaches": lambda: {"source": "XposedOrNot", "breaches": [{"name": "Big", "domain": "big.com", "date": "2020", "data": ["Emails"]}]},
                "/email-accounts": lambda: {"accounts": [{"site": "Gravatar", "found": False, "url": "https://g"}]},
                "/username": lambda: {"sites": [{"site": "GitHub", "url": "https://github.com/" + body.get("username", ""), "found": True}], "by_hand": []},
                "/page": lambda: {"on": "yes", "title": "A page", "quote": "… Kim Õun …", "where": "text", "also": [], "date": "", "gone": False, "why": ""},
                "/podcasts": lambda: {"results": []},
                "/news": lambda: {"results": []},
                "/mentions": lambda: {"results": [{"url": "https://a.ee/" + page, "title": "A", "text": ""}]}}[path]()
    return call


def test_checks(c, clean, monkeypatch):  # noqa: F811
    me(c)
    vault.create("vault pass 1")
    vault.save([{"where": "mail", "password": "Secret-Hunter-77"}, {"where": "bank", "password": "something else 9"}])
    calls = []
    monkeypatch.setattr(inc, "call", fake(calls))
    monkeypatch.setattr(inc, "GAP", 0)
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
    assert r["summary"] == {"passwords": 1, "passwords_total": 2, "breaches": 1, "stealers": 0, "accounts": 6, "google": 1, "pages": 1, "pages_new": 0}
    assert r["history"][-1]["accounts"] == 6
    assert all(not x["new"] for row in r["results"]["mentions"]["items"] for x in row["results"])  # the first check has nothing new
    monkeypatch.setattr(inc, "call", fake(calls, "b"))
    inc._all(["mentions"])
    items = inc.load()["results"]["mentions"]["items"]
    rows = [x for row in items if row["query"] != "Found earlier" for x in row["results"]]
    assert rows and all(x["new"] and x["url"] == "https://a.ee/b" for x in rows)
    # a page that named you stays, also when the search does not show it this time
    assert [(x["url"], x["new"]) for row in items if row["query"] == "Found earlier" for x in row["results"]] == [("https://a.ee/a", False)]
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


def test_brokers(c, clean):  # noqa: F811
    me(c)
    b = c.get("/api/incognito").json()["brokers"]
    assert {x["id"] for x in b} >= {"inforegister", "spokeo"} and all(x["status"] == "" for x in b)
    assert next(x for x in b if x["id"] == "spokeo")["search"] == "https://www.spokeo.com/Kim-%C3%95un"
    assert c.post("/api/incognito/broker", json={"id": "spokeo", "status": "asked", "note": "sent 5.12"}).status_code == 200
    assert c.post("/api/incognito/broker", json={"id": "spokeo", "status": "maybe"}).status_code == 400
    assert c.post("/api/incognito/broker", json={"id": "nobody", "status": "asked"}).status_code == 400
    x = next(x for x in c.get("/api/incognito").json()["brokers"] if x["id"] == "spokeo")
    assert x["status"] == "asked" and x["note"] == "sent 5.12"


def test_incognito_settings(c, clean):  # noqa: F811
    assert c.post("/api/incognito/settings", json={"auto": True, "hibp_key": "abc123"}).status_code == 200
    got = c.get("/api/incognito").json()["settings"]
    assert (got["auto"], got["hibp"], got["tools"]) == (True, True, inc.TOOLS) and got["pages"] == inc.PAGES
    c.post("/api/incognito/settings", json={"auto": False})  # no key given: the key stays
    assert inc.load()["settings"]["hibp_key"] == "abc123"
    c.post("/api/incognito/settings", json={"auto": False, "hibp_key": ""})
    got = c.get("/api/incognito").json()["settings"]
    assert (got["auto"], got["hibp"], got["tools"]) == (False, False, inc.TOOLS) and got["pages"] == inc.PAGES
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
    assert t.post("/tools", json={}, headers=h).json() == {"sherlock": False, "maigret": False, "ghunt": False, "userscanner": False, "harvester": False, "spiderfoot": False, "ghunt_signed_in": False}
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
                "GitHub": {"url_user": "https://github.com/kim", "status": {"status": "Claimed", "url": "https://github.com/kim", "ids": {"fullname": "Kim", "_extractor": "x"}, "tags": ["coding", 5]}},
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
    assert r == {"sites": [{"site": "GitHub", "url": "https://github.com/kim", "found": True, "info": {"fullname": "Kim"}, "tags": ["coding"]}]}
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


# ---------- pages about you

ARTICLE = """<html><head><title>Seriaalist tuntud noored</title><meta property="article:published_time" content="2021-08-17T16:00:00+03:00">
<meta property="og:description" content="Lugu saatest Rannamaja."></head><body><nav>Avaleht</nav><article><h1>Seriaalist tuntud noored</h1>
<p>%s</p><p>%s</p></article></body></html>"""
LONG = "Saates osalesid mitu noort, kellest paljud on tuttavad ka teistest saadetest ja lugudest. " * 8


def see(body, names=("Kim Õun",), url="https://a.ee/1", **k):
    return pages.look((ARTICLE % (body, LONG)).encode(), url, list(names), **k)


def test_page_names_you():
    r = see("Kohal olid Mari Tamm, Jaan Kask ja Kim Õun. Saade kestis tunni.", also=["Rannamaja", "Tartu"])
    assert r["on"] == "yes" and r["where"] == "text" and "Kim Õun" in r["quote"] and r["date"] == "2021-08-17" and r["also"] == ["Rannamaja"]
    for text in ("Kim Õunaga", "kim oun", "KIM ÕUN", "Kim J. Õun", "Õun, Kim", "Kim\u00a0Õun", "Kim Õuna", "Kim Õun’s"):
        assert see(f"Räägime {text} loost.")["on"] == "yes", text
    for text in ("Kim Õunapuu", "Joakim Õun", "Kim Tamm ja Mari Õun", "Kimõun"):
        assert see(f"Räägime {text} loost.")["on"] == "no", text
    assert see("Räägime Kim Tammega loost", ["Kim Tamm"])["on"] == "yes" and see("Kim Tammsaar", ["Kim Tamm"])["on"] == "no"
    assert see("Говорим о Киме Тамме", ["Ким Тамм"])["on"] == "no" and see("Это Ким Тамма друг", ["Ким Тамм"])["on"] == "yes"


def test_page_other_places():
    assert see("Nimeta lugu.", ["Kim Tammsoo"], "https://pod.ee/kimtammsoo")["where"] == "address"
    assert see("Helista (+372) 5123-4567.", [], terms=["+372 5123 4567"])["on"] == "yes"
    assert see("Kiri kim@x.ee siia", [], terms=["kim@x.ee"])["on"] == "yes" and see("Kiri joakim@x.ee siia", [], terms=["kim@x.ee"])["on"] == "no"
    hidden = b'<html><title>Lugu</title><script type="application/ld+json">{"articleBody":"Seal oli ka Kim \xc3\x95un."}</script><body><p>Telli</p></body></html>'
    assert pages.look(hidden, "https://a.ee/2", ["Kim Õun"])["where"] == "code"
    empty = pages.look(b"<html><title>App</title><body><div id=app></div></body></html>", "https://a.ee/3", ["Kim Õun"])
    assert empty["on"] == "unknown"  # its text shows only in a browser: that is not a no


def test_searches(c, clean):  # noqa: F811
    me(c, name="Kim Tamm")
    s = {**inc.PAGES, "names": ["Ким Тамм"], "words": ["Rannamaja", "Tartu Ülikool"]}
    got = inc.searches(inc.targets(), s, {"marks": {"https://www.pod.ee/kim": "me", "https://no.ee/x": "not"}})
    assert ('"Kim Tamm"', "ee-et") in got and ('"Kim Tamm"', "wt-wt") in got and ('"Kim Tammi"', "ee-et") in got
    assert ('"Kim Tamm" Rannamaja', "ee-et") in got and ('"Kim Tamm" "Tartu Ülikool"', "ee-et") in got
    assert ('"Kim Tamm" site:postimees.ee', "ee-et") in got and ('"Kim Tamm" site:pod.ee', "ee-et") in got and "no.ee" not in str(got)
    assert ('"Ким Тамм"', "ee-et") in got and ('"kim@x.ee"', "wt-wt") in got and len(got) == len(set(got)) <= 60


def test_mentions_are_opened_and_marked(c, clean, monkeypatch):  # noqa: F811
    me(c)
    monkeypatch.setattr(inc, "PAUSE", 0)
    opened, state = [], {"human": 0, "down": False}

    def call(path, body, seconds=180):
        if path == "/news":
            return {"results": []}
        if path == "/podcasts":
            return {"results": [{"url": "https://pod/1", "title": "Kim Õun · Show", "text": "talk"}]}
        if path == "/page":
            opened.append(body["url"])
            if state["down"]:
                return {"on": "unknown", "gone": False, "why": "closed"}
            on = {"https://a.ee/yes": "yes", "https://a.ee/no": "no"}.get(body["url"], "unknown")
            return {"on": on, "title": "T " + on, "quote": "q", "where": "text", "also": [], "date": "", "gone": False, "why": ""}
        if state["human"] and (state["human"] > 9 or body["region"] == "wt-wt"):  # 1: once, and not at the first search
            state["human"] -= 1
            raise files.Bad("DuckDuckGo asks for a human check now. Try again later.")
        return {"results": [{"url": "https://a.ee/" + x, "title": x, "text": ""} for x in ("yes", "no", "shut")]
                + [{"url": "https://closed.ee/1", "title": "Kim Õun | Closed site", "text": "about"}]}
    monkeypatch.setattr(inc, "call", call)
    inc._all(["mentions"])
    r = c.get("/api/incognito").json()
    assert sorted(opened) == ["https://a.ee/no", "https://a.ee/shut", "https://a.ee/yes", "https://closed.ee/1"]  # each once, the podcast not
    assert r["summary"]["pages"] == 4 and not r["results"]["mentions"]["late"]  # yes, shut, closed and the podcast
    closed = next(x for i in r["results"]["mentions"]["items"] for x in i["results"] if "closed" in x["url"])
    assert closed["on"] == "yes" and closed["where"] == "search"  # the search result itself names you
    inc._all(["mentions"])
    assert sorted(opened[4:]) == ["https://a.ee/shut", "https://closed.ee/1"]  # what was read is not opened again
    # not me: it no longer counts, and is not opened
    assert c.post("/api/incognito/mark", json={"keys": ["page/https://a.ee/shut"], "value": "not"}).status_code == 200
    assert c.post("/api/incognito/mark", json={"keys": ["page/https://zzz.ee"], "value": "me"}).status_code == 400
    assert c.post("/api/incognito/mark", json={"keys": ["page/https://a.ee/yes"], "value": "bad"}).status_code != 200
    assert c.get("/api/incognito").json()["summary"]["pages"] == 3
    # one human check: a pause and on; two: stop and say so. The pages found before stay
    state["human"] = 1
    inc._all(["mentions"])
    m = inc.load()["results"]["mentions"]
    assert not m["late"] and all(x["results"] for x in m["items"] if x["query"] == '"Kim Õun"')  # the same search was done again
    state["human"] = 99
    inc._all(["mentions"])
    m = inc.load()["results"]["mentions"]
    assert "human check" in m["late"] and "https://a.ee/yes" in str(m["items"])
    # the next check starts with what was left
    asked, state["human"] = [], 0
    with files._lock:
        d = inc.load()
        d["results"]["mentions"]["left"] = [['"kimgit"', "wt-wt"]]
        inc._save(d)
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=180: asked.append(path == "/mentions" and body.get("query")) or call(path, body))
    inc._all(["mentions"])
    assert [q for q in asked if q][:2] == ['"kimgit"', '"Kim Õun"'] and inc.load()["results"]["mentions"]["left"] == []
    # a page added by hand; it stays after the next check, and what named you is not lost when the site is closed
    assert c.post("/api/incognito/page/add", json={"url": "javascript:alert(1)"}).status_code == 400
    assert c.post("/api/incognito/page/add", json={"url": "a.ee/mine"}).json()["url"] == "https://a.ee/mine"
    state.update(human=0, down=True)
    with files._lock:
        d = inc.load()
        for x in inc._rows(d["results"]["mentions"]):
            x.pop("read", None)
        inc._save(d)
    inc._all(["mentions"])
    d = inc.load()
    rows = {x["url"]: x for x in inc._rows(d["results"]["mentions"])}
    assert "https://a.ee/mine" in rows and rows["https://a.ee/yes"]["on"] == "yes" and d["marks"]["https://a.ee/mine"] == "me"


def test_page_settings(c, clean, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inc, "installed", lambda: None)
    p = {"region": "ee-et", "names": [' Kim "K" Õun ', "", "Kim K Õun"], "words": ["Rannamaja"], "sites": ["https://www.delfi.ee/x", "err.ee", ""], "podcasts": False, "service": "serper", "profile": False}
    assert c.post("/api/incognito/settings", json={"auto": False, "pages": p, "search_key": "abc123"}).status_code == 200
    r = c.get("/api/incognito")
    s = r.json()["settings"]
    assert s["pages"] == {**p, "names": ["Kim K Õun"], "sites": ["delfi.ee", "err.ee"]} and s["search_key"] is True and "abc123" not in r.text
    assert c.post("/api/incognito/settings", json={"auto": False, "pages": {**p, "sites": ["not a site"]}}).status_code == 400
    assert c.post("/api/incognito/settings", json={"auto": False, "pages": {**p, "region": "xx"}}).status_code == 422
    c.post("/api/incognito/settings", json={"auto": True})
    assert inc.load()["settings"]["pages"]["words"] == ["Rannamaja"] and inc.load()["settings"]["search_key"] == "abc123"  # kept


def test_check_helper_pages(monkeypatch):
    from app import search
    from app.netguard import FetchError
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check.time, "sleep", lambda s: None)
    t, asked = TestClient(check.app, headers={"x-check-key": KEY}), []

    def duck(q, n, recent, key, region):
        asked.append(region)
        if q == "stop":
            raise FetchError("answered 202", 202)
        return [("https://a.ee/1", "A", "x"), ("https://a.ee/1", "A", "x"), ("javascript:x", "B", "")]
    monkeypatch.setattr(search, "_duck", duck)
    assert [x["url"] for x in t.post("/mentions", json={"query": "kim", "region": "ee-et"}).json()["results"]] == ["https://a.ee/1"] and asked == ["ee-et"]
    r = t.post("/mentions", json={"query": "stop"})
    assert r.status_code == 503 and "human check" in r.json()["detail"]
    monkeypatch.setitem(search.CALLS, "serper", lambda q, n, recent, key: [("https://g.ee/" + key, "G", "")])
    assert t.post("/mentions", json={"query": "kim", "service": "serper", "key": "k1"}).json()["results"][0]["url"] == "https://g.ee/k1"

    def fetch(url, **k):
        if "gone" in url:
            raise FetchError("a.ee answered 404", 404)
        return (ARTICLE % ("Kohal oli Kim Õun.", LONG)).encode(), url
    monkeypatch.setattr(check, "fetch", fetch)
    assert t.post("/page", json={"url": "https://a.ee/1", "names": ["Kim Õun"]}).json()["on"] == "yes"
    assert t.post("/page", json={"url": "https://a.ee/gone", "names": ["Kim Õun"]}).json()["gone"] is True
    assert t.post("/page", json={"url": "file:///etc/passwd", "names": ["Kim Õun"]}).status_code == 422
    monkeypatch.setattr(check, "_json", lambda url, *a, **k: (200, {"results": [
        {"trackName": "Kim Õun räägib", "collectionName": "Show", "trackViewUrl": "https://pod/1"}, {"trackName": "Kim Tamm", "trackViewUrl": "https://pod/2"}]}))
    assert [x["url"] for x in t.post("/podcasts", json={"name": "Kim Õun", "country": "EE"}).json()["results"]] == ["https://pod/1"]


def test_live_view(c, clean, monkeypatch):  # noqa: F811
    me(c)
    vault.create("vault pass 1")
    vault.save([{"where": "mail", "password": "Secret-Hunter-77"}, {"where": "bank", "password": "something else 9"}])
    seen = []
    real = fake([])

    def call(path, body, seconds=180):
        if path == "/mentions":
            seen.append(inc.progress())  # in the middle of the check: what came before is there already
        return real(path, body, seconds)
    monkeypatch.setattr(inc, "call", call)
    now = SimpleNamespace(Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(inc, "threading", now)  # run it at once
    c.post("/api/incognito/run", json={"parts": []})
    mid = seen[0]
    assert mid["running"] and [p["state"] for p in mid["parts"]] == ["done"] * 6 + ["now", "waiting"]
    assert {e["part"] for e in mid["events"] if e["kind"] == "found"} == {"passwords", "breaches", "usernames", "google"}
    g = c.get("/api/incognito/progress").json()
    found = [e for e in g["events"] if e["kind"] == "found"]
    pw = [e for e in found if e["part"] == "passwords"]
    assert [(e["title"], e["bad"]) for e in pw] == [("mail", True)] and "Secret" not in str(g) and "42 times" in pw[0]["text"]
    assert [e["title"] for e in found if e["part"] == "mentions"] == ["A page"] and all(p["state"] == "done" for p in g["parts"])
    s = c.get("/api/incognito").json()["summary"]
    assert g["live"] == {k: s[k] for k in ("passwords", "breaches", "stealers", "accounts", "google", "pages")} | {"copies": 0}  # counts along to the same numbers
    # only what is later than what the page has
    assert c.get(f"/api/incognito/progress?after={g['last'] - 1}").json()["events"] == g["events"][-1:]
    # the second time: the known page is counted, not shown again; one number shared by two checks starts from the other's
    c.post("/api/incognito/run", json={"parts": ["mentions", "accounts"]})
    g = c.get("/api/incognito/progress").json()
    assert not [e for e in g["events"] if e["kind"] == "found"] and "known from an earlier check" in str(g["events"])
    assert g["live"] == {"pages": s["pages"], "accounts": s["accounts"]}
    # a check that cannot run says so and is skipped
    vault.lock()
    c.post("/api/incognito/run", json={"parts": ["passwords"]})
    g = c.get("/api/incognito/progress").json()
    assert g["parts"][0]["state"] == "skipped" and g["events"][-1]["kind"] == "skipped" and not g["running"]


def test_full_name(c, clean, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inc, "installed", lambda: None)
    monkeypatch.setattr(contacts, "contacts", lambda: cards)
    cards, s = [], dict(inc.PAGES)
    me(c, name="Kim")
    asked = []

    def call(path, body, seconds=180):
        asked.append(body)
        if path == "/podcasts":
            return {"results": [{"url": "https://pod/kim", "title": "Kim Kask · Show", "text": "talk"}]}
        if path == "/page":
            return {"on": "yes" if body["names"] else "no", "title": "P", "quote": "", "where": "text", "also": [], "date": "", "gone": False, "why": ""}
        return {"results": []}
    monkeypatch.setattr(inc, "call", call)
    # only a first name: never searched as a name, the rest is
    t = inc.targets()
    assert t["name_from"] == "" and inc.names(t, s) == []
    q = [x for x, _ in inc.searches(t, s)]
    assert '"Kim"' not in q and not any("site:" in x for x in q) and '"kim@x.ee"' in q
    inc._all(["mentions"])
    assert not any("name" in b for b in asked) and "full name is not saved" in str(inc.progress()["events"])
    assert inc.names(t, {**s, "names": ["Kim Õun", "Kimmu"]}) == ["Kim Õun"]
    # what an older check found for "Kim" alone does not stay
    with files._lock:
        d = inc.load()
        d["results"]["mentions"] = {"time": 1, "items": [{"query": "Podcasts", "results": [
            {"url": "https://pod/kim", "title": "Kim Kask · Show", "text": "talk", "on": "yes", "where": "podcast"},
            {"url": "https://pod/me", "title": "Kim Õun · Show", "text": "talk", "on": "yes", "where": "podcast"}]}]}
        inc._save(d)
    # the full name from your own card in Contacts, not from another Kim's
    card = {"first": "Kim", "last": "Kask", "personal_emails": ["other@x.ee"], "business_emails": [], "phones": []}
    cards[:] = [card]
    assert inc.targets()["name_from"] == ""
    cards.append({**card, "last": "Õun", "personal_emails": [], "phones": ["5123 4567"]})
    t = inc.targets()
    assert (t["name"], t["name_from"]) == ("Kim Õun", "contacts")
    monkeypatch.setattr(inc, "call", lambda path, body, seconds=180: {"results": []} if path == "/podcasts" else call(path, body))
    inc._all(["mentions"])
    urls = [x["url"] for x in inc._rows(inc.load()["results"]["mentions"])]
    assert "https://pod/me" in urls and "https://pod/kim" not in urls
    # and from Settings, written on the Incognito page; the rest of Settings stays
    assert c.post("/api/me", json={"name": "Kim Tamm"}).status_code == 200
    t = c.get("/api/incognito").json()["targets"]
    assert (t["name"], t["name_from"]) == ("Kim Tamm", "settings") and "kim@x.ee" in t["emails"]


def test_news_and_a_refusal(c, clean, monkeypatch):  # noqa: F811
    me(c, experience=[{"title": "Rannamaja", "org": "Kanal 2", "kind": "project"}, {"title": "Cook", "org": "Kohvik Kask", "kind": "job"}],
       education=[{"school": "Tartu Kool", "degree": ""}])
    t, s = inc.targets(), dict(inc.PAGES)
    assert t["about"] == ["Rannamaja", "Kohvik Kask", "Tartu Kool"]
    assert '"Kim Õun" "Tartu Kool"' in [q for q, _ in inc.searches(t, s)] and "Tartu Kool" not in str(inc.searches(t, {**s, "profile": False}))
    monkeypatch.setattr(inc.time, "sleep", lambda n: 1 / 0)  # refused at the first search: no waiting, on with the rest
    asked = []

    def call(path, body, seconds=180):
        asked.append((path, body.get("query")))
        if path == "/news":
            return {"results": [{"url": "https://news.ee/1", "title": "Seriaalist tuntud noored", "text": "Lugu"}]}
        if path == "/page":
            assert "Rannamaja" in body["also"]
            return {"on": "yes", "title": "Seriaalist tuntud noored", "quote": "… Kim Õun …", "where": "text", "also": ["Rannamaja"], "date": "", "gone": False, "why": ""}
        if path == "/podcasts":
            return {"results": []}
        raise files.Bad("DuckDuckGo asks for a human check now. Try again later.")
    monkeypatch.setattr(inc, "call", call)
    inc._run["errors"] = []  # start() does this
    inc._all(["mentions"])
    m = inc.load()["results"]["mentions"]
    assert not inc.progress()["errors"] and "own browser" in m["late"] and len(m["left"]) > 5
    assert [x[0] for x in asked].count("/mentions") == 1 and ("/news", '"Kim Õun" site:postimees.ee') in asked
    assert c.get("/api/incognito").json()["summary"]["pages"] == 1


def test_results_from_your_own_browser(c, clean, monkeypatch):  # noqa: F811
    me(c)
    now = SimpleNamespace(Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(inc, "threading", now)
    monkeypatch.setattr(inc, "installed", lambda: None)
    asked = []

    def call(path, body, seconds=180):
        asked.append(path)
        assert path == "/page"  # no searching: you did that
        on = "yes" if "good" in body["url"] else "unknown" if "closed" in body["url"] else "no"
        return {"on": on, "title": "T", "quote": "Kim Õun", "where": "text", "also": [], "date": "", "gone": False, "why": ""}
    monkeypatch.setattr(inc, "call", call)
    with files._lock:
        d = inc.load()
        d["results"]["mentions"] = {"time": 1, "late": "wait", "left": [["q", "wt-wt"]], "who": ["Kim Õun"], "items": [{"query": "News", "results": [
            {"url": "https://old.ee/1", "title": "Old", "text": "", "on": "no"}]}]}
        inc._save(d)
    rows = [{"url": "https://good.ee/1", "title": "A", "text": ""}, {"url": "https://bad.ee/1"}, {"url": "javascript:alert(1)"}, {"url": "https://good.ee/1#x"},
            {"url": "https://closed.ee/in/kim", "title": "Kim Õun - Profile", "text": "Tartu"}]
    r = c.post("/api/incognito/pages", json={"label": "google.com", "rows": rows}).json()
    assert r["count"] == 3 and asked == ["/page"] * 3
    m = inc.load()["results"]["mentions"]
    got = {x["url"]: x["on"] for x in inc._rows(m)}
    assert got == {"https://old.ee/1": "no", "https://good.ee/1": "yes", "https://bad.ee/1": "no", "https://closed.ee/in/kim": "yes"}
    assert [x["query"] for x in m["items"]] == ["News", "google.com"] and m["late"] == "wait" and m["left"]  # the rest stays as it was
    assert c.get("/api/incognito").json()["summary"]["pages"] == 2 == inc.progress()["live"]["pages"]
    assert c.post("/api/incognito/pages", json={"label": "x", "rows": [{"url": "not an address"}]}).status_code == 400
    # while a check runs, results wait and are taken right after it
    inc._run["running"] = True
    c.post("/api/incognito/pages", json={"label": "bing.com", "rows": [{"url": "https://good.ee/2"}]})
    assert len(asked) == 3 and inc._given
    inc._all([])
    assert len(asked) == 4 and not inc._given and not inc.progress()["running"]


def test_news_helper(monkeypatch):
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(check.time, "sleep", lambda s: None)
    feed = ("<rss><item><title>S&#245;num &amp; lugu</title><link>http://www.bing.com/news/apiclick.aspx?ref=F&amp;url=https%3a%2f%2fwww.err.ee%2f1%2fx&amp;c=8</link>"
            "<description>Kirjeldus</description></item><item><title>Bad</title><link>javascript:x</link></item></rss>")
    monkeypatch.setattr(check, "_get", lambda url, *a, **k: (200, feed.encode()))
    t = TestClient(check.app, headers={"x-check-key": KEY})
    assert t.post("/news", json={"query": "kim"}).json()["results"] == [{"url": "https://www.err.ee/1/x", "title": "Sõnum & lugu", "text": "Kirjeldus"}]
    monkeypatch.setattr(check, "_get", lambda url, *a, **k: (0, b""))
    assert t.post("/news", json={"query": "kim"}).status_code == 502


ANNA = {"name": "Anna Maria Kask", "emails": ["Anna@K.ee"], "phones": ["+372 5000 0000"], "usernames": ["@annak"], "about": ["Rannamaja"],
        "social": {}, "address": "Pine 1", "agreed": True}


def test_family_details(c, clean):  # noqa: F811
    me(c)
    add = lambda **k: c.post("/api/incognito/family", json={**ANNA, **k})  # noqa: E731
    assert "agree" in add(agreed=False).json()["detail"]
    for bad in ({"name": "Anna"}, {"emails": ["nope"]}, {"phones": ["call me"]}, {"id": "0123456789ab"}):
        assert add(**bad).status_code == 400
    a = add().json()
    d = c.get("/api/incognito", params={"person": a["id"]}).json()
    assert d["person"] == a["id"] and [m["name"] for m in d["family"]] == ["Anna Maria Kask"] and "passwords" not in d["parts"]
    t = d["targets"]
    assert (t["name"], t["emails"], t["usernames"], t["about"]) == ("Anna Maria Kask", ["anna@k.ee"], ["annak"], ["Rannamaja"])
    assert d["browser"][0] == '"Anna Maria Kask"' and not any("Õun" in q for q in d["browser"])
    text = c.post("/api/incognito/letter", params={"person": a["id"]}, json={"show": ["Anna Maria Kask", "Pine 1"]}).json()["body"]
    assert "Anna Maria Kask" in text and "Pine 1" in text and "Õun" not in text and "kim@x.ee" not in text.lower()
    # yours is unchanged
    d = c.get("/api/incognito").json()
    assert d["person"] == "" and d["targets"]["name"] == "Kim Õun" and "passwords" in d["parts"]
    # their own page settings; keys and programs are shared
    pages_ = {"region": "fi-fi", "names": ["Anna Tamm"], "words": [], "sites": ["yle.fi"], "podcasts": False}
    assert c.post("/api/incognito/settings", params={"person": a["id"]}, json={"auto": True, "hibp_key": "abc", "pages": pages_}).status_code == 200
    mine, hers = c.get("/api/incognito").json()["settings"], c.get("/api/incognito", params={"person": a["id"]}).json()["settings"]
    assert mine["auto"] and hers["auto"] and mine["hibp"] and hers["hibp"]
    assert hers["pages"]["sites"] == ["yle.fi"] and mine["pages"]["sites"] != ["yle.fi"] and mine["pages"]["names"] == []
    with inc.person(a["id"]):
        raw = inc._file().read_text(encoding="utf-8")
    assert "abc" not in raw  # the key is in one place only
    # brokers are each one's own
    c.post("/api/incognito/broker", params={"person": a["id"]}, json={"id": "acxiom", "status": "asked", "note": "hers"})
    assert "acxiom" not in inc.load()["brokers"]
    assert add(id=a["id"], name="Anna Kask", agreed=False).json()["name"] == "Anna Kask" and len(inc.family()) == 1
    # removing deletes what was found too
    with inc.person(a["id"]):
        f = inc._file()
    assert f.is_file() and c.post("/api/incognito/family/remove", json={"id": a["id"]}).status_code == 200
    assert not f.exists() and inc.family() == [] and inc.load()["settings"]["hibp_key"] == "abc"
    assert c.get("/api/incognito", params={"person": a["id"]}).status_code == 400
    assert c.get("/api/incognito", params={"person": "../../x"}).status_code == 400


def test_family_checks(c, clean, monkeypatch):  # noqa: F811
    me(c)
    a = c.post("/api/incognito/family", json=ANNA).json()["id"]
    now = SimpleNamespace(Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(inc, "threading", now)
    monkeypatch.setattr(inc, "installed", lambda: None)
    asked = []

    def call(path, body, seconds=180):
        asked.append((inc._run["person"], path, str(body)))
        if path == "/email-breaches":
            return {"source": "X", "breaches": [{"name": "Shop" + body["email"][:3], "domain": "s", "date": "2020-01-01", "data": []}]}
        return {"on": "yes", "title": "T", "quote": "", "where": "text", "also": [], "date": "", "gone": False, "why": ""}
    monkeypatch.setattr(inc, "call", call)
    # both, one after another, each with their own details and results
    g = c.post("/api/incognito/run", json={"parts": ["breaches"], "people": ["", a]}).json()
    assert not g["running"] and g["person"] == a and g["name"] == "Anna Maria Kask" and g["waiting"] == 0
    assert {(p, "anna" in b) for p, _, b in asked} == {("", False), (a, True)}
    mine = str(inc.load()["results"]["breaches"])
    with inc.person(a):
        hers = str(inc.load()["results"]["breaches"])
    assert "Shopann" in hers and "Shopann" not in mine and "Shopkim" in mine
    # only the person the page shows
    asked.clear()
    c.post("/api/incognito/run", params={"person": a}, json={"parts": ["breaches", "passwords"]})
    assert {p for p, _, _ in asked} == {a}
    with inc.person(a):
        assert "passwords" not in inc.load()["results"]
    # results from your own browser go to the right person, also when they had to wait
    asked.clear()
    inc._run["running"] = True
    c.post("/api/incognito/pages", params={"person": a}, json={"label": "g", "rows": [{"url": "https://anna.ee/1"}]})
    c.post("/api/incognito/pages", json={"label": "g", "rows": [{"url": "https://kim.ee/1"}]})
    assert c.post("/api/incognito/run", json={"people": [a]}).status_code == 400
    inc._all([])
    assert [(p, "anna.ee" in b) for p, _, b in asked] == [(a, True), ("", False)] and not inc._given
    assert "anna.ee" not in str(inc.load()["results"])
    assert c.post("/api/incognito/run", json={"people": ["ffffffffffff"]}).status_code == 400
    # her findings can be put in topics, with her name on them
    from private import refs
    found = next(v for k, v in vars(refs).items() if isinstance(v, type) and "findings" in vars(v))().findings
    assert "Anna Maria Kask" in found["incognito:page/https://anna.ee/1"][0] and "Anna" not in found["incognito:page/https://kim.ee/1"][0]
    # the weekly check takes everyone whose last one is old, and only them
    asked.clear()
    inc.weekly()
    assert asked == []  # off
    with files._lock:
        d = inc.load()
        d["settings"]["auto"] = True
        inc._save(d)
        with inc.person(a):
            d = inc.load()
            for r in d["results"].values():
                r["time"] = 1
            inc._save(d)
    monkeypatch.setattr(inc, "start_all", lambda people, parts: asked.append(people))
    inc.weekly()
    assert asked == [[a]]
    # a family member with a running check cannot be removed
    inc._run.update(running=True, person=a)
    assert c.post("/api/incognito/family/remove", json={"id": a}).status_code == 400
    inc._run.update(running=False, person="")


def test_family_stops_when_the_helper_is_off(c, clean, monkeypatch):  # noqa: F811
    me(c)
    a = c.post("/api/incognito/family", json=ANNA).json()["id"]
    monkeypatch.setattr(inc, "threading", SimpleNamespace(Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))))

    def off(*x, **k):
        raise inc.Off("off")
    monkeypatch.setattr(inc, "call", off)
    g = c.post("/api/incognito/run", json={"parts": ["breaches"], "people": ["", a]}).json()
    assert g["person"] == "" and g["errors"] == ["off"] and not inc._queue
