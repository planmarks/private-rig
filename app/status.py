"""Readings for the panel on the right: processor, memory, graphics card and the models Ollama has loaded."""
import glob
import json
import threading
import time
from pathlib import Path

import httpx

from . import config

GPU_FILE = Path("/run/local-ai-stats/gpu.json")  # written by local-ai-gpu.service, which may see the card; this program may not
_cpu = {"last": None, "value": None}
_lock = threading.Lock()


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def _ticks():
    """(idle, total) time of all cores since start, or None."""
    line = _read("/proc/stat").split("\n", 1)[0].split()
    if len(line) < 5 or line[0] != "cpu":
        return None
    n = [int(x) for x in line[1:9]]
    return n[3] + n[4], sum(n)


def cpu():
    """Percent busy since the last reading, over all cores."""
    now = _ticks()
    if not now:
        return None
    with _lock:
        last = _cpu["last"]
    if not last:  # the first time there is nothing to compare with, so take a second reading a moment later
        time.sleep(0.25)
        last, now = now, _ticks()
    with _lock:
        _cpu["last"] = now
        if now[1] > last[1]:
            _cpu["value"] = round(100 * (1 - (now[0] - last[0]) / (now[1] - last[1])))
        return _cpu["value"]


def ram():
    m = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        if k in ("MemTotal", "MemAvailable"):
            m[k] = int(v.split()[0]) * 1024
    if len(m) < 2:
        return None
    return {"used": m["MemTotal"] - m["MemAvailable"], "total": m["MemTotal"]}


def gpu():
    """[{name, busy, used, total, temp}]. Memory in bytes, busy in percent."""
    try:
        if time.time() - GPU_FILE.stat().st_mtime < 15:
            return json.loads(GPU_FILE.read_text())["gpus"]
    except (OSError, ValueError, KeyError):
        pass
    out = []
    for d in glob.glob("/sys/class/drm/card[0-9]*/device"):
        busy, used, total = (_read(f"{d}/{f}").strip() for f in ("gpu_busy_percent", "mem_info_vram_used", "mem_info_vram_total"))
        if busy.isdigit() and total.isdigit() and int(total) >= 2**30:
            out.append({"name": "AMD graphics", "busy": int(busy), "used": int(used or 0), "total": int(total), "temp": None})
    return out


def nvidia():
    """Used by the helper service. Returns [] when there is no NVIDIA card."""
    import shutil
    import subprocess
    exe = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    try:
        r = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = []
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        p = [x.strip() for x in line.split(",")]
        if len(p) == 5:
            num = lambda x: int(x) if x.isdigit() else None  # noqa: E731
            out.append({"name": p[0][:60], "busy": num(p[1]), "used": (num(p[2]) or 0) * 2**20, "total": (num(p[3]) or 0) * 2**20, "temp": num(p[4])})
    return out if r.returncode == 0 else None


def ollama():
    """Is Ollama on, and which models sit in memory now."""
    try:
        with httpx.Client(base_url=config.OLLAMA, timeout=2, trust_env=False) as c:
            r = c.get("/api/ps")
            r.raise_for_status()
            models = r.json().get("models") or []
    except (httpx.HTTPError, ValueError):
        return {"on": False, "loaded": []}
    return {"on": True, "loaded": [{"name": m.get("name", "")[:80], "size": m.get("size", 0), "vram": m.get("size_vram", 0),
                                    "until": m.get("expires_at", "")} for m in models]}


def watch(out):
    """The helper service: write the graphics card readings every 2 seconds."""
    first = nvidia()
    if first is None:
        print("No NVIDIA card or driver. AMD cards are read by Local AI itself.")
        return
    out = Path(out)
    while True:
        got = nvidia()
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps({"gpus": got or []}))
        tmp.replace(out)
        time.sleep(2)


if __name__ == "__main__":
    import sys
    watch(sys.argv[1] if len(sys.argv) > 1 else str(GPU_FILE))
