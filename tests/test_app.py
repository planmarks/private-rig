import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, jobs, library, llm, main, netguard, news, research, router, text, web, wiki

PAGE = "Bees make honey from nectar. " + "They live in hives and work together all summer long. " * 12


class J(jobs.Job):
    def __init__(self):
        super().__init__("test", None)


@pytest.fixture(scope="module")
def client():
    auth.set_password("correct horse battery")
    return TestClient(main.app)


@pytest.fixture(scope="module")
def zim():
    from libzim.writer import Creator, Hint, Item, StringProvider

    class It(Item):
        def __init__(self, p, t, c):
            super().__init__()
            self.p, self.t, self.c = p, t, c
        def get_path(self): return self.p
        def get_title(self): return self.t
        def get_mimetype(self): return "text/html"
        def get_contentprovider(self): return StringProvider(self.c)
        def get_hints(self): return {Hint.FRONT_ARTICLE: True}

    with Creator(config.LIBRARY / "test.zim").config_indexing(True, "eng") as c:
        c.set_mainpath("Honey")
        c.add_item(It("Honey", "Honey", f"<html><body><article><h1>Honey</h1><p>{PAGE}</p></article></body></html>"))
        c.add_item(It("Car", "Car", "<html><body><p>" + "A car is a vehicle with wheels and an engine. " * 9 + "</p></body></html>"))


def wait(c, i):
    for _ in range(100):
        j = c.get(f"/api/job/{i}").json()
        if j["status"] in ("done", "failed", "stopped"):
            return j
        time.sleep(0.05)
    raise AssertionError("job too slow")


def test_login_needed_and_limited(client):
    for p in ("/api/options", "/api/job/x", "/api/article?book=a&path=b"):
        assert client.get(p).status_code == 401
    assert client.post("/api/ask", json={"text": "hi"}).status_code == 401
    assert client.get("/").status_code == 200
    for _ in range(5):
        assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/login", json={"password": "correct horse battery"}).status_code == 429
    auth._fails.clear()
    r = client.post("/api/login", json={"password": "correct horse battery"})
    assert r.status_code == 200 and "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower()


def test_other_sites_blocked(client):
    r = client.post("/api/ask", json={"text": "hi"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert client.post("/api/ask", content="text=hi", headers={"Content-Type": "text/plain"}).status_code == 415


def test_chat_and_unsafe_text_removed(client):
    j = wait(client, client.post("/api/ask", json={"text": "hello"}).json()["job"])
    assert j["status"] == "done" and j["result"]["tool"] == "chat"
    assert "javascript" not in j["result"]["text"] and "<script" not in j["result"]["text"]


def test_auto_never_starts_research(client):
    j = wait(client, client.post("/api/ask", json={"text": "research bees"}).json()["job"])
    assert j["result"]["tool"] == "chat" and "Research" in j["result"]["text"]


def test_models_page(client):
    o = client.get("/api/options").json()
    assert {m["name"] for m in o["models"]} >= {"qwen3.5:4b", "big:8b"} and "brave_key" not in o
    assert client.post("/api/options/model", json={"tool": "chat", "model": "nope"}).status_code == 400
    assert client.post("/api/models/remove", json={"name": "qwen3.5:4b"}).status_code == 409
    assert client.post("/api/models/pull", json={"name": "evil.example/a/b"}).status_code == 400
    assert client.post("/api/models/pull", json={"name": "../x"}).status_code == 400
    j = wait(client, client.post("/api/models/pull", json={"name": "hf.co/a/b-GGUF:Q4_K_S"}).json()["job"])
    assert j["status"] == "done"
    assert client.post("/api/options/model", json={"tool": "chat", "model": "big:8b"}).status_code == 200
    assert config.load()["models"]["chat"] == "big:8b"
    client.post("/api/options/model", json={"tool": "chat", "model": "qwen3.5:4b"})
    assert client.post("/api/models/remove", json={"name": "big:8b"}).status_code == 200


def test_missing_key_is_explained(client):
    assert client.post("/api/options/engine", json={"engine": "nope"}).status_code == 400
    assert client.post("/api/options/engine", json={"engine": "brave"}).status_code == 200
    j = wait(client, client.post("/api/ask", json={"text": "bees", "mode": "research"}).json()["job"])
    assert j["status"] == "failed" and "Brave" in j["error"]
    client.post("/api/options/engine", json={"engine": "duckduckgo"})


def test_interests_saved(client):
    r = client.post("/api/options/interests", json={"location": "Tartu", "max_items": 3, "show_bias": False,
                                                    "topics": [{"name": "õun", "keywords": ["a", " "], "extract": ["Price"]}],
                                                    "source_notes": {"www.A.example": "note"},
                                                    "feeds": ["https://a.example/rss", "file:///etc/passwd"]})
    assert r.json()["feeds"] == ["https://a.example/rss"] and r.json()["topics"][0]["keywords"] == ["a"]
    assert r.json()["source_notes"] == {"a.example": "note"} and r.json()["topics"][0]["search"] is False
    assert config.load_interests()["location"] == "Tartu"
    (config.WORKSPACE / "digests/interests.yaml").unlink()


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "::1",
                                "fe80::1", "fd00::1", "::ffff:127.0.0.1", "0.0.0.0", "224.0.0.1", "64:ff9b::a00:1"])
def test_private_addresses_blocked(ip):
    assert not netguard.public_ip(ip)


def test_bad_addresses_blocked():
    assert netguard.public_ip("1.1.1.1")
    for u in ("http://localhost/", "http://127.0.0.1/", "http://[::1]/", "file:///etc/passwd", "http://a:b@x.com/",
              "http://example.com:11434/", "http://2130706433/", "http://[bad"):
        with pytest.raises(netguard.FetchError):
            netguard.fetch(u)


def test_research_keeps_only_proven_facts(monkeypatch):
    monkeypatch.setattr(web, "search", lambda q, n=5: [{"url": f"https://s{i}.example/{q[-3:]}", "title": f"T{i}", "text": ""} for i in range(3)])
    monkeypatch.setattr(web, "read", lambda u: (PAGE, u))
    for level in ("quick", "deep"):
        r = research.run(J(), "Bees: ../../etc", level)
        assert "Invented claim" not in (open(r["saved"] + "/findings.md", encoding="utf-8").read())
        names = {"README.md", "findings.md", "sources.md", "open-questions.md"}
        assert {p.name for p in __import__("pathlib").Path(r["saved"]).iterdir()} == names
        assert str(config.WORKSPACE / "research") in r["saved"]
        assert "[99]" not in r["text"] and "How much does it cost?" in r["text"]
    assert r["saved"].endswith("-2")  # the second run did not overwrite the first


def test_web_answer(monkeypatch):
    monkeypatch.setattr(web, "search", lambda q: [{"url": "https://a.example/", "title": "Bees [x](y)", "text": "t"}])
    monkeypatch.setattr(web, "read", lambda u: (PAGE, u))
    r = web.answer(J(), "Who makes honey?")
    assert "[1]" in r["text"] and "[99]" not in r["text"] and "https://a.example/" in r["text"]


def test_wikipedia(zim):
    assert ("test.zim", "Honey", "Honey") in wiki.find("honey")
    r = wiki.answer(J(), "Who makes honey?")
    assert r["articles"][0]["title"] == "Honey" and "[1]" in r["text"]
    assert "nectar" in wiki.article("test.zim", "Honey")["text"]
    assert wiki.article("../x", "Honey") is None and wiki.article("test.zim", "no/such") is None


def test_news(monkeypatch):
    def feed(u):
        return [{"title": f"Estonia opens new bridge number {i}{i}{i}{i} {u[-5]}", "text": "Long text. " * 10,
                 "url": f"https://x.bbc.com/{u[-5]}{i}", "source": u[-9:], "age": 1.0} for i in range(20)]
    config.save_interests({**config.INTERESTS, "topics": [
        {"name": "Roads", "keywords": ["bridge"], "angle": "for drivers", "extract": ["Cost", "Opening date"], "search": True}]})
    monkeypatch.setattr(news, "read_feed", feed)
    monkeypatch.setattr(news, "search_topic", lambda t: [{"title": "Found by search: a bridge", "text": "", "url": "https://s.example/",
                                                          "source": "s", "age": None}])
    monkeypatch.setattr(news.weather, "forecast", lambda **k: "WEATHER")
    seen = []

    def page(u):
        seen.append(u)
        raise netguard.FetchError("no")
    monkeypatch.setattr(news.web, "read", page)
    real, prompts = news.ask, []

    def spy(tool, system, user, *a, **k):
        prompts.append(system)
        return real(tool, system, user, *a, **k)
    monkeypatch.setattr(news, "ask", spy)
    r = news.digest(J())
    assert "WEATHER" in r["text"] and "evil.example" not in r["text"] and "https://x.bbc.com/" in r["text"]
    assert "## Roads" in r["text"] and "**Cost:** It costs 5." in r["text"]
    assert "Opening date:" not in r["text"]  # 'not stated' answers are hidden
    assert "AI opinion" in r["text"] and "licence fee" in r["text"] and seen
    assert any("for drivers" in p for p in prompts)
    assert "short text in the news feed" in r["text"]
    (config.WORKSPACE / "digests/interests.yaml").unlink()


def test_old_topics_still_work():
    c = config.clean_interests({"topics": ["space", {"name": "x"}], "feeds": None})
    assert c["topics"][0]["name"] == "space" and c["topics"][0]["keywords"] == ["space"] and not c["topics"][0]["search"]
    assert config.load_interests()["topics"][0]["keywords"]


def test_source_note():
    n = {"bbc.com": "note"}
    assert news.source_note("https://www.bbc.com/a", n) == "note" and news.source_note("https://notbbc.com/", n) == ""


DUCK = b"""<div class="result results_links result--ad"><a class="result__a" href="https://ad.example/">Ad</a></div>
<div class="result results_links"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2Fx%3Fy%3D1&amp;rut=1">Water <b>filter</b></a></h2>
<a class="result__snippet">How to <b>filter</b> water</a></div>
<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad 2</a></div>
<div class="result"><a class="result__a" href="javascript:alert(1)">Bad</a></div>"""


def test_duckduckgo(monkeypatch):
    assert web.parse_duck(DUCK) == [{"url": "https://a.example/x?y=1", "title": "Water filter", "text": "How to filter water"}]
    monkeypatch.setattr(web, "_wait", lambda g: None)
    monkeypatch.setattr(web, "fetch", lambda u, **k: (b"<form id='anomaly-modal'>", u))
    with pytest.raises(netguard.FetchError, match="limiting"):
        web.search("x")


@pytest.mark.parametrize("q,yes", [
    ("What articles do you have access to?", True), ("which categories are downloaded", True), ("List your offline libraries", True),
    ("what wikipedia articles do you have about honey?", True), ("What is honey?", False),
    ("Which books did Tolstoy write?", False), ("What topics did Aristotle study?", False)])
def test_library_questions(q, yes):
    assert wiki.asks_about_library(q) is yes


def test_inventory(client, zim):
    for mode in ("auto", "wikipedia"):
        j = wait(client, client.post("/api/ask", json={"text": "What articles do you have access to?", "mode": mode}).json()["job"])
        assert j["result"]["tool"] == "wikipedia" and "2 pages" in j["result"]["text"]
    r = wiki.inventory(J(), "Which articles do you have about honey?")
    assert r["articles"][0]["title"] == "Honey"


def test_extra_libraries():
    page = """<a href="appropedia_en_all_maxi_2025-11.zim">x</a>  2025-11-01 10:00  495M
<a href="appropedia_en_all_maxi_2026-02.zim">x</a>  2026-02-01 10:00  555M
<a href="unknown_en_all_2026-02.zim">x</a>  2026-02-01 10:00  555M"""
    e = library.extras({"other": page})
    assert len(e) == 1 and e[0]["versions"][0]["file"] == "appropedia_en_all_maxi_2026-02.zim"
    assert e[0]["group"] == "Off-grid and survival" and "Appropedia" in library.describe("appropedia_en_all_maxi_2026-02.zim")


def test_stop():
    j = J()
    j.cancel()
    with pytest.raises(InterruptedError):
        llm.chat("chat", [{"role": "user", "content": "hi"}], cancelled=j.cancelled)


def test_text():
    assert text.cite("a [1, 7] b [2]", 2) == "a [1] b [2]"
    assert text.clean_url("javascript:alert(1)") == ""
    assert ")" not in text.clean_url("https://a.example/x)(y")
    assert len(text.chunks("x" * 9000, 3500, 9)) == 3
    assert "".join(text.chunks("x" * 9000, 3500, 9)).count("x") == 9000
    assert config.slug("../../etc/passwd") == "etc-passwd"


def test_router_bad_answer(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: None)
    assert router.route(J(), "hi") == ("chat", "")


ROWS = """<a href="wikipedia_en_history_nopic_2026-07.zim">x</a>   2026-07-01 10:00  701M
<a href="wikipedia_en_history_nopic_2026-10.zim">x</a>   2026-10-01 10:00  736M
<a href="wikipedia_en_history_maxi_2026-10.zim">x</a>   2026-10-01 10:00  1.9G
<a href="wikipedia_en_history_mini_2026-10.zim">x</a>   2026-10-01 10:00  12M
<a href="wikipedia_en_climate-change_nopic_2026-10.zim">x</a>   2026-10-01 10:00  86M
<a href="wikipedia_en_all_nopic_2026-06.zim">x</a>   2026-06-26 09:02  49G
<a href="wikipedia_en_knots_maxi_2026-10.zim">x</a>   2026-10-01 10:00  13M
"""


def test_catalog_reading():
    c = library.parse(ROWS)
    assert [x["label"] for x in c] == ["All articles", "Climate change", "History"]
    assert [v["file"] for v in c[2]["versions"]] == ["wikipedia_en_history_nopic_2026-10.zim",
                                                     "wikipedia_en_history_mini_2026-10.zim"]


def test_library_download(client, monkeypatch):
    import hashlib
    data, good = b"zim data", "wikipedia_en_history_nopic_2026-10.zim"
    digest = {"v": hashlib.sha256(data).hexdigest()}
    monkeypatch.setattr(library, "catalog", lambda: library.parse(ROWS))
    monkeypatch.setattr(library, "fetch", lambda u, **k: (digest["v"].encode() + b"  x", u))
    monkeypatch.setattr(library, "download", lambda u, p, pr, room: (p.write_bytes(data), pr(8, 8)))
    monkeypatch.setattr(library.shutil, "disk_usage", lambda p: type("D", (), {"free": 10**12})())
    old = config.LIBRARY / "wikipedia_en_history_nopic_2026-07.zim"
    old.write_bytes(b"old")
    other = config.LIBRARY / "wikipedia_en_history_mini_2026-07.zim"
    other.write_bytes(b"keep")

    def get(*f):
        return wait(client, client.post("/api/library/get", json={"files": list(f)}).json()["job"])
    assert get("../../etc/passwd")["status"] == "failed"
    digest["v"] = "0" * 64
    assert "damaged" in get(good)["error"] and not (config.LIBRARY / good).exists() and old.exists()
    digest["v"] = hashlib.sha256(data).hexdigest()
    assert get(good)["status"] == "done"
    assert (config.LIBRARY / good).read_bytes() == data and not old.exists() and other.exists()
    assert client.post("/api/library/remove", json={"name": "../STATE/auth.json"}).status_code == 409
    for n in (good, other.name):
        assert client.post("/api/library/remove", json={"name": n}).status_code == 200
    monkeypatch.setattr(library.shutil, "disk_usage", lambda p: type("D", (), {"free": 10**9})())
    assert "disk space" in get(good)["error"]


def test_download_needs_https(tmp_path):
    for u in ("http://example.com/x", "https://127.0.0.1/x"):
        with pytest.raises(netguard.FetchError):
            netguard.download(u, tmp_path / "x", lambda a, b: None)


def test_books_compared_fairly(monkeypatch):
    hits = [(f"a{i}", f"p{i}", f"Other thing {i}") for i in range(30)]
    hits += [("z", "honey", "Honey"), ("y", "honey", "Honey")]

    def art(b, p):
        return {"title": "Honey", "text": PAGE} if p == "honey" else {"title": "Other", "text": "nothing here " * 20}
    monkeypatch.setattr(wiki, "article", art)
    got = wiki._best(J(), hits, "who makes honey nectar")
    assert got[0]["title"] == "Honey" and [g["title"] for g in got].count("Honey") == 1
