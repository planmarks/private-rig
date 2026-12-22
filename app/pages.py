"""Does a web page name this person? Used by the online check helper for Incognito's "Pages that mention you".

A search engine's hit is only a hint: the words may be far apart, on another page by now, or missing. So the page is
opened and read, and the passage with the name is kept as proof.
"""
import io
import re
import unicodedata
from urllib.parse import unquote, urlsplit

import trafilatura
from lxml import html as lx

# what Estonian, Russian and English put after a last name: "Tamme", "Tammega", "Тамма", "Tamm's". Not any letters:
# "Tammsaar" is somebody else
ENDS = (r"(?:['’]?(?:i|e|a|u|it|et|at|ut|d|t|s|ga|le|lt|l|st|sse|ks|ta|na|ni)|"
        r"['’]?[ieau](?:ga|le|lt|l|st|s|sse|ks|ta|na|ni)|['’]s|а|у|ом|ым|е|ой|ую|ы)?")
BIG = 6_000_000


def fold(t):
    """Small letters without accents. As long as the text itself, so places in one are places in the other."""
    out = []
    for ch in t:
        x = unicodedata.normalize("NFKD", ch.lower())
        out.append(next((c for c in x if not unicodedata.combining(c)), " "))
    return "".join(out)


def _name(name):
    """A pattern for a name: first and last together, with one middle name or initial between, or 'Last, First'."""
    p = [re.escape(x) for x in re.split(r"[\s\-]+", fold(name)) if x]
    if not p:
        return None
    if len(p) == 1:
        return re.compile(rf"(?<!\w){p[0]}{ENDS}(?!\w)")
    gap = r"[\s\-]+"
    a = gap.join(p[:-1])
    return re.compile(rf"(?<!\w)(?:{a}{gap}(?:\w+\.?{gap})?{p[-1]}{ENDS}|{p[-1]},?\s+{a})(?!\w)")


def _term(t):
    d = re.sub(r"\D", "", t)
    if len(d) >= 5 and re.fullmatch(r"[+\d\s()./-]+", t):  # a phone number, however it is written
        return re.compile(r"(?<!\d)" + r"[\s()./-]*".join(d) + r"(?!\d)")
    return re.compile(rf"(?<!\w){re.escape(fold(t))}{ENDS if t.isalpha() and len(t) > 3 else ''}(?!\w)")


def named(text, names, terms=()):
    """Does this short text, such as a search result, have one of the names or details in it?"""
    f = fold(unicodedata.normalize("NFC", text))
    return any(p.search(f) for p in [*filter(None, map(_name, names)), *map(_term, terms)])


def _pdf(raw):
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(raw))
    text = "\n".join((p.extract_text() or "") for _, p in zip(range(40), r.pages))
    return str((r.metadata or {}).get("/Title") or ""), "", "", text, text, ""


def _html(raw):
    try:  # many pages name their letters only in the header, so UTF-8 is tried first
        raw.decode("utf-8")
        d = lx.fromstring(raw, parser=lx.HTMLParser(encoding="utf-8"))
    except UnicodeDecodeError:
        d = lx.fromstring(raw)

    def meta(*names):
        for n in names:
            for v in d.xpath("//meta[@property=$n or @name=$n]/@content", n=n):
                if v.strip():
                    return v.strip()
        return ""
    title = (d.findtext(".//title") or meta("og:title")).strip()
    about, date = meta("og:description", "description"), meta("article:published_time", "date", "pubdate")
    main = trafilatura.extract(raw, include_comments=True, include_links=False, include_images=False) or ""
    code = " ".join(d.xpath("//script[contains(@type,'json')]/text()"))[:1_000_000]
    for x in d.xpath("//script|//style|//noscript"):
        x.drop_tree()
    whole = " ".join(d.xpath("//body//text()"))
    return title, about, date, main, whole, code


def _passage(text, m):
    a, b = max(0, m.start() - 140), min(len(text), m.end() + 140)
    s = re.sub(r"\s+", " ", text[a:b]).strip()
    if a and " " in s[:25]:
        s = "… " + s.split(" ", 1)[1]
    if b < len(text) and " " in s[-25:]:
        s = s.rsplit(" ", 1)[0] + " …"
    return s


def look(raw, url, names, terms=(), also=()):
    """{on: yes | no | unknown, title, date, quote, where, terms, also}. on is about names or terms; also is only noted."""
    title, about, date, main, whole, code = _pdf(raw) if raw[:5] == b"%PDF-" else _html(raw)
    title, about, main, whole, code = (unicodedata.normalize("NFC", x) for x in (title, about, main, whole, code))
    places = [("text", main), ("text", whole), ("title", title), ("title", about), ("code", code)]
    folded = [(w, t, fold(t)) for w, t in places]
    pats = [p for p in map(_name, names) if p]
    found = None
    for p in [*pats, *map(_term, terms)]:
        for w, t, f in folded:
            m = p.search(f)
            if m:
                found = (w, _passage(t, m) if w in ("text", "title") else "")
                break
        if found:
            break
    if not found:  # example.com/janetamm: the name written together in the address
        slug = re.sub(r"[^\w]", "", fold(unquote(urlsplit(url).path)))
        for n in names:
            w = re.sub(r"[^\w]", "", fold(n))
            if len(n.split()) > 1 and len(w) > 7 and w in slug:
                found = ("address", "")
                break
    text = " ".join(f for _, _, f in folded)
    # a page with hardly any words shows its text only in a browser: that is not a no
    on = "yes" if found else "no" if len(whole.strip()) > 400 else "unknown"
    return {"on": on, "title": re.sub(r"\s+", " ", title)[:200], "date": m[0] if (m := re.match(r"\d{4}-\d\d-\d\d", date)) else "",
            "quote": found[1][:400] if found else "", "where": found[0] if found else "",
            "also": [a for a in also if a.strip() and _term(a.strip()).search(text)][:10]}
