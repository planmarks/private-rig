"""KiCad's files are S-expressions. This reads them into lists and writes them back without losing anything:
words and numbers stay the exact text they were, and quoted text comes back as Q."""
import re


class Q(str):
    """Quoted text in the file."""


TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.S)
UNESCAPE = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}


def parse(text):
    stack, top = [[]], None
    pos, end = 0, len(text)
    while pos < end:
        m = TOKEN.match(text, pos)
        if not m:
            if text[pos:].strip():
                raise ValueError(f"Unreadable KiCad file near character {pos}.")
            break
        pos = m.end()
        if m.group(1):
            stack.append([])
        elif m.group(2):
            if len(stack) < 2:
                raise ValueError("A KiCad file has an extra ')'.")
            done = stack.pop()
            stack[-1].append(done)
        elif m.group(3) is not None:
            stack[-1].append(Q(re.sub(r"\\(.)", lambda x: UNESCAPE.get(x.group(1), x.group(1)), m.group(3))))
        else:
            stack[-1].append(m.group(4))
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("A KiCad file is cut short or has more than one top.")
    top = stack[0][0]
    return top


def _atom(x):
    if isinstance(x, Q):
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    return str(x)


def dump(node, depth=0):
    """Close to KiCad's own layout: the words of a list on its first line, each inner list on a line of its own."""
    if not isinstance(node, list):
        return _atom(node)
    if not any(isinstance(x, list) for x in node):
        return "(" + " ".join(_atom(x) for x in node) + ")"
    pad = "\t" * (depth + 1)
    first = next(i for i, x in enumerate(node) if isinstance(x, list))
    out = "(" + " ".join(_atom(x) for x in node[:first])
    for x in node[first:]:  # in order: a word after an inner list stays after it
        out += "\n" + pad + dump(x, depth + 1)
    return out + "\n" + "\t" * depth + ")"


def q(s):
    return Q(s)


# ---------- finding things in the lists

def head(node):
    return node[0] if isinstance(node, list) and node else None


def kids(node, name):
    return [x for x in node if isinstance(x, list) and x and x[0] == name]


def kid(node, name):
    for x in node:
        if isinstance(x, list) and x and x[0] == name:
            return x
    return None


def value(node, name, default=None):
    k = kid(node, name)
    return k[1] if k and len(k) > 1 else default


def prop(node, name):
    for x in kids(node, "property"):
        if len(x) > 2 and x[1] == name:
            return str(x[2])
    return None


def set_prop(node, name, text):
    for x in kids(node, "property"):
        if len(x) > 2 and x[1] == name:
            x[2] = Q(text)
            return x
    return None


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def fmt(n):
    """A number the way KiCad writes it: no trailing zeros."""
    n = round(float(n), 4)
    return str(int(n)) if n == int(n) else f"{n:.4f}".rstrip("0").rstrip(".")
