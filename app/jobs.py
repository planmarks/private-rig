"""One AI job runs at a time, because the computer cannot handle more."""
import logging
import queue
import secrets
import threading
import time

from . import activity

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


def _worker(line):
    from .llm import LLMError
    from .netguard import FetchError

    while True:
        j = line.get()
        if j.cancelled():
            j.status = "stopped"
            continue
        j.status = "running"
        name, began = NAMES.get(j.kind, j.kind.capitalize()), time.time()
        activity.add("job", f"{name} started", j.id)
        try:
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


for _line in _lines.values():
    threading.Thread(target=_worker, args=(_line,), daemon=True).start()
