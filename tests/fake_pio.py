"""A stand-in for PlatformIO in the tests: builds succeed or fail like PlatformIO's, by what the code contains."""
import json
import os
import sys
from pathlib import Path

a = sys.argv[1:]
if a[:2] == ["device", "list"]:
    print(json.dumps([{"port": "COM7", "description": "CP2102 USB to UART", "hwid": "x"}, {"port": "/etc/passwd", "description": "no"}]))
    sys.exit(0)
d = Path(a[a.index("-d") + 1])
ini = (d / "platformio.ini").read_text()
assert "extra_script" not in ini
code = "".join(p.read_text() for p in sorted((d / "src").glob("*")))
if a[0] == "debug":  # GDB in its machine interface, as PlatformIO starts it
    assert "--interpreter=mi2" in a and "debug_tool = " in ini and "debug_init_break = tbreak setup" in ini
    print("Preparing firmware for debugging...", flush=True)
    if "NO_PROBE" in code:
        print("Error: unable to open ftdi device with vid 0403, pid 6010, description '*', serial '*' at bus location '*'")
        sys.exit(1)
    main = (d / "src" / "main.cpp").resolve().as_posix()
    breaks, n = {}, [0]

    def frame(line, func="loop"):
        return (f'{{level="0",addr="0x400d{line:04x}",func="{func}",file="src/main.cpp",fullname="{main}",line="{line}"}}')

    def stopped(reason, line, extra=""):
        here[0] = line
        print(f'*stopped,reason="{reason}"{extra},frame={frame(line)},thread-id="1"', flush=True)
    here = [3]
    print('=thread-group-added,id="i1"\n~"Reading symbols from firmware.elf...\\n"\n(gdb)', flush=True)
    stopped("breakpoint-hit", 3, ',disp="del",bkptno="1"')
    for line in sys.stdin:
        line = line.strip()
        t = "".join(ch for ch in line[:6] if ch.isdigit())
        cmd = line[len(t):]
        if cmd.startswith("-break-insert"):
            loc = cmd.split(" ", 1)[1].strip('"')
            ln = int(loc.rsplit(":", 1)[1])
            n[0] += 1
            breaks[ln] = n[0]
            print(f'{t}^done,bkpt={{number="{n[0]}",type="breakpoint",file="main.cpp",fullname="{main}",line="{ln}"}}')
        elif cmd.startswith("-break-delete"):
            num = int(cmd.split()[1])
            breaks = {k: v for k, v in breaks.items() if v != num}
            print(f"{t}^done")
        elif cmd.startswith("-stack-list-frames"):
            print(f'{t}^done,stack=[frame={frame(here[0])},frame={{level="1",addr="0x400e0000",func="loopTask",file="main.cpp",'
                  f'fullname="/home/x/.platformio/packages/framework-arduinoespressif32/cores/esp32/main.cpp",line="50"}}]')
        elif cmd.startswith("-stack-select-frame"):
            print(f"{t}^done")
        elif cmd.startswith("-stack-list-variables"):
            print(f'{t}^done,variables=[{{name="count",type="int",value="{here[0] * 10}"}},{{name="msg",type="const char *",value="0x3f400120 \\"hi\\""}},{{name="cfg",type="Config"}}]')
        elif cmd.startswith("-data-evaluate-expression"):
            e = cmd.split(" ", 1)[1].strip('"')
            print(f'{t}^error,msg="No symbol \\"{e}\\" in current context."' if e == "nope" else f'{t}^done,value="42"')
        elif cmd in ("-exec-next", "-exec-step", "-exec-finish"):
            print(f'{t}^running\n*running,thread-id="all"', flush=True)
            stopped({"-exec-next": "end-stepping-range", "-exec-step": "end-stepping-range", "-exec-finish": "function-finished"}[cmd], here[0] + 1)
        elif cmd == "-exec-continue":
            print(f'{t}^running\n*running,thread-id="all"', flush=True)
            if breaks:
                stopped("breakpoint-hit", min(breaks), f',bkptno="{breaks[min(breaks)]}"')
        elif cmd == "-exec-interrupt":
            print(f"{t}^done", flush=True)
            stopped("signal-received", 9, ',signal-name="SIGINT",signal-meaning="Interrupt"')
        elif cmd == "-gdb-exit":
            print(f"{t}^exit", flush=True)
            sys.exit(0)
        else:
            print(f'{t}^error,msg="Undefined MI command: {cmd[:30]}"')
        print("(gdb)", flush=True)
    sys.exit(0)
if "upload" in a:
    port = a[a.index("--upload-port") + 1] if "--upload-port" in a else "COM7"
    if port == "COM9":
        print("A fatal error occurred: Failed to connect to ESP32: Wrong boot mode detected")
        sys.exit(1)
    print(f"Uploading .pio/build/x/firmware.bin\nWriting at 0x00010000... (100 %)\nHard resetting via RTS pin...")
    sys.exit(0)
print("Processing esp32dev (platform: espressif32; board: esp32dev; framework: arduino)")
if "NEEDS_NET" in code:
    print("Tool Manager: Installing platformio/toolchain-xtensa-esp32\nHTTPClientError:")
    sys.exit(1)
main = "src/main.c" if (d / "src" / "main.c").exists() else "src/main.cpp"
lines = code.splitlines()
bad = [i for i, l in enumerate(lines, 1) if "BROKEN" in l]
for i in [i for i, l in enumerate(lines, 1) if "UNUSED_VAR" in l]:
    print(f"{d}{os.sep}{main}:{i}:7: warning: unused variable 'x' [-Wunused-variable]")
if bad:
    print(f"{d}{os.sep}{main}:{bad[0]}:3: error: 'BROKEN' was not declared in this scope")
    print("*** [.pio/build/esp32dev/src/main.cpp.o] Error 1")
    sys.exit(1)
ram = 95.1 if "BIG_RAM" in code else 6.5
print(f"RAM:   [=         ]  {ram}% (used {int(327680 * ram / 100)} bytes from 327680 bytes)")
print("Flash: [==        ]  20.4% (used 267193 bytes from 1310720 bytes)")
print("========================= [SUCCESS] Took 3.21 seconds =========================")
