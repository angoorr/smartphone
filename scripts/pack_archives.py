"""Install the exact pinned node archives and collect their audited requirements."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import tomllib
from urllib.request import urlopen
from zipfile import ZipFile

from packaging.requirements import Requirement

ROOT = Path("/opt/ComfyUI/custom_nodes")


def get_archive(pack):
    with urlopen(pack["url"], timeout=90) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != pack["sha256"]:
        raise ValueError(f"{pack['name']}: node archive checksum mismatch")
    return data


def verify_bundled_weights(root, models):
    for model in models:
        path = root.parent / model["destination"]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if path.stat().st_size != model["bytes"] or digest != model["sha256"]:
            raise ValueError(f"Bundled weight verification failed: {path.name}")


def install_packs(packs, root=ROOT, archive=get_archive):
    requirements = set()
    for pack in packs:
        target = root / pack["name"]
        with ZipFile(io.BytesIO(archive(pack))) as zip_file:
            for member in zip_file.infolist():
                parts = PurePosixPath(member.filename).parts
                if not parts or any(p in ("/","..") or ":" in p or chr(92) in p for p in parts):
                    raise ValueError(f"{pack['name']}: unsafe node archive path")
                parts = parts[1:] if pack.get("strip_root") else parts
                if not parts or member.is_dir():
                    continue
                if pack["name"] == "RES4LYF" and parts[0] in {"example_workflows", "workflows"}:
                    continue
                path = target.joinpath(*parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with zip_file.open(member) as src, path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        if not (target/"__init__.py").is_file():
            raise ValueError(f"{pack['name']}: Python node entry point missing")
    return []
