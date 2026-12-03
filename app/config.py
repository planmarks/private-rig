"""Where things live, plus saved settings."""
import copy
import json
import os
import re
import tempfile
import threading
from pathlib import Path

import yaml

WORKSPACE = Path(os.environ.get("LOCALAI_WORKSPACE", "/srv/ai-workspace"))
LIBRARY = Path(os.environ.get("LOCALAI_LIBRARY", "/srv/ai-library"))
STATE = Path(os.environ.get("LOCALAI_STATE", "/var/lib/local-ai"))
OLLAMA = os.environ.get("LOCALAI_OLLAMA", "http://127.0.0.1:11434")

TOOLS = {
    "routing": "Sorting requests",
    "chat": "Plain chat",
    "news": "News digest",
    "web": "Web search",
    "research": "Research",
    "wikipedia": "Offline Wikipedia",
}
DEFAULT_MODEL = "qwen3.5:4b"
DEFAULTS = {
    "models": {t: DEFAULT_MODEL for t in TOOLS},
    "context": 4096,
    "brave_key": "",
    "engine": "duckduckgo",
}
ENGINES = {"duckduckgo": "DuckDuckGo (free, no key)", "brave": "Brave Search (needs a key)"}
INTERESTS = {
    "location": "Tallinn",
    "topics": [
        {"name": "Artificial intelligence", "keywords": ["artificial intelligence", "AI", "language model"],
         "extract": ["What is new", "Who is affected"]},
        {"name": "Estonia", "keywords": ["Estonia", "Estonian", "Tallinn"]},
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
    for k in ("context", "brave_key", "engine"):
        s[k] = saved.get(k, s[k])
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
    try:
        text = (WORKSPACE / "digests/interests.yaml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return clean_interests(out)
    saved = yaml.safe_load(text) or {}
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


def clean_interests(d: dict) -> dict:
    topics = [clean_topic(t) for t in (d.get("topics") if isinstance(d.get("topics"), list) else [])]
    notes = d.get("source_notes") if isinstance(d.get("source_notes"), dict) else {}
    return {
        "location": _line(d.get("location"), 100),
        "topics": [t for t in topics if t["name"]][:12],
        "show_bias": bool(d.get("show_bias", True)),
        "source_notes": {_line(k, 100).lower().removeprefix("www."): _line(v, 300)
                         for k, v in list(notes.items())[:60] if _line(k, 100) and _line(v, 300)},
        "max_items": max(1, min(20, int(d.get("max_items") or 10))),
        "feeds": [f for f in _lines(d.get("feeds"), 40, 500) if re.match(r"https?://", f)],
    }


def save_interests(d: dict):
    d = clean_interests(d)
    text = yaml.safe_dump(d, allow_unicode=True, sort_keys=False)
    atomic_write(WORKSPACE / "digests/interests.yaml", text, 0o660)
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
