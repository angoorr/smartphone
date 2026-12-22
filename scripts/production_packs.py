"""Install and verify the six pinned workflow dependencies."""
import json
from pathlib import Path
import tomllib

from packaging.requirements import Requirement
from pack_archives import ROOT, install_packs, verify_bundled_weights


def requirements(packs, root):
    result = set()
    for pack in packs:
        parent = root / pack["name"]
        req = parent / "requirements.txt"
        values = req.read_text(encoding="utf-8-sig").splitlines() if req.is_file() else []
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file():
            project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
            values += project.get("dependencies", [])
        for entry in values:
            text = entry.partition("#")[0].strip()
            if not text:
                continue
            parsed = Requirement(text)
            if parsed.url:
                raise ValueError("Direct Python requirement needs an explicit lock")
            if parsed.name.lower() == "opencv-python":
                # Only the wheel differs. RES4LYF uses cv2, never a desktop GUI.
                text = "opencv-python-headless==4.13.0.92"
            result.add(text)
    return sorted(result)


def guard_optional_lora_preview(root):
    """Check ComfyUI's registry before Prompt Manager imports an optional UI."""
    folder = root / "ComfyUI-Prompt-Manager/js"
    path = "/extensions/ComfyUI-Lora-Manager/preview_tooltip.js"
    symbols = {"prompt_manager_advanced.js": "previewModule", "recipe_builder.js": "mod"}
    for filename, symbol in symbols.items():
        js = folder / filename
        content = js.read_text(encoding="utf-8")
        line = f'        const {symbol} = await import("{path}");'
        guard = (
            '        const response = await api.fetchApi("/extensions");\n'
            f'        if (!response.ok || !(await response.json()).includes("{path}")) return null;\n'
        )
        if content.count(line) != 1:
            raise ValueError(f"Optional preview integration changed in {filename}")
        js.write_text(content.replace(line, guard + line), encoding="utf-8")


def install(config, root=ROOT, archive=None):
    if archive is None:
        install_packs(config["packs"], root)
    else:
        install_packs(config["packs"], root, archive)
    verify_bundled_weights(root, config["bundled_weights"])
    guard_optional_lora_preview(root)
    return requirements(config["packs"], root)


if __name__ == "__main__":
    config = json.loads(Path("/tmp/packs.json").read_bytes())
    Path("/tmp/pack-requirements.txt").write_text("\n".join(install(config))+"\n")
