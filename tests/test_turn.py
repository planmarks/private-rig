"""One AI task and one model at a time, or side by side when the user says so."""
import asyncio
import threading
import time

import pytest

import fake_ollama
from app import config, jobs, llm, speech, status, turn, voice


@pytest.fixture(autouse=True)
def usual():
    yield
    config.update(lambda s: s.update(parallel=False))


def _overlap(n=2):
    """Starts n jobs and returns how many ran at the same time at most."""
    now, most, lock = [0], [0], threading.Lock()

    def work(job):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.4)
        with lock:
            now[0] -= 1
        return {"text": "ok"}
    js = [jobs.start("ask", work) for _ in range(n)]
    end = time.time() + 15
    while any(j.status in ("waiting", "running") for j in js) and time.time() < end:
        time.sleep(0.05)
    assert [j.status for j in js] == ["done"] * n
    return most[0]


def test_one_at_a_time_or_side_by_side():
    assert _overlap() == 1
    config.update(lambda s: s.update(parallel=True))
    assert _overlap() == 2
    config.update(lambda s: s.update(parallel=False))
    assert _overlap() == 1


def test_another_program_has_the_turn(monkeypatch):
    busy = [True]
    monkeypatch.setattr(turn, "_try", lambda: None if busy[0] else True)
    j = jobs.start("ask", lambda job: {"text": "ok"})
    time.sleep(0.6)
    assert j.status == "waiting"
    k = jobs.start("ask", lambda job: 1)
    j.cancel()  # a waiting job can be stopped
    time.sleep(0.6)
    assert j.status == "stopped" and k.status == "waiting"
    busy[0] = False
    time.sleep(0.8)
    assert k.status == "done"

    async def wait():
        async with turn.aturn(True, longest=0.3):
            pass
    busy[0] = True
    with pytest.raises(TimeoutError):
        asyncio.run(wait())
    busy[0] = False
    asyncio.run(wait())
    assert not turn._mine.locked()


def test_the_turn_is_given_back_after_an_error():
    with pytest.raises(ValueError):
        with turn.turn(True):
            raise ValueError
    assert not turn._mine.locked()


def test_other_models_leave_first(monkeypatch):
    m = config.load()["models"]["chat"]
    monkeypatch.setattr(fake_ollama, "LOADED", [m, "other:9b"])
    fake_ollama.UNLOADED.clear()
    speech._loaded["small"], voice._loaded["int8"] = object(), object()
    llm.chat("chat", [{"role": "user", "content": "hi"}])
    assert fake_ollama.UNLOADED == ["other:9b"] and not speech._loaded and not voice._loaded
    config.update(lambda s: s.update(parallel=True))
    fake_ollama.UNLOADED.clear()
    voice._loaded["int8"] = object()
    llm.chat("chat", [{"role": "user", "content": "hi"}])
    assert not fake_ollama.UNLOADED and voice._loaded
    voice._loaded.clear()


def test_a_model_that_cannot_fit_is_refused(monkeypatch):
    m = config.load()["models"]["chat"]
    monkeypatch.setattr(fake_ollama, "LOADED", [])
    monkeypatch.setattr(status, "ram", lambda: {"used": 8 * 2**30 - 1000, "total": 8 * 2**30})
    monkeypatch.setattr(status, "gpu", lambda: [])
    with pytest.raises(llm.LLMError, match="only 0.0 GB is free"):
        llm.chat("chat", [{"role": "user", "content": "hi"}])
    monkeypatch.setattr(fake_ollama, "LOADED", [m])  # it is in memory already
    llm.chat("chat", [{"role": "user", "content": "hi"}])


def test_idle_speech_models_leave(monkeypatch):
    voice._loaded["int8"] = object()
    voice._used[0] = time.time()
    assert not voice.release(180) and voice._loaded
    voice._used[0] -= 200
    assert voice.release(180) and not voice._loaded
    speech._loaded["small"] = object()
    x = speech.Live("small", "")
    speech._live[x.id] = x
    assert not speech.release()  # somebody is talking
    speech._live.pop(x.id)
    assert speech.release()
