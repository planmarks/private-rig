"""AI jobs: one at a time, or a few side by side when the user chose that in Options (app/turn.py)."""
import logging
import queue
import secrets
import threading
import time

from . import activity, config, desktop, turn

log = logging.getLogger("localai")
NAMES = {"ask": "Question", "title": "Chat title", "download": "Model download", "library": "Library download", "geonews": "Geonews map"}
_jobs: dict = {}
# downloads have their own line, so they do not block questions
_lines = {"main": queue.Queue(maxsize=20), "download": queue.Queue(maxsize=20)}


class Job:
    def __init__(self, kind, fn):
        self.id, self.kind, self.fn = secrets.token_urlsafe(9), kind, fn
        self.status, self.steps, self.result, self.error = "waiting", [], None, None
        self.created, self._stop = time.time(), threading.Event()
        self.seen = 0  # when a page last asked about it with you looking (app/desktop.py)

    def step(self, text):
        # a changing percentage replaces the last line instead of adding a new one
        def head(t):
            return t.rsplit(" ", 1)[0] if t.endswith("%") else t

        if self.steps and head(self.steps[-1]) == head(text):
            self.steps[-1] = text
            activity.replace(self.id, text)
        else:
            self.steps = (self.steps + [text])[-60:]
            activity.add("step", text, self.id)
        self.check()

    def cancelled(self):
        return self._stop.is_set()

    def check(self):
        if self.cancelled():
            raise InterruptedError

    def cancel(self):
        self._stop.set()

    def view(self):
        return {k: getattr(self, k) for k in ("id", "kind", "status", "steps", "result", "error")}


def start(kind, fn, line="main") -> Job:
    done = [j for j in list(_jobs.values()) if j.status in ("done", "failed", "stopped")]
    for j in sorted(done, key=lambda j: j.created)[:-30]:
        _jobs.pop(j.id, None)
    job = Job(kind, fn)
    _jobs[job.id] = job
    try:
        _lines[line].put_nowait(job)
    except queue.Full:
        _jobs.pop(job.id)
        raise
    return job


def get(i):
    return _jobs.get(i)


def cancel(kind):
    for j in list(_jobs.values()):
        if j.kind == kind:
            j.cancel()


def active(kind):
    """The id of a waiting or running job of this kind."""
    return next((j.id for j in list(_jobs.values()) if j.kind == kind and j.status in ("waiting", "running")), None)


def _run(j, one):
    from .llm import LLMError
    from .netguard import FetchError

    if j.cancelled():
        j.status = "stopped"
        return
    name, began = NAMES.get(j.kind, j.kind.capitalize()), time.time()
    try:
        with turn.turn(one, j.cancelled, lambda: activity.add("job", f"{name} waits: My Space or Engineering is using the AI", j.id)):
            j.status, began = "running", time.time()
            activity.add("job", f"{name} started", j.id)
            j.result = j.fn(j)
        j.status = "done"
    except InterruptedError:
        j.status = "stopped"
    except (LLMError, FetchError) as e:
        j.error, j.status = str(e), "failed"
    except Exception:
        log.exception("job %s failed", j.kind)
        j.error, j.status = "Something went wrong. See the log: journalctl -u local-ai", "failed"
    took = f"{time.time() - began:.0f} s"
    activity.add("error" if j.status == "failed" else "job",
                 {"done": f"{name} finished in {took}", "stopped": f"{name} stopped after {took}"}.get(j.status, f"{name} failed: {j.error}"), j.id)
    desktop.finished(j)


SIDE_BY_SIDE = 3  # at most, when jobs may run in parallel


def _worker(line, ai):
    """ai: this line uses the models. Downloads do not, and never wait for them."""
    others = []
    while True:
        j = line.get()
        others = [t for t in others if t.is_alive()]
        if ai and config.load()["parallel"]:
            while len(others) >= SIDE_BY_SIDE:
                others[0].join(0.2)
                others = [t for t in others if t.is_alive()]
            t = threading.Thread(target=_run, args=(j, False), daemon=True)
            t.start()
            others.append(t)
            continue
        for t in others:  # the setting was just changed back: what still runs ends first
            t.join()
        _run(j, ai)


for _name, _line in _lines.items():
    threading.Thread(target=_worker, args=(_line, _name == "main"), daemon=True).start()
