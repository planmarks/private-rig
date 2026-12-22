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
    for test in (lambda p: p == n, lambda p: p.lower() == n.lower(), lambda p: plain(p) == plain(n) != "", lambda p: p.lower().startswith(n.lower()), lambda p: n.lower() in p.lower()):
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


# ---------- plain words: the model turns them into steps

STEP = {"type": "object", "required": ["action"], "properties": {
    "action": {"type": "string", "enum": [*ACTIONS, "none"]},
    "project": {"type": "string"}, "name": {"type": "string"}, "kind": {"type": "string", "enum": list(pj.KINDS)},
    "text": {"type": "string"}, "port": {"type": "string"}, "seconds": {"type": "integer"}, "code": {"type": "string"}}}
MOST = 5  # steps from one message
SCHEMA = {"type": "object", "required": ["steps", "reply"], "properties": {
    "steps": {"type": "array", "minItems": 1, "maxItems": MOST, "items": STEP}, "reply": {"type": "string"}}}
GUIDE = """You turn what a person says about their engineering projects into steps, in the order to do them. People talk
naturally and may speak instead of type: find out what they want, whatever words they use. Most messages are one step.
Actions:
{menu}

Rules:
- Use only the actions above, and only what the message asks for. Never add steps, and never delete unless it clearly says so.
- "project": only when the message names a project, written exactly as in the list. Leave it out for the open project.
- new: "name", "kind" (part = mechanical part, enclosure, device = has electronics, other) and "text" = the description.
  If no name is given, make a short one from the description.
- setup: "name" = the board; "text" = the framework, only if the message names one.
- firmware, 3d, picture, logo, describe: "text" = everything the person asked for, with all numbers and details.
  For 3d also a short "name" for the file.
- ask: any question about the project or about engineering. "text" = the question.
- none: nothing fits. Say why in "reply".
- Words such as "it", "that" or "now" mean the earlier messages. If the last message was not done because something was
  missing and this one gives it, return the whole step again with the missing part filled in.
- "reply": one short, friendly sentence about what you will do. Do not say it is done.

Examples:
"Could you start something new for me, a lamp for my desk with an ESP32, and get the code going so it fades in slowly"
{{"steps":[{{"action":"new","name":"Desk Lamp","kind":"device","text":"A desk lamp with an ESP32 that fades in slowly"}},{{"action":"setup","name":"esp32dev"}},{{"action":"firmware","text":"Fade the lamp in slowly when it turns on"}}],"reply":"I will make the project, choose the board and write the code."}}
"does everything still compile?"
{{"steps":[{{"action":"build"}}],"reply":"I will build the firmware to see."}}
"I need a holder for the battery, 20 by 70 mm"
{{"steps":[{{"action":"3d","name":"battery-holder","text":"A battery holder for a battery of 20 x 70 mm"}}],"reply":"I will model the holder."}}"""


def interpret(text, project, stop=lambda: False):
    """The model's steps for plain words: ([(action, args), ...], reply)."""
    names = [p["name"] for p in pj.projects()]
    menu = "\n".join(f"- {k}: {v[0]}" for k, v in ACTIONS.items())
    user = f"Projects: {', '.join(names) or '(none)'}\nOpen project: {project or '(none)'}"
    if project:
        board = firmware.state(project).get("board", "")
        user += f"\nIts firmware board: {board or '(not chosen)'}"
    if before := recent():
        user += "\nEarlier messages:\n" + "\n".join(f"- “{q}” → {did}" for q, did in before)
    d = brain._json("chat", GUIDE.format(menu=menu), user + f"\n\nMessage: {text}", SCHEMA, 1000, stop)
    steps = []
    for x in (d.get("steps") if isinstance(d.get("steps"), list) else [])[:MOST]:
        if not isinstance(x, dict) or x.get("action") not in ACTIONS:
            continue
        a, args = x["action"], {k: str(x[k]).strip() for k in ("project", "name", "kind", "text", "port", "seconds", "code") if x.get(k) not in (None, "")}
        # a project that neither exists nor was named is the model's guess
        if args.get("project") and plain(args["project"]) not in plain(text) and not find(args["project"], names):
            args.pop("project")
        if a == "setup" and args.get("text", "").lower() not in {f for b in firmware.BOARDS.values() for f in b[2]}:
            args.pop("text", None)
        steps.append((a, args))
    if len(steps) == 1:  # one request: nothing the model left out is lost
        a, args = steps[0]
        if a == "ask" or (a in ("firmware", "3d", "picture") and not args.get("text")):
            args["text"] = text
    reply = str(d.get("reply") or "")[:400]
    if not d:
        reply = ("The model gave no answer that could be used. Try again in other words, use a command (/help lists them), "
                 "or pick another chat model in Engineering's Settings.")
    return steps, reply


# ---------- everyday phrases, understood at once without the model. Only whole messages that can mean one thing.

def plain(text):
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


POLITE = r"(?:please|hey|hi|ok(?:ay)?(?= )|now|then|so|can you|could you|would you|will you|i want to|i want you to|i would like to|i'd like to|let's|lets|just)"
SAYS = [("help", r"help(?: me)?|what can you do(?: here)?|what can i (?:do|say|ask)(?: here)?|show (?:me )?(?:the )?commands"),
        ("projects", r"(?:(?:list|show|show me|see|give me|what are|what|which) )?(?:all )?(?:of )?(?:my |the )?(?:engineering )?projects(?: do i have| are there| have i got)?"),
        ("status", r"(?:show (?:me )?(?:the )?)?(?:project )?status|where are we|what is running|what's running"),
        ("stop", r"stop(?: it| that| everything| the build| the job)?"),
        ("build", r"(?:build|compile)(?: it| that| the firmware| the code| firmware| the project)?(?: again)?"),
        ("upload", r"(?:upload|flash)(?: it| that| the firmware| firmware| the code)?(?: (?:to|onto) the board)?"),
        ("erc", r"(?:(?:run|do) )?(?:the |an )?erc(?: check)?|check (?:the|my) schematic"),
        ("drc", r"(?:(?:run|do) )?(?:the |a )?drc(?: check)?|check (?:the|my) (?:board|pcb|layout)"),
        ("yes", r"yes|yes do it|do it|run|run it|go ahead|go on|confirm|sure|ok(?:ay)?|yep"),
        ("no", r"no|cancel(?: it| that)?|never ?mind|forget it|don't")]


def quick(text):
    """(action, args) for an everyday phrase, "yes"/"no" for an answer to what waits, or None: then the model reads it."""
    t = re.sub(r"\s+", " ", re.sub(r"[.!?,]+", " ", text.lower().replace("’", "'"))).strip()
    while (m := re.match(POLITE + r" (?=\S)", t)):
        t = t[m.end():]
    t = re.sub(r"(?: please| for me| now| thanks| thank you)+$", "", t)
    for action, pattern in SAYS:
        if re.fullmatch(pattern, t):
            return action, {}
    if m := re.fullmatch(r"(?:open|switch to|change to|go to|work on|continue with|use)(?: up)? (?:the |my )?(?:project )?(.+?)(?: project)?", t):
        hits = [p["name"] for p in pj.projects() if plain(p["name"]) == plain(m[1])]
        if len(hits) == 1:
            return "open", {"project": hits[0]}
    return None


# ---------- the last messages, so "now build it" and an answer to a question make sense. In memory only.

_talk: list = []


def remember(said, did):
    with _lock:
        _talk.append((time.time(), said[:400], did[:400]))
        del _talk[:-4]


def recent():
    with _lock:
        return [(q, d) for t, q, d in _talk if time.time() - t < 1800]


# ---------- the steps after the first one, until their turn comes

_queue: dict = {}


def later(steps):
    if not steps:
        return ""
    i = secrets.token_hex(12)
    with _lock:
        for k in [k for k, v in _queue.items() if time.time() - v[0] > 7200]:
            del _queue[k]
        _queue[i] = (time.time(), steps)
    return i


def take_later(i):
    with _lock:
        got = _queue.pop(str(i), None)
    if not got:
        raise Bad("The next step is no longer waiting. Ask for it again.")
    return got[1]


def newest():
    """The newest change that waits for Run, taken out so it can be offered again; None if there is none."""
    with _lock:
        live = [k for k, v in _waiting.items() if time.time() - v["time"] < 3600]
        return _waiting.pop(live[-1]) if live else None


def drop_all():
    with _lock:
        n = len(_waiting)
        _waiting.clear()
        _queue.clear()
    return n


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
        project = find(args["project"], names)
        if not project:
            raise Bad(f"There is no project called “{args['project']}”. You have: {', '.join(names[:12]) or 'none yet'}.")
    if action in NEEDS_PROJECT and not project:
        if len(names) != 1:
            raise Bad(f"Which project? You have: {', '.join(names[:12])}. Say for example: open {names[0]}." if names else
                      "There are no projects yet. Say what you want to make, such as: start a project for a USB-C desk lamp.")
        project = names[0]
    if action == "new":
        if not args.get("name"):
            raise Bad("What should the new project be called, and what is it?")
        if not pj.name_ok(args["name"]):
            raise Bad("Give the project a name without / \\ : * ? \" < > | and not starting with a dot.")
        if args.get("kind") not in pj.KINDS:
            args = {**args, "kind": "other"}
    if action in ("firmware", "picture", "describe") and not args.get("text"):
        raise Bad({"firmware": "What should the firmware do? For example: blink the LED every second.",
                   "picture": "What should the picture show?", "describe": "What should the description say?"}[action])
    if action == "3d" and not args.get("text"):
        raise Bad("What should I model? For example: an L bracket 40 x 20 mm with two M3 holes.")
    if action == "setup":
        want = plain(args.get("name") or "")
        for test in (lambda k, v: want == plain(k), lambda k, v: want == plain(v[3]), lambda k, v: want in plain(k) or want in plain(v[0])):
            hits = [k for k, v in firmware.BOARDS.items() if want and test(k, v)]
            if hits:
                break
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


def propose(action, args, project, what, following=""):
    i = secrets.token_hex(12)
    with _lock:
        for k in [k for k, v in _waiting.items() if time.time() - v["time"] > 3600]:
            del _waiting[k]
        _waiting[i] = {"action": action, "args": args, "project": project, "what": what, "next": following, "time": time.time()}
    return i


def take(i):
    """The proposal for Run, once."""
    with _lock:
        p = _waiting.pop(str(i), None)
    if not p:
        raise Bad("This is no longer waiting. Ask again.")
    return p


def help_text():
    lines = ["Say what you want in your own words. One message can hold several steps, and the next message can build on the last:",
             "- “Start a project for a desk lamp with an ESP32 and write code that fades it in slowly”",
             "- “Does it still compile?” … “OK, now put it on the board”",
             "- “I need a holder for a 20 x 70 mm battery”", "",
             "Or type a command:"]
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
