import struct
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, main, speech

RATE = speech.RATE


@pytest.fixture(scope="module")
def client():
    auth.set_password("speech test pw")
    auth._fails.clear()
    t = TestClient(main.app)
    assert t.post("/api/login", json={"password": "speech test pw"}).status_code == 200
    return t


class Seg:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


class Fake:
    """A pretend Whisper: one "sentence" for every 4 seconds of sound, named by where it starts in the whole recording."""
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, language=None, beam_size=1, vad_filter=True, condition_on_previous_text=False, initial_prompt=None):
        self.calls.append({"seconds": len(audio) / RATE, "language": language, "beam": beam_size, "prompt": initial_prompt})
        at = round(audio[0] * 32768 / 100) if len(audio) else 0  # each sample holds its own second in the recording
        n = int(len(audio) / RATE // 4) + (1 if len(audio) % (4 * RATE) >= RATE // 2 else 0)
        return iter([Seg(i * 4, min(i * 4 + 4, len(audio) / RATE), f" s{at + i * 4} ") for i in range(n)]), None


def sound(seconds, start=0):
    """Pretend sound: each sample holds its own second (times 100), so the fake can tell where in the recording it is."""
    n = int(seconds * RATE)
    return struct.pack(f"<{n}h", *[(start * RATE + i) // RATE * 100 for i in range(n)])


@pytest.fixture()
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(speech, "model", lambda name, small=False: f)
    monkeypatch.setattr(speech, "prepare", lambda *a: None)
    yield f
    speech._live.clear()


def test_settings_and_status(client, fake):
    s = client.get("/api/speech").json()
    assert s["model"] == "small" and s["language"] == "" and "et" in s["languages"] and any(m["id"] == "large-v3-turbo" for m in s["models"])
    assert client.post("/api/speech/settings", json={"model": "huge", "language": ""}).status_code == 400
    assert client.post("/api/speech/settings", json={"model": "tiny", "language": "xx"}).status_code == 400
    assert client.post("/api/speech/settings", json={"model": "tiny", "language": "et"}).json()["language"] == "et"
    assert config.load()["speech"] == {"model": "tiny", "language": "et", "preview": "small"}  # the preview is kept when not sent
    client.post("/api/speech/settings", json={"model": "small", "language": ""})


def test_once(client, fake):
    r = client.post("/api/speech/once", content=sound(9), headers={"Content-Type": "application/octet-stream"})
    assert r.json() == {"text": "s0 s4 s8"} and fake.calls[-1]["beam"] == 5  # careful for a whole recording
    assert client.post("/api/speech/once", content=sound(0.1), headers={"Content-Type": "application/octet-stream"}).json() == {"text": ""}
    # JSON is not sound, and sound goes only to the sound addresses
    assert client.post("/api/speech/once", json={"a": 1}).status_code == 415
    assert client.post("/api/ask", content=b"x" * 10, headers={"Content-Type": "application/octet-stream"}).status_code == 415
    assert client.post("/api/speech/once", content=b"x" * 10, headers={"Content-Type": "application/octet-stream", "Origin": "http://evil.example"}).status_code == 403


def test_once_needs_login():
    t = TestClient(main.app)
    assert t.post("/api/speech/once", content=sound(1), headers={"Content-Type": "application/octet-stream"}).status_code == 401
    assert t.get("/api/speech").status_code == 401


def wait(i):
    for _ in range(200):
        if not speech._live[i].busy:
            return
        time.sleep(0.01)


def test_live_settles_old_sentences(client, fake):
    i = client.post("/api/speech/live", json={"model": "tiny", "language": "en"}).json()["id"]
    sent = 0
    for _ in range(9):  # 18 seconds, 2 at a time
        r = client.post(f"/api/speech/live/{i}/audio", content=sound(2, sent), headers={"Content-Type": "application/octet-stream"})
        assert r.status_code == 200
        sent += 2
        wait(i)
    d = client.get(f"/api/speech/live/{i}").json()
    assert d["seconds"] == 18 and d["settled"].startswith("s0 s4") and d["tail"]  # the older sentences are settled
    assert max(c["seconds"] for c in fake.calls) <= 16  # each pass looks only at the part that is not settled
    assert fake.calls[-1]["language"] == "en" and fake.calls[-1]["prompt"]  # settled text guides the next pass
    end = client.post(f"/api/speech/live/{i}/stop", json={}).json()
    assert end["seconds"] == 18 and end["error"] == "" and end["text"].split() == ["s0", "s4", "s8", "s12", "s16"]
    assert client.get(f"/api/speech/live/{i}").status_code == 400  # it is gone


def test_live_limits(client, fake):
    assert client.post("/api/speech/live", json={"model": "nope", "language": ""}).status_code == 400
    a = client.post("/api/speech/live", json={}).json()["id"]
    b = client.post("/api/speech/live", json={}).json()["id"]
    assert client.post("/api/speech/live", json={}).status_code == 400  # two at a time
    assert client.post("/api/speech/live/" + "0" * 32 + "/audio", content=b"\0\0", headers={"Content-Type": "application/octet-stream"}).status_code == 400
    assert client.post("/api/speech/live/nothex/audio", content=b"\0\0", headers={"Content-Type": "application/octet-stream"}).status_code == 415
    for x in (a, b):
        assert client.post(f"/api/speech/live/{x}/stop", json={}).json()["text"] == ""


def test_live_error_is_shown(client, monkeypatch):
    def broken(name, small=False):
        raise speech.Bad("Speech to text is not installed. Run the installer again.")
    monkeypatch.setattr(speech, "model", broken)
    monkeypatch.setattr(speech, "prepare", lambda *a: None)
    i = client.post("/api/speech/live", json={}).json()["id"]
    client.post(f"/api/speech/live/{i}/audio", content=sound(1), headers={"Content-Type": "application/octet-stream"})
    wait(i)
    assert "not installed" in client.get(f"/api/speech/live/{i}").json()["error"]
    assert "not installed" in client.post(f"/api/speech/live/{i}/stop", json={}).json()["error"]
    assert client.post("/api/speech/once", content=sound(1), headers={"Content-Type": "application/octet-stream"}).status_code == 400


def test_chat_scripts_share_no_names():
    """app.js and speech.js run on one page: a name made twice stops the second file from loading."""
    from test_private import page_names
    from pathlib import Path
    web = Path(__file__).resolve().parent.parent / "web"
    assert not page_names(web / "app.js") & page_names(web / "speech.js")


def test_page_scripts_load_before_login():
    t = TestClient(main.app)
    assert t.get("/speech.js").status_code == 200  # the login page loads it too
    assert t.get("/mic.js").status_code == 401  # only used after signing in


TALTECH = "TalTechNLP/whisper-large-v3-turbo-et-verbatim-2604"


def test_hugging_face_model_choice(client, fake):
    assert speech.valid(TALTECH) and speech.valid("tiny")
    for bad in ("x", "a/../b", "../x/y", "a/b/c", "/a", "a b/c", "a/" + "b" * 100):
        assert not speech.valid(bad), bad
        assert client.post("/api/speech/settings", json={"model": bad, "language": ""}).status_code in (400, 422)
    s = client.post("/api/speech/settings", json={"model": TALTECH, "language": "et"}).json()
    assert s["model"] == TALTECH and s["models"][0]["id"] == TALTECH and s["models"][0]["hf"] and not s["models"][0]["ready"]
    assert client.post("/api/speech/live", json={"model": TALTECH, "language": "et"}).status_code == 200
    speech._live.clear()
    client.post("/api/speech/settings", json={"model": "small", "language": ""})


def test_hugging_face_files(tmp_path, monkeypatch):
    import huggingface_hub
    asked = {}

    def fake_download(repo, cache_dir, allow_patterns):
        asked.update(repo=repo, patterns=allow_patterns)
        return str(tmp_path / repo.replace("/", "_"))
    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_download)
    (tmp_path / "a_ct2" / "ct2").mkdir(parents=True)
    (tmp_path / "a_ct2" / "ct2" / "model.bin").write_bytes(b"x")  # like TalTech's: in a ct2 folder
    assert speech._fetch("a/ct2").endswith("ct2") and asked["repo"] == "a/ct2"
    assert "ct2/model.bin" in asked["patterns"] and not any("safetensors" in p or p == "*" for p in asked["patterns"])  # only what faster-whisper needs
    (tmp_path / "a_top").mkdir()
    (tmp_path / "a_top" / "model.bin").write_bytes(b"x")
    assert speech._fetch("a/top") == str(tmp_path / "a_top")
    (tmp_path / "a_none").mkdir()
    with pytest.raises(speech.Bad, match="faster-whisper"):
        speech._fetch("a/none")


def test_transcribe_has_its_own_panel():
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
    activity = page[page.index('<aside id="status"'):page.index("</aside>", page.index('<aside id="status"'))]
    trans = page[page.index('<aside id="trans"'):page.index("</aside>", page.index('<aside id="trans"'))]
    assert 'id="to-trans"' in page and "tr-go" not in activity
    for part in ("tr-go", "tr-model", "tr-lang", "tr-text"):
        assert f'id="{part}"' in trans


def test_big_model_gets_live_words_from_a_quick_one(client, monkeypatch):
    """A big model takes seconds a pass: a quick model writes the live words, the big one settles them later."""
    big, quick = Fake(), Fake()
    monkeypatch.setattr(speech, "model", lambda name, small=False: quick if small else big)
    monkeypatch.setattr(speech, "prepare", lambda *a: None)
    assert client.post("/api/speech/settings", json={"model": "medium", "language": "et", "preview": "nope"}).status_code == 400
    assert client.post("/api/speech/settings", json={"model": "medium", "language": "et", "preview": "base"}).json()["preview"] == "base"
    i = client.post("/api/speech/live", json={"model": "medium", "language": "et", "preview": "base"}).json()["id"]
    x = speech._live[i]
    assert x.preview == "base"

    def send(seconds, start):
        client.post(f"/api/speech/live/{i}/audio", content=sound(seconds, start), headers={"Content-Type": "application/octet-stream"})
        for _ in range(300):
            if not x.busy and not x.peeking:
                return
            time.sleep(0.01)
    send(5, 0)
    d = client.get(f"/api/speech/live/{i}").json()
    assert d["tail"].split() == ["s0", "s4"] and not d["settled"] and d["preview"] == "Base" and not big.calls  # live words, quickly
    for s in range(5, 21, 2):
        send(2, s)
    d = client.get(f"/api/speech/live/{i}").json()
    assert big.calls and d["settled"].startswith("s0 s4")  # the big model settled the older sentences
    assert d["text"].split() == ["s0", "s4", "s8", "s12", "s16", "s20"][: len(d["text"].split())]
    end = client.post(f"/api/speech/live/{i}/stop", json={}).json()
    assert end["text"].split() == ["s0", "s4", "s8", "s12", "s16", "s20"] and end["error"] == ""
    # small models need no preview
    assert speech.preview_for("small", "base") == "" and speech.preview_for("medium", "") == "" and speech.preview_for(TALTECH, "small") == "small"
    client.post("/api/speech/settings", json={"model": "small", "language": "", "preview": "small"})
    speech._live.clear()
