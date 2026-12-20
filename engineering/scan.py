"""Scanning: a part on the printed scan sheet is photographed; the sheet's four markers give true sizes.

The sheet (A4) has four ArUco markers at known places. OpenCV finds them in the photo and turns the photo into a view
from straight above, 4 pixels to the millimetre. The part's outline and its holes are found there and measured. A top
photo gives the outline (length and width); a photo of the part lying on its side gives the height, or the height is
typed. The outline becomes an OpenSCAD model (the outline raised to the height), and the photos and sizes can become
a project, whose pictures the vision model then describes.

The measuring maths (homography, smallest rectangle, circles, the paper's brightness) is plain numpy; only finding the
markers and the outline needs OpenCV."""
import io
import json
import math
import secrets
import shutil
import time

import numpy as np

from app import config

from . import projects as pj
from .brain import Trouble

PX = 4  # pixels per millimetre in the top-down view
SHEET = (210, 297)  # A4, mm
MARK = 30  # marker side, mm
MARKS = {0: (12, 12), 1: (168, 12), 2: (168, 255), 3: (12, 255)}  # each marker's top-left corner on the sheet, mm
AREA = (6, 48, 204, 249)  # where a part can be measured (between the markers), mm: x0, y0, x1, y1
CHECK = 100  # the check line's length, mm
MAX_PHOTO = 25 * 2**20
VIEWS = ("top", "side")


def cv():
    try:
        import cv2
        return cv2 if hasattr(cv2, "aruco") else None
    except ImportError:
        return None


def status():
    return {"installed": cv() is not None}


def _need():
    c = cv()
    if c is None:
        raise Trouble("OpenCV is not installed, so photos cannot be measured. Run the installer again: sudo bash install.sh")
    return c


# ---------- the maths (numpy only)

def homography(src, dst):
    """The 3x3 matrix that maps points src to dst (at least 4 pairs), by least squares on normalised points."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    if len(src) < 4:
        raise ValueError("four points are needed")

    def norm(p):
        c = p.mean(axis=0)
        s = math.sqrt(2) / max(np.sqrt(((p - c) ** 2).sum(axis=1)).mean(), 1e-9)
        return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])
    ts, td = norm(src), norm(dst)
    a = (np.c_[src, np.ones(len(src))] @ ts.T)
    b = (np.c_[dst, np.ones(len(dst))] @ td.T)
    rows = []
    for (x, y, _), (u, v, _) in zip(a, b):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    h = np.linalg.svd(np.array(rows))[2][-1].reshape(3, 3)
    h = np.linalg.inv(td) @ h @ ts
    return h / h[2, 2]


def apply(h, pts):
    p = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ np.asarray(h).T
    return p[:, :2] / p[:, 2:3]


def hull(pts):
    """Convex hull (monotone chain), counter-clockwise."""
    p = sorted(set(map(tuple, np.asarray(pts, float).round(6))))
    if len(p) < 3:
        return np.array(p)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(up) >= 2 and cross(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return np.array(lo[:-1] + up[:-1])


def min_rect(pts):
    """The smallest rectangle around the points: (long side, short side, angle of the long side in degrees)."""
    h = hull(pts)
    if len(h) < 3:
        return 0.0, 0.0, 0.0
    best = None
    for i in range(len(h)):
        e = h[(i + 1) % len(h)] - h[i]
        n = np.hypot(*e)
        if n < 1e-9:
            continue
        a = math.atan2(e[1], e[0])
        r = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
        q = h @ r.T
        w, t = np.ptp(q[:, 0]), np.ptp(q[:, 1])
        if best is None or w * t < best[0]:
            best = (w * t, w, t, math.degrees(a))
    _, w, t, a = best
    if t > w:
        w, t, a = t, w, a + 90
    return float(w), float(t), float((a + 90) % 180 - 90)


def area(poly):
    p = np.asarray(poly, float)
    x, y = p[:, 0], p[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def circle(poly):
    """(centre x, centre y, diameter, how far from round in mm) by a least-squares fit."""
    p = np.asarray(poly, float)
    a = np.c_[2 * p, np.ones(len(p))]
    b = (p ** 2).sum(axis=1)
    (cx, cy, c), *_ = np.linalg.lstsq(a, b, rcond=None)
    r = math.sqrt(max(c + cx ** 2 + cy ** 2, 0))
    off = float(np.abs(np.hypot(p[:, 0] - cx, p[:, 1] - cy) - r).max())
    return float(cx), float(cy), 2 * r, off


def paper(gray, mask=None):
    """The paper's brightness everywhere, as a smooth surface fitted to the brighter pixels: shading and uneven light
    are taken out, so a part is found by being darker or more coloured than the paper under it."""
    g = np.asarray(gray, float)
    hgt, wid = g.shape
    ys, xs = np.mgrid[0:hgt:8, 0:wid:8]
    v = g[::8, ::8]
    keep = v > np.percentile(v, 40) if mask is None else (np.asarray(mask)[::8, ::8] & (v > np.percentile(v, 40)))
    x, y = xs[keep] / wid, ys[keep] / hgt
    a = np.c_[np.ones_like(x), x, y, x * x, x * y, y * y]
    coef, *_ = np.linalg.lstsq(a, v[keep], rcond=None)
    yy, xx = np.mgrid[0:hgt, 0:wid]
    xx, yy = xx / wid, yy / hgt
    return coef[0] + coef[1] * xx + coef[2] * yy + coef[3] * xx * xx + coef[4] * xx * yy + coef[5] * yy * yy


def corners_mm(mid):
    x, y = MARKS[mid]
    return [(x, y), (x + MARK, y), (x + MARK, y + MARK), (x, y + MARK)]


# ---------- the sheet

def sheet_pdf():
    """The scan sheet as a PDF: four markers, a light 10 mm grid, the check line."""
    from fpdf import FPDF
    cells = marker_cells()
    pdf = FPDF(unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_draw_color(228, 228, 228)  # light: thin enough and pale enough not to be taken for a part
    pdf.set_line_width(0.15)
    x0, y0, x1, y1 = AREA
    for x in range(x0 + 4, x1 + 1, 10):
        pdf.line(x, y0, x, y1)
    for y in range(y0 + 2, y1 + 1, 10):
        pdf.line(x0, y, x1, y)
    pdf.set_fill_color(0, 0, 0)
    for mid, (mx, my) in MARKS.items():
        grid = cells[mid]
        c = MARK / len(grid)
        for r, row in enumerate(grid):
            for k, black in enumerate(row):
                if black:
                    pdf.rect(mx + k * c, my + r * c, c, c, style="F")
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.4)
    pdf.line(55, 22, 55 + CHECK, 22)
    for x in (55, 55 + CHECK):
        pdf.line(x, 19, x, 25)
    pdf.set_font("Helvetica", size=8)
    pdf.set_xy(45, 27)
    pdf.cell(120, 4, f"Print at 100% (actual size). This line must measure {CHECK} mm.", align="C")
    pdf.set_xy(45, 31)
    pdf.cell(120, 4, "Local AI Engineering scan sheet. Keep the four squares visible.", align="C")
    pdf.set_xy(45, 270)
    pdf.cell(120, 4, "Put the part between the squares. Light from above, no hard shadows.", align="C")
    pdf.set_xy(45, 274)
    pdf.cell(120, 4, "Photograph from straight above, the whole sheet in the picture.", align="C")
    return bytes(pdf.output())


def marker_cells():
    """{id: 6x6 cells, True = black} of the four markers (ArUco 4x4, with their black border)."""
    c = _need()
    d = c.aruco.getPredefinedDictionary(c.aruco.DICT_4X4_50)
    return {mid: (c.aruco.generateImageMarker(d, mid, 6) < 128).tolist() for mid in MARKS}


# ---------- measuring a photo (OpenCV)

def _read(raw):
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:  # noqa: BLE001 - Pillow raises many kinds for bad files
        raise pj.Bad("That is not a photo this program can read (JPEG or PNG).")
    im.thumbnail((2600, 2600))
    return np.asarray(im)[:, :, ::-1].copy()  # OpenCV's order: blue, green, red


def measure(raw, view="top"):
    """{ok, problems, size: [long, short] mm, angle, area mm², outline [[x, y]] mm, holes [{x, y, d, round}],
    px_per_mm, error_mm, overlay (PNG bytes)}."""
    c = _need()
    img = _read(raw)
    gray = c.cvtColor(img, c.COLOR_BGR2GRAY)
    det = c.aruco.ArucoDetector(c.aruco.getPredefinedDictionary(c.aruco.DICT_4X4_50), c.aruco.DetectorParameters())
    corners, ids, _ = det.detectMarkers(gray)
    found = {int(i): k.reshape(4, 2) for k, i in zip(corners, ids.flatten())} if ids is not None else {}
    found = {k: v for k, v in found.items() if k in MARKS}
    if len(found) < 2:
        return {"ok": False, "problems": [f"Only {len(found)} of the sheet's four squares were found. Photograph the whole "
                                          "sheet from above, in good light, with the squares not covered."]}
    src = np.vstack([found[k] for k in sorted(found)])
    dst = np.vstack([corners_mm(k) for k in sorted(found)])
    h = homography(src, dst)
    err = float(np.abs(apply(h, src) - dst).max())
    # how many photo pixels make a millimetre, near the middle of the sheet
    inv = np.linalg.inv(h)
    mid = apply(inv, [(105, 150), (115, 150), (105, 160)])
    px_mm = float((np.hypot(*(mid[1] - mid[0])) + np.hypot(*(mid[2] - mid[0]))) / 20)
    top = np.diag([PX, PX, 1.0]) @ h
    w, hh = SHEET[0] * PX, SHEET[1] * PX
    flat = c.warpPerspective(img, top, (w, hh), flags=c.INTER_LINEAR, borderValue=(255, 255, 255))
    g = c.GaussianBlur(c.cvtColor(flat, c.COLOR_BGR2GRAY), (5, 5), 0)
    sat = c.cvtColor(flat, c.COLOR_BGR2HSV)[:, :, 1].astype(float)
    inside = np.zeros(g.shape, bool)
    x0, y0, x1, y1 = AREA
    inside[y0 * PX:y1 * PX, x0 * PX:x1 * PX] = True
    bg = paper(g, inside)
    score = np.maximum(np.clip(bg - g, 0, 255), sat * 0.8)
    m = ((score > 32) & inside).astype(np.uint8) * 255
    k = c.getStructuringElement(c.MORPH_ELLIPSE, (5, 5))
    m = c.morphologyEx(c.morphologyEx(m, c.MORPH_OPEN, k), c.MORPH_CLOSE, c.getStructuringElement(c.MORPH_ELLIPSE, (9, 9)))
    cons, hier = c.findContours(m, c.RETR_CCOMP, c.CHAIN_APPROX_NONE)
    if not cons:
        return {"ok": False, "problems": ["No part was found on the sheet. Parts close to white are hard to see on white "
                                          "paper: put a dark sheet of paper under a light part, or colour its edge."],
                "px_per_mm": px_mm, "error_mm": err}
    hier = hier[0]
    outer = [i for i in range(len(cons)) if hier[i][3] < 0]
    best = max(outer, key=lambda i: c.contourArea(cons[i]))
    if c.contourArea(cons[best]) < 30 * PX * PX:
        return {"ok": False, "problems": ["The part is too small to measure here (under 30 mm²)."], "px_per_mm": px_mm, "error_mm": err}
    tol = 0.3 * PX

    def mm(contour):
        a = c.approxPolyDP(contour, tol, True).reshape(-1, 2).astype(float) / PX
        return a.round(2)
    outline = mm(cons[best])
    holes = []
    child = hier[best][2]
    while child >= 0:
        if c.contourArea(cons[child]) > 3 * PX * PX:
            pts = cons[child].reshape(-1, 2).astype(float) / PX
            cx, cy, d, off = circle(pts)
            holes.append({"x": round(cx, 2), "y": round(cy, 2), "d": round(d, 2), "round": off < max(0.4, d * 0.06),
                          "outline": mm(cons[child]).tolist()})
        child = hier[child][0]
    long_, short, angle = min_rect(cons[best].reshape(-1, 2) / PX)
    problems = []
    bx, by, bw, bh = c.boundingRect(cons[best])
    if bx <= x0 * PX + 2 or by <= y0 * PX + 2 or bx + bw >= x1 * PX - 2 or by + bh >= y1 * PX - 2:
        problems.append("The part reaches the edge of the measuring area: it may be cut off. Put it in the middle.")
    if err > 1.0:
        problems.append(f"The squares do not line up well ({err:.1f} mm): the sheet may be bent or the photo blurred.")
    if px_mm < 3:
        problems.append(f"The photo has only {px_mm:.1f} pixels per mm: come closer or use a sharper camera.")
    # the picture of what was found
    over = flat.copy()
    c.drawContours(over, [cons[best]], -1, (40, 160, 255), 3)
    for hl in holes:
        c.circle(over, (int(hl["x"] * PX), int(hl["y"] * PX)), int(hl["d"] * PX / 2), (60, 200, 60), 2)
    c.putText(over, f"{long_:.1f} x {short:.1f} mm", (bx, max(by - 12, 30)), c.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 220), 3)
    ok, png = c.imencode(".png", c.resize(over, (w // 2, hh // 2)))
    return {"ok": True, "view": view, "problems": problems, "size": [round(long_, 2), round(short, 2)], "angle": round(angle, 1),
            "area": round(area(outline), 1), "outline": outline.tolist(), "holes": holes, "px_per_mm": round(px_mm, 2),
            "error_mm": round(err, 2), "accuracy": round(0.5 + 1.5 / max(px_mm, 0.5) + err, 1), "overlay": png.tobytes() if ok else b""}


# ---------- scans: STATE/scans/<id>/

def _dir(sid=None):
    d = config.STATE / "scans"
    if sid is None:
        return d
    if not (isinstance(sid, str) and len(sid) == 16 and all(ch in "0123456789abcdef" for ch in sid)):
        raise pj.Bad("There is no such scan.")
    return d / sid


def load(sid):
    try:
        return json.loads((_dir(sid) / "scan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise pj.Bad("There is no such scan.")


def _save(s):
    config.atomic_write(_dir(s["id"]) / "scan.json", json.dumps(s, ensure_ascii=False), 0o600)
    return s


def scans():
    d = _dir()
    out = []
    for p in sorted(d.glob("*/scan.json"), key=lambda p: -p.stat().st_mtime) if d.is_dir() else []:
        try:
            out.append(summary(json.loads(p.read_text(encoding="utf-8"))))
        except ValueError:
            pass
    return out


def sizes(s):
    """[length, width, height] from the photos: the top photo's outline, and the height from a side photo (the side
    that is not the length) or as typed."""
    top = next((p["result"] for p in s["photos"] if p["view"] == "top" and p["result"].get("ok")), None)
    side = next((p["result"] for p in s["photos"] if p["view"] == "side" and p["result"].get("ok")), None)
    if not top:
        return None
    l, w = top["size"]
    h = s.get("height")
    if not h and side:
        a, b = side["size"]
        h = b if abs(a - l) <= abs(b - l) else a
    return [l, w, h]


def summary(s):
    return {"id": s["id"], "time": s["time"], "name": s.get("name", ""), "height": s.get("height"), "project": s.get("project", ""),
            "sizes": sizes(s), "photos": [{"n": p["n"], "view": p["view"],
                                           **{k: v for k, v in p["result"].items() if k not in ("outline", "overlay")}} for p in s["photos"]]}


def add_photo(raw, view, sid=None):
    if view not in VIEWS:
        raise pj.Bad("A photo is from the top or from the side.")
    if not raw or len(raw) > MAX_PHOTO:
        raise pj.Bad("Photos can be up to 25 MB.")
    s = load(sid) if sid else {"id": secrets.token_hex(8), "time": time.time(), "photos": []}
    if len(s["photos"]) >= 8:
        raise pj.Bad("A scan keeps up to 8 photos. Start a new scan.")
    d = _dir(s["id"])
    d.mkdir(parents=True, exist_ok=True)
    n = max([p["n"] for p in s["photos"]] + [0]) + 1
    (d / f"photo-{n}.jpg").write_bytes(raw)
    r = measure(raw, view)
    over = r.pop("overlay", b"")
    if over:
        (d / f"found-{n}.png").write_bytes(over)
    s["photos"].append({"n": n, "view": view, "result": r, "time": time.time()})
    return summary(_save(s))


def set_height(sid, height):
    s = load(sid)
    try:
        h = float(str(height).replace(",", "."))
    except ValueError:
        raise pj.Bad("The height is a number of millimetres.")
    if not 0 < h <= 500:
        raise pj.Bad("The height is between 0 and 500 mm.")
    s["height"] = round(h, 2)
    return summary(_save(s))


def image(sid, n, kind):
    p = _dir(sid) / (f"photo-{int(n)}.jpg" if kind == "photo" else f"found-{int(n)}.png")
    if not p.is_file():
        raise pj.Bad("There is no such picture.")
    return p


def remove(sid):
    d = _dir(sid)
    load(sid)
    shutil.rmtree(d)


def remove_photo(sid, n):
    s = load(sid)
    s["photos"] = [p for p in s["photos"] if p["n"] != int(n)]
    for f in (f"photo-{int(n)}.jpg", f"found-{int(n)}.png"):
        (_dir(sid) / f).unlink(missing_ok=True)
    return summary(_save(s))


# ---------- from a scan to a 3D model and a project

def scad(s):
    """OpenSCAD code: the top photo's outline (with its holes) raised to the height. width, depth and height can be set
    to what calipers say; the outline is stretched to them."""
    top = next((p["result"] for p in s["photos"] if p["view"] == "top" and p["result"].get("ok")), None)
    sz = sizes(s)
    if not top or not sz or not sz[2]:
        raise pj.Bad("The model needs a top photo that was measured, and the height (a side photo, or type it).")
    pts = np.array(top["outline"], float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    fix = lambda q: [[round(x - lo[0], 2), round(hi[1] - y, 2)] for x, y in q]  # noqa: E731  (the sheet's y runs down)
    w0, d0 = round(hi[0] - lo[0], 2), round(hi[1] - lo[1], 2)
    holes = [fix(np.array(h["outline"], float)) for h in top["holes"]]
    return "\n".join([
        f"// Made from a scan on {time.strftime('%d/%m/%Y', time.localtime(s['time']))}: the outline is measured from the top photo",
        f"// (to about ±{top.get('accuracy', 1)} mm), raised to the height. Set the sizes to what calipers say.",
        f"width = {w0:g}; // along the sheet's short side, mm",
        f"depth = {d0:g}; // along the sheet's long side, mm",
        f"height = {sz[2]:g}; // mm",
        f"outline = {json.dumps(fix(pts))};",
        f"holes = {json.dumps(holes)};",
        "",
        f"scale([width / {w0:g}, depth / {d0:g}, 1])",
        "  linear_extrude(height)",
        "    difference() {",
        "      polygon(outline);",
        "      for (h = holes) polygon(h);",
        "    }",
        ""])


def notes(s):
    sz = sizes(s)
    lines = [f"# Scan, {time.strftime('%d/%m/%Y %H:%M', time.localtime(s['time']))}", "",
             "Measured on the printed scan sheet from photos. Check the important sizes with calipers.", ""]
    if sz:
        lines.append(f"- Size: {sz[0]:g} × {sz[1]:g} mm" + (f" × {sz[2]:g} mm high" if sz[2] else ", height not measured"))
    for p in s["photos"]:
        r = p["result"]
        if not r.get("ok"):
            lines.append(f"- Photo {p['n']} ({p['view']}): not measured. " + " ".join(r.get("problems", [])))
            continue
        lines.append(f"- Photo {p['n']} ({p['view']}): {r['size'][0]:g} × {r['size'][1]:g} mm, area {r['area']:g} mm², "
                     f"accurate to about ±{r['accuracy']:g} mm")
        for h in r["holes"]:
            lines.append(f"  - {'Round hole' if h['round'] else 'Opening'} about {h['d']:g} mm across at ({h['x']:g}, {h['y']:g}) mm on the sheet")
        for q in r["problems"]:
            lines.append(f"  - Note: {q}")
    return "\n".join(lines) + "\n"


def to_project(sid, project, progress, kind="part", description="", new=True):
    """The photos and the sizes go into a project's sources/ (a new project, or one there is), and the 3D model is made
    if OpenSCAD is here and the height is known."""
    from . import cad
    s = load(sid)
    if not any(p["result"].get("ok") for p in s["photos"]):
        raise pj.Bad("No photo of this scan was measured yet.")
    sz = sizes(s)
    if new:
        desc = (str(description).strip() or "A part scanned on the scan sheet.") + (
            (f"\n\nMeasured: {sz[0]:g} × {sz[1]:g}" + (f" × {sz[2]:g}" if sz[2] else "") + " mm.") if sz else "")
        project = pj.create(project, kind, desc)
    else:
        pj.card(project)  # it must be there
    progress("Copying the photos")
    src = pj.project_dir(project) / "sources"
    tag = time.strftime("%Y%m%d-%H%M", time.localtime(s["time"]))
    for p in s["photos"]:
        shutil.copyfile(_dir(sid) / f"photo-{p['n']}.jpg", src / f"scan-{tag}-{p['view']}-{p['n']}.jpg")
    config.atomic_write(src / f"scan-{tag}-sizes.md", notes(s), 0o660)
    made, problem = "", ""
    if sz and sz[2] and cad.status()["installed"]:
        progress("Making the 3D model")
        name = f"scan-{tag}"
        try:
            m = cad.set_code(project, name, scad(s))
            made, problem = name, "" if m.get("ok", True) else "; ".join(m.get("errors", []))[:500]
        except (pj.Bad, Trouble) as e:
            problem = str(e)
    s["project"] = project
    _save(s)
    pj.update_card(project)
    return {"project": project, "model": made, "problem": problem}
