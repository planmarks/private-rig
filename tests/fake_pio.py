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
