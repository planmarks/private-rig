"""What each project uses to make its logos, pictures and 3D models. An empty choice follows Settings."""
import json

from app import config

from . import brain
from . import projects as pj

DEFAULTS = {"logo": "", "image": "", "cad": "", "shape": "code"}  # shape: "code" (OpenSCAD) or "picture" (TripoSR)
SHAPES = ("code", "picture")


def _file(project):
    return pj.project_dir(project) / pj.META / "choices.json"


def get(project):
    try:
        d = json.loads(_file(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    out = {k: d[k] if isinstance(d.get(k), str) else v for k, v in DEFAULTS.items()}
    return out if out["shape"] in SHAPES else {**out, "shape": "code"}


def save(project, changes):
    names = [m["name"] for m in brain.models()] if changes.get("logo") or changes.get("cad") else []
    for k in ("logo", "cad"):
        if changes.get(k) and changes[k] not in names:
            raise pj.Bad("That model is not on this computer.")
    if changes.get("shape") is not None and changes["shape"] not in SHAPES:
        raise pj.Bad("Choose code or picture.")
    d = {**get(project), **{k: v for k, v in changes.items() if k in DEFAULTS and v is not None}}
    config.atomic_write(_file(project), json.dumps(d), 0o660)
    return d


def view(project):
    """The choices, the text models there are, and the one used when nothing is chosen."""
    try:
        names = [m["name"] for m in brain.models()]
        usual = brain.chosen(names)
    except brain.Trouble:
        names, usual = [], {}
    return {**get(project), "models": names, "usual": {"logo": usual.get("code", ""), "cad": usual.get("cad", "")}}


def model(project, what):
    """The model chosen for logos or CAD code, or None to follow Settings (also when it was removed since)."""
    name = get(project)[what]
    return name if name and name in [m["name"] for m in brain.models()] else None
