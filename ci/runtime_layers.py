"""Identify build inputs and enforce reuse of the published runtime layers."""
import hashlib
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
ZSTD = "application/vnd.oci.image.layer.v1.tar+zstd"
RUNTIME_ADDITIONS = 5
RELEASE_ADDITIONS = 1
PAYLOAD_TARGET_BYTES = 1_300_000_000


def cuda_reference(root):
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    return next(ref for ref in re.findall(r"^FROM (nvidia/cuda:\S+@sha256:[0-9a-f]{64}) AS system$", dockerfile, re.M))


def runtime_key(root):
    dockerfile = (root / "Dockerfile").read_bytes()
    recipe, boundary, _ = dockerfile.partition(b"\nFROM scratch AS project-files\n")
    if not boundary:
        raise ValueError("Runtime and project stages are missing their boundary")
    inputs = {".dockerignore": (root / ".dockerignore").read_bytes(), "runtime recipe": recipe,
              "published format": b"oci-zstd10-four-payloads-one-release-overlay"}
    # Local bind mounts in the base recipe. Absolute paths are from other stages.
    for path in re.findall(rb"\bsource=([^,\s]+)", recipe):
        name = path.decode()
        if not name.startswith("/"):
            inputs[name] = (root / name).read_bytes()
    for path in (root / "custom_nodes").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            inputs[path.relative_to(root).as_posix()] = path.read_bytes()
    hashes = {name: hashlib.sha256(content).hexdigest() for name, content in inputs.items()}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def manifest_layers(path):
    layers = json.loads(path.read_bytes())["layers"]
    if not layers:
        raise ValueError("Image manifest contains no runtime layers")
    result = []
    for layer in layers:
        if layer["mediaType"] != ZSTD:
            raise ValueError("Every published filesystem layer must use OCI zstd")
        digest, size = layer["digest"], layer["size"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or type(size) is not int or size <= 0:
            raise ValueError("Invalid layer digest or compressed size")
        result.append((digest, size))
    return result


def verify_cuda(cuda_config, runtime_config, runtime_manifest):
    cuda = json.loads(cuda_config.read_bytes())["rootfs"]["diff_ids"]
    runtime = json.loads(runtime_config.read_bytes())["rootfs"]["diff_ids"]
    if not cuda or runtime[:len(cuda)] != cuda:
        raise ValueError("The published runtime changes the uncompressed CUDA layers or their order")
    if len(runtime) != len(cuda) + RUNTIME_ADDITIONS or len(runtime) != len(manifest_layers(runtime_manifest)):
        raise ValueError("Expected exactly five runtime layers above the inherited CUDA layers")
    return len(cuda)


def verify_reuse(base_path, release_path):
    base = manifest_layers(base_path)
    release = manifest_layers(release_path)
    if release[:len(base)] != base:
        raise ValueError("Release does not preserve the ordered base layer digests and sizes")
    app = release[len(base):]
    if len(app) != RELEASE_ADDITIONS:
        raise ValueError("Expected exactly one combined layer for project files and release evidence")
    payloads = base[-(RUNTIME_ADDITIONS - 1):]
    largest = max(size for _, size in payloads)
    return {
        "payload_layers": [{"digest": digest, "compressed_bytes": size} for digest, size in payloads],
        "largest_payload_compressed_bytes": largest,
        "payload_target_bytes": PAYLOAD_TARGET_BYTES,
        "payload_target_met": largest <= PAYLOAD_TARGET_BYTES,
        "layer_media_type": ZSTD,
        "compression_level_requested": 10,
        "cuda_layers": len(base) - RUNTIME_ADDITIONS,
        "layers_above_cuda": RUNTIME_ADDITIONS + len(app),
        "runtime_layers": len(base),
        "runtime_compressed_bytes": sum(size for _, size in base),
        "release_layers": len(release),
        "release_overlay_layers": len(app),
        "release_overlay_compressed_bytes": sum(size for _, size in app),
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["key"]:
        print(runtime_key(ROOT))
    elif sys.argv[1:] == ["cuda-ref"]:
        print(cuda_reference(ROOT))
    elif len(sys.argv) == 5 and sys.argv[1] == "verify-cuda":
        try:
            count = verify_cuda(*(Path(p) for p in sys.argv[2:]))
            print(f"Verified {count} unchanged uncompressed CUDA layers and five zstd runtime additions.")
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"Runtime publication blocked: {exc}") from None
    elif len(sys.argv) == 4 and sys.argv[1] == "verify":
        try:
            print(json.dumps(verify_reuse(*(Path(p) for p in sys.argv[2:])), indent=2))
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"Image release blocked: {exc}") from None
    else:
        raise SystemExit("Usage: runtime_layers.py key | cuda-ref | verify-cuda CUDA.json RUNTIME.json MANIFEST.json | verify BASE.json RELEASE.json")
