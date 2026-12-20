"""Firmware: the AI writes the code, PlatformIO builds it, uploads it to the board and reads its serial output.

The project's firmware/ folder is a PlatformIO project. This program writes platformio.ini itself (the board, and
nothing that runs scripts); the AI writes only the code. Engineering has no internet, so the chip tools are installed
beforehand (sudo bash install.sh --firmware), and only the libraries that come with each framework can be used.

Every build is checked the same way, whoever wrote the code: the pins it uses against the schematic and the chip's
rules (for the ESP32 family: the flash pins, input-only pins and the pins read at start-up), memory use, and the
compiler's warnings."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from app import config

from . import brain
from . import circuit
from . import kicad as kc
from . import projects as pj
from .brain import ENGINEER, Trouble

FOLDER = "firmware"
SECONDS = 900
TRIES = 3
MAX_SOURCE = 400_000
# id: (name, PlatformIO platform, frameworks, family, upload ways)
BOARDS = {
    "esp32dev": ("ESP32 DevKit (ESP32-WROOM-32)", "espressif32", ("arduino", "espidf"), "esp32", ("serial",)),
    "esp32-s3-devkitc-1": ("ESP32-S3 DevKitC-1", "espressif32", ("arduino", "espidf"), "esp32s3", ("serial",)),
    "esp32-c3-devkitm-1": ("ESP32-C3 DevKitM-1", "espressif32", ("arduino", "espidf"), "esp32c3", ("serial",)),
    "bluepill_f103c8": ("STM32 Blue Pill (STM32F103C8)", "ststm32", ("arduino",), "stm32", ("stlink", "serial")),
    "blackpill_f411ce": ("STM32 Black Pill (STM32F411CE)", "ststm32", ("arduino",), "stm32", ("stlink", "dfu", "serial")),
    "nucleo_f401re": ("STM32 Nucleo-F401RE", "ststm32", ("arduino",), "stm32", ("stlink",)),
    "pico": ("Raspberry Pi Pico (RP2040)", "raspberrypi", ("arduino",), "rp2040", ("picotool",)),
    "uno": ("Arduino Uno (ATmega328P)", "atmelavr", ("arduino",), "avr", ("serial",)),
    "nanoatmega328new": ("Arduino Nano (ATmega328P)", "atmelavr", ("arduino",), "avr", ("serial",)),
}
INSTALL = {"espressif32": "esp32", "ststm32": "stm32", "raspberrypi": "pico", "atmelavr": "avr"}
UPLOADS = {"serial": "USB serial", "stlink": "ST-Link probe", "dfu": "USB (DFU)", "picotool": "USB (picotool)"}
PORT = re.compile(r"^(?:/dev/tty(?:USB|ACM)\d{1,3}|/dev/serial/by-id/[\w.:+-]{1,200}|COM\d{1,3})$")
BAUDS = (9600, 19200, 38400, 57600, 74880, 115200, 230400, 460800, 921600)
# reading other files into the build: an include by absolute path or out of the folder, or an assembler .incbin
OUTSIDE = re.compile(r'(?m)^\s*#\s*(?:include|include_next|import)\s*[<"](?:/|[A-Za-z]:|[^>"]*\.\.)|\.incbin\b|__has_include\s*\(\s*[<"](?:/|[^>"]*\.\.)')
SYSTEM = (ENGINEER + " You write firmware for microcontrollers. Write clear, complete, compilable code. Name every pin once "
          "at the top as a constant with a comment saying what it connects to. Use only the libraries that come with "
          "the framework (no others can be downloaded). Print what the program does on the serial port at 115200 baud, "
          "so the person can see it work. Answer with the whole file in one code block, then at most three short lines "
          "on what to check on the bench.")


# ---------- PlatformIO

def binary():
    own = os.environ.get("LOCALAI_PIO")
    if own:
        return [sys.executable, own] if own.endswith(".py") else [own]
    for p in (shutil.which("pio"), "/opt/local-ai/pio/bin/pio"):
        if p and os.path.isfile(p):
            return [p]
    return None


def core_dir():
    return Path(os.environ.get("LOCALAI_PIO_CORE") or config.STATE / "platformio")


def families():
    """The chip families whose tools are installed: {'espressif32', ...}."""
    d = core_dir() / "platforms"
    return {p.name.split("@")[0] for p in d.iterdir()} & set(INSTALL) if d.is_dir() else set()


def status():
    return {"installed": binary() is not None, "families": sorted(families())}


def _env():
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "HOME", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE")}
    env.update(PLATFORMIO_CORE_DIR=str(core_dir()), PLATFORMIO_SETTING_ENABLE_TELEMETRY="no", PLATFORMIO_DISABLE_COLOR="true",
               PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL="3650", PLATFORMIO_SETTING_CHECK_PRUNE_SYSTEM_THRESHOLD="0",
               PYTHONIOENCODING="utf-8")
    return env


def pio(args, cwd=None, timeout=SECONDS, each=None, stop=lambda: False):
    """Runs PlatformIO. Returns (exit code, output). each(line) gets the output as it comes."""
    cmd = binary()
    if not cmd:
        raise Trouble("PlatformIO is not installed on this computer. Run the installer with --firmware: "
                      "sudo bash install.sh --firmware")
    out, start = [], time.time()
    try:
        p = subprocess.Popen(cmd + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=_env())
    except OSError as e:
        raise Trouble(f"PlatformIO did not start: {e}")
    try:
        for line in p.stdout:
            out.append(line)
            if each:
                each(line.rstrip())
            if stop() or time.time() - start > timeout:
                p.kill()
                raise Trouble("Stopped." if stop() else f"It took longer than {timeout // 60} minutes.")
        p.wait(timeout=30)
    finally:
        if p.poll() is None:
            p.kill()
    return p.returncode, "".join(out)[-200_000:]


# ---------- the project's firmware folder

def folder(project):
    return pj.project_dir(project) / FOLDER


def _state_file(project):
    return pj.project_dir(project) / pj.META / "firmware.json"


def state(project):
    try:
        d = json.loads(_state_file(project).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(project, **changes):
    d = {**state(project), **changes}
    config.atomic_write(_state_file(project), json.dumps(d, ensure_ascii=False), 0o660)
    return d


def main_file(project):
    s = state(project)
    return f"src/main.{'c' if s.get('framework') == 'espidf' else 'cpp'}"


DEBUG_TOOLS = ("esp-prog", "esp-builtin", "stlink", "cmsis-dap")


def ini(board, framework, upload, probe=""):
    name, platform, *_ = BOARDS[board]
    lines = ["; Made by Engineering: changes here are replaced. Choose the board in the Firmware tab.",
             f"[env:{board}]", f"platform = {platform}", f"board = {board}", f"framework = {framework}",
             "monitor_speed = 115200"]
    if upload != BOARDS[board][4][0] or BOARDS[board][3] == "stm32":
        lines.append(f"upload_protocol = {upload}")
    if probe in DEBUG_TOOLS:
        lines += [f"debug_tool = {probe}", f"debug_init_break = tbreak {'app_main' if framework == 'espidf' else 'setup'}"]
    return "\n".join(lines) + "\n"


def write_ini(project):
    s = state(project)
    config.atomic_write(folder(project) / "platformio.ini", ini(s["board"], s["framework"], s["upload"], s.get("probe", "")), 0o660)


STARTERS = {
    "arduino": "#include <Arduino.h>\n\nvoid setup() {\n  Serial.begin(115200);\n  Serial.println(\"Hello from Engineering\");\n}\n\n"
               "void loop() {\n  delay(1000);\n}\n",
    "espidf": "#include <stdio.h>\n#include \"freertos/FreeRTOS.h\"\n#include \"freertos/task.h\"\n\nvoid app_main(void) {\n"
              "  while (1) {\n    printf(\"Hello from Engineering\\n\");\n    vTaskDelay(pdMS_TO_TICKS(1000));\n  }\n}\n",
}


def setup(project, board, framework="", upload=""):
    """Chooses the board. Writes platformio.ini, and a starting main file if there is none."""
    if board not in BOARDS:
        raise pj.Bad("Choose a board from the list.")
    name, platform, frameworks, fam, uploads = BOARDS[board]
    framework = framework or frameworks[0]
    upload = upload or uploads[0]
    if framework not in frameworks:
        raise pj.Bad(f"{name} works here with: {', '.join(frameworks)}.")
    if upload not in uploads:
        raise pj.Bad(f"{name} is uploaded here with: {', '.join(UPLOADS[u] for u in uploads)}.")
    old = state(project)
    d = folder(project)
    for sub in ("src", "include", "lib"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    probe = old.get("probe", "") if old.get("board") == board else ""
    config.atomic_write(d / "platformio.ini", ini(board, framework, upload, probe), 0o660)
    _keep(project, board=board, framework=framework, upload=upload, probe=probe,
          **({} if old.get("board") == board else {"breakpoints": []}))
    main = d / main_file(project)
    if old.get("framework") and old["framework"] != framework:
        prev = d / f"src/main.{'c' if old['framework'] == 'espidf' else 'cpp'}"
        if prev.exists() and prev != main:
            pj.keep_version(project, f"{FOLDER}/{prev.relative_to(d).as_posix()}", prev.read_bytes())
            prev.unlink()
    if not main.exists():
        config.atomic_write(main, STARTERS[framework], 0o660)
    pj.update_card(project)
    return view(project)


def sources(project):
    """The code files: [(path in the project, text)]."""
    d = folder(project)
    out = []
    for sub in ("src", "include", "lib"):
        for p in sorted((d / sub).rglob("*")) if (d / sub).is_dir() else []:
            if p.is_file() and p.suffix.lower() in (".c", ".cpp", ".cc", ".h", ".hpp", ".ino", ".s", ".json", ".properties"):
                try:
                    out.append((f"{FOLDER}/{p.relative_to(d).as_posix()}", p.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    pass
    return out


def refused(project):
    """Why the code may not be built, or ''."""
    total = 0
    for path, text in sources(project):
        total += len(text)
        if total > MAX_SOURCE:
            return "The code is too big for here (over 400 thousand characters)."
        if path.endswith((".json", ".properties")):
            if re.search(r"(?i)extra_?script", text):
                return f"{path} runs a build script. Libraries that run scripts are not built here."
            continue
        m = OUTSIDE.search(re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S))
        if m:
            return f"{path} reads a file outside the firmware folder ({m.group(0).strip()[:60]}). Use only the project's files."
    return ""


# ---------- building

LINE = re.compile(r"^(?P<file>(?:[A-Za-z]:[\\/])?[^\s:][^:\n]*):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<kind>fatal error|error|warning):\s*(?P<msg>.+)$", re.M)
SIZE = re.compile(r"(RAM|Flash):\s*\[[^\]]*\]\s*([\d.]+)%\s*\(used (\d+) bytes from (\d+) bytes\)")
OFFLINE = re.compile(r"(?i)HTTPClientError|Could not install|Unknown (?:development )?platform|Platform Manager: Installing|"
                     r"Tool Manager: Installing|Library Manager: Installing|ConnectionError|Max retries exceeded")


def _rel(f):
    f = f.replace("\\", "/")
    m = re.search(r"(?:^|/)(src|include|lib)/(.+)$", f)
    return f"{m.group(1)}/{m.group(2)}" if m else f.rsplit("/", 1)[-1]


def parse_build(code, log):
    errors, warnings = [], []
    for m in LINE.finditer(log):
        item = {"file": _rel(m.group("file")), "line": int(m.group("line")), "text": m.group("msg").strip()[:300]}
        (warnings if m.group("kind") == "warning" else errors).append(item)
    for m in re.finditer(r"(?m)^.*(?:undefined reference to|multiple definition of|region .* overflowed).*$", log):
        errors.append({"file": "", "line": 0, "text": m.group(0).strip()[-300:]})
    sizes = {k.lower(): {"percent": float(p), "used": int(u), "total": int(t)} for k, p, u, t in SIZE.findall(log)}
    trouble = ""
    if code != 0 and OFFLINE.search(log):
        trouble = ("The tools for this board are not installed, and Engineering cannot download them. Run the installer "
                   "for this chip family, for example: sudo bash install.sh --firmware=esp32")
    elif code != 0 and not errors:
        errors.append({"file": "", "line": 0, "text": "The build stopped: " + log.strip()[-500:]})
    seen, uniq = set(), []
    for e in errors:
        k = (e["file"], e["line"], e["text"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return {"ok": code == 0, "errors": uniq[:20], "warnings": warnings[:30], "sizes": sizes, "trouble": trouble}


def build(project, progress=lambda *a, **k: None, stop=lambda: False):
    s = state(project)
    if not s.get("board"):
        raise pj.Bad("Choose the board first.")
    why = refused(project)
    if why:
        raise pj.Bad(why)
    # platformio.ini is always this program's: written again before every build
    write_ini(project)
    progress("Building (the first build of a board takes a few minutes)")
    lines = []

    def each(line):
        lines.append(line)
        progress(partial="\n".join(lines[-40:]))
    code, log = pio(["run", "-d", str(folder(project)), "-j", "2"], each=each, stop=stop)
    r = parse_build(code, log)
    if r["trouble"]:
        raise Trouble(r["trouble"])
    r["time"] = time.time()
    r["checks"] = checks(project, r) if r["ok"] else []
    _keep(project, build=r)
    return r


# ---------- checks that do not depend on who wrote the code

ESP = {  # family: (highest GPIO, flash pins, input-only, start-up pins, USB or console pins)
    "esp32": (39, set(range(6, 12)), set(range(34, 40)), {0, 2, 5, 12, 15}, {1, 3}),
    "esp32s3": (48, set(range(26, 33)), set(), {0, 3, 45, 46}, {19, 20, 43, 44}),
    "esp32c3": (21, set(range(12, 18)), set(), {2, 8, 9}, {18, 19, 20, 21}),
}
UNO = {**{f"D{i}": f"PD{i}" for i in range(8)}, **{f"D{i}": f"PB{i - 8}" for i in range(8, 14)},
       **{f"A{i}": f"PC{i}" for i in range(6)}}
ESP_ALIAS = {"SENSOR_VP": 36, "SENSOR_VN": 39, "TXD0": 1, "RXD0": 3, "TXD": 1, "RXD": 3, "U0TXD": 1, "U0RXD": 3}
CALLS = {"pinMode": (0,), "digitalWrite": (0,), "digitalRead": (0,), "analogRead": (0,), "analogWrite": (0,),
         "attachInterrupt": (0,), "digitalPinToInterrupt": (0,), "ledcAttachPin": (0,), "ledcAttach": (0,), "tone": (0,),
         "noTone": (0,), "pulseIn": (0,), "gpio_set_direction": (0,), "gpio_set_level": (0,), "gpio_get_level": (0,),
         "gpio_reset_pin": (0,), "gpio_set_pull_mode": (0,), "Wire.begin": (0, 1), "Wire.setPins": (0, 1),
         "Serial1.begin": (2, 3), "Serial2.begin": (2, 3), "SPI.begin": (0, 1, 2, 3)}
OUT_CALLS = ("digitalWrite", "analogWrite", "ledcAttachPin", "ledcAttach", "tone", "gpio_set_level")


def _args(text, start):
    """The arguments of a call whose '(' is at start: [str]."""
    depth, cur, out = 0, "", []
    for ch in text[start:start + 400]:
        if ch == "(":
            depth += 1
            if depth == 1:
                continue
        elif ch == ")":
            depth -= 1
            if depth == 0:
                out.append(cur.strip())
                return out
        elif ch == "," and depth == 1:
            out.append(cur.strip())
            cur = ""
            continue
        cur += ch
    return out


def pins_used(code, family):
    """{pin label: {"uses": [...], "output": bool}}. Labels: 'GPIO25' (ESP32, RP2040), 'PA5' (STM32), 'D13' (AVR)."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S)
    names = {}
    for m in re.finditer(r"(?m)^\s*#\s*define\s+(\w+)\s+\(?\s*([\w]+)\s*\)?\s*$", text):
        names[m.group(1)] = m.group(2)
    for m in re.finditer(r"(?:const(?:expr)?|static)\s+(?:const\s+)?(?:unsigned\s+)?(?:int|uint8_t|int8_t|uint16_t|int16_t|"
                         r"uint32_t|byte|gpio_num_t|auto|PinName|uint)\s+(\w+)\s*=\s*\(?\s*(?:\(gpio_num_t\)\s*)?(\w+)\s*\)?\s*;", text):
        names[m.group(1)] = m.group(2)

    def resolve(v, depth=0):
        v = re.sub(r"^\(\s*gpio_num_t\s*\)\s*", "", v.strip()).strip().strip("()").strip()
        if v in names and depth < 5:
            return resolve(names[v], depth + 1)
        if re.fullmatch(r"GPIO_NUM_\d+", v):
            v = v.split("_")[-1]
        if family in ("esp32", "esp32s3", "esp32c3", "rp2040") and re.fullmatch(r"\d+", v):
            return f"GPIO{int(v)}"
        if family == "stm32" and re.fullmatch(r"P[A-K]_?\d{1,2}", v):
            return v.replace("_", "")
        if family == "avr":
            if re.fullmatch(r"\d+", v) and int(v) <= 19:
                n = int(v)
                return f"D{n}" if n < 14 else f"A{n - 14}"
            if re.fullmatch(r"A[0-5]", v):
                return v
        return None
    out = {}
    for fn, idx in CALLS.items():
        for m in re.finditer(r"(?<![\w.])" + re.escape(fn) + r"\s*\(", text):
            args = _args(text, m.end() - 1)
            for i in idx:
                if i < len(args):
                    label = resolve(args[i])
                    if label:
                        x = out.setdefault(label, {"uses": [], "output": False})
                        if fn not in x["uses"]:
                            x["uses"].append(fn)
                        if fn in OUT_CALLS or (fn == "pinMode" and len(args) > 1 and "OUTPUT" in args[1]) or \
                                (fn == "gpio_set_direction" and len(args) > 1 and "OUTPUT" in args[1]):
                            x["output"] = True
    return out


def _mcu(parts, family):
    """The schematic part that is the microcontroller: the one with the most pins named like the family's GPIOs."""
    pat = {"stm32": r"^P[A-K]\d{1,2}$", "avr": r"^P[B-D]\d$"}.get(family, r"^(?:GPIO|IO)\d{1,2}$")
    best, most = None, 0
    for ref, p in parts.items():
        n = sum(1 for x in p["pins"].values() if re.match(pat, _pin_label(x["name"], family) or ""))
        if n > most:
            best, most = ref, n
    return best if most >= 3 else None


def _pin_label(name, family):
    """A schematic pin name as the code's label: 'IO25' and 'GPIO25' become 'GPIO25'; 'PA5/SCK' becomes 'PA5'."""
    name = kc.plain(name or "").upper()
    first = re.split(r"[/,\s]", name)[0]
    if family in ("esp32", "esp32s3", "esp32c3", "rp2040"):
        m = re.fullmatch(r"(?:GPIO|IO)(\d{1,2})", first)
        if m:
            return f"GPIO{int(m.group(1))}"
        if first in ESP_ALIAS and family == "esp32":
            return f"GPIO{ESP_ALIAS[first]}"
        return None
    if family == "stm32":
        m = re.fullmatch(r"P([A-K])(\d{1,2})", first)
        return f"P{m.group(1)}{int(m.group(2))}" if m else None
    if family == "avr":
        return first if re.fullmatch(r"P[B-D]\d", first) else None
    return None


def _schematic(project):
    f = kc.files(project)
    if not f or not f["sch"].exists() or not kc.status()["installed"]:
        return None
    try:
        return circuit.from_schematic(project)
    except Exception:  # noqa: BLE001 - the schematic helps the checks; without it they still run
        return None


def pin_map(project, family):
    """{label: (ref, pin number, net or None)} for the microcontroller on the schematic, and its ref."""
    got = _schematic(project)
    if not got:
        return {}, None
    parts, net = got
    ref = _mcu(parts, family)
    if not ref:
        return {}, None
    out = {}
    for n, p in parts[ref]["pins"].items():
        label = _pin_label(p["name"], family)
        if label:
            out.setdefault(label, (ref, n, net.get((ref, n))))
    return out, ref


def checks(project, build_result=None, code=None):
    """[{level: error|warning|info, text}]: the pins the code uses, memory, and the compiler's warnings."""
    s = state(project)
    fam = BOARDS.get(s.get("board"), (None,) * 5)[3]
    if code is None:
        code = "\n".join(t for p, t in sources(project) if p.endswith((".c", ".cpp", ".cc", ".ino", ".h", ".hpp")))
    used = pins_used(code, fam)
    out = []

    def say(level, text):
        out.append({"level": level, "text": text})
    if fam in ESP:
        top, flash, inputs, boot, console = ESP[fam]
        for label, x in sorted(used.items(), key=lambda kv: int(kv[0][4:])):
            n = int(label[4:])
            if n > top:
                say("error", f"GPIO {n} does not exist on this chip (the highest is {top}).")
            elif n in flash:
                say("error", f"GPIO {n} is wired to the flash memory inside the module. Using it crashes the chip.")
            elif n in inputs and x["output"]:
                say("error", f"GPIO {n} can only be an input, but the code drives it ({', '.join(x['uses'])}).")
            elif n in boot:
                say("warning", f"GPIO {n} is read when the chip starts. A circuit that pulls it the wrong way at power-on "
                               "stops the chip from starting or from being programmed; check the datasheet's strapping pins.")
            elif n in console:
                say("warning", f"GPIO {n} is the USB or serial console pin; using it interferes with uploads and the serial "
                               "monitor.")
    elif fam == "rp2040":
        for label in used:
            if int(label[4:]) > 29:
                say("error", f"GPIO {label[4:]} does not exist on the RP2040 (the highest is 29).")
    pins, ref = pin_map(project, fam)
    if ref:
        avr = {v: k for k, v in UNO.items()}
        for label, x in sorted(used.items()):
            key = UNO.get(label, label) if fam == "avr" else label
            if key not in pins:
                say("warning", f"The code uses {label}, but {ref} on the schematic has no such pin.")
            elif pins[key][2] is None:
                say("warning", f"The code uses {label} ({', '.join(x['uses'])}), but {ref} pin {pins[key][1]} ({key}) is "
                               "not connected on the schematic.")
            else:
                say("info", f"{label} is {pins[key][2]} on the schematic ({ref} pin {pins[key][1]}).")
        quiet = circuit.GROUND
        for key, (r, n, netname) in sorted(pins.items()):
            label = avr.get(key, key) if fam == "avr" else key
            if netname and not quiet.match(netname) and label not in used and not netname.startswith("Net-("):
                say("info", f"{label} ({netname} on the schematic) is not used in the code.")
    elif kc.files(project):
        say("info", "The microcontroller was not found on the schematic, so the pins were not compared with it.")
    for k, v in ((build_result or {}).get("sizes") or {}).items():
        if v["percent"] >= 90:
            say("warning", f"{'RAM' if k == 'ram' else 'Flash'} is {v['percent']:g}% full.")
    for w in ((build_result or {}).get("warnings") or [])[:10]:
        say("warning", f"Compiler: {w['file']}:{w['line']}: {w['text']}")
    return out


# ---------- the AI writes the code

def _context(project, s):
    name, platform, _, fam, _ = BOARDS[s["board"]]
    out = brain.brief(project)
    for doc in ("FIRMWARE.md", "ELECTRONICS.md", "TECHNICAL.md"):
        try:
            out += f"\n\n--- {doc}\n" + pj.locate(project, doc).read_text(encoding="utf-8")[:2500]
        except OSError:
            pass
    out += f"\n\nBoard: {name}. PlatformIO platform {platform}, framework {s['framework']}."
    pins, ref = pin_map(project, fam)
    wired = [(k, v) for k, v in sorted(pins.items()) if v[2] and not circuit.GROUND.match(v[2])]
    if wired:
        avr = {v: k for k, v in UNO.items()}
        out += f"\n\nThe schematic's connections of the microcontroller ({ref}):\n" + "\n".join(
            f"- {avr.get(k, k) if fam == 'avr' else k}: {v[2]}" for k, v in wired[:60])
    return out[:9000]


def code_in(text, framework):
    blocks = list(re.finditer(r"```[ \t]*(?:c\+\+|cpp|c|arduino|ino)?[ \t]*\n(.*?)```", text, re.S | re.I))
    if blocks:
        b = max(blocks, key=lambda m: len(m.group(1)))
        return b.group(1).strip() + "\n", text[b.end():].strip()[:600]
    if re.search(r"void\s+(setup|loop|app_main)\s*\(", text):
        return text.strip() + "\n", ""
    return "", ""


def _errors_for_model(project, r):
    """The build's errors, with the line of code each one is about."""
    main = folder(project) / main_file(project)
    try:
        lines = main.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    out = []
    for e in r["errors"][:10]:
        where = f"{e['file']}:{e['line']}: " if e["file"] else ""
        code = f"\n    {lines[e['line'] - 1].strip()}" if e["file"].startswith("src/main") and 0 < e["line"] <= len(lines) else ""
        out.append(f"{where}{e['text']}{code}")
    if any("No such file or directory" in e["text"] for e in r["errors"]):
        out.append("Only the framework's own libraries are installed; no others can be added. Write it without them.")
    return "\n".join(out)


def write(project, request, progress, stop=lambda: False):
    """The AI writes the main file (new, or a change to it). It is built; the errors go back to the model, up to three
    times. The last code is kept either way, so it can be fixed by hand."""
    s = state(project)
    if not s.get("board"):
        raise pj.Bad("Choose the board first.")
    request = str(request).strip()
    if not request:
        raise pj.Bad("Describe what the firmware should do, or the change.")
    main_rel = main_file(project)
    main = folder(project) / main_rel
    now = main.read_text(encoding="utf-8") if main.exists() else ""
    starter = now.strip() == STARTERS[s["framework"]].strip()
    lang = "C" if s["framework"] == "espidf" else "C++ (Arduino)"
    if now and not starter:
        task = (f"{main_rel} now:\n```cpp\n{now[:60_000]}\n```\n\nChange it: {request}\n\nKeep everything else as it is. "
                f"Give the whole {main_rel} again, in {lang}.")
    else:
        task = f"Write {main_rel} in {lang}: {request}"
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _context(project, s) + "\n\n" + task}]
    r, notes = None, ""
    for n in range(1, TRIES + 1):
        if stop():
            raise Trouble("Stopped.")
        progress("Writing the code" if n == 1 else f"Fixing the code (try {n} of {TRIES})")
        text = brain.chat("code", msgs, limit=6000, stop=stop)
        code, notes = code_in(text, s["framework"])
        if not code:
            msgs += [{"role": "assistant", "content": text[:20_000]},
                     {"role": "user", "content": f"There was no code. Give the whole {main_rel} in one code block."}]
            continue
        if main.exists():
            pj.keep_version(project, f"{FOLDER}/{main_rel}", main.read_bytes())
        config.atomic_write(main, code, 0o660)
        why = refused(project)
        if why:
            r = {"ok": False, "errors": [{"file": main_rel, "line": 0, "text": why}], "warnings": [], "sizes": {},
                 "checks": [], "time": time.time()}
            _keep(project, build=r)
        else:
            r = build(project, progress, stop)
        if r["ok"]:
            break
        msgs += [{"role": "assistant", "content": text[:60_000]},
                 {"role": "user", "content": "The build failed:\n" + _errors_for_model(project, r) + f"\n\nFix it and give the whole {main_rel} again."}]
    history = (s.get("history") or []) + [{"ask": request, "time": time.time(), "ok": bool(r and r["ok"]), "tries": n}]
    _keep(project, history=history[-30:], notes=notes)
    pj.update_card(project)
    if not r:
        raise Trouble("The model gave no code. Try again, or pick a bigger model for code in Settings.")
    return {**view(project), "tries": n}


# ---------- the board on the USB port

def ports():
    """The serial ports PlatformIO sees: [{port, description}]."""
    if not binary():
        return []
    try:
        code, log = pio(["device", "list", "--serial", "--json-output"], timeout=60)
        got = json.loads(log[log.find("["):]) if "[" in log else []
    except (Trouble, ValueError):
        return []
    return [{"port": str(x.get("port", "")), "description": str(x.get("description", ""))[:120]}
            for x in got if isinstance(x, dict) and PORT.match(str(x.get("port", "")))]


def stlink_trouble(log):
    """What an ST-Link problem in OpenOCD's output means, or ''."""
    low = log.lower()
    if "unexpected idcode" in low or ("expected" in low and "idcode" in low and "0x1ba01477" in low):
        return ("The chip answered with another ID than a real STM32: it is most likely a copy (CKS32, CS32, GD32 or APM32), "
                "common on cheap Blue Pills. Real STM32 boards work; this program does not yet set OpenOCD up for copies. "
                "Copy the last lines of the output so the setting can be added.")
    if "stlink version" in low and ("old" in low or "unsupported" in low) or "firmware version" in low and "update" in low:
        return "The ST-Link's own firmware is too old. Update it with ST's ST-LinkUpgrade tool on a PC, then try again."
    if "init mode failed" in low or "unable to connect to the target" in low or "target voltage may be too low" in low:
        return ("The ST-Link did not reach the chip. Check SWDIO, SWCLK, GND and 3.3 V (and that the board has power). If "
                "the code turned the SWD pins into other pins, hold the board's RESET button, start, and let go of it "
                "when the output says it is connecting; or set BOOT0 to 1 for one upload.")
    if "no stlink" in low or "open failed" in low and "stlink" in low or "unable to open hla" in low:
        return "The ST-Link was not found. Plug it in again (another USB port, no hub), then try again."
    return ""


def upload(project, port, progress, stop=lambda: False):
    s = state(project)
    if not (s.get("build") or {}).get("ok"):
        raise pj.Bad("Build it first: only firmware that builds is uploaded.")
    if port and not PORT.match(port):
        raise pj.Bad("Choose the board's port from the list.")
    why = refused(project)
    if why:
        raise pj.Bad(why)
    progress("Uploading")
    lines = []

    def each(line):
        lines.append(line)
        progress(partial="\n".join(lines[-30:]))
    args = ["run", "-d", str(folder(project)), "-t", "upload"] + (["--upload-port", port] if port else [])
    code, log = pio(args, each=each, stop=stop)
    if code == 0:
        _keep(project, uploaded=time.time())
        return {"ok": True, "port": port}
    low = log.lower()
    if "permission denied" in low or "access denied" in low or "libusb_open() failed" in low:
        why = "Engineering may not use the USB port. Run the installer with --firmware, then unplug and plug in the board."
    elif "could not open port" in low or "no such file" in low or "not found" in low and "port" in low:
        why = "The board's port was not found. Check the cable (some only charge), then pick the port again."
    elif "failed to connect" in low or "wrong boot mode" in low:
        why = "The board did not answer. Hold its BOOT button while the upload starts, then try again."
    elif stlink_trouble(log):
        why = stlink_trouble(log)
    elif "init mode: under reset" in low or "stlink" in low and "error" in low:
        why = "The ST-Link probe did not reach the chip. Check the SWDIO, SWCLK, GND and 3.3 V wires."
    elif OFFLINE.search(log):
        why = "The upload tool for this board is not installed. Run: sudo bash install.sh --firmware"
    else:
        why = "The upload failed: " + log.strip()[-400:]
    raise Trouble(why)


def open_serial(port, baud):
    import serial  # pyserial
    return serial.Serial(port, baud, timeout=0.3)


def monitor(project, port, baud, seconds, progress, stop=lambda: False):
    """Reads what the board prints, for up to `seconds`. The text is kept for the AI and the chat."""
    if not PORT.match(str(port)):
        raise pj.Bad("Choose the board's port from the list.")
    if int(baud) not in BAUDS:
        raise pj.Bad("Choose a speed from the list.")
    seconds = max(3, min(int(seconds), 300))
    try:
        s = open_serial(port, int(baud))
    except Exception as e:  # noqa: BLE001 - pyserial raises its own kinds
        low = str(e).lower()
        if "permission" in low or "access" in low:
            raise Trouble("Engineering may not use the USB port. Run the installer with --firmware.")
        raise Trouble(f"The port could not be opened: {str(e)[:200]}")
    got, start = bytearray(), time.time()
    progress(f"Listening on {port} for {seconds} seconds")
    try:
        while time.time() - start < seconds and not stop() and len(got) < 200_000:
            chunk = s.read(4096)
            if chunk:
                got += chunk
                progress(partial=got.decode("utf-8", "replace")[-6000:])
    finally:
        s.close()
    text = got.decode("utf-8", "replace")
    _keep(project, serial={"port": port, "baud": int(baud), "text": text[-20_000:], "time": time.time()})
    return {"text": text, "port": port}


def view(project):
    s = state(project)
    d = folder(project)
    main = d / main_file(project) if s.get("board") else None
    return {**status(), "boards": [{"id": k, "name": v[0], "frameworks": list(v[2]), "uploads": [[u, UPLOADS[u]] for u in v[4]],
                                    "family": INSTALL[v[1]], "ready": v[1] in families()} for k, v in BOARDS.items()],
            "board": s.get("board", ""), "framework": s.get("framework", ""), "upload": s.get("upload", ""),
            "main": main_file(project) if main else "", "code": main.read_text(encoding="utf-8") if main and main.exists() else "",
            "files": [p for p, _ in sources(project)], "build": s.get("build"), "history": s.get("history", [])[-10:],
            "notes": s.get("notes", ""), "serial": s.get("serial"), "uploaded": s.get("uploaded"), "bauds": list(BAUDS)}


def save_code(project, code):
    s = state(project)
    if not s.get("board"):
        raise pj.Bad("Choose the board first.")
    rel = main_file(project)
    main = folder(project) / rel
    if main.exists():
        pj.keep_version(project, f"{FOLDER}/{rel}", main.read_bytes())
    config.atomic_write(main, str(code), 0o660)
