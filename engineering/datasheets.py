"""The datasheet shelf: the PDFs the owner uses again and again, in one Datasheets folder for every project.

The owner copies PDFs into the folder (subfolders are fine) or adds them on the Datasheets page. Each one is read once.
The key facts the model takes from a datasheet are kept with the words they came from; a fact whose words are not in the
datasheet, or whose numbers are not in those words, is dropped. The facts are kept by the file's content, so a datasheet
that is renamed or moved keeps them, and every project that uses the part gets the same numbers.
"""
import json
import os
import re
import threading
import time
import unicodedata

from app import config

from . import projects as pj

FOLDER = "Datasheets"
_lock = threading.RLock()
# part numbers: letters then digits (TP4056, STM32F103C8T6, AO3401) or a diode-style 1N5819
PART = re.compile(r"\b(?:[A-Z]{1,6}\d{2,}[A-Z0-9]*(?:-[A-Z0-9.]+)*|\d[A-Z]\d{3,}[A-Z0-9]*)\b")
# a stricter one for the names in written documents: at least three digits
CHIP = re.compile(r"\b(?:[A-Z]{2,6}\d{3,}[A-Z0-9]*(?:-[A-Z0-9.]+)*|\d[A-Z]\d{3,}[A-Z0-9]*)\b")
NOISE = re.compile(r"^(?:DS\d|AN\d|ISO\d|IEC\d|EN\d|UL\d|JESD|IPC|RFC|ID\d|REV|VER|PAGE|FIG|TABLE|SOT|SOP|SOIC|ESOP|QFN|DFN|"
                   r"LQFP|TQFP|TSSOP|MSOP|BGA|WLCSP|TO\d|DO\d|SMA|SMB|AWG|USB\d|PCB|FR\d|GB\d|RFC|CE\d)")


def folder():
    return pj.root() / FOLDER


def _state():
    return config.STATE / "datasheets"


def _sha(s):
    return pj.sha(str(s).encode())[:32]


# ---------- the shelf

def _index():
    try:
        d = json.loads((_state() / "index.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_index(d):
    _state().mkdir(parents=True, exist_ok=True)
    config.atomic_write(_state() / "index.json", json.dumps(d, ensure_ascii=False), 0o660)


def files():
    """Every PDF on the shelf: {rel: (size, mtime)}. Links and hidden files are left out."""
    out, top = {}, folder()
    if not top.is_dir() or top.is_symlink():
        return out
    for dirpath, dirs, names in os.walk(top):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        for n in names:
            p = os.path.join(dirpath, n)
            if n.startswith(".") or not n.lower().endswith(".pdf") or os.path.islink(p):
                continue
            st = os.stat(p)
            out[os.path.relpath(p, top).replace(os.sep, "/")] = (st.st_size, st.st_mtime)
            if len(out) >= 5000:
                return out
    return out


def unread():
    have, idx = files(), _index()
    return [r for r, (s, m) in have.items() if (idx.get(r) or {}).get("seen") != [s, m]]


def names_in(text, title=""):
    """The part numbers a datasheet is about: those in its title, and those it repeats."""
    count = {}
    for w in PART.findall(str(text)[:200_000].upper()):
        if not NOISE.match(w) and len(w) >= 4:
            count[w] = count.get(w, 0) + 1
    first = [w for w in PART.findall(str(title).upper()) if not NOISE.match(w) and len(w) >= 4]
    often = [w for w, n in sorted(count.items(), key=lambda x: -x[1]) if n >= 3]
    out = []
    for w in first + often:
        if w not in out:
            out.append(w)
    return out[:12]


def _about(text):
    """The first words of a datasheet: usually the part and what it does."""
    t = re.sub(r"\s+", " ", re.sub(r"\[[^\]\n]{0,40}\]\n", " ", str(text))).strip()
    return t[:220]


def read_new(progress=lambda *_: None, stop=lambda: False):
    """Reads every datasheet that is new or changed (in a separate process each). Returns how many were read."""
    from app import docs
    todo, n = unread(), 0
    for i, rel in enumerate(todo, 1):
        if stop():
            break
        progress(f"Reading datasheet {rel} ({i} of {len(todo)})")
        p = folder() / rel
        try:
            st = p.stat()
            raw = p.read_bytes()
        except OSError:
            continue
        parts, state = docs.read_parts(p, "pdf")
        text = "\n\n".join((f"[{place}]\n" if place else "") + t for place, t in parts)
        h = pj.sha(raw)[:32]
        _state().joinpath("texts").mkdir(parents=True, exist_ok=True)
        config.atomic_write(_state() / "texts" / f"{h}.txt", text, 0o660)
        stem = re.sub(r"[_]+", " ", rel.rsplit("/", 1)[-1][:-4])
        with _lock:
            idx = _index()
            idx[rel] = {"seen": [st.st_size, st.st_mtime], "hash": h, "state": state, "pages": len(parts),
                        "names": names_in(text, stem + " " + text[:300]), "about": _about(text) or stem}
            _save_index(idx)
        n += 1
    with _lock:  # the ones taken away
        have, idx = files(), _index()
        gone = [r for r in idx if r not in have]
        if gone:
            for r in gone:
                idx.pop(r)
            _save_index(idx)
    return n


def text_of(h):
    try:
        return (_state() / "texts" / f"{h}.txt").read_text(encoding="utf-8")
    except OSError:
        return ""


def shelf():
    """What is on the shelf: [{path, size, names, about, pages, state, facts}]. Unread files are listed too."""
    have, idx = files(), _index()
    out = []
    for rel, (s, m) in sorted(have.items(), key=lambda x: x[0].lower()):
        x = idx.get(rel) or {}
        read = x.get("seen") == [s, m]
        f = facts_of(x.get("hash")) if read else None
        out.append({"path": rel, "size": s, "read": read, "state": x.get("state", "") if read else "",
                    "names": x.get("names", []) if read else [], "about": x.get("about", "") if read else "",
                    "pages": x.get("pages", 0), "facts": len(f["facts"]) if f else None, "part": (f or {}).get("part", "")})
    return out


def search(q, n=40):
    ws = [w for w in re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", str(q).lower()) if len(w) > 1]
    if not ws:
        return shelf()[:n]
    out = []
    for x in shelf():
        hay = (x["path"] + " " + " ".join(x["names"]) + " " + x["about"]).lower()
        s = sum(1 for w in ws if w in hay)
        if s:
            out.append((s, x))
    return [x for _, x in sorted(out, key=lambda y: -y[0])][:n]


def upload_target(name):
    if not pj.name_ok(name) or not name.lower().endswith(".pdf"):
        raise pj.Bad("Add PDF datasheets here.")
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    stem, to, n = name[:-4], d / name, 2
    while to.exists():
        to, n = d / f"{stem} ({n}).pdf", n + 1
    return to


def locate(rel):
    """A shelf file by its path inside the Datasheets folder; never outside it, and never through a link."""
    rel = str(rel or "")
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(not pj.name_ok(x) for x in parts) or not rel.lower().endswith(".pdf"):
        raise pj.Bad("That datasheet is not on the shelf.")
    p, at = folder(), folder()
    for x in parts:
        at = at / x
        if at.is_symlink():
            raise pj.Bad("That datasheet is not on the shelf.")
    p = folder().joinpath(*parts)
    if not p.is_file():
        raise pj.Bad("That datasheet is not on the shelf.")
    return p


def remove(rel):
    """Moves a datasheet to the engineering trash (it can be taken back from there by hand)."""
    p = locate(rel)
    pj.trash().mkdir(parents=True, exist_ok=True)
    os.replace(p, pj.trash() / f"{FOLDER}~{int(time.time())}~{p.name}")
    with _lock:
        idx = _index()
        idx.pop(rel, None)
        _save_index(idx)


# ---------- the key facts, each with the words it came from

FACT_SCHEMA = {"type": "object", "properties": {"datasheet": {"type": "object", "properties": {
    "part": {"type": "string"}, "what": {"type": "string"},
    "facts": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "value": {"type": "string"}, "quote": {"type": "string"}}, "required": ["name", "value", "quote"]}},
    "pins": {"type": "array", "items": {"type": "object", "properties": {
        "pin": {"type": "string"}, "name": {"type": "string"}, "does": {"type": "string"}}, "required": ["pin", "name"]}}},
    "required": ["part", "facts"]}}, "required": ["datasheet"]}
KEY = re.compile(r"(?i)absolute maximum|electrical characteristic|recommended operating|pin (?:configuration|description|function|"
                 r"assignment)|typical application|application circuit|program|setting|set the|formula|charge current|output "
                 r"current|input voltage|supply voltage|operating temperature|thermal|package|ordering|block diagram|features")


def _norm(t):
    t = unicodedata.normalize("NFKC", str(t)).lower().replace("μ", "u").replace("µ", "u").replace("Ω", "ohm").replace("ω", "ohm")
    t = re.sub(r"[‐-―−~]", "-", t)
    return re.sub(r"\s+", " ", t)


def _tokens(t):
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", _norm(t))


def found(quote, text):
    """True if the quote's words are in the text, in order and close together (tables come out of PDFs in pieces)."""
    q = _tokens(quote)
    if len(q) < 3 or len("".join(q)) < 8:
        return False
    nt = _norm(text)
    if _norm(quote).strip() in nt:
        return True
    toks = [(m.group(0), m.start()) for m in re.finditer(r"[a-z0-9]+(?:\.[0-9]+)?", nt)]
    room = max(200, len(" ".join(q)) * 4)
    for i, (w, at) in enumerate(toks):
        if w != q[0]:
            continue
        j, k = 1, i + 1
        while j < len(q) and k < len(toks) and toks[k][1] - at <= room:
            if toks[k][0] == q[j]:
                j += 1
            k += 1
        if j == len(q):
            return True
    return False


def numbers(t):
    return set(re.findall(r"\d+(?:\.\d+)?", _norm(t).replace(",", ".")))


def checked(d, text):
    """Keeps the facts whose quote is in the datasheet and whose numbers are in the quote; pins whose name is in it."""
    facts, dropped = [], 0
    for x in (d.get("facts") or [])[:60]:
        if not isinstance(x, dict):
            continue
        name, value, quote = (re.sub(r"\s+", " ", str(x.get(k, ""))).strip()[:300] for k in ("name", "value", "quote"))
        if name and value and found(quote, text) and numbers(value) <= numbers(quote):
            facts.append({"name": name, "value": value, "quote": quote})
        else:
            dropped += 1
    pins, nt = [], _norm(text)
    for x in (d.get("pins") or [])[:200]:
        if isinstance(x, dict) and str(x.get("name", "")).strip() and \
                re.search(r"(?<![a-z0-9])" + re.escape(_norm(x["name"]).strip()) + r"(?![a-z0-9])", nt):
            pins.append({"pin": str(x.get("pin", ""))[:12], "name": str(x["name"])[:40], "does": str(x.get("does", ""))[:200]})
    return {"part": str(d.get("part", ""))[:80], "what": str(d.get("what", ""))[:200], "facts": facts, "pins": pins, "dropped": dropped}


def _excerpt(text, room=11000):
    """The start of the datasheet and the pieces with its limits, pins, formulas and typical circuit."""
    from .brain import pieces
    ps = pieces(text, 1200)
    if not ps:
        return ""
    keep = {i for i in (0, 1) if i < len(ps)}
    for i, p in enumerate(ps):
        if KEY.search(p):
            keep.add(i)
    out, used = [], 0
    for i in sorted(keep):
        if used + len(ps[i]) > room:
            continue
        out.append(ps[i])
        used += len(ps[i])
    return "\n\n".join(out)


def facts_of(h):
    if not h:
        return None
    try:
        d = json.loads((_state() / "facts" / f"{h}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def take_facts(h, text, label, stop=lambda: False):
    """The key facts of one datasheet, read by the model once and checked against the datasheet's own words."""
    from . import brain
    got = facts_of(h)
    if got is not None:
        return got
    if len(text.strip()) < 200:
        d = {"part": "", "what": "", "facts": [], "pins": [], "dropped": 0, "unreadable": True}
    else:
        raw = brain._json("docs", "You read an electronic part's datasheet and copy out the facts a designer needs. Copy, do not "
                          "work things out: every value must be written in the datasheet, and 'quote' must be the datasheet's own "
                          "words (a short piece of one sentence or table row) that hold the value. Leave out anything the datasheet "
                          "does not say. Facts to look for: what the part does, supply or input voltage range, absolute maximum "
                          "ratings, output voltage and current, how adjustable values are set (the formula or the table of resistor "
                          "values), the package, the temperature range, the external parts of the typical circuit with their values, "
                          "and limits on what it can drive. Also every pin: number, name, and what it does.",
                          f"Datasheet: {label}\n\n{_excerpt(text)}", FACT_SCHEMA, 2500, stop)
        d = checked(raw.get("datasheet") if isinstance(raw.get("datasheet"), dict) else {}, text)
    d["time"] = time.time()
    _state().joinpath("facts").mkdir(parents=True, exist_ok=True)
    config.atomic_write(_state() / "facts" / f"{h}.json", json.dumps(d, ensure_ascii=False), 0o660)
    return d


def forget_facts(h):
    (_state() / "facts" / f"{h}.json").unlink(missing_ok=True)


# ---------- the datasheets a project uses

def _project_sheets(project):
    """PDFs in the project's own sources/datasheets: [(label, hash, text)]."""
    out = []
    for x in pj.tree(project):
        if x["folder"] or not x["path"].startswith("sources/datasheets/") or pj.kind(x["path"]) != "pdf":
            continue
        t = pj.source_text(project, x["path"])
        if t:
            out.append((x["path"], _sha(t), t))
    return out


def project_parts(project, extra=""):
    """The part numbers a project's own words name."""
    from . import brain
    text = pj.card(project).get("description", "") + "\n" + extra
    for label, t in brain.project_texts(project):
        if not label.startswith("sources/datasheets/") and label != "CLAUDE.md":  # CLAUDE.md lists the datasheets itself
            text += "\n" + t[:20_000]
    return [w for w in dict.fromkeys(PART.findall(text.upper())) if not NOISE.match(w) and len(w) >= 4]


def same_part(a, b):
    """TP4056 and TP4056-42-ESOP8 are the same part; STM32F103 and STM32F103C8T6 too."""
    a, b = a.upper(), b.upper()
    return a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)))


def choice(project):
    c = pj.card(project).get("sheets")
    c = c if isinstance(c, dict) else {}
    return {k: [str(x) for x in c.get(k, []) if isinstance(x, str)][:200] for k in ("use", "not", "picked")}


def choose(project, path, use):
    """The owner's choice for one shelf datasheet: True uses it, False never, None hands it back to the automatic match."""
    if path not in files():
        raise pj.Bad("That datasheet is not on the shelf.")
    c = choice(project)
    for k in ("use", "not", "picked"):
        c[k] = [x for x in c[k] if x != path]
    if use is True:
        c["use"].append(path)
    elif use is False:
        c["not"].append(path)
    pj.update_card(project, sheets=c)


def used(project, extra=""):
    """The datasheets a project uses: [{path, hash, why, shelf}]. The project's own, the ones the owner chose, the ones the
    model picked, and the shelf ones whose part the project names."""
    c, idx, have = choice(project), _index(), files()
    names = project_parts(project, extra)
    out = []
    for label, h, _ in _project_sheets(project):
        out.append({"path": label, "hash": h, "why": "In the project's sources", "shelf": False})
    for rel, x in sorted(idx.items()):
        if rel not in have or rel in c["not"] or x.get("seen") != list(have[rel]):
            continue
        hit = next((n for n in names for m in x.get("names", []) if same_part(n, m)), "")
        why = "You chose it" if rel in c["use"] else "The AI picked it for this project" if rel in c["picked"] else \
            f"The project names {hit}" if hit else ""
        if why:
            out.append({"path": FOLDER + "/" + rel, "rel": rel, "hash": x.get("hash"), "why": why, "shelf": True,
                        "names": x.get("names", [])})
    return out[:12]


def sheet_text(x, project):
    if x["shelf"]:
        return text_of(x["hash"])
    return pj.source_text(project, x["path"]) or ""


def pick_for(project, base, stop=lambda: False):
    """Lets the model pick shelf datasheets for parts the project would use, when its words name none."""
    from . import brain
    idx, have = _index(), files()
    c = choice(project)
    menu = [(rel, x) for rel, x in sorted(idx.items()) if rel in have and rel not in c["not"] and x.get("names")]
    if not menu:
        return []
    if len(menu) > 120:  # a big shelf: the ones that share words with the project first
        ws = brain.words(base[:3000])
        menu = sorted(menu, key=lambda y: -brain._score(ws, " ".join(y[1]["names"]) + " " + y[1].get("about", "")))[:120]
    lines = "\n".join(f"{i}. {', '.join(x['names'][:4])}: {x.get('about', '')[:150]}" for i, (_, x) in enumerate(menu, 1))
    d = brain._json("docs", brain.ENGINEER + " The owner keeps datasheets for the parts they like to use. Pick the ones whose part "
                    "this project would use, so the design is built on parts the owner already knows. Pick only parts that fit "
                    "the project; none is fine.",
                    base[:6000] + f"\n\nThe owner's datasheets:\n{lines}\n\nGive the numbers of the ones to use.",
                    {"type": "object", "properties": {"use": {"type": "array", "items": {"type": "integer"}}}, "required": ["use"]},
                    300, stop)
    picked = [menu[i - 1][0] for i in d.get("use") or [] if isinstance(i, int) and 0 < i <= len(menu)][:6]
    if picked:
        c["picked"] = list(dict.fromkeys(c["picked"] + picked))
        pj.update_card(project, sheets=c)
    return picked


def facts_text(project, sheets, room=6000):
    """The checked facts of the datasheets a project uses, as the model reads them."""
    out = []
    for x in sheets:
        f = facts_of(x["hash"])
        if not f or not (f["facts"] or f["pins"]):
            continue
        t = f"{f['part'] or ', '.join(x.get('names', [])[:2]) or x['path']}" + (f": {f['what']}" if f["what"] else "") + \
            f" (datasheet {x['path']})\n" + "".join(f"- {y['name']}: {y['value']}\n" for y in f["facts"])
        if f["pins"]:
            t += "- Pins: " + "; ".join(f"{p['pin']} {p['name']}" + (f" ({p['does'][:60]})" if p["does"] else "") for p in f["pins"]) + "\n"
        out.append(t)
    return "\n".join(out)[:room]


def unchecked(texts, sheets, project):
    """Part numbers in the written documents that no datasheet the project uses covers."""
    known = []
    for x in sheets:
        known += x.get("names", []) or []
        f = facts_of(x["hash"])
        if f and f.get("part"):
            known += PART.findall(f["part"].upper())
    out = []
    for t in texts:
        for w in CHIP.findall(str(t)):
            if NOISE.match(w) or w in out or any(same_part(w, k) for k in known):
                continue
            out.append(w)
    return out[:20]
