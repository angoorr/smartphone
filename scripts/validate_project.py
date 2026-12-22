"""Validate the exact shipped graph, dependency inventories and startup budget."""
import hashlib
import json
from pathlib import Path
import re

from setup_models import character_url, planned_range_count

ROOT = Path(__file__).resolve().parents[1]
def read(path):
    return json.loads((ROOT/path).read_bytes())


graph_path = ROOT/"workflows/Original.json"
graph = read("workflows/Original.json")
audit = read("manifest/graph-audit.json")["Original"]
assert hashlib.sha256(graph_path.read_bytes()).hexdigest() == audit["sha256"]
assert (len(graph["nodes"]), len(graph["definitions"]["subgraphs"])) == (25,4)
assert "workflows/Original.json -text" in (ROOT/".gitattributes").read_text()
root_nodes = {n["id"]: n for n in graph["nodes"]}
assert [root_nodes[i]["widgets_values"][0] for i in (1001,1002,1003,1004,1022)] == [False,False,False,True,True]
assert root_nodes[1013]["widgets_values"][0] == "3:4"
for key in (1011,1012):
    assert any(isinstance(v,dict) and v.get("lora") == "mila-volkov.safetensors" and v["on"]
               for v in root_nodes[key]["widgets_values"])
picture = ROOT/"input"/root_nodes[1009]["widgets_values"][0]
assert picture.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
scopes = [graph] + graph["definitions"]["subgraphs"]
nodes = {n["type"] for g in scopes for n in g["nodes"]}
assert nodes == {n["type"] for n in read("manifest/nodes.json")}
for scope in scopes:
    assert len({n["id"] for n in scope["nodes"]}) == len(scope["nodes"])
    assert len({link["id"] if isinstance(link,dict) else link[0] for link in scope["links"]}) == len(scope["links"])
packs = read("manifest/packs.json")
assert {n["name"] for n in packs["packs"]} == {"RES4LYF","rgthree-comfy","ComfyUI-post-processing-nodes","SesquiLSR","ComfyUI-Prompt-Manager","ComfyUI-QuickRatio"}
assert packs["bundled_weights"][0]["bytes"] == 12_264_656
assets = read("manifest/assets.lock.json")
assert len(assets) == len({a["destination"] for a in assets}) == len({a["id"] for a in assets}) == 14
assert sum(a["bytes"] for a in assets) == 45_184_369_150
for a in assets:
    assert re.fullmatch(r"[0-9a-f]{64}",a["sha256"])
    assert re.fullmatch(r"[0-9a-f]{40}",a["revision"])
    assert a["urls"][0].startswith(f"https://huggingface.co/{a['repo']}/resolve/{a['revision']}/")
assert {a["id"] for a in assets} == {
    "diffusion","encoder","vae","phone","gguf","projector","textfusion","detailer","candid-snap",
    "instagram","skindetails","snofs-krea","snofs-photo","realistic-snapshot",
}
assert sum(planned_range_count(a,a["bytes"],None) for a in assets) == 52
assert character_url({}) == "" and character_url({"HF_TOKEN":"local-test"}).endswith("/mila-volkov.safetensors")
assert character_url({"HF_TOKEN":"local-test","DOWNLOAD_BUNDLED_MILA":"0"}) == ""
dockerfile = (ROOT/"Dockerfile").read_text()
runtime = read("manifest/runtime.json")
llama = read("manifest/llama-release.json")
assert runtime["comfyui"]["reference_commit"] in dockerfile
assert llama["commit"] == runtime["llama"]["commit"] and llama["tag"] == "b13598"
assert llama["cuda"] == "12.8" and len(llama["assets"]) == 2
for row in llama["assets"]:
    assert row["bytes"] > 1_000_000 and re.fullmatch(r"[0-9a-f]{64}",row["sha256"])
    assert row["url"].startswith(f"https://github.com/ggml-org/llama.cpp/releases/download/{llama['tag']}/")

for match in re.findall(r"(?:source=|^COPY )([^,\s]+)",dockerfile,re.M):
    if not match.startswith(("/", "--")):
        assert (ROOT/match).exists(), match
print("Original workflow, six node packs, fourteen public models, and 52 startup ranges verified.")
