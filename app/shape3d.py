"""A 3D shape from one picture, with TripoSR. Runs on its own, in TripoSR's own Python (installed with --shapes):

    python shape3d.py <home> <in.png> <out.stl> <longest side in mm> <grid>

Works on the processor: TripoSR wants about 6 GB of graphics memory, more than small cards have. Nothing is downloaded:
the model files are in <home>. Lines that start with "PCT" tell how far it is."""
import json
import os
import sys
import tempfile
import types
from pathlib import Path

GRAY = 0.5


def say(pct, text):
    print(f"PCT {pct} {text}", flush=True)


def cut_out(img, session):
    """The object without its background: RGBA, from the picture's own transparency or from a small U2-Net."""
    import numpy as np
    from PIL import Image
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        if np.asarray(img)[:, :, 3].min() < 250:
            return img
    rgb = img.convert("RGB")
    a = np.asarray(rgb.resize((320, 320), Image.LANCZOS)).astype(np.float32)
    a = (a / max(a.max(), 1e-6) - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
    net = session()
    m = net.run(None, {net.get_inputs()[0].name: a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    m = (m - m.min()) / max(float(m.max() - m.min()), 1e-6)
    out = rgb.convert("RGBA")
    out.putalpha(Image.fromarray((m * 255).astype(np.uint8)).resize(rgb.size, Image.LANCZOS))
    return out


def framed(img, ratio=0.85):
    """The object in the middle of a square, on the grey TripoSR expects."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img).astype(np.float32) / 255
    ys, xs = np.where(a[:, :, 3] > 0.5)
    if len(ys) < 0.005 * a.shape[0] * a.shape[1]:
        raise SystemExit("NOTHING found")
    a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = a.shape[:2]
    side = int(max(h, w) / ratio) + 1
    box = np.zeros((side, side, 4), np.float32)
    y, x = (side - h) // 2, (side - w) // 2
    box[y:y + h, x:x + w] = a
    rgb = box[:, :, :3] * box[:, :, 3:] + (1 - box[:, :, 3:]) * GRAY
    return Image.fromarray((rgb * 255).astype(np.uint8))


def stand_ins(home):
    """TripoSR's code asks for modules this use does not need, and for one that must be compiled."""
    import numpy as np
    import torch
    for n in ("rembg", "imageio"):
        sys.modules[n] = types.ModuleType(n)
    mc = types.ModuleType("torchmcubes")

    def marching_cubes(volume, level):
        from skimage.measure import marching_cubes as run
        v = volume.detach().cpu().numpy()
        if not v.min() < level < v.max():
            raise SystemExit("NOTHING found")
        points, faces = run(v, level)[:2]
        # TripoSR turns the order of the axes round afterwards, as torchmcubes gives them the other way
        return torch.from_numpy(points[:, ::-1].astype(np.float32).copy()), torch.from_numpy(faces.astype(np.int64))
    mc.marching_cubes = marching_cubes
    sys.modules["torchmcubes"] = mc
    import huggingface_hub
    vit = Path(tempfile.mkdtemp()) / "config.json"  # the picture reader is a plain ViT-B/16: the library's own defaults
    vit.write_text(json.dumps({"model_type": "vit"}))
    huggingface_hub.hf_hub_download = lambda *a, **k: str(vit)
    real = torch.load
    torch.load = lambda f, **k: real(f, **{**k, "weights_only": True, "mmap": True})  # numbers only, no code from the file
    sys.path.insert(0, str(home / "TripoSR"))


def finish(mesh, longest):
    """The biggest part, standing on the ground, with its longest side as asked, surfaces facing out."""
    import numpy as np
    parts = mesh.split(only_watertight=False)
    if len(parts) > 1:
        mesh = max(parts, key=lambda p: len(p.faces))
    if mesh.volume < 0:
        mesh.invert()
    lo, hi = mesh.bounds
    mesh.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    mesh.apply_scale(longest / float(np.max(hi - lo)))
    return mesh


def main(home, src, out, longest, grid):
    home = Path(home)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    from PIL import Image

    def session():
        import onnxruntime
        return onnxruntime.InferenceSession(str(home / "models" / "silueta.onnx"), providers=["CPUExecutionProvider"])
    say(3, "Finding the object in the picture")
    img = framed(cut_out(Image.open(src), session))
    say(8, "Loading the 3D model")
    import torch
    stand_ins(home)
    from tsr.system import TSR
    net = TSR.from_pretrained(str(home / "models"), config_name="config.yaml", weight_name="model.ckpt")
    net.eval()
    net.renderer.set_chunk_size(65536)
    say(30, "Working out the shape")
    with torch.no_grad():
        codes = net([img], device="cpu")
        say(55, "Making the surface")
        mesh = net.extract_mesh(codes, False, resolution=int(grid))[0]
    say(90, "Cleaning up the model")
    finish(mesh, float(longest)).export(out, file_type="stl")
    say(100, "Done")


if __name__ == "__main__":
    main(*sys.argv[1:6])
