"""Looks at the computer and suggests a model. Needs only plain Python, so the installer can run it first."""
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys

# model, size in GB
MODELS = {"qwen3.5:0.8b": 1.3, "qwen3.5:2b": 2.7, "qwen3.5:4b": 3.3, "qwen3.5:9b": 6.6, "qwen3.5:27b": 17}


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def suggest(ram, vram):
    """ram and vram in GB. The biggest model that should still answer at a useful speed."""
    if vram >= 20 and ram >= 12:
        return "qwen3.5:27b"
    if vram >= 7.5 and ram >= 6:
        return "qwen3.5:9b"
    if vram >= 3.7 or ram >= 15:  # without a graphics card this is slow but works
        return "qwen3.5:4b"
    if vram >= 2.8 or ram >= 7:
        return "qwen3.5:2b"
    return "qwen3.5:0.8b"


def nvidia():
    exe = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        name, _, mb = line.rpartition(",")
        if name and mb.strip().isdigit():
            out.append({"name": name.strip()[:60], "gb": round(int(mb) / 1024, 1)})
    return out


def amd():
    """Separate AMD cards. Small built-in ones borrow normal memory and are left out."""
    out = []
    for f in glob.glob("/sys/class/drm/card[0-9]*/device/mem_info_vram_total"):
        n = _read(f).strip()
        if n.isdigit() and int(n) >= 3.5 * 2**30:
            out.append({"name": "AMD graphics", "gb": round(int(n) / 2**30, 1)})
    return out


def look():
    m = re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo"))
    ram = round(int(m[1]) / 2**20, 1) if m else 0
    cards = nvidia() or amd()
    cpu = re.search(r"model name\s*:\s*(.+)", _read("/proc/cpuinfo"))
    vendors = [_read(f).strip() for f in glob.glob("/sys/class/drm/card[0-9]/device/vendor")]
    model = suggest(ram, max([c["gb"] for c in cards], default=0))
    return {"cpu": cpu[1][:60] if cpu else platform.machine(), "cores": os.cpu_count() or 1, "ram": ram, "cards": cards,
            "driver_missing": "0x10de" in vendors and not nvidia(), "free": round(shutil.disk_usage("/").free / 1e9),
            "model": model, "model_gb": MODELS[model]}


if __name__ == "__main__":
    h = look()
    if "--json" in sys.argv:
        print(json.dumps(h))
    elif "--model" in sys.argv:
        print(h["model"], int(h["model_gb"] + 8))
    else:
        print(f"   Processor:     {h['cpu']}, {h['cores']} threads")
        print(f"   Memory:        {h['ram']} GB")
        for c in h["cards"]:
            print(f"   Graphics card: {c['name']}, {c['gb']} GB")
        if not h["cards"]:
            print("   Graphics card: none that can be used. The AI will run on the processor, which is slow.")
        if h["driver_missing"]:
            print("   There is an NVIDIA card, but its driver is missing.")
            print("   To fix it: sudo ubuntu-drivers install, restart, then run this installer again.")
        print(f"   Free disk:     {h['free']} GB")
        print(f"   Suggested AI model: {h['model']} ({h['model_gb']} GB)")
