"""The avatar's settings (its look, how it behaves, how it listens). Kept on this computer with the other settings,
so every device shows the same avatar. The names are visi's own (web/visi.js)."""
import re

FIGURES = {"keeper": ("small", "mountain"), "visitor": ("capsule", "slight"), "sprout": ("big", "slight"),
           "sentinel": ("block", "square"), "lantern": ("pebble", "column"), "flame": ("drop", "taper"),
           "warden": ("dome", "square")}
HEADS = ["small", "capsule", "big", "block", "pebble", "drop", "dome", "loaf"]
BODIES = ["mountain", "column", "square", "longneck", "slight", "shrug", "taper"]
FEELINGS = ["calm", "warm", "curious", "unsure", "delighted", "startled", "angry", "deflated", "docile", "disdainful", "neutral"]
FRAMINGS = ["bust", "face"]
COLOUR = re.compile(r"^(#[0-9a-f]{6})?$")

DEFAULTS = {
    "figure": "visitor",  # a named figure, or "custom": then head and body
    "head": "capsule", "body": "slight",
    "spikiness": 0.3,  # 0 to 1
    "turn": 0,  # degrees round the colour wheel, -180 to 180
    "tint": "",  # one colour every colour leans towards, or none
    "framing": "bust",  # head and shoulders, or the face only
    "mood": "calm",  # how it looks when nothing happens
    "hearing": "curious", "answering": "warm", "failing": "deflated",  # what it feels then; "" shows nothing
    "gestures": True,  # nods and small moves
    "ball": True,  # gathers into a ball while it works
    "follow": True,  # its eyes follow the mouse
    "glow": True,  # a glow behind it shows when it listens, thinks, answers and speaks
    "pause": 1.5,  # seconds of quiet that end what you say
    "sensitivity": 0.6,  # 0 hears only loud speech, 1 hears quiet speech
    "autolisten": False,  # starts listening when the avatar view opens
}
RANGES = {"spikiness": (0.0, 1.0), "turn": (-180, 180), "pause": (0.6, 4.0), "sensitivity": (0.0, 1.0)}
CHOICES = {"figure": [*FIGURES, "custom"], "head": HEADS, "body": BODIES, "framing": FRAMINGS, "mood": FEELINGS,
           "hearing": ["", *FEELINGS], "answering": ["", *FEELINGS], "failing": ["", *FEELINGS]}


def clean(given: dict, start: dict | None = None) -> dict:
    """The settings with what is given applied; anything unknown or out of range is left as it was."""
    out = dict(start or DEFAULTS)
    for k, v in (given or {}).items():
        if k not in DEFAULTS:
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool):
            if isinstance(v, bool):
                out[k] = v
        elif k in RANGES:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                lo, hi = RANGES[k]
                out[k] = type(d)(min(max(v, lo), hi)) if isinstance(d, float) else round(min(max(v, lo), hi))
        elif k in CHOICES:
            if v in CHOICES[k]:
                out[k] = v
        elif k == "tint":
            if isinstance(v, str) and COLOUR.fullmatch(v.lower()):
                out[k] = v.lower()
    if out["figure"] != "custom":  # a named figure fixes the head and the body
        out["head"], out["body"] = FIGURES[out["figure"]]
    return out
