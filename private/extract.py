"""Reads the text out of documents. Runs as its own short process, because documents can be broken or harmful."""
import io
import sys
import zipfile

LIMIT = 1_000_000  # letters kept per file
PART = 30_000_000  # most bytes read from one part of an office file


def _zip_text(path, want, tags, breaks):
    from lxml import etree
    out = []
    with zipfile.ZipFile(path) as z:
        for n in [n for n in z.namelist() if want(n)][:200]:
            with z.open(n) as f:
                raw = f.read(PART + 1)
            if len(raw) > PART:
                continue
            for _, e in etree.iterparse(io.BytesIO(raw), resolve_entities=False, no_network=True, load_dtd=False):
                t = etree.QName(e).localname if isinstance(e.tag, str) else ""
                if t in tags and e.text:
                    out.append(e.text)
                if t in breaks:
                    out.append("\n")
    return "".join(out)


def _odt(path):
    from lxml import etree
    with zipfile.ZipFile(path) as z, z.open("content.xml") as f:
        raw = f.read(PART)
    root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    return "\n".join("".join(e.itertext()) for e in root.iter() if isinstance(e.tag, str)
                     and etree.QName(e).localname in ("p", "h"))


def _pdf(path):
    from pypdf import PdfReader
    out, n = [], 0
    for page in PdfReader(path).pages:
        t = page.extract_text() or ""
        out.append(t)
        n += len(t)
        if n > LIMIT:
            break
    return "\n".join(out)


def text(path):
    kind = path.rsplit(".", 1)[-1].lower()
    if kind == "pdf":
        return _pdf(path)
    if kind == "docx":
        return _zip_text(path, lambda n: n == "word/document.xml", {"t"}, {"p", "tab"})
    if kind == "xlsx":
        return _zip_text(path, lambda n: n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/sheet"),
                         {"t", "v"}, {"si", "c", "row"})
    if kind == "pptx":
        return _zip_text(path, lambda n: n.startswith("ppt/slides/slide") and n.endswith(".xml"), {"t"}, {"p"})
    if kind in ("odt", "ods", "odp"):
        return _odt(path)
    return ""


def table(path):
    """Every sheet as rows of text."""
    if path.lower().endswith(".csv"):
        import csv
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            t = f.read(5_000_000)
        mark = max(",;\t", key=t.split("\n")[0].count)
        return [[r for r in csv.reader(io.StringIO(t), delimiter=mark)][:5000]]
    import re

    from lxml import etree

    def parse(z, n):
        with z.open(n) as f:
            raw = f.read(PART + 1)
        if len(raw) > PART:
            raise ValueError("too big")
        return etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))

    def name(e):
        return etree.QName(e).localname if isinstance(e.tag, str) else ""

    def words(e):
        return "".join(x.text or "" for x in e.iter() if name(x) == "t")
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = [words(e) for e in parse(z, "xl/sharedStrings.xml") if name(e) == "si"] if "xl/sharedStrings.xml" in names else []
        for n in sorted(n for n in names if n.startswith("xl/worksheets/sheet"))[:30]:
            rows = []
            for row in (e for e in parse(z, n).iter() if name(e) == "row"):
                cells = {}
                for c in (e for e in row if name(e) == "c"):
                    col = 0
                    for ch in re.match(r"[A-Z]*", c.get("r", ""))[0]:
                        col = col * 26 + ord(ch) - 64
                    v = next((x.text or "" for x in c if name(x) == "v"), "")
                    if c.get("t") == "s":
                        v = shared[int(v)] if v.isdigit() and int(v) < len(shared) else ""
                    elif c.get("t") == "inlineStr":
                        v = words(c)
                    elif re.fullmatch(r"-?\d+(\.\d+)?([eE]\+?\d+)?", v) and float(v).is_integer() and abs(float(v)) < 1e15:
                        v = str(int(float(v)))  # Excel keeps long numbers as 1.0113432E7
                    if 0 < col <= 60:
                        cells[col - 1] = v[:1000]
                if any(x.strip() for x in cells.values()):
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
                if len(rows) >= 5000:
                    break
            out.append(rows)
    return out


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (900_000_000, 900_000_000))
        resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    except ImportError:
        pass  # only exists on Linux
    if "--table" in sys.argv:
        import json
        sys.stdout.buffer.write(json.dumps(table(sys.argv[1])).encode())
        sys.exit()
    sys.stdout.buffer.write(text(sys.argv[1])[:LIMIT].encode("utf-8", "replace"))
