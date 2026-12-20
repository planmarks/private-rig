"""Checks of a circuit's connections that KiCad's own check does not make: parts that short a supply to ground, nets
with one pin, values that are descriptions instead of parts, open pins (with what the datasheet on the shelf says about
them), and footprints with fewer pads than the symbol has pins.

They run on what a proposal would make, before it is applied, and on the schematic whenever KiCad's check runs. They
know nothing about which model or person made the circuit."""
import re

from . import datasheets as ds
from . import kicad as kc
from . import sexpr as sx

GROUND = re.compile(r"(?i)^(?:[ADPSC]?GND\w*|GND\w*|VSS\w*|0V|EARTH|CHASSIS)$")
SUPPLY = re.compile(r"(?i)^(?:\+.*|-\d.*|\d+V\d*\w*|V\d+\w*|V(?:CC|DD|IN|BUS|BAT|BATT|SYS|OUT|S|M|IO|USB|PP|CHG|LED)\w*|"
                    r"\w*BAT\w*|\w*BATT\w*|VBUS\w*|PWR\w*|\w*_IN|\w*_VCC|\w*_VDD)$")
SUPPLY_PIN = re.compile(r"(?i)^(?:V(?:CC|DD|IN|BUS|BAT|BATT|S|M|IO|DDA|CCA|P)\w*|AVDD|DVDD|BAT\w*|VBAT\w*|IN)$")
CONDUCTOR = re.compile(r"(?i)^(?:L|L_.*|Inductor.*|Ferrite.*|FerriteBead.*|Fuse.*|Polyfuse.*|.*Jumper.*|NetTie.*|Wire.*)$")
EXPOSED = re.compile(r"(?i)^(?:EP|EPAD|E\.?P\.?|PAD|EXP\w*|THERMAL\w*|TAB|PGND_?PAD|GND_?PAD)$")
NOT_A_PART = re.compile(r"(?i)\bor\b|\bpackage\b|\bstandard\b|\be\.g\.|\betc\b|\bequivalent\b|\bsimilar\b|\?")
TIE = re.compile(r"(?i)\b(?:connect\w*|tie[sd]?|pull\w*[- ]?(?:up|down|high|low)|float\w*|unused|not used|must be|"
                 r"should be|leave|left open|short\w* to|grounded)\b")


def _name(lib_id):
    return str(lib_id).split(":", 1)[-1]


def _prefix(ref):
    return re.sub(r"\d.*$", "", ref).upper()


def ohms(value):
    """A resistor's value in ohms ('4k7', '30.1kΩ ±1%', '0R', '100m'), or None."""
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*([RrΩkKMm]?)(\d*)", str(value))
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    if m.group(3):
        n = float(f"{m.group(1)}.{m.group(3)}")
    return n * {"k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3}.get(m.group(2), 1)


# ---------- the circuit: parts with their pins, and which net each pin is on

def from_schematic(project):
    """The circuit as KiCad sees it now."""
    nl = kc.netlist(project)
    parts, net = {}, {}
    for c in nl["parts"]:
        if not c["ref"] or c["ref"].startswith("#"):
            continue
        parts[c["ref"]] = {"lib_id": c["lib_id"], "value": c["value"], "footprint": c["footprint"], "pins": {}}
    for n in nl["nets"]:
        name = None if n["name"].startswith("unconnected-") else n["name"]
        for ref, pin, func in n["nodes"]:
            if ref in parts:
                func = func[:-len(pin) - 1] if func.endswith("_" + pin) else func  # KiCad 10 writes "K_1"
                parts[ref]["pins"][pin] = {"name": kc.plain(func), "type": (nl.get("types") or {}).get(f"{ref}:{pin}", "")}
                net[(ref, pin)] = name
    return parts, net


def _new_ref(parts, ref, defn):
    if ref and ref not in parts and re.fullmatch(r"[A-Za-z#_]+\d+", ref):
        return ref
    prefix = (sx.prop(defn, "Reference") or "U").rstrip("?")
    n = 1
    while f"{prefix}{n}" in parts:
        n += 1
    return f"{prefix}{n}"


def _pin(part, want):
    want = str(want).strip()
    if want in part["pins"]:
        return want
    for n, p in part["pins"].items():
        if p["name"] and p["name"].lower() == kc.plain(want).lower():
            return n
    return None


def with_steps(project, steps):
    """The circuit a proposal would make: the schematic now (if there is one), with the steps carried out."""
    f = kc.files(project)
    parts, net = from_schematic(project) if f and f["sch"].exists() else ({}, {})
    names, notes = {}, []
    for st in steps:
        do = st.get("do")
        ref = names.get(str(st.get("ref", "")), str(st.get("ref", "")))
        if do == "add":
            defn = kc.library_symbol(str(st.get("lib_id", "")))
            if defn is None:
                continue
            got = _new_ref(parts, ref, defn)
            names[ref] = got
            pins = {}
            for p in kc.pins_of(defn):
                pins.setdefault(p["number"], {"name": p["name"], "type": p["type"]})
            parts[got] = {"lib_id": str(st["lib_id"]), "value": str(st.get("value") or sx.prop(defn, "Value") or ""),
                          "footprint": str(st.get("footprint") or sx.prop(defn, "Footprint") or ""), "pins": pins}
            for n in pins:
                net[(got, n)] = None
        elif do == "connect":
            for p in st.get("pins") or []:
                r, _, pin = str(p).partition(":")
                r = names.get(r, r)
                n = _pin(parts[r], pin) if r in parts else None
                if n is None:
                    notes.append(f"{r} has no pin {pin}.")
                else:
                    net[(r, n)] = str(st.get("net", "")).strip()
        elif do == "disconnect" and ref in parts:
            n = _pin(parts[ref], st.get("pin", ""))
            if n is not None:
                net[(ref, n)] = None
        elif do == "remove" and ref in parts:
            for n in parts.pop(ref)["pins"]:
                net.pop((ref, n), None)
        elif do == "set" and ref in parts:
            field = str(st.get("field", "")).lower()
            if field in ("value", "footprint"):
                parts[ref][field] = str(st.get("to", ""))
    return parts, net, notes


# ---------- the checks

def _nets(parts, net):
    out = {}
    for (ref, n), name in net.items():
        if name and ref in parts:
            out.setdefault(name, []).append((ref, n))
    return out


def _kinds(parts, nets):
    """Which nets are ground and which are supplies, by their names and by the power pins on them."""
    ground, supply = set(), set()
    for name, nodes in nets.items():
        pins = [parts[r]["pins"][n] for r, n in nodes]
        if GROUND.match(name) or any(p["type"] == "power_in" and GROUND.match(p["name"] or "") for p in pins):
            ground.add(name)
        elif SUPPLY.match(name) or any(p["type"] == "power_out" or (p["type"] == "power_in" and SUPPLY_PIN.match(p["name"] or ""))
                                       for p in pins):
            supply.add(name)
    return ground, supply


def _sheet_quote(lib_id, value, pin_name):
    """A sentence from the part's datasheet on the shelf that says how to connect a pin, or ''."""
    if not pin_name or len(pin_name) < 2:
        return "", ""
    names = [w for n in (_name(lib_id), value) for w in ds.PART.findall(str(n).upper())]
    if not names:
        return "", ""
    have = ds.files()
    for rel, x in ds._index().items():
        if rel not in have or not any(ds.same_part(a, b) for a in names for b in x.get("names", [])):
            continue
        text = ds.text_of(x.get("hash")) or ""
        word = re.compile(r"(?<![A-Za-z0-9])" + re.escape(pin_name) + r"(?![A-Za-z0-9])")
        best = ""
        for s in re.split(r"(?<=[.;])\s+|\n{2,}", text):
            s = " ".join(s.split())
            if 15 < len(s) < 400 and word.search(s) and TIE.search(s) and len(re.findall(r"\(Pin", s, re.I)) < 3:
                if re.search(r"(?i)unused|not used|float|leave|left open|must", s):
                    return ds.FOLDER + "/" + rel, s[:300]
                best = best or s[:300]
        if best:
            return ds.FOLDER + "/" + rel, best
    return "", ""


def check(parts, net, proposal=False):
    """[{level: error|warning, text}]. With proposal=True also open pins and one-pin nets (KiCad's own check reports
    those on a real schematic)."""
    out = []

    def say(level, text):
        if not any(x["text"] == text for x in out):
            out.append({"level": level, "text": text})
    nets = _nets(parts, net)
    ground, supply = _kinds(parts, nets)
    for ref, p in sorted(parts.items()):
        nums = [n for n in p["pins"] if n]
        on = {n: net.get((ref, n)) for n in nums}
        name, pre, value = _name(p["lib_id"]), _prefix(ref), p["value"].strip()
        two = len(nums) == 2
        # parts that join a supply straight to ground
        if two and None not in on.values():
            a, b = on[nums[0]], on[nums[1]]
            pair = {a, b}
            if a == b:
                say("warning", f"{ref} has both pins on {a}, so it does nothing there.")
            elif pair & ground and pair & supply:
                s = (pair & supply).pop()
                g = (pair & ground).pop()
                byname = {(x["name"] or "").upper(): n for n, x in p["pins"].items()}
                if CONDUCTOR.match(name) or pre in ("L", "FB", "F", "JP", "NT"):
                    say("error", f"{ref} ({value or name}) joins {s} straight to {g}. At DC it is close to a wire, so it "
                                 f"shorts {s}.")
                elif (pre == "R" or re.match(r"(?i)^R(_|$)", name)) and (ohms(value) is not None and ohms(value) < 1):
                    say("error", f"{ref} ({value}) joins {s} straight to {g}: a short.")
                elif "A" in byname and "K" in byname and on[byname["A"]] == s and on[byname["K"]] == g:
                    say("error", f"{ref} ({value or name}) conducts from {s} to {g} (anode on {s}, cathode on {g}), so it "
                                 f"shorts {s}. A diode that guards a supply sits the other way round.")
        # values that are not a part
        if NOT_A_PART.search(value):
            say("error" if proposal else "warning", f"{ref}'s value “{value}” describes choices, not one part. Write the one "
                                                    "part (or value) to use.")
        elif len(value) > 40:
            say("warning", f"{ref}'s value is long ({len(value)} characters). Values name the part; put notes elsewhere.")
        if (pre in ("R", "C", "L") or re.match(r"(?i)^(R|C|L)(_|$)", name)) and two and not re.search(r"\d", value):
            say("error" if proposal else "warning", f"{ref} has no value: give its resistance, capacitance or inductance.")
        # a footprint with fewer pads than the symbol has pins
        fp = p["footprint"]
        f = kc.footprint_file(fp) if fp else None
        if f:
            try:
                pads = kc.pads_of(f.read_text(encoding="utf-8"))
            except OSError:
                pads = None
            if pads is not None and not set(nums) <= pads:
                say("error", f"{ref}'s footprint {fp} has no pad for pin" + ("s " if len(set(nums) - pads) > 1 else " ")
                    + ", ".join(sorted(set(nums) - pads, key=lambda x: (len(x), x))[:8]) + ".")
        # open pins
        for n in nums:
            if on[n] is not None:
                continue
            pin = p["pins"][n]
            label = f"{ref} pin {n}" + (f" ({pin['name']})" if pin["name"] and pin["name"] != n else "")
            sheet, quote = _sheet_quote(p["lib_id"], value, pin["name"])
            said = f" {sheet} says: “{quote}”" if quote else ""
            if proposal and two:
                say("error", f"{label} is not connected, so {ref} does nothing.")
            elif proposal and pin["type"] in ("input", "power_in"):
                say("error", f"{label} is an input and is not connected; inputs must not float." + said)
            elif EXPOSED.match(pin["name"] or ""):
                say("warning", f"{label}, the exposed pad, is not connected. Datasheets usually tie it to GND, also for "
                               "cooling." + said)
            elif quote:
                say("warning", f"{label} is not connected." + said)
    if proposal:
        for name, nodes in sorted(nets.items()):
            if len(nodes) == 1:
                say("error", f"Net {name} has only one pin ({nodes[0][0]}:{nodes[0][1]}), so it connects nothing.")
    return out


def check_proposal(project, steps):
    parts, net, notes = with_steps(project, steps)
    return [{"level": "warning", "text": t} for t in notes] + check(parts, net, proposal=True)


def check_schematic(project):
    parts, net = from_schematic(project)
    return check(parts, net)
