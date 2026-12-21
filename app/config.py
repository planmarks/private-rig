"""Where things live, plus saved settings."""
import copy
import json
import os
import re
import tempfile
import threading
from pathlib import Path

import yaml

from . import avatar, home

WORKSPACE = Path(os.environ.get("LOCALAI_WORKSPACE", "/srv/ai-workspace"))
LIBRARY = Path(os.environ.get("LOCALAI_LIBRARY", "/srv/ai-library"))
STATE = Path(os.environ.get("LOCALAI_STATE", "/var/lib/local-ai"))
OLLAMA = os.environ.get("LOCALAI_OLLAMA", "http://127.0.0.1:11434")

TOOLS = {
    "routing": "Sorting requests",
    "chat": "Plain chat",
    "news_pick": "Choosing news stories",
    "news": "News digest",
    "geonews": "Geonews map",
    "geonews_media": "Geonews media comparison",
    "web": "Web search",
    "research": "Research",
    "wikipedia": "Offline library",
}
DEFAULT_MODEL = "qwen3.5:4b"
# newer settings that start as a copy of an older one, so nothing changes until they are chosen
FOLLOWS = {"news_pick": "news", "geonews_media": "geonews"}
DEFAULTS = {
    "models": {t: DEFAULT_MODEL for t in TOOLS},
    "context": 4096,
}
# limit: searches per month, so paid services do not run up a bill. 0 means no limit.
SERVICES = {
    "duckduckgo": {"label": "DuckDuckGo", "needs_key": False, "start": 0, "site": "", "note": "Free, no key."},
    "brave": {"label": "Brave", "needs_key": True, "start": 900, "site": "https://brave.com/search/api/",
              "note": "Some free searches each month, then paid."},
    "tavily": {"label": "Tavily", "needs_key": True, "start": 900, "site": "https://tavily.com/",
               "note": "1,000 free searches a month."},
    "exa": {"label": "Exa", "needs_key": True, "start": 900, "site": "https://exa.ai/",
            "note": "$10 of free searches a month."},
    "langsearch": {"label": "LangSearch", "needs_key": True, "start": 900, "site": "https://langsearch.com/",
                   "note": "Has a free plan with a daily limit."},
    "serper": {"label": "Serper (Google results)", "needs_key": True, "start": 900, "site": "https://serper.dev/",
               "note": "2,500 free searches in total, then paid."},
}
DEFAULTS["tickers"] = []
DEFAULTS["speech"] = {"model": "small", "language": "", "preview": "small"}  # speech to text: a Whisper model, and the language ("" = detect)
DEFAULTS["voice"] = {"model": "fp32", "voice": "af_heart", "piper_voice": "en_US-lessac-medium", "speed": 1.0}  # reading answers aloud: Kokoro or Piper, the voice of each, speed
DEFAULTS["parallel"] = False  # one model and one task at a time on the whole computer (app/turn.py)
DEFAULTS["desktop"] = {"answers": True, "news": True, "geonews": True, "downloads": True}  # what the desktop notifier shows (app/desktop.py)
DEFAULTS["home"] = home.clean([])  # the dashboard's tiles (app/home.py)
DEFAULTS["avatar"] = dict(avatar.DEFAULTS)  # the avatar's look and behaviour (app/avatar.py)
DEFAULTS["search"] = {
    "mode": "switch",
    "order": list(SERVICES),
    "keys": {},
    "enabled": {s: s == "duckduckgo" for s in SERVICES},
    "limits": {s: v["start"] for s, v in SERVICES.items()},
}
INTERESTS = {
    "places": [
        {"name": "Tallinn", "country": "Estonia", "code": "EE", "kind": "city", "lat": 59.43696, "lon": 24.75353,
         "words": [], "news": False, "weather": True, "search": False},
        {"name": "Estonia", "country": "Estonia", "code": "EE", "kind": "country", "lat": 59.0, "lon": 26.0,
         "words": ["Estonian", "Estonians", "Tallinn"], "news": True, "weather": False, "search": False},
    ],
    "focus": "add",
    "topics": [
        {"name": "Artificial intelligence", "keywords": ["artificial intelligence", "AI", "language model"],
         "extract": ["What is new", "Who is affected"]},
        {"name": "Cybersecurity", "keywords": ["cybersecurity", "cyberattack", "data breach", "ransomware"],
         "extract": ["What to do about it"]},
    ],
    "show_bias": True,
    # starter notes; the user can change them in Options
    "source_notes": {
        "err.ee": "Estonian public broadcaster, paid for by the state.",
        "bbc.co.uk": "UK public broadcaster, paid for mainly by a licence fee.",
        "bbc.com": "UK public broadcaster, paid for mainly by a licence fee.",
        "dw.com": "German public broadcaster for foreign audiences, paid for by the German government.",
        "aljazeera.com": "Based in Qatar and funded by its government.",
    },
    "max_items": 10,
    "feeds": [
        "https://news.err.ee/rss",
        "https://estonianworld.com/feed/",
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://rss.dw.com/rdf/rss-en-all",
        "https://www.aljazeera.com/xml/rss/all.xml",
        "https://www.euronews.com/rss",
        "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://www.theverge.com/rss/index.xml",
    ],
}
_lock = threading.RLock()


def atomic_write(path: Path, text: str, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load() -> dict:
    s = copy.deepcopy(DEFAULTS)
    try:
        saved = json.loads((STATE / "settings.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return s
    s["models"].update({k: v for k, v in saved.get("models", {}).items() if k in TOOLS})
    for k, older in FOLLOWS.items():
        if k not in saved.get("models", {}):
            s["models"][k] = s["models"][older]
    s["context"] = saved.get("context", s["context"])
    s["tickers"] = saved.get("tickers", [])
    s["home"] = home.clean(saved.get("home"))
    s["parallel"] = saved.get("parallel") is True
    s["desktop"].update({k: v for k, v in (saved.get("desktop") or {}).items() if k in s["desktop"] and isinstance(v, bool)})
    s["speech"].update({k: v for k, v in (saved.get("speech") or {}).items() if k in s["speech"] and isinstance(v, str)})
    s["voice"].update({k: v for k, v in (saved.get("voice") or {}).items() if k in s["voice"] and isinstance(v, (str, int, float))})
    s["avatar"] = avatar.clean(saved.get("avatar") if isinstance(saved.get("avatar"), dict) else {})
    new, old = s["search"], saved.get("search", {})
    if old:
        new["mode"] = "together" if old.get("mode") == "together" else "switch"
        order = [i for i in dict.fromkeys(old.get("order", [])) if i in SERVICES]
        new["order"] = order + [i for i in SERVICES if i not in order]
        for part in ("keys", "enabled", "limits"):
            new[part].update({k: v for k, v in old.get(part, {}).items() if k in SERVICES})
    elif saved.get("brave_key"):  # settings from an older version
        new["keys"]["brave"], new["enabled"]["brave"] = saved["brave_key"], True
        if saved.get("engine") == "brave":
            new["order"] = ["brave"] + [i for i in SERVICES if i != "brave"]
    return s


def update(change):
    """Apply change(settings) under a lock and save."""
    with _lock:
        s = load()
        change(s)
        atomic_write(STATE / "settings.json", json.dumps(s, indent=2))
        return s


def load_interests() -> dict:
    out = copy.deepcopy(INTERESTS)
    saved = None
    for f in (WORKSPACE / "digests/interests.yaml", STATE / "interests-copy.yaml"):  # the copy is used if the file is lost or broken
        try:
            saved = yaml.safe_load(f.read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            continue
        if isinstance(saved, dict) and saved:
            break
    if not isinstance(saved, dict) or not saved:
        return clean_interests(out)
    if "places" not in saved and saved.get("location"):  # settings from an older version had one place
        saved["places"] = [{"name": saved["location"], "kind": "city", "news": True, "weather": True}]
    return clean_interests({**out, **{k: v for k, v in saved.items() if k in out}})


def _lines(v, n, size):
    v = v if isinstance(v, list) else []
    return [" ".join(str(x).split())[:size] for x in v if str(x).strip()][:n]


def _line(v, size):
    return " ".join(str(v or "").split())[:size]


def clean_topic(t) -> dict:
    if not isinstance(t, dict):
        t = {"name": t, "keywords": [t]}  # older settings had only a name
    return {
        "name": _line(t.get("name"), 80),
        "description": _line(t.get("description"), 500),
        "keywords": _lines(t.get("keywords"), 20, 60),
        "angle": _line(t.get("angle"), 300),
        "extract": _lines(t.get("extract"), 6, 120),
        "search": bool(t.get("search", False)),
    }


def _coord(v, limit):
    return round(float(v), 5) if isinstance(v, (int, float)) and abs(v) <= limit else None


def clean_place(p) -> dict:
    p = p if isinstance(p, dict) else {"name": p}
    lat, lon = _coord(p.get("lat"), 90), _coord(p.get("lon"), 180)
    code = _line(p.get("code"), 2).upper()
    return {
        "name": _line(p.get("name"), 80), "country": _line(p.get("country"), 80),
        "code": code if re.fullmatch("[A-Z]{2}", code) else "",
        "kind": p.get("kind") if p.get("kind") in ("city", "region", "country") else "city",
        "lat": lat if lon is not None else None, "lon": lon if lat is not None else None,
        "words": _lines(p.get("words"), 10, 60),
        "news": bool(p.get("news", True)), "weather": bool(p.get("weather", False)), "search": bool(p.get("search", False)),
    }


def clean_interests(d: dict) -> dict:
    topics = [clean_topic(t) for t in (d.get("topics") if isinstance(d.get("topics"), list) else [])]
    notes = d.get("source_notes") if isinstance(d.get("source_notes"), dict) else {}
    return {
        "places": [p for p in map(clean_place, d.get("places") if isinstance(d.get("places"), list) else [])
                   if p["name"]][:12],
        "focus": "only" if d.get("focus") == "only" else "add",
        "topics": [t for t in topics if t["name"]][:12],
        "show_bias": bool(d.get("show_bias", True)),
        "source_notes": {_line(k, 100).lower().removeprefix("www."): _line(v, 300)
                         for k, v in list(notes.items())[:200] if _line(k, 100) and _line(v, 300)},
        "max_items": max(1, min(20, int(d.get("max_items") or 10))),
        "feeds": [f for f in _lines(d.get("feeds"), 100, 500) if re.match(r"https?://", f)],
    }


def save_interests(d: dict):
    d = clean_interests(d)
    text = yaml.safe_dump(d, allow_unicode=True, sort_keys=False)
    atomic_write(WORKSPACE / "digests/interests.yaml", text, 0o660)
    atomic_write(STATE / "interests-copy.yaml", text)
    return d


def slug(text: str) -> str:
    s = re.sub(r"[^\w]+", "-", text.lower()).strip("-_")
    return s[:60].rstrip("-") or "untitled"


def save_new(folder: str, name: str, files: dict) -> Path:
    """Save text files in a brand-new folder. Never overwrites anything."""
    base = (WORKSPACE / folder).resolve()
    for i in range(1, 1000):
        d = (base / (name if i == 1 else f"{name}-{i}")).resolve()
        if d.parent != base:
            raise ValueError("path outside the workspace")
        try:
            d.mkdir(parents=True)
        except FileExistsError:
            continue
        for fn, text in files.items():
            atomic_write(d / Path(fn).name, text, 0o660)
        return d
    raise RuntimeError("too many folders with the same name")
