import io
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import auth, config
from app import extract
from private import files, main, store

ROOT = files.ROOT


@pytest.fixture(scope="module")
def c():
    ROOT.mkdir(exist_ok=True)
    for n in files.TOP:
        (ROOT / n).mkdir(exist_ok=True)
    old = (config.STATE / "auth.json").read_text() if (config.STATE / "auth.json").exists() else None
    auth.set_password("private test pw")
    store.setup()
    t = TestClient(main.app, base_url="http://localhost:8081")
    r = t.post("/api/login", json={"password": "private test pw"})
    t.headers["Authorization"] = "Bearer " + r.json()["token"]
    yield t
    if old:
        (config.STATE / "auth.json").write_text(old)


def up(c, d, name, raw=b"x"):
    return c.post("/api/upload", params={"dir": d, "name": name}, content=raw)


def test_needs_login_and_local_host(c):
    t = TestClient(main.app, base_url="http://localhost:8081")
    for p in ("/api/list", "/api/raw?path=a", "/api/search?q=a", "/api/trash"):
        assert t.get(p).status_code == 401
    assert t.post("/api/upload?dir=&name=a", content=b"x").status_code == 401
    tok = c.headers["Authorization"]
    assert t.get("/api/list", headers={"Cookie": "session=" + tok[7:]}).status_code == 401  # cookies do not count
    assert t.get("/api/list", headers={"Authorization": tok, "Host": "evil.example"}).status_code == 403
    assert "set-cookie" not in t.post("/api/login", json={"password": "private test pw"}).headers
    assert t.get("/").status_code == 200 and t.get("/../app/auth.py").status_code == 404


@pytest.mark.parametrize("p", ["..", "../x", "inbox/../..", "/etc/passwd", "inbox//x", ".obsidian", ".trash", "inbox/.x", "a\\b",
                               "inbox/a\nb", "inbox/ a", "C:\\x"])
def test_bad_paths(c, p):
    (ROOT / ".obsidian").mkdir(exist_ok=True)
    assert c.get("/api/list", params={"path": p}).status_code == 400
    assert c.get("/api/raw", params={"path": p}).status_code == 400
    assert c.post("/api/trash", json={"path": p}).status_code == 400
    assert up(c, p, "a.txt").status_code == 400
    assert up(c, "inbox", p).status_code == 400 or p == ".."


def test_links_are_refused(c, tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    try:
        os.symlink(tmp_path, ROOT / "inbox/link", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    assert c.get("/api/raw", params={"path": "inbox/link/secret.txt"}).status_code == 400
    assert "link" not in [x["name"] for x in c.get("/api/list?path=inbox").json()]
    assert not [p for p, _ in files.walk() if "secret" in p]
    (ROOT / "inbox/link").unlink()


def test_upload_never_overwrites(c):
    assert up(c, "inbox", "a.bin", b"1").json()["path"] == "inbox/a.bin"
    assert up(c, "inbox", "a.bin", b"2").json()["path"] == "inbox/a (2).bin"
    assert c.get("/api/raw?path=inbox/a.bin").content == b"1"
    assert not list((ROOT / "inbox").glob(".tmp-*"))
    assert up(c, "nope", "a").status_code == 400


def test_too_big_or_full(c, monkeypatch):
    monkeypatch.setattr(files, "MAX", 3)
    assert up(c, "inbox", "big", b"12345").status_code == 413
    monkeypatch.setattr(files, "MAX", 99)
    monkeypatch.setattr(files, "room", lambda s: False)
    assert up(c, "inbox", "big", b"1").status_code == 507
    assert not (ROOT / "inbox/big").exists()


def test_edit_conflict_and_undo(c):
    p = c.post("/api/note", json={"dir": "notes", "name": "Plan"}).json()["path"]
    f = c.get("/api/file", params={"path": p}).json()
    assert p == "notes/Plan.md" and f["edit"]
    h = c.post("/api/save", json={"path": p, "text": "one", "hash": f["hash"]}).json()["hash"]
    h = c.post("/api/save", json={"path": p, "text": "two", "hash": h}).json()["hash"]
    (ROOT / p).write_bytes(b"from obsidian")
    assert c.post("/api/save", json={"path": p, "text": "three", "hash": h}).status_code == 409
    assert (ROOT / p).read_bytes() == b"from obsidian"
    store.scan()
    v = c.get("/api/versions", params={"path": p}).json()
    texts = [c.get("/api/version", params={"path": p, "id": x["id"]}).json()["text"] for x in v]
    assert texts == ["from obsidian", "two", "one", ""]
    new = c.post("/api/move", json={"path": p, "dir": "projects", "name": "Plan B.md"}).json()["path"]
    assert len(c.get("/api/versions", params={"path": new}).json()) == 4


def test_windows_line_ends_stay(c):
    (ROOT / "notes/crlf.txt").write_bytes(b"a\r\nb")
    h = c.get("/api/file?path=notes/crlf.txt").json()["hash"]
    c.post("/api/save", json={"path": "notes/crlf.txt", "text": "a\nc", "hash": h})
    assert (ROOT / "notes/crlf.txt").read_bytes() == b"a\r\nc"


def test_move_rules(c):
    c.post("/api/folder", json={"dir": "projects", "name": "One"})
    c.post("/api/folder", json={"dir": "projects/One", "name": "Two"})
    mv = lambda p, d, n="": c.post("/api/move", json={"path": p, "dir": d, "name": n}).status_code
    assert mv("projects/One", "projects/One/Two") == 400 and mv("projects", "inbox") == 400
    up(c, "projects", "m.txt")
    up(c, "inbox", "m.txt")
    assert mv("projects/m.txt", "inbox") == 400 and mv("projects/m.txt", "inbox", "../x") == 400
    assert mv("projects/m.txt", "projects/One/Two") == 200


def test_trash_restore_purge(c):
    p = c.post("/api/note", json={"dir": "projects/One", "name": "Gone"}).json()["path"]
    h = c.get("/api/file", params={"path": p}).json()["hash"]
    c.post("/api/save", json={"path": p, "text": "zebrafish facts", "hash": h})
    store.scan()
    assert c.get("/api/search?q=zebrafish").json()
    i = c.post("/api/trash", json={"path": "projects/One"}).json()["id"]
    assert not c.get("/api/search?q=zebrafish").json() and not (ROOT / "projects/One").exists()
    store.scan()
    assert not c.get("/api/search?q=zebrafish").json()  # the trash is not searched
    c.post("/api/folder", json={"dir": "projects", "name": "One"})
    new = c.post("/api/restore", json={"id": i}).json()["path"]
    assert new == "projects/One (2)"
    assert len(c.get("/api/versions", params={"path": new + "/Gone.md"}).json()) == 2
    i = c.post("/api/trash", json={"path": new}).json()["id"]
    assert c.post("/api/purge", json={"id": "../../x"}).status_code == 400
    assert c.post("/api/purge", json={"id": i}).status_code == 200
    assert not (ROOT / ".trash" / i).exists() and not [x for x in c.get("/api/trash").json() if x["id"] == i]
    with store.db() as d:
        assert not d.execute("select 1 from versions where path like ?", (f"trash:{i}%",)).fetchall()


def docx(text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="urn:w"><w:p><w:r><w:t>' + text + "</w:t></w:r></w:p></w:document>")
    return b.getvalue()


def test_search_inside_files(c):
    up(c, "business", "Contract.docx", docx("The walrus agreement"))
    up(c, "me", "cv.txt", "Õppisin Tartu ülikoolis, walrus".encode())
    up(c, "inbox", "broken.docx", b"not a zip")
    up(c, "inbox", "photo.jpg", b"\xff\xd8\xff")
    store.scan()
    s = lambda q, sp="": [x["path"] for x in c.get("/api/search", params={"q": q, "space": sp}).json()]
    assert set(s("walrus")) == {"business/Contract.docx", "me/cv.txt"}
    assert s("walrus", "business") == ["business/Contract.docx"] and s("walr agre") == ["business/Contract.docx"]
    assert s("oppisin") == ["me/cv.txt"] and s("photo") == ["inbox/photo.jpg"]
    assert s('"') == [] and s("walrus OR NEAR(") == [] and s("*") == []
    assert store.state("inbox/broken.docx") == "failed" and store.state("inbox/photo.jpg") == "name"
    hit = c.get("/api/search?q=agreement").json()[0]["snippet"]
    assert "\x02agreement\x03" in hit
    (ROOT / "me/cv.txt").unlink()
    store.scan()
    assert s("walrus") == ["business/Contract.docx"]


def test_xml_tricks_are_ignored(tmp_path):
    (tmp_path / "s.txt").write_text("TOPSECRET")
    evil = f'<!DOCTYPE a [<!ENTITY x SYSTEM "{(tmp_path / "s.txt").as_uri()}">]><w:p xmlns:w="urn:w"><w:t>&x;hi</w:t></w:p>'
    p = tmp_path / "e.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", evil)
    try:
        assert "TOPSECRET" not in extract.text(str(p))
    except Exception as e:
        assert "TOPSECRET" not in str(e)


def test_pdf(tmp_path):
    stream = b"BT /F1 24 Tf 72 700 Td (Narwhal report) Tj ET"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (i, o)
    x = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in pos)
    out += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x
    (tmp_path / "a.pdf").write_bytes(out)
    assert "Narwhal report" in extract.text(str(tmp_path / "a.pdf"))


def test_web_program_has_no_private_routes():
    from app import main as web
    import app
    src = "".join(p.read_text(encoding="utf-8") for p in __import__("pathlib").Path(app.__file__).parent.glob("*.py"))
    assert "import private" not in src and "from private" not in src
    assert not [r for r in web.app.routes if "upload" in getattr(r, "path", "") and r.path != "/api/library/upload"]


# ---------- Ask

def asked(c, question, scope="both", before=()):
    import json
    r = c.post("/api/ask", json={"question": question, "scope": scope, "before": list(before)})
    assert r.status_code == 200
    rows = [json.loads(x) for x in r.text.splitlines()]
    return rows, "".join(x.get("text", "") for x in rows), rows[-1]


@pytest.fixture()
def notes(c):
    made = {"me/Rent.md": "# Flat\nThe rental contract of my flat ends on 31 May 2027.",
            "business/Rent.md": "# Office\nThe rental contract of the office ends on 1 March 2028.",
            "portfolio/Cafe/Cafe.md": "# Coffee shop website\nRole: designer.",
            "inbox/Rent.md": "The rental contract in the inbox is secret.",
            "business/Old/Rent.md": "The rental contract of the office ends on 5 May 2019."}
    for p, t in made.items():
        (ROOT / p).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / p).write_text(t)
    store.scan()
    yield
    for p in made:
        (ROOT / p).unlink(missing_ok=True)
    store.scan()


def test_portfolio_is_business(c):
    assert "portfolio" in [x["name"] for x in c.get("/api/list?space=business").json()]
    assert "portfolio" not in [x["name"] for x in c.get("/api/list?space=personal").json()]


def test_ask_needs_login_and_good_input(c):
    t = TestClient(main.app, base_url="http://localhost:8081")
    assert t.post("/api/ask", json={"question": "x", "scope": "both"}).status_code == 401
    assert t.get("/api/models").status_code == 401
    assert c.post("/api/ask", json={"question": "x", "scope": "inbox"}).status_code == 422
    assert c.post("/api/ask", json={"question": " ", "scope": "both"}).status_code == 400


def test_ask_stays_in_the_chosen_part(c, notes):
    def paths(scope):
        return {s["path"] for s in asked(c, "When does the rental contract end?", scope)[2]["sources"]}
    assert "me/Rent.md" in paths("personal") and "business/Rent.md" in paths("business")
    assert {p.split("/")[0] for p in paths("personal")} <= set(files.SPACES["personal"])
    assert {p.split("/")[0] for p in paths("business")} <= set(files.SPACES["business"])
    assert "inbox/Rent.md" not in paths("both") and "me/Rent.md" in paths("both")


def test_only_chosen_text_reaches_the_model(c, notes, monkeypatch):
    import fake_ollama
    sent = []
    old = fake_ollama.reply
    monkeypatch.setattr(fake_ollama, "reply", lambda b: (sent.append(str(b["messages"])), old(b))[1])
    asked(c, "When does the rental contract end?", "personal")
    assert any("31 May 2027" in s for s in sent)
    assert not any("March 2028" in s or "secret" in s for s in sent)


def test_old_files_come_last(notes):
    from private import ask
    got = ask.find("When does the office rental contract end?", [], "business")
    assert got[0]["path"] == "business/Rent.md" and {x["path"]: x["old"] for x in got}["business/Old/Rent.md"]


def test_ask_by_folder_name_and_accents(c, notes):
    from private import ask
    assert [x["path"] for x in ask.find("What is in my portfolio?", [], "business")] == ["portfolio/Cafe/Cafe.md"]
    (ROOT / "notes/p.md").write_text("M\u00e4rt likes b\u00f5rsch.", encoding="utf-8")
    store.scan()
    assert ask.find("mart", [], "personal")[0]["path"] == "notes/p.md"
    (ROOT / "notes/p.md").unlink()
    store.scan()


def test_ask_cites_and_nothing_found(c, notes):
    _, text, end = asked(c, "rental contract", "personal")
    assert "[1]" in text and end["done"] and end["sources"][0]["used"]
    _, text, end = asked(c, "zzqqxx", "personal")
    assert end["sources"] == [] and "found nothing" in text


def test_follow_up_uses_the_question_before(c, notes):
    _, _, end = asked(c, "And what about it?", "personal", [{"q": "When does the rental contract end?", "a": "In May [1]."}])
    assert end["sources"][0]["path"] == "me/Rent.md"


def test_passages_fit(c):
    from private import ask
    assert all(len(p) <= ask.PASSAGE + 1 for p in ask.split("x" * 5000 + "\n" + "word " * 2000 + "\n# H\ntext"))
    for i in range(12):
        (ROOT / f"notes/big{i}.md").write_text("walrus fact. " * 400)
    store.scan()
    got = ask.find("walrus", [], "personal")
    assert 3 < len(got) and sum(len(x["text"]) for x in got) <= ask.TOTAL
    assert max([x["path"] for x in got].count(x["path"]) for x in got) <= ask.PER_FILE
    for i in range(12):
        (ROOT / f"notes/big{i}.md").unlink()
    store.scan()


def test_cloud_models_are_refused(c, monkeypatch):
    import fake_ollama
    from private import ask
    monkeypatch.setitem(fake_ollama.MODELS, "big:8b", 4_800_000_000)
    big = {"size": 5_000_000_000}
    assert ask._local({"name": "qwen3.5:9b", **big})
    for m in ({"name": "qwen3.5:cloud", **big}, {"name": "gpt-oss:120b-cloud", **big}, {"name": "a", "size": 380},
              {"name": "a", "remote_host": "https://ollama.com:443", **big}, {"name": "e", "capabilities": ["embedding"], **big}):
        assert not ask._local(m)
    assert c.post("/api/model", json={"name": "qwen3.5:cloud"}).status_code == 400
    assert c.post("/api/model", json={"name": "big:8b"}).status_code == 200
    assert c.get("/api/models").json()["chosen"] == "big:8b"


def test_each_part_of_my_space_has_its_own_model(c, monkeypatch):
    import fake_ollama
    from private import ask
    monkeypatch.setitem(fake_ollama.MODELS, "big:8b", 4_800_000_000)
    monkeypatch.setitem(fake_ollama.MODELS, "eyes:4b", 3_300_000_000)
    assert c.post("/api/model", json={"name": "big:8b"}).status_code == 200  # Ask, as before
    d = c.get("/api/models").json()
    assert set(d["tools"]) == {"ask", "actions", "food", "labs", "docs", "links", "home"}
    assert d["per"] == {"ask": "big:8b", "actions": "", "food": "", "labs": "", "docs": "", "links": "", "home": ""}  # the others follow Ask
    assert c.post("/api/model", json={"tool": "food", "name": "eyes:4b"}).status_code == 200
    names = [*fake_ollama.MODELS]
    assert ask.choose(names, "food") == "eyes:4b" and ask.choose(names, "labs") == ask.choose(names) == "big:8b"
    assert c.post("/api/model", json={"name": "qwen3.5:4b"}).status_code == 200  # changing Ask keeps food's own
    assert c.get("/api/models").json()["per"]["food"] == "eyes:4b" and ask.choose(names, "actions") == "qwen3.5:4b"
    assert c.post("/api/model", json={"tool": "food", "name": ""}).status_code == 200  # back to following Ask
    assert ask.choose(names, "food") == "qwen3.5:4b"
    assert c.post("/api/model", json={"tool": "food", "name": "qwen3.5:cloud"}).status_code == 400
    assert c.post("/api/model", json={"tool": "nope", "name": "big:8b"}).status_code == 400
    assert c.post("/api/model", json={"tool": "ask", "name": ""}).status_code == 400
    assert "frame-ancestors http://localhost:8080" in c.get("/models").headers["content-security-policy"]
    assert c.get("/models.js").status_code == 200


def test_ask_when_ollama_is_off_or_replaced(c, monkeypatch):
    from private import ask
    monkeypatch.setattr(config, "OLLAMA", "http://127.0.0.1:9")
    assert "not running" in asked(c, "hello rent")[2]["error"]
    monkeypatch.setattr(ask, "_stranger", lambda: True)
    assert "nothing was sent" in asked(c, "hello rent")[2]["error"]


def page_names(path):
    """The names a page script makes at its top level."""
    import re
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"(?:async\s+)?function\s+(\w+)", line)
        if m:
            out.add(m[1])
        m = re.match(r"(?:let|const|var)\s+(.*)", line)
        if not m:
            continue
        depth, start = 0, True
        text = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", "''", m[1])  # strings out
        for i, ch in enumerate(text):  # a name starts the line or follows a comma outside brackets
            if start and depth == 0:
                n = re.match(r"\s*([A-Za-z_$][\w$]*)", text[i:])
                if n:
                    out.add(n[1])
                start = False
            depth += ch in "([{" or -(ch in ")]}")
            start = start or (ch == "," and depth == 0)
    return out


def test_page_scripts_share_no_names():
    """space.js, business.js and incognito.js run on one page: a name made twice stops the later file from loading."""
    from pathlib import Path
    web = Path(__file__).resolve().parent.parent / "private" / "web"
    s, b, i, d, h, l = (page_names(web / f) for f in ("space.js", "business.js", "incognito.js", "dossier.js", "household.js", "letters.js"))
    assert not s & b and not s & i and not b & i and not d & (s | b | i) and not h & (s | b | i | d) and not l & (s | b | i | d | h)


def test_note_with_text(c):
    """A transcript from the chat page is saved as a note with its text."""
    r = c.post("/api/note", json={"dir": "inbox", "name": "Transcript 2026-12-05 10.30", "text": "Hello.\r\nSecond line."})
    assert r.status_code == 200 and r.json()["path"] == "inbox/Transcript 2026-12-05 10.30.md"
    assert (ROOT / "inbox/Transcript 2026-12-05 10.30.md").read_text(encoding="utf-8") == "Hello.\nSecond line."
    assert c.post("/api/note", json={"dir": "inbox", "name": "a/b"}).status_code == 400
    (ROOT / "inbox/Transcript 2026-12-05 10.30.md").unlink()


def test_stats_count_folders_files_and_room(c):
    before = c.get("/api/stats").json()
    assert up(c, "inbox", "s1.txt", b"12345").status_code == 200
    assert c.post("/api/folder", json={"dir": "notes", "name": "Stats test"}).status_code == 200
    (ROOT / "notes" / ".hidden.json").write_text("{}")  # hidden files are not counted
    after = c.get("/api/stats").json()
    assert after["files"] == before["files"] + 1 and after["bytes"] == before["bytes"] + 5
    assert after["folders"] == before["folders"] + 1
    (ROOT / "notes" / ".hidden.json").unlink()
