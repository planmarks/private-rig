"""Long work (reading sources, writing documentation, downloading a model) runs here, one model job at a time, so the
page can be closed and opened again while it goes on."""
import secrets
import threading
import time
import traceback

from app import turn

from . import brain
from . import projects as pj

_jobs, _lock = {}, threading.Lock()
KEEP = 3600


def start(what, project, work, gpu=True):
    """work(progress, stop) returns the result; progress(step, partial=text) shows how it goes. Returns the job's id."""
    i = secrets.token_hex(8)
    job = {"id": i, "what": what, "project": project, "state": "waiting", "step": "Waiting for the model to be free…",
           "result": None, "error": "", "started": time.time(), "stop": False, "partial": "", "pct": None, "preview": ""}
    with _lock:
        for k in [k for k, j in _jobs.items() if j["state"] in ("done", "failed") and time.time() - j["started"] > KEEP]:
            del _jobs[k]
        if any(j["what"] == what and j["project"] == project and j["state"] in ("waiting", "running") for j in _jobs.values()):
            raise pj.Bad("This is already being done. Wait for it to finish.")
        _jobs[i] = job

    def progress(step=None, partial=None, pct=None, preview=None):
        """The step shown on the page, the text written so far, how much is done in percent, and a rough picture (PNG, base64)."""
        if pct is not None:
            job["pct"] = max(0, min(100, int(pct)))
        if preview:
            job["preview"] = preview
        if step is not None:
            job["step"] = str(step)[:200]
        if partial is not None:
            job["partial"] = partial

    def run():
        try:
            with turn.turn(gpu and not brain.settings()["parallel"], lambda: job["stop"]):
                job.update(state="running", step="Starting…")
                job["result"] = work(progress, lambda: job["stop"])
            job.update(state="done", step="Done.", preview="")
        except InterruptedError:
            job.update(state="failed", error="Stopped.")
        except (brain.Trouble, pj.Bad) as e:
            job.update(state="failed", error=str(e))
        except Exception as e:  # noqa: BLE001 - shown, not hidden
            traceback.print_exc()
            job.update(state="failed", error=f"Something went wrong ({type(e).__name__}).")
    threading.Thread(target=run, daemon=True).start()
    return i


def get(i):
    j = _jobs.get(i)
    if not j:
        raise pj.Bad("That job is gone. Reload the page.")
    return {k: v for k, v in j.items() if k != "stop"}


def stop(i):
    if i in _jobs:
        _jobs[i]["stop"] = True


def running(project=None):
    return [{k: v for k, v in j.items() if k not in ("stop", "preview")} for j in list(_jobs.values())
            if j["state"] in ("waiting", "running") and (project is None or j["project"] == project)]
