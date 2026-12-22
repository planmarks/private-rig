import json
import os
import re
import shutil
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
    for _ in range(1500):  # indexing KiCad's library takes about half a minute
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
    # a file cut off at the length limit is continued; thinking aloud is written again; a dangerous test is made safe
    assert (pj.root() / name / "ELECTRONICS.md").read_text(encoding="utf-8") == "The first part of the electronics and the second part, with the power budget.\n"
    assert "Wait" not in (pj.root() / name / "OPEN_QUESTIONS.md").read_text(encoding="utf-8")
    testing = (pj.root() / name / "TESTING.md").read_text(encoding="utf-8")
    assert "Short the battery terminals" not in testing and "bench supply" in testing and "Safety review" in testing
    assert r["result"]["cut"] == [] and r["result"]["untidy"] == [] and r["result"]["safety"] == {"TESTING.md": {"found": 1, "left": 0}}

    # what a person changed is kept the next time
    (pj.root() / name / "README.md").write_text("# Mine\n", encoding="utf-8")
    assert e.get("/api/project", params={"name": name}).json()["hand"] == ["README.md"]
    r = wait(e, e.post("/api/docs", json={"project": name, "only": ["README.md", "ROADMAP.md"]}).json()["job"])
    assert {k: r["result"][k] for k in ("written", "kept", "skipped")} == {"written": ["ROADMAP.md"], "kept": ["README.md"], "skipped": []}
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


TP = """TP4056 1A Standalone Linear Li-ion Battery Charger
Features: programmable charge current up to 1000mA. The TP4056 is a complete constant-current/constant-voltage linear charger.
Absolute Maximum Ratings
Input supply voltage (VCC) -0.3V to 8V
RPROG (k) | IBAT (mA)
| 1.2 | 1000 |
| 2 | 580 |
PROG (Pin 2): Charge current program. The TP4056 TP4056 TP4056.
Pin Functions: TEMP (Pin 1), PROG (Pin 2), GND (Pin 3), VCC (Pin 4), BAT (Pin 5), STDBY (Pin 6), CHRG (Pin 7), CE (Pin 8).
If the battery temperature is not monitored, connect TEMP to GND."""


def test_datasheet_shelf(e, monkeypatch):
    import shutil

    from engineering import datasheets as ds
    real = docs.read_parts
    monkeypatch.setattr(docs, "read_parts", lambda path, kind: real(path, kind) if kind != "pdf" else (
        [("page 1", TP if "TP4056" in str(path) else "MCP73831 Charge Management Controller. MCP73831 MCP73831")], "ready"))
    assert e.post("/api/projects", json={"name": "Datasheets", "kind": "part"}).status_code == 400  # the shelf's name
    up = lambda n, data: e.post("/api/datasheets/upload", params={"name": n}, content=data)  # noqa: E731
    assert up("TP4056.pdf", b"%PDF-1.4 a").json()["path"] == "TP4056.pdf"
    assert up("notes.pdf", b"<html>").status_code == 415 and up("x.txt", b"%PDF").status_code == 400
    assert up("../x.pdf", b"%PDF").status_code == 400 and not list(ds.folder().glob(".up-*"))
    (ds.folder() / "power").mkdir()
    (ds.folder() / "power" / "MCP73831.pdf").write_bytes(b"%PDF-1.4 b")  # copied in by hand
    assert e.get("/api/datasheets").json()["unread"] == 2
    assert wait(e, e.post("/api/datasheets/read", json={}).json()["job"])["result"] == {"read": 2}
    got = e.get("/api/datasheets").json()
    assert [(x["path"], x["names"]) for x in got["list"]] == [("power/MCP73831.pdf", ["MCP73831"]), ("TP4056.pdf", ["TP4056"])]
    assert [x["path"] for x in e.get("/api/datasheets", params={"q": "li-ion charger tp4056"}).json()["list"]] == ["TP4056.pdf"]

    # a library passage about something else is dropped; the AI picks the shelf part; only checked facts are kept
    (config.LIBRARY / "documents").mkdir(parents=True, exist_ok=True)
    (config.LIBRARY / "documents" / "Free energy.txt").write_text("Free energy: charge a small LiPo charger from phone lines "
                                                                  "and spark plugs.", encoding="utf-8")
    docs.scan()
    name = new(e, "Small charger", "device", "Small LiPo charger, USB powered.")
    r = wait(e, e.post("/api/docs", json={"project": name}).json()["job"])
    assert r["state"] == "done", r["error"]
    refs = r["result"]["references"]
    assert refs["found"] >= 1 and refs["found"] - refs["kept"] >= 1 and r["result"]["sheets"] == ["Datasheets/TP4056.pdf"]
    f = e.get("/api/datasheets/facts", params={"path": "TP4056.pdf"}).json()["facts"]
    assert [(x["name"], x["value"]) for x in f["facts"]] == [("Input voltage, absolute maximum", "8 V"),
                                                             ("Charge current with RPROG 1.2k", "1000 mA")]
    assert f["dropped"] == 3 and len(f["pins"]) == 8 and "SW" not in [p["name"] for p in f["pins"]]  # made up, wrong number, no quote
    assert "Datasheets/TP4056.pdf" in (pj.root() / name / "CLAUDE.md").read_text(encoding="utf-8")
    assert e.get("/api/project", params={"name": name}).json()["sheets"] == [
        {"path": "Datasheets/TP4056.pdf", "why": "The AI picked it for this project", "shelf": True, "rel": "TP4056.pdf"}]
    assert e.post("/api/project/sheet", json={"project": name, "path": "TP4056.pdf", "use": False}).status_code == 200
    assert e.post("/api/project/sheet", json={"project": name, "path": "power/MCP73831.pdf", "use": True}).status_code == 200
    assert e.post("/api/project/sheet", json={"project": name, "path": "../../x.pdf", "use": True}).status_code == 400
    assert [x["path"] for x in e.get("/api/project", params={"name": name}).json()["sheets"]] == ["Datasheets/power/MCP73831.pdf"]
    assert ds.unchecked(["Uses a TP4056-42 and a BQ24075, an MCP73831T and an LM317, IEC62368 and USB2"], ds.used(name), name) == \
        ["TP4056-42", "BQ24075", "LM317"]
    assert e.get("/api/datasheets/file", params={"path": "../engineering/x.pdf"}).status_code == 400
    assert e.get("/api/datasheets/file", params={"path": "TP4056.pdf"}).content == b"%PDF-1.4 a"
    assert e.post("/api/datasheets/remove", json={"path": "TP4056.pdf"}).status_code == 200
    assert [x["path"] for x in e.get("/api/datasheets").json()["list"]] == ["power/MCP73831.pdf"]
    assert ds.found("Input supply voltage VCC -0.3 V to 8 V", "Input supply voltage (VCC) ... -0.3V to 8V") is False  # 0.3v is one word
    assert ds.found("supply voltage (VCC) -0.3V to 8V", "Input supply\nvoltage (VCC)   -0.3V to 8V") is True
    e.post("/api/projects/delete", json={"name": name})
    (config.LIBRARY / "documents" / "Free energy.txt").unlink()
    docs.scan()
    shutil.rmtree(ds.folder())


def test_settings_and_downloads(e):
    s = e.get("/api/settings").json()
    assert set(s["tasks"]) == {"chat", "docs", "vision", "code", "cad"} and {m["name"] for m in s["available"]} >= {"qwen3.5:4b"}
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
    got = e.get("/api/kicad", params={"project": name}).json()["proposal"]
    assert got["notes"] == "Check the charge current."
    assert [x["text"] for x in got["checks"] if x["level"] == "error"] == ["Net VBAT has only one pin (U1:3), so it connects nothing."]
    assert wait(e, e.post("/api/kicad/apply", json={"project": name}).json()["job"])["state"] == "failed"
    r = wait(e, e.post("/api/kicad/apply", json={"project": name, "anyway": True}).json()["job"])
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
    monkeypatch.setattr(docs, "read_parts", lambda path, kind: ([], "empty"))
    r = wait(e, e.post("/api/kicad/datasheet", json={"project": name, "url": "https://example.com/ds.pdf", "name": "MCP73831 / rev g"}).json()["job"])
    assert r["state"] == "done" and r["result"]["path"] == "Datasheets/MCP73831_rev_g.pdf"  # onto the shared shelf
    assert [x["why"] for x in e.get("/api/project", params={"name": name}).json()["sheets"]] == ["You chose it"]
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


LEGACY = """EESchema-LIBRARY Version 2.4
#encoding utf-8
DEF OLDRES R 0 0 N Y 1 F N
F0 "R" 80 0 50 V V C CNN
F1 "OLDRES" 0 0 50 V V C CNN
F2 "MyLib:SOT-23-5_custom" -70 0 50 V I C CNN
F3 "" 0 0 50 H I C CNN
DRAW
S -40 -100 40 100 0 1 10 N
X ~ 1 0 150 50 D 50 50 1 1 P
X ~ 2 0 -150 50 U 50 50 1 1 P
ENDDRAW
ENDDEF
#End Library
"""


@KICAD
def test_parts_from_a_zip_lcsc_and_a_datasheet(e, monkeypatch):
    import io
    import shutil
    import zipfile

    import easyeda_sample

    from engineering import datasheets as ds
    from engineering import parts
    assert e.post("/api/projects", json={"name": "Libraries", "kind": "part"}).status_code == 400  # the shelf's name
    if not kc.library_ready():
        kc.build_library()

    # 3: a zip as SnapMagic or Mouser give it: a symbol (new and old format), a footprint and its 3D model
    node = sexpr.parse((kc.symbol_dir() / "Battery_Management.kicad_sym").read_text(encoding="utf-8"))
    one = kc._flatten(node, "MCP73831-2-OT")
    sexpr.set_prop(one, "Footprint", "MyLib:SOT-23-5_custom")
    fp = (kc.footprint_dir() / "Package_TO_SOT_SMD.pretty" / "SOT-23-5.kicad_mod").read_text(encoding="utf-8")
    fp = re.sub(r'\(model "[^"]*"', '(model "C:/Users/someone/3D/SOT-23-5_custom.step"', fp.replace('(footprint "SOT-23-5"', '(footprint "SOT-23-5_custom"', 1))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("KiCad/MCP.kicad_sym", sexpr.dump(["kicad_symbol_lib", ["version", "20211014"], ["generator", sexpr.Q("x")], one]))
        z.writestr("KiCad/OLD.lib", LEGACY)
        z.writestr("KiCad/SOT-23-5_custom.kicad_mod", fp)
        z.writestr("3D/SOT-23-5_custom.step", "ISO-10303-21; not a real model")
        z.writestr("../../../outside.kicad_mod", '(footprint "outside" (layer "F.Cu"))')
    up = lambda n, data: e.post("/api/parts/upload", params={"name": n}, content=data)  # noqa: E731
    assert up("part.pdf", b"x").status_code == 400
    r = wait(e, up("LIB_MCP73831.zip", b.getvalue()).json()["job"])
    assert r["state"] == "done", r["error"]
    got = {p["lib_id"]: p for p in r["result"]["parts"]}
    assert set(got) == {"Local_Imported:MCP73831-2-OT", "Local_Imported:OLDRES"} and got["Local_Imported:MCP73831-2-OT"]["ok"]
    assert "Local_Imported:SOT-23-5_custom" in r["result"]["footprints"]
    pretty = kc.extra_dir() / "Local_Imported.pretty"
    assert "${KIPRJMOD}/../../Libraries/Local_Imported.3dshapes/SOT-23-5_custom.step" in (pretty / "SOT-23-5_custom.kicad_mod").read_text(encoding="utf-8")
    assert not (pj.root().parent / "outside.kicad_mod").exists() and not list(config.STATE.glob("parts-*.zip"))
    assert "Pin 3 (VBAT)" not in " ".join(got["Local_Imported:OLDRES"]["problems"])  # two pins, five pads: those are flagged
    assert any("Pad 3" in x for x in got["Local_Imported:OLDRES"]["problems"])
    assert wait(e, up("broken.zip", b"PK not a zip").json()["job"])["error"] == "That is not a zip file."

    # 2: LCSC, through the helper (here a stand-in for it), turned into KiCad files here
    asked = []
    monkeypatch.setattr(parts, "fetch_lcsc", lambda code: asked.append(code) or easyeda_sample.CAD)
    r = wait(e, e.post("/api/parts/lcsc", json={"code": "c25804"}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert asked == ["C25804"] and r["result"]["parts"][0]["lib_id"] == "Local_LCSC:0603WAF1002T5E" and r["result"]["parts"][0]["ok"]
    sym = kc.library_symbol("Local_LCSC:0603WAF1002T5E")
    assert sexpr.prop(sym, "Footprint") == "Local_LCSC:R0603" and sexpr.prop(sym, "LCSC") == "C25804"
    assert wait(e, e.post("/api/parts/lcsc", json={"code": "http://evil"}).json()["job"])["state"] == "failed"
    assert e.get("/api/kicad/search", params={"q": "0603WAF1002T5E"}).json()[0]["lib_id"] == "Local_LCSC:0603WAF1002T5E"

    # 1: the AI draws a symbol from a shelf datasheet's checked pins, with one of KiCad's footprints
    real = docs.read_parts
    monkeypatch.setattr(docs, "read_parts", lambda path, kind: real(path, kind) if kind != "pdf" else ([("page 1", TP)], "ready"))
    ds.folder().mkdir(parents=True, exist_ok=True)
    (ds.folder() / "TP4056.pdf").write_bytes(b"%PDF-1.4 tp")
    r = wait(e, e.post("/api/parts/draw", json={"path": "TP4056.pdf"}).json()["job"])
    assert r["state"] == "done", r["error"]
    p = r["result"]["parts"][0]
    assert p["lib_id"] == "Local_AI:TP4056" and p["datasheet"] == "Datasheets/TP4056.pdf"
    assert r["result"]["footprints"][0].startswith("Package_SO:SOIC-8-1EP") and r["result"]["package"] == "ESOP-8"
    assert p["problems"] == [x for x in p["problems"] if x.startswith("Pad 9 ")] and len(p["problems"]) == 1  # the exposed pad
    assert sorted(x["number"] for x in kc.pins_of(kc.library_symbol("Local_AI:TP4056"))) == list("12345678")

    # used in a project: KiCad's own tables learn the libraries, and the board gets the footprint
    name = new(e, "LCSC board", "device", "A resistor from LCSC.")
    e.post("/api/kicad/start", json={"project": name})
    r = e.post("/api/kicad/edit", json={"project": name, "steps": [{"do": "add", "lib_id": "Local_LCSC:0603WAF1002T5E"}]}).json()
    assert r["done"] and not r["problems"]
    k = pj.root() / name / "kicad"
    assert '"${KIPRJMOD}/../../Libraries/Local_LCSC.kicad_sym"' in (k / "sym-lib-table").read_text(encoding="utf-8")
    assert '"${KIPRJMOD}/../../Libraries/Local_LCSC.pretty"' in (k / "fp-lib-table").read_text(encoding="utf-8")
    if kc.status()["board"]:
        r = wait(e, e.post("/api/kicad/board", json={"project": name}).json()["job"])
        assert r["state"] == "done", r["error"]
        assert "Local_LCSC:R0603" in (k / "LCSC_board.kicad_pcb").read_text(encoding="utf-8")

    listed = e.get("/api/parts").json()
    assert {x["lib_id"] for x in listed["list"]} >= {"Local_AI:TP4056", "Local_LCSC:0603WAF1002T5E", "Local_Imported:OLDRES"}
    assert [s["pins"] for s in listed["sheets"] if s["path"] == "TP4056.pdf"] == [8]
    assert e.post("/api/parts/check", json={"lib_id": "Battery_Management:TP4056-42-ESOP8"}).status_code == 400
    assert e.post("/api/parts/remove", json={"lib_id": "Local_Imported:OLDRES"}).status_code == 200
    assert e.post("/api/parts/remove", json={"lib_id": "Local_Imported:OLDRES"}).status_code == 400
    assert not e.get("/api/kicad/search", params={"q": "OLDRES"}).json()
    e.post("/api/projects/delete", json={"name": name})
    shutil.rmtree(kc.extra_dir())
    shutil.rmtree(ds.folder())
    kc.index_libs(list(parts.SOURCES))
    parts._registry_file().unlink()


@KICAD
def test_circuit_checks_catch_shorts_and_open_pins(e, monkeypatch):
    """The proposal a 9B model made for a TP4056 charger: an inductor and a diode across the battery, open inputs,
    one-pin nets, values that list choices. A correct TP4056 circuit must pass clean."""
    from engineering import circuit, design
    from engineering import datasheets as ds
    if not kc.library_ready():
        kc.build_library()
    real = docs.read_parts
    monkeypatch.setattr(docs, "read_parts", lambda path, kind: real(path, kind) if kind != "pdf" else ([("page 1", TP)], "ready"))
    ds.folder().mkdir(parents=True, exist_ok=True)
    (ds.folder() / "TP4056.pdf").write_bytes(b"%PDF-1.4 tp, for the circuit checks")
    ds.read_new()

    def add(ref, lib, val, fp=""):
        return {"do": "add", "ref": ref, "lib_id": lib, "value": val, "footprint": fp}

    def net(name, *pins):
        return {"do": "connect", "net": name, "pins": list(pins)}
    bad = [add("U1", "Battery_Management:TP4056-42-ESOP8", "Standard package (SOT-23-5 or MSOP-8)"),
           add("R1", "Device:R", "30.1kΩ ±1%", "Resistor_SMD:R_0805_2012Metric"), add("C1", "Device:C", "10µF"),
           add("C2", "Device:C", "10µF"), add("L1", "Device:L", "4.7µH, Sat>1.5A"), add("D1", "Device:D_Schottky", "SS34 (or SS14)"),
           add("R2", "Device:R", "150Ω"), add("R3", "Device:R", "0R"), add("C3", "Device:C", "100n", "Resistor_SMD:R_0805_2012Metric"),
           net("VBUS", "U1:4", "C1:1"), net("GND", "U1:3", "C1:2", "R1:2", "L1:2", "D1:1", "R3:2"), net("BAT", "U1:5", "C2:1", "D1:2", "L1:1"),
           net("PROG", "U1:2", "R1:1"), net("CHRG", "U1:7", "R2:1"), net("LED_ANODE", "R2:2"), net("LED_CATHODE", "C2:2"),
           net("+5V", "R3:1", "C3:1"), net("GND", "C3:2")]
    name = new(e, "Charger check", "device", "TP4056 charger.")
    got = circuit.check_proposal(name, bad)
    text = "\n".join(f"{x['level']} {x['text']}" for x in got)
    for want in ("error L1 (4.7µH, Sat>1.5A) joins BAT straight to GND", "error D1 (SS34 (or SS14)) conducts from BAT to GND",
                 "error R3 (0R) joins +5V straight to GND", "error U1's value", "error D1's value",
                 "error U1 pin 8 (CE) is an input and is not connected", "error Net LED_ANODE has only one pin",
                 "warning U1 pin 9 (EPAD), the exposed pad", "Datasheets/TP4056.pdf says: “If the battery temperature is not "
                 "monitored, connect TEMP to GND.”"):
        assert want in text, (want, text)
    assert "C1" not in text and "C3" not in text  # a capacitor across a supply is fine
    good = [add("U1", "Battery_Management:TP4056-42-ESOP8", "TP4056"), add("R1", "Device:R", "1.2k"), add("C1", "Device:C", "10uF"),
            add("C2", "Device:C", "10uF"), add("R2", "Device:R", "1k"), add("D1", "Device:LED", "Red"), add("D3", "Device:D_Zener", "5V6"),
            add("J2", "Connector_Generic:Conn_01x02", "BATTERY"), add("F1", "Device:Fuse", "1A"),
            net("VBUS", "U1:4", "U1:8", "C1:1", "R2:1", "D3:K", "F1:2"), net("VUSB", "F1:1"),
            net("GND", "U1:3", "U1:9", "U1:1", "C1:2", "C2:2", "R1:2", "J2:2", "D3:A"),
            net("BAT", "U1:5", "C2:1", "J2:1"), net("PROG", "U1:2", "R1:1"), net("LED", "R2:2", "D1:A"), net("CHRG", "D1:K", "U1:7")]
    got = circuit.check_proposal(name, good)
    assert [x["text"] for x in got if x["level"] == "error"] == ["Net VUSB has only one pin (F1:1), so it connects nothing."]

    # applying: refused while there are errors, unless the person chooses to
    design.proposal_file(name).write_text(json.dumps({"request": "", "steps": bad, "readable": [], "notes": "", "problems": []}))
    r = wait(e, e.post("/api/kicad/apply", json={"project": name}).json()["job"])
    assert r["state"] == "failed" and r["error"].startswith("Not applied: the circuit checks found")
    assert design.proposal(name)["checks"]
    r = wait(e, e.post("/api/kicad/apply", json={"project": name, "anyway": True}).json()["job"])
    assert r["state"] == "done", r["error"]
    erc = [x for x in r["result"]["erc"]["problems"]]
    assert any(x["type"] == "circuit" and x["text"].startswith("L1 ") for x in erc)
    assert any(x["type"] == "circuit" and x["text"].startswith("D1 (SS34") for x in erc)
    assert not any("does not include" in x["text"] for x in erc)  # KiCad finds its own libraries
    e.post("/api/projects/delete", json={"name": name})
    shutil.rmtree(ds.folder())


def test_cad_pieces():
    from engineering import cad
    assert cad.refused("include <x.scad>\ncube(1);") and cad.refused("use <MCAD/boxes.scad>") and cad.refused('import("a.stl");')
    assert cad.refused('cube(1); surface(file="/etc/passwd");') and cad.refused("x" * 70000)
    assert not cad.refused('// include <x.scad> is not allowed\ncube(1); /* import("a") */')
    code = 'width = 80; // outside\nwall=2;\nlid = true;\nlabel = "Box";\n$fn = 64;\nmodule a() { inner = 3; }\n'
    assert [(p["name"], p["value"], p["kind"], p["note"]) for p in cad.params(code)] == [
        ("width", "80", "number", "outside"), ("wall", "2", "number", ""), ("lid", "true", "switch", ""), ("label", "Box", "text", "")]
    new = cad.with_params(code, {"width": "92,5", "lid": "false", "label": "Lid"})
    assert "width = 92.5; // outside" in new and "lid = false;" in new and 'label = "Lid";' in new
    for bad in ({"nope": "1"}, {"width": "1e9"}, {"width": "x"}, {"lid": "maybe"}, {"label": 'a"; import("x'}):
        with pytest.raises(pj.Bad):
            cad.with_params(code, bad)
    assert cad.asked_sizes("a box 80 x 50 x 30 mm, and a 20×10 mm label") == [[80, 50, 30], [20, 10]]
    assert cad.code_in("Sure:\n```openscad\ncube(2);\n```\nCheck it.") == ("cube(2);\n", "Check it.")
    assert cad.code_in("no code here") == ("", "")


def test_cad_models(e, monkeypatch):
    from pathlib import Path
    monkeypatch.setenv("LOCALAI_OPENSCAD", str(Path(__file__).parent / "fake_openscad.py"))
    name = new(e, "Enclosure", "enclosure", "A box for a board.")
    v = e.get("/api/cad", params={"project": name}).json()
    assert v["installed"] and v["models"] == [] and v["jobs"] == [] and v["choice"]["shape"] == "code" and not v["shapes"]["ready"]
    assert e.post("/api/cad/make", json={"project": name, "name": "../x", "request": "a box"}).status_code == 400

    r = wait(e, e.post("/api/cad/make", json={"project": name, "name": "box", "request": "A box 80 x 50 x 30 mm."}).json()["job"])
    assert r["state"] == "done", r["error"]
    m = r["result"]
    assert m["measure"]["size"] == [80, 50, 30] and m["measure"]["closed"] and m["measure"]["volume"] == 120 and m["checks"] == []
    assert m["notes"] == "Check the wall thickness." and m["tries"] == 1 and [p["name"] for p in m["params"]] == ["width", "depth", "height", "lid", "label"]
    stl = e.get("/api/cad/stl", params={"project": name, "name": "box"})
    assert stl.status_code == 200 and len(stl.content) == 84 + 12 * 50  # kept as binary STL for the viewer
    assert "attachment" in stl.headers["content-disposition"]
    assert (pj.root() / name / "cad" / "box.scad").read_text(encoding="utf-8").startswith("width = 80;")

    # sizes changed by hand: no AI, and no complaint about the request's sizes
    r = wait(e, e.post("/api/cad/params", json={"project": name, "name": "box", "values": {"width": 100, "lid": False}}).json()["job"])
    assert r["state"] == "done", r["error"] and r["result"]["measure"]["size"] == [100, 50, 30]
    assert r["result"]["measure"]["size"] == [100, 50, 30] and r["result"]["checks"] == [] and "lid = false;" in r["result"]["code"]
    # a change by the AI
    r = wait(e, e.post("/api/cad/params", json={"project": name, "name": "box", "values": {"width": 80}}).json()["job"])
    r = wait(e, e.post("/api/cad/make", json={"project": name, "name": "box", "request": "Make it 10 mm wider."}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert r["result"]["measure"]["size"] == [90, 50, 30] and [h["ask"] for h in r["result"]["history"]] == ["A box 80 x 50 x 30 mm.", "Make it 10 mm wider."]
    assert r["result"]["checks"] == []  # the original 80 x 50 x 30 is not held against a change that names no sizes

    # broken code goes back to the model; the fixed code is kept
    r = wait(e, e.post("/api/cad/make", json={"project": name, "name": "lid", "request": "A lid that fails first, 70 x 40 x 5 mm."}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert r["result"]["tries"] == 2 and r["result"]["checks"] == ["The request names 70 × 40 × 5 mm; the model is 80 × 50 × 30 mm. "
                                                                    "Check which size is meant (outside or inside)."]
    # code that reads files is refused before OpenSCAD runs, and the refusal goes back to the model
    r = wait(e, e.post("/api/cad/make", json={"project": name, "name": "evil", "request": "One that reads a file."}).json()["job"])
    assert r["state"] == "done" and r["result"]["tries"] == 2 and "include" not in r["result"]["code"]
    r = wait(e, e.post("/api/cad/code", json={"project": name, "name": "evil", "code": "include <secret.scad>\ncube(1);"}).json()["job"])
    assert r["state"] == "failed" and "reads other files" in r["error"]
    assert e.post("/api/cad/remove", json={"project": name, "name": "evil"}).status_code == 200
    # code by hand: an open surface is reported; broken code is not kept
    r = wait(e, e.post("/api/cad/code", json={"project": name, "name": "lid", "code": "width = 5; // OPEN\ncube(1);"}).json()["job"])
    assert r["state"] == "done" and not r["result"]["measure"]["closed"] and "not closed" in r["result"]["checks"][0]
    r = wait(e, e.post("/api/cad/code", json={"project": name, "name": "lid", "code": "BROKEN"}).json()["job"])
    assert r["state"] == "failed" and "syntax error" in r["error"]
    assert "OPEN" in e.get("/api/cad/model", params={"project": name, "name": "lid"}).json()["code"]
    r = wait(e, e.post("/api/cad/code", json={"project": name, "name": "flat", "code": "square(5);"}).json()["job"])
    assert r["state"] == "failed" and "flat (2D)" in r["error"]

    listed = e.get("/api/cad", params={"project": name}).json()["models"]
    assert [x["name"] for x in listed] == ["box", "lid"] and not listed[0]["stale"]
    assert e.post("/api/cad/remove", json={"project": name, "name": "lid"}).status_code == 200
    assert [x["name"] for x in e.get("/api/cad", params={"project": name}).json()["models"]] == ["box"]
    monkeypatch.setenv("LOCALAI_OPENSCAD", "")
    monkeypatch.setattr("shutil.which", lambda *a: None)
    monkeypatch.setattr("os.path.isfile", lambda *a: False)
    assert e.post("/api/cad/make", json={"project": name, "name": "x", "request": "a box"}).status_code == 400


def test_firmware_pieces(e, monkeypatch):
    from engineering import firmware as fw
    code = """#include <Arduino.h>
#define LED 25 // the LED
const int BTN = GPIO_NUM_4;
static const uint8_t SDA_PIN = 21;
// digitalWrite(6, HIGH); is only a comment
void setup() { pinMode(LED, OUTPUT); pinMode(BTN, INPUT_PULLUP); Wire.begin(SDA_PIN, 22); Serial2.begin(9600, SERIAL_8N1, 16, 17);
  gpio_set_direction((gpio_num_t)13, GPIO_MODE_OUTPUT); }
void loop() { digitalWrite(LED, digitalRead(BTN)); analogRead(36); }"""
    got = fw.pins_used(code, "esp32")
    assert sorted(got, key=lambda k: int(k[4:])) == ["GPIO4", "GPIO13", "GPIO16", "GPIO17", "GPIO21", "GPIO22", "GPIO25", "GPIO36"]
    assert got["GPIO25"]["output"] and got["GPIO13"]["output"] and not got["GPIO4"]["output"] and not got["GPIO36"]["output"]
    assert set(fw.pins_used("void setup(){ pinMode(PA5, OUTPUT); digitalWrite(PB_12, 1); }", "stm32")) == {"PA5", "PB12"}
    assert set(fw.pins_used("const int L = 13; void setup(){ pinMode(L, OUTPUT); analogRead(A0); digitalRead(15); }", "avr")) == {"D13", "A0", "A1"}
    for bad in ('#include "/etc/passwd"', "#include <../../secret.h>", '__asm__(".incbin \\"/etc/shadow\\"");', "# include <C:/x.h>"):
        name = new(e, "Fw refuse " + "".join(ch for ch in bad if ch.isalnum())[:30], "device", "x")
        fw.setup(name, "esp32dev")
        (fw.folder(name) / "src" / "main.cpp").write_text(bad + "\nvoid setup(){}\n")
        assert "reads a file outside" in fw.refused(name), bad
    (fw.folder(name) / "src" / "main.cpp").write_text('#include <Arduino.h>\n#include "pins.h"\n// #include "/etc/passwd"\n')
    assert fw.refused(name) == ""
    (fw.folder(name) / "lib" / "evil").mkdir(parents=True)
    (fw.folder(name) / "lib" / "evil" / "library.json").write_text('{"build": {"extraScript": "run.py"}}')
    assert "runs a build script" in fw.refused(name)
    r = fw.parse_build(1, "src/main.cpp:3:5: error: 'x' was not declared\n/x/.pio/libFrameworkArduino.a(main.o): undefined reference to `setup'\n")
    assert [x["text"] for x in r["errors"]] == ["'x' was not declared", "/x/.pio/libFrameworkArduino.a(main.o): undefined reference to `setup'"]
    assert fw.ini("bluepill_f103c8", "arduino", "stlink").endswith("upload_protocol = stlink\n")
    assert "upload_protocol" not in fw.ini("esp32dev", "arduino", "serial")

    # the schematic's microcontroller: the pins the code uses, and the wired pins it does not use
    name = new(e, "Fw schematic", "device", "x")
    fw.setup(name, "esp32dev")
    parts = {"U1": {"lib_id": "RF_Module:ESP32-WROOM-32", "value": "", "footprint": "", "pins": {
        "10": {"name": "IO25", "type": "bidirectional"}, "11": {"name": "IO26", "type": "bidirectional"},
        "26": {"name": "IO4", "type": "bidirectional"}, "4": {"name": "SENSOR_VP", "type": "input"}, "1": {"name": "GND", "type": "power_in"}}},
        "R1": {"lib_id": "Device:R", "value": "1k", "footprint": "", "pins": {"1": {"name": "", "type": "passive"}, "2": {"name": "", "type": "passive"}}}}
    net = {("U1", "10"): "LED", ("U1", "11"): None, ("U1", "26"): "BUTTON", ("U1", "4"): "VBAT_SENSE", ("U1", "1"): "GND"}
    monkeypatch.setattr(fw, "_schematic", lambda project: (parts, net))
    got = [(x["level"], x["text"]) for x in fw.checks(name, code="void setup(){ pinMode(25, OUTPUT); pinMode(26, OUTPUT); analogRead(36); }")]
    assert ("info", "GPIO25 is LED on the schematic (U1 pin 10).") in got and ("info", "GPIO36 is VBAT_SENSE on the schematic (U1 pin 4).") in got
    assert ("warning", "The code uses GPIO26 (pinMode), but U1 pin 11 (GPIO26) is not connected on the schematic.") in got
    assert ("info", "GPIO4 (BUTTON on the schematic) is not used in the code.") in got
    assert "- GPIO25: LED" in fw._context(name, fw.state(name)) and "GND" not in fw._context(name, fw.state(name)).split("connections")[-1]


def test_firmware_flow(e, monkeypatch):
    from pathlib import Path

    from engineering import firmware as fw
    monkeypatch.setenv("LOCALAI_PIO", str(Path(__file__).parent / "fake_pio.py"))
    name = new(e, "Blinker", "device", "An ESP32 that blinks an LED.")
    v = e.get("/api/fw", params={"project": name}).json()
    assert v["installed"] and v["board"] == "" and len(v["boards"]) == 9
    assert e.post("/api/fw/write", json={"project": name, "request": "blink"}).status_code == 200  # the job fails: no board
    assert e.post("/api/fw/setup", json={"project": name, "board": "esp8266"}).status_code == 400
    assert e.post("/api/fw/setup", json={"project": name, "board": "pico", "framework": "espidf"}).status_code == 400
    assert e.post("/api/fw/setup", json={"project": name, "board": "esp32dev"}).status_code == 200
    d = pj.root() / name / "firmware"
    assert "board = esp32dev" in (d / "platformio.ini").read_text() and "Serial.begin(115200)" in (d / "src" / "main.cpp").read_text()

    r = wait(e, e.post("/api/fw/write", json={"project": name, "request": "Blink the LED and read the battery."}).json()["job"])
    assert r["state"] == "done", r["error"]
    b = r["result"]["build"]
    assert b["ok"] and r["result"]["tries"] == 1 and b["sizes"]["ram"]["percent"] == 6.5 and r["result"]["notes"] == "Check the LED blinks."
    texts = [(c["level"], c["text"]) for c in b["checks"]]
    assert ("error", "GPIO 7 is wired to the flash memory inside the module. Using it crashes the chip.") in texts
    assert ("error", "GPIO 34 can only be an input, but the code drives it (digitalWrite, analogRead).") in texts
    assert any(l == "warning" and t.startswith("GPIO 12 is read when the chip starts") for l, t in texts)
    assert not any("GPIO 25" in t for _, t in texts)

    # build errors go back to the model; the code that builds is kept
    r = wait(e, e.post("/api/fw/write", json={"project": name, "request": "Something that fails first."}).json()["job"])
    assert r["state"] == "done" and r["result"]["tries"] == 2 and r["result"]["build"]["ok"] and "const int LED = 25;" in r["result"]["code"]
    r = wait(e, e.post("/api/fw/write", json={"project": name, "request": "One that reads a file."}).json()["job"])
    assert r["state"] == "done" and r["result"]["tries"] == 2 and "/etc/passwd" not in r["result"]["code"]
    # by hand
    r = wait(e, e.post("/api/fw/code", json={"project": name, "code": "void setup() {\n  BROKEN;\n}\n"}).json()["job"])
    assert r["state"] == "done" and not r["result"]["ok"] and r["result"]["errors"][0] == {
        "file": "src/main.cpp", "line": 2, "text": "'BROKEN' was not declared in this scope"}
    r = wait(e, e.post("/api/fw/code", json={"project": name, "code": "int UNUSED_VAR; // BIG_RAM\nvoid setup() {}\n"}).json()["job"])
    assert r["result"]["ok"] and {c["text"] for c in r["result"]["checks"]} >= {
        "RAM is 95.1% full.", "Compiler: src/main.cpp:1: unused variable 'x' [-Wunused-variable]"}
    r = wait(e, e.post("/api/fw/code", json={"project": name, "code": "// NEEDS_NET\n"}).json()["job"])
    assert r["state"] == "failed" and "sudo bash install.sh --firmware=esp32" in r["error"]
    assert wait(e, e.post("/api/fw/code", json={"project": name, "code": "void setup() {}\nvoid loop() {}\n"}).json()["job"])["result"]["ok"]
    (d / "platformio.ini").write_text("[env:x]\nextra_scripts = pre:evil.py\n")  # replaced before every build
    assert wait(e, e.post("/api/fw/build", json={"project": name}).json()["job"])["result"]["ok"]

    # the board on USB
    assert e.get("/api/fw/ports").json() == [{"port": "COM7", "description": "CP2102 USB to UART"}]
    r = wait(e, e.post("/api/fw/upload", json={"project": name, "port": "/etc/passwd"}).json()["job"])
    assert r["state"] == "failed" and "port from the list" in r["error"]
    r = wait(e, e.post("/api/fw/upload", json={"project": name, "port": "COM9"}).json()["job"])
    assert r["state"] == "failed" and "Hold its BOOT button" in r["error"]
    assert wait(e, e.post("/api/fw/upload", json={"project": name, "port": "COM7"}).json()["job"])["state"] == "done"

    class Port:
        sent = [b"Hello from ", b"Engineering\n", b"V=3.71\n"]

        def read(self, n):
            return self.sent.pop(0) if self.sent else b""

        def close(self):
            pass
    opened = []
    monkeypatch.setattr(fw, "open_serial", lambda port, baud: opened.append((port, baud)) or Port())
    assert e.post("/api/fw/monitor", json={"project": name, "port": "COM7", "baud": 115200, "seconds": 1}).status_code == 422
    assert wait(e, e.post("/api/fw/monitor", json={"project": name, "port": "COM7", "baud": 1234, "seconds": 3}).json()["job"])["state"] == "failed"
    r = wait(e, e.post("/api/fw/monitor", json={"project": name, "port": "COM7", "baud": 115200, "seconds": 3}).json()["job"])
    assert r["state"] == "done" and r["result"]["text"] == "Hello from Engineering\nV=3.71\n" and opened == [("COM7", 115200)]
    assert e.get("/api/fw", params={"project": name}).json()["serial"]["text"].endswith("V=3.71\n")


def test_scan_maths():
    import math

    import numpy as np

    from engineering import scan
    # a homography from four points, and back
    src = [(100, 120), (900, 80), (950, 1300), (60, 1250)]
    dst = [(0, 0), (210, 0), (210, 297), (0, 297)]
    h = scan.homography(src, dst)
    assert np.abs(scan.apply(h, src) - np.array(dst)).max() < 1e-6
    # the smallest rectangle around a turned 60 x 40 rectangle
    a = math.radians(25)
    r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    box = np.array([(0, 0), (60, 0), (60, 40), (0, 40)]) @ r.T + (80, 100)
    edge = np.vstack([box[i] + t * (box[(i + 1) % 4] - box[i]) for i in range(4) for t in np.linspace(0, 1, 30)])
    long_, short, angle = scan.min_rect(edge)
    assert abs(long_ - 60) < 1e-4 and abs(short - 40) < 1e-4 and abs(abs(angle) - 25) < 1e-4
    assert abs(scan.area(box) - 2400) < 1e-6
    # a circle, and a square that is not one
    t = np.linspace(0, 2 * math.pi, 50, endpoint=False)
    cx, cy, d, off = scan.circle(np.c_[30 + 5 * np.cos(t), 40 + 5 * np.sin(t)])
    assert abs(cx - 30) < 1e-6 and abs(cy - 40) < 1e-6 and abs(d - 10) < 1e-6 and off < 1e-6
    assert scan.circle(edge)[3] > 5
    # uneven light: the paper's brightness is fitted, the dark part stands out
    yy, xx = np.mgrid[0:200, 0:300]
    g = 250 - 0.2 * xx - 0.1 * yy
    g[80:120, 100:160] -= 120
    bg = scan.paper(g)
    assert np.abs((bg - g)[:60, :]).max() < 8 and (bg - g)[100, 130] > 100
    assert scan.status() == {"installed": scan.cv() is not None}


def test_scan_flow(e, monkeypatch):
    from pathlib import Path

    from engineering import cad, scan
    from engineering import projects as pj
    monkeypatch.setenv("LOCALAI_OPENSCAD", str(Path(__file__).parent / "fake_openscad.py"))
    monkeypatch.setattr(scan, "cv", lambda: None)
    assert e.get("/api/scan").json()["installed"] is False
    r = e.post("/api/scan/photo", params={"view": "top"}, content=b"\xff\xd8 not measured", headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 503 and "OpenCV is not installed" in r.json()["detail"]
    monkeypatch.setattr(scan, "cv", lambda: True)

    outline = [[80, 100], [140, 100], [140, 140], [80, 140]]
    hole = [[105, 115], [115, 115], [115, 125], [105, 125]]

    def fake_measure(raw, view="top"):
        if raw.startswith(b"blank"):
            return {"ok": False, "problems": ["No part was found on the sheet."]}
        size = [60.0, 40.0] if view == "top" else [60.2, 12.4]
        return {"ok": True, "view": view, "problems": [], "size": size, "angle": 0.0, "area": 2321.5, "outline": outline,
                "holes": [{"x": 110, "y": 120, "d": 10.1, "round": True, "outline": hole}], "px_per_mm": 6.1, "error_mm": 0.2,
                "accuracy": 0.9, "overlay": b"\x89PNG found"}
    monkeypatch.setattr(scan, "measure", fake_measure)
    up = lambda raw, view, sid="": e.post("/api/scan/photo", params={"view": view, "scan_id": sid}, content=raw,  # noqa: E731
                                          headers={"Content-Type": "image/jpeg"})
    assert up(b"x", "front").status_code == 400
    assert up(b"x", "top", "../../etc").status_code == 400
    s = up(b"blank photo", "top").json()
    assert s["sizes"] is None and s["photos"][0]["ok"] is False
    sid = s["id"]
    assert e.post("/api/scan/project", json={"scan_id": sid, "project": "Nothing measured"}).status_code == 200  # the job fails
    s = up(b"\xff\xd8 a part", "top", sid).json()
    assert s["id"] == sid and s["sizes"] == [60.0, 40.0, None] and "outline" not in s["photos"][1]
    assert e.get("/api/scan/image", params={"scan_id": sid, "n": 2}).content == b"\x89PNG found"
    assert e.get("/api/scan/image", params={"scan_id": sid, "n": 2, "kind": "photo"}).content == b"\xff\xd8 a part"
    assert e.get("/api/scan/image", params={"scan_id": sid, "n": 1}).status_code == 400  # nothing was found in it
    assert up(b"\xff\xd8 side", "side", sid).json()["sizes"] == [60.0, 40.0, 12.4]
    assert e.post("/api/scan/height", json={"scan_id": sid, "height": "abc"}).status_code == 400
    assert e.post("/api/scan/height", json={"scan_id": sid, "height": "12,1"}).json()["sizes"] == [60.0, 40.0, 12.1]
    s = e.post("/api/scan/photo/remove", json={"scan_id": sid, "n": 1}).json()
    assert [p["n"] for p in s["photos"]] == [2, 3]

    code = scan.scad(scan.load(sid))
    assert "height = 12.1;" in code and "width = 60;" in code and "outline = [[0.0, 40.0], [60.0, 40.0], [60.0, 0.0], [0.0, 0.0]];" in code
    assert "holes = [[[25.0, 25.0], [35.0, 25.0], [35.0, 15.0], [25.0, 15.0]]];" in code and cad.refused(code) == ""

    r = wait(e, e.post("/api/scan/project", json={"scan_id": sid, "project": "Bracket", "kind": "part", "description": "A wall bracket."}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert r["result"]["project"] == "Bracket" and r["result"]["model"].startswith("scan-")
    src = sorted(p.name for p in (pj.root() / "Bracket" / "sources").iterdir())
    assert len(src) == 3 and src[0].endswith("-side-3.jpg") and src[1].endswith("-sizes.md") and src[2].endswith("-top-2.jpg")
    notes = next((pj.root() / "Bracket" / "sources").glob("*-sizes.md")).read_text(encoding="utf-8")
    assert "Size: 60 × 40 mm × 12.1 mm high" in notes and "Round hole about 10.1 mm across" in notes
    assert "Measured: 60 × 40 × 12.1 mm." in pj.card("Bracket")["description"]
    assert e.get("/api/cad", params={"project": "Bracket"}).status_code == 200
    # into a project that is there; a new one of that name is refused
    assert wait(e, e.post("/api/scan/project", json={"scan_id": sid, "project": "Bracket"}).json()["job"])["state"] == "failed"
    assert e.post("/api/scan/project", json={"scan_id": sid, "project": "No such", "new": False}).status_code == 400
    assert wait(e, e.post("/api/scan/project", json={"scan_id": sid, "project": "Bracket", "new": False}).json()["job"])["state"] == "done"
    assert [x["project"] for x in e.get("/api/scan").json()["scans"]] == ["Bracket"]
    assert e.post("/api/scan/remove", json={"scan_id": sid}).json() == {"ok": True}
    assert e.get("/api/scan").json()["scans"] == [] and (pj.root() / "Bracket" / "sources").is_dir()


def test_scan_real_photo():
    """On a computer with OpenCV: a made-up photo of the sheet, taken at a slant, with a 60 x 40 mm plate with a 10 mm hole."""
    import pytest
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    from engineering import scan
    k = 8  # pixels per mm on the made-up sheet
    sheet = np.full((scan.SHEET[1] * k, scan.SHEET[0] * k, 3), 245, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    for mid, (x, y) in scan.MARKS.items():
        m = cv2.aruco.generateImageMarker(d, mid, scan.MARK * k)
        sheet[y * k:(y + scan.MARK) * k, x * k:(x + scan.MARK) * k] = m[:, :, None]
    plate = cv2.boxPoints(((105 * k, 150 * k), (60 * k, 40 * k), 20)).astype(np.int32)
    cv2.fillPoly(sheet, [plate], (60, 70, 160))
    cv2.circle(sheet, (105 * k, 150 * k), 5 * k, (245, 245, 245), -1)
    w, h = sheet.shape[1], sheet.shape[0]
    tilt = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]),
                                       np.float32([(180, 140), (1650, 90), (1760, 2350), (90, 2280)]))
    photo = cv2.warpPerspective(sheet, tilt, (1900, 2500), borderValue=(90, 80, 70))
    photo = cv2.GaussianBlur(photo, (3, 3), 0)
    raw = cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
    assert b"%PDF" in scan.sheet_pdf()[:8]
    r = scan.measure(raw)
    assert r["ok"], r["problems"]
    assert abs(r["size"][0] - 60) < 0.8 and abs(r["size"][1] - 40) < 0.8 and abs(abs(r["angle"]) - 20) < 2
    assert len(r["holes"]) == 1 and abs(r["holes"][0]["d"] - 10) < 0.8 and r["holes"][0]["round"]
    assert r["error_mm"] < 0.5 and r["overlay"].startswith(b"\x89PNG")


def test_debug_pieces():
    from engineering import debug as dbg
    r = dbg.parse_mi('12^done,stack=[frame={level="0",func="loop",file="src/main.cpp",line="9"},frame={level="1",func="loopTask"}]')
    assert r[0] == 12 and r[1] == "^" and r[2] == "done" and [f["func"] for f in r[3]["stack"]] == ["loop", "loopTask"]
    r = dbg.parse_mi('*stopped,reason="breakpoint-hit",frame={func="setup",args=[{name="x",value="1"}],line="3"},thread-id="1"')
    assert r[2] == "stopped" and r[3]["frame"]["args"][0]["value"] == "1" and r[3]["thread-id"] == "1"
    assert dbg.parse_mi('~"Reading \\"x\\"\\n"') == (None, "~", 'Reading "x"\n', {})
    assert dbg.parse_mi('3^done,variables=[{name="m",value="0x3f \\"hi\\""}]')[3]["variables"][0]["value"] == '0x3f "hi"'
    assert dbg.parse_mi("(gdb)") is None and dbg.parse_mi("Processing esp32dev (platform: espressif32)") is None
    assert dbg.parse_mi('^done,bkpt={number="1"},bkpt={number="2"}')[3]["bkpt"] == [{"number": "1"}, {"number": "2"}]
    for ok in ("count", "sensor.value", "p->next->v", "buf[3]", "a + b * 2", "x == 0x10", "arr[i]"):
        assert dbg.EXPR.match(ok), ok
    for bad in ('$_shell("id")', "foo()", '"x"', "a; b", "system(1)", "x = 5;", "`id`"):
        assert not dbg.EXPR.match(bad) or "$" in bad, bad
    text = ("boot\nGuru Meditation Error: Core  1 panic'ed (LoadProhibited). Exception was unhandled.\n"
            "EXCVADDR: 0x00000000\nBacktrace: 0x400d1f2a:0x3ffb1f60 0x400d2a1b:0x3ffb1f80 0x400e0000:0x3ffb1fa0\n\nELF file SHA256: 0\n")
    c = dbg.find_crash(text)
    assert c["reason"].startswith("Core  1 panic'ed (LoadProhibited)") and "NULL" in c["explained"]
    assert c["addresses"] == ["0x400d1f2a", "0x400d2a1b", "0x400e0000"]
    c = dbg.find_crash("Guru Meditation Error: Core  0 panic'ed (Load access fault). Exception was unhandled.\n"
                       "MEPC    : 0x42000abc  RA      : 0x42000def  SP      : 0x3fc8f000\n")
    assert c["addresses"] == ["0x42000abc", "0x42000def"] and "pointer" in c["explained"]
    assert "stack" in dbg.find_crash("***ERROR*** A stack overflow in task loopTask has been detected.\n")["explained"]
    assert dbg.find_crash("Brownout detector was triggered\n")["explained"].startswith("The supply voltage")
    assert dbg.find_crash("V=3.71\nV=3.70\n") is None
    clone = ("Info : stlink: STLINK V2J29S7 (API v2) VID:PID 0483:3748\nWarn : UNEXPECTED idcode: 0x2ba01477\n"
             "Error: expected 1 of 1: 0x1ba01477\n")
    assert "copy (CKS32" in dbg.why_failed(clone)
    assert "did not reach the chip" in dbg.why_failed("Error: init mode failed (unable to connect to the target)\n")
    assert "too old" in dbg.why_failed("Error: stlink version too old, please upgrade\n")
    assert dbg.why_failed("Error: open failed\nin procedure 'program'\n").startswith("The debug probe was not found")


def test_debug_flow(e, monkeypatch):
    from pathlib import Path

    from engineering import debug as dbg
    from engineering import firmware as fw
    monkeypatch.setenv("LOCALAI_PIO", str(Path(__file__).parent / "fake_pio.py"))
    monkeypatch.setenv("LOCALAI_ADDR2LINE", str(Path(__file__).parent / "fake_addr2line.py"))
    name = new(e, "Debugged", "device", "An ESP32 that counts.")
    other = new(e, "Debugged too", "device", "x")
    assert e.post("/api/fw/setup", json={"project": name, "board": "esp32dev"}).status_code == 200
    code = "#include <Arduino.h>\nint count = 0;\nvoid setup() {\n  Serial.begin(115200);\n}\nvoid loop() {\n  count++;\n  delay(10);\n  Serial.println(count);\n}\n"
    assert wait(e, e.post("/api/fw/code", json={"project": name, "code": code}).json()["job"])["result"]["ok"]
    v = e.get("/api/fw/debug", params={"project": name}).json()
    assert v["probes"] == [["esp-prog", "ESP-PROG (JTAG)"]] and v["limit"] == 2 and v["session"] is None and "GPIO 12" in v["wiring"]["esp-prog"]
    assert e.post("/api/fw/debug/probe", json={"project": name, "probe": "stlink"}).status_code == 400
    # breakpoints before the session: kept, checked
    assert e.post("/api/fw/debug/break", json={"project": name, "file": "src/main.cpp", "line": 7}).json()["breakpoints"] == [{"file": "src/main.cpp", "line": 7}]
    for bad in ({"file": "../platformio.ini", "line": 1}, {"file": "src/main.cpp", "line": 99}, {"file": "/etc/passwd", "line": 1}):
        assert e.post("/api/fw/debug/break", json={"project": name, **bad}).status_code == 400
    assert e.post("/api/fw/debug/break", json={"project": name, "file": "src/main.cpp", "line": 9}).status_code == 200
    r = e.post("/api/fw/debug/break", json={"project": name, "file": "src/main.cpp", "line": 10})
    assert r.status_code == 400 and "only 2 breakpoints" in r.json()["detail"]
    assert e.post("/api/fw/debug/watch", json={"project": name, "watches": ['$_shell("id")']}).status_code == 400
    assert e.post("/api/fw/debug/watch", json={"project": name, "watches": ["count", "nope"]}).json()["watches"] == ["count", "nope"]
    assert e.post("/api/fw/debug/act", json={"project": name, "what": "next"}).status_code == 400  # not running

    try:
        r = wait(e, e.post("/api/fw/debug/start", json={"project": name}).json()["job"])
        assert r["state"] == "done", r["error"]
        assert "debug_tool = esp-prog" in (fw.folder(name) / "platformio.ini").read_text()
        s = r["result"]["session"]
        assert s["state"] == "stopped" and s["frame"]["line"] == 3 and s["reason"] == "breakpoint-hit"
        assert [f["file"] for f in s["at"]["frames"]] == ["src/main.cpp", ""] and s["at"]["frames"][1]["name"] == "main.cpp"
        assert s["at"]["variables"][1] == {"name": "msg", "type": "const char *", "value": '0x3f400120 "hi"', "arg": False}
        assert s["at"]["variables"][2]["value"] == "{…}"
        assert s["at"]["watches"] == [{"expr": "count", "value": "42"}, {"expr": "nope", "value": 'No symbol "nope" in current context.', "bad": True}]
        assert "Reading symbols" in s["console"]
        # another project cannot start while this one runs
        assert e.post("/api/fw/setup", json={"project": other, "board": "esp32dev"}).status_code == 200
        assert e.get("/api/fw/debug", params={"project": other}).json()["elsewhere"] == name
        assert wait(e, e.post("/api/fw/debug/start", json={"project": other}).json()["job"])["state"] == "failed"

        s = e.post("/api/fw/debug/act", json={"project": name, "what": "next"}).json()["session"]
        assert s["state"] == "stopped" and s["frame"]["line"] == 4 and s["reason"] == "end-stepping-range"
        s = e.post("/api/fw/debug/act", json={"project": name, "what": "continue"}).json()["session"]
        assert s["frame"]["line"] == 7 and s["reason"] == "breakpoint-hit" and s["at"]["variables"][0]["value"] == "70"
        # a breakpoint changed while stopped; continue with none left runs until paused
        for ln in (7, 9):
            e.post("/api/fw/debug/break", json={"project": name, "file": "src/main.cpp", "line": ln})
        s = e.post("/api/fw/debug/act", json={"project": name, "what": "continue"}).json()["session"]
        assert s["state"] == "running" and "at" not in s
        assert e.post("/api/fw/debug/act", json={"project": name, "what": "step"}).status_code == 400
        assert e.post("/api/fw/debug/break", json={"project": name, "file": "src/main.cpp", "line": 7}).status_code == 400
        s = e.post("/api/fw/debug/act", json={"project": name, "what": "pause"}).json()["session"]
        assert s["state"] == "stopped" and s["signal"] == "Interrupt" and s["frame"]["line"] == 9
        s = e.post("/api/fw/debug/act", json={"project": name, "what": "frame", "level": 1}).json()["session"]
        assert s["at"]["level"] == 1
        r = wait(e, e.post("/api/fw/debug/explain", json={"project": name, "what": "stop"}).json()["job"])
        assert r["state"] == "done" and r["result"]["text"]
        asked = fake_ollama_last()
        assert "Call stack:" in asked and "loopTask" in asked and "count (int) = 90" in asked and ">    9   Serial.println(count);" in asked
        s = e.post("/api/fw/debug/act", json={"project": name, "what": "end"}).json()["session"]
        assert s is None or s["state"] == "ended"
    finally:
        dbg.act(name, "end")
    # no probe
    assert wait(e, e.post("/api/fw/code", json={"project": name, "code": code + "// NO_PROBE\n"}).json()["job"])["result"]["ok"]
    r = wait(e, e.post("/api/fw/debug/start", json={"project": name}).json()["job"])
    assert r["state"] == "failed" and "probe was not found" in r["error"]

    # a crash in the serial output, decoded with the last build
    elf = fw.folder(name) / ".pio" / "build" / "esp32dev" / "firmware.elf"
    elf.parent.mkdir(parents=True, exist_ok=True)
    elf.write_bytes(b"\x7fELF")
    (fw.folder(name) / "src" / "main.cpp").write_text("#include <Arduino.h>\nint *p = nullptr;\n\nvoid crashMe(int *q) {\n  *q = 1;\n}\n\nvoid loop() {\n  crashMe(p);\n}\n")
    fw._keep(name, uploaded=fw.state(name)["build"]["time"] + 5, serial={"port": "COM7", "baud": 115200, "time": 1, "text":
             "count 1\nGuru Meditation Error: Core  1 panic'ed (StoreProhibited). Exception was unhandled.\n"
             "Backtrace: 0x400d1f2a:0x3ffb1f60 0x400d2a1b:0x3ffb1f80 0x400e0000:0x3ffb1fa0 0x40088888:0x3ffb1fc0\n"})
    c = e.get("/api/fw/debug", params={"project": name}).json()["crash"]
    assert c["reason"].endswith("(StoreProhibited). Exception was unhandled.") and not c["stale"]
    assert [(f["func"], f["file"], f["line"], f["code"]) for f in c["frames"][:2]] == [
        ("crashMe(int*)", "src/main.cpp", 5, "*q = 1;"), ("loop()", "src/main.cpp", 9, "crashMe(p);")]
    assert c["frames"][2]["file"] == "" and c["frames"][2]["name"] == "main.cpp" and c["frames"][3]["func"] == "?? ??:0"
    r = wait(e, e.post("/api/fw/debug/explain", json={"project": name, "what": "crash"}).json()["job"])
    assert r["state"] == "done"
    asked = fake_ollama_last()
    assert "The board crashed: Core  1 panic'ed (StoreProhibited)" in asked and "crashMe(int*) at src/main.cpp:5  *q = 1;" in asked
    assert e.get("/api/fw/debug", params={"project": name}).json()["explained"]["what"] == "crash"
    # an Arduino Uno has no probe here
    assert e.post("/api/fw/setup", json={"project": other, "board": "uno"}).status_code == 200
    assert e.get("/api/fw/debug", params={"project": other}).json()["probes"] == []
    assert wait(e, e.post("/api/fw/debug/start", json={"project": other}).json()["job"])["state"] == "failed"


def fake_ollama_last():
    import fake_ollama
    return fake_ollama.LAST_USER[-1]


def test_art_svg_cleaning():
    from engineering import art
    from engineering import projects as pj
    bad = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" height="50" onload="x()">'
           '<script>alert(1)</script><foreignObject><div>x</div></foreignObject><!-- note -->'
           '<g onclick="y()"><rect width="10" height="10" fill="url(#g)" style="fill:red"/><circle r="3" style="background:url(http://x)"/></g>'
           '<use xlink:href="#g"/><use href="http://evil/#x"/><image href="data:image/png;base64,AAAA"/>'
           '<linearGradient id="g"><stop offset="0" stop-color="#fff"/></linearGradient></svg>')
    out, dropped = art.clean_svg(bad)
    for gone in ("script", "foreignObject", "onload", "onclick", "image", "http://x", "evil", "alert", "note"):
        assert gone not in out, gone
    assert 'fill="url(#g)"' in out and 'style="fill:red"' in out and 'href="#g"' in out and 'viewBox="0 0 100 50"' in out
    assert {"script", "foreignObject", "onload", "onclick", "image", "style", "href"} <= set(dropped)
    for worse in ('<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>', "<svg><rect", "<html/>", "<svg/>"):
        try:
            art.clean_svg(worse)
            raise AssertionError(worse)
        except pj.Bad:
            pass
    assert art.svg_in("Idea:\n```svg\n<svg/>\n```\nA circle.") == ("<svg/>", "A circle.")
    for n in ("../x.svg", "a/b.png", "x.html", ".hidden.png"):
        try:
            art.check_name(n)
            raise AssertionError(n)
        except pj.Bad:
            pass


def test_art_flow(e, monkeypatch, tmp_path):
    import base64
    import io
    import json
    from pathlib import Path

    from fastapi.testclient import TestClient
    from PIL import Image

    import fake_ollama
    from app import images
    from engineering import art
    name = new(e, "Charger art", "device", "A USB-C charger for one LiPo cell.")
    # no image helper running
    monkeypatch.setattr(art, "IMAGES", "http://127.0.0.1:9")
    v = e.get("/api/art", params={"project": name}).json()
    assert v["items"] == [] and v["images"]["ready"] is False and "--images" in v["images"]["problem"]

    r = wait(e, e.post("/api/art/logo", json={"project": name, "request": "A leaf. It fails first.", "count": 2}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert r["result"]["made"] == ["logo-1.svg", "logo-2.svg"]
    svg = e.get("/api/art/file", params={"project": name, "name": "logo-1.svg"})
    assert svg.headers["content-type"].startswith("image/svg+xml") and "sandbox" in svg.headers["content-security-policy"]
    for gone in ("onload", "<script", "alert", "example.com", "evil", "javascript"):
        assert gone not in svg.text, gone
    assert "<circle" in svg.text and ">Leaf</text>" in svg.text and 'href="#a"' in svg.text
    assert "Make it clearly different from these ideas: A leaf in a circle." in fake_ollama.LAST_USER[-2]
    items = e.get("/api/art", params={"project": name}).json()["items"]
    assert {x["name"]: x["notes"] for x in items}["logo-1.svg"] == "A leaf in a circle."
    assert e.post("/api/art/svg", json={"project": name, "name": "logo-1.svg", "svg": '<svg viewBox="0 0 1 1"><rect width="1" height="1" onclick="x()"/></svg>'}).status_code == 200
    assert "onclick" not in e.get("/api/art/file", params={"project": name, "name": "logo-1.svg"}).text
    assert e.post("/api/art/svg", json={"project": name, "name": "logo-1.svg", "svg": "<svg><rect"}).status_code == 400
    assert e.get("/api/art/file", params={"project": name, "name": "../.eng/project.json"}).status_code == 400

    # a render from the 3D tab
    png = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 200, 200)).save(png, "PNG")
    b64 = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    assert e.post("/api/art/render", json={"project": name, "png": base64.b64encode(b"GIF89a").decode()}).status_code == 400
    r = e.post("/api/art/render", json={"project": name, "png": b64, "source": "3D model box"}).json()
    assert r["name"] == "render-1.png" and (pj.root() / name / "art" / "render-1.png").read_bytes() == png.getvalue()

    # pictures through the image helper (here in this process), with the stand-in sd-cli
    home = tmp_path / "sd"
    (home / "models").mkdir(parents=True)
    log = tmp_path / "sd.log"
    monkeypatch.setattr(images, "HOME", home)
    monkeypatch.setenv("LOCALAI_SD", str(Path(__file__).parent / "fake_sd.py"))
    monkeypatch.setenv("LOCALAI_SD_LOG", str(log))
    monkeypatch.setenv("LOCALAI_IMAGES_KEY", "k" * 40)
    images._help.clear()
    helper = TestClient(images.app)
    assert helper.post("/status", json={}).status_code == 403
    hk = {"x-images-key": "k" * 40}
    assert helper.post("/status", json={}, headers=hk).json()["missing"] == "z_image_turbo-Q4_K.gguf, ae.safetensors, Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

    def via_helper(path, body, timeout=30):
        r = helper.post(path, json=body, headers=hk)
        if r.status_code != 200:
            raise art.Trouble(r.json()["detail"])
        return r.json()
    monkeypatch.setattr(art, "ask_helper", via_helper)
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "On a workbench"}).json()["job"])
    assert r["state"] == "failed" and "sudo bash install.sh --images" in r["error"]
    for f in images.MODELS["z-image"]["files"].values():
        (home / "models" / f).write_bytes(b"x")
    assert e.get("/api/art", params={"project": name}).json()["images"]["ready"]
    assert e.post("/api/art/picture", json={"project": name, "request": "x y z", "size": "640x480"}).status_code == 400
    fake_ollama.UNLOADED.clear()
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "On a workbench", "size": "1024x768", "seed": 7}).json()["job"])
    assert r["state"] == "done", r["error"]
    assert r["result"]["name"] == "picture-1.png" and fake_ollama.UNLOADED  # Ollama let go of its models first
    with Image.open(pj.root() / name / "art" / "picture-1.png") as im:
        assert im.size == (1024, 768)
    args = json.loads(log.read_text().splitlines()[-1])
    assert args[args.index("-p") + 1].startswith("A small green battery charger on a wooden workbench")
    assert args[args.index("--seed") + 1] == "7" and "--offload-to-cpu" in args and "--init-img" not in args
    x = next(i for i in e.get("/api/art", params={"project": name}).json()["items"] if i["name"] == "picture-1.png")
    assert x["request"] == "On a workbench" and x["seed"] == 7 and x["prompt"].startswith("A small green")
    # from the render, with my words only
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "Make it real", "enrich": False, "start": b64, "strength": 0.7}).json()["job"])
    assert r["state"] == "done" and r["result"]["name"] == "mockup-1.png"
    args = json.loads(log.read_text().splitlines()[-1])
    assert args[args.index("-p") + 1] == "Make it real" and args[args.index("--strength") + 1] == "0.70"
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "Make it real", "start": "AAAA"}).json()["job"])
    assert r["state"] == "failed" and "must be a PNG" in r["error"]
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "OUT OF MEMORY please", "enrich": False}).json()["job"])
    assert r["state"] == "failed" and "ran out of memory" in r["error"]
    # SD-Turbo, chosen for this project
    ms = {m["id"]: m for m in e.get("/api/art", params={"project": name}).json()["images"]["models"]}
    assert ms["z-image"]["ready"] and not ms["sd-turbo"]["ready"]
    assert e.post("/api/choices", json={"project": name, "image": "other"}).status_code == 422
    assert e.post("/api/choices", json={"project": name, "logo": "nope"}).status_code == 400
    assert e.post("/api/choices", json={"project": name, "image": "sd-turbo", "logo": "big:8b"}).status_code == 200
    r = wait(e, e.post("/api/art/picture", json={"project": name, "request": "A fox", "enrich": False}).json()["job"])
    assert r["state"] == "failed" and "SD-Turbo is not installed" in r["error"]
    (home / "models" / "sd_turbo-f16-q8_0.gguf").write_bytes(b"x")
    monkeypatch.setenv("LOCALAI_SD_SLOW", "0.5")
    monkeypatch.setattr(images, "_env", lambda: dict(os.environ))
    jid, seen = e.post("/api/art/picture", json={"project": name, "request": "A fox", "enrich": False, "size": "512x512"}).json()["job"], []
    while (r := e.get("/api/job", params={"id": jid}).json())["state"] in ("waiting", "running"):
        seen.append((r["pct"], bool(r["preview"])))
        time.sleep(0.1)
    assert r["state"] == "done" and r["preview"] == "" and any(p and 10 < p < 100 and x for p, x in seen), seen
    args = json.loads(log.read_text().splitlines()[-1])
    assert args[args.index("--steps") + 1] == "4" and "--llm" not in args and "--preview" in args
    x = e.get("/api/art", params={"project": name}).json()
    assert x["items"][0]["model"] == "sd-turbo" and x["choice"]["logo"] == "big:8b"
    r = wait(e, e.post("/api/art/logo", json={"project": name, "request": "A leaf."}).json()["job"])
    assert r["state"] == "done" and fake_ollama.MODELS_USED[-1] == "big:8b"

    # a 3D shape from a picture, with the stand-in for TripoSR
    put = {"project": name, "name": "fox", "picture": b64, "longest": 40, "note": "From fox.jpg"}
    r = wait(e, e.post("/api/cad/picture", json=put).json()["job"])
    assert r["state"] == "failed" and "--shapes" in r["error"]
    monkeypatch.setenv("LOCALAI_SHAPE", str(Path(__file__).parent / "fake_shape.py"))
    monkeypatch.setattr(images, "SHAPE_HOME", tmp_path / "shapes")
    (tmp_path / "shapes" / "models").mkdir(parents=True)
    for f in images.SHAPE_FILES:
        (tmp_path / "shapes" / "models" / f).write_bytes(b"x")
    v = e.get("/api/cad", params={"project": name}).json()
    assert v["shapes"]["ready"] and v["choice"]["shape"] == "code"
    r = wait(e, e.post("/api/cad/picture", json=put).json()["job"])
    assert r["state"] == "done", r["error"]
    m = r["result"]
    assert m["from_picture"] and m["measure"]["size"] == [40, 40, 40] and m["measure"]["closed"] and "guessed" in m["warnings"][0]
    assert [x["name"] for x in e.get("/api/cad", params={"project": name}).json()["models"]] == ["fox"]
    r = wait(e, e.post("/api/cad/picture", json={**put, "longest": 13}).json()["job"])
    assert r["state"] == "failed" and "plain background" in r["error"]
    assert e.post("/api/cad/picture", json={**put, "longest": 5000}).status_code in (400, 422)
    assert e.post("/api/cad/remove", json={"project": name, "name": "fox"}).status_code == 200
    assert e.get("/api/cad", params={"project": name}).json()["models"] == []
    assert e.post("/api/art/remove", json={"project": name, "name": "picture-1.png"}).json()["items"][0]["name"] != "picture-1.png"
    assert not (pj.root() / name / "art" / "picture-1.png").exists()


# ---------- Engineering from the chat page

def say(e, text):
    """What the frame does: a /command answers at once; plain words become a job, followed to its end."""
    r = e.post("/api/cmd", json={"text": text})
    assert r.status_code == 200, r.text
    d = r.json()
    while d.get("job"):
        j = wait(e, d["job"])
        done = e.post("/api/cmd/done", json={"job": d["job"], "action": d["action"]}).json()
        assert j["state"] == "done" or done.get("failed"), j
        if d["action"] != "command" or done.get("failed"):
            return {**{k: v for k, v in d.items() if k not in ("job", "action")}, **done}
        d = done
    return d


def test_chat_commands(e):
    from engineering import commands as cmd
    # the page: only the chat page may show it in a frame; the rest stays closed
    t = TestClient(main.app, base_url="http://localhost:8083")
    r = t.get("/embed")
    assert r.status_code == 200 and "frame-ancestors http://localhost:8080 http://127.0.0.1:8080" in r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in t.get("/").headers["content-security-policy"]
    assert "frame-ancestors 'none'" in t.get("/embed.js").headers["content-security-policy"]
    assert t.post("/api/cmd", json={"text": "/help"}).status_code == 401
    js = t.get("/embed.js").text
    assert "innerHTML" not in js and "CHAT.includes(ev.origin)" in js and "/api/cmd/run" in js
    # typed commands
    assert cmd.parse("hello") is None
    assert cmd.parse("/new device Desk Lamp: a USB-C lamp") == ("new", {"kind": "device", "name": "Desk Lamp", "text": "a USB-C lamp"})
    assert cmd.parse("/new Gadget") == ("new", {"kind": "other", "name": "Gadget", "text": ""})
    assert cmd.parse("/3d bracket: L shape, two M3 holes") == ("3d", {"name": "bracket", "text": "L shape, two M3 holes"})
    assert cmd.parse("/flash /dev/ttyUSB0") == ("upload", {"port": "/dev/ttyUSB0"})
    assert "/build" in say(e, "/help")["text"]
    assert e.post("/api/cmd", json={"text": "/nope"}).json()["detail"].startswith("There is no /nope")
    assert e.post("/api/cmd", json={"text": "/build"}).status_code == 400  # no project open, or the open one is gone
    # a change waits for Run, which works once
    d = say(e, "/new device Chat Lamp: A USB-C desk lamp with an ESP32.")
    assert d["propose"] and "Chat Lamp" in d["what"] and "Chat Lamp" not in [p["name"] for p in pj.projects()]
    r = e.post("/api/cmd/run", json={"id": d["propose"]}).json()
    assert r["project"] == "Chat Lamp" and pj.card("Chat Lamp")["kind"] == "device" and cmd.current() == "Chat Lamp"
    assert e.post("/api/cmd/run", json={"id": d["propose"]}).status_code == 400
    assert e.post("/api/cmd/run", json={"id": "made-up"}).status_code == 400
    assert e.get("/api/cmd").json()["project"] == "Chat Lamp"
    # looking runs at once
    assert "Chat Lamp" in say(e, "/projects")["text"] and "(open)" in say(e, "/list")["text"]
    s = say(e, "/status")
    assert "Chat Lamp" in s["text"] and "ESP32" in s["text"] and "propose" not in s
    assert e.post("/api/cmd", json={"text": "/describe"}).status_code == 400
    d = say(e, "/describe A lamp with a dimmer.")
    e.post("/api/cmd/run", json={"id": d["propose"]})
    assert pj.card("Chat Lamp")["description"] == "A lamp with a dimmer."
    assert e.post("/api/cmd", json={"text": "/lcsc 25804"}).status_code == 400
    assert "Make the 3D model bracket of Chat Lamp" in say(e, "/3d bracket: an L bracket")["what"]
    # the board, for building
    assert "esp32dev" in e.post("/api/cmd", json={"text": "/setup toaster"}).json()["detail"]
    d = say(e, "/setup S3 arduino")
    assert d["what"] == "Use the board ESP32-S3 DevKitC-1 of Chat Lamp with arduino"
    assert "ESP32-S3" in e.post("/api/cmd/run", json={"id": d["propose"]}).json()["text"]
    # a job: the build is proposed, runs on Run, and comes back in a few lines
    d = say(e, "/build")
    assert d["what"] == "Build the firmware of Chat Lamp"
    r = e.post("/api/cmd/run", json={"id": d["propose"]}).json()
    assert r["job"] and r["action"] == "build"
    wait(e, r["job"])
    assert e.post("/api/cmd/done", json={"job": r["job"], "action": "build"}).json()["text"]
    # plain words go to the model, which picks one action; questions are answered from the project
    assert "Chat Lamp" in say(e, "list my projects")["text"]
    assert say(e, "please build it")["what"] == "Build the firmware of Chat Lamp"
    assert say(e, "how warm will the LED get?")["text"]
    d = say(e, "what is the weather")  # nothing fits: the model's sentence, and nothing runs
    assert d["text"] == "Sure." and "propose" not in d and "job" not in d
    # everyday phrases need no model: they are answered at once
    for words, action in (("Hey, can you list my projects please?", "projects"), ("what can you do", "help"), ("compile the code", "build"),
                          ("Could you flash it to the board now", "upload"), ("check my schematic", "erc"), ("Yes, do it!", "yes"), ("never mind", "no"),
                          ("Show me the status", "status")):
        assert cmd.quick(words) == (action, {}), words
    assert cmd.quick("can you open the chat-lamp project") == ("open", {"project": "Chat Lamp"})
    for words in ("build a new enclosure", "open the schematic", "stop the LED from flickering", "delete chat lamp", "now"):
        assert cmd.quick(words) is None, words
    # "yes" never runs a change: it shows Run again, and the older button is spent. "no" drops it
    d = e.post("/api/cmd", json={"text": "compile it"}).json()
    again = e.post("/api/cmd", json={"text": "yes"}).json()
    assert again["what"] == d["what"] and again["propose"] != d["propose"] and "job" not in again
    assert e.post("/api/cmd/run", json={"id": d["propose"]}).status_code == 400
    assert "will not run" in say(e, "never mind")["text"]
    assert e.post("/api/cmd/run", json={"id": again["propose"]}).status_code == 400
    # several steps in one message: each change has its own Run, and later steps use the new project
    d = say(e, "please start night light, then board esp32, then see that it does compile")
    assert "Night Light" in d["what"] and len(d["later"]) == 2 and cmd.current() == "Chat Lamp"
    e.post("/api/cmd/run", json={"id": d["propose"]})
    s2 = e.post("/api/cmd/next", json={"id": d["next"]}).json()
    assert s2["what"] == "Use the board ESP32 DevKit (ESP32-WROOM-32) of Night Light"
    assert e.post("/api/cmd/next", json={"id": d["next"]}).status_code == 400
    e.post("/api/cmd/run", json={"id": s2["propose"]})
    s3 = e.post("/api/cmd/next", json={"id": s2["next"]}).json()
    assert s3["what"] == "Build the firmware of Night Light" and "next" not in s3
    # something missing is asked for, and the next message is read together with the question
    d = say(e, "use another board toaster")
    assert "Which board" in d["text"] and "propose" not in d
    assert "Which board" in cmd.recent()[-1][1]
    say(e, "garble this, whatever board it is")
    asked = fake_ollama_last()
    assert "Earlier messages:" in asked and "Which board" in asked, asked
    assert "no answer that could be used" in say(e, "garble this")["text"]
    e.post("/api/projects/delete", json={"name": "Night Light"})
    cmd.set_current("Chat Lamp")
    # open, delete and bring back; the open project follows
    new(e, "Other Box", "enclosure", "A box")
    assert say(e, "/open other")["project"] == "Other Box"
    assert e.post("/api/cmd", json={"text": "/open zzz"}).status_code == 400
    d = say(e, "delete chat lamp")
    assert d["what"].startswith("Move the project Chat Lamp to Deleted")
    e.post("/api/cmd/run", json={"id": d["propose"]})
    assert "Chat Lamp" not in [p["name"] for p in pj.projects()] and cmd.current() == "Other Box"
    d = say(e, "/restore chat lamp")
    assert e.post("/api/cmd/run", json={"id": d["propose"]}).json()["text"] == "Chat Lamp is back."
    # what a frame showed is kept for the saved chat, and only in a safe shape
    k = "c" * 32
    assert e.post("/api/cmd/log", json={"key": k, "entry": {"q": "/build", "lines": [{"kind": "text", "text": "Built."}]}}).status_code == 200
    assert e.get("/api/cmd/log", params={"key": k}).json()["entry"]["lines"] == [{"kind": "text", "text": "Built."}]
    assert e.get("/api/cmd/log", params={"key": "../x"}).json()["entry"] is None
    assert e.post("/api/cmd/log", json={"key": "x", "entry": {}}).status_code == 422
    assert e.post("/api/cmd/log", json={"key": k, "entry": {"lines": "no"}}).status_code == 400
    # summaries
    assert cmd.summary("erc", {"errors": 1, "problems": [{"severity": "error", "text": "Pin not connected"}]}).startswith("ERC: 1 errors, 0 warnings")
    assert cmd.summary("build", {"ok": False, "errors": ["main.c:3: x"], "trouble": ""}) == "The build failed.\n- main.c:3: x"
    for name in ("Chat Lamp", "Other Box"):
        e.post("/api/projects/delete", json={"name": name})


def test_origin_of_project_files_and_the_topics_field(e):
    p = new(e, "Origin test")

    def of(path):
        return next(f for f in e.get("/api/project", params={"name": p}).json()["files"] if f["path"] == path)["origin"]
    folder = pj.project_dir(p)
    (folder / "sources").mkdir(exist_ok=True)
    (folder / "sources" / "chip.txt").write_text("a datasheet")
    (folder / "cad").mkdir(exist_ok=True)
    (folder / "cad" / "box.scad").write_text("cube(1);")
    (folder / "MINE.md").write_text("# Mine")
    assert (of("sources/chip.txt"), of("cad/box.scad"), of("MINE.md")) == ("obtained", "ai", "me")
    assert e.post("/api/file/origin", json={"project": p, "path": "cad/box.scad", "value": "me"}).status_code == 200
    assert of("cad/box.scad") == "me" and e.get("/api/file", params={"project": p, "path": "cad/box.scad"}).json()["origin"] == "me"
    assert e.post("/api/file/origin", json={"project": p, "path": "cad/box.scad", "value": "x"}).status_code in (400, 422)
    assert e.post("/api/file/origin", json={"project": p, "path": "../x", "value": "me"}).status_code in (400, 404)
    # topics show in My Space's own frame; this page only says which project it is
    r = e.get("/")
    assert "http://localhost:8081" in r.headers["content-security-policy"] and 'id="p-topics"' in r.text
    js = e.get("/eng.js").text
    assert ":8081/tag" in js and 'f.dataset.item = "engineering:" + name' in js
