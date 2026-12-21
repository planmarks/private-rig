"""Whose turn it is to use the AI models. With "one at a time" (the usual setting) only one model and one task run on the
whole computer: Chat, My Space and Engineering wait for each other, and the models of the last task leave the memory
before the next one loads. With "in parallel" nothing waits and Ollama keeps several models.

The programs run as different users that must not read each other's files. They share only a lock on an empty file that
belongs to root and that none of them can write (see install.sh), so nothing private can pass through it."""
import asyncio
import contextlib
import os
import threading
import time

import httpx

from . import config, status

try:
    import fcntl
except ImportError:  # Windows: the programs do not share a lock there
    fcntl = None

LOCK = os.environ.get("LOCALAI_TURN", "/run/local-ai.lock")
KEEP_ONE, KEEP_MANY = "3m", "10m"  # how long Ollama keeps a model after its last answer
_mine = threading.Lock()  # between the threads of this program


class TooBig(Exception):
    """The model cannot fit in this computer's memory now."""


def _try():
    """An open file that holds the turn, True when there is no shared file, or None when another program has the turn."""
    if not fcntl:
        return True
    try:
        f = open(LOCK, "rb")
    except OSError:
        return True  # not installed with a lock: each program then only waits for itself
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def _take():
    if not _mine.acquire(blocking=False):
        return None
    got = None
    try:
        got = _try()
    finally:
        if got is None:
            _mine.release()
    return got


def _give(got):
    if got is not True:
        got.close()  # closing the file also ends the lock
    _mine.release()


@contextlib.contextmanager
def turn(one, stop=lambda: False, waiting=lambda: None):
    """Waits for the turn when one is set. Raises InterruptedError when stop() says so."""
    if not one:
        yield
        return
    got = _take()
    if got is None:
        waiting()
    while got is None:
        if stop():
            raise InterruptedError
        time.sleep(0.2)
        got = _take()
    try:
        yield
    finally:
        _give(got)


@contextlib.asynccontextmanager
async def aturn(one, longest=300):
    """The same for My Space. Raises TimeoutError after the longest wait in seconds."""
    if not one:
        yield
        return
    until, got = time.monotonic() + longest, _take()
    while got is None:
        if time.monotonic() > until:
            raise TimeoutError
        await asyncio.sleep(0.2)
        got = _take()
    try:
        yield
    finally:
        _give(got)


def make_room(model):
    """Asks Ollama to let go of every other model, and checks that this one can fit at all."""
    full = model if ":" in model else model + ":latest"
    try:
        with httpx.Client(base_url=config.OLLAMA, timeout=20, trust_env=False) as c:
            loaded = [m.get("name") or m.get("model") or "" for m in c.get("/api/ps").json().get("models") or []]
            for n in loaded:
                if n and n not in (model, full):
                    c.post("/api/generate", json={"model": n, "keep_alive": 0})
            if model in loaded or full in loaded:
                return
            size = next((m.get("size", 0) for m in c.get("/api/tags").json().get("models") or []
                         if m.get("name") in (model, full)), 0)
    except (httpx.HTTPError, ValueError, AttributeError):
        return  # the call that follows says what is wrong
    r = status.ram()
    if not r or not size:
        return
    free = r["total"] - r["used"] + sum(g.get("total") or 0 for g in status.gpu())
    if size > free:
        raise TooBig(f"The model {model} needs about {size / 1e9:.1f} GB, but only {free / 1e9:.1f} GB is free on this computer. "
                     "Close some programs, or choose a smaller model in the settings.")
