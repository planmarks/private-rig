"""Engineering from the chat page: your words, or short commands such as /build, become one Engineering action.

The chat page only passes the words into Engineering's own frame (web/embed.html); it cannot read the answer. Looking and
checking run at once. Anything that changes files, deletes, uploads to a board or runs a program is only proposed: it
runs when you click Run inside Engineering's frame, which the chat page cannot click for you.
"""
import json
import re
import secrets
import threading
import time

from app import config

from . import brain, firmware
from . import projects as pj

# name: (what it does, changes something, what it takes)
ACTIONS = {
    "help": ("Show what can be done here", False, ""),
    "projects": ("List the projects", False, ""),
    "open": ("Choose the project to work on", False, "project"),
    "status": ("Show the open project: documents, firmware, KiCad, 3D models and running work", False, ""),
    "ask": ("Answer a question about the open project", False, "text"),
    "erc": ("Check the schematic (ERC)", False, ""),
    "drc": ("Check the board (DRC)", False, ""),
    "stop": ("Stop the work running on the open project", False, ""),
    "new": ("Make a new project", True, "[device|part|enclosure|other] Name: description"),
    "describe": ("Change the open project's description", True, "text"),
    "delete": ("Move a project to Deleted (it can be brought back)", True, "project"),
    "restore": ("Bring back a deleted project", True, "project"),
    "read": ("Read the project's new source files", True, ""),
    "plan": ("Decide which documents the project needs", True, ""),
    "docs": ("Write the documentation", True, ""),
    "setup": ("Choose the firmware board: " + ", ".join(firmware.BOARDS), True, "board [arduino|espidf|stm32cube…]"),
    "firmware": ("Write the firmware code from a request", True, "text"),
    "build": ("Build the firmware", True, ""),
    "upload": ("Upload the firmware to the board", True, "port"),
    "monitor": ("Read the board's serial port for a while", True, "seconds"),
    "board": ("Update the PCB from the schematic, then check it", True, ""),
    "outputs": ("Make the files for ordering: Gerbers, drill files, BOM, schematic PDF", True, ""),
    "3d": ("Make a 3D model (OpenSCAD) from a request", True, "name: request"),
    "logo": ("Draw logo ideas", True, "text"),
    "picture": ("Make a picture", True, "text"),
    "datasheets": ("Read the new datasheets on the shelf", True, ""),
    "lcsc": ("Add a part from LCSC by its C number", True, "code"),
}
NEEDS_PROJECT = {"status", "ask", "erc", "drc", "stop", "describe", "read", "plan", "docs", "setup", "firmware", "build", "upload", "monitor",
                 "board", "outputs", "3d", "logo", "picture"}
LONGEST = 4000  # letters in one message
_waiting: dict = {}  # proposal id -> what runs when you click Run
_lock = threading.Lock()


class Bad(pj.Bad):
    pass


# ---------- the open project, kept by Engineering, not by the chat page

def current():
    try:
        name = json.loads((config.STATE / "chat-project.json").read_text(encoding="utf-8")).get("project", "")
        pj.project_dir(name)
        return name
    except (OSError, ValueError, AttributeError, pj.Bad):
        return ""


def set_current(name):
    config.atomic_write(config.STATE / "chat-project.json", json.dumps({"project": name}))


def find(name, names):
    """A project from its name as typed: exact, then any case, then the only one that starts with it or holds it."""
    n = re.sub(r"\s+", " ", str(name or "")).strip().strip("\"'“”")
    if not n:
        return ""
    for test in (lambda p: p == n, lambda p: p.lower() == n.lower(), lambda p: p.lower().startswith(n.lower()), lambda p: n.lower() in p.lower()):
        got = [p for p in names if test(p)]
        if len(got) == 1:
            return got[0]
        if len(got) > 1:
            raise Bad(f"More than one project fits “{n}”: {', '.join(got[:8])}. Use the whole name.")
    return ""


# ---------- typed commands

def parse(text):
    """/build, /open Lamp, /new device Lamp: a USB lamp … → (action, args), or None for plain words."""
    m = re.match(r"^/(\w+)\s*(.*)$", text.strip(), re.S)
    if not m:
        return None
    name, rest = m[1].lower(), m[2].strip()
    name = {"list": "projects", "show": "status", "check": "erc", "make": "outputs", "flash": "upload", "doc": "docs", "3D": "3d"}.get(name, name)
    if name not in ACTIONS:
        raise Bad(f"There is no /{m[1]}. Type /help for the list.")
    args = {}
    if name == "new":
        first, _, more = rest.partition(" ")
        kind = first.lower() if first.lower() in pj.KINDS else ""
        body = more if kind else rest
        title, _, desc = body.partition(":")
        args = {"kind": kind or "other", "name": title.strip(), "text": desc.strip()}
    elif name == "3d":
        title, _, req = rest.partition(":")
        args = {"name": title.strip(), "text": req.strip()} if req else {"name": "model", "text": rest}
    elif name in ("open", "delete", "restore"):
        args = {"project": rest}
    elif name == "upload":
        args = {"port": rest}
    elif name == "setup":
        board, _, fw = rest.partition(" ")
        args = {"name": board, "text": fw.strip()}
    elif name == "monitor":
        args = {"seconds": rest}
    elif name == "lcsc":
        args = {"code": rest}
    elif rest:
        args = {"text": rest}
    return name, args


# ---------- plain words: the model picks one action

SCHEMA = {"type": "object", "required": ["action", "reply"], "properties": {
    "action": {"type": "string", "enum": list(ACTIONS) + ["none"]},
    "project": {"type": "string"}, "name": {"type": "string"}, "kind": {"type": "string", "enum": list(pj.KINDS)},
    "text": {"type": "string"}, "port": {"type": "string"}, "seconds": {"type": "integer"}, "code": {"type": "string"},
    "reply": {"type": "string"}}}


def interpret(text, project, stop=lambda: False):
    names = [p["name"] for p in pj.projects()]
    menu = "\n".join(f"- {k}: {v[0]}" + (f" (needs: {v[2]})" if v[2] else "") for k, v in ACTIONS.items())
    system = ("You turn one message about engineering projects into ONE action from this list:\n" + menu +
              "\nRules: pick 'ask' for questions about the open project, and 'none' when nothing fits. Use the project names "
              "exactly as listed. 'project' is only for open, delete and restore, or when the message names another project. "
              "For 'new' give name, kind and the description in 'text'. For 'setup' put the board in 'name'. For '3d' give a short file name in 'name' and the "
              "request in 'text'. Do only what the message asks: never delete unless it clearly says so. If it asks for several "
              "things, pick the first and say in 'reply' what to ask next. 'reply' is one short sentence to the person.")
    user = (f"Projects: {', '.join(names) or '(none)'}\nOpen project: {project or '(none)'}\n\nMessage: {text}")
    d = brain._json("chat", system, user, SCHEMA, 400, stop)
    action = d.get("action") if d.get("action") in ACTIONS else "none"
    args = {k: d[k] for k in ("project", "name", "kind", "text", "port", "seconds", "code") if d.get(k) not in (None, "")}
    if action == "new":
        args.setdefault("kind", "other")
    if action == "ask":
        args["text"] = text  # the question as you wrote it
    return action, args, str(d.get("reply", ""))[:400]


# ---------- what an action means, before it runs

def prepare(action, args, project):
    """Checks the action and fills in the project. Returns (action, args, project, what it does in words)."""
    names = [p["name"] for p in pj.projects()]
    if action in ("open", "delete"):
        target = find(args.get("project"), names)
        if not target:
            raise Bad(f"There is no project called “{args.get('project', '')}”." if args.get("project") else "Which project? Add its name.")
        args = {**args, "project": target}
    elif action == "restore":
        gone = pj.deleted()
        target = find(args.get("project"), [d["name"] for d in gone])
        if not target:
            raise Bad("There is no deleted project by that name.")
        args = {**args, "id": next(d["id"] for d in gone if d["name"] == target), "project": target}
    elif args.get("project") and action in NEEDS_PROJECT:
        project = find(args["project"], names) or project
    if action in NEEDS_PROJECT and not project:
        raise Bad("Open a project first: /open and its name, or /projects to see them all.")
    if action == "new":
        if not args.get("name"):
            raise Bad("Give the new project a name: /new device Lamp: a USB-C desk lamp")
        if not pj.name_ok(args["name"]):
            raise Bad("Give the project a name without / \\ : * ? \" < > | and not starting with a dot.")
        if args.get("kind") not in pj.KINDS:
            args = {**args, "kind": "other"}
    if action in ("firmware", "picture", "describe") and not args.get("text"):
        raise Bad("Say what you want after the command, such as /firmware blink the LED every second.")
    if action == "3d" and not args.get("text"):
        raise Bad("Say what to model: /3d bracket: an L bracket 40 x 20 mm with two M3 holes")
    if action == "setup":
        want = (args.get("name") or "").strip().lower()
        hits = [k for k, v in firmware.BOARDS.items() if want and (want == k.lower() or want in v[0].lower() or want in k.lower())]
        if len(hits) != 1:
            raise Bad("Which board? " + ", ".join(f"{k} ({v[0]})" for k, v in firmware.BOARDS.items()))
        args = {**args, "name": hits[0], "text": (args.get("text") or "").strip().lower()}
    if action == "lcsc" and not re.fullmatch(r"[Cc]\d{1,10}", args.get("code", "").strip()):
        raise Bad("Give the LCSC number, such as /lcsc C25804.")
    if action == "monitor":
        try:
            args = {**args, "seconds": max(3, min(300, int(args.get("seconds") or 20)))}
        except (TypeError, ValueError):
            args = {**args, "seconds": 20}
    if action == "3d":
        args = {**args, "name": re.sub(r"[^A-Za-z0-9_-]+", "-", args.get("name") or "model").strip("-")[:60] or "model"}
    return action, args, project, describe(action, args, project)


def describe(action, args, project):
    on = f" of {project}" if project else ""
    t = args.get("text", "")
    return {
        "new": f"Make a new project “{args.get('name')}” ({pj.KINDS.get(args.get('kind'), 'Other')})" + (f": {t[:300]}" if t else ""),
        "delete": f"Move the project {args.get('project')} to Deleted. It can be brought back.",
        "restore": f"Bring back the deleted project {args.get('project')}",
        "describe": f"Change the description{on} to: {t[:300]}",
        "setup": f"Use the board {firmware.BOARDS.get(args.get('name'), ('',))[0]}{on}" + (f" with {args['text']}" if args.get("text") else ""),
        "upload": f"Upload the firmware{on} to the board" + (f" on {args['port']}" if args.get("port") else ""),
        "monitor": f"Read the serial port{on} for {args.get('seconds')} seconds",
        "3d": f"Make the 3D model {args.get('name')}{on}: {t[:300]}",
        "firmware": f"Write the firmware{on}: {t[:300]}",
        "logo": f"Draw logo ideas{on}" + (f": {t[:300]}" if t else ""),
        "picture": f"Make a picture{on}: {t[:300]}",
        "lcsc": f"Add the part {args.get('code', '').upper()} from LCSC to the shared library",
    }.get(action, ACTIONS[action][0] + on)


def propose(action, args, project, what):
    i = secrets.token_hex(12)
    with _lock:
        for k in [k for k, v in _waiting.items() if time.time() - v["time"] > 3600]:
            del _waiting[k]
        _waiting[i] = {"action": action, "args": args, "project": project, "what": what, "time": time.time()}
    return i


def take(i):
    """The proposal for Run, once."""
    with _lock:
        p = _waiting.pop(str(i), None)
    if not p:
        raise Bad("This is no longer waiting. Ask again.")
    return p


def help_text():
    lines = ["Type what you want in your own words, or a command:"]
    for k, (what, changes, takes) in ACTIONS.items():
        lines.append(f"- /{k}{' ' + takes if takes else ''}: {what}{' (asks first)' if changes else ''}")
    lines.append("Anything that changes files, deletes, uploads or runs a program shows a Run button first.")
    return "\n".join(lines)


# ---------- what came out, in a few lines

def summary(action, r):
    if not isinstance(r, dict):
        return "Done."
    if action in ("erc", "drc"):
        probs = r.get("problems") or []
        head = f"{'ERC' if action == 'erc' else 'DRC'}: {r.get('errors', 0)} errors, {len(probs) - r.get('errors', 0)} warnings"
        if action == "drc" and r.get("unrouted"):
            head += f", {r['unrouted']} connections not routed"
        return "\n".join([head] + [f"- {p.get('severity', '')}: {p.get('text', '')}" for p in probs[:8]])
    if action == "build":
        if r.get("ok"):
            return "The firmware builds." + (" Size: " + ", ".join(f"{k} {v}" for k, v in (r.get("sizes") or {}).items()) if r.get("sizes") else "")
        return "\n".join(["The build failed."] + [f"- {e}" if isinstance(e, str) else f"- {e.get('text', e)}" for e in (r.get("errors") or [])[:8]]
                         + ([r["trouble"]] if r.get("trouble") else []))
    if action == "upload":
        return f"Uploaded to {r.get('port')}." if r.get("ok") else "The upload did not finish."
    if action == "monitor":
        text = str(r.get("text", "")).strip()
        return f"Serial port {r.get('port', '')}:\n```\n{text[-2000:] or '(nothing came)'}\n```"
    if action == "outputs":
        return "\n".join(["Made:"] + [f"- {m}" for m in r.get("made", [])] + [f"- not made: {f}" for f in r.get("failed", [])])
    if action == "board":
        d = r.get("drc") or {}
        return f"The board is updated. DRC: {d.get('errors', 0)} errors."
    if action in ("docs", "plan", "read", "firmware", "3d", "logo", "picture", "datasheets", "lcsc"):
        bits = [f"{k}: {v}" for k, v in r.items() if isinstance(v, (str, int, float)) and k in (
            "read", "pictures_waiting", "name", "seconds", "made", "lib_id", "tries")]
        if isinstance(r.get("made"), list):
            bits.append("made: " + ", ".join(map(str, r["made"])))
        if isinstance(r.get("written"), list):
            bits.append("written: " + ", ".join(map(str, r["written"])))
        return "Done." + (" " + "; ".join(bits) if bits else "") + " Open Engineering to see it."
    return "Done."


def status_text(project, view, jobs_now):
    c = view["card"]
    lines = [f"**{project}** · {pj.KINDS.get(c.get('kind'), 'Other')}", (c.get("description") or "").strip()[:600]]
    if view["docs"]:
        lines.append("Documents: " + ", ".join(view["docs"]))
    if view["unread"]:
        lines.append(f"Sources not read yet: {len(view['unread'])}")
    for j in jobs_now:
        lines.append(f"Running: {j['what']} · {j['step']}")
    return "\n".join(x for x in lines if x)


# ---------- a log of each exchange, so a saved chat shows it again

def _log_path():
    return config.STATE / "chat-log.json"


def log_get(key):
    try:
        d = json.loads(_log_path().read_text(encoding="utf-8"))
        return d.get(key) if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def log_put(key, entry):
    with _lock:
        try:
            d = json.loads(_log_path().read_text(encoding="utf-8"))
            d = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        d.pop(key, None)
        d[key] = entry
        for k in list(d)[:-300]:
            del d[k]
        config.atomic_write(_log_path(), json.dumps(d, ensure_ascii=False), 0o660)
