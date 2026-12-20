"""The AI's work on a KiCad schematic. It proposes; code checks every part and pin against KiCad's libraries; the person
looks at the proposal and applies it. Nothing is drawn freehand: parts come from KiCad's libraries, connections are
named nets."""
import json
import os
import re
import time
from pathlib import Path

import httpx

from app import config

from . import brain
from . import circuit
from . import kicad as kc
from . import projects as pj
from .brain import ENGINEER, Trouble

NEED_SCHEMA = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
    "name": {"type": "string"}, "what": {"type": "string"}, "search": {"type": "string"}, "value": {"type": "string"}},
    "required": ["name", "what", "search"]}}}, "required": ["parts"]}
STEP = {"type": "object", "properties": {
    "do": {"type": "string", "enum": ["add", "connect", "disconnect", "remove", "set"]},
    "ref": {"type": "string"}, "lib_id": {"type": "string"}, "value": {"type": "string"}, "footprint": {"type": "string"},
    "net": {"type": "string"}, "pins": {"type": "array", "items": {"type": "string"}}, "pin": {"type": "string"},
    "field": {"type": "string"}, "to": {"type": "string"}}, "required": ["do"]}
STEPS_SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "items": STEP}, "notes": {"type": "string"}},
                "required": ["steps"]}
CIRCUIT = (ENGINEER + " You design schematics in KiCad. Every part comes from KiCad's libraries; connections are named nets "
           "(GND, VBUS, VBAT, +3V3, SDA and so on). Include what real circuits need: decoupling capacitors, pull-ups, "
           "current-setting resistors, protection, connectors. Every power pin must be on a net.")


def _docs(project, room=6000):
    """What the documentation says about the electronics: the model's starting point."""
    out = brain.brief(project) + "\n"
    for name in ("ELECTRONICS.md", "TECHNICAL.md", "BOM.csv"):
        try:
            out += f"\n--- {name}\n" + pj.locate(project, name).read_text(encoding="utf-8")[:2500]
        except OSError:
            pass
    return out[:room]


def proposal_file(project):
    return pj.project_dir(project) / pj.META / "kicad-proposal.json"


def proposal(project):
    try:
        return json.loads(proposal_file(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def drop_proposal(project):
    proposal_file(project).unlink(missing_ok=True)


def readable(steps):
    out = []
    for s in steps:
        d = s.get("do")
        if d == "add":
            out.append(f"Add {s.get('ref', '')}: {s.get('value') or s.get('lib_id')} ({s.get('lib_id')}"
                       + (f", {s['footprint']}" if s.get("footprint") else "") + ")")
        elif d == "connect":
            out.append(f"Net {s.get('net')}: " + ", ".join(s.get("pins") or []))
        elif d == "disconnect":
            out.append(f"Take {s.get('ref')} pin {s.get('pin')} off its net")
        elif d == "remove":
            out.append(f"Remove {s.get('ref')}")
        elif d == "set":
            out.append(f"{s.get('ref')}: {s.get('field')} = {s.get('to')}")
    return out


def draft(project, request, progress, stop=lambda: False):
    """The model's proposal for a change ('' means: draw the schematic from the documentation). Not applied."""
    kc.need()
    if not kc.library_ready():
        progress("Indexing KiCad's libraries (once)")
        kc.build_library(progress, stop)
    have = kc.files(project) and kc.files(project)["sch"].exists()
    now = kc.summary(project, full=True) if have else ""
    task = request.strip() or "Draw the whole schematic for this project from its documentation."
    if not request.strip() and now and any(not p["ref"].startswith("#") for p in kc.netlist(project)["parts"]):
        task = ("Complete the schematic from the documentation: add what is missing and connect every pin that should be "
                "connected. Keep the parts that are there.")
    base = _docs(project) + ("\n\nThe schematic now:\n" + now[:6000] if now else "\n\nThe schematic is empty.")

    progress("Choosing the parts")
    need = brain._json("code", CIRCUIT, base + f"\n\nTask: {task}\n\nList the NEW parts this needs (none that are already in "
                       "the schematic). For each: a short name like U1, R1, C1, J1; what it does; words to search KiCad's "
                       "library with (a part number such as TP4056 or MCP73831, or a kind such as 'resistor', 'capacitor', "
                       "'LED', 'USB-C receptacle'); and its value.", NEED_SCHEMA, 1500, stop)
    wanted = [x for x in need.get("parts") or [] if isinstance(x, dict) and str(x.get("search", "")).strip()][:40]
    found, menu = {}, ""
    for i, x in enumerate(wanted, 1):
        if stop():
            raise Trouble("Stopped.")
        progress(f"Looking up parts in KiCad's library ({i} of {len(wanted)})")
        cands = kc.search_symbols(str(x["search"]), 4) or kc.search_symbols(str(x.get("what", "")), 3)
        menu += f"\n{x.get('name', '?')}: {x.get('what', '')} (value {x.get('value', '')})\n"
        if not cands:
            menu += "  (nothing in KiCad's library: leave it out and say so in notes)\n"
        for c in cands:
            found[c["lib_id"]] = c
            pins = ", ".join(f"{n} {nm}".strip() for n, nm, _ in c["pins"][:70]) + (" …" if len(c["pins"]) > 70 else "")
            fps = kc.footprint_options(c)
            menu += (f"  - {c['lib_id']}: {c['description'][:110]}. Pins: {pins}."
                     + (f" Footprints: {', '.join(fps)}." if fps else " Footprint: choose with the person later.") + "\n")
    if not wanted and not now:
        raise Trouble("The model named no parts. Write the documentation first, or describe the circuit in the request.")

    progress("Connecting the parts")
    d = brain._json("code", CIRCUIT + " Answer with steps. 'add' places a part: ref, lib_id (exactly one from the list), "
                    "value, footprint (one listed for that part, or empty). 'connect' puts pins on a net: net name and pins "
                    "as REF:PIN, where PIN is the pin number or name. 'set' changes a part's value, footprint, datasheet "
                    "or part number. 'disconnect' takes a pin off its net (ref, pin). 'remove' takes a part out (ref). Use "
                    "the refs you add in later steps. Write in notes what the person must still check or decide.",
                    base + f"\n\nTask: {task}\n\nParts found in KiCad's library:{menu or ' (none needed)'}\n\nWrite the steps.",
                    STEPS_SCHEMA, 4000, stop)
    steps, problems = [], []
    for s in d.get("steps") or []:
        if not isinstance(s, dict) or s.get("do") not in ("add", "connect", "disconnect", "remove", "set"):
            continue
        if s["do"] == "add":
            lib_id = str(s.get("lib_id", ""))
            info = found.get(lib_id) or kc.symbol_info(lib_id)
            if not info:
                problems.append(f"{s.get('ref', '?')}: the model chose {lib_id}, which KiCad's library does not have. Left out.")
                continue
            fp = str(s.get("footprint", ""))
            if fp and not kc.footprint_exists(fp):
                problems.append(f"{s.get('ref', '?')}: footprint {fp} does not exist; left empty.")
                s["footprint"] = ""
        if s["do"] == "connect":
            s["pins"] = [str(p) for p in s.get("pins") or [] if re.fullmatch(r"[A-Za-z#_]+\d+:\S+", str(p))][:60]
            if not s["pins"] or not str(s.get("net", "")).strip():
                continue
        steps.append({k: v for k, v in s.items() if k in STEP["properties"]})
    if not steps:
        raise Trouble("The model gave no usable steps. Try again, or pick a bigger model for code in Settings.")
    progress("Checking the circuit")
    out = {"request": request.strip(), "steps": steps, "readable": readable(steps), "notes": str(d.get("notes", ""))[:2000],
           "problems": problems, "checks": circuit.check_proposal(project, steps), "time": time.time()}
    config.atomic_write(proposal_file(project), json.dumps(out, ensure_ascii=False), 0o660)
    return out


def apply_proposal(project, progress, force=False):
    """Applies the proposal. If the circuit checks find errors (checked again now: the schematic may have changed),
    it is applied only when the person chose to anyway."""
    p = proposal(project)
    if not p:
        raise pj.Bad("There is no proposal to apply. Ask the AI first.")
    progress("Checking the circuit")
    p["checks"] = circuit.check_proposal(project, p["steps"])
    errors = [x for x in p["checks"] if x["level"] == "error"]
    if errors and not force:
        config.atomic_write(proposal_file(project), json.dumps(p, ensure_ascii=False), 0o660)
        raise pj.Bad(f"Not applied: the circuit checks found {len(errors)} error{'s' if len(errors) > 1 else ''}. "
                     "Ask the AI to fix them, or apply anyway and fix them in KiCad.")
    with kc.busy(project):
        if not kc.files(project):
            progress("Starting the KiCad project")
            kc.start(project)
        progress("Changing the schematic")
        got = kc.apply(project, p["steps"])
        drop_proposal(project)
        kc.mark_seen(project)
        progress("Checking the schematic")
        got["erc"] = kc.erc(project)
    return got


# ---------- datasheets, through the online check helper (Engineering itself has no internet)

CHECK = os.environ.get("LOCALAI_CHECK", "http://127.0.0.1:8082")


def _check_key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "check-key").is_file():
        return (Path(d) / "check-key").read_text().strip()
    return os.environ.get("LOCALAI_CHECK_KEY", "")


def datasheet(project, url, name):
    """Downloads a datasheet PDF onto the shared datasheet shelf, marks it as used by the project, and reads it."""
    from . import datasheets as ds
    if not re.fullmatch(r"https?://[^\s<>\"']{4,1990}", url or ""):
        raise pj.Bad("That is not a web address.")
    try:
        r = httpx.post(CHECK + "/datasheet", json={"url": url}, headers={"x-check-key": _check_key()}, timeout=120, trust_env=False)
    except httpx.HTTPError:
        raise Trouble("The online check helper is not running. Run the installer again, or restart the computer.")
    if r.status_code == 403:
        raise Trouble("The online check helper did not accept Engineering. Run the installer again.")
    if r.status_code != 200:
        try:
            raise pj.Bad(str(r.json().get("detail", "The download failed."))[:300])
        except ValueError:
            raise pj.Bad("The download failed.")
    if not r.content.startswith(b"%PDF"):
        raise pj.Bad("That address did not give a PDF. Open it in your browser and add the PDF with Add files.")
    safe = re.sub(r"[^\w.+-]+", "_", name or "datasheet").strip("_.")[:80] or "datasheet"
    to = ds.upload_target(safe + ".pdf")
    d = to.parent
    tmp = d / f".dl-{os.getpid()}-{time.time_ns()}"
    try:
        tmp.write_bytes(r.content)
        if os.name != "nt":
            os.chmod(tmp, 0o660)
        os.replace(tmp, to)
    finally:
        tmp.unlink(missing_ok=True)
    rel = to.relative_to(ds.folder()).as_posix()
    ds.read_new()
    ds.choose(project, rel, True)
    return {"path": ds.FOLDER + "/" + rel, "size": len(r.content)}
