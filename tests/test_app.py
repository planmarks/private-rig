import json
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, jobs, library, llm, main, netguard, news, places, research, router, search, text, web, wiki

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


def test_hugging_face_models_are_looked_up(client, monkeypatch):
    from app import main as m
    assert m.hf_repo("https://huggingface.co/unsloth/Qwen3-4B-GGUF/tree/main") == "unsloth/Qwen3-4B-GGUF"
    assert m.hf_repo("hf.co/unsloth/Qwen3-4B-GGUF:Q4_K_M") == m.hf_repo("unsloth/Qwen3-4B-GGUF") == "unsloth/Qwen3-4B-GGUF"
    for bad in ("", "qwen3.5:4b", "https://evil.example/a/b", "a/../b", "huggingface.co/a"):
        assert m.hf_repo(bad) == ""
    tree = [{"type": "file", "path": "Qwen3-4B-Q4_K_M.gguf", "size": 135, "lfs": {"size": 2_500_000_000}},
            {"type": "file", "path": "Qwen3-4B-Q8_0.gguf", "lfs": {"size": 4_300_000_000}},
            {"type": "file", "path": "BF16/Qwen3-4B-BF16-00001-of-00002.gguf", "lfs": {"size": 5_000_000_000}},
            {"type": "file", "path": "mmproj-F16.gguf", "lfs": {"size": 800_000_000}},
            {"type": "file", "path": "Qwen3-4B-UD-IQ2_XXS.gguf", "lfs": {"size": 1_200_000_000}},
            {"type": "file", "path": "README.md", "size": 900}, {"type": "directory", "path": "BF16"}, "junk"]
    assert [(f["quant"], f["size"]) for f in m.hf_files(tree)] == [("IQ2_XXS", 1_200_000_000), ("Q4_K_M", 2_500_000_000), ("Q8_0", 4_300_000_000)]
    asked = []

    def fetch(url, **k):
        asked.append(url)
        if "missing" in url:
            raise m.FetchError("huggingface.co answered 404", 404)
        if "gated" in url:
            raise m.FetchError("huggingface.co answered 401", 401)
        return (json.dumps(tree if "GGUF" in url else [{"type": "file", "path": "model.safetensors"}]).encode(), url)
    monkeypatch.setattr(m.netguard, "fetch", fetch)
    d = client.get("/api/models/hf", params={"repo": "https://huggingface.co/unsloth/Qwen3-4B-GGUF"}).json()
    assert asked == ["https://huggingface.co/api/models/unsloth/Qwen3-4B-GGUF/tree/main?recursive=true"]
    assert d["files"][1]["name"] == "hf.co/unsloth/Qwen3-4B-GGUF:Q4_K_M"
    assert "GGUF" in client.get("/api/models/hf", params={"repo": "Qwen/Qwen3-4B"}).json()["detail"]
    assert "No such model" in client.get("/api/models/hf", params={"repo": "a/missing"}).json()["detail"]
    assert "sign-in" in client.get("/api/models/hf", params={"repo": "a/gated"}).json()["detail"]
    assert client.get("/api/models/hf", params={"repo": "https://evil.example/x/y"}).status_code == 400
    assert len(asked) == 4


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


def test_missing_service_is_explained(client):
    post = lambda **k: client.post("/api/search/service", json=k)
    assert post(id="nope", enabled=True).status_code == 400
    assert post(id="duckduckgo", enabled=False).status_code == 200
    assert post(id="brave", enabled=True).status_code == 200  # on, but has no key
    j = wait(client, client.post("/api/ask", json={"text": "bees", "mode": "research"}).json()["job"])
    assert j["status"] == "failed" and "Options" in j["error"]
    post(id="duckduckgo", enabled=True)
    post(id="brave", enabled=False)


def test_keys_are_never_shown(client):
    assert client.post("/api/search/service", json={"id": "tavily", "enabled": True, "limit": 5, "key": "tvly-SECRET1"}).status_code == 200
    r = client.get("/api/options")
    assert "SECRET1" not in r.text and next(x for x in r.json()["search"] if x["id"] == "tavily")["has_key"]
    client.post("/api/search/service", json={"id": "tavily", "enabled": True, "limit": 5})
    assert config.load()["search"]["keys"]["tavily"] == "tvly-SECRET1"  # no key given: the old one stays
    assert client.post("/api/search/service", json={"id": "tavily", "enabled": True, "key": "a b\r\nX: y"}).status_code == 400
    assert client.post("/api/search/setup", json={"mode": "switch", "order": ["brave"]}).status_code == 400
    order = list(reversed(config.SERVICES))
    assert client.post("/api/search/setup", json={"mode": "together", "order": order}).status_code == 200
    assert config.load()["search"]["order"] == order
    client.post("/api/search/setup", json={"mode": "switch", "order": list(config.SERVICES)})
    client.post("/api/search/service", json={"id": "tavily", "enabled": False, "key": ""})
    assert not config.load()["search"]["keys"]["tavily"]


def test_old_settings_still_work():
    f = config.STATE / "settings.json"
    old = f.read_text()
    f.write_text('{"brave_key": "k1", "engine": "brave", "models": {}}')
    s = config.load()["search"]
    assert s["keys"]["brave"] == "k1" and s["enabled"]["brave"] and s["order"][0] == "brave" and len(s["order"]) == 6
    f.write_text(old)


@pytest.fixture
def services(monkeypatch):
    """Two fake services. Each test sets what they answer."""
    ans = {}

    def make(i):
        def fn(q, n, recent, key):
            if isinstance(ans[i], Exception):
                raise ans[i]
            return ans[i]
        return fn
    monkeypatch.setattr(search, "CALLS", {i: make(i) for i in config.SERVICES})
    monkeypatch.setattr(search.time, "sleep", lambda s: None)
    search._pause.clear()
    (config.STATE / "usage.json").unlink(missing_ok=True)
    before = config.load()["search"]
    config.update(lambda s: s["search"].update(
        mode="switch", order=["brave", "duckduckgo", "tavily", "exa", "langsearch", "serper"],
        keys={"brave": "k"}, enabled={i: i in ("brave", "duckduckgo") for i in config.SERVICES},
        limits={i: 0 for i in config.SERVICES}))
    yield ans
    config.update(lambda s: s.update(search=before))
    search._pause.clear()


A, B = ("https://a.example/", "A", "a"), ("https://b.example/", "B", "b")


def test_switches_when_a_limit_is_hit(services):
    services.update(brave=netguard.FetchError("x", 429), duckduckgo=[A])
    r = search.search("x")
    assert r[0]["by"] == ["DuckDuckGo"] and search.paused("brave")
    services["brave"] = AssertionError("a paused service must not be used")
    assert search.search("x")[0]["by"] == ["DuckDuckGo"]
    services["duckduckgo"] = netguard.FetchError("x", 429)
    with pytest.raises(netguard.FetchError, match="Brave.*DuckDuckGo"):
        search.search("x")


def test_bad_key_and_broken_answer(services):
    services.update(brave=netguard.FetchError("x", 401), duckduckgo=[A])
    assert search.search("x") and "key" in search.paused("brave")
    search._pause.clear()
    services["brave"] = ValueError("not json")
    assert search.search("x")[0]["url"] == "https://a.example/"


def test_own_monthly_limit(services):
    config.update(lambda s: s["search"]["limits"].update(brave=2))
    services.update(brave=[A], duckduckgo=[B])
    assert [search.search("x")[0]["title"] for _ in range(3)] == ["A", "A", "B"]
    assert search.usage() == {"brave": 2, "duckduckgo": 1}


def test_empty_answer_tries_the_next(services):
    services.update(brave=[], duckduckgo=[B])
    assert search.search("x")[0]["title"] == "B"
    services["duckduckgo"] = []
    assert search.search("x") == []


def test_together(services):
    config.update(lambda s: s["search"].update(mode="together"))
    services.update(brave=[A, ("https://www.b.example", "B", "")], duckduckgo=[B, ("javascript:x", "bad", "")])
    r = search.search("x")
    assert r[0]["url"].rstrip("/").endswith("b.example") and len(r) == 2 and r[0]["by"] == ["Brave", "DuckDuckGo"]
    services["brave"] = netguard.FetchError("x", 500)
    assert search.search("x")[0]["title"] == "B"


def test_service_requests(monkeypatch):
    sent = []
    answers = {
        "api.search.brave.com": {"web": {"results": [{"url": "https://a.example/", "title": "t", "description": "d"}]}},
        "api.tavily.com": {"results": [{"url": "https://a.example/", "title": "t", "content": "d"}]},
        "api.exa.ai": {"results": [{"url": "https://a.example/", "title": "t", "text": None}]},
        "api.langsearch.com": {"data": {"webPages": {"value": [{"url": "https://a.example/", "name": "t", "snippet": "d"}]}}},
        "google.serper.dev": {"organic": [{"link": "https://a.example/", "title": "t", "snippet": "d"}]}}

    def fake(url, headers=None, body=None, **k):
        sent.append((url, headers, body))
        return __import__("json").dumps(answers[url.split("/")[2]]).encode(), url
    monkeypatch.setattr(search, "fetch", fake)
    for i in ("brave", "tavily", "exa", "langsearch", "serper"):
        assert search.CALLS[i]("q", 3, True, "KEY1")[0][:2] == ("https://a.example/", "t")
    assert all("KEY1" not in u and "KEY1" in str(h) for u, h, _ in sent)  # keys go in headers, never in addresses


def test_interests_saved(client):
    r = client.post("/api/options/interests", json={"places": [{"name": "Tartu", "kind": "city"}, {"name": "Latvia", "kind": "country", "code": "LV"}], "focus": "only", "max_items": 3, "show_bias": False,
                                                    "topics": [{"name": "õun", "keywords": ["a", " "], "extract": ["Price"]}],
                                                    "source_notes": {"www.A.example": "note"},
                                                    "feeds": ["https://a.example/rss", "file:///etc/passwd"]})
    assert r.json()["feeds"] == ["https://a.example/rss"] and r.json()["topics"][0]["keywords"] == ["a"]
    assert r.json()["source_notes"] == {"a.example": "note"} and r.json()["topics"][0]["search"] is False
    c = config.load_interests()
    assert [p["name"] for p in c["places"]] == ["Tartu", "Latvia"] and c["focus"] == "only"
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
    monkeypatch.setattr(news.web, "read_page", lambda u: (*page(u), ""))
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
    f = config.WORKSPACE / "digests/interests.yaml"
    f.write_text("location: Narva\ntopics: [space]\n")
    c = config.load_interests()
    f.unlink()
    assert c["places"][0]["name"] == "Narva" and c["places"][0]["weather"] and c["places"][0]["news"]


def item(title, url="https://w.example/", src=None):
    return {"title": title, "text": "Some text here. " * 6, "url": url, "source": src or title, "age": 1.0}


@pytest.mark.parametrize("focus,expected", [("add", ["Latvia", "Russia", "Solar"]), ("only", ["Solar"])])
def test_news_places(monkeypatch, focus, expected):
    config.save_interests({**config.INTERESTS, "focus": focus, "max_items": 8, "show_bias": False,
                           "topics": [{"name": "Solar", "keywords": ["solar"]}],
                           "places": [{"name": "Latvia", "kind": "country", "code": "LV", "words": ["Latvian", "Riga"]},
                                      {"name": "Russia", "kind": "country", "code": "RU", "words": ["Russian"]},
                                      {"name": "Tallinn", "kind": "city", "news": False, "weather": True}]})
    monkeypatch.setattr(news, "collect", lambda *a: ([
        item("Solar parks grow in Brazil this winter"), item("Riga builds giant solar farm near airport"),
        item("Latvian parliament votes about budget"), item("Russian ministry announces railway project"),
        item("Cat wins prize at village show")], []))
    monkeypatch.setattr(news.weather, "forecast", lambda **k: "WEATHER")
    monkeypatch.setattr(news.web, "read_page", lambda u: (PAGE, u, ""))

    def ask(tool, system, user, schema=None, *a, **k):
        if "ratings" not in schema["properties"]:
            return {"summary": "S", "points": []}
        out = []
        for line in user.split("\n"):
            n, title = line.split(". ", 1)
            topic = 1 if "olar" in title else 2 if "Latvian" in title else 3 if "Russian" in title else 0
            out.append({"id": int(n), "topic": topic if focus == "add" else min(topic, 1), "score": 0 if "Cat" in title else 8,
                        "there": False})
        return {"ratings": out}
    monkeypatch.setattr(news, "ask", ask)
    r = news.digest(J())["text"]
    assert sorted(x[3:] for x in r.split("\n") if x.startswith("## ")) == expected
    assert "Cat wins" not in r and "Riga builds" in r and ("Brazil" in r) == (focus == "add")
    (config.WORKSPACE / "digests/interests.yaml").unlink()


def test_every_topic_gets_a_turn():
    groups = [{"items": [item(f"t{i}", src=f"s{i}")], "topic": 0, "score": 9, "words": set()} for i in range(10)]
    groups.append({"items": [item("rare", src="z")], "topic": 1, "score": 5, "words": set()})
    topics = [config.clean_topic({"name": "zzz", "keywords": ["zzz"]}), config.clean_topic({"name": "rare", "keywords": ["rare"]})]
    import unittest.mock as m
    with m.patch.object(news, "ask", lambda *a, **k: {"ratings": [
            {"id": i, "topic": 2 if i == 0 else 1, "score": 5 if i == 0 else 9} for i in range(11)]}):
        best = news._choose(J(), groups, topics, 4)
    assert len(best) == 4 and any(g["topic"] == 1 for g in best)


def test_place_search(monkeypatch):
    data = {"results": [{"name": "Latvia", "country": "Latvia", "country_code": "LV", "feature_code": "PCLI", "latitude": 57, "longitude": 25},
                        {"name": "X Airport", "feature_code": "AIRP", "latitude": 1, "longitude": 1},
                        {"name": "Riga", "country": "Latvia", "country_code": "LV", "feature_code": "PPLC", "admin1": "Riga", "latitude": 57, "longitude": 24}]}
    monkeypatch.setattr(places, "fetch", lambda u: (__import__("json").dumps(data).encode(), u))
    r = places.find("Latvia")
    assert [x["kind"] for x in r] == ["country", "city"] and "Latvian" in r[0]["words"] and r[0]["feeds"] and not r[0]["weather"]


def test_several_weather_places(monkeypatch):
    config.save_interests({**config.INTERESTS, "places": [{"name": n, "lat": 1.0, "lon": 2.0, "weather": True} for n in ("Aa", "Bb")]})
    W = __import__("app.weather", fromlist=["x"])

    def one(p, *days):
        if p["name"] == "Bb":
            raise netguard.FetchError("down")
        return "FORECAST " + p["name"]
    monkeypatch.setattr(W, "_one", one)
    r = W.forecast()
    assert "FORECAST Aa" in r and "Bb is not available" in r
    (config.WORKSPACE / "digests/interests.yaml").unlink()


FULL = b"""<library><book id="1" size="100" articleCount="5" title="Solar Guide" description="Sun power" language="eng" date="2026-01-01"
 tags="preppers;_ftindex:yes;_videos:no" url="https://lb.download.kiwix.org/zim/zimit/solar.guide_en_all_2026-01.zim.meta4" flavour="maxi"/>
<book size="9" title="Talks" language="eng,fra" tags="_ftindex:no;_videos:yes" url="https://x/zim/ted/talks_2026-01.zim.meta4"/>
<book size="9" title="French" language="fra" tags="" url="https://x/zim/other/fr_2026-01.zim.meta4"/>
<book size="9" title="Evil" language="eng" tags="" url="https://x/zim/../../etc/passwd.meta4"/></library>"""


def test_full_library(client, monkeypatch):
    books = library.parse_full(FULL)
    assert [b["title"] for b in books] == ["Solar Guide", "Talks"] and books[0]["size"] == 102400
    monkeypatch.setattr(library, "full", lambda: books)
    assert client.get("/api/library/browse?q=sun%20preppers").json()["books"][0]["title"] == "Solar Guide"
    assert client.get("/api/library/browse?q=talks").json()["total"] == 0
    assert client.get("/api/library/browse?searchable=false").json()["total"] == 2
    assert client.get("/api/library/browse?q=zebra").json()["total"] == 0


def test_own_file_is_listed(client, zim):
    (config.LIBRARY / "broken.zim").write_bytes(b"junk")
    labels = {b["file"]: b["label"] for b in library.installed()}
    assert "cannot be opened" in labels["broken.zim"] and "test.zim" in labels["test.zim"]
    (config.LIBRARY / "broken.zim").unlink()


def test_source_note():
    n = {"bbc.com": "note"}
    assert news.source_note("https://www.bbc.com/a", n) == "note" and news.source_note("https://notbbc.com/", n) == ""


DUCK = b"""<div class="result results_links result--ad"><a class="result__a" href="https://ad.example/">Ad</a></div>
<div class="result results_links"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2Fx%3Fy%3D1&amp;rut=1">Water <b>filter</b></a></h2>
<a class="result__snippet">How to <b>filter</b> water</a></div>
<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad 2</a></div>
<div class="result"><a class="result__a" href="javascript:alert(1)">Bad</a></div>"""


def test_duckduckgo(monkeypatch):
    monkeypatch.setattr(search.time, "sleep", lambda s: None)
    page = {"v": DUCK}
    monkeypatch.setattr(search, "fetch", lambda u, **k: (page["v"], u))
    assert search.search("x") == [{"url": "https://a.example/x?y=1", "title": "Water filter", "text": "How to filter water",
                                   "by": ["DuckDuckGo"]}]
    page["v"] = b"<form id='anomaly-modal'>"
    with pytest.raises(netguard.FetchError, match="limiting"):
        search.search("x")
    search._pause.clear()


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
    got = wiki._best(J(), hits, {"honey": 2, "nectar": 2})
    assert got[0]["title"] == "Honey" and [g["title"] for g in got].count("Honey") == 1


JPG = b"\xff\xd8\xff" + b"x" * 3000


def test_thumbs(client, monkeypatch):
    from app import thumbs
    page = b'<html><head><meta property="og:image" content="/p.jpg"></head><body></body></html>'
    assert thumbs.from_page(page, "https://n.example/a/b") == "https://n.example/p.jpg"
    assert thumbs.from_page(b'<meta property="og:image" content="javascript:x">', "https://n.example/") == ""
    assert thumbs.from_page(b"", "https://n.example/") == ""
    assert thumbs.from_feed({"media_thumbnail": [{"url": "https://n.example/s.jpg", "width": "90"}],
                             "media_content": [{"url": "https://n.example/b.jpg", "width": "900"},
                                               {"url": "https://n.example/v.mp4", "type": "video/mp4"}]}).endswith("b.jpg")
    files = {"https://n.example/bad": b"<svg onload=alert(1)>" * 200, "https://n.example/tiny": b"\xff\xd8\xffx",
             "https://n.example/ok": JPG}
    monkeypatch.setattr(thumbs, "fetch", lambda u, **k: (files[u], u))
    assert thumbs.keep("https://n.example/bad", "", "https://n.example/tiny") == ""
    n = thumbs.keep("https://n.example/bad", "https://n.example/ok")
    r = client.get("/api/thumb/" + n)
    assert r.content == JPG and r.headers["content-type"] == "image/jpeg" and "img-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/api/thumb/settings.json").status_code == 404
    assert thumbs.LINE.sub("", f"a\n\n![](/api/thumb/{n})\n\nb") == "a\n\nb"
    monkeypatch.setattr(thumbs, "DAYS", -1)
    thumbs.tidy()
    assert not list(thumbs.folder().iterdir())


def test_tickers(client, monkeypatch):
    from app import tickers
    ok = {"up": True}

    def fake(url, **k):
        if not ok["up"]:
            raise netguard.FetchError("down")
        if "search" in url:
            return b'{"quotes": [{"symbol": "AAPL", "shortname": "Apple", "quoteType": "EQUITY"}, {"symbol": "<b>", "quoteType": "EQUITY"}]}', url
        if "AAPL" not in url and "EURUSD" not in url:
            raise netguard.FetchError("x", 404)
        return b'{"chart": {"result": [{"meta": {"regularMarketPrice": 110, "chartPreviousClose": 100, "currency": "USD"}}]}}', url
    monkeypatch.setattr(tickers, "fetch", fake)
    tickers._cache.clear()
    assert [x["symbol"] for x in tickers.find("eur/usd")] == ["EURUSD=X", "AAPL"]
    save = lambda s: client.post("/api/tickers", json={"tickers": [{"symbol": s, "name": "N"}]}).status_code
    assert save("../x") == 422 and save("A\n") == 422 and save("AAPL") == 200
    r = client.get("/api/tickers").json()
    assert r[0]["change"] == 10 and r[0]["name"] == "N" and not r[0]["old"]
    tickers._cache["AAPL"] = (-9999, tickers._cache["AAPL"][1])
    ok["up"] = False
    r = client.get("/api/tickers").json()[0]
    assert r["old"] and r["price"] == 110
    assert save("NOPE") == 200 and client.get("/api/tickers").json()[0]["price"] is None
    client.post("/api/tickers", json={"tickers": []})


def test_metal_tickers(client, monkeypatch):
    from app import tickers
    asked = []

    def fake(url, **k):
        asked.append(url)
        return b'{"quotes": [{"symbol": "GC=F", "shortname": "Gold Feb 27", "quoteType": "FUTURE"}, {"symbol": "GS", "shortname": "Goldman Sachs", "quoteType": "EQUITY"}]}', url
    monkeypatch.setattr(tickers, "fetch", fake)
    assert [x["symbol"] for x in tickers.find("metals")] == ["GC=F", "SI=F", "PL=F", "PA=F", "HG=F"] and not asked  # all, without asking online
    gold = tickers.find("Gold")
    assert gold[0] == {"symbol": "GC=F", "name": "Gold (troy oz)", "kind": "metal", "where": "futures, USD"}
    assert [x["symbol"] for x in gold].count("GC=F") == 1 and "GS" in [x["symbol"] for x in gold]  # other finds stay too
    assert tickers.find("hõbe")[0]["symbol"] == "SI=F" and tickers.find("xauusd")[0]["symbol"] == "GC=F"
    assert all(x["kind"] != "metal" for x in tickers.find("Goldman"))
    assert client.post("/api/tickers", json={"tickers": [{"symbol": "GC=F", "name": "Gold (troy oz)"}]}).status_code == 200
    client.post("/api/tickers", json={"tickers": []})


def test_weather_now(client, monkeypatch):
    W = __import__("app.weather", fromlist=["x"])
    monkeypatch.setattr(W, "chosen", lambda: [{"name": "Aa", "lat": 1, "lon": 2}])
    W._cache.clear()
    monkeypatch.setattr(W, "_get", lambda *a, **k: {"current": {"temperature_2m": -0.4, "apparent_temperature": -5, "weather_code": 71,
                                                             "wind_speed_10m": 3, "is_day": 0}})
    assert client.get("/api/now").json()[0]["text"] == "Light snow"
    W._cache.clear()
    monkeypatch.setattr(W, "_get", lambda *a, **k: {})
    assert client.get("/api/now").json() == [{"name": "Aa", "temp": None}]


def test_model_suggestion():
    from app import hardware as h
    assert h.suggest(7.1, 4.0) == "qwen3.5:4b"  # GTX 1650 laptop
    assert h.suggest(15.5, 8.0) == "qwen3.5:9b"  # RTX 5060 in WSL
    assert h.suggest(32, 24) == "qwen3.5:27b" and h.suggest(32, 0) == "qwen3.5:4b"
    assert h.suggest(8, 0) == "qwen3.5:2b" and h.suggest(4, 0) == "qwen3.5:0.8b"


def test_graphics_card_reading(monkeypatch):
    from app import hardware as h

    class R:
        returncode, stdout = 0, "NVIDIA GeForce GTX 1650, 4096\nOdd, Name, 8188\nBroken, [N/A]\n"
    monkeypatch.setattr(h.subprocess, "run", lambda *a, **k: R)
    assert h.nvidia() == [{"name": "NVIDIA GeForce GTX 1650", "gb": 4.0}, {"name": "Odd, Name", "gb": 8.0}]

    def none(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(h.subprocess, "run", none)
    assert h.nvidia() == [] and h.look()["model"] in h.MODELS


def test_first_setup(monkeypatch):
    from app import setup
    city = {"name": "Riga", "area": "", "country": "Latvia", "code": "LV", "kind": "city", "lat": 57, "lon": 24, "words": [],
            "feeds": places.FEEDS["LV"], "notes": places.NOTES["LV"]}
    land = {**city, "name": "Latvia", "kind": "country", "words": ["Latvian"]}
    monkeypatch.setattr(places, "find", lambda q: {"Riga": [city], "Latvia": [land]}.get(q, []))
    answers = iter(["Nowhere", "Riga", "", "Riga", "9", "Riga", "1"])
    got = setup.ask_place(lambda q: next(answers))
    d = config.clean_interests(setup.interests(got))
    assert [(p["name"], p["news"], p["weather"]) for p in d["places"]] == [("Riga", False, True), ("Latvia", True, False)]
    assert "eng.lsm.lv" in d["feeds"][0] and not any("err.ee" in f for f in d["feeds"]) and "err.ee" not in d["source_notes"]
    assert setup.ask_place(lambda q: "") is None and setup.interests()["places"] == []
    before = config.load()["models"]
    setup.model("qwen3.5:2b")
    assert set(config.load()["models"].values()) == {"qwen3.5:2b"}
    config.update(lambda s: s["models"].update(before))


def _wait(client, job):
    for _ in range(100):
        j = client.get("/api/job/" + job).json()
        if j["status"] in ("done", "failed", "stopped"):
            return j
        time.sleep(0.05)


def test_saved_chats(client, monkeypatch):
    from app import chats, voice
    monkeypatch.setattr(chats, "WAIT", 0)
    monkeypatch.setattr(voice, "busy", lambda: False)
    client.post("/api/login", json={"password": "correct horse battery"})
    assert TestClient(main.app).get("/api/chats").status_code == 401
    i = client.post("/api/chats", json={"turns": [{"role": "user", "text": "Tell me about honey", "tool": "chat"}, {"role": "ai", "text": "It is sweet.", "tool": "chat"}]}).json()["id"]
    assert client.get("/api/chats").json()["chats"][0]["title"] == "Tell me about honey"
    _wait(client, client.post("/api/ask", json={"text": "And more?", "mode": "chat", "chat": i}).json()["job"])
    d = client.get("/api/chats/" + i).json()
    assert [t["role"] for t in d["turns"]] == ["user", "ai", "user", "ai"] and d["job"] is None and d["turns"][3]["text"]
    for _ in range(100):
        if chats.get(i)["titled"]:
            break
        time.sleep(0.05)
    assert chats.get(i)["title"] == "About honey"
    k = "b" * 32
    assert client.post(f"/api/chats/{i}/add", json={"turns": [{"role": "user", "text": "q"}, {"role": "ai", "tool": "space", "key": k, "scope": "both"}]}).status_code == 200
    client.post(f"/api/chats/{i}/delete", json={})
    assert client.get("/api/chats/" + i).status_code == 404 and client.get("/api/chats").json() == {"chats": [], "forget": [k]}
    assert client.post("/api/ask", json={"text": "x", "mode": "chat", "chat": i}).status_code == 404
    client.post("/api/chats/forgotten", json={"keys": [k]})
    assert client.get("/api/chats").json()["forget"] == []
    for bad in ("../auth", "x", "0" * 16):
        assert client.get("/api/chats/" + bad).status_code == 404


def test_failed_answer_is_in_the_chat(client, monkeypatch):
    i = client.post("/api/chats", json={"turns": [{"role": "user", "text": "a"}, {"role": "ai", "text": "b"}]}).json()["id"]

    def fail(*a):
        raise llm.LLMError("No model")
    monkeypatch.setattr(router, "handle", fail)
    assert _wait(client, client.post("/api/ask", json={"text": "x", "mode": "chat", "chat": i}).json()["job"])["status"] == "failed"
    assert client.get("/api/chats/" + i).json()["turns"][-1]["error"] == "No model"
    client.post(f"/api/chats/{i}/delete", json={})


def test_a_question_does_not_wait_for_a_title(client):
    def slow(j):
        for _ in range(200):
            time.sleep(0.05)
            j.check()
    title = jobs.start("title", slow)
    t = time.time()
    _wait(client, client.post("/api/ask", json={"text": "hello", "mode": "chat"}).json()["job"])
    assert title.status == "stopped" and time.time() - t < 5


def make_pdf(path, pages, **lock):
    from fpdf import FPDF
    f = FPDF()
    f.set_font("helvetica", size=12)
    for t in pages:
        f.add_page()
        f.multi_cell(0, 6, t)
    if lock:
        f.set_encryption(**lock)
    f.output(str(path))


def make_epub(path, locked=False):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:c"><rootfiles><rootfile full-path="OPS/b.opf"/></rootfiles></container>')
        if locked:
            z.writestr("META-INF/encryption.xml", '<e><CipherReference URI="OPS/two.xhtml"/></e>')
        z.writestr("OPS/b.opf", '<package xmlns="urn:o"><manifest><item id="a" href="one%20a.xhtml"/><item id="b" href="two.xhtml"/></manifest>'
                                '<spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr("OPS/one a.xhtml", "<html><head><title>x</title></head><body><h1>Lamps</h1><p>Zeppelins need helium.</p><script>bad()</script></body></html>")
        z.writestr("OPS/two.xhtml", '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body><h2>Wells</h2><p>Dig below the '
                                    "<b>water</b> table in late summer.</p></body></html>")


@pytest.fixture
def library_docs(client):
    import shutil
    from app import docs
    client.post("/api/login", json={"password": "correct horse battery"})
    yield docs
    shutil.rmtree(docs.folder(), ignore_errors=True)
    docs.scan()


def up(client, name, data):
    return client.post("/api/library/upload", params={"name": name}, content=data, headers={"Content-Type": "application/octet-stream"})


def test_documents(client, library_docs, tmp_path):
    import zipfile
    docs = library_docs
    make_pdf(tmp_path / "a.pdf", ["Nothing here but an intro page about walls.", "The marmot sleeps for six months in a deep burrow."])
    make_pdf(tmp_path / "open.pdf", ["A quokka smiles often and lives on an island."], owner_password="x", encryption_method="AES_256")
    make_pdf(tmp_path / "shut.pdf", ["A secret page about otters and their rivers."], owner_password="x", user_password="y", encryption_method="AES_256")
    make_pdf(tmp_path / "scan.pdf", [""])
    make_epub(tmp_path / "b.epub")
    make_epub(tmp_path / "l.epub", True)
    with zipfile.ZipFile(tmp_path / "c.docx", "w") as z:
        z.writestr("word/document.xml", '<w:d xmlns:w="urn:w"><w:p><w:t>The capybara report is finished and signed.</w:t></w:p></w:d>')
    (tmp_path / "d.txt").write_bytes("Öökull sööb hiiri ja elab vanas tornis.".encode("cp1252"))
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    for n in ("a.pdf", "open.pdf", "shut.pdf", "scan.pdf", "b.epub", "l.epub", "c.docx", "d.txt", "bad.pdf"):
        assert up(client, n, (tmp_path / n).read_bytes()).status_code == 200, n
    assert {d["state"] for d in client.get("/api/library/documents").json()} == {"waiting"}
    docs.scan()
    assert {d["name"]: d["state"] for d in client.get("/api/library/documents").json()} == {
        "a.pdf": "ready", "open.pdf": "ready", "shut.pdf": "locked", "scan.pdf": "empty", "b.epub": "ready", "l.epub": "locked",
        "c.docx": "ready", "d.txt": "ready", "bad.pdf": "failed"}

    def first(w):
        return docs.search(docs.words(w))[0]
    assert first("marmots")[0] == "doc:a.pdf" and first("marmots")[2] == "page 2"
    assert first("quokka")[0] == "doc:open.pdf" and first("capybara")[0] == "doc:c.docx" and first("öökull")[0] == "doc:d.txt"
    assert first("zeppelin")[2] == "Lamps" and "bad()" not in "".join(docs.whole("doc:b.epub"))
    assert docs.whole("doc:b.epub")[0].startswith("Wells")  # reading order of the book, not of the file
    r = wiki.answer(J(), "Where does the marmot sleep, in a burrow?")
    s = r["articles"][0]
    assert s["book"] == "documents" and "page 2" in s["label"] and "six months" in s["quote"] and "[1]" in r["text"]
    got = client.get("/api/article", params={"book": s["book"], "path": s["path"]}).json()
    assert "six months" in got["text"] and client.get("/api/article", params={"book": "documents", "path": "doc:../x#0"}).status_code == 404
    # changed, then removed
    (docs.folder() / "d.txt").write_text("Now it is about a platypus and nothing else at all.")
    docs.scan()
    assert first("platypus")[0] == "doc:d.txt" and not docs.search(["öökull"])
    assert client.post("/api/library/documents/remove", json={"name": "../test.zim"}).status_code == 409
    assert client.post("/api/library/documents/remove", json={"name": "d.txt"}).status_code == 200 and not docs.search(["platypus"])


def test_upload_rules(client, library_docs):
    assert TestClient(main.app).post("/api/library/upload?name=a.txt", content=b"x", headers={"Content-Type": "application/octet-stream"}).status_code == 401
    assert client.post("/api/library/upload?name=a.txt", content=b"x", headers={"Content-Type": "text/plain"}).status_code == 415
    for n in ("../a.txt", "a.exe", ".a.txt", "a", "a/b.txt", "x" * 220 + ".txt", "c:\\a.txt"):
        assert up(client, n, b"x").status_code == 409, n
    assert up(client, "a.txt", b"hello").status_code == 200 and up(client, "a.txt", b"hello").status_code == 409
    assert up(client, "fake.zim", b"hello").status_code == 400 and not (config.LIBRARY / "fake.zim").exists()
    assert not list(config.LIBRARY.rglob(".up-*"))


def test_documents_inside_zim(client, library_docs, tmp_path):
    from libzim.writer import Creator, Item, StringProvider
    make_pdf(tmp_path / "a.pdf", ["To stop bleeding press firmly with a clean axolotl cloth."])

    class It(Item):
        def __init__(self, p, t, m, c):
            super().__init__()
            self.p, self.t, self.m, self.c = p, t, m, c
        def get_path(self): return self.p
        def get_title(self): return self.t
        def get_mimetype(self): return self.m
        def get_contentprovider(self): return StringProvider(self.c)
        def get_hints(self): return {}
    with Creator(tmp_path / "pack.zim").config_indexing(False, "eng") as c:
        c.set_mainpath("home")
        c.add_item(It("home", "Home", "text/html", "<p>Hello</p>"))
        c.add_item(It("files/aid.pdf", "First aid", "application/pdf", (tmp_path / "a.pdf").read_bytes()))
    assert up(client, "pack.zim", (tmp_path / "pack.zim").read_bytes()).status_code == 200
    docs = library_docs
    docs.scan()
    hit = docs.search(["axolotl"])[0]
    assert hit[0] == "zim:pack.zim/files/aid.pdf" and hit[3] == "First aid" and docs.inside() == {"pack.zim": 1}
    library.remove("pack.zim")
    docs.scan()
    assert not docs.search(["axolotl"])


def test_empty_model_answer_shows_the_text(zim, monkeypatch):
    real = wiki.ask
    monkeypatch.setattr(wiki, "ask", lambda t, s, u, schema=None, *a, **k: real(t, s, u, schema, *a, **k) if schema else "")
    r = wiki.answer(J(), "Who makes honey?")
    assert "nectar" in r["text"] and r["articles"][0]["title"] == "Honey" and "nectar" in r["articles"][0]["quote"]


def test_summaries(client, library_docs, zim, monkeypatch):
    docs = library_docs
    seen = []
    monkeypatch.setattr(wiki, "ask", lambda t, s, u, *a, **k: seen.append(u) or "Short.")
    docs.folder().mkdir(exist_ok=True)
    (docs.folder() / "Water wells guide.txt").write_text("\n".join(f"Line {i} tells how to dig a well with care and patience." for i in range(2000)))
    docs.scan()
    r = wiki.answer(J(), "Please summarise the water wells book")
    assert len(seen) == wiki.PIECES + 1 and "Line 0 " in seen[0] and "Line 1999 " in seen[-2] and "I read 8 of its" in r["text"]
    assert r["articles"][0]["title"] == "Water wells guide"
    seen.clear()
    r = wiki.answer(J(), "Summarise the article about honey")
    assert len(seen) == 1 and r["articles"][0]["title"] == "Honey"
    assert docs.named("What does the water wells guide say about sand?") and not docs.named("What is the weather?")


@pytest.mark.parametrize("q", ["What does your library say about water?", "List the steps from the offline Wikipedia article on CPR",
                               "What does your Wikipedia article about photosynthesis say?", "Show me what the book you have says about first aid",
                               "Summarise the article you have about honey", "What does the survival book that I downloaded say about water?"])
def test_questions_about_content_are_answered(q):
    assert not wiki.asks_about_library(q)


def test_plain_title_wins():
    w = {"bowline": 2, "knot": 2, "tie": 2}
    assert wiki._title("Bowline", w) > wiki._title("Portuguese bowline", w)


def test_wikipedia_does_not_push_out_other_libraries(monkeypatch):
    hits = [(f"wikipedia_en_{i}_2026-01.zim", f"p{i}", f"Water pump {i}") for i in range(30)] + [("guides.zim", "x", "Page 9")]
    texts = {"x": "To repair the water pump, replace the leather gasket. " * 5}
    monkeypatch.setattr(wiki, "article", lambda b, p: {"title": "Page 9" if p == "x" else f"Water pump {p}", "text": texts.get(p, f"{p} A water pump moves water. " * 9)})
    got = wiki._best(J(), hits, {"repair": 3, "water": 3, "pump": 3, "gasket": 3})
    assert got[0]["book"] == "guides.zim" and any(wiki.is_wiki(g["book"]) for g in got)


def test_search_in(client, library_docs, tmp_path):
    docs = library_docs
    up(client, "Bees.txt", b"Wild honey from the northern forest is dark and strong.")
    docs.scan()
    for where, yes in (("", True), ("documents", True), ("other", True), ("wikipedia", False), ("test.zim", False)):
        found = wiki.answer(J(), "Is northern honey dark?", (), where)
        assert any(a["book"] == "documents" for a in found.get("articles", [])) is yes, where


def test_zim_without_text_index_is_searched(client, library_docs, tmp_path):
    from libzim.writer import Creator, Item, StringProvider

    class It(Item):
        def get_path(self): return "a"
        def get_title(self): return "Notes"
        def get_mimetype(self): return "text/html"
        def get_contentprovider(self): return StringProvider("<html><body><p>" + "The zorse drinks at dawn near the river. " * 6 + "</p></body></html>")
        def get_hints(self): return {}
    with Creator(config.LIBRARY / "plain.zim").config_indexing(False, "eng") as c:
        c.set_mainpath("a")
        c.add_item(It())
    docs = library_docs
    docs.scan()
    assert docs.search(["zorse"])[0][0] == "zim:plain.zim/a" and "plain.zim" not in docs.inside()
    library.remove("plain.zim")
    docs.scan()
    assert not docs.search(["zorse"])


def test_news_settings_survive_a_lost_file():
    config.save_interests({**config.INTERESTS, "feeds": ["https://mine.example/rss"], "source_notes": {"mine.example": "My note"}})
    f = config.WORKSPACE / "digests/interests.yaml"
    for broken in (None, "", "{bad: ["):
        f.unlink(missing_ok=True) if broken is None else f.write_text(broken)
        d = config.load_interests()
        assert d["feeds"] == ["https://mine.example/rss"] and d["source_notes"] == {"mine.example": "My note"}
    f.unlink()
    (config.STATE / "interests-copy.yaml").unlink()


FRI = __import__("datetime").date(2026, 12, 4)  # a Friday


@pytest.mark.parametrize("q,first,last", [
    ("What's the weather today?", "12-04", "12-04"), ("weather tomorrow in Tartu", "12-05", "12-05"),
    ("day after tomorrow", "12-06", "12-06"), ("next 3 days", "12-04", "12-06"), ("for the next 2-3 days", "12-04", "12-06"),
    ("next five days", "12-04", "12-08"), ("a few days", "12-04", "12-06"), ("next Monday", "12-07", "12-07"),
    ("Friday", "12-04", "12-04"), ("next friday", "12-11", "12-11"), ("this weekend", "12-05", "12-06"),
    ("December 8th", "12-08", "12-08"), ("8th of December", "12-08", "12-08"), ("on Dec 10", "12-10", "12-10"),
    ("8.12", "12-08", "12-08"), ("2026-12-09", "12-09", "12-09"), ("from Monday to Wednesday", "12-07", "12-09"),
    ("next week", "12-07", "12-13"), ("two weeks", "12-04", "12-17"), ("January 2", "01-02", "01-02"),
    ("Milline ilm on homme Tallinnas?", "12-05", "12-05"), ("järgmised 3 päeva", "12-04", "12-06"), ("8. detsember", "12-08", "12-08"),
    ("esmaspäeval", "12-07", "12-07"), ("on the 10th", "12-10", "12-10")])
def test_weather_days(q, first, last):
    from app import when
    f, l, _ = when.read(q, FRI)
    assert (f"{f:%m-%d}", f"{l:%m-%d}") == (first, last), q


def test_weather_days_none_and_place():
    from app import when, weather as W
    assert when.read("What is the weather like in Tallinn?", FRI) is None and when.read("Sunny days in Riga", FRI) is None
    for q, place in (("weather tomorrow in Tartu", "Tartu"), ("Will it rain in New York next Monday?", "New York"),
                     ("Tartu tomorrow", "Tartu"), ("what's the weather like tomorrow?", ""), ("next 3 days", "")):
        assert W.place_in(when.read(q, FRI)[2])[0] == place, q


def test_weather_answer(monkeypatch):
    W = __import__("app.weather", fromlist=["x"])
    asked = []

    def get(url, **q):
        if "geocoding" in url:
            return {"results": [{"name": q["name"], "country": "Estonia", "latitude": 1, "longitude": 2}]}
        asked.append(q)
        days = [str(W.date.fromisoformat(q["start_date"]) + W.timedelta(days=i)) for i in range(
            (W.date.fromisoformat(q["end_date"]) - W.date.fromisoformat(q["start_date"])).days + 1)]
        n = len(days)
        d = {"current": {"time": f"{W.date.today()}T10:00", "temperature_2m": 1, "apparent_temperature": 0, "weather_code": 3, "wind_speed_10m": 4},
             "daily": {"time": days, "weather_code": [61] * n, "temperature_2m_min": [-1] * n, "temperature_2m_max": [2] * n,
                       "precipitation_probability_max": [80] * n, "wind_speed_10m_max": [6] * n}}
        if "hourly" in q:
            hours = [f"{days[0]}T{h:02d}:00" for h in range(24)]
            d["hourly"] = {"time": hours, "temperature_2m": list(range(24)), "weather_code": [71] * 24, "precipitation_probability": [50] * 24, "wind_speed_10m": [3] * 24}
        return d
    monkeypatch.setattr(W, "_get", get)
    r = W.answer("What's the weather in Tartu tomorrow?")
    tomorrow = W.date.today() + W.timedelta(days=1)
    assert asked[-1]["start_date"] == asked[-1]["end_date"] == str(tomorrow) and "Tartu" in r and "Morning (9:00)" in r and "Now:" not in r
    r = W.answer("next 3 days in Tartu")
    assert asked[-1]["end_date"] == str(W.date.today() + W.timedelta(days=2)) and r.count("| 2 °C") == 0 and r.count("-1 to 2 °C") == 3
    assert "only give forecasts" in W.answer("weather on 2020-01-01 in Tartu") and "reach only 16 days" in W.answer("weather in 40 days in Tartu")
    assert "this ends on" in W.answer("next 20 days in Tartu")
    config.save_interests({**config.INTERESTS, "places": [{"name": "Narva", "lat": 1.0, "lon": 2.0, "weather": True}]})
    assert "Narva" in W.answer("weather tomorrow") and "Narva" in W.answer("tomorrow, do I need an umbrella?")
    (config.WORKSPACE / "digests/interests.yaml").unlink()
    (config.STATE / "interests-copy.yaml").unlink(missing_ok=True)


def test_weather_place_exact_name_first(monkeypatch):
    W = __import__("app.weather", fromlist=["x"])
    monkeypatch.setattr(W, "_get", lambda url, **q: {"results": [
        {"name": "Tartus", "country": "Syria", "country_code": "SY", "latitude": 1, "longitude": 1},
        {"name": "Tartu", "country": "Estonia", "country_code": "EE", "latitude": 58, "longitude": 26},
        {"name": "Paris", "country": "United States", "country_code": "US", "latitude": 3, "longitude": 3}]})
    assert W._find({"name": "tartu", "lat": None})["country"] == "Estonia"


def test_library_tab_rename_view_and_tags(client, library_docs):
    docs = library_docs
    up(client, "Pancakes.txt", b"Mix two eggs with flour and milk, then fry thin pancakes.")
    up(client, "Notes.txt", b"Eggs, eggs and more eggs. Prices of eggs at the farm. Eggs in a recipe book.")
    up(client, "Drill.docx", b"not really a docx")
    docs.scan()
    # rename keeps what was read, so the file is not read again
    r = client.post("/api/library/documents/rename", json={"name": "Pancakes.txt", "new": "Pancake recipe.txt"})
    assert r.status_code == 200 and r.json()["name"] == "Pancake recipe.txt"
    listed = {d["name"]: d for d in client.get("/api/library/documents").json()}
    assert listed["Pancake recipe.txt"]["state"] == "ready" and "Pancakes.txt" not in listed
    assert docs.search(["flour"])[0][0] == "doc:Pancake recipe.txt"
    for new in ("Pancake recipe.pdf", "Notes.txt", "../x.txt", "a/b.txt", ".x.txt", "x.zim"):
        assert client.post("/api/library/documents/rename", json={"name": "Pancake recipe.txt", "new": new}).status_code == 409, new
    # view the text, or open the file itself
    assert "two eggs" in client.get("/api/library/documents/text", params={"name": "Pancake recipe.txt"}).json()["text"]
    f = client.get("/api/library/documents/file", params={"name": "Pancake recipe.txt"})
    assert f.status_code == 200 and f.headers["content-type"].startswith("text/plain") and f.headers["content-disposition"].startswith("inline")
    assert client.get("/api/library/documents/file", params={"name": "Drill.docx"}).headers["content-disposition"].startswith("attachment")
    assert client.get("/api/library/documents/file", params={"name": "../auth.json"}).status_code == 404
    # tags are cleaned, listed and used
    r = client.post("/api/library/tags", json={"key": "doc:Pancake recipe.txt", "tags": ["Recipe", "recipe", " Breakfast!", ""]})
    assert r.json()["tags"] == ["recipe", "breakfast"]
    assert client.post("/api/library/tags", json={"key": "doc:nothing.txt", "tags": ["x"]}).status_code == 404
    assert client.post("/api/library/tags", json={"key": "zim:nothing.zim", "tags": ["x"]}).status_code == 404
    assert client.get("/api/library/tags").json() == {"breakfast": 1, "recipe": 1}
    assert {d["name"]: d["tags"] for d in client.get("/api/library/documents").json()}["Pancake recipe.txt"] == ["breakfast", "recipe"]
    assert list(docs.tagged("Give me recipes with eggs")) == ["doc:Pancake recipe.txt"] and not docs.tagged("eggs")
    # the tagged file comes first, though the other one says 'eggs' more often
    r = wiki.answer(J(), "A recipe with eggs?")
    assert r["articles"][0]["path"].startswith("doc:Pancake recipe.txt#")
    only = wiki.answer(J(), "eggs at the farm", (), "tag:recipe")
    assert {a["path"].split("#")[0] for a in only["articles"]} == {"doc:Pancake recipe.txt"}
    assert not any(a["book"] == "documents" for a in wiki.answer(J(), "eggs at the farm", (), "tag:nothing").get("articles", []))
    # renamed and removed files take their tags along
    client.post("/api/library/documents/rename", json={"name": "Pancake recipe.txt", "new": "Pancakes.txt"})
    assert docs.all_tags() == {"doc:Pancakes.txt": ["breakfast", "recipe"]}
    client.post("/api/library/documents/remove", json={"name": "Pancakes.txt"})
    assert docs.all_tags() == {}


def test_activity_panel(client):
    from app import activity, llm
    client.post("/api/login", json={"password": "correct horse battery"})
    n = client.get("/api/status").json()["log"][-1]["n"] if client.get("/api/status").json()["log"] else 0
    llm.ask("chat", "Say hi.", "Hi")
    s = client.get("/api/status", params={"since": n}).json()
    assert set(s) == {"cpu", "ram", "gpu", "ollama", "now", "jobs", "log"} and s["ollama"]["on"]
    assert any(e["kind"] == "model" and "wrote" in e["text"] for e in s["log"]) and s["now"]["running"] is False
    activity.add("step", "Downloading 5%", "j1")
    activity.replace("j1", "Downloading 50%")
    last = activity.since(0)[-1]
    assert last["text"] == "Downloading 50%" and last["replaces"]
    assert TestClient(main.app).get("/api/status").status_code == 401


def test_shutdown_leaves_a_note_for_the_system(client):
    import time
    client.post("/api/login", json={"password": "correct horse battery"})
    assert TestClient(main.app).post("/api/shutdown", json={}).status_code == 401
    f = config.STATE / "stop-request"
    assert client.post("/api/shutdown", json={}).status_code == 200
    for _ in range(40):
        if f.exists():
            break
        time.sleep(0.1)
    assert f.exists()
    f.unlink()


def test_activity_panel_readings_on_linux(client, monkeypatch, tmp_path):
    """Linux files faked, so the readings that only work there are tested here too. A hang here once left the panel empty."""
    import json
    import threading
    from app import status
    stat = iter([f"cpu  {100 + i * 50} 0 {50 + i * 50} {1000 + i * 100} 0 0 0 0\ncpu0 1\n" for i in range(50)])
    files = {"/proc/meminfo": "MemTotal:       16000000 kB\nMemFree: 1 kB\nMemAvailable:    4000000 kB\n"}
    monkeypatch.setattr(status, "_read", lambda p: next(stat) if p == "/proc/stat" else files.get(p, ""))
    monkeypatch.setitem(status._cpu, "last", None)
    gpu = tmp_path / "gpu.json"
    gpu.write_text(json.dumps({"gpus": [{"name": "RTX", "busy": 37, "used": 2**30, "total": 8 * 2**30, "temp": 51}]}))
    monkeypatch.setattr(status, "GPU_FILE", gpu)
    client.post("/api/login", json={"password": "correct horse battery"})
    got = {}
    t = threading.Thread(target=lambda: got.update(a=client.get("/api/status").json(), b=client.get("/api/status").json()), daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive(), "the status page hangs"
    assert got["a"]["cpu"] == 50 and got["b"]["cpu"] == 50
    assert got["a"]["ram"] == {"used": 12000000 * 1024, "total": 16000000 * 1024}
    assert got["a"]["gpu"][0]["busy"] == 37


def test_document_pictures_and_logo(client, library_docs):
    """Library rows show the file's own picture: a book cover, an office preview or a PDF's first picture."""
    import io
    import zipfile
    from fpdf import FPDF
    from PIL import Image
    docs = library_docs
    pic = io.BytesIO()
    Image.effect_noise((120, 160), 60).convert("RGB").save(pic, "JPEG")  # noise, so it is not tiny
    png = io.BytesIO()
    Image.new("RGB", (60, 80), "red").save(png, "PNG")
    book = io.BytesIO()
    with zipfile.ZipFile(book, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OPS/book.opf"/></rootfiles></container>')
        z.writestr("OPS/book.opf", '<package xmlns="http://www.idpf.org/2007/opf"><metadata><meta name="cover" content="c"/></metadata>'
                   '<manifest><item id="c" href="img/front.jpg" media-type="image/jpeg"/></manifest></package>')
        z.writestr("OPS/img/front.jpg", pic.getvalue())
    office = io.BytesIO()
    with zipfile.ZipFile(office, "w") as z:
        z.writestr("content.xml", "<office:document-content xmlns:office='urn:oasis:names:tc:opendocument:xmlns:office:1.0'/>")
        z.writestr("Thumbnails/thumbnail.png", png.getvalue())
    pdf = FPDF()
    pdf.add_page()
    pdf.image(io.BytesIO(pic.getvalue()), x=10, y=10, w=60)
    up(client, "Book.epub", book.getvalue())
    up(client, "Letter.odt", office.getvalue())
    up(client, "Scan.pdf", bytes(pdf.output()))
    up(client, "Plain.txt", b"Only words here, no pictures at all.")
    get = lambda n: client.get("/api/library/documents/cover", params={"name": n})
    r = get("Book.epub")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == pic.getvalue()
    r = get("Letter.odt")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == png.getvalue()
    r = get("Scan.pdf")
    assert r.status_code == 200 and r.content[:3] == b"\xff\xd8\xff"
    assert get("Plain.txt").status_code == 404 and get("Missing.pdf").status_code == 404
    assert get("../../etc/passwd").status_code == 404
    # kept, so the file is opened only once
    assert len(list((docs.config.STATE / "covers").glob("*"))) >= 4
    # the logo and the tab picture work before signing in
    out = TestClient(main.app)
    r = out.get("/logo.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and b"<path" in r.content
    r = out.get("/favicon.svg")
    assert r.status_code == 200 and "prefers-color-scheme:dark" in r.text and r.text.index("<style>") > r.text.index("<svg")
    page = out.get("/").text
    assert 'href="/favicon.svg"' in page and 'id="tools-menu"' in page and 'id="cog-menu"' in page and 'class="edge left"' in page


def test_several_requests_in_one_message(monkeypatch):
    """Each request in a message is done, in order, and a later one sees the answers before it."""
    monkeypatch.setattr(router.weather, "answer", lambda text, hint="": f"Forecast for: {text}\n\nToday: 4°, rain.")
    seen = []
    real = llm.chat
    monkeypatch.setattr(llm, "chat", lambda tool, msgs, *a, **k: seen.append(msgs) or real(tool, msgs, *a, **k))
    out = router.handle(J(), "What's the weather like today and what should I wear?", "auto", "quick", [])
    assert out["tools"] == ["weather", "chat"] and out["tool"] == "weather"
    assert out["text"].startswith("Forecast for: What's the weather like today?") and "\n\n---\n\n" in out["text"]
    msgs = seen[-1]
    assert msgs[-1] == {"role": "user", "content": "what should I wear?"}
    assert msgs[-2]["role"] == "assistant" and "4°, rain" in msgs[-2]["content"]  # the weather, for choosing clothes
    # one request: the whole message is used, whatever the model wrote as its part
    assert router.plan(J(), "Hello there, how are you today?")[0] == [{"tool": "chat", "detail": "", "part": "Hello there, how are you today?"}]
    # the order is not clear: ask first, do nothing yet
    out = router.handle(J(), "Get the news and tell me a joke, in any order", "auto", "quick", [])
    assert out["text"].startswith("Which should I do first?") and "tools" not in out
    # the answer about the order brings back the requests from the message before it
    hist = [{"role": "user", "content": "Get the news and tell me a joke, in any order"}, {"role": "assistant", "content": out["text"]}]
    asked = []
    real_ask = llm.ask
    monkeypatch.setattr(llm, "ask", lambda *a, **k: asked.append(a[2]) or real_ask(*a, **k))
    monkeypatch.setattr(router.news, "digest", lambda job, topic: {"text": "Today's news."})
    again = router.handle(J(), "the joke first", "auto", "quick", hist)
    assert "Get the news and tell me a joke" in asked[0] and "the joke first" in asked[0]
    assert "Which should I do first?" not in again["text"] and len(again["tools"]) == 2
    monkeypatch.setattr(llm, "ask", real_ask)
    # research is never started by itself; a My Space part goes to My Space's own window
    monkeypatch.setattr(llm, "ask", lambda *a, **k: {"requests": [
        {"tool": "space", "detail": "", "part": "What is my VAT number?"},
        {"tool": "research", "detail": "", "part": "Research solar panels"},
        {"tool": "nonsense", "detail": "", "part": "Say hi"}, {"tool": "chat", "detail": "", "part": "a fourth is dropped"}], "ask": "x"})
    out = router.handle(J(), "x", "auto", "quick", [])
    assert out["space"] == "What is my VAT number?" and out["tools"] == ["space", "chat"] and out["tool"] == "chat"
    assert "choose **Research**" in out["text"] and "fourth" not in out["text"]


def test_saved_chat_keeps_the_tools(client):
    client.post("/api/login", json={"password": "correct horse battery"})
    r = client.post("/api/chats", json={"turns": [{"role": "user", "text": "weather and clothes"},
                                                  {"role": "ai", "text": "Rain. Wear a coat.", "tool": "weather", "tools": ["weather", "chat"]}]})
    assert r.status_code == 200
    assert client.get("/api/chats/" + r.json()["id"]).json()["turns"][1]["tools"] == ["weather", "chat"]


def test_choosing_and_media_have_their_own_models(client, monkeypatch):
    """Choosing news stories and the Geonews media comparison can use other models; they start as the older setting."""
    import json as js
    from app import geonews
    client.post("/api/login", json={"password": "correct horse battery"})
    f = config.STATE / "settings.json"
    old = f.read_text(encoding="utf-8") if f.exists() else None
    try:
        d = js.loads(old) if old else {}
        d["models"] = {"news": "big:8b", "geonews": "big:8b"}  # saved before these settings existed
        f.write_text(js.dumps(d), encoding="utf-8")
        m = config.load()["models"]
        assert m["news_pick"] == "big:8b" and m["geonews_media"] == "big:8b"
        o = client.get("/api/options").json()
        assert o["tools"]["news_pick"] == "Choosing news stories" and o["tools"]["geonews_media"] == "Geonews media comparison"
        assert client.post("/api/options/model", json={"tool": "news_pick", "model": "qwen3.5:4b"}).status_code == 200
        m = config.load()["models"]
        assert m["news_pick"] == "qwen3.5:4b" and m["news"] == "big:8b" and m["geonews_media"] == "big:8b"
        # each step asks with its own setting
        used = []
        monkeypatch.setattr(news, "ask", lambda tool, *a, **k: used.append(tool) or {})
        monkeypatch.setattr(geonews, "ask", lambda tool, *a, **k: used.append(tool) or {})
        news._choose(J(), [{"items": [{"title": "Bees make honey", "text": "", "source": "a"}], "score": None}],
                     [{"name": "Bees", "description": "", "keywords": ["bees"]}], 3)
        geonews._media(J(), {"event": "Bees", "articles": [{"source": "a", "note": "", "title": "t", "text": "x"}]}, {})
        assert used == ["news_pick", "geonews_media"]
    finally:
        if old is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(old, encoding="utf-8")


def test_library_origin_and_topics_button(client, library_docs):
    """Each document says where it came from. Topics stay in My Space: this program only names the book to it."""
    folder = library_docs.folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Mine.txt").write_text("My own guide to bees")

    def of(name):
        return {x["name"]: x["origin"] for x in client.get("/api/library/documents").json()}[name]
    assert of("Mine.txt") == "obtained"
    assert client.post("/api/library/documents/origin", json={"name": "Mine.txt", "value": "me"}).status_code == 200
    assert of("Mine.txt") == "me"
    assert client.post("/api/library/documents/origin", json={"name": "Mine.txt", "value": "stolen"}).status_code == 409
    assert client.post("/api/library/documents/origin", json={"name": "nothing.txt", "value": "ai"}).status_code == 409
    client.post("/api/library/documents/rename", json={"name": "Mine.txt", "new": "Bees.txt"})
    assert of("Bees.txt") == "me"  # it follows a new name
    client.post("/api/library/documents/remove", json={"name": "Bees.txt"})
    (folder / "Bees.txt").write_text("another file with the same name")
    assert of("Bees.txt") == "obtained"  # and goes with the file
    js = client.get("/app.js").text
    assert ":8081/tag" in js and "ev.source !== f.contentWindow || ev.origin !== origin || typeof ev.data?.tag" in js


def test_avatar_waves_are_one_page_wide_picture(client):
    page, js, css = client.get("/").text, client.get("/waves.js"), client.get("/style.css").text
    assert page.index('src="/waves.js"') < page.index('src="/avatar.js"') and "av-glow\"" not in page
    assert js.status_code == 200 and "javascript" in js.headers["content-type"] and "prefers-reduced-motion" in js.text
    assert "#waves { position:fixed; inset:0; z-index:-1;" in css and "#av-talk::-webkit-scrollbar { display:none; }" in css
