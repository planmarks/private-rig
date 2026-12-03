import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_ollama  # noqa: E402

T = Path(tempfile.mkdtemp())
for n in ("WORKSPACE", "LIBRARY", "STATE"):
    (T / n).mkdir()
    os.environ["LOCALAI_" + n] = str(T / n)
os.environ["LOCALAI_OLLAMA"] = f"http://127.0.0.1:{fake_ollama.start()}"
