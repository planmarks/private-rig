"""Education, skills and experience, and the CV made from them.

The PDF has one column, usual headings and real text, so people and programs read it in the same order.
"""
import re
from datetime import date

from . import business as biz
from . import files, pdf

FOLDER = "CV"
KINDS = {"job": "Job", "project": "Project", "volunteer": "Volunteer work"}
ABOUT = {"headline": 150, "links": 400}
EDU = {"school": 150, "degree": 150, "place": 100, "start": 7, "end": 7}
EXP = {"title": 150, "org": 150, "place": 100, "start": 7, "end": 7, "link": 300}
WORDS = {
    "en": {"about": "Profile", "job": "Work experience", "project": "Projects", "volunteer": "Volunteer work", "education": "Education",
           "skills": "Skills", "interests": "Interests", "now": "present", "email": "Email", "phone": "Phone", "address": "Address",
           "links": "Links", "page": "Page"},
    "et": {"about": "Minust", "job": "Töökogemus", "project": "Projektid", "volunteer": "Vabatahtlik töö", "education": "Haridus",
           "skills": "Oskused", "interests": "Huvid", "now": "praeguseni", "email": "E-post", "phone": "Telefon", "address": "Aadress",
           "links": "Lingid", "page": "Leht"},
}


def month(v, what):
    """2021, 9.2021, 09/2021 or 2021-09 becomes 2021 or 09.2021."""
    t = re.sub(r"\s", "", str(v or ""))
    if not t:
        return ""
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})", t):
        t = f"{m[2]}.{m[1]}"
    m = re.fullmatch(r"(?:(\d{1,2})[./])?(\d{4})", t)
    if not m or not 1930 <= int(m[2]) <= date.today().year + 10 or (m[1] and not 1 <= int(m[1]) <= 12):
        raise files.Bad(f"{what}: write a year or a month, such as 2021 or 09.2021.")
    return f"{int(m[1]):02}.{m[2]}" if m[1] else m[2]


def _key(v):
    """For comparing: (year, month), month 0 when only the year is known."""
    return (int(v[-4:]), int(v[:2]) if len(v) == 7 else 0) if v else (0, 0)


def _text(v, size=4000):
    rows = [" ".join(r.split()) for r in str(v or "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip()[:size]


def _row(d, sizes, must, what):
    out = {k: biz.line(d.get(k), n) for k, n in sizes.items() if k not in ("start", "end")}
    out["text"] = _text(d.get("text"))
    name = next((out[k] for k in must if out[k]), "")
    dates = {k: str(d.get(k) or "").strip() for k in ("start", "end")}
    now = bool(d.get("now"))
    if not name:
        if any(out.values()) or any(dates.values()) or now:
            raise files.Bad(f"{what}: one entry has no name. Fill it in or remove it.")
        return None
    out["start"], out["end"] = (month(v, f"{name}, {k}") for k, v in dates.items())
    out["now"] = now and not out["end"]
    if now and out["end"]:
        raise files.Bad(f"{name}: clear the end date, or untick that it continues.")
    a, b = _key(out["start"]), _key(out["end"])
    if out["start"] and out["end"] and (a[0] > b[0] or (a[0] == b[0] and a[1] and b[1] and a[1] > b[1])):
        raise files.Bad(f"{name}: the end is before the start.")
    return out


def clean(d):
    out = {k: biz.line(d.get(k), n) for k, n in ABOUT.items()}
    out["about"] = _text(d.get("about"), 3000)
    out["education"] = [x for x in (_row(i, EDU, ("school", "degree"), "Education") for i in d.get("education", [])) if x]
    out["experience"] = []
    for i in d.get("experience", []):
        x = _row(i, EXP, ("title", "org"), "Experience")
        if x:
            out["experience"].append({**x, "kind": i.get("kind") if i.get("kind") in KINDS else "job"})
    out["skills"] = []
    for i in d.get("skills", []):
        x = {"name": biz.line(i.get("name"), 100), "detail": biz.line(i.get("detail"), 300)}
        if x["detail"] and not x["name"]:
            raise files.Bad("Skills: one skill has no name. Fill it in or remove it.")
        if x["name"]:
            out["skills"].append(x)
    return out


def newest(rows):
    """What continues comes first, then by end, then by start."""
    return sorted(rows, key=lambda x: (x["now"], _key(x["end"] or x["start"]), _key(x["start"])), reverse=True)


def dates(x, now):
    a, b = x["start"], now if x["now"] else x["end"]
    return f"{a} – {b}" if a and b and a != b else a or b


def _entry(x, kind):
    """Name and the line below it."""
    a, b = (x["degree"], x["school"]) if kind == "education" else (x["title"], x["org"])
    return (a or b), ", ".join(t for t in ((b if a else ""), x["place"]) if t)


def note(d):
    """The same details for the readable profile, used by Ask."""
    t = ""
    if d["headline"] or d["about"]:
        t += "\n\n## About me\n\n" + "\n\n".join(x for x in (d["headline"], d["about"]) if x)
    groups = [(w, [x for x in d["experience"] if x["kind"] == k], k) for k, w in
              (("job", "Work experience"), ("project", "Projects"), ("volunteer", "Volunteer work"))]
    for head, rows, kind in groups + [("Education", d["education"], "education")]:
        if rows:
            t += f"\n\n## {head}"
        for x in newest(rows):
            name, sub = _entry(x, kind)
            t += f"\n\n### {name}\n" + "\n".join(v for v in (sub, dates(x, "present"), x["text"], x.get("link", "")) if v)
    if d["skills"]:
        t += "\n\n## Skills\n\n" + "\n".join(f"- {s['name']}" + (f": {s['detail']}" if s["detail"] else "") for s in d["skills"])
    return t


# ---------- PDF

LEFT, WIDTH, TOP, END, H = 20, 170, 20, 277, 5.2
DARK = (31, 78, 121)


def make(d, lang="en", address=True, interests=True):
    w = WORDS[lang]
    doc = pdf.Doc(format="A4")
    doc.words, doc.number = w, d["name"]
    pdf.fonts(doc)
    doc.set_auto_page_break(False)
    doc.set_margins(0, 0, 0)
    doc.c_margin = 0
    doc.set_lang(lang)
    doc.set_title("CV - " + d["name"])
    doc.set_author(d["name"])
    if d["skills"]:
        doc.set_keywords(", ".join(s["name"] for s in d["skills"]))
    doc.add_page()
    y = TOP

    def wrap(text, width, style="", size=10.5):
        doc.set_font("main", style, size)
        return doc.multi_cell(width, H, pdf.clean(text), dry_run=True, output="LINES") or [""] if text else []

    def need(h):
        nonlocal y
        if y + h > END:
            doc.add_page()
            y = TOP

    def rows(parts, style="", size=10.5, x=LEFT, h=H, color=pdf.INK, link=""):
        nonlocal y
        for p in parts:
            need(h)
            doc.set_font("main", style, size)
            doc.set_text_color(*color)
            doc.set_xy(x, y)
            doc.cell(doc.get_string_width(p) + 1 if link else LEFT + WIDTH - x, h, p, link=link)
            y += h

    def body(text):
        """Lines that start with - or • become a list."""
        nonlocal y
        for t in text.split("\n"):
            if not t:
                y += 1.5
            elif m := re.match(r"[-*•–]\s+(.+)", t):
                parts = wrap(m[1], WIDTH - 5)
                rows(["• " + parts[0]], x=LEFT + 2)
                rows(parts[1:], x=LEFT + 4.3)
            else:
                rows(wrap(t, WIDTH))

    def heading(text, after):
        nonlocal y
        y += 4
        need(8 + after)  # never alone at the bottom
        doc.start_section(text)
        rows([text], "B", 13, h=6.5, color=DARK)
        doc.set_draw_color(*DARK)
        doc.line(LEFT, y, LEFT + WIDTH, y)
        y += 2

    def entry(x, kind):
        nonlocal y
        name, sub = _entry(x, kind)
        when = dates(x, w["now"])
        doc.set_font("main", "", 10.5)
        side = doc.get_string_width(when) + 6 if when else 0
        parts = wrap(name, WIDTH - side, "B", 11)
        need((len(parts) + 2) * H)
        at = y
        doc.set_font("main", "B", 11)
        doc.set_text_color(*pdf.INK)
        doc.set_xy(LEFT, y)
        doc.cell(WIDTH - side, H, parts[0])
        if when:
            doc.set_font("main", "", 10.5)
            doc.set_xy(LEFT + WIDTH - side, at)
            doc.cell(side, H, when, align="R")
        y += H
        rows(parts[1:], "B", 11)
        rows(wrap(sub, WIDTH), color=(90, 90, 90))
        body(x["text"]) if x["text"] else None
        url = x.get("link", "")
        rows(wrap(url, WIDTH), color=(17, 85, 204), link=url if re.match(r"https?://", url) else "")
        y += 2.5

    rows(wrap(d["name"], WIDTH, "B", 24), "B", 24, h=10, color=DARK)
    rows(wrap(d["headline"], WIDTH, "", 12.5), "", 12.5, h=6.5)
    y += 1.5
    for k in ("email", "phone", "address", "links"):
        if d[k] and (k != "address" or address):
            rows(wrap(f"{w[k]}: {d[k]}", WIDTH))
    if d["about"]:
        heading(w["about"], 2 * H)
        body(d["about"])
    for kind in KINDS:
        got = newest([x for x in d["experience"] if x["kind"] == kind])
        if got:
            heading(w[kind], 4 * H)
        for x in got:
            entry(x, kind)
    if d["education"]:
        heading(w["education"], 4 * H)
    for x in newest(d["education"]):
        entry(x, "education")
    if d["skills"]:
        heading(w["skills"], 2 * H)
        plain = [s["name"] for s in d["skills"] if not s["detail"]]
        for s in d["skills"]:
            if s["detail"]:
                body(f"- {s['name']}: {s['detail']}")
        if plain:
            rows(wrap(", ".join(plain), WIDTH))
    if interests and d["interests"]:
        heading(w["interests"], 2 * H)
        for i in d["interests"]:
            body("- " + i["name"] + (f": {', '.join(i['keywords'])}" if i["keywords"] else ""))
    return bytes(doc.output())


def export(lang, address, interests):
    with files._lock:
        d = biz.me()
        if not d["name"]:
            raise files.Bad("Write your name first.")
        raw = make(d, lang, address, interests)
        box = biz._dir(files.ROOT / "me" / FOLDER)
        tmp = files._temp(box)
        try:
            with files.open_new(tmp) as f:
                f.write(raw)
                f.flush()
                files.os.fsync(f.fileno())
            return files.put(tmp, box, f"CV {biz.safe_name(d['name'])} {date.today()}.pdf")
        finally:
            tmp.unlink(missing_ok=True)
