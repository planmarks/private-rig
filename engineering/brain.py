"""The AI side of Engineering: which model does what, what it is given to read, and the answers and files it writes.

Models run in Ollama on this computer. Models from Hugging Face come through Ollama too (hf.co/...). Engineering itself
has no internet: it reads the project, the Library (its own index of it) and, if allowed, documents from My Space,
which My Space hands over one search at a time.
"""
import base64
import csv
import io
import json
import os
import re
import time
from pathlib import Path

import httpx

from app import config, turn

from . import projects as pj

TASKS = {
    "chat": "Chat and planning",
    "docs": "Writing the documentation",
    "vision": "Reading pictures",
    "code": "Code: firmware and KiCad scripts",
    "cad": "3D models: OpenSCAD code",
}
SPACE_FOLDERS = {"documents": "Documents", "projects": "Projects", "work": "Work", "notes": "Notes", "portfolio": "Portfolio"}
DEFAULTS = {"models": {}, "library": True, "space": ["documents", "projects", "work"], "context": 8192, "parallel": False}
SPACE = os.environ.get("LOCALAI_SPACE", "http://127.0.0.1:8081")
OFF = "Ollama is not running. Start it, or restart the computer."
PASSAGE = 1200


class Trouble(Exception):
    """Something the user should read."""


# ---------- settings

def settings():
    try:
        d = json.loads((config.STATE / "engineering.json").read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    out = {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}}
    out["models"] = {k: v for k, v in (out["models"] if isinstance(out["models"], dict) else {}).items() if k in TASKS and isinstance(v, str)}
    out["space"] = [x for x in out["space"] if x in SPACE_FOLDERS] if isinstance(out["space"], list) else []
    out["library"] = bool(out["library"])
    out["parallel"] = out["parallel"] is True
    out["context"] = out["context"] if out["context"] in (4096, 8192, 16384, 32768) else 8192
    return out


def save_settings(**changes):
    d = settings()
    d.update(changes)
    config.atomic_write(config.STATE / "engineering.json", json.dumps(d))
    return settings()


# ---------- models

def _stranger():
    """True if the web-reading program itself answers on Ollama's port. Project text must never go to it."""
    try:
        import pwd
        uid = str(pwd.getpwnam("aiagent").pw_uid)
    except (ImportError, KeyError):
        return False
    port = f"{httpx.URL(config.OLLAMA).port or 80:04X}"
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            rows = Path(f).read_text().splitlines()[1:]
        except FileNotFoundError:
            continue
        except OSError:
            return True
        for p in map(str.split, rows):
            if p[1].endswith(":" + port) and p[3] == "0A" and p[7] == uid:
                return True
    return False


def _client(timeout=600):
    return httpx.Client(base_url=config.OLLAMA, timeout=httpx.Timeout(timeout, connect=5), trust_env=False)


def models():
    """Models on this computer: [{name, size, vision}]. Models that run on Ollama's own servers are left out."""
    if _stranger():
        raise Trouble("Another program is using Ollama's place, so nothing was sent. Restart the computer.")
    try:
        with _client(10) as c:
            r = c.get("/api/tags")
            r.raise_for_status()
            got = r.json().get("models") or []
    except (httpx.HTTPError, ValueError):
        raise Trouble(OFF)
    out = []
    for m in got:
        name = str(m.get("name", ""))
        if not name or m.get("remote_host") or m.get("remote_model") or re.search(r"[:-]cloud$", name.lower()) or m.get("size", 0) < 50_000_000:
            continue
        caps = m.get("capabilities")
        if caps and "completion" not in caps:
            continue  # embeddings only
        out.append({"name": name, "size": m.get("size", 0), "vision": bool(caps and "vision" in caps) if caps else None})
    return out


def _suggested():
    try:
        return json.loads((Path(__file__).resolve().parent.parent / "hardware.json").read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError, AttributeError):
        return None


def chosen(names=None):
    """The model for each task: the one picked in Settings, else the chat one, else the one that suits this computer."""
    names = names if names is not None else [m["name"] for m in models()]
    s = settings()["models"]
    first = next((n for n in [s.get("chat"), _suggested(), config.DEFAULT_MODEL, *names] if n in names), "")
    out = {t: s.get(t) if s.get(t) in names else first for t in TASKS}
    out["vision"] = s.get("vision") if s.get("vision") in names else ""  # a picture needs a model that can see
    return out


def model_for(task):
    m = chosen()[task]
    if not m:
        raise Trouble("Pick a model for reading pictures in Settings." if task == "vision" else
                      "No AI model is downloaded. Open Settings to download one.")
    return m


def pull(name, progress):
    """Downloads a model through Ollama: a name from ollama.com, or hf.co/<user>/<repo>[:<quant>] from Hugging Face."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,180}", name or ""):
        raise Trouble("Write a model name such as qwen3.5:4b or hf.co/<user>/<repo>:Q4_K_M.")
    try:
        with _client(None) as c, c.stream("POST", "/api/pull", json={"model": name, "stream": True}) as r:
            if r.status_code != 200:
                r.read()
                raise Trouble(f"Ollama could not download {name}.")
            for line in r.iter_lines():
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise Trouble(str(d["error"])[:300])
                pct = f" {100 * d.get('completed', 0) // d['total']}%" if d.get("total") else ""
                progress(str(d.get("status", ""))[:80] + pct)
    except httpx.HTTPError:
        raise Trouble("The download stopped. Try again; it continues where it left off.")


def chat(task, messages, schema=None, limit=1500, each=None, stop=lambda: False, info=None, model=None):
    """Asks the model for a task. each(piece) gets the text as it comes. Returns the whole text.
    info, a dict, gets cut=True when the model stopped at the length limit rather than at its end.
    model: use this one instead of the one Settings gives the task."""
    if _stranger():
        raise Trouble("Another program is using Ollama's place, so nothing was sent. Restart the computer.")
    many = settings()["parallel"]
    body = {"model": model or model_for(task), "messages": messages, "stream": True, "think": False, "keep_alive": turn.KEEP_MANY if many else turn.KEEP_ONE,
            "options": {"num_ctx": settings()["context"], "num_predict": limit, "temperature": 0.2}}
    if schema:
        body["format"] = schema
    if not many:
        try:
            turn.make_room(body["model"])
        except turn.TooBig as e:
            raise Trouble(str(e))
    out = []
    try:
        for attempt in (1, 2):
            with _client() as c, c.stream("POST", "/api/chat", json=body) as r:
                if r.status_code != 200:
                    text = r.read().decode("utf-8", "replace")
                    if attempt == 1 and "think" in text.lower():
                        body.pop("think")  # some models do not know this option
                        continue
                    if r.status_code == 404:
                        raise Trouble(f"The model {body['model']} is not downloaded. Pick another in Settings.")
                    raise Trouble("The model could not answer. Pick another model in Settings, or try again.")
                for line in r.iter_lines():
                    if stop():
                        raise Trouble("Stopped.")
                    d = json.loads(line) if line else {}
                    if d.get("error"):
                        raise Trouble("The model stopped: " + str(d["error"])[:200])
                    if d.get("done") and info is not None:
                        info["cut"] = d.get("done_reason") == "length"
                    t = (d.get("message") or {}).get("content")
                    if t:
                        out.append(t)
                        if each:
                            each(t)
            break
    except httpx.ConnectError:
        raise Trouble(OFF)
    except (httpx.HTTPError, ValueError):
        raise Trouble("The model stopped answering. Try again.")
    return re.sub(r"(?s)<think>.*?</think>", "", "".join(out)).strip()


def _json(task, system, user, schema, limit=1500, stop=lambda: False):
    text = chat(task, [{"role": "system", "content": system}, {"role": "user", "content": user}], schema, limit, stop=stop)
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


# ---------- what the model reads

STOP = set("""a an and are as at be but by can do for from has have how i in into is it its me my of on or our so that the
their them then there these this to was we what when where which who will with would you your should could make made about need
needs want please use using used""".split())


def words(text):
    out = []
    for w in re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", str(text).lower()):
        if w in STOP or len(w) < 2:
            continue
        if w not in out:
            out.append(w)
    return out[:30]


def pieces(text, size=PASSAGE):
    """Text cut at paragraph ends into pieces of about this size."""
    out, now = [], ""
    for para in re.split(r"\n\s*\n", str(text).replace("\r", "")):
        para = para.strip()
        while len(para) > size:
            cut = para.rfind(" ", size // 2, size)
            cut = cut if cut > 0 else size
            if now:
                out.append(now)
                now = ""
            out.append(para[:cut])
            para = para[cut:].strip()
        if now and len(now) + len(para) > size:
            out.append(now)
            now = ""
        now = (now + "\n\n" + para).strip()
    if now:
        out.append(now)
    return out


def _score(ws, text):
    t = text.lower()
    return sum(1 + min(3, t.count(w)) * 0.3 for w in ws if w in t)


def project_texts(project):
    """(label, text) for every file the model may read in a project: its own files and what was read from sources."""
    out = []
    for x in pj.tree(project):
        if x["folder"]:
            continue
        k = pj.kind(x["path"])
        if x["path"].startswith("sources/"):
            t = pj.source_text(project, x["path"])
            if t:
                out.append((x["path"], t))
        elif k in pj.EDIT and x["size"] <= pj.SMALL:
            out.append((x["path"], pj.locate(project, x["path"]).read_bytes().decode("utf-8", "replace")))
    try:  # the KiCad schematic and board, as KiCad itself reads them
        from . import kicad
        if kicad.files(project) and kicad.status()["installed"]:
            out.append(("KiCad schematic and board", kicad.summary(project)))
    except Exception:  # noqa: BLE001  KiCad's state is extra; the chat works without it
        pass
    return out


def library(question, n=4):
    if not settings()["library"]:
        return []
    from app import docs
    try:
        rows = docs.search(words(question), n * 3)
    except Exception:  # noqa: BLE001 - no index yet
        return []
    out, per = [], {}
    for doc, _, place, title, body in rows:
        if per.get(doc, 0) >= 2:
            continue
        per[doc] = per.get(doc, 0) + 1
        out.append(("Library: " + title + (f", {place}" if place else ""), body[:PASSAGE]))
        if len(out) >= n:
            break
    return out


def space_key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "engineering-key").is_file():
        return (Path(d) / "engineering-key").read_text().strip()
    return os.environ.get("LOCALAI_ENGINEERING_KEY", "")


def my_space(question, n=4):
    """Passages from the My Space folders allowed in Settings. My Space decides what it hands over."""
    folders, key = settings()["space"], space_key()
    if not folders or len(key) < 32:
        return []
    try:
        r = httpx.post(SPACE + "/api/engineering/find", json={"q": str(question)[:500], "folders": folders},
                       headers={"x-engineering-key": key}, timeout=20, trust_env=False)
        got = r.json() if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return []
    return [("My Space: " + str(x.get("path", ""))[:200], str(x.get("text", ""))[:PASSAGE]) for x in got[:n] if isinstance(x, dict)]


def gather(project, question, room=9000, outside=True):
    """The pieces the model reads for a question: the best of the project, then the Library and My Space.
    Returns [(label, text)], numbered in this order for [n] marks."""
    ws = words(question)
    mine = []
    for label, text in project_texts(project):
        for i, part in enumerate(pieces(text)):
            s = _score(ws, part) + (0.6 if label in ("README.md", "TECHNICAL.md") and i == 0 else 0)
            mine.append((s, label, part))
    try:  # the shared datasheets this project uses
        from . import datasheets as ds
        for x in ds.used(project):
            if x["shelf"]:
                for part in pieces(ds.text_of(x["hash"])[:400_000]):
                    mine.append((_score(ws, part), x["path"], part))
    except Exception:  # noqa: BLE001  the shelf is extra; the chat works without it
        pass
    mine.sort(key=lambda x: -x[0])
    out, used = [], 0
    for s, label, part in mine:
        if s <= 0 and out:
            break
        if used + len(part) > room * 0.7:
            continue
        out.append((label, part))
        used += len(part)
    if outside and ws:
        for label, part in library(question) + my_space(question):
            if used + len(part) > room:
                break
            out.append((label, part))
            used += len(part)
    return out


def brief(project):
    c = pj.card(project)
    return f"Project: {c.get('name', project)}\nKind: {pj.KINDS.get(c.get('kind'), 'Other')}\nDescription from the owner:\n{c.get('description', '')}"


ENGINEER = ("You are an engineering assistant for one person who designs mechanical parts, device enclosures and electronic "
            "devices (STM32, ESP32, Raspberry Pi, RP2040 and other common chips). Be concrete: numbers with units, part "
            "numbers, materials, tolerances. Say plainly when something is a guess or must be checked in a datasheet. Never "
            "invent part numbers you are not sure of: write 'to choose' instead.")


# ---------- chat

def chats(project):
    try:
        d = json.loads((pj.project_dir(project) / pj.META / "chat.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _keep_chat(project, turns):
    config.atomic_write(pj.project_dir(project) / pj.META / "chat.json", json.dumps(turns[-200:], ensure_ascii=False), 0o660)


def clear_chat(project):
    _keep_chat(project, [])


def answer(project, question, each=None, stop=lambda: False):
    """Answers in the project's chat. Returns {text, sources}."""
    turns = chats(project)
    found = gather(project, question + " " + " ".join(t["q"] for t in turns[-2:]))
    numbered = "\n\n".join(f"[{n}] {label}\n{text}" for n, (label, text) in enumerate(found, 1))
    system = (ENGINEER + " Answer from the numbered texts when they hold the answer, and put their numbers in square brackets "
              "like [2]. Use your own knowledge for general engineering, and say so. Plain Markdown, short.")
    msgs = [{"role": "system", "content": system},
            {"role": "user", "content": brief(project) + "\n\nTexts:\n" + (numbered or "(none)")}]
    for t in turns[-4:]:
        msgs += [{"role": "user", "content": t["q"][:1500]}, {"role": "assistant", "content": t["a"][:2500]}]
    msgs.append({"role": "user", "content": question})
    text = chat("chat", msgs, limit=1500, each=each, stop=stop)
    marks = {int(n) for n in re.findall(r"\[(\d+)\]", text) if 0 < int(n) <= len(found)}
    sources = [{"n": n, "label": label, "used": n in marks} for n, (label, _) in enumerate(found, 1)]
    with pj._lock:
        turns = chats(project) + [{"q": question, "a": text, "time": time.time(), "sources": sources}]
        _keep_chat(project, turns)
    return {"text": text, "sources": sources}


# ---------- pictures

def describe_picture(project, path, stop=lambda: False):
    p = pj.locate(project, path)
    raw = p.read_bytes()
    if len(raw) > 20_000_000:
        text = "(The picture is too big to read. Make it smaller than 20 MB.)"
    else:
        msgs = [{"role": "user", "content": "This picture belongs to an engineering project. Describe what it shows: the object, its "
                 "parts, shape, materials, any text, labels, connectors, chips and markings, and sizes if a ruler or a grid shows "
                 "them. Plain sentences.", "images": [base64.b64encode(raw).decode()]}]
        text = "Picture description (written by the AI model):\n" + chat("vision", msgs, limit=700, stop=stop)
    pj.set_source_text(project, path, text)
    return text


# ---------- the documentation

COMMON = ["README.md", "TECHNICAL.md", "ROADMAP.md", "BOM.csv", "TESTING.md", "OPEN_QUESTIONS.md"]
# written only when the project has that side: the model decides first, and the owner can change each answer
OPTIONAL = {
    "ELECTRONICS.md": "the project has electronics: a circuit board, charger, power supply, sensors, LEDs or wiring",
    "FIRMWARE.md": "the project has a microcontroller, processor or other programmable chip that runs code written for it",
    "SOFTWARE.md": "the project needs a program outside the device: a phone or PC app, a server, a dashboard or scripts",
    "MECHANICAL.md": "the project has physical parts to make or assemble: a housing, bracket, mount, printed or machined parts",
    "SAFETY.md": "the project has real risks: lithium batteries, mains or high voltage, high current, heat, moving parts, "
                 "pressure, lasers, or use by children",
}
USUAL = {"device": ["ELECTRONICS.md"], "part": ["MECHANICAL.md"], "enclosure": ["MECHANICAL.md"], "other": []}
PLAN_SCHEMA = {"type": "object", "properties": {"docs": {"type": "array", "items": {"type": "object", "properties": {
    "name": {"type": "string", "enum": list(OPTIONAL)}, "needed": {"type": "boolean"}, "why": {"type": "string"}},
    "required": ["name", "needed", "why"]}}}, "required": ["docs"]}
WHAT = {
    "README.md": "the project description: what it is, who it is for, what problem it solves, the main features, and the "
                 "current state. Start with '# <project name>'.",
    "TECHNICAL.md": "the technical description: requirements as a numbered list (with numbers and units), operating "
                    "conditions, interfaces, materials or chips chosen and why, power, sizes, standards that apply, and risks.",
    "ROADMAP.md": "the roadmap: phases from idea to a finished, tested item (concept, design, prototype, test, revision, "
                  "production), each with tasks as Markdown checkboxes '- [ ]' and what 'done' means.",
    "TESTING.md": "the test plan: what to measure or try, how, with what tools, and what result passes.",
    "OPEN_QUESTIONS.md": "the open questions and decisions still to make, each with the options and what the answer depends on.",
    "ELECTRONICS.md": "the electronics: block diagram in words, the microcontroller and why, power supply and budget (a table), "
                      "every interface and the pins it uses (a table), protection, connectors, and PCB notes (layers, size, "
                      "mounting holes).",
    "FIRMWARE.md": "the firmware plan: microcontroller, toolchain (for example PlatformIO, ESP-IDF, STM32Cube, Pico SDK), modules "
                   "and their jobs, states, timing, how it is flashed and debugged, and the first program to write.",
    "SOFTWARE.md": "the software outside the device: what runs where (phone, PC, server), how it talks to the device "
                   "(protocol, messages), the screens or commands, and the toolchain.",
    "SAFETY.md": "the safety: every hazard (a table: hazard, when it happens, how bad, how it is prevented), the protections "
                 "in the design, the limits never to exceed, safe handling, charging, storage and disposal, and standards that apply.",
    "MECHANICAL.md": "the mechanical design: overall sizes, wall thickness, material and how it is made (3D printing, CNC, sheet "
                     "metal, moulding), tolerances, fasteners (with sizes), how it opens and is assembled, cut-outs, and for an "
                     "enclosure how the board is held and cooled.",
}
BOM_SCHEMA = {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
    "item": {"type": "string"}, "qty": {"type": "number"}, "spec": {"type": "string"}, "manufacturer": {"type": "string"},
    "mpn": {"type": "string"}, "package": {"type": "string"}, "supplier": {"type": "string"}, "notes": {"type": "string"}},
    "required": ["item", "qty"]}}}, "required": ["rows"]}
BOM_HEAD = ["Item", "Qty", "Value or spec", "Manufacturer", "Part number", "Package or footprint", "Supplier", "Notes"]


def _plan_key(project):
    c = pj.card(project)
    sources = sorted(x["path"] for x in pj.tree(project) if x["path"].startswith("sources/") and not x["folder"])
    return pj.sha("\n".join([c.get("kind", ""), c.get("description", ""), *sources]).encode())


def plan(project):
    """Each optional document: {name, needed, why, by: "ai" | "owner" | "usual"}, and whether it is out of date."""
    c = pj.card(project)
    got = c.get("plan") if isinstance(c.get("plan"), dict) else {}
    usual = USUAL.get(c.get("kind"), [])
    out = []
    for name in OPTIONAL:
        x = got.get(name) if isinstance(got.get(name), dict) else None
        out.append({"name": name, "needed": bool(x["needed"]), "why": str(x.get("why", "")), "by": x.get("by", "ai")} if x else
                   {"name": name, "needed": name in usual, "why": "", "by": "usual"})
    stale = c.get("plan_key") != _plan_key(project) or any(x["by"] == "usual" for x in out)
    return {"docs": out, "stale": stale}


def choose_doc(project, name, needed):
    """The owner's own answer for one optional document (None hands it back to the model)."""
    if name not in OPTIONAL:
        raise pj.Bad("That is not one of the optional documents.")
    c = pj.card(project)
    got = dict(c.get("plan") or {})
    if needed is None:
        got.pop(name, None)
    else:
        got[name] = {"needed": bool(needed), "why": "Your choice.", "by": "owner"}
    pj.update_card(project, plan=got)


def make_plan(project, stop=lambda: False, base=None):
    """Lets the model decide which optional documents the project needs. The owner's own answers stay."""
    c = pj.card(project)
    keep = {k: v for k, v in (c.get("plan") or {}).items() if isinstance(v, dict) and v.get("by") == "owner"}
    ask = [n for n in OPTIONAL if n not in keep]
    got = {}
    if ask:
        menu = "\n".join(f"- {n}: needed when {OPTIONAL[n]}" for n in ask)
        d = _json("docs", ENGINEER + " You decide which optional documents a project needs, before they are written. A document is "
                  "needed only when the project clearly has that side; do not add one just in case. For example a circuit with no "
                  "programmable chip needs no firmware document, and a bare circuit board with no housing needs no mechanical one.",
                  (base or material(project))[:9000] + f"\n\nOptional documents:\n{menu}\n\nFor each one, say if this project needs it, and why "
                  "in one short sentence.", PLAN_SCHEMA, 800, stop)
        for x in d.get("docs") or []:
            if isinstance(x, dict) and x.get("name") in ask and isinstance(x.get("needed"), bool):
                got[x["name"]] = {"needed": x["needed"], "why": re.sub(r"\s+", " ", str(x.get("why", "")))[:200], "by": "ai"}
        if not got:
            raise Trouble("The model could not decide which documents are needed. Try again, or pick a bigger model for "
                          "documentation in Settings.")
        usual = USUAL.get(c.get("kind"), [])
        for n in ask:  # one the model left out: what is usual for the kind
            got.setdefault(n, {"needed": n in usual, "why": "Usual for this kind of project (the model did not say).", "by": "ai"})
    pj.update_card(project, plan={**got, **keep}, plan_key=_plan_key(project))
    return plan(project)


def doc_list(project):
    """The documents this project gets, in order."""
    return COMMON + [x["name"] for x in plan(project)["docs"] if x["needed"]] + ["CLAUDE.md"]


def _changed_by_hand(project, name):
    """True if a person changed a file the program wrote (or wrote it themselves). Those are not written over."""
    p = pj.locate(project, name)
    if not p.exists():
        return False
    return pj.card(project).get("written", {}).get(name) != pj.sha(p.read_bytes())


def _write_doc(project, name, text):
    h = pj.save(project, name, text)
    c = pj.card(project)
    pj.update_card(project, written={**c.get("written", {}), name: h})


def _bom_csv(rows):
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(BOM_HEAD)
    for r in rows[:300]:
        if not isinstance(r, dict) or not str(r.get("item", "")).strip():
            continue
        qty = r.get("qty")
        qty = int(qty) if isinstance(qty, (int, float)) and qty == int(qty) else qty if isinstance(qty, (int, float)) else ""
        cells = [r.get(k, "") for k in ("item",)] + [qty] + [r.get(k, "") for k in ("spec", "manufacturer", "mpn", "package", "supplier", "notes")]
        # a cell starting with = + or @ would be a formula in a spreadsheet
        w.writerow([("'" if str(x)[:1] in "=+@\t" and str(x) else "") + re.sub(r"[\r\n]+", " ", str(x))[:300] if isinstance(x, str) else x
                    for x in cells])
    return f.getvalue()


def _claude_md(project, sheets=(), unchecked=()):
    """For Claude Code or another model that picks the project up: what it is and where things are."""
    c = pj.card(project)
    files = [x["path"] for x in pj.tree(project) if not x["folder"]]
    roles = {"README.md": "what the project is", "TECHNICAL.md": "requirements and technical choices", "ROADMAP.md": "phases and tasks",
             "BOM.csv": "bill of materials", "TESTING.md": "test plan", "OPEN_QUESTIONS.md": "decisions still to make",
             "ELECTRONICS.md": "electronics design", "FIRMWARE.md": "firmware plan", "MECHANICAL.md": "mechanical design",
             "SOFTWARE.md": "software outside the device", "SAFETY.md": "hazards and protections"}
    todo = []
    try:
        todo = re.findall(r"(?m)^\s*- \[ \] (.+)$", pj.locate(project, "ROADMAP.md").read_text(encoding="utf-8"))[:8]
    except OSError:
        pass
    t = (f"# {c.get('name', project)}\n\n{pj.KINDS.get(c.get('kind'), 'Other')}. This folder was set up by Local AI's Engineering "
         "tool. Read README.md and TECHNICAL.md first.\n\n## Files\n\n")
    t += "".join(f"- `{f}`" + (f": {roles[f]}" if f in roles else "") + "\n" for f in files if f != "CLAUDE.md")
    t += ("\n`sources/` holds what the owner gave: documents, datasheets and photos. Do not change them.\n\n"
          "## Rules\n\n- Keep BOM.csv in its columns: " + ", ".join(BOM_HEAD) + ".\n"
          "- Write a part number only when it is checked against a datasheet; otherwise write 'to choose'.\n"
          "- Move answered questions out of OPEN_QUESTIONS.md into the file they belong to.\n"
          "- Tick roadmap tasks when they are done.\n- Ask the owner before ordering parts or anything that costs money.\n")
    if sheets:
        t += ("\n## Datasheets\n\nThe documents were written from the checked facts of these datasheets (the shared ones are in "
              "the Datasheets folder next to the projects):\n\n" + "".join(f"- `{x['path']}`\n" for x in sheets))
    if unchecked:
        t += ("\nNo datasheet was given for these parts, so their values are the model's guesses until checked: " +
              ", ".join(unchecked) + ".\n")
    if todo:
        t += "\n## Next tasks (from ROADMAP.md)\n\n" + "".join(f"- {x}\n" for x in todo)
    return t


KEEP_SCHEMA = {"type": "object", "properties": {"keep": {"type": "array", "items": {"type": "integer"}}}, "required": ["keep"]}


def related(project, passages, stop=lambda: False):
    """The passages from the Library and My Space that are really about this project. They were found by shared words,
    so they can be about something else entirely; those are dropped (and so is everything when the model cannot say)."""
    if not passages:
        return []
    numbered = "\n\n".join(f"[{i}] ({label})\n{text[:900]}" for i, (label, text) in enumerate(passages, 1))
    d = _json("docs", ENGINEER + " These passages were found by a word search in the owner's library, so some may be about "
              "another subject that only shares words with the project. Keep only the passages that would help design this "
              "project; drop the others. Keeping none is fine.",
              brief(project) + "\n\nPassages:\n" + numbered + "\n\nGive the numbers of the passages to keep.", KEEP_SCHEMA, 200, stop)
    keep = {i for i in d.get("keep") or [] if isinstance(i, int)}
    return [x for i, x in enumerate(passages, 1) if i in keep]


def material(project, stop=lambda: False, report=None):
    """What the model is given to write from: the owner's words and files, the chat's decisions, and the reference
    passages that are about this project."""
    c = pj.card(project)
    talk = "\n".join(f"Q: {t['q'][:400]}\nA: {t['a'][:800]}" for t in chats(project)[-6:])
    sources = []
    for label, text in project_texts(project):
        if label.startswith("sources/"):
            sources.append(f"--- {label}\n" + text[:2500])
    found = gather(project, c.get("description", "") + " " + talk[-600:], room=3500, outside=True)
    outside = [x for x in found if x[0].startswith(("Library:", "My Space:"))]
    kept = related(project, outside, stop)
    if report is not None:
        report["references"] = {"found": len(outside), "kept": len(kept)}
    outside = kept
    base = brief(project) + "\n\n" + ("What the owner gave (read from files):\n" + "\n".join(sources)[:7000] + "\n\n" if sources else "") + \
        ("Decisions from the project chat:\n" + talk[-2500:] + "\n\n" if talk else "") + \
        ("Reference passages from the owner's library (use what fits; never mention them otherwise):\n" + "\n\n".join(f"({label})\n{text}" for label, text in outside) + "\n\n" if outside else "")
    return base


CONTINUE = ("You stopped in the middle because of the length limit. Continue exactly where you stopped: do not repeat anything, "
            "and do not add a preface.")
THINKING = re.compile(r"(?i)\b(?:wait[,.!]|hmm\b|actually,|let me (?:check|re-?check|verify|think|recalculate)\b|"
                      r"let's (?:check|verify)\b|on second thought|re-?verification\b|or is it\b|correction:)")
WRITER = (ENGINEER + " Write in plain Markdown. Do not wrap the file in a code block. Write only the finished text: do not think "
          "aloud or correct yourself in it (no 'Wait', 'Actually', 'Let me check'). Where you are not sure, write '(to check)' "
          "once and move on. Use the datasheet facts exactly; every file must agree with them and with the files written so far.")
SAFETY_SCHEMA = {"type": "object", "properties": {"dangers": {"type": "array", "items": {"type": "object", "properties": {
    "where": {"type": "string"}, "danger": {"type": "string"}, "fix": {"type": "string"}}, "required": ["where", "danger"]}}},
    "required": ["dangers"]}
REVIEWED = ("TESTING.md", "SAFETY.md", "README.md")


def _join(parts):
    out = parts[0]
    for more in parts[1:]:
        out += ("\n" if re.match(r"[#|>*-]|\d+\.\s", more) or out.endswith("\n") else " " if out[-1:].isalnum() and more[:1].isalnum()
                else "") + more
    return out


def long_text(msgs, limit=2500, stop=lambda: False):
    """A text that may be longer than one answer: when the model stops at the length limit it is asked to go on (twice at
    most). Returns (text, still_cut)."""
    info = {}
    parts = [chat("docs", msgs, limit=limit, stop=stop, info=info)]
    for _ in range(2):
        if not info.get("cut"):
            break
        info = {}
        more = chat("docs", msgs + [{"role": "assistant", "content": _join(parts)}, {"role": "user", "content": CONTINUE}],
                    limit=limit, stop=stop, info=info)
        if not more:
            break
        parts.append(more)
    text = re.sub(r"^```(?:markdown|md)?\s*\n(.*?)\n?```\s*$", r"\1", _join(parts).strip(), flags=re.S)
    return text, bool(info.get("cut"))


def thinks_aloud(text):
    return len(THINKING.findall(text)) >= 2


def safety_review(project, name, text, facts, stop=lambda: False):
    """The dangerous instructions in a document: [{where, danger, fix}]."""
    d = _json("docs", ENGINEER + " You are a strict safety reviewer. Find instructions in this document that could hurt someone, "
              "start a fire or wreck parts: for example shorting a battery or cell (even to test a protection), heating, crushing "
              "or puncturing a lithium cell, charging one unattended or on something that burns, going over the absolute maximum "
              "ratings in the datasheet facts, working on mains or high voltage without isolation, defeating a protection, or a "
              "pass test that only shows something was unsafe after it has failed. List only dangers in the document's own "
              "instructions, not its warnings. An empty list is fine.",
              brief(project) + "\n\n" + (f"Datasheet facts:\n{facts}\n\n" if facts else "") + f"The document {name}:\n{text[:12000]}",
              SAFETY_SCHEMA, 1200, stop)
    out = []
    for x in d.get("dangers") or []:
        if isinstance(x, dict) and str(x.get("danger", "")).strip():
            out.append({k: re.sub(r"\s+", " ", str(x.get(k, ""))).strip()[:300] for k in ("where", "danger", "fix")})
    return out[:15]


def _danger_lines(dangers):
    return "".join(f"- {x['where'] + ': ' if x['where'] else ''}{x['danger']}" + (f" Instead: {x['fix']}" if x["fix"] else "") + "\n"
                   for x in dangers)


def make_safe(project, name, text, facts, stop=lambda: False):
    """Reviews a document for dangerous instructions and rewrites the ones it finds. Returns (text, {found, fixed, left})."""
    found = safety_review(project, name, text, facts, stop)
    if not found:
        return text, {"found": [], "left": []}
    fixed, cut = long_text([{"role": "system", "content": WRITER + " You make a document safe. Return the whole document, changed "
                             "only where the dangers are: replace each dangerous instruction with a safe way to check the same "
                             "thing (for example a current-limited bench supply or an electronic load in place of a real cell), "
                             "or take it out. No explanation."},
                            {"role": "user", "content": f"Dangers found:\n{_danger_lines(found)}\nThe document {name}:\n{text}"}],
                           3000, stop)
    left = found
    if not cut and len(fixed) >= len(text) * 0.5:
        left = safety_review(project, name, fixed, facts, stop)
        text = fixed
    day = time.strftime("%d/%m/%Y")
    if left:
        text = (f"> **Safety warning ({day}):** a review found instructions in this file that are dangerous. Do not follow "
                f"them:\n>\n" + "".join("> " + ln + "\n" for ln in _danger_lines(left).splitlines()) + "\n" + text)
    text = text.rstrip() + (f"\n\n---\n\n*Safety review {day}: {len(found)} dangerous instruction"
                            f"{'s' if len(found) != 1 else ''} found" + (" and changed" if not left else "") + ":*\n\n" +
                            _danger_lines(found))
    return text, {"found": found, "left": left}


def write_docs(project, progress, stop=lambda: False, only=None):
    """Decides which documents are needed (when that is not decided yet), gathers the datasheet facts, then writes the
    documents one at a time. Files changed by hand are kept. Returns {written, kept, skipped, sheets, unchecked, cut,
    untidy, safety, references}."""
    from . import datasheets as ds
    if ds.unread():
        ds.read_new(progress, stop)
    progress("Checking which reference passages are about this project")
    report = {}
    base = material(project, stop, report)
    sheets = ds.used(project)
    if not any(x["shelf"] for x in sheets) and ds.files():
        progress("Looking for parts on your datasheet shelf")
        ds.pick_for(project, base, stop)
        sheets = ds.used(project)
    for i, x in enumerate(sheets, 1):
        if ds.facts_of(x["hash"]) is None:
            progress(f"Reading the key facts of {x['path'].rsplit('/', 1)[-1]} ({i} of {len(sheets)})")
            ds.take_facts(x["hash"], ds.sheet_text(x, project), x["path"], stop)
    facts = ds.facts_text(project, sheets)
    if facts:
        base += ("Datasheet facts, checked against the datasheets. Use exactly these values and pins for these parts; do not use "
                 "other values for them. For any other part, mark its values '(to check)':\n" + facts + "\n\n")
    if plan(project)["stale"]:
        progress("Deciding which documents are needed")
        make_plan(project, stop, base)
    names = [n for n in doc_list(project) if not only or n in only]
    skipped = [x["name"] for x in plan(project)["docs"] if not x["needed"] and (not only or x["name"] in only)]
    written, kept, cut, untidy, safety, unchecked = [], [], [], [], {}, []
    for i, name in enumerate(names):
        if stop():
            raise Trouble("Stopped.")
        progress(f"Writing {name} ({i + 1} of {len(names)})")
        if _changed_by_hand(project, name):
            kept.append(name)
            continue
        if name == "CLAUDE.md":
            texts = [pj.locate(project, n).read_text(encoding="utf-8") for n in names if n != name and pj.locate(project, n).is_file()]
            unchecked = ds.unchecked(texts, sheets, project)
            _write_doc(project, name, _claude_md(project, sheets, unchecked))
            written.append(name)
            continue
        earlier = ""
        for prev in ("README.md", "TECHNICAL.md", "ELECTRONICS.md"):
            if prev != name and prev in written and (prev != "ELECTRONICS.md" or name in ("TESTING.md", "SAFETY.md", "BOM.csv")):
                earlier += f"\n--- {prev} (already written)\n" + pj.locate(project, prev).read_text(encoding="utf-8")[:2500]
        user = base + (("Files written so far:" + earlier + "\n\n") if earlier else "")
        if name == "BOM.csv":
            d = _json("docs", ENGINEER + " Make the bill of materials: every part, fastener, material and module needed for one "
                      "unit. Use the datasheet facts for the parts they cover, and 'to choose' where a part number is not known.",
                      user + "Write the BOM rows.", BOM_SCHEMA, 2500, stop)
            rows = d.get("rows") if isinstance(d.get("rows"), list) else []
            if not rows:
                raise Trouble("The model gave no BOM rows. Try again, or pick a bigger model for documentation in Settings.")
            _write_doc(project, name, _bom_csv(rows))
        else:
            msgs = [{"role": "system", "content": WRITER}, {"role": "user", "content": user + f"Now write {name}: {WHAT[name]}"}]
            text, still = long_text(msgs, 2500, stop)
            if thinks_aloud(text):  # once more, told plainly
                progress(f"Writing {name} again, without the model's thinking ({i + 1} of {len(names)})")
                msgs[0]["content"] += (" Your last try argued with itself in the text. Decide first, then write each fact once.")
                text, still = long_text(msgs, 2500, stop)
                if thinks_aloud(text):
                    untidy.append(name)
            if len(text) < 40:
                raise Trouble(f"The model wrote almost nothing for {name}. Try again, or pick a bigger model in Settings.")
            if still:
                cut.append(name)
                text += ("\n\n> **Cut off:** the model reached its length limit here, so the end of this file is missing. Write it "
                         "again with a bigger context size in Settings, or a bigger model.")
            if name in REVIEWED:
                progress(f"Checking {name} for dangerous instructions")
                text, r = make_safe(project, name, text, facts, stop)
                if r["found"]:
                    safety[name] = r
            _write_doc(project, name, text + "\n")
        written.append(name)
    checks = {"time": time.time(), "sheets": [x["path"] for x in sheets], "unchecked": unchecked, "cut": cut, "untidy": untidy,
              "safety": {k: {"found": len(v["found"]), "left": len(v["left"])} for k, v in safety.items()},
              "references": report.get("references", {"found": 0, "kept": 0})}
    pj.update_card(project, checks=checks)
    return {"written": written, "kept": kept, "skipped": skipped, **checks}


def rewrite(project, path, instruction, stop=lambda: False):
    """A new version of one text file, changed as asked. It is not saved: the person looks at it first."""
    f = pj.read(project, path)
    if not f["edit"]:
        raise Trouble("Only text files can be changed this way.")
    found = gather(project, instruction, room=3000)
    ref = "\n\n".join(f"({label})\n{text}" for label, text in found if label != path)
    text = chat("docs", [{"role": "system", "content": ENGINEER + " You change one file as asked and return the whole new file, "
                          "nothing else: no explanation and no code block around it. Keep everything that was not asked to change."},
                         {"role": "user", "content": f"{brief(project)}\n\nReference:\n{ref[:4000]}\n\nThe file {path}:\n{f['text'][:12000]}"
                          f"\n\nChange it: {instruction}"}], limit=4000, stop=stop)
    text = re.sub(r"^```[\w-]*\s*\n(.*)\n```\s*$", r"\1", text.strip(), flags=re.S)
    return {"text": text + "\n", "hash": f["hash"]}
