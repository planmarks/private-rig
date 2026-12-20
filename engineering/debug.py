"""Firmware debugging: step through the code on the chip with a debug probe, and read crashes without one.

With a probe, PlatformIO builds a debug version, loads it and starts GDB with the probe's server (OpenOCD). This
program talks to GDB in its machine interface (MI): breakpoints, continue, pause, steps, the call stack, variables
and expressions. Only commands this program makes are sent to GDB; expressions typed in are limited to names,
fields, indexes, numbers and simple arithmetic, because GDB expressions can do more than read the chip.

Without a probe: an ESP32 that crashes prints a backtrace on the serial port ("Guru Meditation Error ... Backtrace:
0x400d1f2a:0x3ffb1f60 ..."). The addresses are turned into functions and lines with the toolchain's addr2line and the
ELF file of the last build. The AI can explain a stop or a crash from the code, the stack and the serial output."""
import collections
import glob
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import brain
from . import firmware as fw
from . import projects as pj
from .brain import ENGINEER, Trouble

PROBES = {
    "esp-prog": "ESP-PROG (JTAG)",
    "esp-builtin": "The chip's own USB (built-in JTAG)",
    "stlink": "ST-Link",
    "cmsis-dap": "Raspberry Pi Debug Probe or Picoprobe (CMSIS-DAP)",
}
BOARD_PROBES = {
    "esp32dev": ("esp-prog",), "esp32-s3-devkitc-1": ("esp-builtin", "esp-prog"), "esp32-c3-devkitm-1": ("esp-builtin", "esp-prog"),
    "bluepill_f103c8": ("stlink",), "blackpill_f411ce": ("stlink",), "nucleo_f401re": ("stlink",), "pico": ("cmsis-dap",),
}
WIRING = {
    ("esp32", "esp-prog"): "ESP-PROG's JTAG header to GPIO 12 (TDI), 13 (TCK), 14 (TMS), 15 (TDO) and GND. Those pins can "
                           "then not be used by the code.",
    ("esp32s3", "esp-builtin"): "A USB cable to the DevKitC's port marked USB (not UART).",
    ("esp32s3", "esp-prog"): "ESP-PROG's JTAG header to GPIO 39 (TCK), 40 (TDO), 41 (TDI), 42 (TMS) and GND.",
    ("esp32c3", "esp-builtin"): "The DevKitM-1's USB port is a serial bridge: wire a USB cable to GPIO 18 (D−), 19 (D+), 5 V and GND.",
    ("esp32c3", "esp-prog"): "ESP-PROG's JTAG header to GPIO 4 (TMS), 5 (TDI), 6 (TCK), 7 (TDO) and GND.",
    ("stm32", "stlink"): "ST-Link to SWDIO, SWCLK, GND and 3.3 V (the Nucleo has its own on the board).",
    ("rp2040", "cmsis-dap"): "The probe's SWD cable to the Pico's three DEBUG pins (SWCLK, GND, SWDIO).",
}
BREAKPOINTS = {"esp32": 2, "esp32s3": 2, "esp32c3": 8, "stm32": 6, "rp2040": 4}  # hardware breakpoints in the chip
START_SECONDS = 600  # a debug build of a new board, and loading it
STEP_SECONDS = 15
IDLE = 1800  # a session nobody uses for this long is ended
EXPR = re.compile(r"^[A-Za-z_][\w]*(?:\s*(?:\.|->)\s*[A-Za-z_]\w*|\s*\[\s*\w{1,12}\s*\])*"
                  r"(?:\s*[-+*/%&|^<>=!]{1,2}\s*(?:[A-Za-z_]\w*(?:\s*(?:\.|->)\s*[A-Za-z_]\w*|\s*\[\s*\w{1,12}\s*\])*|\d[\w.]*))*$")
EXPLAIN = (ENGINEER + " You help debug microcontroller firmware. From the code, where the program stopped, the call "
           "stack, the variables and what the board printed, say in plain words what most likely happened and why, "
           "then the smallest change that fixes it, with the line. If it is not clear, say what to look at next "
           "(a breakpoint, a variable, a wire to measure). Be short.")


def probes_for(board):
    return list(BOARD_PROBES.get(board, ()))


# ---------- GDB's machine interface (MI)

def _cstring(s, i):
    """s[i] is the opening quote. Returns (text, index after the closing quote)."""
    out, i = [], i + 1
    esc = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "e": "\x1b"}
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt in "01234567":
                m = re.match(r"[0-7]{1,3}", s[i + 1:])
                out.append(chr(int(m.group(0), 8)))
                i += 1 + len(m.group(0))
                continue
            out.append(esc.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), i


def _value(s, i):
    if i >= len(s):
        return "", i
    if s[i] == '"':
        return _cstring(s, i)
    if s[i] in "{[":
        close = "}" if s[i] == "{" else "]"
        i += 1
        items, keyed = [], {}
        while i < len(s) and s[i] != close:
            m = re.match(r"([\w-]+)=", s[i:])
            if m:
                i += len(m.group(0))
                v, i = _value(s, i)
                items.append((m.group(1), v))
            else:
                v, i = _value(s, i)
                items.append((None, v))
            if i < len(s) and s[i] == ",":
                i += 1
        i += 1
        if close == "}":
            for k, v in items:
                keyed[k] = v
            return keyed, i
        if items and all(k for k, _ in items):  # [frame={...},frame={...}]
            return [v for _, v in items], i
        return [v for _, v in items], i
    m = re.match(r"[^,}\]]*", s[i:])
    return m.group(0), i + len(m.group(0))


def _results(s):
    out, i = {}, 0
    while i < len(s):
        m = re.match(r"([\w-]+)=", s[i:])
        if not m:
            break
        i += len(m.group(0))
        v, i = _value(s, i)
        if m.group(1) in out:  # bkpt=...,bkpt=...: keep them all
            out[m.group(1)] = (out[m.group(1)] if isinstance(out[m.group(1)], list) else [out[m.group(1)]]) + [v]
        else:
            out[m.group(1)] = v
        if i < len(s) and s[i] == ",":
            i += 1
    return out


RECORD = re.compile(r"^(\d*)([\^*=+~@&])(.*)$")


def parse_mi(line):
    """One line of GDB/MI output: (token or None, kind, class or text, results). None for lines that are not MI."""
    line = line.rstrip("\r\n")
    if line.strip() == "(gdb)":
        return None
    m = RECORD.match(line)
    if not m:
        return None
    token, kind, rest = m.group(1), m.group(2), m.group(3)
    if kind in "~@&":
        if not rest.startswith('"'):
            return None
        return (None, kind, _cstring(rest, 0)[0], {})
    cls, _, tail = rest.partition(",")
    if not re.match(r"^[\w-]+$", cls):
        return None
    return (int(token) if token else None, kind, cls, _results(tail))


def mi_quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------- one debug session (one at a time: there is one probe)

_lock = threading.Lock()
_session = None


class Session:
    def __init__(self, project, cmd, cwd, env):
        self.project, self.cwd = project, Path(cwd)
        self.state, self.reason, self.frame, self.snapshot = "starting", "", None, None
        self.log = collections.deque(maxlen=400)
        self.console = collections.deque(maxlen=300)
        self.results, self.token, self.used = {}, 0, time.time()
        self.cond = threading.Condition()
        self.busy = threading.Lock()
        self.breaks = {}  # (file, line) -> GDB's number
        self.watches = []
        kw = {"start_new_session": True} if os.name == "posix" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        try:
            self.p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding="utf-8", errors="replace", env=env, bufsize=1, **kw)
        except OSError as e:
            raise Trouble(f"The debugger did not start: {e}")
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._idle, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            r = parse_mi(line)
            with self.cond:
                if r is None:
                    if line.strip() and line.strip() != "(gdb)":
                        self.log.append(line.rstrip()[:500])
                elif r[1] in "~@":
                    self.console.append(r[2])
                elif r[1] == "&":
                    self.log.append(r[2].rstrip()[:500])
                elif r[1] == "^" and r[0] is not None:
                    self.results[r[0]] = (r[2], r[3])
                    if r[2] == "running":
                        self.state = "running"
                elif r[1] == "*" and r[2] == "running":
                    self.state, self.snapshot = "running", None
                elif r[1] == "*" and r[2] == "stopped":
                    self.state, self.snapshot = "stopped", None
                    self.reason = r[3].get("reason", "") or ("signal " + r[3].get("signal-name", "")).strip()
                    self.signal = r[3].get("signal-meaning", "")
                    self.frame = r[3].get("frame") if isinstance(r[3].get("frame"), dict) else None
                    if self.reason == "exited-normally" or self.reason.startswith("exited"):
                        self.state = "ended"
                self.cond.notify_all()
        with self.cond:
            self.state = "ended"
            self.cond.notify_all()

    def _idle(self):
        while self.alive():
            time.sleep(30)
            if time.time() - self.used > IDLE:
                self.close()

    def alive(self):
        return self.p.poll() is None

    def send(self, command, timeout=20):
        """Sends one MI command and waits for its answer: (class, results). GDB's errors become Trouble."""
        if not self.alive():
            raise Trouble("The debugger has stopped. Start debugging again.")
        self.used = time.time()
        with self.cond:
            self.token += 1
            t = self.token
        try:
            self.p.stdin.write(f"{t}{command}\n")
            self.p.stdin.flush()
        except OSError:
            raise Trouble("The debugger has stopped. Start debugging again.")
        end = time.time() + timeout
        with self.cond:
            while t not in self.results:
                left = end - time.time()
                if left <= 0 or not self.alive():
                    raise Trouble("The debugger did not answer." if self.alive() else "The debugger has stopped.")
                self.cond.wait(min(left, 1))
            cls, res = self.results.pop(t)
        if cls == "error":
            raise Trouble("GDB: " + str(res.get("msg", "it refused"))[:300])
        return cls, res

    def wait_stop(self, timeout):
        end = time.time() + timeout
        with self.cond:
            while self.state in ("running", "starting") and self.alive() and time.time() < end:
                self.cond.wait(min(end - time.time(), 1))
        return self.state

    def close(self):
        try:
            if self.alive():
                try:
                    if self.state == "running":
                        self.p.stdin.write("-exec-interrupt\n")
                    self.p.stdin.write("-gdb-exit\n")
                    self.p.stdin.flush()
                except OSError:
                    pass
                try:
                    self.p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if self.p.poll() is None:
                try:
                    if os.name == "posix":
                        os.killpg(self.p.pid, signal.SIGKILL)  # pio, GDB and OpenOCD together
                    else:
                        self.p.kill()
                except OSError:
                    pass
            with self.cond:
                self.state = "ended"
                self.cond.notify_all()


def current(project=None):
    s = _session
    if s and s.state == "ended" and not s.alive():
        return None if project is None or s.project != project else s
    if s and project is not None and s.project != project:
        return None
    return s


def _relpath(session, path):
    """A path in the firmware folder, or '' for the framework's and the compiler's own files."""
    if not path:
        return ""
    try:
        return Path(path).resolve().relative_to(session.cwd.resolve()).as_posix()
    except (ValueError, OSError):
        return ""


def _frame(session, f):
    f = f if isinstance(f, dict) else {}
    full = f.get("fullname") or f.get("file") or ""
    return {"func": str(f.get("func", "??"))[:120], "file": _relpath(session, full), "name": os.path.basename(full)[:120],
            "line": int(f["line"]) if str(f.get("line", "")).isdigit() else 0, "level": int(f.get("level", 0) or 0),
            "addr": str(f.get("addr", ""))[:20]}


def _snapshot(s, level=0):
    """Where it stopped: the call stack, the variables of the chosen frame, the watched expressions."""
    _, r = s.send("-stack-list-frames 0 19", STEP_SECONDS)
    frames = [_frame(s, f) for f in (r.get("stack") or []) if isinstance(f, dict)]
    level = level if 0 <= level < len(frames) else 0
    vars_ = []
    try:
        s.send(f"-stack-select-frame {level}", STEP_SECONDS)
        _, r = s.send("-stack-list-variables --simple-values", STEP_SECONDS)
        for v in (r.get("variables") or [])[:60]:
            if isinstance(v, dict):
                vars_.append({"name": str(v.get("name", ""))[:80], "type": str(v.get("type", ""))[:80],
                              "value": str(v.get("value", "{…}"))[:300], "arg": v.get("arg") == "1"})
    except Trouble as e:
        vars_ = [{"name": "", "type": "", "value": str(e), "arg": False}]
    watches = []
    for w in s.watches:
        try:
            _, r = s.send("-data-evaluate-expression " + mi_quote(w), STEP_SECONDS)
            watches.append({"expr": w, "value": str(r.get("value", ""))[:300]})
        except Trouble as e:
            watches.append({"expr": w, "value": str(e).removeprefix("GDB: "), "bad": True})
    s.snapshot = {"frames": frames, "level": level, "variables": vars_, "watches": watches}
    return s.snapshot


def view(project):
    st = fw.state(project)
    board = st.get("board", "")
    fam = fw.BOARDS[board][3] if board in fw.BOARDS else ""
    out = {"probes": [[p, PROBES[p]] for p in probes_for(board)], "probe": st.get("probe", ""),
           "wiring": {p: WIRING.get((fam, p), "") for p in probes_for(board)}, "limit": BREAKPOINTS.get(fam, 0),
           "breakpoints": [b for b in st.get("breakpoints", [])], "watches": st.get("watches", []),
           "crash": crash_in(project), "explained": st.get("explained")}
    s = current(project)
    other = _session if _session and _session.project != project and _session.state != "ended" else None
    out["elsewhere"] = other.project if other else ""
    if not s:
        out["session"] = None
        return out
    sess = {"state": s.state, "reason": s.reason, "signal": getattr(s, "signal", ""), "log": list(s.log)[-60:],
            "console": "".join(s.console)[-4000:], "frame": _frame(s, s.frame) if s.frame else None}
    if s.state == "stopped" and s.alive():
        if s.snapshot is None and s.busy.acquire(timeout=STEP_SECONDS):
            try:
                _snapshot(s)
            except Trouble:
                pass
            finally:
                s.busy.release()
        sess["at"] = s.snapshot
    out["session"] = sess
    return out


def set_probe(project, probe):
    st = fw.state(project)
    if probe not in probes_for(st.get("board", "")):
        raise pj.Bad("Choose a debug probe from the list for this board.")
    fw._keep(project, probe=probe)
    return view(project)


def _check_place(project, file, line):
    file = str(file).replace("\\", "/").strip()
    if not re.match(r"^(?:src|include|lib)/[\w./ -]{1,200}$", file) or ".." in file.split("/"):
        raise pj.Bad("Breakpoints go in the firmware's own files.")
    p = fw.folder(project) / file
    if not p.is_file():
        raise pj.Bad("There is no such file.")
    n = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
    if not isinstance(line, int) or not 0 < line <= n:
        raise pj.Bad("There is no such line.")
    return file


def toggle_break(project, file, line):
    """Adds or removes a breakpoint. Kept for the next session; in a stopped session it changes at once."""
    file = _check_place(project, file, line)
    st = fw.state(project)
    have = [b for b in st.get("breakpoints", []) if isinstance(b, dict)]
    on = not any(b["file"] == file and b["line"] == line for b in have)
    fam = fw.BOARDS[st["board"]][3] if st.get("board") in fw.BOARDS else ""
    if on and len(have) >= max(BREAKPOINTS.get(fam, 4), 1):
        raise pj.Bad(f"This chip has only {BREAKPOINTS.get(fam, 4)} breakpoints. Remove one first.")
    s = current(project)
    if s and s.alive():
        if s.state == "running":
            raise pj.Bad("Pause it first to change breakpoints.")
        with s.busy:
            if on:
                _, r = s.send("-break-insert " + mi_quote(f"{(fw.folder(project) / file).as_posix()}:{line}"))
                b = r.get("bkpt") if isinstance(r.get("bkpt"), dict) else (r.get("bkpt") or [{}])[0]
                s.breaks[(file, line)] = str(b.get("number", ""))
            elif (file, line) in s.breaks:
                s.send(f"-break-delete {s.breaks.pop((file, line))}")
    have = [b for b in have if not (b["file"] == file and b["line"] == line)] + ([{"file": file, "line": line}] if on else [])
    fw._keep(project, breakpoints=have)
    return view(project)


def set_watches(project, exprs):
    out = []
    for e in exprs[:10]:
        e = str(e).strip()
        if not e:
            continue
        if len(e) > 120 or not EXPR.match(e) or "$" in e:
            raise pj.Bad(f"“{e[:40]}” is not something to watch here: use names, fields (a.b, p->c), indexes [3], numbers and + - * / < > ==.")
        out.append(e)
    fw._keep(project, watches=out)
    s = current(project)
    if s:
        s.watches = out
        s.snapshot = None
    return view(project)


def _command(project):
    cmd = fw.binary()
    if not cmd:
        raise Trouble("PlatformIO is not installed on this computer. Run the installer with --firmware: sudo bash install.sh --firmware")
    return cmd + ["debug", "-d", str(fw.folder(project)), "--interface=gdb", "--", "--interpreter=mi2", "-q", "-nx"]


def why_failed(log):
    low = log.lower()
    if fw.stlink_trouble(log):
        return fw.stlink_trouble(log)
    if "libusb_error_access" in low or "permission denied" in low or "libusb_open() failed" in low:
        return "Engineering may not use the probe. Run the installer with --firmware, then unplug and plug in the probe."
    if any(k in low for k in ("unable to open ftdi", "no device found", "open failed", "error: no cmsis-dap device",
                              "could not find", "unable to find a matching", "no stlink", "error: open failed", "esp_usb_jtag: could not find")):
        return "The debug probe was not found. Check that it is plugged in, and the wires to the chip."
    if any(k in low for k in ("target not examined", "error: jtag scan chain", "all ones", "init mode", "failed to read memory",
                              "unable to connect", "could not connect")):
        return "The probe is there, but it did not reach the chip. Check the debug wires, GND, and that the board has power."
    if fw.OFFLINE.search(log) or "tool manager: installing" in low:
        return "The debug tools for this board are not installed. Run the installer again: sudo bash install.sh --firmware"
    if re.search(r"error:|\*\*\* \[", log, re.I) and "debug" not in low[-300:]:
        return "The debug build failed. Build it in the Build section to see the errors."
    return "The debugger stopped: " + log.strip()[-400:]


def start(project, progress, stop=lambda: False):
    """Builds the debug version, loads it with the probe and stops at the start of the program."""
    global _session
    st = fw.state(project)
    if not st.get("board"):
        raise pj.Bad("Choose the board first.")
    if not probes_for(st["board"]):
        raise pj.Bad("Step-by-step debugging is not set up for this board here. Use the serial output, and the crash reading.")
    probe = st.get("probe") or probes_for(st["board"])[0]
    why = fw.refused(project)
    if why:
        raise pj.Bad(why)
    with _lock:
        if _session and _session.alive():
            if _session.project != project:
                raise pj.Bad(f"Debugging is running for {_session.project}. Stop it there first.")
            _session.close()
        fw._keep(project, probe=probe)
        fw.write_ini(project)
        _session = s = Session(project, _command(project), fw.folder(project), fw._env())
    s.watches = [w for w in st.get("watches", []) if isinstance(w, str)]
    progress("Building the debug version and loading it with the probe (the first time takes minutes)")
    end = time.time() + START_SECONDS
    shown = 0
    while time.time() < end and s.alive() and s.state == "starting":
        if stop():
            s.close()
            raise Trouble("Stopped.")
        s.wait_stop(1)
        if len(s.log) != shown:
            shown = len(s.log)
            progress(partial="\n".join(list(s.log)[-30:]))
    if s.state != "stopped":
        log = "\n".join(s.log)
        s.close()
        raise Trouble(why_failed(log) if log else "The debugger did not start in time.")
    progress("Setting the breakpoints")
    with s.busy:
        problems = []
        for b in st.get("breakpoints", []):
            try:
                _check_place(project, b["file"], b["line"])
                _, r = s.send("-break-insert " + mi_quote(f"{(fw.folder(project) / b['file']).as_posix()}:{b['line']}"))
                bk = r.get("bkpt") if isinstance(r.get("bkpt"), dict) else (r.get("bkpt") or [{}])[0]
                s.breaks[(b["file"], b["line"])] = str(bk.get("number", ""))
            except (Trouble, pj.Bad, KeyError, TypeError) as e:
                problems.append(f"{b.get('file')}:{b.get('line')}: {e}")
        _snapshot(s)
    return {**view(project), "problems": problems}


EXEC = {"continue": "-exec-continue", "next": "-exec-next", "step": "-exec-step", "finish": "-exec-finish"}


def act(project, what, level=0):
    """continue, next (step over), step (into), finish (out), pause, frame (choose a level of the stack), end."""
    s = current(project)
    if what == "end":
        if s:
            s.close()
        return view(project)
    if not s or not s.alive():
        raise pj.Bad("Debugging is not running. Start it first.")
    if what == "pause":
        if s.state == "running":
            s.send("-exec-interrupt", STEP_SECONDS)
            s.wait_stop(STEP_SECONDS)
        return view(project)
    if s.state == "running":
        raise pj.Bad("It is running. Pause it first.")
    with s.busy:
        if what == "frame":
            _snapshot(s, int(level))
            return view(project)
        if what not in EXEC:
            raise pj.Bad("That is not a debugger step.")
        s.send(EXEC[what], STEP_SECONDS)
        if what != "continue":
            s.wait_stop(STEP_SECONDS)
        elif s.wait_stop(1.5) == "running":
            return view(project)
    return view(project)


# ---------- crashes, from the serial output (no probe needed)

GURU = re.compile(r"Guru Meditation Error:\s*(.+)")
BACKTRACE = re.compile(r"Backtrace:\s*((?:0x[0-9a-fA-F]{8}:0x[0-9a-fA-F]{8}\s*)+)")
RISCV = re.compile(r"\b(MEPC|RA)\s*:\s*(0x[0-9a-fA-F]{8})")
OTHER = re.compile(r"(?m)^.*(?:abort\(\) was called|Stack canary watchpoint triggered|\*\*\*ERROR\*\*\* A stack overflow|"
                   r"Task watchdog got triggered|Brownout detector was triggered|assert failed:|rst:0x[0-9a-f]+ \(\w+\)).*$")
REASONS = {
    "LoadProhibited": "The code read from an address that is not memory: usually a NULL or wrong pointer.",
    "StoreProhibited": "The code wrote to an address that is not memory: usually a NULL or wrong pointer.",
    "IllegalInstruction": "The chip found no valid instruction: often a function pointer gone wrong, or a function that "
                          "should return a value and does not.",
    "InstrFetchProhibited": "The chip jumped to an address that is not code: a bad function pointer or a broken stack.",
    "LoadStoreAlignment": "A value was read or written at an address it cannot be at: a cast of a byte buffer to a bigger type.",
    "IntegerDivideByZero": "A division by zero.",
    "Unhandled debug exception": "A breakpoint or watchpoint fired with no debugger attached, often a stack overflow.",
    "Interrupt wdt timeout": "An interrupt ran too long, or the code blocked with interrupts off.",
    "Load access fault": "The code read from an address that is not memory: usually a NULL or wrong pointer.",
    "Store access fault": "The code wrote to an address that is not memory: usually a NULL or wrong pointer.",
    "Illegal instruction": "The chip found no valid instruction: often a bad function pointer.",
}


def find_crash(text):
    """The last crash in serial text: {reason, explained, addresses, lines} or None."""
    text = str(text or "")
    g = list(GURU.finditer(text))
    o = list(OTHER.finditer(text))
    b = list(BACKTRACE.finditer(text))
    if not g and not b and not o:
        return None
    start = max([m.start() for m in g + o] or [b[-1].start()])
    tail = text[start:start + 6000]
    reason = (GURU.search(tail).group(1).strip() if GURU.search(tail) else o[-1].group(0).strip() if o else "A crash")[:200]
    explained = next((v for k, v in REASONS.items() if k.lower() in reason.lower()), "")
    if not explained and ("stack overflow" in reason.lower() or "canary" in reason.lower()):
        explained = "A task used more stack than it has: a big local array, or calls that go too deep. Make the array static or give the task more stack."
    if "watchdog" in reason.lower() and not explained:
        explained = "A task did not give the processor back in time: a loop that never waits (add delay() or vTaskDelay())."
    if "brownout" in reason.lower():
        explained = "The supply voltage dropped: a weak USB port or cable, or a load (Wi-Fi, a motor) that pulls too much current."
    addrs = []
    m = BACKTRACE.search(tail)
    if m:
        addrs = [p.split(":")[0].lower() for p in m.group(1).split()]
    else:
        addrs = [a.lower() for k, a in RISCV.findall(tail) if k == "MEPC"] + [a.lower() for k, a in RISCV.findall(tail) if k == "RA"]
    lines = text[max(0, start - 1500):start + 2500]
    return {"reason": reason, "explained": explained, "addresses": addrs[:24], "text": lines[-4000:]}


def addr2line():
    """The toolchain's addr2line for the board's chip, or None."""
    own = os.environ.get("LOCALAI_ADDR2LINE")
    if own:
        return [sys.executable, own] if own.endswith(".py") else [own]
    return None


def _addr2line_for(board):
    own = addr2line()
    if own:
        return own
    fam = fw.BOARDS[board][3]
    want = {"esp32": ("xtensa-esp32-elf", "xtensa-esp-elf"), "esp32s3": ("xtensa-esp32s3-elf", "xtensa-esp-elf"),
            "esp32c3": ("riscv32-esp-elf",)}.get(fam, ())
    for prefix in want:
        hits = sorted(glob.glob(str(fw.core_dir() / "packages" / "toolchain-*" / "bin" / f"{prefix}-addr2line*")))
        if hits:
            return [hits[0]]
    return None


def elf(project):
    st = fw.state(project)
    p = fw.folder(project) / ".pio" / "build" / st.get("board", "x") / "firmware.elf"
    return p if p.is_file() else None


def decode(project, addresses):
    """[{addr, func, file, name, line, code}] for the addresses, from the last build's ELF file."""
    st = fw.state(project)
    tool, e = _addr2line_for(st.get("board", "")) if st.get("board") in fw.BOARDS else None, elf(project)
    if not tool or not e:
        return []
    addrs = [a for a in addresses if re.match(r"^0x[0-9a-f]{8}$", a)]
    if not addrs:
        return []
    try:
        r = subprocess.run(tool + ["-pfiaC", "-e", str(e)] + addrs, capture_output=True, text=True, timeout=30,
                           encoding="utf-8", errors="replace", env=fw._env())
    except (OSError, subprocess.TimeoutExpired):
        return []
    out, root = [], fw.folder(project).resolve()
    for line in r.stdout.splitlines():
        m = re.match(r"^(0x[0-9a-f]+):\s*(.+?) at (.+?):(\d+|\?)", line.strip())
        if not m:
            m2 = re.match(r"^(0x[0-9a-f]+):\s*(.+)$", line.strip())
            if m2:
                out.append({"addr": m2.group(1), "func": m2.group(2)[:120], "file": "", "name": "", "line": 0, "code": ""})
            continue
        path, ln = m.group(3), int(m.group(4)) if m.group(4).isdigit() else 0
        try:
            rel = Path(path).resolve().relative_to(root).as_posix()
        except (ValueError, OSError):
            rel = ""
        code = ""
        if rel and ln:
            try:
                code = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()[ln - 1].strip()[:200]
            except (OSError, IndexError):
                pass
        out.append({"addr": m.group(1), "func": m.group(2)[:120], "file": rel, "name": os.path.basename(path)[:120], "line": ln, "code": code})
    return out[:24]


def crash_in(project):
    """The crash in the last serial output, decoded, or None."""
    st = fw.state(project)
    c = find_crash((st.get("serial") or {}).get("text", ""))
    if not c:
        return None
    c["frames"] = decode(project, c["addresses"])
    built, up = (st.get("build") or {}).get("time", 0), st.get("uploaded") or 0
    c["stale"] = bool(built and up and built > up + 1)  # built again after the upload: the lines may not match
    c.pop("text", None)
    return c


# ---------- the AI explains

def _code_around(project, file, line, n=12):
    try:
        lines = (fw.folder(project) / file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    a, b = max(1, line - n), min(len(lines), line + n)
    return "\n".join(f"{'>' if i == line else ' '}{i:5} {lines[i - 1]}" for i in range(a, b + 1))


def explain(project, what, question, progress, stop=lambda: False):
    """what: 'stop' (where the debugger stopped) or 'crash' (the crash in the serial output)."""
    st = fw.state(project)
    main_rel = fw.main_file(project)
    try:
        code = (fw.folder(project) / main_rel).read_text(encoding="utf-8")[:40_000]
    except OSError:
        code = ""
    serial = (st.get("serial") or {}).get("text", "")[-3000:]
    parts = [fw._context(project, st)[:5000] if st.get("board") else "", f"{main_rel}:\n```cpp\n{code}\n```"]
    if what == "stop":
        s = current(project)
        if not s or s.state != "stopped" or not s.snapshot:
            raise pj.Bad("The debugger is not stopped anywhere.")
        at = s.snapshot
        parts.append(f"The debugger stopped: {s.reason or 'paused'}" + (f" ({s.signal})" if getattr(s, "signal", "") else ""))
        parts.append("Call stack:\n" + "\n".join(f"#{f['level']} {f['func']} at {f['file'] or f['name']}:{f['line']}" for f in at["frames"]))
        top = next((f for f in at["frames"] if f["file"]), None)
        if top:
            parts.append(f"Code around {top['file']}:{top['line']}:\n" + _code_around(project, top["file"], top["line"]))
        parts.append("Variables:\n" + "\n".join(f"{v['name']} ({v['type']}) = {v['value']}" for v in at["variables"]))
        if at["watches"]:
            parts.append("Watched:\n" + "\n".join(f"{w['expr']} = {w['value']}" for w in at["watches"]))
        console = "".join(s.console)[-1500:]
        if console.strip():
            parts.append("GDB said:\n" + console)
    elif what == "crash":
        c = find_crash((st.get("serial") or {}).get("text", ""))
        if not c:
            raise pj.Bad("There is no crash in the last serial output.")
        frames = decode(project, c["addresses"])
        parts.append(f"The board crashed: {c['reason']}")
        if frames:
            parts.append("Backtrace, decoded:\n" + "\n".join(f"{f['func']} at {f['file'] or f['name']}:{f['line']}  {f['code']}" for f in frames))
            top = next((f for f in frames if f["file"]), None)
            if top:
                parts.append(f"Code around {top['file']}:{top['line']}:\n" + _code_around(project, top["file"], top["line"]))
        serial = c["text"]
    else:
        raise pj.Bad("Explain a stop or a crash.")
    if serial.strip():
        parts.append("What the board printed (serial):\n" + serial[-3000:])
    ask = str(question or "").strip()[:1000] or "What happened, and how do I fix it?"
    msgs = [{"role": "system", "content": EXPLAIN}, {"role": "user", "content": "\n\n".join(p for p in parts if p)[:24_000] + "\n\n" + ask}]
    progress("The AI is reading the code and the stack")
    got = []

    def each(piece):
        got.append(piece)
        progress(partial="".join(got))
    text = brain.chat("code", msgs, limit=1500, stop=stop, each=each)
    fw._keep(project, explained={"what": what, "text": text, "time": time.time()})
    return {"text": text}
