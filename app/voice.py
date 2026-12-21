"""Text to speech on this computer, with Kokoro (kokoro-onnx). Reads the AI's answers aloud.

The model and the voices are downloaded once from the kokoro-onnx releases on GitHub, checked against their known
checksums, and kept in the program's own folder. The text never leaves the computer.
"""
import hashlib
import io
import re
import threading
import time
import wave
from pathlib import Path

from . import activity, config
from .netguard import FetchError, download

RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
# id: (label, file, size in bytes, sha256, what it is like). The small file is not the quick one: its 8-bit steps have no
# fast path on most processors, so it can be many times slower than the full one.
MODELS = {
    "fp32": ("Kokoro full", "kokoro-v1.0.onnx", 325505369, "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
             "best sound, usually the quickest"),
    "int8": ("Kokoro small", "kokoro-v1.0.int8.onnx", 114119327, "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
             "smallest download, but usually much slower"),
    "fp16": ("Kokoro medium", "kokoro-v1.0.fp16.onnx", 163527961, "f3a290d384fbb27966d462905c71a46cef9e5fd00516b40df32a0b4afe77ac96",
             "half the download, not quicker"),
}
VOICES_FILE = ("voices-v1.0.bin", 28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d")
# the first letter of a voice is its language. Japanese and Chinese voices are left out: they need other text tools.
LANGS = {"a": ("en-us", "American English"), "b": ("en-gb", "British English"), "e": ("es", "Spanish"), "f": ("fr-fr", "French"),
         "h": ("hi", "Hindi"), "i": ("it", "Italian"), "p": ("pt-br", "Portuguese (Brazil)")}
# Kokoro's own grades: Heart and Bella are the best; the marked ones are good; the rest are fair
BEST, GOOD = {"af_heart", "af_bella"}, {"af_nicole", "bf_emma", "ff_siwis", "am_fenrir", "am_michael", "am_puck", "af_aoede", "af_kore", "bm_george"}
VOICES = ["af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah", "af_nova", "af_sky", "af_alloy", "af_jessica", "af_river",
          "am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx", "am_santa", "am_adam",
          "bf_emma", "bf_isabella", "bf_alice", "bf_lily", "bm_george", "bm_fable", "bm_lewis", "bm_daniel",
          "ef_dora", "em_alex", "em_santa", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
          "if_sara", "im_nicola", "pf_dora", "pm_alex", "pm_santa"]
SAMPLES = {"a": "Hello! This is how I will read my answers to you.", "b": "Hello! This is how I will read my answers to you.",
           "e": "¡Hola! Así leeré mis respuestas en voz alta.", "f": "Bonjour ! Voici comment je lirai mes réponses à voix haute.",
           "h": "नमस्ते! मैं अपने उत्तर ऐसे पढ़कर सुनाऊँगा।", "i": "Ciao! Ecco come leggerò le mie risposte ad alta voce.",
           "p": "Olá! É assim que vou ler as minhas respostas em voz alta."}
SPEEDS = (0.7, 1.4)
LONGEST = 1500  # letters in one piece to speak
FIRST, PIECE = 120, 420  # letters: the first piece is short, so the voice starts soon
GROW = 1.6  # each next piece may be this much longer, so it can be made while the one before it plays

_lock = threading.Lock()  # one model loads at a time
_say = threading.Lock()  # one piece is spoken at a time; the processor is busy enough
_loaded: dict = {}  # model id -> Kokoro
_used = [0.0]  # when it was last asked for
_talk = [0.0]  # when an answer was last cut into pieces or spoken
_pace: dict = {}  # model id -> seconds of work for one second of speech, the last time
_state = {"loading": "", "error": ""}


class Bad(Exception):
    pass


def folder():
    return config.STATE / "voice"


def voice_label(v):
    name = v[3:].replace("_", " ").title()
    who = "woman" if v[1] == "f" else "man"
    return f"{name} ({who}{', best' if v in BEST else ', good' if v in GOOD else ''})"


def settings():
    s = config.load()["voice"]
    try:
        speed = min(max(float(s.get("speed", 1)), SPEEDS[0]), SPEEDS[1])
    except (TypeError, ValueError):
        speed = 1.0
    return {"model": s["model"] if s.get("model") in MODELS else "fp32", "voice": s["voice"] if s.get("voice") in VOICES else "af_heart",
            "speed": round(speed, 2)}


def _ready(name):
    return (folder() / MODELS[name][1]).is_file() and (folder() / VOICES_FILE[0]).is_file()


def status():
    s = settings()
    groups = {}
    for v in VOICES:
        groups.setdefault(LANGS[v[0]][1], []).append({"id": v, "label": voice_label(v)})
    return {"models": [{"id": k, "label": m[0], "size": f"{(m[2] + VOICES_FILE[1]) / 1e6:.0f} MB", "note": m[4], "ready": _ready(k), "pace": _pace.get(k)}
                       for k, m in MODELS.items()],
            "voices": groups, "speeds": SPEEDS, "loaded": next(iter(_loaded), ""), **_state, **s}


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _get(name, size, sha):
    """One file from the release, checked, then put in place. A broken or changed file is thrown away."""
    to = folder() / name
    if to.is_file():
        return
    part = to.with_name(to.name + ".part")
    folder().mkdir(parents=True, exist_ok=True)

    def progress(done, total=None):
        _state["loading"] = f"Downloading the voice (only the first time): {name}, {100 * done // size}%"
    download(RELEASE + name, part, progress)
    if part.stat().st_size != size or _sha(part) != sha:
        part.unlink(missing_ok=True)
        raise Bad("The downloaded voice file was not the expected one, so it was thrown away. Try again later.")
    part.replace(to)


def model(name):
    """The Kokoro model, loaded (and downloaded the first time). One stays in memory."""
    if name not in MODELS:
        raise Bad("Unknown voice model.")
    _used[0] = time.time()
    with _lock:
        if name in _loaded:
            return _loaded[name]
        _loaded.clear()  # free the memory of the other one
        _state.update(loading=f"{'Getting' if _ready(name) else 'Downloading (only the first time)'} the {MODELS[name][0]} voice model…", error="")
        activity.add("job", _state["loading"])
        try:
            _get(*VOICES_FILE)
            _get(*MODELS[name][1:4])
            from kokoro_onnx import Kokoro
            k = Kokoro(str(folder() / MODELS[name][1]), str(folder() / VOICES_FILE[0]))
        except Bad as e:
            _state.update(error=str(e))
            raise
        except FetchError as e:
            _state.update(error=f"The voice could not be downloaded: {e}")
            raise Bad(_state["error"])
        except ImportError:
            _state.update(error="Reading aloud is not installed. Run the installer again.")
            raise Bad(_state["error"])
        except Exception as e:
            _state.update(error=f"The voice model could not be loaded ({type(e).__name__}).")
            raise Bad(_state["error"])
        finally:
            _state["loading"] = ""
        _loaded[name] = k
        activity.add("step", f"The {MODELS[name][0]} voice model is ready")
        return k


def release(idle=0):
    """Lets go of the voice after it was idle for so many seconds. A sentence being spoken keeps it until it ends."""
    if not _loaded or time.time() - _used[0] < idle:
        return False
    if not _lock.acquire(blocking=False):  # being loaded or downloaded now
        return False
    try:
        _loaded.clear()
    finally:
        _lock.release()
    return True


def busy(quiet=10):
    """An answer is being read aloud, or was a moment ago. Work that can wait, such as naming a chat, waits for it."""
    return _say.locked() or bool(_state["loading"]) or time.time() - _talk[0] < quiet


def prepare(name=""):
    """Download and load in the background, so the first answer is read without a wait."""
    name = name or settings()["model"]
    if name in _loaded or _state["loading"]:
        return
    threading.Thread(target=_quiet, args=(name,), daemon=True).start()


def _quiet(name):
    try:
        model(name)
    except Bad:
        pass


# ---------- text: what is said, and in which pieces

def clean(text):
    """Markdown into plain sentences: no links, code, pictures, tables or marks."""
    t = re.sub(r"```.*?(```|$)", " ", text or "", flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\((?:https?://|/)[^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"\s*\[\d+(?:[,–-]\s*\d+)*\]", "", t)  # source numbers such as [1] or [2, 3]
    lines = []
    for line in t.splitlines():
        s = line.strip()
        if re.fullmatch(r"\|?[\s:|-]+\|?", s) and "-" in s:
            continue  # the line under a table's head
        if s.startswith("|"):
            s = ", ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
        s = re.sub(r"^(#{1,6}|>+|[-*+•]|\d+[.)])\s+", "", s)
        s = re.sub(r"(\*\*|__|`|~~|\*)", "", s)
        if s and not re.search(r"[.!?:;…]$", s):
            s += "."  # headings and list items get a pause
        lines.append(s)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def pieces(text):
    """Whole sentences, in pieces: a short first one, then longer ones."""
    _talk[0] = time.time()
    out, now, most = [], "", FIRST
    for s in re.split(r"(?<=[.!?…])\s+", clean(text)):
        while len(s) > PIECE:  # one very long sentence: cut at a comma or a space
            cut = max(s.rfind(", ", 0, PIECE), s.rfind(" ", 0, PIECE))
            cut = cut if cut > 40 else PIECE
            out += [x for x in (now, s[:cut + 1].strip()) if x]
            now, s = "", s[cut + 1:].strip()
        if now and len(now) + len(s) + 1 > most:
            out.append(now)
            now, most = "", min(PIECE, max(FIRST, int(len(now) * GROW)))
        now = f"{now} {s}".strip()
    if now:
        out.append(now)
    return out


def wav(audio, rate):
    import numpy as np
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return b.getvalue()


def say(text, voice="", speed=None):
    """One piece of text as WAV sound, in the chosen (or given) voice."""
    s = settings()
    voice, speed = voice or s["voice"], s["speed"] if speed is None else speed
    if voice not in VOICES:
        raise Bad("Unknown voice.")
    text = (text or "").strip()[:LONGEST]
    if not text:
        raise Bad("Nothing to read.")
    if s["model"] not in _loaded and not _ready(s["model"]):
        prepare(s["model"])
        raise Bad("The voice is being downloaded (only the first time). Answers are read aloud when it is ready.")
    k = model(s["model"])
    with _say:
        activity.add("step", f"Reading aloud: {len(text)} letters, voice {voice_label(voice)}")
        began = time.time()
        audio, rate = k.create(text, voice=voice, speed=min(max(speed, SPEEDS[0]), SPEEDS[1]), lang=LANGS[voice[0]][0])
        took, long = time.time() - began, len(audio) / rate
        _talk[0] = _used[0] = time.time()
        if long:
            _pace[s["model"]] = round(took / long, 2)
        activity.add("step", f"Made {long:.1f} s of speech in {took:.1f} s")
    return wav(audio, rate)


def sample(voice):
    return say(SAMPLES[voice[0]] if voice in VOICES else "", voice)
