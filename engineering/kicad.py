"""KiCad, through its own command-line tool (kicad-cli) and its own Python (for the board).

Each project can have a kicad/ folder with one KiCad project. The person works in KiCad as usual; this reads the files
between commands, so what they changed by hand is seen. Changes the AI makes are written in KiCad's own format, an
earlier copy is kept first, and the result is loaded by kicad-cli, which refuses a broken file."""
import contextlib
import fnmatch
import glob
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

from app import config

from . import projects as pj
from . import sexpr as sx
from .brain import Trouble
from .sexpr import Q

HERE = Path(__file__).resolve().parent
GRID = 1.27  # KiCad's schematic grid, in mm
STUB = 2.54  # the short wire from a pin to its net label


_locks, _locks_lock = {}, threading.Lock()


@contextlib.contextmanager
def busy(project):
    """One KiCad change at a time per project."""
    with _locks_lock:
        lock = _locks.setdefault(project, threading.Lock())
    if not lock.acquire(timeout=1):
        raise pj.Bad("KiCad is busy with this project. Wait for it to finish.")
    try:
        yield
    finally:
        lock.release()


# ---------- where KiCad is

def _newest(pattern):
    found = sorted(glob.glob(pattern), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])
    return found[-1] if found else None


def cli():
    return os.environ.get("KICAD_CLI") or shutil.which("kicad-cli") or \
        (_newest("C:/Program Files/KiCad/*/bin/kicad-cli.exe") if os.name == "nt" else None)


def share():
    if os.environ.get("KICAD_SHARE"):
        return Path(os.environ["KICAD_SHARE"])
    c = cli()
    if c and os.name == "nt":
        return Path(c).resolve().parent.parent / "share" / "kicad"
    for p in ("/usr/share/kicad", "/usr/local/share/kicad"):
        if Path(p).is_dir():
            return Path(p)
    return Path("/usr/share/kicad")


def symbol_dir():
    return Path(os.environ.get("KICAD_SYMBOL_DIR") or share() / "symbols")


def footprint_dir():
    return Path(os.environ.get("KICAD_FOOTPRINT_DIR") or share() / "footprints")


EXTRA = "Libraries"


def extra_dir():
    """The shared folder for libraries that are not KiCad's own: imported, from LCSC, made by the AI, or copied in."""
    return pj.root() / EXTRA


def _libs(pattern, file):
    out = {}
    for d in (extra_dir(), symbol_dir() if file else footprint_dir()):  # KiCad's own come last, so they win a name clash
        if d.is_symlink():
            continue
        for p in sorted(glob.glob(str(d / pattern))):
            q = Path(p)
            if re.fullmatch(r"[\w.+-]+", q.stem) and not q.is_symlink() and (q.is_file() if file else q.is_dir()):
                out[q.stem] = q
    return out


def sym_libs():
    """{library name: .kicad_sym file}, KiCad's own and the shared Libraries folder's."""
    return _libs("*.kicad_sym", True)


def fp_libs():
    """{library name: .pretty folder}, KiCad's own and the shared Libraries folder's."""
    return _libs("*.pretty", False)


def is_extra(lib):
    p = sym_libs().get(lib) or fp_libs().get(lib)
    return bool(p) and p.parent == extra_dir()


def kpython():
    """KiCad's Python, which has pcbnew (the board editor's library)."""
    if os.environ.get("KICAD_PYTHON"):
        return os.environ["KICAD_PYTHON"]
    c = cli()
    if c and os.name == "nt":
        p = Path(c).parent / "python.exe"
        return str(p) if p.is_file() else None
    return "/usr/bin/python3" if Path("/usr/bin/python3").is_file() else None


_seen = {}


def status():
    """What is installed. Asked once per run."""
    if "s" in _seen:
        return _seen["s"]
    c, out = cli(), {"installed": False, "version": "", "board": False, "symbols": 0, "footprints": 0}
    if c:
        try:
            out["version"] = subprocess.run([c, "version"], capture_output=True, text=True, timeout=30).stdout.strip()
            out["installed"] = bool(out["version"])
        except (OSError, subprocess.SubprocessError):
            pass
    py = kpython()
    if out["installed"] and py:
        try:
            out["board"] = subprocess.run([py, "-c", "import pcbnew"], capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.SubprocessError):
            pass
    out["symbols"] = len(glob.glob(str(symbol_dir() / "*.kicad_sym")))
    out["footprints"] = len(glob.glob(str(footprint_dir() / "*.pretty")))
    _seen["s"] = out
    return out


def need():
    if not status()["installed"]:
        raise Trouble("KiCad is not installed on this computer. Run the installer with --kicad: sudo bash install.sh --kicad")


def config_home():
    """KiCad's settings folder for Engineering's own runs of KiCad, with the global library lists filled in: KiCad's
    own libraries and the shared Libraries folder's. Without them KiCad's checks cannot find any library."""
    home = config.STATE / "kicad-config"
    tables = []
    for table, libs, kind in (("sym-lib-table", sym_libs(), "sym_lib_table"), ("fp-lib-table", fp_libs(), "fp_lib_table")):
        node = [kind, ["version", "7"]] + [["lib", ["name", Q(k)], ["type", Q("KiCad")], ["uri", Q(v.as_posix())],
                                           ["options", Q("")], ["descr", Q("")]] for k, v in sorted(libs.items())]
        tables.append((table, sx.dump(node) + "\n"))
    m = re.search(r"(\d+)\.(\d+)", str(cli()))
    d = home / (f"{m.group(1)}.0" if m else "10.0")  # KiCad reads <home>/<version>/
    for table, text in tables:
        f = d / table
        try:
            if f.read_text(encoding="utf-8") == text:
                continue
        except OSError:
            pass
        d.mkdir(parents=True, exist_ok=True)
        config.atomic_write(f, text, 0o660)
    return home


def run(args, timeout=180):
    need()
    env = {**os.environ}
    if os.name != "nt":
        env.setdefault("HOME", str(config.STATE))
    env["KICAD_CONFIG_HOME"] = str(config_home())
    try:
        r = subprocess.run([cli(), *args], capture_output=True, text=True, timeout=timeout, env=env,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise Trouble("KiCad took too long.")
    return r


# ---------- the project's KiCad files

def stem(project):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", project).strip("_")[:60] or "board"


def folder(project):
    return pj.project_dir(project) / "kicad"


def files(project):
    """The KiCad project in kicad/: {pro, sch, pcb} (paths; sch and pcb may not exist yet), or None."""
    f = folder(project)
    if not f.is_dir() or f.is_symlink():
        return None
    pros = sorted(p for p in f.glob("*.kicad_pro") if p.is_file() and not p.is_symlink())
    if not pros:
        return None
    s = pros[0].with_suffix("")
    return {"pro": pros[0], "sch": s.with_suffix(".kicad_sch"), "pcb": s.with_suffix(".kicad_pcb")}


def sheets(project):
    f = files(project)
    return sorted(p for p in f["pro"].parent.glob("*.kicad_sch") if p.is_file() and not p.is_symlink()) if f else []


def open_in_kicad(project):
    """KiCad leaves a ~name.lck file while a file is open in it."""
    f = files(project)
    if not f:
        return []
    return sorted(p.name[1:-4] for p in f["pro"].parent.glob("~*.lck"))


def start(project):
    """A new, empty KiCad project in kicad/."""
    if files(project):
        raise pj.Bad("This project has a KiCad project already.")
    need()
    f = folder(project)
    f.mkdir(exist_ok=True)
    name = stem(project)
    tpl = share() / "template" / "kicad.kicad_pro"
    pro = json.loads(tpl.read_text(encoding="utf-8")) if tpl.is_file() else {"meta": {"version": 1}}
    pro.setdefault("meta", {})["filename"] = name + ".kicad_pro"
    config.atomic_write(f / (name + ".kicad_pro"), json.dumps(pro, indent=2), 0o660)
    sch = ["kicad_sch", ["version", "20250114"], ["generator", Q("eeschema")], ["generator_version", Q("9.0")],
           ["uuid", Q(str(uuid.uuid4()))], ["paper", Q("A4")], ["title_block", ["title", Q(project)]], ["lib_symbols"],
           ["sheet_instances", ["path", Q("/"), ["page", Q("1")]]]]
    write_sch(project, f / (name + ".kicad_sch"), sch, keep=False)
    return files(project)


# ---------- reading and writing a schematic

def read_sch(path):
    try:
        node = sx.parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Trouble(f"Could not read {Path(path).name}: {e}")
    if sx.head(node) != "kicad_sch":
        raise Trouble(f"{Path(path).name} is not a KiCad schematic.")
    return node


def write_sch(project, path, node, keep=True):
    """Writes, then lets kicad-cli load and save it in its own format. A file it cannot load is put back."""
    path = Path(path)
    old = path.read_bytes() if path.exists() else None
    rel = path.relative_to(pj.project_dir(project)).as_posix()
    if keep and old is not None:
        pj.keep_version(project, rel, old)
    config.atomic_write(path, sx.dump(node) + "\n", 0o660)
    r = run(["sch", "upgrade", "--force", str(path)], 120)
    if r.returncode != 0:
        if old is not None:
            config.atomic_write(path, old.decode("utf-8"), 0o660)
        else:
            path.unlink(missing_ok=True)
        raise Trouble("KiCad could not load the changed schematic, so nothing was changed. " + (r.stderr or r.stdout)[-300:])
    if os.name != "nt":
        os.chmod(path, 0o660)


def root_uuid(sch):
    return str(sx.value(sch, "uuid", ""))


def project_name(project):
    f = files(project)
    return f["pro"].stem if f else stem(project)


def placed(sch):
    """The symbols placed on a sheet."""
    return [x for x in sch if sx.head(x) == "symbol" and sx.kid(x, "lib_id")]


def reference(sym):
    for p in sx.kids(sx.kid(sym, "instances") or [], "project"):
        for path in sx.kids(p, "path"):
            r = sx.value(path, "reference")
            if r:
                return str(r)
    return sx.prop(sym, "Reference") or "?"


def lib_def(sch, lib_id):
    for x in sx.kids(sx.kid(sch, "lib_symbols") or [], "symbol"):
        if len(x) > 1 and x[1] == lib_id:
            return x
    return None


def plain(name):
    """A pin name without KiCad's text formatting: V_{BAT} -> VBAT, ~{RESET} -> RESET."""
    return re.sub(r"[~_^]\{([^}]*)\}", r"\1", str(name)).strip()


def _units(defn):
    """{unit: [pins]} from a library symbol. Unit 0 holds what all units share."""
    out = {}
    base = str(defn[1]).split(":", 1)[-1]
    for sub in sx.kids(defn, "symbol"):
        m = re.fullmatch(re.escape(base) + r"_(\d+)_(\d+)", str(sub[1]))
        if not m or m.group(2) == "2":  # style 2 is the other drawing (De Morgan)
            continue
        u = int(m.group(1))
        for p in sx.kids(sub, "pin"):
            at = sx.kid(p, "at") or ["at", 0, 0, 0]
            name = sx.kid(p, "name")
            numb = sx.kid(p, "number")
            out.setdefault(u, []).append({"number": str(numb[1]) if numb else "", "name": plain(name[1]) if name else "",
                                          "type": str(p[1]) if len(p) > 1 else "", "x": sx.num(at[1]), "y": sx.num(at[2]),
                                          "angle": sx.num(at[3]) if len(at) > 3 else 0, "length": sx.num(sx.value(p, "length", 0))})
    return out


def pins_of(defn, unit=None):
    u = _units(defn)
    if unit is None:
        return [p for k in sorted(u) for p in u[k]]
    return u.get(0, []) + u.get(unit, [])


def unit_count(defn):
    return max([k for k in _units(defn) if k > 0] or [1])


def matrix(sym):
    """KiCad's own transform for a placed symbol: rotation, then mirror (from sch_symbol.cpp)."""
    m = (1, 0, 0, -1)

    def apply(t):
        nonlocal m
        x1, y1, x2, y2 = m
        m = (x1 * t[0] + x2 * t[1], y1 * t[0] + y2 * t[1], x1 * t[2] + x2 * t[3], y1 * t[2] + y2 * t[3])
    at = sx.kid(sym, "at") or ["at", 0, 0, 0]
    turns = int(round(sx.num(at[3]) / 90)) % 4 if len(at) > 3 else 0
    for _ in range(turns):
        apply((0, 1, -1, 0))  # counter-clockwise
    mir = sx.value(sym, "mirror")
    if mir == "x":
        apply((1, 0, 0, -1))
    elif mir == "y":
        apply((-1, 0, 0, 1))
    return m


def pin_points(sch, sym):
    """{pin number: (x, y, out_x, out_y, name)}: where each pin of a placed symbol connects, and which way is outwards."""
    defn = lib_def(sch, sx.value(sym, "lib_id"))
    if not defn:
        return {}
    at = sx.kid(sym, "at")
    X, Y = sx.num(at[1]), sx.num(at[2])
    x1, y1, x2, y2 = matrix(sym)
    out = {}
    for p in pins_of(defn, int(sx.num(sx.value(sym, "unit", 1))) or 1):
        a = math.radians(p["angle"])
        dx, dy = -round(math.cos(a)), -round(math.sin(a))
        out[p["number"]] = (round(X + x1 * p["x"] + y1 * p["y"], 4), round(Y + x2 * p["x"] + y2 * p["y"], 4),
                            x1 * dx + y1 * dy, x2 * dx + y2 * dy, p["name"])
    return out


def parts(sch):
    """[{ref, lib_id, value, footprint, datasheet, unit, power}] for one sheet."""
    out = []
    for s in placed(sch):
        ref = reference(s)
        lib_id = str(sx.value(s, "lib_id", ""))
        out.append({"ref": ref, "lib_id": lib_id, "value": sx.prop(s, "Value") or "", "footprint": sx.prop(s, "Footprint") or "",
                    "datasheet": sx.prop(s, "Datasheet") or "", "unit": int(sx.num(sx.value(s, "unit", 1))) or 1,
                    "power": lib_id.startswith("power:") or ref.startswith("#"), "uuid": str(sx.value(s, "uuid", ""))})
    return out


# ---------- the library: what symbols and footprints KiCad has

_lib_lock = threading.Lock()
_lib_cache = {}


def _db():
    db = sqlite3.connect(config.STATE / "kicad-library.db", timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS symbols USING fts5(lib_id, name, description, keywords, "
               "footprint UNINDEXED, datasheet UNINDEXED, filters UNINDEXED, pins UNINDEXED, units UNINDEXED, prefix UNINDEXED)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS footprints USING fts5(fp_id, name, description, tags, pads UNINDEXED)")
    return db


def _key(paths):
    parts = [str(symbol_dir()), str(footprint_dir())]
    for p in paths:
        try:
            parts.append(f"{p}:{os.stat(p).st_mtime_ns}")
        except OSError:
            pass
    return pj.sha("\n".join(parts).encode())


def _base_key():
    """KiCad's own libraries: slow to index, and they change only when KiCad is updated."""
    return _key([p for p in [*sym_libs().values(), *fp_libs().values()] if p.parent != extra_dir()])


def _extra_key():
    """The shared Libraries folder's: quick to index."""
    return _key([p for p in [*sym_libs().values(), *fp_libs().values()] if p.parent == extra_dir()])


def _meta(db, k):
    row = db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row[0] if row else None


def library_ready():
    try:
        with _db() as db:
            return _meta(db, "base") == _base_key() and _meta(db, "extra") == _extra_key()
    except sqlite3.Error:
        return False


def _lib_file(lib):
    p = sym_libs().get(lib) if re.fullmatch(r"[\w.+-]+", lib or "") else None
    if not p or not p.is_file():
        return None
    key = (str(p), p.stat().st_mtime)
    with _lib_lock:
        if key not in _lib_cache:
            if len(_lib_cache) > 6:
                _lib_cache.clear()
            _lib_cache[key] = sx.parse(p.read_text(encoding="utf-8"))
        return _lib_cache[key]


def _flatten(lib_node, name, seen=()):
    """A symbol from a library file, with what it takes from its parent ('extends') written out."""
    node = next((x for x in sx.kids(lib_node, "symbol") if x[1] == name), None)
    if node is None or name in seen:
        return None
    parent = sx.value(node, "extends")
    if not parent:
        return _copy(node)
    base = _flatten(lib_node, str(parent), (*seen, name))
    if base is None:
        return None
    out = [x for x in base if not (sx.head(x) == "property")]
    out[1] = Q(name)
    for i, x in enumerate(out):
        if sx.head(x) == "symbol" and str(x[1]).startswith(str(parent) + "_"):
            out[i] = [x[0], Q(name + str(x[1])[len(str(parent)):]), *x[2:]]
    props = [_copy(x) for x in sx.kids(base, "property")]
    for p in sx.kids(node, "property"):
        props = [x for x in props if x[1] != p[1]] + [_copy(p)]
    at = next(i for i, x in enumerate(out) if sx.head(x) == "symbol" and isinstance(x[1], str) and x[1] != name) \
        if any(sx.head(x) == "symbol" for x in out) else len(out)
    return out[:at] + props + out[at:]


def _copy(node):
    if isinstance(node, list):
        return [_copy(x) for x in node]
    return Q(node) if isinstance(node, Q) else node


def library_symbol(lib_id):
    """The full symbol for a schematic's lib_symbols: named 'Lib:Name'."""
    if ":" not in lib_id:
        return None
    lib, name = lib_id.split(":", 1)
    node = _lib_file(lib)
    if node is None:
        return None
    s = _flatten(node, name)
    if s is None:
        return None
    s[1] = Q(lib_id)
    return s


def _index_symbols(db, lib, p):
    db.execute("DELETE FROM symbols WHERE lib_id >= ? AND lib_id < ?", (lib + ":", lib + ";"))
    try:
        node = sx.parse(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for s in sx.kids(node, "symbol"):
        name = str(s[1])
        full = _flatten(node, name)
        if full is None:
            continue
        if sx.prop(full, "Reference") in ("#PWR", "#FLG") and lib != "power":
            continue
        seen, pins = set(), []
        for x in pins_of(full):
            if x["number"] not in seen:
                seen.add(x["number"])
                pins.append([x["number"], x["name"], x["type"]])
        db.execute("INSERT INTO symbols VALUES (?,?,?,?,?,?,?,?,?,?)", (
            f"{lib}:{name}", name.replace("_", " "), sx.prop(full, "Description") or sx.prop(full, "ki_description") or "",
            sx.prop(full, "ki_keywords") or "", sx.prop(full, "Footprint") or "", sx.prop(full, "Datasheet") or "",
            sx.prop(full, "ki_fp_filters") or "", json.dumps(pins[:300]), unit_count(full), sx.prop(full, "Reference") or ""))


def pads_of(text):
    """The pad numbers of a footprint (mechanical pads without a number are left out)."""
    return {x for x in re.findall(r'\(pad "([^"]*)"', text) if x}


def _index_footprints(db, lib, d):
    db.execute("DELETE FROM footprints WHERE fp_id >= ? AND fp_id < ?", (lib + ":", lib + ";"))
    for f in sorted(Path(d).glob("*.kicad_mod")):
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m1 = re.search(r'\(descr "((?:[^"\\]|\\.)*)"', t)
        m2 = re.search(r'\(tags "((?:[^"\\]|\\.)*)"', t)
        db.execute("INSERT INTO footprints VALUES (?,?,?,?,?)", (
            f"{lib}:{f.stem}", f.stem.replace("_", " "), m1.group(1) if m1 else "", m2.group(1) if m2 else "", len(pads_of(t))))


def build_library(progress=lambda *a: None, stop=lambda: False):
    """Indexes KiCad's symbols and footprints, and the shared Libraries folder's, so they can be searched. KiCad's own
    take a minute, and only when they changed; the shared ones take seconds."""
    syms, fps = sym_libs(), fp_libs()
    if not any(p.parent == symbol_dir() for p in syms.values()):
        raise Trouble("KiCad's symbol libraries were not found. Install KiCad with the installer's --kicad option.")
    try:
        with _db() as db:
            fresh = _meta(db, "base") != _base_key()
    except sqlite3.Error:
        fresh = True
    if not fresh:
        _index_extra(progress)
        return {"symbols": len(syms), "footprints": len(fps)}
    base = _base_key()
    with _db() as db:
        db.execute("DELETE FROM symbols")
        db.execute("DELETE FROM footprints")
        own = [(k, v) for k, v in syms.items() if v.parent != extra_dir()]
        for n, (lib, p) in enumerate(own, 1):
            if stop():
                raise Trouble("Stopped.")
            progress(f"Reading KiCad's symbol libraries ({n} of {len(own)})")
            _index_symbols(db, lib, p)
        own = [(k, v) for k, v in fps.items() if v.parent != extra_dir()]
        for n, (lib, d) in enumerate(own, 1):
            if stop():
                raise Trouble("Stopped.")
            if n % 10 == 1:
                progress(f"Reading KiCad's footprint libraries ({n} of {len(own)})")
            _index_footprints(db, lib, d)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('base', ?)", (base,))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('extras', '[]')")
    _index_extra(progress)
    return {"symbols": len(syms), "footprints": len(fps)}


def _index_extra(progress=lambda *a: None):
    """Indexes the shared Libraries folder again, and forgets libraries taken out of it."""
    progress("Reading the shared libraries")
    syms = {k: v for k, v in sym_libs().items() if v.parent == extra_dir()}
    fps = {k: v for k, v in fp_libs().items() if v.parent == extra_dir()}
    key = _extra_key()
    with _db() as db:
        try:
            old = json.loads(_meta(db, "extras") or "[]")
        except ValueError:
            old = []
        for lib in set(old) | set(syms) | set(fps):
            db.execute("DELETE FROM symbols WHERE lib_id >= ? AND lib_id < ?", (lib + ":", lib + ";"))
            db.execute("DELETE FROM footprints WHERE fp_id >= ? AND fp_id < ?", (lib + ":", lib + ";"))
        for lib, p in syms.items():
            _index_symbols(db, lib, p)
        for lib, d in fps.items():
            _index_footprints(db, lib, d)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('extras', ?)", (json.dumps(sorted(set(syms) | set(fps))),))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('extra', ?)", (key,))


def index_libs(libs=()):
    """After the shared libraries changed: indexes them again (in seconds), when KiCad's own are indexed already."""
    try:
        with _db() as db:
            if _meta(db, "base") != _base_key():
                return
    except sqlite3.Error:
        return
    _index_extra()


def _match(q):
    ws = re.findall(r"[\w.+-]+", q.lower())[:8]
    return " ".join('"' + w.replace('"', "") + '"*' for w in ws)


def search_symbols(q, n=20):
    m = _match(q)
    if not m:
        return []
    with _db() as db:
        rows = db.execute("SELECT lib_id, description, keywords, footprint, datasheet, filters, pins, units, prefix FROM symbols "
                          "WHERE symbols MATCH ? ORDER BY bm25(symbols, 10, 8, 2, 1) LIMIT ?", (m, n * 3)).fetchall()
    exact = q.strip().lower()
    rows.sort(key=lambda r: 0 if r[0].split(":", 1)[1].lower() == exact else 1)  # a part named exactly so comes first
    return [{"lib_id": r[0], "description": r[1], "keywords": r[2], "footprint": r[3], "datasheet": r[4], "filters": r[5],
             "pins": json.loads(r[6]), "units": r[7], "prefix": r[8]} for r in rows[:n]]


def symbol_info(lib_id):
    with _db() as db:
        r = db.execute("SELECT lib_id, description, keywords, footprint, datasheet, filters, pins, units, prefix FROM symbols "
                       "WHERE lib_id = ?", (lib_id,)).fetchone()
    return {"lib_id": r[0], "description": r[1], "keywords": r[2], "footprint": r[3], "datasheet": r[4], "filters": r[5],
            "pins": json.loads(r[6]), "units": r[7], "prefix": r[8]} if r else None


def search_footprints(q, n=20):
    m = _match(q)
    if not m:
        return []
    with _db() as db:
        rows = db.execute("SELECT fp_id, description, tags, pads FROM footprints WHERE footprints MATCH ? "
                          "ORDER BY bm25(footprints, 10, 8, 2, 1) LIMIT ?", (m, n)).fetchall()
    exact = q.strip().lower()
    rows.sort(key=lambda r: 0 if r[0].split(":", 1)[1].lower() == exact else 1)
    return [{"footprint": r[0], "description": r[1], "tags": r[2], "pads": r[3]} for r in rows]


def footprint_options(sym, n=4):
    """Footprints that fit a library symbol: its own, or the commonest that match its footprint filters."""
    if sym.get("footprint"):
        return [sym["footprint"]]
    pats = [p for p in (sym.get("filters") or "").split() if p.strip("*")][:6]
    if not pats:
        return []
    with _db() as db:
        names = [r[0] for r in db.execute("SELECT fp_id FROM footprints")]
    got = [x for x in names if any(fnmatch.fnmatchcase(x.split(":", 1)[1], p) for p in pats)]

    def rank(x):  # hand-solderable SMD sizes first, the rest after
        name = x.split(":", 1)[1]
        return (0 if "0805_2012Metric" in name else 1 if "0603_1608Metric" in name else 2 if "SMD" in x else 3,
                "HandSolder" in name, len(name))
    return sorted(got, key=rank)[:n]


def footprint_exists(fp_id):
    if ":" not in fp_id:
        return False
    lib, name = fp_id.split(":", 1)
    d = fp_libs().get(lib) if re.fullmatch(r"[\w.+-]+", lib) else None
    return bool(d) and "/" not in name and "\\" not in name and (d / (name + ".kicad_mod")).is_file()


def footprint_file(fp_id):
    if not footprint_exists(fp_id):
        return None
    lib, name = fp_id.split(":", 1)
    return fp_libs()[lib] / (name + ".kicad_mod")


def link_libraries(project):
    """Adds the shared Libraries folder's libraries to the KiCad project's own library tables, so KiCad finds the parts
    when the files are opened in it. Entries the owner made are kept."""
    f = files(project)
    if not f:
        return
    for table, libs, kind in (("sym-lib-table", sym_libs(), "sym_lib_table"), ("fp-lib-table", fp_libs(), "fp_lib_table")):
        mine = {k: v for k, v in libs.items() if v.parent == extra_dir()}
        if not mine:
            continue
        path = f["pro"].parent / table
        try:
            node = sx.parse(path.read_text(encoding="utf-8")) if path.is_file() else [kind, ["version", "7"]]
        except (OSError, ValueError):
            continue
        have = {str(sx.value(x, "name", "")) for x in sx.kids(node, "lib")}
        new = [["lib", ["name", Q(k)], ["type", Q("KiCad")], ["uri", Q("${KIPRJMOD}/../../" + EXTRA + "/" + v.name)],
                ["options", Q("")], ["descr", Q("Local AI: shared " + EXTRA + " folder")]] for k, v in mine.items() if k not in have]
        if new:
            config.atomic_write(path, sx.dump(node + new) + "\n", 0o660)


# ---------- connections: the netlist KiCad itself works out

def netlist(project):
    """{parts: [...], nets: [{name, nodes: [[ref, pin, function]]}]}, from kicad-cli. Kept until a sheet changes."""
    f = files(project)
    if not f or not f["sch"].exists():
        return {"parts": [], "nets": []}
    key = pj.sha(("2\n" + "\n".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in sheets(project))).encode())
    cache = pj.project_dir(project) / pj.META / "kicad-netlist.json"
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("key") == key:
            return d
    except (OSError, ValueError):
        pass
    tmp = pj.project_dir(project) / pj.META / f"netlist-{os.getpid()}.net"
    try:
        r = run(["sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(tmp), str(f["sch"])], 120)
        if r.returncode != 0 or not tmp.exists():
            raise Trouble("KiCad could not read the schematic: " + (r.stderr or r.stdout)[-300:])
        node = sx.parse(tmp.read_text(encoding="utf-8"))
    finally:
        tmp.unlink(missing_ok=True)
    comps = []
    for c in sx.kids(sx.kid(node, "components") or [], "comp"):
        ls = sx.kid(c, "libsource") or []
        comps.append({"ref": str(sx.value(c, "ref", "")), "value": str(sx.value(c, "value", "")),
                      "footprint": str(sx.value(c, "footprint", "")), "datasheet": str(sx.value(c, "datasheet", "")),
                      "description": str(sx.value(c, "description", "")),
                      "lib_id": f"{sx.value(ls, 'lib', '')}:{sx.value(ls, 'part', '')}",
                      "uuid": str((sx.value(c, "tstamps") or "").split()[0]) if sx.value(c, "tstamps") else "",
                      "sheet": str(sx.value(sx.kid(c, "sheetpath") or [], "tstamps", "/"))})
    nets, types = [], {}
    for n in sx.kids(sx.kid(node, "nets") or [], "net"):
        nodes = [[str(sx.value(x, "ref", "")), str(sx.value(x, "pin", "")), str(sx.value(x, "pinfunction", ""))]
                 for x in sx.kids(n, "node")]
        for x in sx.kids(n, "node"):
            types[f"{sx.value(x, 'ref', '')}:{sx.value(x, 'pin', '')}"] = str(sx.value(x, "pintype", ""))
        raw = str(sx.value(n, "name", ""))
        nets.append({"name": raw.lstrip("/"), "raw": raw, "nodes": nodes})
    d = {"key": key, "parts": comps, "nets": nets, "types": types}
    config.atomic_write(cache, json.dumps(d), 0o660)
    return d


# ---------- the board

def board_summary(project):
    f = files(project)
    if not f or not f["pcb"].exists():
        return None
    try:
        b = sx.parse(f["pcb"].read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"error": f"Could not read the board: {e}"}
    fps = []
    for fp in sx.kids(b, "footprint"):
        at = sx.kid(fp, "at") or ["at", 0, 0]
        fps.append({"ref": sx.prop(fp, "Reference") or "", "footprint": str(fp[1]) if len(fp) > 1 else "",
                    "value": sx.prop(fp, "Value") or "", "x": sx.num(at[1]), "y": sx.num(at[2]),
                    "angle": sx.num(at[3]) if len(at) > 3 else 0, "side": "back" if sx.value(fp, "layer") == "B.Cu" else "front"})
    xs, ys = [], []
    for g in b:
        if sx.head(g) in ("gr_line", "gr_rect", "gr_arc", "gr_poly", "gr_circle") and sx.value(g, "layer") == "Edge.Cuts":
            for k in ("start", "end", "mid", "center"):
                p = sx.kid(g, k)
                if p:
                    xs.append(sx.num(p[1]))
                    ys.append(sx.num(p[2]))
            for p in sx.kids(sx.kid(g, "pts") or [], "xy"):
                xs.append(sx.num(p[1]))
                ys.append(sx.num(p[2]))
    layers = [x for x in (sx.kid(b, "layers") or [])[1:] if isinstance(x, list) and len(x) > 2 and x[2] in ("signal", "power", "mixed", "jumper")]
    return {"footprints": fps, "tracks": len(sx.kids(b, "segment")) + len(sx.kids(b, "arc")), "vias": len(sx.kids(b, "via")),
            "zones": len(sx.kids(b, "zone")), "copper_layers": len(layers),
            "size": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)] if xs else None}


def update_board(project, progress=lambda *a: None):
    """Puts the schematic's parts and connections on the board, as KiCad's 'Update PCB from Schematic' does. Parts already
    on the board keep their place; new ones go beside the board; parts no longer in the schematic are taken off (not
    locked ones). Tracks are left as they are."""
    f = files(project)
    if not f or not f["sch"].exists():
        raise pj.Bad("Make the schematic first.")
    if not status()["board"]:
        raise Trouble("KiCad's Python (pcbnew) is not available, so the board cannot be made here.")
    busy = open_in_kicad(project)
    if f["pcb"].name in busy:
        raise pj.Bad("The board is open in KiCad. Close it there first, or KiCad will write over the change.")
    progress("Reading the schematic's connections")
    net = netlist(project)
    pads = {}
    for n in net["nets"]:
        for ref, pin, _ in n["nodes"]:
            pads.setdefault(ref, {})[pin] = n.get("raw", n["name"])
    link_libraries(project)
    spec = {"pcb": str(f["pcb"]), "footprints": str(footprint_dir()), "libs": {k: str(v) for k, v in fp_libs().items()}, "parts": [
        {"ref": c["ref"], "footprint": c["footprint"], "value": c["value"], "path": (c["sheet"].rstrip("/") + "/" + c["uuid"]),
         "fields": {"Datasheet": c["datasheet"] if c["datasheet"] != "~" else "", "Description": c.get("description", "")},
         "pads": pads.get(c["ref"], {})} for c in net["parts"] if not c["ref"].startswith("#")]}
    if f["pcb"].exists():
        pj.keep_version(project, f["pcb"].relative_to(pj.project_dir(project)).as_posix(), f["pcb"].read_bytes())
    job = pj.project_dir(project) / pj.META / f"board-{os.getpid()}.json"
    config.atomic_write(job, json.dumps(spec), 0o600)
    progress("Placing the parts on the board")
    try:
        r = subprocess.run([kpython(), str(HERE / "kicad_board.py"), str(job)], capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="replace", env={**os.environ, "HOME": os.environ.get("HOME", str(config.STATE))})
    except subprocess.TimeoutExpired:
        raise Trouble("KiCad took too long to make the board.")
    finally:
        job.unlink(missing_ok=True)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise Trouble("KiCad could not make the board. " + (r.stderr or r.stdout)[-400:])
    if out.get("error"):
        raise Trouble(out["error"])
    if os.name != "nt":
        os.chmod(f["pcb"], 0o660)
    return out


# ---------- checks and files for making it

def _checks_file(project):
    return pj.project_dir(project) / pj.META / "kicad-checks.json"


def checks(project):
    try:
        return json.loads(_checks_file(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _keep_check(project, what, d):
    c = checks(project)
    c[what] = d
    config.atomic_write(_checks_file(project), json.dumps(c, ensure_ascii=False), 0o660)


def _violations(items):
    out = []
    for v in items or []:
        out.append({"severity": v.get("severity", ""), "type": v.get("type", ""), "text": v.get("description", ""),
                    "where": [i.get("description", "") for i in v.get("items", [])][:6]})
    return out


def erc(project):
    f = files(project)
    if not f or not f["sch"].exists():
        raise pj.Bad("There is no schematic yet.")
    out = pj.project_dir(project) / pj.META / "erc.json"
    r = run(["sch", "erc", "--format", "json", "--severity-all", "--units", "mm", "-o", str(out), str(f["sch"])], 300)
    try:
        d = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Trouble("KiCad's schematic check did not finish. " + (r.stderr or r.stdout)[-300:])
    found = []
    for sh in d.get("sheets", []):
        found += _violations(sh.get("violations"))
    from . import circuit  # it reads the netlist through this module
    found = [{"severity": x["level"], "type": "circuit", "text": x["text"], "where": []}
             for x in circuit.check_schematic(project)] + found
    res = {"time": time.time(), "problems": found, "errors": sum(1 for x in found if x["severity"] == "error")}
    _keep_check(project, "erc", res)
    return res


def drc(project):
    f = files(project)
    if not f or not f["pcb"].exists():
        raise pj.Bad("There is no board yet.")
    out = pj.project_dir(project) / pj.META / "drc.json"
    args = ["pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", "-o", str(out)]
    if f["sch"].exists():
        args.append("--schematic-parity")
    r = run(args + [str(f["pcb"])], 600)
    try:
        d = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Trouble("KiCad's board check did not finish. " + (r.stderr or r.stdout)[-300:])
    found = _violations(d.get("violations"))
    parity = _violations(d.get("schematic_parity"))
    res = {"time": time.time(), "problems": found, "parity": parity, "unrouted": len(d.get("unconnected_items") or []),
           "errors": sum(1 for x in found + parity if x["severity"] == "error")}
    _keep_check(project, "drc", res)
    return res


def outputs(project, progress=lambda *a: None):
    """Files for ordering and building it, in kicad/out: schematic PDF, BOM, netlist, and for a board the Gerbers and drill
    files (one zip), the placement file and a picture."""
    f = files(project)
    if not f or not f["sch"].exists():
        raise pj.Bad("There is no schematic yet.")
    out = f["pro"].parent / "out"
    out.mkdir(exist_ok=True)
    name, made, failed = f["pro"].stem, [], []

    def go(label, args, path):
        progress(f"Making {label}")
        r = run(args, 300)
        if r.returncode == 0 and Path(path).exists():
            made.append(Path(path).relative_to(pj.project_dir(project)).as_posix())
        else:
            failed.append(f"{label}: " + ((r.stderr or r.stdout).strip().splitlines() or ["failed"])[-1][:200])
    go("the schematic PDF", ["sch", "export", "pdf", "-o", str(out / f"{name}-schematic.pdf"), str(f["sch"])], out / f"{name}-schematic.pdf")
    go("the BOM", ["sch", "export", "bom", "-o", str(out / f"{name}-bom.csv"), "--fields",
                   "Reference,Value,Footprint,${QUANTITY},Datasheet", "--labels", "Reference,Value,Footprint,Qty,Datasheet",
                   "--group-by", "Value,Footprint", "--ref-range-delimiter", "", "--exclude-dnp", str(f["sch"])], out / f"{name}-bom.csv")
    go("the netlist", ["sch", "export", "netlist", "-o", str(out / f"{name}.net"), str(f["sch"])], out / f"{name}.net")
    if f["pcb"].exists():
        g = out / "gerbers"
        shutil.rmtree(g, ignore_errors=True)
        g.mkdir()
        go("the Gerber files", ["pcb", "export", "gerbers", "-o", str(g) + os.sep, str(f["pcb"])], g)
        go("the drill files", ["pcb", "export", "drill", "-o", str(g) + os.sep, str(f["pcb"])], g)
        made[:] = [x for x in made if not x.endswith("/gerbers")]
        zipped = out / f"{name}-gerbers.zip"
        found = sorted(p for p in g.iterdir() if p.is_file())
        if found:
            with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as z:
                for p in found:
                    z.write(p, p.name)
            made.append(zipped.relative_to(pj.project_dir(project)).as_posix())
        shutil.rmtree(g, ignore_errors=True)  # they are all in the zip
        go("the placement file", ["pcb", "export", "pos", "-o", str(out / f"{name}-positions.csv"), "--format", "csv",
                                  "--units", "mm", "--side", "both", str(f["pcb"])], out / f"{name}-positions.csv")
        go("a picture of the board", ["pcb", "render", "-o", str(out / f"{name}-board.png"), "--quality", "basic",
                                      "--width", "1200", "--height", "900", str(f["pcb"])], out / f"{name}-board.png")
    return {"made": made, "failed": failed}


def preview(project):
    """The schematic as SVG pictures, one per sheet: [(name, bytes)]."""
    f = files(project)
    if not f or not f["sch"].exists():
        raise pj.Bad("There is no schematic yet.")
    d = pj.project_dir(project) / pj.META / "preview"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    r = run(["sch", "export", "svg", "-o", str(d), "--exclude-drawing-sheet", str(f["sch"])], 180)
    got = sorted(d.glob("*.svg"))
    if not got:
        raise Trouble("KiCad could not draw the schematic. " + (r.stderr or r.stdout)[-300:])
    out = []
    for p in got:  # cut each picture to what is drawn, not the whole sheet of paper
        data = p.read_bytes()
        sheet = f["pro"].parent / (p.stem + ".kicad_sch")
        try:
            box = _bbox(read_sch(sheet)) if sheet.is_file() else None
        except Trouble:
            box = None
        if box:
            x0, y0, x1, y1 = box[0] - 25, box[1] - 20, box[2] + 25, box[3] + 20
            data = re.sub(rb'width="[\d.]+mm" height="[\d.]+mm" viewBox="[\d. -]+"',
                          f'width="{x1 - x0:.2f}mm" height="{y1 - y0:.2f}mm" viewBox="{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f}"'.encode(),
                          data, count=1)
        out.append((p.stem, data))
    return out


# ---------- what changed by hand since the AI last looked

def snapshot(project):
    net = netlist(project)
    b = board_summary(project) or {}
    return {"parts": {c["ref"]: [c["value"], c["footprint"], c["lib_id"]] for c in net["parts"]},
            "nets": {n["name"]: sorted(f"{r}:{p}" for r, p, _ in n["nodes"]) for n in net["nets"]
                     if not n["name"].startswith(("unconnected-", "Net-("))},
            "board": {x["ref"]: [round(x["x"], 2), round(x["y"], 2), x["angle"], x["side"]] for x in b.get("footprints", [])},
            "tracks": b.get("tracks", 0), "size": b.get("size")}


def _seen_file(project):
    return pj.project_dir(project) / pj.META / "kicad-seen.json"


def mark_seen(project):
    config.atomic_write(_seen_file(project), json.dumps(snapshot(project)), 0o660)


def changes(project):
    """Plain lines: what is different from when the AI last worked on the KiCad files."""
    if not files(project):
        return []
    try:
        old = json.loads(_seen_file(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    new = snapshot(project)
    out = []
    for ref in sorted(set(new["parts"]) - set(old["parts"])):
        out.append(f"{ref} added ({new['parts'][ref][0]}, {new['parts'][ref][2]})")
    for ref in sorted(set(old["parts"]) - set(new["parts"])):
        out.append(f"{ref} removed ({old['parts'][ref][0]})")
    for ref in sorted(set(old["parts"]) & set(new["parts"])):
        for i, what in ((0, "value"), (1, "footprint"), (2, "symbol")):
            if old["parts"][ref][i] != new["parts"][ref][i]:
                out.append(f"{ref} {what}: {old['parts'][ref][i] or '(none)'} → {new['parts'][ref][i] or '(none)'}")
    for n in sorted(set(new["nets"]) | set(old["nets"])):
        a, b = set(old["nets"].get(n, [])), set(new["nets"].get(n, []))
        if a == b:
            continue
        if not a:
            out.append(f"net {n} added: " + ", ".join(sorted(b))[:300])
        elif not b:
            out.append(f"net {n} removed")
        else:
            out.append(f"net {n}: " + ", ".join([f"+{x}" for x in sorted(b - a)] + [f"-{x}" for x in sorted(a - b)])[:300])
    moved = [r for r in set(old["board"]) & set(new["board"]) if old["board"][r] != new["board"][r]]
    if moved:
        out.append("moved on the board: " + ", ".join(sorted(moved))[:300])
    for r in sorted(set(new["board"]) - set(old["board"])):
        out.append(f"{r} put on the board")
    if new["tracks"] != old["tracks"]:
        out.append(f"tracks on the board: {old['tracks']} → {new['tracks']}")
    if new["size"] != old["size"]:
        out.append(f"board size: {old['size']} → {new['size']} mm")
    return out[:60]


# ---------- what the AI is shown

def summary(project, full=False):
    """The schematic, its nets and the board in plain text, for the model."""
    f = files(project)
    if not f:
        return ""
    net = netlist(project)
    t = f"KiCad project {f['pro'].name}.\nParts:\n"
    for c in net["parts"]:
        if not c["ref"].startswith("#"):
            t += f"- {c['ref']}: {c['value']} ({c['lib_id']}, footprint {c['footprint'] or 'none'})\n"
    t += "Nets:\n"
    for n in net["nets"]:
        if len(n["nodes"]) > 1 or full:
            t += f"- {n['name']}: " + ", ".join(f"{r}:{p}" + (f"({fn})" if fn and full else "") for r, p, fn in n["nodes"]) + "\n"
    b = board_summary(project)
    if b and not b.get("error"):
        t += (f"Board: {len(b['footprints'])} footprints, {b['tracks']} tracks, {b['vias']} vias, {b['copper_layers']} copper layers"
              + (f", {b['size'][0]} × {b['size'][1]} mm" if b["size"] else ", no outline yet") + ".\n")
    c = checks(project)
    for what, label in (("erc", "Schematic check"), ("drc", "Board check")):
        if c.get(what):
            probs = c[what]["problems"] + c[what].get("parity", [])
            t += f"{label}: {len(probs)} problems" + (f", {c[what].get('unrouted', 0)} connections not routed" if what == "drc" else "") + ".\n"
            t += "".join(f"- {p['severity']}: {p['text']} ({'; '.join(p['where'])})\n" for p in probs[:15])
    ch = changes(project)
    if ch:
        t += "Changed by hand in KiCad since the AI last worked on it:\n" + "".join(f"- {x}\n" for x in ch)
    return t


# ---------- changing a schematic: the AI's changes are applied here, by code

def _bbox(sch):
    xs, ys = [], []
    for x in sch:
        h = sx.head(x)
        if h in ("symbol", "label", "global_label", "junction", "no_connect", "text") and sx.kid(x, "at"):
            at = sx.kid(x, "at")
            xs.append(sx.num(at[1]))
            ys.append(sx.num(at[2]))
        elif h == "wire":
            for p in sx.kids(sx.kid(x, "pts") or [], "xy"):
                xs.append(sx.num(p[1]))
                ys.append(sx.num(p[2]))
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _body(defn, unit):
    """The size of a symbol's drawing (with its pins), in mm: (left, top, right, bottom) around its anchor."""
    xs, ys = [0.0], [0.0]
    base = str(defn[1]).split(":", 1)[-1]
    for sub in sx.kids(defn, "symbol"):
        m = re.fullmatch(re.escape(base) + r"_(\d+)_(\d+)", str(sub[1]))
        if not m or int(m.group(1)) not in (0, unit) or m.group(2) == "2":
            continue
        for g in sub:
            for k in ("start", "end", "at", "center"):
                p = sx.kid(g, k) if isinstance(g, list) else None
                if p and len(p) > 2:
                    xs.append(sx.num(p[1]))
                    ys.append(-sx.num(p[2]))
            for p in sx.kids(sx.kid(g, "pts") or [], "xy") if isinstance(g, list) else []:
                xs.append(sx.num(p[1]))
                ys.append(-sx.num(p[2]))
    return min(xs), min(ys), max(xs), max(ys)


def _snap(v):
    return round(round(v / GRID) * GRID, 4)


class Sheet:
    """One schematic, changed in memory; save() writes it."""

    def __init__(self, project, path=None):
        self.project = project
        f = files(project)
        if not f:
            raise pj.Bad("Start a KiCad project first.")
        self.path = Path(path) if path else f["sch"]
        self.node = read_sch(self.path)
        self.done, self.problems = [], []
        self._row = None

    # finding
    def symbols(self, ref):
        return [s for s in placed(self.node) if reference(s) == ref]

    def refs(self):
        return {reference(s) for s in placed(self.node)}

    def pin(self, ref, pin):
        """(symbol, number, point) for 'U1' and '3' or a pin name."""
        want = str(pin).strip()
        for s in self.symbols(ref):
            pts = pin_points(self.node, s)
            if want in pts:
                return s, want, pts[want]
        for s in self.symbols(ref):
            for n, pt in pin_points(self.node, s).items():
                if pt[4] and pt[4].lower() == plain(want).lower():
                    return s, n, pt
        return None

    # adding a part
    def _place(self, defn, unit):
        l, t, r, b = _body(defn, unit)
        w, h = r - l + 25, b - t + 20
        if self._row is None:
            box = _bbox(self.node)
            self._row = [25.4, (box[3] + 25.4) if box else 40.0, 0.0]
        x, y, tall = self._row
        if x + w > 270:
            x, y, tall = 25.4, y + tall, 0.0
        self._row = [x + w, y, max(tall, h)]
        return _snap(x - l + 12), _snap(y - t + 10)

    def add(self, lib_id, value="", footprint="", ref=None, datasheet=""):
        defn = lib_def(self.node, lib_id)
        if defn is None:
            defn = library_symbol(lib_id)
            if defn is None:
                self.problems.append(f"There is no symbol {lib_id} in KiCad's libraries.")
                return None
            sx.kid(self.node, "lib_symbols").append(defn)
        prefix = (sx.prop(defn, "Reference") or "U").rstrip("?")
        refs = self.refs()
        if not ref or ref in refs or not re.fullmatch(r"[A-Za-z#_]+\d+", ref):
            n = 1
            while f"{prefix}{n}" in refs:
                n += 1
            ref = f"{prefix}{n}"
        if footprint and not footprint_exists(footprint):
            self.problems.append(f"{ref}: there is no footprint {footprint}; it was left empty.")
            footprint = ""
        footprint = footprint or sx.prop(defn, "Footprint") or ""
        for unit in range(1, unit_count(defn) + 1):
            x, y = self._place(defn, unit)
            sym = ["symbol", ["lib_id", Q(lib_id)], ["at", sx.fmt(x), sx.fmt(y), "0"], ["unit", str(unit)],
                   ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", Q(str(uuid.uuid4()))]]
            want = {"Reference": ref, "Value": value or sx.prop(defn, "Value") or "", "Footprint": footprint,
                    "Datasheet": datasheet or sx.prop(defn, "Datasheet") or ""}
            for p in sx.kids(defn, "property"):
                if str(p[1]).startswith("ki_"):
                    continue
                q = _copy(p)
                if str(p[1]) in want:
                    q[2] = Q(want[str(p[1])])
                at = sx.kid(q, "at")
                if at:
                    at[1], at[2] = sx.fmt(x + sx.num(at[1])), sx.fmt(y - sx.num(at[2]))
                sym.append(q)
            for p in pins_of(defn, unit):
                sym.append(["pin", Q(p["number"]), ["uuid", Q(str(uuid.uuid4()))]])
            sym.append(["instances", ["project", Q(project_name(self.project)),
                                      ["path", Q("/" + root_uuid(self.node)), ["reference", Q(ref)], ["unit", str(unit)]]]])
            self._insert(sym)
        self.done.append(f"added {ref} ({value or lib_id})")
        return ref

    def _insert(self, item):
        at = next((i for i, x in enumerate(self.node) if sx.head(x) in ("sheet_instances", "embedded_fonts")), len(self.node))
        self.node.insert(at, item)

    # connecting
    def _labels_at(self, x, y):
        return [i for i in self.node if sx.head(i) in ("label", "global_label") and sx.kid(i, "at")
                and abs(sx.num(sx.kid(i, "at")[1]) - x) < 0.01 and abs(sx.num(sx.kid(i, "at")[2]) - y) < 0.01]

    def _stubs_from(self, x, y):
        """Our short wires that start at a pin point, with the label at their far end."""
        out = []
        for w in [i for i in self.node if sx.head(i) == "wire"]:
            pts = [(sx.num(p[1]), sx.num(p[2])) for p in sx.kids(sx.kid(w, "pts") or [], "xy")]
            if len(pts) == 2 and any(abs(a - x) < 0.01 and abs(b - y) < 0.01 for a, b in pts):
                far = pts[1] if abs(pts[0][0] - x) < 0.01 and abs(pts[0][1] - y) < 0.01 else pts[0]
                labels = self._labels_at(*far)
                if labels and abs(math.dist(pts[0], pts[1]) - STUB) < 0.01:
                    out.append((w, labels))
        return out

    def connect(self, ref, pin, net):
        net = re.sub(r"[\s{}]+", "_", str(net).strip())[:60]
        if not net:
            return False
        got = self.pin(ref, pin)
        if not got:
            self.problems.append(f"{ref} has no pin {pin}.")
            return False
        sym, number, (x, y, dx, dy, _) = got
        for w, labels in self._stubs_from(x, y):  # it was on another net: that label goes
            if any(str(l[1]) == net for l in labels):
                return True
            for l in labels:
                self.node.remove(l)
            self.node.remove(w)
        ex, ey = round(x + dx * STUB, 4), round(y + dy * STUB, 4)
        self._insert(["wire", ["pts", ["xy", sx.fmt(x), sx.fmt(y)], ["xy", sx.fmt(ex), sx.fmt(ey)]],
                      ["stroke", ["width", "0"], ["type", "default"]], ["uuid", Q(str(uuid.uuid4()))]])
        angle, just = (0, "left") if dx > 0.5 else (180, "right") if dx < -0.5 else (90, "left") if dy < -0.5 else (270, "right")
        self._insert(["label", Q(net), ["at", sx.fmt(ex), sx.fmt(ey), str(angle)],
                      ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", just, "bottom"]], ["uuid", Q(str(uuid.uuid4()))]])
        self.done.append(f"{ref} pin {number} → {net}")
        return True

    def disconnect(self, ref, pin):
        got = self.pin(ref, pin)
        if not got:
            self.problems.append(f"{ref} has no pin {pin}.")
            return
        x, y = got[2][0], got[2][1]
        found = self._stubs_from(x, y)
        for w, labels in found:
            for l in labels:
                self.node.remove(l)
            self.node.remove(w)
        if found:
            self.done.append(f"{ref} pin {got[1]} disconnected")
        else:
            self.problems.append(f"{ref} pin {got[1]} is not on a net label the AI made; change it in KiCad.")

    def remove(self, ref):
        syms = self.symbols(ref)
        if not syms:
            self.problems.append(f"There is no {ref}.")
            return
        for s in syms:
            for x, y, *_ in pin_points(self.node, s).values():
                for w, labels in self._stubs_from(x, y):
                    for l in labels:
                        self.node.remove(l)
                    self.node.remove(w)
            self.node.remove(s)
        self.done.append(f"removed {ref}")

    def set(self, ref, field, text):
        names = {"value": "Value", "footprint": "Footprint", "datasheet": "Datasheet", "part number": "MPN", "mpn": "MPN",
                 "manufacturer": "Manufacturer"}
        name = names.get(str(field).lower())
        syms = self.symbols(ref)
        if not syms or not name:
            self.problems.append(f"Cannot set {field} of {ref}.")
            return
        if name == "Footprint" and text and not footprint_exists(text):
            self.problems.append(f"{ref}: there is no footprint {text}.")
            return
        for s in syms:
            if not sx.set_prop(s, name, text):
                at = sx.kid(s, "at")
                s.insert(next(i for i, x in enumerate(s) if sx.head(x) == "pin") if any(sx.head(x) == "pin" for x in s) else len(s),
                         ["property", Q(name), Q(text), ["at", at[1], at[2], "0"],
                          ["effects", ["font", ["size", "1.27", "1.27"]], ["hide", "yes"]]])
        self.done.append(f"{ref} {field} = {text}")

    def save(self):
        if self.path.name in open_in_kicad(self.project):
            raise pj.Bad(f"{self.path.name} is open in KiCad. Close it there first, or KiCad will write over the change.")
        write_sch(self.project, self.path, self.node)


def apply(project, steps):
    """Carries out a list of changes: {do: add|connect|disconnect|remove|set, ...}. Returns {done, problems}."""
    s = Sheet(project)
    new = {}  # the AI's own names for parts it adds ("U1") → the reference they got
    for st in steps[:400]:
        if not isinstance(st, dict):
            continue
        do = st.get("do")
        ref = new.get(str(st.get("ref", "")), str(st.get("ref", "")))
        if do == "add":
            got = s.add(str(st.get("lib_id", "")), str(st.get("value", "")), str(st.get("footprint", "")), ref or None)
            if got:
                new[ref] = got
        elif do == "connect":
            for p in st.get("pins") or []:
                r, _, pin = str(p).partition(":")
                s.connect(new.get(r, r), pin, st.get("net", ""))
        elif do == "disconnect":
            s.disconnect(ref, str(st.get("pin", "")))
        elif do == "remove":
            s.remove(ref)
        elif do == "set":
            s.set(ref, str(st.get("field", "")), str(st.get("to", "")))
    if s.done:
        s.save()
        link_libraries(project)
    return {"done": s.done, "problems": s.problems}


def undo(project):
    """Puts back the schematic from before the last change."""
    f = files(project)
    rel = f["sch"].relative_to(pj.project_dir(project)).as_posix()
    d = pj.project_dir(project) / pj.META / "versions" / rel.replace("/", "~")
    old = sorted(d.iterdir()) if d.is_dir() else []
    if not old:
        raise pj.Bad("There is no earlier version of the schematic.")
    if f["sch"].name in open_in_kicad(project):
        raise pj.Bad("The schematic is open in KiCad. Close it there first.")
    data = old[-1].read_bytes()
    config.atomic_write(f["sch"], data.decode("utf-8"), 0o660)
    old[-1].unlink()
    return {"ok": True}
