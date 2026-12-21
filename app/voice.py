"""Text to speech on this computer, with Kokoro (kokoro-onnx) or Piper (piper-tts). Reads the AI's answers aloud.

Kokoro sounds the most natural; Piper is lighter and quicker on a slow processor, and has an Estonian voice. The models
are downloaded once (Kokoro's from its releases on GitHub, Piper's from rhasspy/piper-voices on Hugging Face, at a fixed
revision), checked against their known checksums, and kept in the program's own folder. The text never leaves the computer.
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
    "piper": ("Piper", None, 63221984, None, "lightest and quickest, less natural; one download for each voice"),
}
KOKORO = ("fp32", "int8", "fp16")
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
# Piper: rhasspy/piper-voices at this revision. file: (label, language, (model size, sha256), (settings size, sha256), speakers)
PIPER_AT = "https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/"
PIPER = {
    "en_US-lessac-medium": ("Lessac (woman)", "en_US", (63201294, "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f"),
                            (4885, "efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0"), {}),
    "en_US-amy-medium": ("Amy (woman)", "en_US", (63221984, "cf9ccdec59f05adee47173f6fb4d89e8b0c5f30c178748d2572fe4efd1d2724c"),
                         (6289, "27490c2197e3e7b566b051fc0b1dae21200e72b44c209731419effdbbe0789e5"), {}),
    "en_US-hfc_female-medium": ("HFC (woman)", "en_US", (63221984, "5b3d6e36a33a1eb0e50b54900c229127e3059400885eb5e8f128ff04b31cd73c"),
                                (6385, "8c7ed7408e7a37602ad6aff4785f44ecb69616b0153ec6a23e920713eba51fac"), {}),
    "en_US-ryan-medium": ("Ryan (man)", "en_US", (63221984, "33b53106e049f68a51f014e4fa10bf5a04e0f7d6668692dc05228cc4554c1d71"),
                          (6382, "d29061675e660113d51f81650e922134d94cab750271f9ce2bcb05121f925a60"), {}),
    "en_US-joe-medium": ("Joe (man)", "en_US", (63221984, "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2"),
                         (6284, "9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56"), {}),
    "en_GB-alba-medium": ("Alba (woman)", "en_GB", (63221984, "1f9da809b6da1ef4190bb5dd6cce4f4af803274539e9cf9e0693085150bac3d7"),
                          (6295, "ed4b1f015a8aae5eb26d4bdeed7b712c660f5698a0dd954aa6df9c8be60b900b"), {}),
    "en_GB-cori-medium": ("Cori (woman)", "en_GB", (63221984, "2e0a55e140de672aa19b182602b407607bd2e6c35fc6020c0b1516053c02e995"),
                          (6354, "7204f5ead17759278419129290e51ebb414f09f7ac6cd0e567532592956bbbac"), {}),
    "en_GB-jenny_dioco-medium": ("Jenny (woman)", "en_GB", (63221984, "62ba183a504cfcd8816ec1b50ee856ed318ccc9dd22fd0bedd7d839c95dfa20e"),
                                 (6375, "2d28804145e37cf6b277d17417769a2c84f6e4157273678dfe495240cc6e00e9"), {}),
    "en_GB-alan-medium": ("Alan (man)", "en_GB", (63221984, "149984ff0aedb53d9d5a0051f5ce5d0532bca5237d7a8f16ec624d4d98904dd1"),
                          (6251, "7031e69a78c5341023de991664157704abc5c2e1e8068cdf0e91c7338fcfe685"), {}),
    "et_EE-news-medium": ("", "et_EE", (76757937, "e4a55ec42364c5a2d060bf51ef7525b141b24cd56426f61a3702b44f68f5f21f"),
                          (6353, "281235a43df750a5ca3edc0c752a74c3487e63609c53468a7fce1d4b93d161af"),
                          {"mari": (2, "Mari (woman)"), "vesta": (3, "Vesta (woman)"), "albert": (0, "Albert (man)"), "kalev": (1, "Kalev (man)")}),
}
PLANGS = {"en_US": ("American English", "a"), "en_GB": ("British English", "b"), "et_EE": ("Estonian", "et")}
# a Piper voice is its file, and for a file with several speakers also the speaker: et_EE-news-medium:mari
PVOICES = [f"{f}:{k}" if p[4] else f for f, p in PIPER.items() for k in (p[4] or [""])]
SAMPLES = {"a": "Hello! This is how I will read my answers to you.", "b": "Hello! This is how I will read my answers to you.",
           "e": "¡Hola! Así leeré mis respuestas en voz alta.", "f": "Bonjour ! Voici comment je lirai mes réponses à voix haute.",
           "h": "नमस्ते! मैं अपने उत्तर ऐसे पढ़कर सुनाऊँगा।", "i": "Ciao! Ecco come leggerò le mie risposte ad alta voce.",
           "p": "Olá! É assim que vou ler as minhas respostas em voz alta.", "et": "Tere! Nii loen ma sulle oma vastuseid ette."}
SPEEDS = (0.7, 1.4)
LONGEST = 1500  # letters in one piece to speak
FIRST, PIECE = 120, 420  # letters: the first piece is short, so the voice starts soon
GROW = 1.6  # each next piece may be this much longer, so it can be made while the one before it plays

_lock = threading.Lock()  # one model loads at a time
_say = threading.Lock()  # one piece is spoken at a time; the processor is busy enough
_loaded: dict = {}  # model id (or piper:file) -> Kokoro or PiperVoice
_used = [0.0]  # when it was last asked for
_talk = [0.0]  # when an answer was last cut into pieces or spoken
_pace: dict = {}  # model id -> seconds of work for one second of speech, the last time
_state = {"loading": "", "error": ""}


class Bad(Exception):
    pass


def folder():
    return config.STATE / "voice"


def voice_label(v):
    if v in PVOICES:
        f, _, k = v.partition(":")
        return PIPER[f][4][k][1] if k else PIPER[f][0]
    name = v[3:].replace("_", " ").title()
    who = "woman" if v[1] == "f" else "man"
    return f"{name} ({who}{', best' if v in BEST else ', good' if v in GOOD else ''})"


def settings():
    s = config.load()["voice"]
    try:
        speed = min(max(float(s.get("speed", 1)), SPEEDS[0]), SPEEDS[1])
    except (TypeError, ValueError):
        speed = 1.0
    m = s["model"] if s.get("model") in MODELS else "fp32"
    v = (s.get("piper_voice") if s.get("piper_voice") in PVOICES else PVOICES[0]) if m == "piper" else \
        s["voice"] if s.get("voice") in VOICES else "af_heart"
    return {"model": m, "voice": v, "speed": round(speed, 2)}


def remember(model, v, speed):
    """Kokoro and Piper each keep their own voice, so going back to one finds the voice it had. An empty voice keeps it."""
    if model not in MODELS or (v and v not in (PVOICES if model == "piper" else VOICES)):
        raise Bad("Unknown voice model or voice.")
    key = "piper_voice" if model == "piper" else "voice"
    config.update(lambda s: s["voice"].update({"model": model, "speed": round(speed, 2), **({key: v} if v else {})}))


def _pfiles(v):
    """The two files of a Piper voice: (path, url, size, sha256) for the model and for its settings."""
    f = v.partition(":")[0]
    lang, name, quality = f.split("-")
    where = f"{lang[:2]}/{lang}/{name}/{quality}/{f}"
    return [(folder() / "piper" / (f + ext), PIPER_AT + where + ext, *size_sha) for ext, size_sha in ((".onnx.json", PIPER[f][3]), (".onnx", PIPER[f][2]))]


def _ready(name, v=""):
    if name == "piper":
        s = settings()
        return all(p.is_file() for p, *_ in _pfiles(v or (s["voice"] if s["model"] == "piper" else PVOICES[0])))
    return (folder() / MODELS[name][1]).is_file() and (folder() / VOICES_FILE[0]).is_file()


def status():
    s = settings()
    groups, pgroups = {}, {}
    for v in VOICES:
        groups.setdefault(LANGS[v[0]][1], []).append({"id": v, "label": voice_label(v)})
    for v in PVOICES:
        pgroups.setdefault(PLANGS[PIPER[v.partition(":")[0]][1]][0], []).append({"id": v, "label": voice_label(v), "ready": _ready("piper", v)})
    loaded = next(iter(_loaded), "")
    return {"models": [{"id": k, "label": m[0], "size": f"{(m[2] + (0 if k == 'piper' else VOICES_FILE[1])) / 1e6:.0f} MB", "note": m[4],
                        "ready": _ready(k), "pace": _pace.get(k)} for k, m in MODELS.items()],
            "voices": groups, "piper_voices": pgroups, "speeds": SPEEDS,
            "loaded": "piper" if loaded == "piper:" + s["voice"].partition(":")[0] else loaded if loaded in KOKORO else "", **_state, **s}


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _get(name, size, sha, to=None, url=None):
    """One file from the release, checked, then put in place. A broken or changed file is thrown away."""
    to = to or folder() / name
    if to.is_file():
        return
    part = to.with_name(to.name + ".part")
    to.parent.mkdir(parents=True, exist_ok=True)

    def progress(done, total=None):
        _state["loading"] = f"Downloading the voice (only the first time): {name}, {100 * done // size}%"
    download(url or RELEASE + name, part, progress)
    if part.stat().st_size != size or _sha(part) != sha:
        part.unlink(missing_ok=True)
        raise Bad("The downloaded voice file was not the expected one, so it was thrown away. Try again later.")
    part.replace(to)


def model(name, v=""):
    """The Kokoro model, or a Piper voice, loaded (and downloaded the first time). One stays in memory."""
    if name not in MODELS or (name == "piper" and v not in PVOICES):
        raise Bad("Unknown voice model.")
    key = "piper:" + v.partition(":")[0] if name == "piper" else name
    what = f"Piper voice {voice_label(v)}" if name == "piper" else f"{MODELS[name][0]} voice model"
    _used[0] = time.time()
    with _lock:
        if key in _loaded:
            return _loaded[key]
        _loaded.clear()  # free the memory of the other one
        _state.update(loading=f"{'Getting' if _ready(name, v) else 'Downloading (only the first time)'} the {what}…", error="")
        activity.add("job", _state["loading"])
        try:
            if name == "piper":
                for to, url, size, sha in _pfiles(v):
                    _get(to.name, size, sha, to, url)
                from piper_tts import PiperVoice
                p = _pfiles(v)
                k = PiperVoice.load(str(p[1][0]), str(p[0][0]))
            else:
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
        _loaded[key] = k
        activity.add("step", f"The {what} is ready")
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


def prepare(name="", v=""):
    """Download and load in the background, so the first answer is read without a wait."""
    s = settings()
    name = name or s["model"]
    if name == "piper" and not v:
        v = s["voice"] if s["model"] == "piper" else PVOICES[0]
    if ("piper:" + v.partition(":")[0] if v else name) in _loaded or _state["loading"]:
        return
    threading.Thread(target=_quiet, args=(name, v), daemon=True).start()


def _quiet(name, v=""):
    try:
        model(name, v)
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
    if voice not in VOICES and voice not in PVOICES:
        raise Bad("Unknown voice.")
    # the voice says which program speaks; a Kokoro voice uses the chosen Kokoro model
    name = "piper" if voice in PVOICES else s["model"] if s["model"] in KOKORO else "fp32"
    text = (text or "").strip()[:LONGEST]
    if not text:
        raise Bad("Nothing to read.")
    v = voice if name == "piper" else ""
    if ("piper:" + v.partition(":")[0] if v else name) not in _loaded and not _ready(name, v):
        prepare(name, v)
        raise Bad("The voice is being downloaded (only the first time). Answers are read aloud when it is ready.")
    k = model(name, v)
    speed = min(max(speed, SPEEDS[0]), SPEEDS[1])
    with _say:
        activity.add("step", f"Reading aloud: {len(text)} letters, voice {voice_label(voice)}")
        began = time.time()
        if name == "piper":
            import numpy as np
            from piper_tts import SynthesisConfig
            f, _, who = voice.partition(":")
            cfg = SynthesisConfig(speaker_id=PIPER[f][4][who][0] if who else None, length_scale=1 / speed, sentence_silence=0.25)
            parts = [c.audio_float_array for c in k.synthesize(text, cfg)]
            audio, rate = (np.concatenate(parts) if parts else np.zeros(1, dtype="float32")), k.config.sample_rate
        else:
            audio, rate = k.create(text, voice=voice, speed=speed, lang=LANGS[voice[0]][0])
        took, long = time.time() - began, len(audio) / rate
        _talk[0] = _used[0] = time.time()
        if long:
            _pace[name] = round(took / long, 2)
        activity.add("step", f"Made {long:.1f} s of speech in {took:.1f} s")
    return wav(audio, rate)


def sample(voice):
    if voice in PVOICES:
        return say(SAMPLES[PLANGS[PIPER[voice.partition(":")[0]][1]][1]], voice)
    return say(SAMPLES[voice[0]] if voice in VOICES else "", voice)
