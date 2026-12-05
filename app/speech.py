"""Speech to text on this computer, with faster-whisper (Whisper models).

The browser sends plain sound: 16,000 samples a second, 16-bit, one channel. Nothing is sent online; only the model is
downloaded once, from Hugging Face, into the program's own folder.

Live transcription keeps the sound of one session in memory and keeps transcribing the part that is not settled yet.
When that part grows long, everything but its last sentence is settled, so each pass stays short.
"""
import os
import secrets
import threading
import time

from . import activity, config

RATE = 16000
# name: (label, download size, what it is like)
MODELS = {
    "tiny": ("Tiny", "75 MB", "fastest, rough"),
    "base": ("Base", "145 MB", "fast, fair"),
    "small": ("Small", "485 MB", "good balance"),
    "medium": ("Medium", "1.5 GB", "better, slower"),
    "large-v3-turbo": ("Large v3 Turbo", "1.6 GB", "very good, needs a strong processor"),
    "large-v3": ("Large v3", "3 GB", "best, slow without a graphics card"),
    "distil-large-v3": ("Distil Large v3", "1.5 GB", "very good, English only"),
}
LANGS = {"": "Detect", "et": "Estonian", "en": "English", "fi": "Finnish", "ru": "Russian", "lv": "Latvian", "lt": "Lithuanian",
         "de": "German", "sv": "Swedish", "fr": "French", "es": "Spanish"}
SETTLE = 12  # seconds of unsettled sound before the earlier sentences are settled
LONGEST = 25  # one sentence longer than this is settled anyway
IDLE = 600  # a live session with no sound for this long is dropped

_lock = threading.Lock()  # one model in memory, loaded once
_loaded: dict = {}  # name -> model
_state = {"loading": "", "error": ""}
_live: dict = {}
_live_lock = threading.Lock()


class Bad(Exception):
    pass


def folder():
    return config.STATE / "speech"


def settings():
    s = config.load()["speech"]
    return {"model": s["model"] if s["model"] in MODELS else "small", "language": s["language"] if s["language"] in LANGS else ""}


def status():
    return {"models": [{"id": k, "label": v[0], "size": v[1], "note": v[2], "ready": _downloaded(k)} for k, v in MODELS.items()],
            "languages": LANGS, "loaded": next(iter(_loaded), ""), **_state, **settings()}


def _downloaded(name):
    return any((folder() / "models").glob(f"models--*{name}*/snapshots/*/model.bin"))


def model(name):
    """The model, loaded (and downloaded the first time). Only one stays in memory."""
    if name not in MODELS:
        raise Bad("Unknown speech model.")
    with _lock:
        if name in _loaded:
            return _loaded[name]
        _loaded.clear()  # free the memory of the one before
        _state.update(loading=f"{'Getting' if _downloaded(name) else 'Downloading (only the first time)'} the {MODELS[name][0]} speech model…", error="")
        activity.add("job", _state["loading"])
        try:
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            os.environ.setdefault("HF_HOME", str(folder() / "hub"))
            from faster_whisper import WhisperModel
            folder().mkdir(parents=True, exist_ok=True)
            m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=max(1, (os.cpu_count() or 2) - 1),
                             download_root=str(folder() / "models"))
        except ImportError:
            _state.update(error="Speech to text is not installed. Run the installer again.")
            raise Bad(_state["error"])
        except Exception as e:
            _state.update(error=f"The speech model could not be loaded ({type(e).__name__}). Check the internet for the first download.")
            raise Bad(_state["error"])
        finally:
            _state["loading"] = ""
        _loaded[name] = m
        return m


def prepare(name):
    """Load in the background, so it is ready when the talking ends."""
    if name in _loaded or _state["loading"]:
        return
    threading.Thread(target=lambda: _quiet(model, name), daemon=True).start()


def _quiet(fn, *a):
    try:
        fn(*a)
    except Bad:
        pass


def samples(raw: bytes):
    import numpy as np
    if len(raw) % 2:
        raw = raw[:-1]
    return np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0


def _run(m, audio, lang, prompt="", fast=True):
    segs, _ = m.transcribe(audio, language=lang or None, beam_size=1 if fast else 5, vad_filter=True,
                           condition_on_previous_text=False, initial_prompt=prompt or None)
    return [(s.start, s.end, s.text.strip()) for s in segs if s.text.strip()]


def join(parts):
    return " ".join(p for p in parts if p).strip()


def once(raw: bytes, name="", lang=None):
    """A whole recording at once, for the Rec button."""
    s = settings()
    name, lang = name or s["model"], s["language"] if lang is None else lang
    audio = samples(raw)
    if len(audio) < RATE // 4:
        return ""
    m = model(name)
    activity.add("step", f"Transcribing a recording: {len(audio) / RATE:.0f} seconds, {MODELS[name][0]} model")
    return join(t for _, _, t in _run(m, audio, lang, fast=False))


# ---------- live

class Live:
    def __init__(self, name, lang):
        self.id, self.name, self.lang = secrets.token_hex(16), name, lang
        self.audio = bytearray()  # all sound of this session
        self.start = 0  # samples before this are settled
        self.settled: list[str] = []
        self.tail = ""
        self.busy = False
        self.error = ""
        self.seen = time.time()
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.done.set()


def live_start(name="", lang=None):
    s = settings()
    name, lang = name or s["model"], s["language"] if lang is None else lang
    if name not in MODELS or lang not in LANGS:
        raise Bad("Unknown speech model or language.")
    with _live_lock:
        for k in [k for k, v in _live.items() if time.time() - v.seen > IDLE]:
            _live.pop(k)
        if len(_live) >= 2:
            raise Bad("Two transcriptions are running already. Stop one first.")
        x = Live(name, lang)
        _live[x.id] = x
    prepare(name)
    activity.add("job", f"Live transcription started: {MODELS[name][0]} model, language: {LANGS[lang]}")
    return x.id


def _get(i):
    x = _live.get(i)
    if not x:
        raise Bad("This transcription has ended. Start a new one.")
    return x


def live_add(i, raw: bytes):
    x = _get(i)
    with x.lock:
        x.audio += raw[: len(raw) - len(raw) % 2]
        x.seen = time.time()
        if len(x.audio) > RATE * 2 * 60 * 120:
            raise Bad("A transcription can be up to 2 hours long.")
        if not x.busy:
            x.busy = True
            x.done.clear()
            threading.Thread(target=_work, args=(x,), daemon=True).start()
    return live_text(i)


def live_text(i):
    x = _get(i)
    return {"settled": join(x.settled), "tail": x.tail, "text": join([*x.settled, x.tail]), "seconds": len(x.audio) // (2 * RATE),
            "loading": _state["loading"], "error": x.error}


def _pass(x, final=False):
    """Transcribe the unsettled part; settle what is safe to settle."""
    with x.lock:
        raw, start = bytes(x.audio[x.start * 2:]), x.start
    audio = samples(raw)
    if len(audio) < RATE // 2 and not final:
        return
    m = model(x.name)
    segs = _run(m, audio, x.lang, prompt=join(x.settled)[-200:]) if len(audio) >= RATE // 4 else []
    dur = len(audio) / RATE
    with x.lock:
        if final:
            x.settled += [t for _, _, t in segs]
            x.tail, x.start = "", start + len(audio)
        elif dur > SETTLE and len(segs) > 1:
            x.settled += [t for _, _, t in segs[:-1]]
            x.start = start + int(segs[-1][0] * RATE)
            x.tail = segs[-1][2]
        elif dur > LONGEST:
            x.settled += [t for _, _, t in segs]
            x.tail, x.start = "", start + len(audio)
        else:
            x.tail = join(t for _, _, t in segs)


def _work(x):
    try:
        while True:
            with x.lock:
                size = len(x.audio)
            _pass(x)
            with x.lock:
                if len(x.audio) == size:  # nothing new came in while transcribing
                    x.busy = False
                    break
    except Bad as e:
        x.error = str(e)
    except Exception as e:
        x.error = f"Transcribing failed ({type(e).__name__})."
    finally:
        with x.lock:
            x.busy = False
        x.done.set()


def live_stop(i):
    """The end: transcribe what is left, carefully, and give the whole text."""
    x = _get(i)
    x.done.wait(timeout=600)
    try:
        if not x.error:
            _pass(x, final=True)
    except Bad as e:
        x.error = str(e)
    finally:
        with _live_lock:
            _live.pop(i, None)
    activity.add("job", f"Live transcription ended: {len(x.audio) // (2 * RATE)} seconds")
    return {"text": join(x.settled), "seconds": len(x.audio) // (2 * RATE), "error": x.error}
