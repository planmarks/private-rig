"""Pictures from a description, as a small program of its own: the image helper.

It runs stable-diffusion.cpp's sd-cli with Z-Image Turbo on the graphics card, one picture at a time. It gets the
graphics card and the model files, but no other files and no internet. Engineering sends it a description (and for
"make it look real", a picture of a 3D model) and gets a PNG back.

The models need about 6.5 GB of memory while a picture is made, so nothing is kept loaded: before each picture the
helper asks Ollama to let go of its models, and sd-cli ends after each picture. Only Engineering knows the key.
"""
import base64
import hmac
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

HOME = Path(os.environ.get("LOCALAI_SD_HOME", "/opt/local-ai/sd"))
MODELS = {  # what each file is, and its name in the models folder
    "diffusion": "z_image_turbo-Q4_K.gguf",
    "vae": "ae.safetensors",
    "llm": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
}
SIZES = {(768, 768), (1024, 1024), (1024, 768), (768, 1024), (512, 512)}
SECONDS = 1200
PROGRESS = re.compile(r"\|\s*(\d+)/(\d+)\s*-")


def key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "images-key").is_file():
        return (Path(d) / "images-key").read_text().strip()
    return os.environ.get("LOCALAI_IMAGES_KEY", "")


@app.middleware("http")
async def guard(req: Request, call_next):
    k = key()
    if len(k) < 32 or not hmac.compare_digest(req.headers.get("x-images-key", ""), k):
        return JSONResponse({"detail": "Not allowed"}, 403)
    if req.method != "POST" or not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"detail": "JSON only"}, 415)
    size = req.headers.get("content-length", "")
    if not size.isdigit() or int(size) > 12_000_000:
        return JSONResponse({"detail": "Too long"}, 413)
    return await call_next(req)


def binary():
    own = os.environ.get("LOCALAI_SD")
    if own:
        return [sys.executable, own] if own.endswith(".py") else [own]
    p = HOME / "sd-cli"
    return [str(p)] if p.is_file() else None


_help = {}


def flags():
    """The option names this sd-cli has, read from its own help once: {output, seed, init, strength}."""
    if _help:
        return _help
    try:
        r = subprocess.run(binary() + ["-h"], capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
        text = r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired, TypeError):
        text = ""
    has = lambda f: re.search(r"(?<![\w-])" + re.escape(f) + r"(?![\w-])", text) is not None  # noqa: E731
    _help.update(output="--output" if has("--output") else "-o", seed="--seed" if has("--seed") else "-s",
                 init="--init-img" if has("--init-img") else "-i" if has("-i") else "",
                 strength="--strength" if has("--strength") else "", offload="--offload-to-cpu" if has("--offload-to-cpu") else "")
    return _help


def files():
    return {k: HOME / "models" / v for k, v in MODELS.items()}


def missing():
    if not binary():
        return "stable-diffusion.cpp"
    gone = [v.name for v in files().values() if not v.is_file()]
    return ", ".join(gone)


def free_ollama():
    """Asks Ollama to let go of the models it holds, so the graphics card and the memory are free."""
    try:
        with httpx.Client(base_url=config.OLLAMA, timeout=20, trust_env=False) as c:
            for m in (c.get("/api/ps").json().get("models") or [])[:10]:
                name = m.get("name") or m.get("model")
                if name:
                    c.post("/api/generate", json={"model": name, "keep_alive": 0})
    except (httpx.HTTPError, ValueError, AttributeError):
        pass  # Ollama may be off: then nothing is held


_lock = threading.Lock()
_job = {"id": "", "state": "idle"}


def _run(job, prompt, width, height, seed, init, strength):
    f = files()
    with tempfile.TemporaryDirectory(prefix="img-") as t:
        out = Path(t) / "out.png"
        fl = flags()
        cmd = binary() + ["--diffusion-model", str(f["diffusion"]), "--vae", str(f["vae"]), "--llm", str(f["llm"]),
                          "-p", prompt, "--cfg-scale", "1.0", "--steps", "8", "-W", str(width), "-H", str(height),
                          fl["seed"], str(seed), fl["output"], str(out)] + ([fl["offload"]] if fl["offload"] else [])
        if init:
            if not (fl["init"] and fl["strength"]):
                job.update(state="failed", error="This version of the image model cannot start from a picture.")
                return
            src = Path(t) / "in.png"
            src.write_bytes(init)
            cmd += [fl["init"], str(src), fl["strength"], f"{strength:.2f}"]
        job["step"] = "Freeing the graphics card"
        free_ollama()
        job["step"] = "Loading the image model"
        log = []
        try:
            p = subprocess.Popen(cmd, cwd=t, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace", env={k: v for k, v in os.environ.items()
                                      if k in ("PATH", "LANG", "HOME", "SYSTEMROOT", "TEMP", "TMP", "LOCALAI_SD_LOG") or k.startswith("VK_")})
        except OSError as e:
            job.update(state="failed", error=f"The image model did not start: {e}")
            return
        start = time.time()
        try:
            for line in iter(p.stdout.readline, ""):
                log.append(line.rstrip()[:300])
                m = PROGRESS.search(line)
                if m:
                    job.update(step="Drawing", done=int(m.group(1)), total=int(m.group(2)))
                elif "decod" in line.lower():
                    job["step"] = "Finishing the picture"
                if job.get("cancel") or time.time() - start > SECONDS:
                    p.kill()
                    job.update(state="failed", error="Stopped." if job.get("cancel") else "It took too long.")
                    return
            p.wait(timeout=60)
        finally:
            if p.poll() is None:
                p.kill()
        if p.returncode != 0 or not out.is_file():
            low = "\n".join(log[-40:]).lower()
            if "out of memory" in low or "erroroutofdevicememory" in low or "failed to allocate" in low:
                why = "The graphics card ran out of memory. Close other programs that use it, or choose a smaller picture."
            elif "vulkan" in low and ("no device" in low or "failed" in low):
                why = "The image model did not find the graphics card (Vulkan). Check the NVIDIA driver: run vulkaninfo --summary."
            else:
                why = "The image model stopped: " + "\n".join(log[-6:])[-500:]
            job.update(state="failed", error=why)
            return
        job.update(state="done", png=base64.b64encode(out.read_bytes()).decode(), seconds=round(time.time() - start))


class Draw(BaseModel):
    prompt: str = Field(min_length=3, max_length=3000)
    width: int = 768
    height: int = 768
    seed: int = Field(-1, ge=-1, le=2**31 - 1)
    init: str = Field("", max_length=11_000_000)  # a PNG, base64
    strength: float = Field(0.6, ge=0.2, le=0.95)


class Ask(BaseModel):
    id: str = Field(max_length=32)


@app.post("/status")
def status():
    gone = missing()
    return {"ready": not gone, "missing": gone, "model": "Z-Image Turbo (4-bit)", "busy": _job["state"] == "running"}


@app.post("/draw")
def draw(b: Draw):
    gone = missing()
    if gone:
        return JSONResponse({"detail": f"The image model is not installed ({gone}). Run the installer with --images: "
                                       "sudo bash install.sh --images"}, 503)
    if (b.width, b.height) not in SIZES:
        return JSONResponse({"detail": "Choose a size from the list."}, 400)
    init = b""
    if b.init:
        try:
            init = base64.b64decode(b.init, validate=True)
        except ValueError:
            return JSONResponse({"detail": "The starting picture is not readable."}, 400)
        if not init.startswith(b"\x89PNG\r\n\x1a\n"):
            return JSONResponse({"detail": "The starting picture must be a PNG."}, 400)
    with _lock:
        if _job["state"] == "running":
            return JSONResponse({"detail": "Another picture is being made. Wait for it."}, 409)
        seed = b.seed if b.seed >= 0 else secrets.randbelow(2**31)
        _job.clear()
        _job.update(id=secrets.token_hex(8), state="running", step="Waiting", done=0, total=8, seed=seed, started=time.time())
        job = _job
    threading.Thread(target=lambda: _guarded(job, b.prompt, b.width, b.height, seed, init, b.strength), daemon=True).start()
    return {"id": job["id"], "seed": seed}


def _guarded(job, *a):
    try:
        _run(job, *a)
    except Exception as e:  # noqa: BLE001 - the job must end either way
        job.update(state="failed", error=f"The image model failed: {e}")


@app.post("/job")
def job_state(b: Ask):
    j = _job
    if not b.id or j.get("id") != b.id:
        return JSONResponse({"detail": "There is no such picture."}, 404)
    out = {k: j.get(k) for k in ("state", "step", "done", "total", "error", "seed", "seconds")}
    if j["state"] == "done":
        out["png"] = j.get("png", "")
    return out


@app.post("/cancel")
def cancel(b: Ask):
    if _job.get("id") == b.id and _job["state"] == "running":
        _job["cancel"] = True
    return {"ok": True}
