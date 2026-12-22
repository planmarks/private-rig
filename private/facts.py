"""Exact counts and whole lists from My Space settings.

Passages hold only parts of a file, so a model cannot count from them. Here code counts the saved records.
"""
import re
import time
from decimal import Decimal

from . import ask, business, files

# what is asked about: how the words for it start
KINDS = {"clients": ("client", "customer", "klien"), "invoices": ("invoic", "arve"), "services": ("servic", "product", "teenus"),
         "companies": ("compan", "firm"), "education": ("educat", "school", "degree"), "experience": ("experienc", "job", "project"),
         "skills": ("skill",), "contacts": ("contact", "kontakt"), "birthdays": ("birthda", "sunnipaev"),
         "reminders": ("remind", "meeldetulet"), "topics": ("topic",), "notes": ("note", "markm"),
         "labs": ("lab", "blood", "vitamin", "cholesterol", "ferritin", "glucose", "hemoglobin", "haemoglobin", "creatin", "tsh", "crp",
                  "folate", "albumin", "platelet", "egfr", "ldl", "hdl", "b12", "analu", "vereanal", "kolesterool"),
         "metrics": ("weigh", "hrv", "rhr", "vo2", "lean", "kaal", "measur", "mootm"),
         "meals": ("meal", "food", "calor", "kcal", "diet", "nutri", "breakfast", "lunch", "dinner", "snack", "toit", "kalor"),
         "records": ("medical", "doctor", "diagnos", "prescri", "vaccin", "arst", "retsept"),
         "holdings": ("holding", "invest", "stock", "crypto", "investeering", "aktsia", "krupto"),
         "todo": ("todo", "task", "checklist", "shop", "grocer", "ulesan", "ostunimekir"),
         "events": ("event", "calendar", "meet", "appointment", "schedul", "kalend", "sundmus", "kohtumi", "upcom", "agenda", "tomorrow",
                    "busy", "plan")}
SMALL = set("""many much count number total all every each name full complete give see get got current now there we have exist database
saved record personal business please altogether""".split())
MOST = 2500  # letters of lists that a model gets
VAGUE = ("tomorrow", "busy", "plan", "upcom")  # bring the list, but are a question of their own


def _size(n, kind):
    one = {"topicfiles": "file", "notes": "note", "labs": "test with results", "metrics": "body measurement", "meals": "day logged", "records": "medical record", "holdings": "holding", "todo": "open item", "companies": "company", "education": "education entry", "experience": "job or project", "birthdays": "birthday saved"}.get(kind, kind[:-1])
    many = {"topicfiles": "files", "labs": "tests with results", "metrics": "body measurements", "meals": "days logged", "records": "medical records", "todo": "open items", "education": "education entries", "experience": "jobs and projects", "birthdays": "birthdays saved"}.get(kind, kind)
    return f"{n} {one if n == 1 else many}"


def note_tag(text):
    """The note tag named in a question, such as "work" in "my notes tagged work", or ""."""
    from . import notes
    t = ask.fold(text)
    found = [tag for tag, _ in notes.tags() if re.search(r"(?<!\w)#?" + re.escape(ask.fold(tag)) + r"(?!\w)", t)]
    return max(found, key=len) if found else ""


def _rows(kind, scope, text=""):
    """[(owner, file, items, extra)]"""
    if kind == "topics":
        from . import topics
        return [("You", topics.DIR, topics.describe(), "")] if scope in ("personal", "both") else []
    if kind == "notes":
        if scope not in ("personal", "both"):
            return []
        from . import notes
        tag = note_tag(text)
        items = notes.describe(tag)
        return [("You", notes.DIR, items, f" tagged #{tag}" if tag else "")] if items or tag else []
    if kind in ("labs", "metrics", "meals", "records"):
        if scope not in ("personal", "both"):
            return []
        from . import health
        items, extra = health.describe(kind)
        return [("You", "me/" + health.NOTES[kind], items, extra)]
    if kind == "holdings":
        if scope not in ("personal", "both"):
            return []
        from . import market
        if not market.holdings():
            return []
        items, extra = market.describe()
        return [("You", "me/" + market.NOTE, items, extra)]
    if kind == "reminders":
        if scope not in ("personal", "both"):
            return []
        from . import reminders
        return [("You", "me/" + reminders.NOTE, [f"{reminders.when_text(r)}: {r['text']}" for r in reminders.reminders() if not r["done"]], "")]
    if kind == "todo":
        if scope not in ("personal", "both"):
            return []
        from . import todo
        out = []
        for x in todo.lists():
            done = sum(1 for it in x["items"] if it["done"])
            out.append((x["name"], "me/" + todo.NOTE, [it["text"] + (f" (due {it['due']})" if it["due"] else "") for it in x["items"] if not it["done"]],
                        f" and {done} done" if done else ""))
        return out
    if kind == "events":
        if scope not in ("personal", "both"):
            return []
        from datetime import date, timedelta

        from . import events
        got = events.occurrences(date.today(), date.today() + timedelta(days=90))
        return [("You", "me/" + events.NOTE, [events.line(x) for x in got], " in the next 90 days")]
    if kind in ("contacts", "birthdays"):
        if scope not in ("personal", "both"):
            return []
        from . import contacts as people
        got = people.contacts()
        if kind == "contacts":
            items = [people.name(c) + (f" ({c['relationship']})" if c["relationship"] else "") for c in got]
        else:  # in the order of the year
            items = [f"{people.name(c)}: {people.pretty_birthday(c['birthday'])}"
                     for c in sorted((c for c in got if c["birthday"]), key=lambda c: c["birthday"][-5:])]
        return [("You", "me/" + people.NOTE, items, "")]
    if kind in ("education", "experience", "skills"):
        if scope not in ("personal", "both"):
            return []
        from . import cv
        items = []
        for x in business.me()[kind]:
            if kind == "skills":
                items.append(x["name"] + (f" ({x['detail']})" if x["detail"] else ""))
            else:
                items.append(", ".join(t for t in (*cv._entry(x, kind), cv.dates(x, "present")) if t))
        return [("You", "me/Personal profile.md", items, "")]
    if scope == "personal":
        return []
    out = []
    for c in business.companies()["companies"]:
        if scope not in ("both", "business", "company:" + c["id"]):
            continue
        extra, file = "", "Company profile.md"
        if kind == "clients":
            items, file = [x["name"] for x in c.get("clients", [])], "Clients.md"
        elif kind == "services":
            items = [x["name"] + (f": {x['price']} EUR" + (f" per {x['unit']}" if x["unit"] else "") if x["price"] else "") for x in c.get("services", [])]
        elif kind == "invoices":
            file, got = "Invoices.md", business.invoices(c["id"])["invoices"]
            items = [f"{x['number']}, {x['date']}, {x['client_name']}, {x['total']} EUR" + (", cancelled" if x["cancelled"] else "") for x in got]
            good = [x for x in got if not x["cancelled"]]
            gone = f"{len(got) - len(good)} cancelled, the others add up to" if len(got) > len(good) else "together"
            extra = f" ({gone} {sum((Decimal(x['total']) for x in good), Decimal(0))} EUR)" if got else ""
        else:
            items = [c["name"]]
        out.append((c["name"], f"{c['folder']}/{file}", items, extra))
    return out


def _kinds(words):
    return [k for k, starts in KINDS.items() if any(w.startswith(starts) for w in words)]


def find(question, before, scope):
    """The lists this question is about, and True if nothing else is asked, so no model is needed."""
    from . import topics
    topic = topics.named(question)
    if not topic and scope.startswith("topic:") and re.search(r"\btopic\b", ask.fold(question)):
        path = scope.removeprefix("topic:")
        topic = (topics.get(path)["title"], path)
    words = ask.words(question)
    if topic:  # "the files in my Invoices 2026 topic" is not about invoices, and gives that topic's files
        words = [w for w in words if w not in ask.words(topic[0])]
        if not [w for w in words if w not in SMALL and not w.startswith(("topic", "file", "document", "note", "link", "list"))]:
            return [("topicfiles", topic[0], topic[1], topics.describe(topic[1]), "")], True
        return [("topicfiles", topic[0], topic[1], topics.describe(topic[1]), "")], False
    kinds = _kinds(words)
    text = ask.fold(question)
    if re.search(r"\bto[- ]?do\b", text) and "todo" not in kinds:
        kinds.append("todo")
        words = [w for w in words if w not in ("to", "do")]
    if "holdings" not in kinds and any(w.startswith(("portfol", "portfel")) for w in words) and \
            re.search(r"\b(worth|value|doing|gain\w*|loss\w*|profit\w*|perform\w*|up|down|return\w*|total|vaartus|kasum|kahjum)\b", text):
        kinds.append("holdings")  # "how is my portfolio doing": not the portfolio of work
        words = [w for w in words if not w.startswith(("portfol", "portfel"))]
    if "todo" in kinds:  # "my to-do lists" asks for nothing more
        words = [w for w in words if w != "list"]
    if "notes" in kinds:  # "list my notes tagged work"
        tag = note_tag(question)
        drop = {"list", "tag", "tagg", "with", "written", "wrote", "made", "created"} | set(ask.words(tag))
        words = [w for w in words if w not in drop]
    if kinds and set(kinds) & {"metrics", "labs", "records"}:  # "body measurements", "lab test results"
        words = [w for w in words if w not in ("body", "test", "result", "health", "keha")]
    if not kinds and before and not [w for w in words if w not in SMALL]:  # such as "List them all"
        text += " " + ask.fold(before)
        words = words + ask.words(before)
        kinds = _kinds(words)
    if len(kinds) > 1 and "companies" in kinds:  # "how many clients does my company have"
        kinds.remove("companies")
    out, names = [], set()
    for kind in kinds:
        rows = _rows(kind, scope, question)
        mine = [r for r in rows if kind != "companies" and r[0] != "You" and re.search(r"(?<!\w)" + re.escape(ask.fold(r[0])) + r"(?!\w)", text)]
        for r in mine:
            names |= set(ask.words(r[0]))
        rows = mine or rows
        if any(r[2] for r in rows):
            out += [(kind, *r) for r in rows]
    known = tuple(s for k in [*kinds, "companies"] for s in KINDS[k] if s not in VAGUE)  # "busy tomorrow" needs the model
    rest = [w for w in words if w not in SMALL and w not in names and not w.startswith(known)]
    return out, bool(out) and not rest


def sentence(kind, owner, items, extra):
    if kind == "companies":
        return f"{owner} is one of your companies."
    return f"{owner} {'have' if owner == 'You' else 'has'} {_size(len(items), kind)}{extra}."


def sources(found):
    """The lists as passages, marked as exact."""
    out = []
    for kind, owner, path, items, extra in found:
        try:
            when = files.locate(path).stat().st_mtime
        except (files.Bad, OSError):
            when = time.time()
        text, shown = "", 0
        for i in items:
            if len(text) + len(i) > MOST // len(found):
                break
            text += f"- {i}\n"
            shown += 1
        head = "COMPLETE LIST, counted by the program. " + sentence(kind, owner, items, extra)
        if shown < len(items):
            head += f" Only the first {shown} are written here."
        out.append({"path": path, "time": when, "old": False, "text": head + "\n" + text})
    return out


def answer(question, found):
    q = ask.fold(question)
    listed = re.search(r"\b(list|show|names?|which|who|all|every)\b", q) or not re.search(r"\b(how many|number of|count)\b", q)
    out = []
    for kind in dict.fromkeys(f[0] for f in found):
        rows = [(n, *f[1:]) for n, f in enumerate(found, 1) if f[0] == kind]
        if kind == "companies":
            out.append(f"You have **{_size(len(rows), kind)}**.")
            out += [f"- {r[1]} [{r[0]}]" for r in rows]
            continue
        if len(rows) > 1:
            out.append(f"**{_size(sum(len(r[3]) for r in rows), kind)}** in all.")
        for n, owner, _, items, extra in rows:
            out.append(f"{owner} {'have' if owner == 'You' else 'has'} **{_size(len(items), kind)}**{extra} [{n}].")
            if listed:
                out += [f"- {i}" for i in items]
    return "\n".join(out)
