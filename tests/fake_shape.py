"""A stand-in for app/shape3d.py: a cube of the asked size as a binary STL."""
import struct
import sys

home, src, out, longest, grid = sys.argv[1:6]
with open(src, "rb") as f:
    assert f.read(8) == b"\x89PNG\r\n\x1a\n" and grid in ("160", "256")
print("PCT 30 Working out the shape", flush=True)
if longest == "13":
    print("NOTHING found")
    sys.exit(1)
s = float(longest)
V = [(x * s, y * s, z * s) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
Q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
T = [t for a, b, c, d in Q for t in ((a, b, c), (a, c, d))]
with open(out, "wb") as f:
    f.write(b"\0" * 80 + struct.pack("<I", len(T)))
    for t in T:
        f.write(struct.pack("<12fH", 0, 0, 0, *[x for i in t for x in V[i]], 0))
print("PCT 100 Done", flush=True)
