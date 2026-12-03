"""Small text helpers."""
import re
from urllib.parse import quote, urlsplit


def clean_url(u):
    u = str(u).strip()
    try:
        p = urlsplit(u)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname or p.username or len(u) > 1000:
        return ""
    return quote(u, safe="/%:@!$&'*+,;=-._~?#[]")


def link(title, url):
    title = re.sub(r"[\[\]\n\r<>]", " ", title).strip() or "link"
    return f"[{title}]({clean_url(url)})"


def cite(text, count):
    """Keep only source numbers that really exist."""
    def fix(m):
        ns = [n for n in re.findall(r"\d+", m.group()) if 1 <= int(n) <= count]
        return "".join(f"[{n}]" for n in ns)
    return re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", fix, text)


def chunks(text, size=3500, limit=3):
    """Split text at paragraph ends."""
    out, cur = [], ""
    for p in re.split(r"\n+", text):
        while len(p) > size:
            p, rest = p[:size], p[size:]
            if cur:
                out.append(cur)
                cur = ""
            out.append(p)
            p = rest
        if len(cur) + len(p) > size:
            out.append(cur)
            cur = ""
        cur += p + "\n"
    if cur.strip():
        out.append(cur)
    return out[:limit]


def best_parts(text, question, size=1800):
    """Pick the paragraphs that share the most words with the question, in reading order."""
    words = set(re.findall(r"\w{3,}", question.lower()))
    paras = [p.strip() for p in text.split("\n") if len(p.strip()) > 40]
    if not paras:
        return text[:size]
    scored = sorted(range(len(paras)), key=lambda i: (
        -len(words & set(re.findall(r"\w{3,}", paras[i].lower()))) - (2 if i == 0 else 0), i))
    used, total = [], 0
    for i in scored:
        if total >= size:
            break
        used.append(i)
        total += len(paras[i])
    return "\n".join(paras[i] for i in sorted(used))[:size]


def same(quote_text, page):
    """Is the quote really on the page? Ignores spacing, case and quote marks."""
    def norm(t):
        return re.sub(r"[\W_]+", " ", t.lower()).strip()
    q = norm(quote_text)
    return len(q) >= 15 and q in norm(page)
