"""A stand-in for stable-diffusion.cpp's sd-cli: its help, step progress, and a plain PNG of the asked size."""
import json
import os
import sys

a = sys.argv[1:]
if a == ["-h"]:
    print("usage: sd-cli [options]\n  -p, --prompt [PROMPT]\n  -o, --output OUTPUT\n  -s, --seed SEED\n  -i, --init-img [IMAGE]\n"
          "  --strength STRENGTH\n  --offload-to-cpu\n  -W, --width W\n  -H, --height H")
    sys.exit(0)
if os.environ.get("LOCALAI_SD_LOG"):
    with open(os.environ["LOCALAI_SD_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps(a) + "\n")
v = lambda f: a[a.index(f) + 1]  # noqa: E731
for k in ("diffusion", "vae", "llm"):
    assert os.path.isfile(v("--" + ("diffusion-model" if k == "diffusion" else k))), k
prompt = v("-p")
if "OUT OF MEMORY" in prompt:
    print("ggml_vulkan: Device memory allocation of size 2147483648 failed.\nErrorOutOfDeviceMemory")
    sys.exit(1)
print("loading tensors completed, taking 3.10s", flush=True)
for i in range(1, 9):
    print(f"  |{'=' * i}{' ' * (8 - i)}| {i}/8 - 0.01s/it", flush=True)
print("decoding 1 latents", flush=True)
from PIL import Image  # noqa: E402
Image.new("RGB", (int(v("-W")), int(v("-H"))), (90, 140, 200)).save(v("--output"))
print("save result image to 'out.png'")
