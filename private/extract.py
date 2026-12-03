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


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (900_000_000, 900_000_000))
        resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    except ImportError:
        pass  # only exists on Linux
    sys.stdout.buffer.write(text(sys.argv[1])[:LIMIT].encode("utf-8", "replace"))
