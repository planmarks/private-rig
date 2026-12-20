"""Parts that are not in KiCad's own library, kept in the shared Libraries folder next to the projects.

Three ways in:
- Local_Imported: a zip the owner downloaded (SnapMagic/SnapEDA, Ultra Librarian, Mouser/SamacSys and others).
- Local_LCSC: a part by its LCSC number, from EasyEDA's library. The online check helper fetches the data (Engineering
  has no internet); the converter (easyeda2kicad) turns it into KiCad files here.
- Local_AI: a symbol the AI draws from the checked pins of a datasheet on the shelf, with one of KiCad's own footprints.

KiCad itself loads every library file after a change; a file it cannot load is put back. Every part is checked: its pins
against its footprint's pads, and against the datasheet's pins when the shelf has the datasheet.
"""
import io
import json
import math
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import httpx

from app import config

from . import datasheets as ds
from . import kicad as kc
from . import projects as pj
from . import sexpr as sx
from .brain import ENGINEER, Trouble, _json
from .sexpr import Q

SOURCES = {"Local_Imported": "Imported from a download", "Local_LCSC": "From LCSC (EasyEDA's library)",
           "Local_AI": "Drawn by the AI from a datasheet"}
MODEL_URI = "${KIPRJMOD}/../../" + kc.EXTRA + "/{lib}.3dshapes/{name}"
LIB_HEAD = ["kicad_symbol_lib", ["version", "20251024"], ["generator", Q("local_ai")], ["generator_version", Q("10.0")]]
PIN_TYPES = ["input", "output", "bidirectional", "tri_state", "passive", "power_in", "power_out", "open_collector",
             "open_emitter", "no_connect", "unspecified"]
_lock = threading.RLock()


def _registry_file():
    return config.STATE / "kicad-parts.json"


def registry():
    try:
        d = json.loads(_registry_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _register(lib_id, **info):
    with _lock:
        d = registry()
        d[lib_id] = {**d.get(lib_id, {}), **info, "time": time.time()}
        config.atomic_write(_registry_file(), json.dumps(d, ensure_ascii=False), 0o660)


def _safe(name, fallback="part"):
    return re.sub(r"[^\w.+-]+", "_", str(name or "")).strip("_.")[:60] or fallback


# ---------- writing into the shared libraries

def _sym_path(lib):
    return kc.extra_dir() / f"{lib}.kicad_sym"


def _fp_dir(lib):
    return kc.extra_dir() / f"{lib}.pretty"


def _upgrade(kind, src, out=None):
    """kicad-cli loads and saves a library (or converts an old one). Returns the error, or ''."""
    r = kc.run([kind, "upgrade", "--force", str(src)] + (["-o", str(out)] if out else []), 120)
    return "" if r.returncode == 0 else (r.stderr or r.stdout or "KiCad could not read it.")[-300:]


def _put(sym, name, text):
    """Sets a symbol's field, adding it (hidden) when it has none."""
    if sx.set_prop(sym, name, text) is None:
        at = max([i for i, x in enumerate(sym) if sx.head(x) == "property"] or [1]) + 1
        sym.insert(at, ["property", Q(name), Q(text), ["at", "0", "0", "0"], ["effects", ["font", ["size", "1.27", "1.27"]], ["hide", "yes"]]])


def _rename_symbol(node, new):
    old = str(node[1])
    node[1] = Q(new)
    for x in sx.kids(node, "symbol"):
        if str(x[1]).startswith(old + "_"):
            x[1] = Q(new + str(x[1])[len(old):])
    return node


def add_symbols(lib, symbols):
    """Adds flat symbols ([symbol nodes]) to a shared library under names not taken yet. Returns their lib_ids.
    The library is checked by KiCad; if KiCad cannot load it, it is put back and nothing is added."""
    if not symbols:
        return []
    kc.extra_dir().mkdir(parents=True, exist_ok=True)
    path = _sym_path(lib)
    with _lock:
        old = path.read_bytes() if path.is_file() else None
        node = sx.parse(old.decode("utf-8")) if old else [*LIB_HEAD]
        taken = {str(x[1]) for x in sx.kids(node, "symbol")}
        ids = []
        for s in symbols:
            name, n = _safe(str(s[1])), 2
            while name in taken:
                name, n = f"{_safe(str(s[1]))}_{n}", n + 1
            taken.add(name)
            node.append(_rename_symbol(s, name))
            ids.append(f"{lib}:{name}")
        config.atomic_write(path, sx.dump(node) + "\n", 0o660)
        err = _upgrade("sym", path)
        if err:
            if old is None:
                path.unlink(missing_ok=True)
            else:
                config.atomic_write(path, old.decode("utf-8"), 0o660)
            raise Trouble("KiCad could not load the new symbol, so it was not added. " + err)
    return ids


def _fp_name(text):
    m = re.search(r'^\s*\((?:footprint|module)\s+("(?:[^"\\]|\\.)*"|[^\s()]+)', text)
    return m.group(1).strip('"') if m else ""


def add_footprint(lib, text, name):
    """Adds a footprint (.kicad_mod text) to a shared library under a name not taken yet (the same footprint again
    keeps its name). Returns the footprint's id."""
    d = _fp_dir(lib)
    d.mkdir(parents=True, exist_ok=True)
    base = _safe(name, "footprint")
    with _lock:
        new, n = base, 2
        while (d / f"{new}.kicad_mod").exists():
            if _same_fp(d / f"{new}.kicad_mod", text, new):
                return f"{lib}:{new}"
            new, n = f"{base}_{n}", n + 1
        body = re.sub(r'^(\s*\((?:footprint|module)\s+)("(?:[^"\\]|\\.)*"|[^\s()]+)', lambda m: m.group(1) + json.dumps(new),
                      text, count=1)
        with tempfile.TemporaryDirectory(dir=config.STATE) as t:
            src = Path(t) / "in.pretty"
            src.mkdir()
            (src / f"{new}.kicad_mod").write_text(body, encoding="utf-8")
            err = _upgrade("fp", src, Path(t) / "out.pretty")
            out = Path(t) / "out.pretty" / f"{new}.kicad_mod"
            if err or not out.is_file():
                raise Trouble("KiCad could not load the footprint, so it was not added. " + err)
            config.atomic_write(d / f"{new}.kicad_mod", out.read_text(encoding="utf-8"), 0o660)
    return f"{lib}:{new}"


def _same_fp(path, text, name):
    try:
        a = re.sub(r"\(tedit [^)]*\)|\(uuid [^)]*\)|\s+", "", path.read_text(encoding="utf-8"))
        b = re.sub(r"\(tedit [^)]*\)|\(uuid [^)]*\)|\s+", "", text)
        return re.sub(r'^\((?:footprint|module)"?[^\s"()]*"?', "", a) == re.sub(r'^\((?:footprint|module)"?[^\s"()]*"?', "", b)
    except OSError:
        return False


def _finish(lib_ids, source, **info):
    kc.index_libs([lib for lib in {x.split(":")[0] for x in lib_ids}])
    out = []
    for i in lib_ids:
        c = check_part(i)
        _register(i, source=source, check=c, **info)
        out.append({"lib_id": i, **c})
    return out


# ---------- the check: pins against pads, and against the datasheet

def _norm(name):
    return re.sub(r"[^A-Z0-9]", "", kc.plain(str(name)).upper())


def _natural(x):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", x)]


def sheet_for(defn):
    """The shelf datasheet for a symbol's part, with its checked facts: (path, facts) or (None, None)."""
    names = [str(defn[1]).split(":", 1)[-1], sx.prop(defn, "Value") or "", sx.prop(defn, "MPN") or ""]
    names = [w for n in names for w in ds.PART.findall(n.upper())]
    have = ds.files()
    for rel, x in ds._index().items():
        if rel in have and any(ds.same_part(a, b) for a in names for b in x.get("names", [])):
            f = ds.facts_of(x.get("hash"))
            if f and f.get("pins"):
                return ds.FOLDER + "/" + rel, f
    return None, None


def check_part(lib_id):
    """{ok, problems: [...], datasheet}: the symbol's pins against its footprint's pads, and against the datasheet."""
    defn = kc.library_symbol(lib_id)
    if defn is None:
        return {"ok": False, "problems": ["The symbol is not in the library any more."], "datasheet": ""}
    pins = {}
    for p in kc.pins_of(defn):
        pins.setdefault(p["number"], p["name"])
    problems = []
    fp = sx.prop(defn, "Footprint") or ""
    if not fp:
        problems.append("It has no footprint yet: choose one before the board is made.")
    elif not kc.footprint_exists(fp):
        problems.append(f"Its footprint {fp} is not in any library.")
    else:
        pads = kc.pads_of(kc.footprint_file(fp).read_text(encoding="utf-8", errors="replace"))
        for n in sorted(set(pins) - pads, key=_natural):
            problems.append(f"Pin {n} ({pins[n]}) has no pad on the footprint {fp}.")
        for n in sorted(pads - set(pins), key=_natural):
            problems.append(f"Pad {n} of the footprint has no pin. If it is an exposed pad, the datasheet says where it "
                            "connects (usually GND): connect it on the board.")
    path, f = sheet_for(defn)
    if f:
        for p in f["pins"]:
            n = str(p["pin"]).strip()
            if n not in pins:
                problems.append(f"The datasheet has pin {n} ({p['name']}), the symbol has no pin {n}.")
            elif _norm(p["name"]) and _norm(pins[n]) and not (_norm(p["name"]) in _norm(pins[n]) or _norm(pins[n]) in _norm(p["name"])):
                problems.append(f"Pin {n} is {p['name']} in the datasheet but {pins[n]} in the symbol.")
    return {"ok": not problems, "problems": problems[:30], "datasheet": path or ""}


# ---------- 3: a zip downloaded by the owner

MAX_ZIP = 300_000_000


def _read_zip(data, depth=0):
    """The library files in a zip, by kind: {sym: [(name, bytes)], lib, mod, model}. Nothing is unpacked to disk by its
    own name, so a zip cannot write anywhere."""
    out = {"sym": [], "lib": [], "mod": [], "model": []}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise pj.Bad("That is not a zip file.")
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > 3000 or sum(i.file_size for i in infos) > MAX_ZIP:
        raise pj.Bad("That zip is too big to be a part's library files.")
    for i in infos:
        name = i.filename.replace("\\", "/").rsplit("/", 1)[-1]
        low = name.lower()
        kind = "sym" if low.endswith(".kicad_sym") else "lib" if low.endswith(".lib") else "mod" if low.endswith(".kicad_mod") \
            else "model" if low.endswith((".step", ".stp", ".wrl")) else "zip" if low.endswith(".zip") and depth == 0 else ""
        if not kind or i.file_size > 80_000_000:
            continue
        b = z.read(i)
        if kind == "zip":
            for k, v in _read_zip(b, 1).items():
                out[k] += v
        elif kind != "lib" or b.lstrip().startswith(b"EESchema-LIBRARY"):
            out[kind].append((name, b))
    return out


def import_zip(data, label="download", progress=lambda *a: None):
    """Adds the symbols, footprints and 3D models in a downloaded zip to Local_Imported. Returns the parts added."""
    kc.need()
    got = _read_zip(data)
    if not got["sym"] and not got["lib"] and not got["mod"]:
        raise pj.Bad("No KiCad files were found in that zip. Download the KiCad version of the part (on SnapMagic, Ultra "
                     "Librarian or Mouser, pick KiCad as the format).")
    lib = "Local_Imported"
    models = {n.lower(): b for n, b in got["model"]}
    fp_map, fps, problems = {}, [], []
    for name, b in got["mod"]:
        progress(f"Adding the footprint {name}")
        text = b.decode("utf-8", "replace")
        old = _fp_name(text) or name[:-10]
        text = _models(text, models, lib)
        try:
            new = add_footprint(lib, text, old)
            fp_map[old] = new
            fps.append(new)
        except Trouble as e:
            problems.append(f"{name}: {e}")
    syms = []
    with tempfile.TemporaryDirectory(dir=config.STATE) as t:
        for n, (name, b) in enumerate(got["sym"] + got["lib"]):
            progress(f"Reading the symbols in {name}")
            src = Path(t) / f"in{n}{'.lib' if name.lower().endswith('.lib') else '.kicad_sym'}"
            src.write_bytes(b)
            out = Path(t) / f"out{n}.kicad_sym"
            err = _upgrade("sym", src, out)
            if err or not out.is_file():
                problems.append(f"{name}: KiCad could not read it. {err}")
                continue
            node = sx.parse(out.read_text(encoding="utf-8"))
            for s in sx.kids(node, "symbol"):
                flat = kc._flatten(node, str(s[1]))
                if flat is None or (sx.prop(flat, "Reference") or "").startswith("#"):
                    continue
                fp = sx.prop(flat, "Footprint") or ""
                short = fp.split(":", 1)[-1]
                if short in fp_map:
                    _put(flat, "Footprint", fp_map[short])
                elif fp and not kc.footprint_exists(fp):
                    _put(flat, "Footprint", fp_map[next(iter(fp_map))] if len(fp_map) == 1 else "")
                elif not fp and len(fp_map) == 1:
                    _put(flat, "Footprint", next(iter(fp_map.values())))
                syms.append(flat)
    ids = add_symbols(lib, syms[:50]) if syms else []
    parts = _finish(ids, "import", file=label[:120], lcsc="")
    if fps:
        kc.index_libs([lib])
    return {"parts": parts, "footprints": fps, "problems": problems}


def _models(text, models, lib):
    """Points a footprint's 3D model at the copy in the shared folder, when the zip had the model."""
    def fix(m):
        base = re.split(r"[\\/]", m.group(2).strip('"'))[-1]
        b = models.get(base.lower())
        if b is None:
            return m.group(0)
        d = kc.extra_dir() / f"{lib}.3dshapes"
        d.mkdir(parents=True, exist_ok=True)
        safe = _safe(base, "model")
        if not (d / safe).exists():
            tmp = d / f".{safe}.part"
            tmp.write_bytes(b)
            os.replace(tmp, d / safe)
        return m.group(1) + json.dumps(MODEL_URI.replace("{lib}", lib).replace("{name}", safe))
    return re.sub(r'(\(model\s+)("(?:[^"\\]|\\.)*"|[^\s()]+)', fix, text)


def _drop_models(text):
    """A footprint without its 3D model lines (for a model that was not downloaded)."""
    try:
        node = sx.parse(text)
    except ValueError:
        return text
    return sx.dump([x for x in node if sx.head(x) != "model"]) + "\n"


# ---------- 2: LCSC, through the check helper

def _check_key():
    d = os.environ.get("CREDENTIALS_DIRECTORY")
    if d and (Path(d) / "check-key").is_file():
        return (Path(d) / "check-key").read_text().strip()
    return os.environ.get("LOCALAI_CHECK_KEY", "")


def fetch_lcsc(code):
    from .design import CHECK
    try:
        r = httpx.post(CHECK + "/easyeda", json={"lcsc": code}, headers={"x-check-key": _check_key()}, timeout=60, trust_env=False)
    except httpx.HTTPError:
        raise Trouble("The online check helper is not running. Run the installer again, or restart the computer.")
    if r.status_code == 403:
        raise Trouble("The online check helper did not accept Engineering. Run the installer again.")
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code != 200:
        raise pj.Bad(str(d.get("detail", "EasyEDA could not be asked.") if isinstance(d, dict) else "EasyEDA could not be asked.")[:300])
    if not isinstance(d, dict) or not d:
        raise pj.Bad(f"EasyEDA has no symbol and footprint for {code}.")
    return d


def convert_lcsc(cad):
    """(symbol text, footprint text, info) from EasyEDA's data, with the converter easyeda2kicad."""
    try:
        from easyeda2kicad.easyeda.easyeda_importer import EasyedaFootprintImporter, EasyedaSymbolImporter
        from easyeda2kicad.kicad.export_kicad_footprint import ExporterFootprintKicad
        from easyeda2kicad.kicad.export_kicad_symbol import ExporterSymbolKicad
        from easyeda2kicad.kicad.parameters_kicad_symbol import KICAD_SYM_VERSIONS_SORTED
    except ImportError:
        raise Trouble("The LCSC converter is not installed. Run the installer again.")
    try:
        sym = EasyedaSymbolImporter(easyeda_cp_cad_data=cad).get_symbol()
        sym_text = ExporterSymbolKicad(symbol=sym, version=KICAD_SYM_VERSIONS_SORTED[-1]).export(footprint_lib_name="Local_LCSC")
        fp = EasyedaFootprintImporter(easyeda_cp_cad_data=cad).get_footprint()
        with tempfile.TemporaryDirectory(dir=config.STATE) as t:
            p = Path(t) / "fp.kicad_mod"
            ExporterFootprintKicad(footprint=fp).export(footprint_full_path=str(p), model_3d_path="")
            fp_text = p.read_text(encoding="utf-8")
    except Trouble:
        raise
    except Exception as e:  # noqa: BLE001  the converter's own failures, on data it did not expect
        raise Trouble(f"The part could not be converted ({type(e).__name__}). Import it from a download instead.")
    i = sym.info
    return sym_text, fp_text, {"name": i.name, "lcsc": i.lcsc_id, "mpn": i.mpn, "maker": i.manufacturer,
                               "datasheet": i.datasheet, "package": i.package, "footprint": fp.info.name}


def from_lcsc(code, progress=lambda *a: None):
    code = str(code or "").strip().upper()
    if not re.fullmatch(r"C\d{1,10}", code):
        raise pj.Bad("An LCSC part number looks like C25804.")
    kc.need()
    progress(f"Asking EasyEDA for {code}")
    cad = fetch_lcsc(code)
    progress("Turning it into KiCad files")
    sym_text, fp_text, info = convert_lcsc(cad)
    fp_text = _drop_models(fp_text)
    fp_id = add_footprint("Local_LCSC", fp_text, info["footprint"] or info["name"] or code)
    try:
        node = sx.parse("(kicad_symbol_lib (version 20211014) (generator x) " + sym_text + ")")
    except ValueError:
        raise Trouble("The converted symbol could not be read. Import the part from a download instead.")
    syms = []
    for s in sx.kids(node, "symbol"):
        flat = kc._flatten(node, str(s[1]))
        if flat is not None:
            _put(flat, "Footprint", fp_id)
            for k, v in (("LCSC", code), ("MPN", info["mpn"]), ("Manufacturer", info["maker"])):
                if v:
                    _put(flat, k, v)
            if info["datasheet"] and re.match(r"https?://", info["datasheet"]):
                _put(flat, "Datasheet", info["datasheet"])
            syms.append(flat)
    if not syms:
        raise Trouble("EasyEDA's data had no symbol. Import the part from a download instead.")
    ids = add_symbols("Local_LCSC", syms[:1])
    return {"parts": _finish(ids, "lcsc", lcsc=code, file=""), "footprints": [fp_id], "problems": []}


# ---------- 1: a symbol the AI draws from a datasheet's checked pins

PIN_SCHEMA = {"type": "object", "properties": {
    "pins": {"type": "array", "items": {"type": "object", "properties": {
        "pin": {"type": "string"}, "type": {"type": "string", "enum": PIN_TYPES}, "side": {"type": "string", "enum": ["left", "right"]}},
        "required": ["pin", "type", "side"]}},
    "package": {"type": "string"}, "prefix": {"type": "string"}}, "required": ["pins", "package"]}
FP_SCHEMA = {"type": "object", "properties": {"footprint": {"type": "string"}}, "required": ["footprint"]}


def _fmt(v):
    return sx.fmt(round(v, 4))


def _text(size=1.27, hide=False):
    return ["effects", ["font", ["size", _fmt(size), _fmt(size)]]] + ([["hide", "yes"]] if hide else [])


def _prop(k, v, x=0.0, y=0.0, hide=False):
    return ["property", Q(k), Q(v), ["at", _fmt(x), _fmt(y), "0"], _text(hide=hide)]


def draw_symbol(name, pins, props):
    """A plain box symbol: pins = [{number, name, type, side}], inputs on the left and outputs on the right."""
    left = [p for p in pins if p["side"] == "left"]
    right = [p for p in pins if p["side"] != "left"]
    rows = max(len(left), len(right), 1)
    top = math.ceil((rows - 1) / 2) * 2.54
    longest = max([len(p["name"]) for p in left] or [0]) + max([len(p["name"]) for p in right] or [0])
    half = max(5.08, math.ceil((longest * 1.0 + 3.0) / 2 / 2.54) * 2.54)
    bottom = top - (rows - 1) * 2.54
    body = ["symbol", Q(f"{name}_0_1"), ["rectangle", ["start", _fmt(-half), _fmt(top + 2.54)], ["end", _fmt(half), _fmt(bottom - 2.54)],
                                         ["stroke", ["width", "0.254"], ["type", "default"]], ["fill", ["type", "background"]]]]
    unit = ["symbol", Q(f"{name}_1_1")]
    for side, group, x, angle in (("left", left, -half - 2.54, 0), ("right", right, half + 2.54, 180)):
        for i, p in enumerate(group):
            unit.append(["pin", p["type"], "line", ["at", _fmt(x), _fmt(top - i * 2.54), str(angle)], ["length", "2.54"],
                         ["name", Q(p["name"]), _text()], ["number", Q(p["number"]), _text()]])
    return ["symbol", Q(name), ["pin_names", ["offset", "1.016"]], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            _prop("Reference", props.get("Reference", "U"), 0, top + 3.81), _prop("Value", props.get("Value", name), 0, bottom - 3.81),
            _prop("Footprint", props.get("Footprint", ""), hide=True), _prop("Datasheet", props.get("Datasheet", ""), hide=True),
            _prop("Description", props.get("Description", ""), hide=True), body, unit]


def _guess_type(name):
    n = _norm(name)
    if re.fullmatch(r"(A|D|P|E)?GND\d*|VSS\w*|EP|PAD", n):
        return "power_in", "left"
    if re.fullmatch(r"V(CC|DD|IN|BUS|S)\w*", n):
        return "power_in", "left"
    return "passive", "right"


# datasheet package names → the names KiCad's footprints use
PACKAGES = {"ESOP": ["SOIC EP", "SOIC 1EP"], "HSOP": ["SOIC EP"], "SOP": ["SOIC"], "SO": ["SOIC"], "SOIC": ["SOIC"],
            "MSOP": ["MSOP"], "TSSOP": ["TSSOP"], "SSOP": ["SSOP"], "DFN": ["DFN"], "QFN": ["QFN"], "VQFN": ["QFN"],
            "WQFN": ["QFN"], "LQFP": ["LQFP"], "TQFP": ["TQFP"], "SOT": ["SOT"], "TSOT": ["TSOT", "SOT"], "DIP": ["DIP"],
            "PDIP": ["DIP"], "TO": ["TO"], "SC": ["SC"]}


def footprint_choices(package, count):
    """KiCad footprints that could fit a package with this many pins (an exposed pad may add one)."""
    words = [w.upper() for w in re.findall(r"[A-Za-z]+", package or "")]
    queries = [package]
    for w in words:
        for k in PACKAGES.get(w, [w]):
            queries += [f"{k} {count}", f"{k}-{count}"]
    m = re.search(r"SOT-?(\d{2,3})(?:-(\d))?", (package or "").upper())
    if m:
        queries.insert(0, f"SOT-{m.group(1)}" + (f"-{m.group(2)}" if m.group(2) else ""))
    seen, out = set(), []
    for q in queries:
        for x in kc.search_footprints(q, 30) if q and q.strip() else []:
            if x["footprint"] not in seen and x["pads"] in (count, count + 1):
                seen.add(x["footprint"])
                out.append(x)
    return out[:15]


def make_symbol(rel, progress=lambda *a: None, stop=lambda: False):
    """Draws a symbol for the part of a shelf datasheet from its checked pins, with one of KiCad's own footprints."""
    kc.need()
    ds.locate(rel)
    x = ds._index().get(rel) or {}
    f = ds.facts_of(x.get("hash"))
    if f is None:
        progress("Reading the datasheet's key facts")
        if rel in ds.unread():
            ds.read_new(progress, stop)
            x = ds._index().get(rel) or {}
        f = ds.take_facts(x.get("hash"), ds.text_of(x.get("hash")), ds.FOLDER + "/" + rel, stop)
    pins = []
    for p in f.get("pins") or []:
        n = str(p.get("pin", "")).strip()
        if re.fullmatch(r"[A-Za-z]?\d{1,3}|[A-Z]{1,2}\d{1,2}", n) and n not in [q["number"] for q in pins]:
            pins.append({"number": n, "name": str(p["name"]).strip()[:30], "does": p.get("does", "")})
    if len(pins) < 2:
        raise pj.Bad("The datasheet's checked facts have too few pins to draw a symbol. Use 'Read them again' on the "
                     "Datasheets page, or import the part from a download.")
    part = _safe(f.get("part") or (x.get("names") or ["part"])[0])
    progress("Deciding what each pin is")
    facts = "\n".join(f"- {y['name']}: {y['value']}" for y in f.get("facts", []))
    lines = "\n".join(f"{p['number']} {p['name']}: {p['does']}" for p in pins)
    d = _json("code", ENGINEER + " You prepare a schematic symbol for a chip. For each pin give its electrical type and the side "
              "it goes on: supplies and inputs on the left, outputs on the right, ground on the left. Also give the package "
              "name from the datasheet (such as SOP-8, ESOP-8, SOT-23-5, QFN-20) and the reference letter (U for a chip).",
              f"Part: {part}: {f.get('what', '')}\nFacts:\n{facts}\nPins:\n{lines}", PIN_SCHEMA, 800, stop)
    said = {str(y.get("pin")): y for y in d.get("pins") or [] if isinstance(y, dict)}
    for p in pins:
        y = said.get(p["number"])
        t, side = (y["type"], y["side"]) if y and y.get("type") in PIN_TYPES and y.get("side") in ("left", "right") else _guess_type(p["name"])
        p.update(type=t, side=side)
    package = str(d.get("package", "") or next((y["value"] for y in f.get("facts", []) if "package" in y["name"].lower()), ""))[:60]
    progress("Choosing a footprint from KiCad's library")
    choices = footprint_choices(package, len(pins))
    fp = ""
    if choices:
        menu = "\n".join(f"- {c['footprint']}: {c['description'][:120]} ({c['pads']} pads)" for c in choices)
        got = _json("code", ENGINEER + " Choose the KiCad footprint that matches the chip's package exactly (body size, pitch, "
                    "exposed pad). Choose only from the list; give an empty text if none matches.",
                    f"Part: {part}\nPackage: {package}\nPins: {len(pins)}\nFootprints:\n{menu}", FP_SCHEMA, 200, stop)
        if got.get("footprint") in [c["footprint"] for c in choices]:
            fp = got["footprint"]
    pref = re.sub(r"[^A-Z]", "", str(d.get("prefix", "U")).upper())[:3] or "U"
    sym = draw_symbol(part, sorted(pins, key=lambda p: _natural(p["number"])), {
        "Reference": pref, "Value": part, "Footprint": fp,
        "Description": (f.get("what", "") + " (symbol drawn by Local AI from the datasheet: check it)").strip()})
    ids = add_symbols("Local_AI", [sym])
    out = _finish(ids, "ai", file=ds.FOLDER + "/" + rel, lcsc="")
    problems = [] if fp else [f"No footprint in KiCad's library matched the package {package or '(not found)'}: choose one "
                              "with Set on the part, or import the part from a download."]
    return {"parts": out, "footprints": [fp] if fp else [], "problems": problems, "package": package}


# ---------- the list

def listing():
    reg = registry()
    out = []
    for lib in SOURCES:
        p = _sym_path(lib)
        if not p.is_file():
            continue
        try:
            node = sx.parse(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for s in sx.kids(node, "symbol"):
            i = f"{lib}:{s[1]}"
            r = reg.get(i, {})
            out.append({"lib_id": i, "source": SOURCES[lib], "footprint": sx.prop(s, "Footprint") or "",
                        "description": (sx.prop(s, "Description") or "")[:200], "lcsc": r.get("lcsc", ""), "file": r.get("file", ""),
                        "check": r.get("check") or {"ok": None, "problems": [], "datasheet": ""}, "time": r.get("time", 0)})
    return sorted(out, key=lambda x: -x["time"])


def recheck(lib_id):
    c = check_part(lib_id)
    _register(lib_id, check=c)
    return c


def remove(lib_id):
    """Takes a part out of its shared library (a copy of the library is kept in the engineering trash first). Its
    footprint stays, as other parts may use it. Schematics that use the part keep their own copy of it."""
    lib, _, name = str(lib_id).partition(":")
    if lib not in SOURCES:
        raise pj.Bad("Only parts added here can be removed here.")
    path = _sym_path(lib)
    with _lock:
        node = sx.parse(path.read_text(encoding="utf-8")) if path.is_file() else None
        if node is None or not any(str(x[1]) == name for x in sx.kids(node, "symbol")):
            raise pj.Bad("That part is not in the library.")
        pj.trash().mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, pj.trash() / f"{lib}~{int(time.time())}.kicad_sym")
        node = [x for x in node if not (sx.head(x) == "symbol" and str(x[1]) == name)]
        config.atomic_write(path, sx.dump(node) + "\n", 0o660)
        d = registry()
        d.pop(lib_id, None)
        config.atomic_write(_registry_file(), json.dumps(d, ensure_ascii=False), 0o660)
    kc.index_libs([lib])
