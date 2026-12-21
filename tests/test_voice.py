import io
import wave

import pytest
from fastapi.testclient import TestClient

from app import auth, config, main, voice


@pytest.fixture(scope="module")
def client():
    auth.set_password("correct horse battery")
    c = TestClient(main.app)
    auth._fails.clear()
    assert c.post("/api/login", json={"password": "correct horse battery"}).status_code == 200
    return c


@pytest.fixture(autouse=True)
def no_downloads(monkeypatch):
    """Nothing here may download or load the real model."""
    started = []
    monkeypatch.setattr(voice, "prepare", lambda name="": started.append(name))
    monkeypatch.setattr(voice, "download", lambda *a, **k: pytest.fail("a test tried to download"))
    voice._loaded.clear()
    yield started
    voice._loaded.clear()


class FakeKokoro:
    def __init__(self):
        self.said = []

    def create(self, text, voice, speed, lang):
        import numpy as np
        self.said.append((text, voice, speed, lang))
        return np.zeros(2400, dtype="float32"), 24000


def test_answers_become_plain_sentences():
    text = ("## Weather in Tartu\n\n**Tomorrow** it is cloudy, about 4 degrees [1]. See [the forecast](https://example.com/x).\n\n"
            "| Day | Temp |\n|---|:---:|\n| Mon | 4 |\n\n- one\n- two\n\n```\ncode here\n```\n![](/api/thumb/abc.jpg)\nMore at https://example.com")
    t = voice.clean(text)
    assert t == "Weather in Tartu. Tomorrow it is cloudy, about 4 degrees. See the forecast. Day, Temp. Mon, 4. one. two. More at."
    long = " ".join(f"Sentence number {i} is here and it says a few more words." for i in range(40))
    parts = voice.pieces(long)
    assert len(parts[0]) <= voice.FIRST and all(len(p) <= voice.PIECE for p in parts)
    assert " ".join(parts) == voice.clean(long)  # nothing lost
    one = "word " * 300  # one very long sentence is cut at spaces
    assert all(len(p) <= voice.PIECE for p in voice.pieces(one)) and "".join(voice.pieces(one)).replace(" ", "") == one.replace(" ", "") + "."
    assert voice.pieces("") == []
    # each piece can be made while the one before it plays: it is not much longer
    assert all(len(b) <= max(voice.FIRST, len(a) * voice.GROW) for a, b in zip(parts, parts[1:]))


def test_the_title_waits_for_the_voice(monkeypatch):
    from app import chats
    started, talking = [], [True, True, False]
    monkeypatch.setattr(chats.time, "sleep", lambda s: None)
    monkeypatch.setattr(voice, "busy", lambda: talking.pop(0))
    monkeypatch.setattr(chats.jobs, "start", lambda kind, fn: started.append((kind, len(talking))))
    chats._title_later("0" * 16)
    assert started == [("title", 0)]
    monkeypatch.undo()
    voice._talk[0] = 0
    assert not voice.busy()
    voice.pieces("Hello.")
    assert voice.busy()
    voice._talk[0] = 0
    with voice._say:
        assert voice.busy()


def test_settings_and_status(client, no_downloads):
    s = client.get("/api/voice").json()
    assert s["model"] == "fp32" and s["voice"] == "af_heart" and s["speed"] == 1.0
    assert [m["id"] for m in s["models"]] == ["fp32", "int8", "fp16"] and "American English" in s["voices"]
    assert all(v["id"][0] in voice.LANGS for g in s["voices"].values() for v in g)
    called = no_downloads
    try:
        r = client.post("/api/voice/settings", json={"model": "fp16", "voice": "bf_emma", "speed": 1.2})
        assert r.status_code == 200 and r.json()["voice"] == "bf_emma" and called == ["fp16"]
        assert config.load()["voice"] == {"model": "fp16", "voice": "bf_emma", "speed": 1.2}
        for bad in ({"model": "x", "voice": "bf_emma"}, {"model": "int8", "voice": "jf_alpha"}, {"model": "int8", "voice": "af_heart", "speed": 3}):
            assert client.post("/api/voice/settings", json=bad).status_code in (400, 422), bad
    finally:
        client.post("/api/voice/settings", json={"model": "fp32", "voice": "af_heart", "speed": 1.0})


def test_speaking(client, monkeypatch, no_downloads):
    # not downloaded yet: the download starts in the background and the page is told so
    started = no_downloads
    monkeypatch.setattr(voice, "_ready", lambda name: False)
    r = client.post("/api/voice/say", json={"text": "Hello there."})
    assert r.status_code == 409 and "downloaded" in r.json()["detail"] and started == ["fp32"]
    # ready: WAV sound comes back, in the voice's own language
    fake = FakeKokoro()
    monkeypatch.setattr(voice, "_ready", lambda name: True)
    monkeypatch.setitem(voice._loaded, "fp32", fake)
    r = client.post("/api/voice/say", json={"text": "Hello there."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getframerate() == 24000 and w.getnchannels() == 1 and w.getnframes() == 2400
    assert fake.said[-1] == ("Hello there.", "af_heart", 1.0, "en-us")
    pace = {m["id"]: m["pace"] for m in client.get("/api/voice").json()["models"]}
    assert pace["fp32"] is not None and pace["int8"] is None  # Options shows how quick it was
    # Try this voice: a sample sentence in that voice's language
    assert client.post("/api/voice/say", json={"text": "", "voice": "ff_siwis"}).status_code == 200
    assert fake.said[-1][1:] == ("ff_siwis", 1.0, "fr-fr") and "Bonjour" in fake.said[-1][0]
    assert client.post("/api/voice/say", json={"text": "Hi", "voice": "zz_nobody"}).status_code == 409
    assert client.post("/api/voice/say", json={"text": "x" * 1501}).status_code == 422
    assert client.post("/api/voice/pieces", json={"text": "**One.** Two [3]."}).json() == {"pieces": ["One. Two."]}


def test_a_wrong_download_is_thrown_away(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "folder", lambda: tmp_path)
    monkeypatch.setattr(voice, "download", lambda url, path, progress: path.write_bytes(b"not the model"))
    with pytest.raises(voice.Bad):
        voice._get("voices-v1.0.bin", 13, "0" * 64)
    assert not list(tmp_path.iterdir())
    import hashlib
    monkeypatch.setattr(voice, "download", lambda url, path, progress: path.write_bytes(b"right"))
    voice._get("voices-v1.0.bin", 5, hashlib.sha256(b"right").hexdigest())
    assert (tmp_path / "voices-v1.0.bin").read_bytes() == b"right"


def test_page_has_the_speaker():
    out = TestClient(main.app)
    r = out.get("/voice.js")
    assert r.status_code == 200 and "voSpeak" in r.text
    page = out.get("/").text
    assert 'id="voice-on"' in page and 'src="/voice.js"' in page and 'id="vo-voice"' in page
    assert page.index('id="voice-on"') < page.index('id="rec"')  # next to Rec
    assert "media-src blob:" in r.headers["content-security-policy"]  # the voice plays from memory


def test_page_has_the_avatar():
    out = TestClient(main.app)
    page = out.get("/").text
    assert 'id="dash-switch"' in page and 'role="switch"' in page and 'id="avatar"' in page and 'id="av-talk"' in page
    assert page.index('src="/voice.js"') < page.index('src="/visi.js"') < page.index('src="/avatar.js"')
    v = out.get("/visi.js")  # the face, kept here: the page loads nothing from outside
    assert v.status_code == 200 and "VisiCore" in v.text and "MIT License" in v.text and "javascript" in v.headers["content-type"]
    for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "eval(", "new Function"):
        assert bad not in v.text, bad
    a = out.get("/avatar.js")
    assert a.status_code == 200 and "avSpeaks" in a.text and "/api/speech/once" in a.text
    assert "avSpeaks" in out.get("/voice.js").text and 'tell("answer"' in out.get("/app.js").text


def test_avatar_settings(client):
    from app import avatar
    d = client.get("/api/avatar").json()
    assert d["settings"] == avatar.DEFAULTS == d["defaults"]
    s = client.post("/api/avatar", json={"figure": "custom", "head": "loaf", "body": "shrug", "turn": 400, "tint": "#FFAA00",
                                         "pause": 0.1, "gestures": "yes", "mood": "furious", "hearing": "", "evil": 1}).json()["settings"]
    assert (s["figure"], s["head"], s["body"], s["turn"], s["tint"], s["pause"]) == ("custom", "loaf", "shrug", 180, "#ffaa00", 0.6)
    assert s["gestures"] is True and s["mood"] == "calm" and s["hearing"] == "" and "evil" not in s
    assert client.get("/api/avatar").json()["settings"] == s  # kept on the computer
    s = client.post("/api/avatar", json={"figure": "warden", "head": "loaf", "tint": "red"}).json()["settings"]
    assert (s["head"], s["body"], s["tint"]) == ("dome", "square", "#ffaa00")  # a named figure fixes its head and body
    assert client.post("/api/avatar", json={"reset": True}).json()["settings"] == avatar.DEFAULTS
    assert client.post("/api/avatar", json=[1]).status_code == 400
    assert client.post("/api/avatar", content=b"x", headers={"content-type": "application/json"}).status_code == 400
    page = client.get("/").text
    assert 'id="avatar-panel"' in page and 'id="vo-voice"' in page and 'id="voice-panel"' not in page
    assert page.index('id="opt-avatar"') < page.index('id="vo-voice"') < page.index('id="opt-home"')  # the voice is on the avatar's tab
    # the names match the face's own
    v = client.get("/visi.js").text
    for n in [*avatar.FIGURES, *avatar.HEADS, *avatar.BODIES, *avatar.FEELINGS]:
        assert f'"{n}"' in v or f"{n}:" in v, n
