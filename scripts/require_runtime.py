import json
from pathlib import Path
import subprocess
import sys
from evidence import identity

result=json.loads(Path("/usr/local/share/runpod/preflight-result.json").read_text())
assert result["status"]=="PASS" and result["run"]==sys.argv[1] and result["inputs"]==identity()
assert not Path("/evidence").exists()
assert not list(Path("/opt/ComfyUI/models").rglob("*.safetensors"))
assert not list(Path("/opt/ComfyUI/models").rglob("*.pth"))
subprocess.run([sys.executable,"-m","pip","check"],check=True)
import torch, spandrel
assert torch.version.cuda=="13.0"
release = json.loads(Path("/usr/local/share/runpod/llama-release.json").read_bytes())
version = subprocess.run(["llama-server", "--version"], check=True, capture_output=True, text=True)
assert release["commit"][:8] in version.stdout + version.stderr, "Unexpected llama.cpp revision"
assert (Path("/opt/llama/lib")/"libggml-cuda.so").is_file()
assert not Path("/opt/ComfyUI/custom_nodes/ElusarcaCI").exists()
assert not list(Path("/opt/ComfyUI/models").rglob("*.gguf"))
