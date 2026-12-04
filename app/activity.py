"""What the program is doing now, for the panel on the right of the page: a short log, and the text the model is writing.

Only kept in memory. It holds no more than the page already shows to whoever is logged in.
"""
import itertools
import re
import threading
import time
from collections import deque

_log: deque = deque(maxlen=300)
_n = itertools.count(1)
_lock = threading.Lock()
_now: dict = {}  # the model call that is running, if any
_last: dict = {}  # the model call that ran last


def add(kind, text, job=""):
    """kind: job, step, model or error."""
    with _lock:
        _log.append({"n": next(_n), "t": time.time(), "kind": kind, "text": str(text)[:400], "job": job})


def replace(job, text):
    """A step that only counts up, such as a download in percent, changes the last line instead of adding one."""
    with _lock:
        for e in reversed(_log):
            if e["job"] == job and e["kind"] == "step":
                e.update(text=str(text)[:400], t=time.time(), replaces=e["n"], n=next(_n))
                return
    add("step", text, job)


def since(n):
    with _lock:
        return [dict(e) for e in _log if e["n"] > n]


def begin(tool, model):
    with _lock:
        _now.clear()
        _now.update(tool=tool, model=model, started=time.time(), text="", thinking="", tokens=0)
    add("model", f"{model} started ({tool})")


def piece(text="", thinking=""):
    with _lock:
        if not _now:
            return
        _now["tokens"] += 1
        if thinking:
            _now["thinking"] = (_now["thinking"] + thinking)[-4000:]
        if text:
            _now["text"] = (_now["text"] + text)[-4000:]


def end(stats=None, error=""):
    with _lock:
        if not _now:
            return
        took = time.time() - _now["started"]
        done = dict(_now, took=took, ended=time.time())
        _now.clear()
        _last.clear()
        _last.update(done)
    s = stats or {}
    count, ns = s.get("eval_count") or done["tokens"], s.get("eval_duration") or 0
    speed = f", {count / (ns / 1e9):.1f} tokens/s" if ns else ""
    read = f", read {s['prompt_eval_count']} tokens" if s.get("prompt_eval_count") else ""
    if error:
        add("error", f"{done['model']} stopped: {error}")
    else:
        add("model", f"{done['model']} wrote {count} tokens in {took:.1f} s{speed}{read}")


def now():
    """The model call that runs now, else the last one. Text inside <think> is shown as thinking."""
    with _lock:
        cur = dict(_now) if _now else dict(_last)
        running = bool(_now)
    if not cur:
        return None
    text, thinking = cur["text"], cur["thinking"]
    m = re.search(r"(?s)<think>(.*?)(</think>|$)", text)
    if m:
        thinking += m[1]
        text = text[:m.start()] + text[m.end():]
    return {"running": running, "tool": cur["tool"], "model": cur["model"], "seconds": round(time.time() - cur["started"] if running else cur["took"], 1),
            "text": text[-1500:], "thinking": thinking[-1500:]}
