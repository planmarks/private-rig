"""Lists, downloads and removes offline libraries from Kiwix."""
import hashlib
import io
import os
import re
import shutil
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from . import config
from .netguard import FetchError, download, fetch

BASE = "https://download.kiwix.org/zim/"
WIKI = re.compile(r"wikipedia_en_([a-z0-9-]+)(?:_(maxi|nopic|mini|full))?_(\d{4}-\d{2}[a-z]?)\.zim")
ANY = re.compile(r"([A-Za-z0-9._-]+?)_(\d{4}-\d{2}[a-z]?)\.zim")
ROW = re.compile(r'href="([a-z0-9._-]+\.zim)">.*?</a>\s+\S+ \S+\s+([\d.]+)([KMG]?)')
UNITS = {"": 1, "K": 2**10, "M": 2**20, "G": 2**30}
LABELS = {
    "all": "All articles", "top1m": "Top 1 million articles", "top": "Top articles", "100": "100 top articles",
    "computer": "Computers", "football": "Football (soccer)", "molcell": "Cell biology",
}
WHOLE = ["all", "top1m", "top", "100"]
HIDDEN = {"ray-charles"}  # a Kiwix test file
SPARE = 20 * 10**9  # always keep this much disk space free
SE = "stackexchange.com_en_all"

# group -> [(folder, name without date, label)]
EXTRA = {
    "Off-grid and survival": [
        ("other", "appropedia_en_all_maxi", "Appropedia: low-cost and sustainable technology"),
        ("other", "energypedia_en_all_nopic", "Energypedia: solar, wind, biogas and other energy"),
        ("stack_exchange", "outdoors." + SE, "Outdoors: questions and answers"),
        ("stack_exchange", "sustainability." + SE, "Sustainable living: questions and answers"),
        ("stack_exchange", "gardening." + SE, "Gardening: questions and answers"),
        ("other", "gardenology.org_en_all", "Gardenology: plant guide"),
        ("stack_exchange", "cooking." + SE, "Cooking and food storage: questions and answers"),
        ("stack_exchange", "homebrew." + SE, "Brewing and fermenting: questions and answers"),
        ("stack_exchange", "lifehacks." + SE, "Practical tricks: questions and answers"),
        ("stack_exchange", "ham." + SE, "Amateur radio: questions and answers"),
        ("other", "scoutwiki.org_en_all_maxi", "ScoutWiki: scouting skills"),
        ("other", "mdwiki_en_all_maxi", "MDWiki: medical guide"),
        ("wikipedia", "wikipedia_en_knots_maxi", "Knots (Wikipedia)"),
    ],
    "Engineering, building and repair": [
        ("stack_exchange", "engineering." + SE, "Engineering: questions and answers"),
        ("libretexts", "libretexts.org_en_eng", "Engineering textbooks (LibreTexts)"),
        ("libretexts", "libretexts.org_en_workforce", "Trade skills textbooks (LibreTexts)"),
        ("stack_exchange", "diy." + SE, "Home building and repair: questions and answers"),
        ("ifixit", "ifixit_en_all", "iFixit: repair guides"),
        ("stack_exchange", "mechanics." + SE, "Vehicle repair: questions and answers"),
        ("stack_exchange", "electronics." + SE, "Electronics: questions and answers"),
        ("stack_exchange", "woodworking." + SE, "Woodworking: questions and answers"),
        ("stack_exchange", "crafts." + SE, "Crafts: questions and answers"),
        ("stack_exchange", "3dprinting." + SE, "3D printing: questions and answers"),
        ("stack_exchange", "arduino." + SE, "Arduino: questions and answers"),
        ("stack_exchange", "raspberrypi." + SE, "Raspberry Pi: questions and answers"),
        ("stack_exchange", "robotics." + SE, "Robotics: questions and answers"),
        ("stack_exchange", "iot." + SE, "Smart devices: questions and answers"),
        ("stack_exchange", "networkengineering." + SE, "Computer networks: questions and answers"),
        ("libretexts", "libretexts.org_en_phys", "Physics textbooks (LibreTexts)"),
        ("wikibooks", "wikibooks_en_all_nopic", "Wikibooks: all free textbooks"),
    ],
}
NAMES = {base: label for items in EXTRA.values() for _, base, label in items}
_cache = {"time": 0.0, "list": []}
_lock = threading.Lock()


def rows(page):
    return [(n, int(float(size) * UNITS[unit])) for n, size, unit in ROW.findall(page)]


def label(topic):
    return LABELS.get(topic, topic.replace("-", " ").capitalize())


def parse(page):
    """Wikipedia categories, newest files. Picture versions are used only if there is no other."""
    newest = {}
    for name, size in rows(page):
        m = WIKI.fullmatch(name)
        if not m or m[1] in HIDDEN:
            continue
        key = (m[1], m[2] or "")
        if key not in newest or m[3] > newest[key]["date"]:
            newest[key] = {"file": name, "folder": "wikipedia", "date": m[3], "size": size}
    out = []
    for topic in {t for t, _ in newest}:
        if topic == "knots":
            continue  # shown under survival
        full = next((newest[topic, k] for k in ("nopic", "maxi", "full", "") if (topic, k) in newest), None)
        versions = [{"kind": "Full text", **full}] if full else []
        if (topic, "mini") in newest:
            versions.append({"kind": "Introductions only", **newest[topic, "mini"]})
        out.append({"topic": topic, "label": label(topic), "versions": versions,
                    "group": "General Wikipedia" if topic in WHOLE else "Wikipedia topics"})
    return sorted(out, key=lambda c: (c["topic"] not in WHOLE,
                                      WHOLE.index(c["topic"]) if c["topic"] in WHOLE else 0, c["label"]))


def extras(pages):
    """The survival and engineering libraries that are on Kiwix right now."""
    newest = {}
    for folder, page in pages.items():
        for name, size in rows(page):
            m = ANY.fullmatch(name)
            if m and (folder, m[1]) in newest and newest[folder, m[1]]["date"] >= m[2]:
                continue
            if m:
                newest[folder, m[1]] = {"kind": "Full text", "file": name, "folder": folder, "date": m[2], "size": size}
    return [{"topic": base, "label": lab, "group": group, "versions": [newest[folder, base]]}
            for group, items in EXTRA.items() for folder, base, lab in items if (folder, base) in newest]


def catalog():
    with _lock:
        if time.monotonic() - _cache["time"] > 3600 or not _cache["list"]:
            folders = sorted({f for items in EXTRA.values() for f, _, _ in items})

            def page(f):
                try:
                    return fetch(BASE + f + "/")[0].decode("utf-8", "replace")
                except FetchError:
                    return ""
            with ThreadPoolExecutor(3) as ex:
                pages = dict(zip(folders, ex.map(page, folders)))
            got = extras(pages) + parse(pages.get("wikipedia", ""))
            if not got:
                raise FetchError("The list of libraries could not be read.")
            complete = all(pages.values())
            _cache.update(time=time.monotonic() if complete else time.monotonic() - 3500, list=got)
        return _cache["list"]


LIST = "https://download.kiwix.org/library/library_zim.xml"  # the list Kiwix makes for apps
WHERE = re.compile(r"/zim/([a-z0-9_-]+)/([A-Za-z0-9._-]{1,180}\.zim)\.meta4$")
FOLDERS = {
    "other": "Wikis and other", "zimit": "Websites", "stack_exchange": "Questions and answers (Stack Exchange)",
    "wikipedia": "Wikipedia", "libretexts": "Textbooks (LibreTexts)", "devdocs": "Programming manuals", "ted": "TED talks",
    "maps": "Maps", "books": "Books", "gutenberg": "Books (Gutenberg)", "videos": "Videos", "freecodecamp": "freeCodeCamp",
    "phet": "Science simulations", "mooc": "Online courses", "ifixit": "iFixit",
}
_full = {"time": 0.0, "list": []}
_full_lock = threading.Lock()


def parse_full(raw):
    out = []
    for _, x in ET.iterparse(io.BytesIO(raw)):
        if x.tag != "book":
            continue
        a = dict(x.attrib)
        x.clear()
        m = WHERE.search(a.get("url", ""))
        if not m or "eng" not in a.get("language", "").split(",") or not a.get("size", "").isdigit():
            continue
        tags = a.get("tags", "").split(";")
        out.append({
            "file": m[2], "folder": m[1], "group": FOLDERS.get(m[1], m[1].replace("_", " ").capitalize()),
            "title": a.get("title", m[2])[:150], "about": a.get("description", "")[:300], "size": int(a["size"]) * 1024,
            "articles": int(a["articleCount"]) if a.get("articleCount", "").isdigit() else 0, "date": a.get("date", "")[:10],
            "search": "_ftindex:yes" in tags, "video": "_videos:yes" in tags, "flavour": a.get("flavour", "")[:20],
            "tags": " ".join(t for t in tags if not t.startswith("_"))[:200]})
    return sorted(out, key=lambda b: (b["title"].lower(), b["size"]))


def full():
    with _full_lock:
        if time.monotonic() - _full["time"] > 24 * 3600 or not _full["list"]:
            try:
                got = parse_full(fetch(LIST, max_bytes=60_000_000, seconds=180)[0])
            except ET.ParseError:
                got = []
            if not got:
                raise FetchError("The Kiwix list could not be read. Try again later.")
            _full.update(time=time.monotonic(), list=got)
        return _full["list"]


def browse(q="", group="", searchable=True, offset=0):
    everything = full()
    words = q.lower().split()[:8]
    hits = [b for b in everything if (not group or b["group"] == group)
            and all(w in f"{b['title']} {b['about']} {b['tags']} {b['file']}".lower() for w in words)]
    match = len(hits)
    hits = [b for b in hits if b["search"] or not searchable]
    here = {p.name for p in config.LIBRARY.glob("*.zim")}
    return {"total": len(hits), "hidden": match - len(hits), "groups": sorted({b["group"] for b in everything}),
            "books": [{**b, "have": b["file"] in here} for b in hits[offset:offset + 40]]}


def _title(name):
    """The title stored inside a file, for files the user added."""
    if not (config.LIBRARY / name).exists():  # still downloading
        return next((b["title"] for b in _full["list"] if b["file"] == name), name)
    from . import wiki
    a = wiki.books().get(name)
    if a is None:
        return name + " (cannot be opened)"
    try:
        t = a.get_metadata("Title").decode("utf-8", "replace").strip()[:120]
    except (KeyError, RuntimeError):
        t = ""
    return f"{t} ({name})" if t else name


def describe(name):
    m = ANY.fullmatch(name)
    if m and m[1] in NAMES:
        return f"{NAMES[m[1]]}, {m[2]}"
    m = WIKI.fullmatch(name)
    if not m:
        return _title(name)
    kind = "introductions only" if m[2] == "mini" else "full text"
    return f"Wikipedia: {label(m[1])}, {kind}, {m[3]}"


def installed():
    from . import docs
    inside, tags = docs.inside(), docs.all_tags()
    return [{"file": p.name, "base": m[1] if (m := ANY.fullmatch(p.name)) else p.name.removesuffix(".zim"), "label": describe(p.name), "size": p.stat().st_size, "docs": inside.get(p.name, 0), "tags": tags.get("zim:" + p.name, [])}
            for p in sorted(config.LIBRARY.glob("*.zim")) if p.is_file() and not p.is_symlink()]


def get(job, names):
    known = {v["file"]: v for c in _cache["list"] for v in c["versions"]}
    if any(n not in known for n in names):
        known.update({v["file"]: v for c in catalog() for v in c["versions"]})
    if any(n not in known for n in names):
        known.update({b["file"]: b for b in full()})
    if not names or any(n not in known for n in names):
        raise FetchError("That library is not on the list any more. Reload the page.")
    todo = [n for n in dict.fromkeys(names) if not (config.LIBRARY / n).exists()]
    have = sum((config.LIBRARY / (n + ".part")).stat().st_size for n in todo
               if (config.LIBRARY / (n + ".part")).exists())
    if sum(known[n]["size"] for n in todo) - have + SPARE > shutil.disk_usage(config.LIBRARY).free:
        raise FetchError("Not enough disk space. 20 GB must stay free.")
    for i, n in enumerate(todo, 1):
        _one(job, n, BASE + known[n]["folder"] + "/" + n, f"{i} of {len(todo)}: {describe(n)}")
    return {"text": f"Downloaded {len(todo)}."}


def _one(job, name, url, title):
    part, final = config.LIBRARY / (name + ".part"), config.LIBRARY / name
    m = re.search(rb"^[0-9a-f]{64}\b", fetch(url + ".sha256", kinds=("",), max_bytes=1000)[0])
    if not m:
        raise FetchError("Kiwix gave no checksum for this file.")
    job.step(f"Downloading {title} 0%")
    download(url, part, lambda done, total: job.step(f"Downloading {title} {100 * done // max(1, total)}%"),
             room=lambda: shutil.disk_usage(config.LIBRARY).free > SPARE // 2)
    job.step(f"Checking {title}")
    h = hashlib.sha256()
    with open(part, "rb") as f:
        while block := f.read(4 << 20):
            job.check()
            h.update(block)
    if h.hexdigest() != m.group().decode():
        part.unlink()
        raise FetchError("The file was damaged, so it was deleted. Try again.")
    os.chmod(part, 0o644)
    os.replace(part, final)
    _remove_older(name)


def _remove_older(name):
    """After an update, remove older files of the same library and version."""
    new = ANY.fullmatch(name)
    for p in list(config.LIBRARY.glob("*.zim*")):
        old = ANY.fullmatch(p.name.removesuffix(".part"))
        if old and new and old[1] == new[1] and old[2] < new[2]:
            _delete(p)


def _delete(path):
    from . import wiki
    wiki.close(path.name)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise FetchError("The file could not be removed.")


def remove(name):
    if name not in [b["file"] for b in installed()]:
        raise FetchError("That file is not in the library.")
    _delete(config.LIBRARY / name)
