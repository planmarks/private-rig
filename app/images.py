"""Pictures from a description, as a small program of its own: the image helper.

It runs stable-diffusion.cpp's sd-cli with Z-Image Turbo or SD-Turbo on the graphics card, one picture at a time. It
gets the graphics card and the model files, but no other files and no internet. Engineering sends it a description (and
for "make it look real", a picture of a 3D model) and gets a PNG back. It also makes 3D shapes from a picture with
TripoSR (app/shape3d.py), on the processor.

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
SHAPE_HOME = Path(os.environ.get("LOCALAI_SHAPE_HOME", "/opt/local-ai/shapes"))
MODELS = {  # files: sd-cli's option for each, and its name in the models folder
    "z-image": {"label": "Z-Image Turbo (4-bit)", "note": "best quality, slower", "steps": 8,
                "files": {"--diffusion-model": "z_image_turbo-Q4_K.gguf", "--vae": "ae.safetensors",
                          "--llm": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"}},
    "sd-turbo": {"label": "SD-Turbo", "note": "quick drafts, simpler pictures, best at 512 × 512", "steps": 4,
                 "files": {"-m": "sd_turbo-f16-q8_0.gguf"}},
}
SHAPE_FILES = ("model.ckpt", "config.yaml", "silueta.onnx")
GRIDS = {"quick": 160, "fine": 256}
SIZES = {(768, 768), (1024, 1024), (1024, 768), (768, 1024), (512, 512)}
SECONDS = 1200
PROGRESS = re.compile(r"\|\s*(\d+)/(\d+)\s*-")
PCT = re.compile(r"^PCT (\d+) (.*)")
PNG_END = b"IEND\xaeB`\x82"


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
                 strength="--strength" if has("--strength") else "", offload="--offload-to-cpu" if has("--offload-to-cpu") else "",
                 preview=has("--preview") and has("--preview-path"))
    return _help


def files(model):
    return {k: HOME / "models" / v for k, v in MODELS[model]["files"].items()}


def missing(model="z-image"):
    if not binary():
        return "stable-diffusion.cpp"
    return ", ".join(v.name for v in files(model).values() if not v.is_file())


def shape_command():
    own = os.environ.get("LOCALAI_SHAPE")  # tests
    if own:
        return [sys.executable, own]
    return [str(SHAPE_HOME / "venv" / "bin" / "python"), str(Path(__file__).with_name("shape3d.py"))]


def shape_missing():
    if not os.environ.get("LOCALAI_SHAPE") and not Path(shape_command()[0]).exists():
        return "TripoSR"
    return ", ".join(f for f in SHAPE_FILES if not (SHAPE_HOME / "models" / f).is_file())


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


def _env():
    return {k: v for k, v in os.environ.items()
            if k in ("PATH", "LANG", "HOME", "SYSTEMROOT", "TEMP", "TMP", "LOCALAI_SD_LOG") or k.startswith("VK_")}


def _watch(job, cmd, folder, each):
    """Runs a program and gives each line to each(). Returns its last lines, or None after it was stopped."""
    log, start = [], time.time()
    try:
        p = subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", env=_env())
    except OSError as e:
        job.update(state="failed", error=f"The model did not start: {e}")
        return None
    ended = []

    def guard():  # loading prints nothing for a while, so stopping cannot wait for the next line
        while p.poll() is None:
            if job.get("cancel") or time.time() - start > SECONDS:
                ended.append("Stopped." if job.get("cancel") else "It took too long.")
                p.kill()
                return
            time.sleep(0.3)
    threading.Thread(target=guard, daemon=True).start()
    try:
        for line in iter(p.stdout.readline, ""):
            log = [*log[-39:], line.rstrip()[:300]]
            each(line)
        p.wait(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
        p.stdout.close()
    if ended:
        job.update(state="failed", error=ended[0])
        return None
    job.update(code=p.returncode, seconds=round(time.time() - start))
    return log


def _run(job, model, prompt, width, height, seed, init, strength):
    with tempfile.TemporaryDirectory(prefix="img-") as t:
        out, peek = Path(t) / "out.png", Path(t) / "preview.png"
        fl = flags()
        cmd = binary() + [x for k, v in files(model).items() for x in (k, str(v))] + [
            "-p", prompt, "--cfg-scale", "1.0", "--steps", str(MODELS[model]["steps"]), "-W", str(width), "-H", str(height),
            fl["seed"], str(seed), fl["output"], str(out)] + ([fl["offload"]] if fl["offload"] else [])
        if fl["preview"]:  # a rough picture after each step, made from the numbers the model works on: costs next to nothing
            cmd += ["--preview", "proj", "--preview-path", str(peek)]
        if init:
            if not (fl["init"] and fl["strength"]):
                job.update(state="failed", error="This version of the image model cannot start from a picture.")
                return
            src = Path(t) / "in.png"
            src.write_bytes(init)
            cmd += [fl["init"], str(src), fl["strength"], f"{strength:.2f}"]
        job.update(step="Freeing the graphics card", pct=1)
        free_ollama()
        job.update(step="Loading the image model", pct=4)

        def each(line):
            m = PROGRESS.search(line)
            if m and int(m.group(2)) <= 50:  # loading shows a bar too, of hundreds of parts
                done, total = int(m.group(1)), int(m.group(2))
                job.update(step="Drawing", done=done, total=total, pct=10 + round(80 * done / max(1, total)))
                try:
                    raw = peek.read_bytes()
                    if raw.endswith(PNG_END) and len(raw) < 4_000_000:  # whole, not half written
                        job["preview"] = base64.b64encode(raw).decode()
                except OSError:
                    pass  # not there yet
            elif "decod" in line.lower() and job.get("done"):
                job.update(step="Finishing the picture", pct=93)
        log = _watch(job, cmd, t, each)
        if log is None:
            return
        if job["code"] != 0 or not out.is_file():
            low = "\n".join(log).lower()
            if "out of memory" in low or "erroroutofdevicememory" in low or "failed to allocate" in low:
                why = "The graphics card ran out of memory. Close other programs that use it, or choose a smaller picture."
            elif "vulkan" in low and ("no device" in low or "failed" in low):
                why = "The image model did not find the graphics card (Vulkan). Check the NVIDIA driver: run vulkaninfo --summary."
            else:
                why = "The image model stopped: " + "\n".join(log[-6:])[-500:]
            job.update(state="failed", error=why)
            return
        job.update(state="done", pct=100, png=base64.b64encode(out.read_bytes()).decode())


def _shape(job, picture, longest, grid):
    with tempfile.TemporaryDirectory(prefix="shape-") as t:
        src, out = Path(t) / "in.png", Path(t) / "out.stl"
        src.write_bytes(picture)
        job.update(step="Freeing the memory", pct=1)
        free_ollama()

        def each(line):
            m = PCT.match(line)
            if m:
                job.update(pct=min(99, int(m.group(1))), step=m.group(2).strip()[:100])
        log = _watch(job, shape_command() + [str(SHAPE_HOME), str(src), str(out), f"{longest:g}", str(grid)], t, each)
        if log is None:
            return
        if job["code"] != 0 or not out.is_file():
            text = "\n".join(log)
            why = ("No object was found in the picture. Use a picture of one thing on a plain background." if "NOTHING found" in text
                   else "The memory ran out. Close other programs, or choose Quick." if job["code"] in (-9, 137) or "MemoryError" in text
                   else "The 3D model stopped: " + "\n".join(log[-6:])[-500:])
            job.update(state="failed", error=why)
            return
        job.update(state="done", pct=100, stl=base64.b64encode(out.read_bytes()).decode())


class Draw(BaseModel):
    prompt: str = Field(min_length=3, max_length=3000)
    model: str = Field("z-image", max_length=20)
    width: int = 768
    height: int = 768
    seed: int = Field(-1, ge=-1, le=2**31 - 1)
    init: str = Field("", max_length=11_000_000)  # a PNG, base64
    strength: float = Field(0.6, ge=0.2, le=0.95)


class Shape(BaseModel):
    picture: str = Field(max_length=11_000_000)  # a PNG, base64
    longest: float = Field(100, ge=5, le=1000)  # mm
    detail: str = Field("fine", max_length=10)


class Ask(BaseModel):
    id: str = Field(max_length=32)


@app.post("/status")
def status():
    have = [{"id": k, "label": m["label"], "note": m["note"], "ready": not missing(k), "missing": missing(k)} for k, m in MODELS.items()]
    lacks = shape_missing()
    return {"ready": any(m["ready"] for m in have), "missing": missing(), "models": have, "busy": _job["state"] == "running",
            "shapes": {"ready": not lacks, "missing": lacks}}


@app.post("/draw")
def draw(b: Draw):
    if b.model not in MODELS:
        return JSONResponse({"detail": "Unknown image model."}, 400)
    gone = missing(b.model)
    if gone:
        return JSONResponse({"detail": f"{MODELS[b.model]['label']} is not installed ({gone}). Run the installer with --images: "
                                       "sudo bash install.sh --images"}, 503)
    if (b.width, b.height) not in SIZES:
        return JSONResponse({"detail": "Choose a size from the list."}, 400)
    init = _png(b.init) if b.init else b""
    if init is None:
        return JSONResponse({"detail": "The starting picture must be a PNG."}, 400)
    seed = b.seed if b.seed >= 0 else secrets.randbelow(2**31)
    return _begin(_run, b.model, b.prompt, b.width, b.height, seed, init, b.strength, seed=seed)


@app.post("/shape")
def shape(b: Shape):
    gone = shape_missing()
    if gone:
        return JSONResponse({"detail": f"The picture-to-3D model is not installed ({gone}). Run the installer with --shapes: "
                                       "sudo bash install.sh --shapes"}, 503)
    pic = _png(b.picture)
    if not pic:
        return JSONResponse({"detail": "The picture must be a PNG."}, 400)
    if b.detail not in GRIDS:
        return JSONResponse({"detail": "Choose quick or fine."}, 400)
    return _begin(_shape, pic, b.longest, GRIDS[b.detail])


def _png(text):
    try:
        raw = base64.b64decode(text, validate=True)
    except ValueError:
        return None
    return raw if raw.startswith(b"\x89PNG\r\n\x1a\n") else None


def _begin(work, *a, seed=None):
    global _job
    with _lock:
        if _job["state"] == "running":
            return JSONResponse({"detail": "Another picture or shape is being made. Wait for it."}, 409)
        job = _job = {"id": secrets.token_hex(8), "state": "running", "step": "Waiting", "pct": 0, "done": 0, "total": 0,
                      "seed": seed, "started": time.time()}
    threading.Thread(target=_guarded, args=(work, job, *a), daemon=True).start()
    return {"id": job["id"], "seed": seed}


def _guarded(work, job, *a):
    try:
        work(job, *a)
    except Exception as e:  # noqa: BLE001 - the job must end either way
        job.update(state="failed", error=f"The model failed: {e}")


@app.post("/job")
def job_state(b: Ask):
    j = _job
    if not b.id or j.get("id") != b.id:
        return JSONResponse({"detail": "There is no such picture."}, 404)
    out = {k: j.get(k) for k in ("state", "step", "done", "total", "pct", "error", "seed", "seconds")}
    for k in ("png", "stl") if j["state"] == "done" else ("preview",):
        if j.get(k):
            out[k] = j[k]
    return out


@app.post("/cancel")
def cancel(b: Ask):
    if _job.get("id") == b.id and _job["state"] == "running":
        _job["cancel"] = True
    return {"ok": True}
