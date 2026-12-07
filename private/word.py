"""Word files (.docx and .dotx): their text, the fields in a template, filling them in, and comments in the margin.

Everything is read with a safe XML reader and size limits, because documents can be broken or harmful. The original
file is never changed: save() writes a new copy.
"""
import copy
import io
import re
import zipfile
from datetime import datetime, timezone

from lxml import etree

from . import files

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
COMMENTS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
COMMENTS_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
MAIN_DOC = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
MAIN_TEMPLATE = "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"
TEXT_PARTS = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
ENTRIES, PART, TOTAL = 3000, 40_000_000, 300_000_000
# {{client_name}} or {{summary | 2 sentences about the project}}
FIELD = re.compile(r"\{\{\s*([^{}|\n]{1,60}?)\s*(?:\|\s*([^{}\n]{0,300}?)\s*)?\}\}")
LEFT = re.compile(r"\{\{[^{}\n]{0,400}\}\}")


def w(tag):
    return f"{{{W}}}{tag}"


def key_of(label):
    """'Client name' and 'client_name' are the same field."""
    return re.sub(r"[\s\-]+", "_", label.strip().lower())[:60]


def _parser():
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


class Docx:
    def __init__(self, path):
        try:
            with zipfile.ZipFile(path) as z:
                infos = z.infolist()
                if len(infos) > ENTRIES or sum(i.file_size for i in infos) > TOTAL:
                    raise files.Bad("This Word file is too big to open here.")
                self.entries = []
                for i in infos:
                    if i.file_size > PART:
                        raise files.Bad("This Word file is too big to open here.")
                    self.entries.append((i, z.read(i)))
        except (zipfile.BadZipFile, OSError, KeyError, RuntimeError, NotImplementedError, EOFError):
            raise files.Bad("This is not a Word file that can be opened. Save it as .docx in Word and try again.")
        self.names = {i.filename for i, _ in self.entries}
        if "word/document.xml" not in self.names:
            raise files.Bad("This is not a Word file that can be opened. Save it as .docx in Word and try again.")
        self.trees = {}

    def tree(self, name):
        if name not in self.trees:
            raw = next(b for i, b in self.entries if i.filename == name)
            try:
                self.trees[name] = etree.fromstring(raw, _parser())
            except etree.LxmlError:
                raise files.Bad("This Word file is damaged. Open it in Word, save it again and try once more.")
        return self.trees[name]

    def text_parts(self):
        main = ["word/document.xml"]
        return main + sorted(n for n in self.names if TEXT_PARTS.fullmatch(n) and n not in main)

    # ---------- text

    def paragraphs(self, part="word/document.xml", fallback=True):
        """[(paragraph, [w:t elements in order])]. Text in a text box belongs to the box's own paragraph."""
        root = self.tree(part)
        own = {}
        for t in root.iter(w("t")):
            if not fallback and any(a.tag == f"{{{MC}}}Fallback" for a in t.iterancestors()):
                continue  # Word keeps a second, older copy of text boxes
            p = next((a for a in t.iterancestors(w("p"))), None)
            if p is not None:
                own.setdefault(p, []).append(t)
        return [(p, own.get(p, [])) for p in root.iter(w("p"))]

    def outline(self):
        """The main text as [(heading level or 0, text)], for reading and reviewing."""
        out = []
        for p, ts in self.paragraphs(fallback=False):
            text = _text(p) if ts else ""
            if not text:
                continue
            style = p.find(f"{w('pPr')}/{w('pStyle')}")
            name = (style.get(w("val")) if style is not None else "") or ""
            m = re.fullmatch(r"(?i)(?:heading|pealkiri)\s*(\d)", name.replace(" ", ""))
            level = int(m.group(1)) if m else 1 if name.lower() == "title" else 0
            out.append((level, text))
        return out

    # ---------- fields

    def _controls(self):
        """Word content controls with a tag or title, as (key, label, control)."""
        out = []
        for part in self.text_parts():
            for sdt in self.tree(part).iter(w("sdt")):
                pr = sdt.find(w("sdtPr"))
                if pr is None or pr.find(w("docPartObj")) is not None or any(
                        etree.QName(e).localname in ("checkbox", "picture", "group") for e in pr):
                    continue  # tables of contents, page numbers, tick boxes and pictures are left alone
                tag, alias = pr.find(w("tag")), pr.find(w("alias"))
                label = (tag.get(w("val")) if tag is not None else "") or (alias.get(w("val")) if alias is not None else "")
                if label.strip():
                    out.append((key_of(label), label.strip()[:60], sdt))
        return out

    def fields(self):
        """Every field once, in the order it first shows: [{key, label, instruction, count, kind, context}]."""
        found = {}

        def add(key, label, instruction, kind, context):
            if not key:
                return
            f = found.setdefault(key, {"key": key, "label": label, "instruction": "", "count": 0, "kind": kind, "context": context})
            f["count"] += 1
            if instruction and not f["instruction"]:
                f["instruction"] = instruction
        for part in self.text_parts():
            for _, ts in self.paragraphs(part, fallback=False):
                text = "".join(t.text or "" for t in ts)
                for m in FIELD.finditer(text):
                    ctx = FIELD.sub(lambda x: "[" + x.group(1).strip() + "]", text[max(0, m.start() - 150):m.end() + 150]).strip()
                    add(key_of(m.group(1)), m.group(1).strip(), (m.group(2) or "").strip(), "placeholder", ctx)
        for key, label, sdt in self._controls():
            add(key, label, "", "control", "")
        return list(found.values())

    def fill(self, values):
        """Put each value in its fields. Formatting stays as it was where the field was typed."""
        values = {k: str(v) for k, v in values.items()}
        for part in self.text_parts():
            for _, ts in self.paragraphs(part):
                text = "".join(t.text or "" for t in ts)
                found = [m for m in FIELD.finditer(text) if key_of(m.group(1)) in values]
                for m in reversed(found):  # from the end, so earlier places do not move
                    _replace(ts, m.start(), m.end(), values[key_of(m.group(1))])
                for t in ts:
                    _breaks(t)
        for key, _, sdt in self._controls():
            if key in values:
                _fill_control(sdt, values[key])

    def leftovers(self):
        """Fields still in the text after filling."""
        out = []
        for part in self.text_parts():
            for _, ts in self.paragraphs(part):
                out += LEFT.findall("".join(t.text or "" for t in ts))
        return sorted(set(out))

    # ---------- comments

    def comment(self, pattern, text, author="My Space"):
        """A comment in the margin at the first place in the main text that matches. False if not found."""
        for p, ts in self.paragraphs(fallback=False):
            whole = "".join(t.text or "" for t in ts)
            m = pattern.search(whole)
            if not m or m.end() <= m.start():
                continue
            ts = _split(p, ts, m.end())
            ts = _split(p, ts, m.start())
            first = _run_at(ts, m.start())
            last = _run_at(ts, m.end() - 1)
            if first is None or last is None:
                return False
            i = self._new_comment(text, author)
            first.addprevious(etree.Element(w("commentRangeStart"), {w("id"): i}))
            end = etree.Element(w("commentRangeEnd"), {w("id"): i})
            last.addnext(end)
            ref = etree.Element(w("r"))
            etree.SubElement(ref, w("commentReference"), {w("id"): i})
            end.addnext(ref)
            return True
        return False

    def _new_comment(self, text, author):
        name = "word/comments.xml"
        if name not in self.trees:
            if name in self.names:
                self.tree(name)
            else:
                self.trees[name] = etree.Element(w("comments"), nsmap={"w": W})
                self._link_comments()
        root = self.trees[name]
        used = [int(c.get(w("id"))) for c in root.iter(w("comment")) if (c.get(w("id")) or "").isdigit()]
        i = str(max(used, default=-1) + 1)
        c = etree.SubElement(root, w("comment"), {w("id"): i, w("author"): author, w("initials"): "MS",
                                                    w("date"): datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        for line in text.split("\n"):
            r = etree.SubElement(etree.SubElement(c, w("p")), w("r"))
            t = etree.SubElement(r, w("t"))
            t.text = line
            t.set(XML_SPACE, "preserve")
        return i

    def _link_comments(self):
        rels_name = "word/_rels/document.xml.rels"
        rels = self.tree(rels_name) if rels_name in self.names else etree.Element(f"{{{REL}}}Relationships", nsmap={None: REL})
        self.trees[rels_name] = rels
        if not any(r.get("Type") == COMMENTS_REL for r in rels):
            ids = {r.get("Id") for r in rels}
            n = next(f"rIdMs{k}" for k in range(1, 10_000) if f"rIdMs{k}" not in ids)
            etree.SubElement(rels, f"{{{REL}}}Relationship", {"Id": n, "Type": COMMENTS_REL, "Target": "comments.xml"})
        types = self.tree("[Content_Types].xml")
        if not any(o.get("PartName") == "/word/comments.xml" for o in types):
            etree.SubElement(types, f"{{{TYPES}}}Override", {"PartName": "/word/comments.xml", "ContentType": COMMENTS_TYPE})

    # ---------- saving

    def save(self, f, as_document=True):
        """Write the changed copy to an open file. A template (.dotx) is saved as a normal document."""
        if as_document and "[Content_Types].xml" in self.names:
            types = self.tree("[Content_Types].xml")
            for o in types:
                if o.get("ContentType") == MAIN_TEMPLATE:
                    o.set("ContentType", MAIN_DOC)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            done = set()
            for info, raw in self.entries:
                n = info.filename
                data = etree.tostring(self.trees[n], xml_declaration=True, encoding="UTF-8", standalone=True) if n in self.trees else raw
                z.writestr(n, data, compress_type=zipfile.ZIP_DEFLATED)
                done.add(n)
            for n, root in self.trees.items():
                if n not in done:
                    z.writestr(n, etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))
        f.write(out.getvalue())


# ---------- changing text inside Word's pieces

def _text(p):
    """A paragraph's own text with its line breaks and tabs, leaving out text boxes inside it."""
    out = []
    for e in p.iter(w("t"), w("br"), w("cr"), w("tab")):
        if next(e.iterancestors(w("p")), None) is not p or any(a.tag == f"{{{MC}}}Fallback" for a in e.iterancestors()):
            continue
        out.append((e.text or "") if e.tag == w("t") else " " if e.tag == w("tab") else "\n")
    return "".join(out).strip()


def _places(ts):
    out, at = [], 0
    for t in ts:
        out.append(at)
        at += len(t.text or "")
    return out


def _replace(ts, start, end, value):
    """Replace letters start..end of the joined text, which may be spread over several pieces."""
    at = _places(ts)
    inside = [i for i in range(len(ts)) if ts[i].text]
    first = next(i for i in inside if at[i] <= start < at[i] + len(ts[i].text))
    last = next(i for i in inside if at[i] <= end - 1 < at[i] + len(ts[i].text))
    for i in range(first, last + 1):
        t, s = ts[i], ts[i].text or ""
        head = s[:start - at[i]] if i == first else ""
        tail = s[end - at[i]:] if i == last else ""
        t.text = head + (value if i == first else "") + tail
        t.set(XML_SPACE, "preserve")


def _breaks(t):
    """A value with several lines: a line break between them, in the same formatting."""
    if "\n" not in (t.text or ""):
        return
    lines = t.text.split("\n")
    t.text = lines[0]
    t.set(XML_SPACE, "preserve")
    prev = t
    for line in lines[1:]:
        br = etree.Element(w("br"))
        prev.addnext(br)
        nt = etree.Element(w("t"))
        nt.text = line
        nt.set(XML_SPACE, "preserve")
        br.addnext(nt)
        prev = nt


def _fill_control(sdt, value):
    content = sdt.find(w("sdtContent"))
    pr = sdt.find(w("sdtPr"))
    if content is None:
        return
    if pr is not None:
        for e in pr.findall(w("showingPlcHdr")):
            pr.remove(e)
    for rs in list(content.iter(w("rStyle"))):
        if rs.get(w("val")) == "PlaceholderText":
            rs.getparent().remove(rs)
    ts = list(content.iter(w("t")))
    if not ts:
        r = next(content.iter(w("r")), None)
        if r is None:
            p = next(content.iter(w("p")), None)
            r = etree.SubElement(p if p is not None else content, w("r"))
        ts = [etree.SubElement(r, w("t"))]
    ts[0].text = value
    ts[0].set(XML_SPACE, "preserve")
    for t in ts[1:]:
        t.text = ""
    _breaks(ts[0])


def _split(p, ts, k):
    """Make letter k the start of a run of its own, so a comment can begin or end exactly there."""
    at = _places(ts)
    for i, t in enumerate(ts):
        s = t.text or ""
        if not at[i] <= k < at[i] + len(s):
            continue
        r = t.getparent()
        if r is None or r.tag != w("r"):
            return ts
        cut = k - at[i]
        if cut == 0 and not any(x.getparent() is r for x in ts[:i]):
            return ts  # already the first text of its run
        kids = list(r)
        pos = kids.index(t)
        r2 = etree.Element(w("r"), dict(r.attrib))
        rpr = r.find(w("rPr"))
        if rpr is not None:
            r2.append(copy.deepcopy(rpr))
        if cut == 0:
            for e in kids[pos:]:
                r2.append(e)  # moves it
            r.addnext(r2)
            return ts
        t2 = etree.SubElement(r2, w("t"))
        t2.text = s[cut:]
        t2.set(XML_SPACE, "preserve")
        for e in kids[pos + 1:]:
            r2.append(e)
        t.text = s[:cut]
        t.set(XML_SPACE, "preserve")
        r.addnext(r2)
        return ts[:i + 1] + [t2] + ts[i + 1:]
    return ts


def _run_at(ts, k):
    at = _places(ts)
    for i, t in enumerate(ts):
        if at[i] <= k < at[i] + len(t.text or ""):
            r = t.getparent()
            return r if r is not None and r.tag == w("r") else None
    return None


def pattern(quote):
    """Find a quote even when spaces, quote marks or dashes differ a little."""
    q = " ".join(quote.split())
    out = []
    for ch in q:
        if ch == " ":
            out.append(r"\s+")
        elif ch in "\"“”„«»":
            out.append("[\"“”„«»]")
        elif ch in "'‘’`":
            out.append("['‘’`]")
        elif ch in "-–—":
            out.append("[-–—]")
        else:
            out.append(re.escape(ch))
    return re.compile("".join(out), re.IGNORECASE)
