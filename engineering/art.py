"""Art for a project, kept in its art/ folder: logos, pictures and renders.

- Logos: the code model writes SVG (sharp at any size, editable, and the name is spelled right). Every SVG is
  cleaned before it is kept: only drawing elements and attributes, no scripts, links, outside pictures or fonts.
- Pictures and mockups: the image helper (a program of its own with the graphics card and Z-Image Turbo) draws
  them from a description. The code model can first turn a short request and the project's details into a full
  description. A render of a 3D model can be the starting picture ("make it look real").
- Renders: pictures of the project's 3D models, made in the page, are saved here too."""
import base64
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

from app import config

from . import brain, choices
from . import projects as pj
from .brain import ENGINEER, Trouble

FOLDER = "art"
IMAGES = os.environ.get("LOCALAI_IMAGES", "http://127.0.0.1:8084")
TRIES = 3
SIZES = ["512x512", "768x768", "1024x1024", "1024x768", "768x1024"]
NAME = re.compile(r"^[\w][\w .-]{0,79}\.(?:svg|png)$")
SVG_NS = "http://www.w3.org/2000/svg"
ELEMENTS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "defs",
            "linearGradient", "radialGradient", "stop", "clipPath", "mask", "title", "desc", "use", "symbol"}
ATTRS = {"id", "class", "viewBox", "width", "height", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry",
         "d", "points", "fill", "fill-opacity", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-opacity",
         "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "opacity", "transform",
         "font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-anchor", "dominant-baseline",
         "offset", "stop-color", "stop-opacity", "gradientUnits", "gradientTransform", "fx", "fy", "spreadMethod",
         "clip-path", "mask", "preserveAspectRatio", "dx", "dy", "rotate", "textLength", "lengthAdjust", "style",
         "href", "xmlns", "version", "role", "aria-label", "maskUnits", "clipPathUnits", "paint-order", "vector-effect"}
STYLE_OK = re.compile(r"^[\w\s#%.,:;()'\"-]*$")
LOGO = (ENGINEER + " You design simple, strong logos as SVG. Flat shapes and colours, readable when small, at most "
        "four colours. Use viewBox=\"0 0 512 512\". Text only in common fonts (font-family=\"sans-serif\" or "
        "\"serif\"), and only if asked or if the name is part of the logo. No scripts, no images, no links, no outside "
        "fonts, no CSS imports. Answer with the whole SVG in one ```svg code block, then one line on the idea.")
DESCRIBE = ("You write descriptions for an image model (Z-Image). From the request and the project, write one "
            "description in English, at most 120 words: the subject, its materials and colours, the setting, the "
            "light, the camera angle and the style (product photo, studio render, sketch, mockup). Concrete words only; "
            "no lists, no text to be written in the picture unless asked. Answer with the description only.")


def folder(project):
    return pj.project_dir(project) / FOLDER


def _meta_file(project):
    return pj.project_dir(project) / pj.META / "art.json"


def _meta(project):
    try:
        d = json.loads(_meta_file(project).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(project, name, **info):
    d = _meta(project)
    d[name] = {**info, "time": time.time()}
    config.atomic_write(_meta_file(project), json.dumps(d, ensure_ascii=False), 0o660)


def _free_name(project, stem, ext):
    d = folder(project)
    d.mkdir(parents=True, exist_ok=True)
    n = 1
    while (d / f"{stem}-{n}.{ext}").exists():
        n += 1
    return f"{stem}-{n}.{ext}"


def check_name(name):
    name = str(name)
    if not NAME.match(name) or ".." in name:
        raise pj.Bad("There is no such picture.")
    return name


def view(project):
    d, meta = folder(project), _meta(project)
    items = []
    for p in sorted(d.iterdir(), key=lambda p: -p.stat().st_mtime) if d.is_dir() else []:
        if p.is_file() and NAME.match(p.name):
            m = meta.get(p.name, {})
            items.append({"name": p.name, "kind": m.get("kind") or ("logo" if p.suffix == ".svg" else "picture"),
                          "size": p.stat().st_size, "time": p.stat().st_mtime, "request": m.get("request", ""),
                          "prompt": m.get("prompt", ""), "notes": m.get("notes", ""), "seed": m.get("seed"), "model": m.get("model", "")})
    return {"items": items, "images": helper_status(), "sizes": SIZES, "choice": choices.view(project)}


def file(project, name):
    p = folder(project) / check_name(name)
    if not p.is_file():
        raise pj.Bad("There is no such picture.")
    return p


def remove(project, name):
    p = file(project, name)
    pj.keep_version(project, f"{FOLDER}/{p.name}", p.read_bytes())
    p.unlink()
    d = _meta(project)
    d.pop(p.name, None)
    config.atomic_write(_meta_file(project), json.dumps(d, ensure_ascii=False), 0o660)
    pj.update_card(project)


# ---------- logos: SVG from the code model, cleaned

def clean_svg(text):
    """The SVG with only drawing elements and attributes, as text. Raises pj.Bad if it is not a usable SVG."""
    text = str(text).strip()
    if len(text) > 300_000:
        raise pj.Bad("The SVG is too big.")
    if re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.I):
        raise pj.Bad("The SVG declares entities; it was not kept.")
    text = re.sub(r"<\?xml[^>]*\?>", "", text).strip()
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise pj.Bad(f"The SVG is not well-formed: {e}")

    def local(tag):
        return tag.split("}", 1)[1] if tag.startswith("{") else tag

    if local(root.tag) != "svg":
        raise pj.Bad("That is not an SVG.")
    dropped = set()

    def walk(el):
        for child in list(el):
            if not isinstance(child.tag, str) or local(child.tag) not in ELEMENTS:
                dropped.add(local(child.tag) if isinstance(child.tag, str) else "comment")
                el.remove(child)
                continue
            walk(child)
        for k in list(el.attrib):
            name = local(k)
            v = el.attrib[k]
            bad = name not in ATTRS or name.lower().startswith("on")
            if name == "href" and not v.startswith("#"):
                bad = True
            if name == "style" and (not STYLE_OK.match(v) or re.search(r"url\s*\((?!\s*['\"]?#)|@import|expression|javascript", v, re.I)):
                bad = True
            if re.search(r"url\s*\((?!\s*['\"]?#)", v) or "javascript:" in v.lower():
                bad = True
            if bad:
                dropped.add(name)
                del el.attrib[k]
            elif k != name:  # xlink:href → href
                del el.attrib[k]
                el.set(name, v)
    walk(root)
    ET.register_namespace("", SVG_NS)
    for el in root.iter():
        if isinstance(el.tag, str) and not el.tag.startswith("{"):
            el.tag = f"{{{SVG_NS}}}{el.tag}"
    if not root.get("viewBox"):
        root.set("viewBox", f"0 0 {root.get('width', '512').rstrip('px')} {root.get('height', '512').rstrip('px')}")
    out = ET.tostring(root, encoding="unicode")
    if len(list(root.iter())) < 2:
        raise pj.Bad("The SVG draws nothing.")
    return out, sorted(dropped)


def svg_in(text):
    m = list(re.finditer(r"```(?:svg|xml|html)?[ \t]*\n(.*?)```", text, re.S | re.I))
    if m:
        b = max(m, key=lambda x: len(x.group(1)))
        return b.group(1).strip(), text[b.end():].strip()[:400]
    m = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
    return (m.group(0), "") if m else ("", "")


def logos(project, request, count, progress, stop=lambda: False):
    """count logos (1–3), each a different idea. Kept as art/logo-N.svg."""
    request = str(request).strip()
    count = max(1, min(int(count), 3))
    brief = brain.brief(project)[:3000]
    use = choices.model(project, "logo")
    made = []
    for i in range(count):
        ideas = "" if not made else "\n\nMake it clearly different from these ideas: " + "; ".join(m["notes"] or m["name"] for m in made)
        msgs = [{"role": "system", "content": LOGO},
                {"role": "user", "content": f"{brief}\n\nA logo for this project. {request or 'Your own idea.'}{ideas}"}]
        for n in range(1, TRIES + 1):
            if stop():
                raise Trouble("Stopped.")
            progress(f"Drawing logo {i + 1} of {count}" + (f" (try {n})" if n > 1 else ""), pct=100 * i // count)
            text = brain.chat("code", msgs, limit=5000, stop=stop, model=use)
            svg, notes = svg_in(text)
            try:
                if not svg:
                    raise pj.Bad("There was no SVG.")
                clean, dropped = clean_svg(svg)
                break
            except pj.Bad as e:
                msgs += [{"role": "assistant", "content": text[:20_000]},
                         {"role": "user", "content": f"{e} Give the whole SVG again in one ```svg code block."}]
        else:
            raise Trouble("The model gave no usable SVG. Try again, or pick a bigger model for code in Settings.")
        name = _free_name(project, "logo", "svg")
        config.atomic_write(folder(project) / name, clean, 0o660)
        _note(project, name, kind="logo", request=request, notes=notes, dropped=dropped)
        made.append({"name": name, "notes": notes})
    pj.update_card(project)
    return {**view(project), "made": [m["name"] for m in made]}


def save_svg(project, name, text):
    """A logo edited by hand: cleaned the same way."""
    name = check_name(name)
    if not name.endswith(".svg"):
        raise pj.Bad("Only SVG logos are edited here.")
    clean, dropped = clean_svg(text)
    p = folder(project) / name
    if p.exists():
        pj.keep_version(project, f"{FOLDER}/{name}", p.read_bytes())
    config.atomic_write(p, clean, 0o660)
    m = _meta(project).get(name, {})
    _note(project, name, kind="logo", request=m.get("request", ""), notes=m.get("notes", ""), dropped=dropped)
    return view(project)


# ---------- renders of 3D models, saved from the page

def save_png(project, data, stem="render", source=""):
    try:
        raw = base64.b64decode(str(data).split(",", 1)[-1], validate=True)
    except ValueError:
        raise pj.Bad("That picture is not readable.")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > 8_000_000:
        raise pj.Bad("Only PNG pictures up to 8 MB are kept.")
    name = _free_name(project, stem, "png")
    p = folder(project) / name
    p.write_bytes(raw)
    os.chmod(p, 0o660)
    _note(project, name, kind=stem, request=source)
    pj.update_card(project)
    return {**view(project), "name": name}


# ---------- pictures from the image helper

def _key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "images-key").is_file():
        return (Path(d) / "images-key").read_text().strip()
    return os.environ.get("LOCALAI_IMAGES_KEY", "")


def ask_helper(path, body, timeout=30):
    """POST to the image helper. Returns its JSON; its refusals become Trouble."""
    try:
        r = httpx.post(IMAGES + path, json=body, headers={"x-images-key": _key()}, timeout=timeout, trust_env=False)
    except httpx.HTTPError:
        raise Trouble("The image helper is not running. Install it with: sudo bash install.sh --images")
    if r.status_code != 200:
        try:
            why = r.json().get("detail")
        except ValueError:
            why = ""
        raise Trouble(why if isinstance(why, str) and why else f"The image helper said no ({r.status_code}).")
    return r.json()


def helper_status():
    try:
        return ask_helper("/status", {}, timeout=5)
    except Trouble as e:
        return {"ready": False, "missing": "", "problem": str(e)}


def run_helper(path, body, progress, stop=lambda: False):
    """Starts a job in the image helper and follows it to its end. Returns the finished job."""
    jid = ask_helper(path, body)["id"]
    while True:
        if stop():
            try:
                ask_helper("/cancel", {"id": jid})
            except Trouble:
                pass
            raise Trouble("Stopped.")
        s = ask_helper("/job", {"id": jid})
        if s["state"] == "done":
            return s
        if s["state"] == "failed":
            raise Trouble(s.get("error") or "The model failed.")
        step = s.get("step") or "Working"
        if step == "Drawing" and s.get("total"):
            step = f"Drawing: step {s.get('done', 0)} of {s['total']}"
        progress(step, pct=s.get("pct"), preview=s.get("preview"))
        time.sleep(1)


def describe(project, request, stop=lambda: False):
    msgs = [{"role": "system", "content": DESCRIBE},
            {"role": "user", "content": brain.brief(project)[:3000] + f"\n\nThe picture: {request}"}]
    text = brain.chat("chat", msgs, limit=400, stop=stop).strip().strip('"')
    return re.sub(r"\s+", " ", text)[:2500]


def picture(project, request, progress, stop=lambda: False, size="768x768", enrich=True, seed=-1, start_png="", strength=0.6, model=""):
    request = str(request).strip()
    if len(request) < 3:
        raise pj.Bad("Describe the picture.")
    if size not in SIZES:
        raise pj.Bad("Choose a size from the list.")
    pj.project_dir(project)
    prompt = request
    if enrich:
        progress("Writing the full description")
        prompt = describe(project, request, stop) or request
    w, h = (int(x) for x in size.split("x"))
    init = ""
    if start_png:
        init = str(start_png).split(",", 1)[-1]
        try:
            if not base64.b64decode(init, validate=True).startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError
        except ValueError:
            raise pj.Bad("The starting picture must be a PNG.")
    progress("Sending it to the image model")
    model = model or choices.get(project)["image"]
    if not model:  # nothing chosen: the best one that is installed
        model = next((m["id"] for m in helper_status().get("models", []) if m["ready"]), "z-image")
    s = run_helper("/draw", {"model": model, "prompt": prompt, "width": w, "height": h, "seed": int(seed), "init": init,
                             "strength": float(strength)}, progress, stop)
    raw = base64.b64decode(s.get("png", ""))
    if not raw.startswith(b"\x89PNG"):
        raise Trouble("The image model gave no picture.")
    name = _free_name(project, "mockup" if start_png else "picture", "png")
    p = folder(project) / name
    p.write_bytes(raw)
    os.chmod(p, 0o660)
    _note(project, name, kind="mockup" if start_png else "picture", request=request, prompt=prompt, seed=s.get("seed"), model=model)
    pj.update_card(project)
    return {**view(project), "name": name, "seconds": s.get("seconds")}
