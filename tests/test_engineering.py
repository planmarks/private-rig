import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, docs
from engineering import brain, jobs, main
from engineering import projects as pj

KEY = "e" * 40


@pytest.fixture(scope="module")
def e():
    import fake_ollama
    fake_ollama.MODELS.update({"qwen3.5:4b": 3_300_000_000, "big:8b": 4_800_000_000})  # other tests remove some
    old = (config.STATE / "auth.json").read_text() if (config.STATE / "auth.json").exists() else None
    auth.set_password("engineering test pw")
    t = TestClient(main.app, base_url="http://localhost:8083")
    t.headers["Authorization"] = "Bearer " + t.post("/api/login", json={"password": "engineering test pw"}).json()["token"]
    yield t
    if old:
        (config.STATE / "auth.json").write_text(old)


def wait(e, job):
    for _ in range(300):
        j = e.get("/api/job", params={"id": job}).json()
        if j["state"] in ("done", "failed"):
            return j
        time.sleep(0.05)
    raise AssertionError("the job did not finish")


def new(e, name, kind="device", text="A weather station with an ESP32 and a BME280 sensor, powered by USB-C."):
    r = e.post("/api/projects", json={"name": name, "kind": kind, "description": text})
    assert r.status_code == 200, r.text
    return name


def test_login_host_and_page(e):
    t = TestClient(main.app, base_url="http://localhost:8083")
    assert t.get("/api/projects").status_code == 401
    assert t.get("/api/projects", headers={"Authorization": e.headers["Authorization"], "Host": "evil.example"}).status_code == 403
    r = t.get("/")
    assert r.status_code == 200 and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert t.get("/../app/auth.py").status_code == 404
    assert e.post("/api/projects", content=b"{}", headers={"content-type": "text/plain"}).status_code == 415


def test_projects_files_and_paths(e):
    for bad in (".hidden", "a/b", "..", "", "x" * 121):
        assert e.post("/api/projects", json={"name": bad, "kind": "part"}).status_code in (400, 422), bad
    assert e.post("/api/projects", json={"name": "P", "kind": "rocket"}).status_code == 400
    new(e, "Bracket", "part", "An L bracket")
    assert e.post("/api/projects", json={"name": "Bracket", "kind": "part"}).status_code == 400  # taken
    assert [p["name"] for p in e.get("/api/projects").json()["projects"]] == ["Bracket"]
    h = e.post("/api/file/new", json={"project": "Bracket", "path": "notes/ideas.md"}).json()["hash"]
    assert e.post("/api/file/save", json={"project": "Bracket", "path": "notes/ideas.md", "text": "one", "hash": h}).status_code == 200
    assert e.post("/api/file/save", json={"project": "Bracket", "path": "notes/ideas.md", "text": "two", "hash": h}).status_code == 400  # changed since
    for bad in ("../x.md", ".eng/project.json", "/etc/passwd", "a//b.md", "notes/../../x.md", "C:\\x.md"):
        assert e.get("/api/file", params={"project": "Bracket", "path": bad}).status_code == 400, bad
        assert e.post("/api/file/save", json={"project": "Bracket", "path": bad, "text": "x"}).status_code == 400, bad
    assert e.post("/api/file/save", json={"project": "Bracket", "path": "run.sh", "text": "x"}).status_code == 400  # text kinds only
    files = {f["path"] for f in e.get("/api/project", params={"name": "Bracket"}).json()["files"]}
    assert files == {"notes", "notes/ideas.md", "sources"}  # .eng stays out of sight
    assert e.post("/api/upload", params={"project": "Bracket", "name": "evil.exe"}, content=b"x").status_code == 400
    assert e.post("/api/upload", params={"project": "Bracket", "name": "../x.txt"}, content=b"x").status_code == 400

    # deleted projects can come back, or go for good
    i = e.post("/api/projects/delete", json={"name": "Bracket"}).json()["id"]
    assert not e.get("/api/projects").json()["projects"] and e.get("/api/deleted").json()[0]["name"] == "Bracket"
    assert e.post("/api/deleted/restore", json={"id": i}).json()["name"] == "Bracket"
    i = e.post("/api/projects/delete", json={"name": "Bracket"}).json()["id"]
    assert e.post("/api/deleted/purge", json={"id": "../" + i}).status_code == 400
    e.post("/api/deleted/purge", json={"id": i})
    assert not e.get("/api/deleted").json() and not (pj.root() / "Bracket").exists()


def test_sources_documentation_and_chat(e):
    name = new(e, "Weather station")
    assert e.post("/api/upload", params={"project": name, "name": "spec.txt"}, content=b"The station must run 2 years on batteries.").json()["path"] == "sources/spec.txt"
    assert e.post("/api/upload", params={"project": name, "name": "spec.txt"}, content=b"again").json()["path"] == "sources/spec (2).txt"
    e.post("/api/upload", params={"project": name, "name": "board.png"}, content=b"\x89PNG fake")
    r = wait(e, e.post("/api/read", json={"project": name}).json()["job"])
    assert r["state"] == "done" and r["result"] == {"read": 2, "pictures_waiting": 1}  # no picture model chosen yet
    assert "2 years" in e.get("/api/file", params={"project": name, "path": "sources/spec.txt"}).json()["text"]
    brain.save_settings(models={"vision": "big:8b"})
    r = wait(e, e.post("/api/read", json={"project": name}).json()["job"])
    assert r["result"]["read"] == 1 and "Picture description" in e.get("/api/file", params={"project": name, "path": "sources/board.png"}).json()["text"]

    r = wait(e, e.post("/api/docs", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    want = ["README.md", "TECHNICAL.md", "ROADMAP.md", "BOM.csv", "TESTING.md", "OPEN_QUESTIONS.md", "ELECTRONICS.md", "FIRMWARE.md", "CLAUDE.md"]
    assert r["result"]["written"] == want
    bom = (pj.root() / name / "BOM.csv").read_text(encoding="utf-8")
    assert bom.splitlines()[0].startswith("Item,Qty") and "ESP32-S3 module,1,8 MB flash" in bom
    assert "'=HYPERLINK(1)" in bom and len(bom.splitlines()) == 3  # a formula is defused; an empty row is left out
    claude = (pj.root() / name / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`BOM.csv`: bill of materials" in claude and "`sources/spec.txt`" in claude

    # what a person changed is kept the next time
    (pj.root() / name / "README.md").write_text("# Mine\n", encoding="utf-8")
    assert e.get("/api/project", params={"name": name}).json()["hand"] == ["README.md"]
    r = wait(e, e.post("/api/docs", json={"project": name, "only": ["README.md", "ROADMAP.md"]}).json()["job"])
    assert r["result"] == {"written": ["ROADMAP.md"], "kept": ["README.md"]}
    assert (pj.root() / name / "README.md").read_text(encoding="utf-8") == "# Mine\n"
    assert list((pj.root() / name / pj.META / "versions" / "ROADMAP.md").iterdir())  # the earlier one is kept

    # the AI's change to a file is only a proposal
    r = wait(e, e.post("/api/rewrite", json={"project": name, "path": "ROADMAP.md", "instruction": "add a phase"}).json()["job"])
    assert r["state"] == "done" and r["result"]["text"] and r["result"]["hash"]

    # chat: the project's files and the Library
    (config.LIBRARY / "documents").mkdir(parents=True, exist_ok=True)
    (config.LIBRARY / "documents" / "BME280 notes.txt").write_text("The BME280 sensor measures pressure, humidity and temperature.", encoding="utf-8")
    docs.scan()
    r = wait(e, e.post("/api/chat", json={"project": name, "q": "What does the BME280 sensor measure?"}).json()["job"])
    assert r["state"] == "done" and r["result"]["text"]
    labels = [s["label"] for s in r["result"]["sources"]]
    assert any(x.startswith("Library: BME280 notes") for x in labels) and any(x.startswith("sources/") or x.endswith(".md") for x in labels)
    assert [t["q"] for t in e.get("/api/chat", params={"project": name}).json()] == ["What does the BME280 sensor measure?"]
    brain.save_settings(library=False)
    assert not brain.library("BME280 sensor")
    brain.save_settings(library=True, models={})
    e.post("/api/chat/clear", json={"project": name})
    assert e.get("/api/chat", params={"project": name}).json() == []
    assert e.post("/api/projects/delete", json={"name": name}).status_code == 200


def test_settings_and_downloads(e):
    s = e.get("/api/settings").json()
    assert set(s["tasks"]) == {"chat", "docs", "vision", "code"} and {m["name"] for m in s["available"]} >= {"qwen3.5:4b"}
    assert s["chosen"]["chat"] == "qwen3.5:4b" and s["chosen"]["vision"] == ""
    assert e.post("/api/settings", json={"models": {"chat": "nope:1b"}}).status_code == 400
    assert e.post("/api/settings", json={"models": {"docs": "big:8b"}}).json()["models"] == {"docs": "big:8b"}
    assert e.post("/api/settings", json={"context": 5000}).status_code == 400
    assert e.post("/api/settings", json={"space": ["documents", "me", "business"]}).json()["space"] == ["documents"]
    j = wait(e, e.post("/api/pull", json={"name": "hf.co/someone/tiny-GGUF:Q4_K_M"}).json()["job"])
    assert j["state"] == "done" and "hf.co/someone/tiny-GGUF:Q4_K_M" in {m["name"] for m in e.get("/api/settings").json()["available"]}
    assert wait(e, e.post("/api/pull", json={"name": "bad name; rm"}).json()["job"])["state"] == "failed"
    brain.save_settings(models={}, space=["documents", "projects", "work"])


def test_my_space_hands_over_only_allowed_folders(monkeypatch, tmp_path):
    from test_private import c as _c  # noqa: F401
    from private import files, store
    from private import main as space
    monkeypatch.setenv("LOCALAI_ENGINEERING_KEY", KEY)
    for d, text in (("documents", "Gearbox ratio is 1:20 for the winch."), ("me", "Gearbox secret about me."), ("work", "Gearbox drawing notes.")):
        (files.ROOT / d).mkdir(parents=True, exist_ok=True)
        (files.ROOT / d / "gear.md").write_text(text, encoding="utf-8")
    store.setup()
    store.scan()
    s = TestClient(space.app, base_url="http://127.0.0.1:8081")
    assert s.post("/api/engineering/find", json={"q": "gearbox", "folders": ["documents"]}).status_code == 403
    assert s.post("/api/engineering/find", json={"q": "gearbox", "folders": ["documents"]}, headers={"x-engineering-key": "x" * 40}).status_code == 403
    got = s.post("/api/engineering/find", json={"q": "gearbox", "folders": ["documents", "me", "work"]}, headers={"x-engineering-key": KEY}).json()
    assert {x["path"] for x in got} == {"documents/gear.md", "work/gear.md"}  # never About me
    assert s.post("/api/engineering/find", json={"q": "gearbox", "folders": ["me"]}, headers={"x-engineering-key": KEY}).json() == []

    # Engineering's side: the folders from its Settings, through the key
    sent = []

    def post(url, json, headers, timeout, trust_env):
        sent.append(json)
        return s.post("/api/engineering/find", json=json, headers=headers)
    monkeypatch.setattr(brain.httpx, "post", post)
    brain.save_settings(space=["documents"])
    got = brain.my_space("gearbox ratio")
    assert [x[0] for x in got] == ["My Space: documents/gear.md"] and sent == [{"q": "gearbox ratio", "folders": ["documents"]}]
    brain.save_settings(space=[])
    assert brain.my_space("gearbox") == [] and len(sent) == 1  # nothing is asked when no folder is allowed
    brain.save_settings(space=["documents", "projects", "work"])
