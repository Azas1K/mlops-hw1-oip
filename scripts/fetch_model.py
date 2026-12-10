"""Скачивает модель с Hugging Face по зафиксированной ревизии и сверяет SHA256.

Использует только стандартную библиотеку: запускается и в CI, и в builder-стадии Docker.
    python scripts/fetch_model.py [model_dir]
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

model_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "model")
meta = json.loads((model_dir / "metadata.json").read_text())
target = model_dir / meta["file"]

if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == meta["sha256"]:
    print(f"{target} already present, sha256 ok")
    sys.exit(0)

url = f"https://huggingface.co/{meta['hf_repo']}/resolve/{meta['hf_revision']}/{meta['file']}"
print(f"downloading {url}")
with urllib.request.urlopen(url, timeout=60) as r:
    data = r.read()
digest = hashlib.sha256(data).hexdigest()
if digest != meta["sha256"]:
    sys.exit(f"sha256 mismatch: got {digest}, expected {meta['sha256']}")
target.write_bytes(data)
print(f"saved {target} ({len(data)} bytes), sha256 ok")
