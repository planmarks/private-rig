"""The desktop notifier, and what Chat and My Space tell it."""
import json
import time
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_private import c  # noqa: F401

from app import config, desktop, jobs, main, notifier
from private import notify

KEY = {"x-notify-key": "n" * 40}


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv("LOCALAI_NOTIFY_KEY", "n" * 40)
    monkeypatch.setattr(desktop, "_items", [])
    monkeypatch.setattr(desktop, "_asked", 0.0)
    yield
    config.update(lambda s: s.update(desktop=dict(config.DEFAULTS["desktop"])))


def _finish(kind, fn, seen=0):
    j = jobs.start(kind, fn, "download" if kind in ("download", "library") else "main")
    j.seen = time.time() if seen else 0
    end = time.time() + 10
    while j.status in ("waiting", "running") and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.1)
    return j


def test_chat_tells_only_what_is_finished(keyed):
    c8080 = TestClient(main.app)
    assert c8080.get("/api/desktop").status_code == 403
    assert c8080.get("/api/desktop", headers={"x-notify-key": "x" * 40}).status_code == 403
    assert not desktop.running()
    at = c8080.get("/api/desktop", headers=KEY).json()
    assert at["items"] == [] and desktop.running()
    _finish("ask", lambda j: {"tool": "chat", "text": "a private answer"})
    _finish("ask", lambda j: {"tool": "news", "text": "x"})
    _finish("ask", lambda j: {"tool": "space", "text": "x"})
    _finish("title", lambda j: "x")
    _finish("ask", lambda j: {"tool": "chat", "text": "x"}, seen=1)  # you were looking at the page
    _finish("download", lambda j: 1 / 0)
    url = f"/api/desktop?boot={at['boot']}&after={at['last']}"
    d = c8080.get(url, headers=KEY)
    assert [x["title"] for x in d.json()["items"]] == ["Your answer is ready", "Your news digest is ready", "A model download failed"]
    assert "private answer" not in d.text
    assert c8080.get(f"/api/desktop?boot={at['boot']}&after={d.json()['last']}", headers=KEY).json()["items"] == []
    assert len(c8080.get("/api/desktop?boot=" + "0" * 16 + "&after=99", headers=KEY).json()["items"]) == 3  # Chat was restarted
    config.update(lambda s: s["desktop"].update(answers=False))
    _finish("ask", lambda j: {"tool": "chat", "text": "x"})
    assert c8080.get(f"/api/desktop?boot={at['boot']}&after={d.json()['last']}", headers=KEY).json()["items"] == []


def test_space_tells_titles_only_with_the_key(c, keyed):  # noqa: F811
    r = c.post("/api/reminder", json={"text": "Call the bank", "date": date.today().isoformat(), "time": "00:00", "note": "secret note"}).json()
    bare = TestClient(c.app, base_url="http://localhost:8081")
    assert bare.get("/api/desktop").status_code == 403
    assert bare.get("/api/reminders", headers=KEY).status_code == 401  # the key opens nothing else
    d = bare.get("/api/desktop", headers=KEY)
    mine = [x for x in d.json()["items"] if "Call the bank" in x["title"]]
    assert len(mine) == 1 and mine[0]["tab"] == "reminders" and "secret note" not in d.text
    assert c.get("/api/notify/settings").json()["desktop"] == "titles"
    c.post("/api/notify/settings", json={"desktop": "plain"})
    d = bare.get("/api/desktop", headers=KEY)
    assert "bank" not in d.text and "A reminder" in d.text
    c.post("/api/notify/settings", json={"desktop": "off"})
    assert bare.get("/api/desktop", headers=KEY).json()["items"] == []
    assert c.post("/api/notify/settings", json={"desktop": "loud"}).status_code == 422
    c.post("/api/notify/settings", json={"desktop": "titles"})
    c.post("/api/reminder/remove", json={"id": r["id"]})
    assert notify.settings()["desktop"] == "titles"


def test_the_notifier(monkeypatch, tmp_path):
    seen, answers = [], {}
    monkeypatch.setattr(notifier, "show", lambda *a: seen.append(a))
    monkeypatch.setattr(notifier, "ask", lambda base, path, key: answers.get(base))
    monkeypatch.setattr(notifier, "STATE", tmp_path)
    assert notifier.chat("k", {}) == {} and notifier.space("k", ["a"]) == ["a"]  # both programs are off
    answers[notifier.CHAT] = {"boot": "a" * 16, "last": 2, "items": [{"no": 2, "title": "Your answer is ready"}]}
    assert notifier.chat("k", {}) == {"boot": "a" * 16, "last": 2}
    assert seen.pop() == ("Your answer is ready", "Local AI Chat", "http://localhost:8080/")
    answers[notifier.SPACE] = {"items": [{"key": "1:0", "title": "⏰ Call", "tab": "reminders"}, {"key": "2:0", "title": "x", "tab": "../evil"}]}
    shown = notifier.space("k", [])
    assert [s[2] for s in seen] == ["http://localhost:8081/#tab=reminders", "http://localhost:8081/"]
    seen.clear()
    assert notifier.space("k", shown) == shown and not seen  # once each
    answers[notifier.SPACE] = {"items": [{"key": f"n{i}", "title": "x"} for i in range(9)]}
    shown = notifier.space("k", shown)
    assert len(seen) == 1 and seen[0][0].startswith("9 things")
    notifier.save(shown)
    assert notifier.load() == shown and json.loads((tmp_path / "shown.json").read_text()) == shown


def test_the_command_and_the_click(monkeypatch):
    ran = []

    def run(cmd, **k):
        ran.append(cmd)
        return SimpleNamespace(stdout="default\n")
    monkeypatch.setattr(notifier.subprocess, "run", run)
    notifier.show("--help me", "<b>a & b</b>", "http://localhost:8080/")
    end = time.time() + 5
    while len(ran) < 2 and time.time() < end:
        time.sleep(0.02)
    assert ran[0][-3:] == ["--", "--help me", "&lt;b&gt;a &amp; b&lt;/b&gt;"]
    assert ran[1][0] == "systemd-run" and ran[1][-2:] == ["xdg-open", "http://localhost:8080/"]


def test_the_dashboard_and_the_page():
    """Tiles are kept in the chosen order, bad ones are dropped, and every id the scripts use is on the page."""
    import re
    from pathlib import Path
    from app import auth, home
    auth.set_password("correct horse battery")
    c8080 = TestClient(main.app)
    assert c8080.get("/api/home").status_code == 401
    c8080.post("/api/login", json={"password": "correct horse battery"})
    tiles = c8080.get("/api/home").json()["tiles"]
    assert sorted(t["id"] for t in tiles) == ["calendar", "clock", "news", "now", "prices", "today"]
    back = [{**t, "on": t["id"] != "news"} for t in reversed(tiles)]
    got = c8080.post("/api/home", json={"tiles": back}).json()["tiles"]
    assert [t["id"] for t in got] == [t["id"] for t in back] and c8080.get("/api/home").json()["tiles"] == got
    assert len(home.clean([{"id": "evil"}, "x", None])) == 6
    assert c8080.post("/api/options/parallel", json={"parallel": True}).json()["parallel"] is True and config.load()["parallel"]
    c8080.post("/api/options/parallel", json={"parallel": False})
    c8080.post("/api/home", json={"tiles": tiles})
    show = c8080.get("/api/options/desktop").json()["show"]
    assert c8080.post("/api/options/desktop", json={**show, "news": False}).json()["show"]["news"] is False
    c8080.post("/api/options/desktop", json=show)
    web = Path(main.__file__).parent.parent / "web"
    page = (web / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    made = set()
    used = set()
    for f in web.glob("*.js"):
        code = f.read_text(encoding="utf-8")
        used |= set(re.findall(r'\$\("([\w-]+)"\)', code))
        made |= set(re.findall(r'\bid(?: = |: )"([\w-]+)"', code))
    assert not used - ids - made


def test_my_space_keeps_its_own_way_of_running(c):  # noqa: F811
    assert c.get("/api/parallel").json()["parallel"] is False
    assert c.post("/api/parallel", json={"parallel": True}).json()["parallel"] is True
    assert c.get("/api/parallel").json()["parallel"] is True
    c.post("/api/parallel", json={"parallel": False})


def test_the_picture_is_made_ready_for_triposr():
    """The parts of app/shape3d.py that need no TripoSR."""
    from app import shape3d
    np = pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")
    im = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    im.paste((255, 0, 0, 255), (20, 30, 60, 70))
    out = np.asarray(shape3d.framed(shape3d.cut_out(im, None)))
    assert out.shape[0] == out.shape[1] == 48 and tuple(out[0, 0]) == (127, 127, 127) and tuple(out[24, 24]) == (255, 0, 0)
    with pytest.raises(SystemExit):
        shape3d.framed(Image.new("RGBA", (50, 50), (0, 0, 0, 0)))
