"""3D models. The AI writes OpenSCAD code; OpenSCAD turns it into an STL. The code is kept, so sizes stay exact and can
be changed: by asking the AI, by the parameters at the top of the file, or by editing the code.

OpenSCAD's language cannot write files or reach the internet. The ways it can read files (include, use, import,
surface) are refused before it runs, and on Linux each run has limits on memory, time and file size.

Every model is checked the same way, whoever wrote the code: its size, whether its surface is closed (needed for
printing), and, when the request names sizes like 80 x 50 x 30 mm, whether the model has them."""
import base64
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app import config

from . import art, brain, choices
from . import kicad as kc
from . import projects as pj
from .brain import ENGINEER, Trouble

FOLDER = "cad"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,59}$")
MAX_CODE = 60_000
MAX_STL = 80 * 2**20
SECONDS = 300
TRIES = 3
FORBIDDEN = re.compile(r"(?m)(^|[;}\s])(include|use)\s*<|\bimport\s*\(|\bsurface\s*\(")
PARAM = re.compile(r'^([A-Za-z_]\w*)\s*=\s*(-?\d+(?:\.\d+)?|true|false|"[^"\n\\]{0,80}")\s*;[ \t]*(?://[ \t]*(.*))?$', re.M)
SIZES = re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?(?:\s*[x×*]\s*(\d+(?:[.,]\d+)?))?\s*mm")
SYSTEM = (ENGINEER + " You write OpenSCAD code for parts that are 3D printed or machined. Units are millimetres. Start the "
          "file with the sizes as named parameters, one per line with a comment, like `wall = 2; // wall thickness`. "
          "Then the modules, then the shape. Use only OpenSCAD's own commands: no include, use, import or surface. Use "
          "$fn = 64 for round shapes. Make one solid, closed shape that can be printed: walls at least 1.2 mm, holes for "
          "screws a little bigger than the screw (M3: 3.2 mm). Answer with the whole file in one ```openscad block, "
          "then at most three short lines on what the person should check.")


def binary():
    """The command that runs OpenSCAD, or None."""
    own = os.environ.get("LOCALAI_OPENSCAD")
    if own:
        return [sys.executable, own] if own.endswith(".py") else [own]
    for p in (shutil.which("openscad"), "C:/Program Files/OpenSCAD/openscad.com", "C:/Program Files/OpenSCAD/openscad.exe"):
        if p and os.path.isfile(p):
            return [p]
    return None


_fast = {}


def _manifold(cmd):
    """Newer OpenSCAD has the much faster manifold engine; the 2021 release does not."""
    key = tuple(cmd)
    if key not in _fast:
        try:
            r = subprocess.run(cmd + ["--help"], capture_output=True, text=True, timeout=30, encoding="utf-8", errors="replace")
            _fast[key] = "manifold" in (r.stdout + r.stderr)
        except (OSError, subprocess.TimeoutExpired):
            _fast[key] = False
    return _fast[key]


def status():
    return {"installed": binary() is not None}


def _limits():  # Linux only: in the OpenSCAD process, before it starts
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (3 * 2**30, 3 * 2**30))
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS + 30, SECONDS + 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_STL, MAX_STL))


def refused(code):
    """Why the code may not run, or ''."""
    if len(code) > MAX_CODE:
        return f"The code is longer than {MAX_CODE // 1000} thousand characters."
    m = FORBIDDEN.search(re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S))
    if m:
        return (f"The code uses {m.group(2) or m.group(0).strip('( ')}, which reads other files. Only OpenSCAD's own "
                "commands may be used.")
    return ""


def render(code):
    """Runs OpenSCAD. Returns (binary STL bytes or None, errors, warnings)."""
    why = refused(code)
    if why:
        return None, [why], []
    cmd = binary()
    if not cmd:
        raise Trouble("OpenSCAD is not installed on this computer. Run the installer with --cad: sudo bash install.sh --cad")
    with tempfile.TemporaryDirectory(prefix="cad-") as d:
        src, out = Path(d) / "model.scad", Path(d) / "model.stl"
        src.write_text(code, encoding="utf-8")
        args = cmd + (["--backend=manifold"] if _manifold(cmd) else []) + ["-o", str(out), str(src)]
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TEMP", "TMP")}
        env.update(HOME=d, OPENSCADPATH=d)
        try:
            r = subprocess.run(args, cwd=d, capture_output=True, text=True, timeout=SECONDS, env=env, encoding="utf-8",
                               errors="replace", preexec_fn=_limits if os.name != "nt" else None)
        except subprocess.TimeoutExpired:
            return None, [f"OpenSCAD took longer than {SECONDS // 60} minutes. Fewer round details ($fn) or a simpler "
                          "shape helps (minkowski is slow)."], []
        log = (r.stdout or "") + "\n" + (r.stderr or "")
        errors = [l.strip() for l in log.splitlines() if l.strip().startswith("ERROR")][:8]
        warnings = [l.strip() for l in log.splitlines() if l.strip().startswith("WARNING")][:8]
        if "top level object is empty" in log.lower():
            errors.append("The code makes no shape.")
        elif "not a 3d object" in log.lower():
            errors.append("The code makes a flat (2D) shape. Use linear_extrude or rotate_extrude to make it solid.")
        if r.returncode != 0 and not errors:
            errors.append("OpenSCAD stopped: " + log.strip()[-400:])
        if errors:
            return None, errors, warnings
        try:
            raw = out.read_bytes()
        except OSError:
            return None, ["OpenSCAD made no file. " + log.strip()[-300:]], warnings
        if len(raw) > MAX_STL:
            return None, ["The model is too detailed (the STL is over 80 MB). Use a smaller $fn."], warnings
        return binary_stl(raw), [], warnings


# ---------- STL files

def triangles(raw):
    """[(v1, v2, v3)] from a binary or text STL."""
    if len(raw) >= 84:
        n = struct.unpack_from("<I", raw, 80)[0]
        if 84 + 50 * n == len(raw):
            return [(struct.unpack_from("<3f", raw, o + 12), struct.unpack_from("<3f", raw, o + 24), struct.unpack_from("<3f", raw, o + 36))
                    for o in range(84, len(raw), 50)]
    nums = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", raw)
    v = [tuple(float(x) for x in t) for t in nums]
    return [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v) - 2, 3)]


def binary_stl(raw):
    tris = triangles(raw)
    out = bytearray(b"Local AI Engineering".ljust(80, b" ") + struct.pack("<I", len(tris)))
    for a, b, c in tris:
        out += struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0)
    return bytes(out)


def measure(raw):
    """{triangles, size, min, volume (cm³), closed, open_edges}."""
    tris = triangles(raw)
    if not tris:
        return {"triangles": 0, "size": [0, 0, 0], "min": [0, 0, 0], "volume": 0, "closed": False, "open_edges": 0}
    lo = [min(t[i][k] for t in tris for i in range(3)) for k in range(3)]
    hi = [max(t[i][k] for t in tris for i in range(3)) for k in range(3)]
    vol, edges = 0.0, {}
    key = lambda p: (round(p[0], 4), round(p[1], 4), round(p[2], 4))  # noqa: E731
    for a, b, c in tris:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for p, q in ((a, b), (b, c), (c, a)):
            e = tuple(sorted((key(p), key(q))))
            if e[0] != e[1]:
                edges[e] = edges.get(e, 0) + 1
    bad = sum(1 for n in edges.values() if n != 2)
    return {"triangles": len(tris), "size": [round(h - l, 2) for l, h in zip(lo, hi)], "min": [round(x, 2) for x in lo],
            "volume": round(abs(vol) / 1000, 2), "closed": bad == 0, "open_edges": bad}


def asked_sizes(text):
    """Sizes the request names, like 80 x 50 x 30 mm: [[80, 50, 30], ...]."""
    out = []
    for m in SIZES.finditer(str(text)):
        out.append([float(x.replace(",", ".")) for x in m.groups() if x])
    return out


def checks(m, request=""):
    """What the person should know about a model: the same for every model, whoever wrote it."""
    out = []
    if not m["closed"]:
        out.append(f"The surface is not closed ({m['open_edges']} open edges): slicers may print it wrong. Parts that only "
                   "touch, or faces exactly on top of each other, cause this; let shapes overlap a little.")
    if m["volume"] <= 0:
        out.append("The shape has no volume.")
    size = sorted(m["size"], reverse=True)
    for want in asked_sizes(request):
        w = sorted(want, reverse=True)
        got = size[:len(w)]
        if all(abs(a - b) <= max(0.5, 0.02 * b) for a, b in zip(got, w)):
            break
    else:
        if asked_sizes(request):
            want = asked_sizes(request)[0]
            out.append("The request names " + " × ".join(f"{x:g}" for x in want) + " mm; the model is "
                       + " × ".join(f"{x:g}" for x in m["size"]) + " mm. Check which size is meant (outside or inside).")
    if max(m["size"] or [0]) > 400:
        out.append(f"It is {max(m['size']):g} mm long: bigger than most printers.")
    return out


# ---------- a project's models: cad/<name>.scad and cad/<name>.stl

def _check_name(name):
    name = str(name).strip()
    if not NAME.match(name):
        raise pj.Bad("Give the model a name of letters, numbers, spaces, - and _ (up to 60).")
    return name


def _paths(project, name):
    d = pj.project_dir(project) / FOLDER
    return d / f"{name}.scad", d / f"{name}.stl", pj.project_dir(project) / pj.META / "cad" / f"{name}.json"


def _info(project, name):
    try:
        return json.loads(_paths(project, name)[2].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def params(code):
    """The sizes and switches at the top level of the code: [{name, value, note}]."""
    out = []
    for m in PARAM.finditer(code):
        if m.group(1).startswith("$"):
            continue
        out.append({"name": m.group(1), "value": m.group(2).strip('"') if m.group(2).startswith('"') else m.group(2),
                    "kind": "text" if m.group(2).startswith('"') else "switch" if m.group(2) in ("true", "false") else "number",
                    "note": (m.group(3) or "").strip()[:120]})
    return out[:60]


def with_params(code, values):
    """The code with new parameter values. Only parameters already in the code change."""
    have = {p["name"]: p for p in params(code)}
    for k, v in values.items():
        if k not in have:
            raise pj.Bad(f"There is no parameter {k}.")
        kind = have[k]["kind"]
        v = str(v).strip()
        if kind == "number":
            try:
                x = float(v.replace(",", "."))
            except ValueError:
                raise pj.Bad(f"{k} must be a number.")
            if not math.isfinite(x) or abs(x) > 100_000:
                raise pj.Bad(f"{k} is out of range.")
            v = f"{x:g}"
        elif kind == "switch":
            if v not in ("true", "false"):
                raise pj.Bad(f"{k} must be true or false.")
        else:
            if re.search(r'["\\\n]', v) or len(v) > 80:
                raise pj.Bad(f"{k} must be short text without quotes.")
            v = f'"{v}"'
        code = re.sub(rf'^({re.escape(k)}\s*=\s*)(-?\d+(?:\.\d+)?|true|false|"[^"\n\\]{{0,80}}")(\s*;)', lambda m: m.group(1) + v + m.group(3),
                      code, count=1, flags=re.M)
    return code


def _save(project, name, code, stl, info):
    scad, out, meta = _paths(project, name)
    rel = f"{FOLDER}/{name}.scad"
    with pj._lock:
        if scad.exists():
            pj.keep_version(project, rel, scad.read_bytes())
        config.atomic_write(scad, code, 0o660)
        tmp = out.with_suffix(".stl.tmp")
        tmp.write_bytes(stl)
        os.chmod(tmp, 0o660)
        os.replace(tmp, out)
    config.atomic_write(meta, json.dumps(info, ensure_ascii=False), 0o660)
    pj.update_card(project)


def _built(project, name, code, request, notes="", history=None, tries=1, compare=""):
    """Renders code and keeps it, with its checks. compare: the request whose sizes the model should have. Raises
    pj.Bad with OpenSCAD's errors if it does not render."""
    stl, errors, warnings = render(code)
    if errors:
        raise pj.Bad("OpenSCAD could not make it: " + " ".join(errors)[:600])
    m = measure(stl)
    old = _info(project, name)
    info = {"request": request or old.get("request", ""), "history": (history if history is not None else old.get("history", []))[-20:],
            "notes": notes, "measure": m, "checks": checks(m, compare),
            "warnings": [w for w in warnings if "may not be a valid 2-manifold" not in w or not m["closed"]][:6],
            "tries": tries, "time": time.time()}
    _save(project, name, code, stl, info)
    return model(project, name)


def model(project, name):
    scad, stl, _ = _paths(project, name)
    try:
        code = scad.read_text(encoding="utf-8")
    except OSError:
        if not stl.exists():
            raise pj.Bad("There is no such model.")
        code = None  # made from a picture: only a shape
    info = _info(project, name)
    stale = code is not None and (not stl.exists() or stl.stat().st_mtime < scad.stat().st_mtime - 1)
    return {"name": name, "from_picture": code is None, "code": code or "", "params": params(code or ""), "stale": stale, "has_stl": stl.exists(),
            **{k: info.get(k) for k in ("request", "history", "notes", "measure", "checks", "warnings", "tries", "time")}}


def models(project):
    d = pj.project_dir(project) / FOLDER
    out = []
    for n in sorted({p.stem for p in d.iterdir() if p.suffix in (".scad", ".stl")}) if d.is_dir() else []:
        if NAME.match(n):
            m = model(project, n)
            out.append({k: m[k] for k in ("name", "stale", "has_stl", "measure", "checks", "time")})
    return out


def stl_file(project, name):
    p = _paths(project, _check_name(name))[1]
    if not p.is_file():
        raise pj.Bad("There is no STL for that model yet.")
    return p


def remove(project, name):
    scad, stl, meta = _paths(project, _check_name(name))
    if not scad.exists() and not stl.exists():
        raise pj.Bad("There is no such model.")
    if scad.exists():
        pj.remove_file(project, f"{FOLDER}/{name}.scad")
    stl.unlink(missing_ok=True)
    meta.unlink(missing_ok=True)
    pj.update_card(project)


def set_params(project, name, values):
    m = model(project, _check_name(name))
    return _built(project, name, with_params(m["code"], values), m["request"], m["notes"], tries=0)


def set_code(project, name, code):
    name = _check_name(name)
    m = model(project, name) if _paths(project, name)[0].exists() else {"request": "", "notes": ""}
    return _built(project, name, str(code), m["request"], m["notes"], tries=0)


# ---------- the AI writes the code

def _context(project):
    out = brain.brief(project)
    for doc in ("MECHANICAL.md", "TECHNICAL.md"):
        try:
            out += f"\n\n--- {doc}\n" + pj.locate(project, doc).read_text(encoding="utf-8")[:2500]
        except OSError:
            pass
    try:
        b = kc.board_summary(project) if kc.files(project) else None
    except Exception:  # noqa: BLE001 - the board is a help, not a need
        b = None
    if b and b.get("size"):
        holes = [f for f in b["footprints"] if "mountinghole" in f["footprint"].lower()]
        out += (f"\n\nThe KiCad board is {b['size'][0]:g} × {b['size'][1]:g} mm"
                + (". Mounting holes at (KiCad's coordinates, mm): " + ", ".join(f"({h['x']:g}, {h['y']:g})" for h in holes[:8])
                   if holes else "") + ".")
    return out[:7000]


def code_in(text):
    """The OpenSCAD code in an answer, and the words after it."""
    blocks = list(re.finditer(r"```[ \t]*(?:openscad|scad)?[ \t]*\n(.*?)```", text, re.S | re.I))
    if blocks:
        b = max(blocks, key=lambda m: len(m.group(1)))
        return b.group(1).strip() + "\n", text[b.end():].strip()[:600]
    if ";" in text and re.search(r"\b(cube|cylinder|sphere|difference|union|linear_extrude|module)\b", text):
        return text.strip() + "\n", ""
    return "", ""


def make(project, name, request, progress, stop=lambda: False):
    """A new model from a description, or a change to an existing one. The code is tried in OpenSCAD; its errors go back
    to the model, up to three times."""
    name = _check_name(name)
    request = str(request).strip()
    if not request:
        raise pj.Bad("Describe the part, or the change.")
    have = _paths(project, name)[0].exists()
    if not have and _paths(project, name)[1].exists():
        raise pj.Bad("That model was made from a picture and has no code. Choose another name.")
    use = choices.model(project, "cad")
    old = model(project, name) if have else None
    if have:
        task = (f"The OpenSCAD file now:\n```openscad\n{old['code'][:MAX_CODE]}\n```\n\nChange it: {request}\n\n"
                "Keep everything else as it is. Give the whole file again.")
    else:
        task = f"Make this part: {request}"
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _context(project) + "\n\n" + task}]
    last = []
    for n in range(1, TRIES + 1):
        if stop():
            raise Trouble("Stopped.")
        progress("Writing the OpenSCAD code" if n == 1 else f"Fixing the code (try {n} of {TRIES})")
        text = brain.chat("cad", msgs, limit=4000, stop=stop, model=use)
        code, notes = code_in(text)
        if not code:
            last = ["The answer had no OpenSCAD code."]
        else:
            progress("OpenSCAD is making the shape")
            stl, last, warnings = render(code)
            if not last:
                history = (old["history"] if old else []) + [{"ask": request, "time": time.time()}]
                compare = request  # a change is held only to the sizes it names itself
                return _built(project, name, code, old["request"] if old else request, notes, history, n, compare)
        msgs += [{"role": "assistant", "content": text[:MAX_CODE]},
                 {"role": "user", "content": "OpenSCAD said:\n" + "\n".join(last) + "\n\nFix the code and give the whole file again."}]
    raise Trouble(f"The model did not write working code in {TRIES} tries. OpenSCAD's last answer: " + " ".join(last)[:400]
                  + " Try again with a simpler description, or pick a bigger model for 3D in Settings.")


# ---------- a shape from a picture (TripoSR, in the image helper)

def from_picture(project, name, picture, longest, detail, note, progress, stop=lambda: False):
    """Keeps cad/<name>.stl, made from one PNG. It has no code: its sizes are guessed, except the longest side."""
    name = _check_name(name)
    scad, out, meta = _paths(project, name)
    if scad.exists():
        raise pj.Bad("A model made with code has this name. Choose another name.")
    progress("Sending the picture to the 3D model", pct=0)
    s = art.run_helper("/shape", {"picture": str(picture).split(",", 1)[-1], "longest": longest, "detail": detail}, progress, stop)
    stl = base64.b64decode(s.get("stl", ""))
    if len(stl) < 84 or len(stl) > MAX_STL:
        raise Trouble("The 3D model gave no usable shape.")
    m = measure(stl)
    with pj._lock:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".stl.tmp")
        tmp.write_bytes(stl)
        os.chmod(tmp, 0o660)
        os.replace(tmp, out)
    config.atomic_write(meta, json.dumps({"request": note, "history": [], "notes": "", "measure": m, "checks": checks(m, ""), "warnings": [
        "Made from a picture: the sides the picture does not show are guessed, and only the longest side has the size you gave."],
        "tries": 1, "time": time.time()}, ensure_ascii=False), 0o660)
    pj.update_card(project)
    return {**model(project, name), "seconds": s.get("seconds")}
