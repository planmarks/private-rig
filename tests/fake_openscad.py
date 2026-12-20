"""A stand-in for OpenSCAD in the tests: makes a box from the width, depth and height parameters, or answers like
OpenSCAD does for broken code."""
import re
import sys

args = sys.argv[1:]
if "--help" in args:
    print("Usage: openscad [options] file.scad")
    sys.exit(0)
out, src = args[args.index("-o") + 1], args[-1]
code = open(src, encoding="utf-8").read()
if "BROKEN" in code:
    print("ERROR: Parser error: syntax error in file model.scad, line 3", file=sys.stderr)
    sys.exit(1)
if "square(" in code and "extrude" not in code:
    print("WARNING: Current top level object is not a 3D object.", file=sys.stderr)
    sys.exit(0)
if "EMPTY" in code:
    print("WARNING: Current top level object is empty.", file=sys.stderr)
    sys.exit(0)
size = {}
for k in ("width", "depth", "height"):
    m = re.search(rf"(?m)^{k}\s*=\s*(-?[\d.]+)\s*;", code)
    size[k] = float(m.group(1)) if m else 10.0
x, y, z = size["width"], size["depth"], size["height"]
p = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
if "OPEN" in code:
    faces = faces[:-1]
with open(out, "w") as f:
    f.write("solid OpenSCAD_Model\n")
    for a, b, c in faces:
        f.write("  facet normal 0 0 0\n    outer loop\n")
        for i in (a, b, c):
            f.write("      vertex %g %g %g\n" % p[i])
        f.write("    endloop\n  endfacet\n")
    f.write("endsolid OpenSCAD_Model\n")
print("Total rendering time: 0:00:00.001", file=sys.stderr)
