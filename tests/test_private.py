import io
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import auth, config
from private import extract, files, main, store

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
        assert not d.execute("select 1 from versions where path like 'trash:%'").fetchall()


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
    assert not [r for r in web.app.routes if "upload" in getattr(r, "path", "")]
