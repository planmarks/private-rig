"""Reads the text out of documents. Runs as its own short process, because documents can be broken or harmful."""
import io
import json
import re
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


class Locked(Exception):
    """Copy protection or a password."""


def _tidy(t):
    """PDF pages break lines anywhere. Join them back into paragraphs."""
    t = re.sub(r"(\w)[-\u00ad]\n(?=[a-zäöõüšž])", r"\1", t.replace("\r", ""))
    t = re.sub(r"(?<![.!?:;])\n(?=[a-zäöõüšž(])", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def _decode(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _epub(path):
    """Chapters in reading order, as (heading, text)."""
    import posixpath
    from urllib.parse import unquote

    from lxml import etree, html
    safe = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, recover=True)
    out, total = [], 0
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())

        def get(n):
            if n not in names:
                return b""
            with z.open(n) as f:
                raw = f.read(PART + 1)
            return b"" if len(raw) > PART else raw
        # fonts are often scrambled, which is fine; scrambled chapters are not
        if re.search(rb"(?i)URI=[\"'][^\"']+\.x?html?[\"']", get("META-INF/encryption.xml")):
            raise Locked
        box = etree.fromstring(get("META-INF/container.xml"), safe)
        opf = next(e.get("full-path") for e in box.iter("{*}rootfile"))
        book = etree.fromstring(get(opf), safe)
        items = {e.get("id"): e.get("href", "") for e in book.iter("{*}item")}
        for ref in list(book.iter("{*}itemref"))[:3000]:
            n = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(items.get(ref.get("idref"), "").split("#")[0])))
            raw = get(n)
            if not raw.strip():
                continue
            page = html.document_fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
            for e in list(page.iter("script", "style", "head")):
                e.drop_tree()
            head = next((" ".join(e.text_content().split()) for e in page.iter("h1", "h2", "h3") if e.text_content().strip()), "")
            for e in page.iter("p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "blockquote", "td"):
                e.tail = ("\n" if e.tag != "td" else " ") + (e.tail or "")
            t = "\n".join(x for x in (" ".join(line.split()) for line in page.text_content().split("\n")) if x)
            if t:
                out.append((head[:120], t))
                total += len(t)
            if total > LIMIT:
                break
    return out


def _pdf_pages(path):
    from pypdf import PdfReader
    r = PdfReader(path)
    if r.is_encrypted and not r.decrypt(""):
        raise Locked
    out, n = [], 0
    for i, page in enumerate(r.pages, 1):
        try:
            t = _tidy(page.extract_text() or "")
        except Exception:  # one broken page must not lose the book
            continue
        if t:
            out.append((f"page {i}", t))
            n += len(t)
        if n > LIMIT:
            break
    return out


def parts(path, kind):
    """[(place, text)] for a book or document."""
    if kind == "pdf":
        return _pdf_pages(path)
    if kind == "epub":
        return _epub(path)
    if kind in ("txt", "md"):
        with open(path, "rb") as f:
            return [("", _decode(f.read(LIMIT * 2)))]
    return [("", text(path))]


def text(path):
    kind = path.rsplit(".", 1)[-1].lower()
    if kind == "epub":
        return "\n\n".join(t for _, t in _epub(path))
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


PICTURE = 4_000_000  # largest cover picture kept


def _image(b):
    return b if b and len(b) <= PICTURE and (b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n") else b""


def _zip_pic(z, names):
    for n in names:
        try:
            if z.getinfo(n).file_size <= PICTURE and (b := _image(z.read(n))):
                return b
        except KeyError:
            continue
    return b""


def _epub_cover(z):
    """The cover named in the book's own list, or a picture called cover."""
    from lxml import etree
    from posixpath import dirname, join, normpath
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        box = etree.fromstring(z.read("META-INF/container.xml")[:PART], parser)
        opf = next(e.get("full-path") for e in box.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "rootfile")
        root = etree.fromstring(z.read(opf)[:PART], parser)
    except (KeyError, StopIteration, etree.LxmlError, TypeError):
        opf, root = "", None
    found = []
    if root is not None:
        items = [e for e in root.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "item"]
        meta = [e.get("content") for e in root.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "meta" and e.get("name") == "cover"]
        for e in items:
            if "cover-image" in (e.get("properties") or "").split() or e.get("id") in meta:
                found.append(normpath(join(dirname(opf), e.get("href") or "")))
    found += [n for n in z.namelist() if "cover" in n.lower() and n.lower().endswith((".jpg", ".jpeg", ".png"))]
    return _zip_pic(z, found)


def cover(path, kind):
    """A picture of the document, if it has one: an e-book cover, an office file's own preview, or the first picture of a PDF."""
    if kind in ("epub", "docx", "odt"):
        with zipfile.ZipFile(path) as z:
            if kind == "epub":
                return _epub_cover(z)
            return _zip_pic(z, ["Thumbnails/thumbnail.png", "docProps/thumbnail.jpeg", "docProps/thumbnail.jpg", "docProps/thumbnail.png"])
    if kind == "pdf":
        from pypdf import PdfReader
        r = PdfReader(path)
        if r.is_encrypted or not r.pages:
            return b""
        best = b""
        for im in r.pages[0].images[:8]:
            try:
                b = _image(im.data)
            except Exception:  # an odd picture format; skip it
                continue
            if len(b) > len(best):
                best = b
        return best if len(best) > 3000 else b""  # small ones are logos or lines
    return b""


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (900_000_000, 900_000_000))
        resource.setrlimit(resource.RLIMIT_CPU, (1200, 1200) if "--parts" in sys.argv else (60, 60))
    except ImportError:
        pass  # only exists on Linux
    if "--parts" in sys.argv:
        LIMIT = 10_000_000  # whole books
        try:
            import os
            os.nice(15)  # reading a pile of books must not slow the computer
        except (ImportError, AttributeError, OSError):
            pass
        try:
            found = parts(sys.argv[1], sys.argv[sys.argv.index("--parts") + 1])
        except Locked:
            sys.exit(3)
        sys.stdout.buffer.write(json.dumps(found).encode("ascii"))
        sys.exit()
    if "--cover" in sys.argv:
        sys.stdout.buffer.write(cover(sys.argv[1], sys.argv[sys.argv.index("--cover") + 1]))
        sys.exit()
    if "--table" in sys.argv:
        sys.stdout.buffer.write(json.dumps(table(sys.argv[1])).encode())
        sys.exit()
    sys.stdout.buffer.write(text(sys.argv[1])[:LIMIT].encode("utf-8", "replace"))
