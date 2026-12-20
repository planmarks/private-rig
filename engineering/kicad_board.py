"""Run with KiCad's own Python: puts a schematic's parts and connections on a board (like 'Update PCB from Schematic').

Input: a JSON file {pcb, footprints, parts: [{ref, footprint, value, path, pads: {pad: net}}]}.
Prints one JSON line: {added, updated, removed, missing, outline} or {error}."""
import json
import os
import sys

import pcbnew


def mm(v):
    return pcbnew.FromMM(v)


def main():
    spec = json.load(open(sys.argv[1], encoding="utf-8"))
    path = spec["pcb"]
    board = pcbnew.LoadBoard(path) if os.path.exists(path) else pcbnew.NewBoard(path)
    out = {"added": [], "updated": [], "removed": [], "missing": [], "outline": False}

    def net(name):
        if not name:
            return None
        n = board.FindNet(name)
        if n is None:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
        return n

    def load(fp_id):
        lib, _, name = fp_id.partition(":")
        if not lib or not name or "/" in lib or "\\" in lib or "/" in name or "\\" in name:
            return None
        d = spec.get("libs", {}).get(lib) or os.path.join(spec["footprints"], lib + ".pretty")
        if not os.path.isfile(os.path.join(d, name + ".kicad_mod")):
            return None
        fp = pcbnew.FootprintLoad(d, name)
        if fp is not None:
            fp.SetFPID(pcbnew.LIB_ID(lib, name))  # with its library, as KiCad itself sets it
        return fp

    have = {fp.GetReference(): fp for fp in board.GetFootprints()}
    box = board.GetBoardEdgesBoundingBox() if any(True for _ in board.GetDrawings()) else None
    placed = [fp.GetBoundingBox(False) for fp in have.values()]
    right = max([b.GetRight() for b in placed] + ([box.GetRight()] if box and box.GetWidth() else []) + [mm(100)])
    top = min([b.GetTop() for b in placed] + ([box.GetTop()] if box and box.GetWidth() else []) + [mm(100)])
    cursor = [right + mm(10), top, 0]  # new parts go in rows beside the board

    def put(fp):
        b = fp.GetBoundingBox(False)
        w, h = b.GetWidth(), b.GetHeight()
        if cursor[0] + w > right + mm(80):
            cursor[0], cursor[1], cursor[2] = right + mm(10), cursor[1] + cursor[2] + mm(3), 0
        fp.SetPosition(pcbnew.VECTOR2I(cursor[0] + (fp.GetPosition().x - b.GetLeft()), cursor[1] + (fp.GetPosition().y - b.GetTop())))
        cursor[0] += w + mm(3)
        cursor[2] = max(cursor[2], h)

    refs = set()
    for p in spec["parts"]:
        ref = p["ref"]
        refs.add(ref)
        fp = have.get(ref)
        if not p["footprint"]:
            out["missing"].append(f"{ref}: no footprint chosen")
            continue
        if fp is not None and fp.GetFPIDAsString() != p["footprint"]:
            new = load(p["footprint"])
            if new is None:
                out["missing"].append(f"{ref}: footprint {p['footprint']} not found")
                continue
            new.SetPosition(fp.GetPosition())
            new.SetOrientation(fp.GetOrientation())
            if fp.IsFlipped():
                new.Flip(new.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM if hasattr(pcbnew, "FLIP_DIRECTION_TOP_BOTTOM") else False)
            board.Remove(fp)
            board.Add(new)
            fp = new
            out["updated"].append(f"{ref}: new footprint {p['footprint']}")
        elif fp is None:
            fp = load(p["footprint"])
            if fp is None:
                out["missing"].append(f"{ref}: footprint {p['footprint']} not found")
                continue
            board.Add(fp)
            fp.SetReference(ref)
            put(fp)
            out["added"].append(ref)
        if fp.GetValue() != p["value"]:
            if ref not in out["added"]:
                out["updated"].append(f"{ref}: value {p['value']}")
        fp.SetReference(ref)
        fp.SetValue(p["value"])
        fp.SetPath(pcbnew.KIID_PATH(p["path"]))
        for k, v in p.get("fields", {}).items():
            try:
                f = fp.GetField(k) if hasattr(fp, "GetField") else None
                if f is not None:
                    f.SetText(v)
                elif v:
                    fp.SetField(k, v)
            except Exception:  # noqa: BLE001  an older KiCad without the field: only a warning in the check
                pass
        for pad in fp.Pads():
            n = net(p["pads"].get(pad.GetNumber(), ""))
            if n is not None:
                pad.SetNet(n)
            else:
                pad.SetNetCode(0)
    for ref, fp in have.items():
        if ref not in refs and not fp.IsLocked():
            board.Remove(fp)
            out["removed"].append(ref)

    edges = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    if not edges and board.GetFootprints():  # no outline yet: a rectangle around the parts, 3 mm away
        b = None
        for fp in board.GetFootprints():
            fb = fp.GetBoundingBox(False)
            if b is None:
                b = fb
            else:
                b.Merge(fb)
        r = pcbnew.PCB_SHAPE(board)
        r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetStart(pcbnew.VECTOR2I(b.GetLeft() - mm(3), b.GetTop() - mm(3)))
        r.SetEnd(pcbnew.VECTOR2I(b.GetRight() + mm(3), b.GetBottom() + mm(3)))
        r.SetLayer(pcbnew.Edge_Cuts)
        r.SetWidth(mm(0.1))
        board.Add(r)
        out["outline"] = True
    board.BuildConnectivity()
    pcbnew.SaveBoard(path, board)
    print(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001  the caller shows it
        print(json.dumps({"error": f"KiCad could not make the board: {type(e).__name__}: {e}"[:500]}))
