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
    assert r["result"]["written"] == want and r["result"]["skipped"] == ["SOFTWARE.md", "MECHANICAL.md", "SAFETY.md"]
    p = e.get("/api/project", params={"name": name}).json()["plan"]
    assert not p["stale"] and {x["name"]: x["by"] for x in p["docs"]}["SOFTWARE.md"] == "ai"  # left out by the model: usual for the kind
    bom = (pj.root() / name / "BOM.csv").read_text(encoding="utf-8")
    assert bom.splitlines()[0].startswith("Item,Qty") and "ESP32-S3 module,1,8 MB flash" in bom
    assert "'=HYPERLINK(1)" in bom and len(bom.splitlines()) == 3  # a formula is defused; an empty row is left out
    claude = (pj.root() / name / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`BOM.csv`: bill of materials" in claude and "`sources/spec.txt`" in claude

    # what a person changed is kept the next time
    (pj.root() / name / "README.md").write_text("# Mine\n", encoding="utf-8")
    assert e.get("/api/project", params={"name": name}).json()["hand"] == ["README.md"]
    r = wait(e, e.post("/api/docs", json={"project": name, "only": ["README.md", "ROADMAP.md"]}).json()["job"])
    assert r["result"] == {"written": ["ROADMAP.md"], "kept": ["README.md"], "skipped": []}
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


def test_documents_are_planned_first(e):
    name = new(e, "Charger", "device", "LiPo battery charging module with a TP4056 and USB-C input. No microcontroller.")
    p = e.get("/api/project", params={"name": name}).json()
    assert p["plan"]["stale"] and "FIRMWARE.md" not in p["docs"] and "ELECTRONICS.md" in p["docs"]  # the usual, until decided
    r = wait(e, e.post("/api/plan", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    need = {x["name"]: x["needed"] for x in r["result"]["docs"]}
    assert need == {"ELECTRONICS.md": True, "FIRMWARE.md": False, "SOFTWARE.md": False, "MECHANICAL.md": False, "SAFETY.md": True}
    # the owner's own answer stays, also when the model decides again
    assert e.post("/api/project/plan", json={"name": name, "doc": "MECHANICAL.md", "needed": True}).status_code == 200
    assert e.post("/api/project/plan", json={"name": name, "doc": "../x.md", "needed": True}).status_code == 400
    e.post("/api/project/edit", json={"name": name, "kind": "device", "description": "LiPo charger, TP4056. Now with a fuel gauge."})
    assert e.get("/api/project", params={"name": name}).json()["plan"]["stale"]  # the description changed
    r = wait(e, e.post("/api/docs", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert "FIRMWARE.md" not in r["result"]["written"] and {"SAFETY.md", "MECHANICAL.md", "ELECTRONICS.md"} <= set(r["result"]["written"])
    assert not (pj.root() / name / "FIRMWARE.md").exists()
    assert r["result"]["skipped"] == ["FIRMWARE.md", "SOFTWARE.md"]
    e.post("/api/project/plan", json={"name": name, "doc": "MECHANICAL.md", "needed": None})  # back to the model's answer
    assert e.get("/api/project", params={"name": name}).json()["plan"]["stale"]
    e.post("/api/projects/delete", json={"name": name})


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


# ---------- KiCad (with the real kicad-cli when this computer has it)

from engineering import design  # noqa: E402
from engineering import kicad as kc  # noqa: E402
from engineering import sexpr  # noqa: E402

KICAD = pytest.mark.skipif(not kc.status()["installed"], reason="KiCad is not installed here")


def test_sexpr_round_trip():
    text = '(kicad_sch (version 20250114) (title_block (title "A \\"quoted\\" name\\nline")) (x 1.27 -2) (y) b)'
    node = sexpr.parse(text)
    assert node[2][1] == ["title", 'A "quoted" name\nline'] and isinstance(node[2][1][1], sexpr.Q) and node[-1] == "b"
    assert sexpr.parse(sexpr.dump(node)) == node
    for bad in ("(a (b)", "(a))", ""):
        with pytest.raises(ValueError):
            sexpr.parse(bad)


def test_kicad_without_kicad(e, monkeypatch):
    name = new(e, "No KiCad")
    monkeypatch.setitem(kc._seen, "s", {"installed": False, "version": "", "board": False, "symbols": 0, "footprints": 0})
    v = e.get("/api/kicad", params={"project": name}).json()
    assert v["status"]["installed"] is False and v["files"] is None
    r = e.post("/api/kicad/start", json={"project": name})
    assert r.status_code == 503 and "install.sh --kicad" in r.json()["detail"]
    e.post("/api/projects/delete", json={"name": name})


@KICAD
def test_kicad_schematic_board_and_checks(e):
    name = new(e, "Charger board", "device", "LiPo charger with an MCP73831.")
    assert e.post("/api/kicad/start", json={"project": name}).status_code == 200
    assert e.post("/api/kicad/start", json={"project": name}).status_code == 400  # one KiCad project each
    v = e.get("/api/kicad", params={"project": name}).json()
    assert v["files"]["sch"] == "kicad/Charger_board.kicad_sch" and v["parts"] == [] and v["changes"] == []
    if not v["library"]:
        assert wait(e, e.post("/api/kicad/library", json={}).json()["job"])["state"] == "done"
    got = e.get("/api/kicad/search", params={"q": "MCP73831"}).json()
    assert got[0]["lib_id"].startswith("Battery_Management:MCP73831") and got[0]["footprints"]
    assert e.get("/api/kicad/search", params={"q": "resistor"}).json()[1]["footprints"][0] == "Resistor_SMD:R_0805_2012Metric"
    assert "Package_TO_SOT_SMD:SOT-23-5" == e.get("/api/kicad/search", params={"q": "SOT-23-5", "kind": "footprints"}).json()[0]["footprint"]

    # the model proposes; only what KiCad's library has gets through
    r = wait(e, e.post("/api/kicad/draft", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    p = r["result"]
    assert "Made_Up:Part" in " ".join(p["problems"]) and "No_Such:Footprint" in " ".join(p["problems"])
    assert not any(s.get("lib_id") == "Made_Up:Part" for s in p["steps"]) and len([s for s in p["steps"] if s["do"] == "connect"]) == 4
    assert e.get("/api/kicad", params={"project": name}).json()["proposal"]["notes"] == "Check the charge current."
    r = wait(e, e.post("/api/kicad/apply", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert "added U1 (MCP73831)" in r["result"]["done"] and "U1 has no pin bad pin." not in r["result"]["problems"]
    assert r["result"]["erc"]["problems"]  # KiCad's own check ran (STAT is left open, for one)
    v = e.get("/api/kicad", params={"project": name}).json()
    nets = {n["name"]: sorted(f"{a}:{b}" for a, b, _ in n["nodes"]) for n in v["nets"]}
    assert nets["GND"] == ["C1:2", "R1:2", "U1:2"] and nets["PROG"] == ["R1:1", "U1:5"] and nets["VBUS"] == ["C1:1", "U1:4"]
    assert nets["VBAT"] == ["U1:3"] and v["proposal"] is None and v["changes"] == []
    assert {x["ref"]: x["footprint"] for x in v["parts"]}["C1"] == ""  # the made-up footprint was left out

    # a change by hand in KiCad is noticed
    sch = pj.root() / name / "kicad" / "Charger_board.kicad_sch"
    sch.write_text(sch.read_text(encoding="utf-8").replace('"2k"', '"4k7"'), encoding="utf-8")
    assert "R1 value: 2k → 4k7" in e.get("/api/kicad", params={"project": name}).json()["changes"]
    assert "R1 value: 2k → 4k7" in kc.summary(name)
    # an edit from the page, then undo
    r = e.post("/api/kicad/edit", json={"project": name, "steps": [{"do": "set", "ref": "C1", "field": "footprint", "to": "Capacitor_SMD:C_0805_2012Metric"}]})
    assert r.status_code == 200 and r.json()["done"] == ["C1 footprint = Capacitor_SMD:C_0805_2012Metric"]
    assert e.get("/api/kicad", params={"project": name}).json()["changes"] == []
    assert e.post("/api/kicad/undo", json={"project": name}).status_code == 200
    assert {x["ref"]: x["footprint"] for x in e.get("/api/kicad", params={"project": name}).json()["parts"]}["C1"] == ""
    e.post("/api/kicad/edit", json={"project": name, "steps": [{"do": "set", "ref": "C1", "field": "footprint", "to": "Capacitor_SMD:C_0805_2012Metric"}]})
    # a file KiCad cannot load is never left behind
    s = kc.Sheet(name)
    s.node.append(["symbol", ["lib_id", sexpr.Q("x")], ["at", "nonsense"]])
    s.done.append("broken")
    with pytest.raises(Exception):
        s.save()
    assert "R1" in sch.read_text(encoding="utf-8") and "nonsense" not in sch.read_text(encoding="utf-8")
    # open in KiCad: no changes
    lock = sch.parent / "~Charger_board.kicad_sch.lck"
    lock.write_text("{}")
    assert e.post("/api/kicad/edit", json={"project": name, "steps": [{"do": "remove", "ref": "C1"}]}).status_code == 400
    lock.unlink()

    # the board, its check, and the files for ordering it
    if kc.status()["board"]:
        r = wait(e, e.post("/api/kicad/board", json={"project": name}).json()["job"])
        assert r["state"] == "done", r["error"]
        assert sorted(r["result"]["added"]) == ["C1", "R1", "U1"] and r["result"]["outline"]
        assert r["result"]["drc"]["unrouted"] > 0 and not [x for x in r["result"]["drc"]["parity"] if x["severity"] == "error"]
        b = e.get("/api/kicad", params={"project": name}).json()["board"]
        assert len(b["footprints"]) == 3 and b["size"]
    r = wait(e, e.post("/api/kicad/outputs", json={"project": name}).json()["job"])
    assert r["state"] == "done" and "kicad/out/Charger_board-schematic.pdf" in r["result"]["made"]
    assert (pj.root() / name / "kicad" / "out" / "Charger_board-bom.csv").read_text(encoding="utf-8").count("MCP73831") == 1
    svg = e.get("/api/kicad/preview", params={"project": name})
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg") and b"<svg" in svg.content[:500]
    # the chat sees KiCad's state
    assert any(label == "KiCad schematic and board" and "MCP73831" in text for label, text in brain.project_texts(name))
    e.post("/api/projects/delete", json={"name": name})


def test_datasheet_through_the_helper(e, monkeypatch):
    name = new(e, "Sheets")
    sent = []

    class R:
        status_code, content = 200, b"%PDF-1.4 not really"

    def post(url, json, headers, timeout, trust_env):
        sent.append((url, json))
        return R()
    monkeypatch.setattr(design.httpx, "post", post)
    monkeypatch.setattr(pj, "read_document", lambda project, path: None)
    r = wait(e, e.post("/api/kicad/datasheet", json={"project": name, "url": "https://example.com/ds.pdf", "name": "MCP73831 / rev g"}).json()["job"])
    assert r["state"] == "done" and r["result"]["path"] == "sources/datasheets/MCP73831_rev_g.pdf"
    assert sent == [(design.CHECK + "/datasheet", {"url": "https://example.com/ds.pdf"})]
    R.content = b"<html>"
    r = wait(e, e.post("/api/kicad/datasheet", json={"project": name, "url": "https://example.com/x", "name": "x"}).json()["job"])
    assert r["state"] == "failed" and "did not give a PDF" in r["error"]
    assert wait(e, e.post("/api/kicad/datasheet", json={"project": name, "url": "file:///etc/passwd"}).json()["job"])["state"] == "failed"
    e.post("/api/projects/delete", json={"name": name})


def test_check_helper_gives_only_pdfs(monkeypatch):
    from app import check
    from app.netguard import FetchError
    monkeypatch.setenv("LOCALAI_CHECK_KEY", "c" * 40)
    got = {"data": b"%PDF-1.7 sheet"}

    def fetch(url, **kw):
        assert "application/pdf" in kw["kinds"] and kw["max_bytes"] <= 40_000_000
        if "fail" in url:
            raise FetchError("Not found")
        return got["data"], url
    monkeypatch.setattr(check, "fetch", fetch)
    h = TestClient(check.app, base_url="http://127.0.0.1:8082")
    assert h.post("/datasheet", json={"url": "https://example.com/a.pdf"}).status_code == 403  # no key
    k = {"x-check-key": "c" * 40}
    r = h.post("/datasheet", json={"url": "https://example.com/a.pdf"}, headers=k)
    assert r.status_code == 200 and r.content == b"%PDF-1.7 sheet"
    assert h.post("/datasheet", json={"url": "https://example.com/fail.pdf"}, headers=k).status_code == 502
    got["data"] = b"<html>a page</html>"
    assert h.post("/datasheet", json={"url": "https://example.com/b"}, headers=k).status_code == 415
