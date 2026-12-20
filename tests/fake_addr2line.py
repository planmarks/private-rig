"""A stand-in for the ESP32 toolchain's addr2line: three known addresses, the rest unknown."""
import sys
from pathlib import Path

a = sys.argv[1:]
assert a[0] == "-pfiaC" and a[1] == "-e"
root = Path(a[2]).resolve().parents[3].as_posix()  # firmware/.pio/build/<board>/firmware.elf
known = {"0x400d1f2a": f"crashMe(int*) at {root}/src/main.cpp:5", "0x400d2a1b": f"loop() at {root}/src/main.cpp:9",
         "0x400e0000": "loopTask(void*) at /home/x/.platformio/packages/framework-arduinoespressif32/cores/esp32/main.cpp:50"}
for x in a[3:]:
    print(f"{x}: {known.get(x, '?? ??:0')}")
