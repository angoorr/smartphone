"""Check running loader schemas and the execution-relevant graph round trip."""
def choices(info, kind, field):
    inputs = info[kind]["input"]
    spec = inputs.get("required", {}).get(field) or inputs.get("optional", {})[field]
    return spec[0] if isinstance(spec[0], list) else spec[1]["options"]


def check_schema(info, assets):
    for kind, field, wanted in [
        ("CLIPLoader", "type", {"krea2"}),
        ("ClownsharKSampler_Beta", "sampler_name", {"linear/euler", "exponential/res_4s_munthe-kaas"}),
        ("ClownsharKSampler_Beta", "scheduler", {"beta", "kl_optimal"}),
        ("SesquiLatentUpscale", "model_format", {"Wan 2.1"}),
        ("QuickRatio", "preset", {"3:4","4:5","16:9","9:16"}),
        ("LoraLoaderModelOnly", "lora_name", {"mila-volkov.safetensors"}),
    ]:
        assert wanted <= set(choices(info,kind,field)), f"{kind}.{field} misses {wanted}"
    gguf = next(a["destination"].removeprefix("gguf/") for a in assets if a["id"] == "gguf")
    assert gguf in [str(item).replace(chr(92), "/") for item in choices(info,"PromptGenOptions","model")]


def project_graph(graph):
    subgraphs = {s["id"] for s in graph.get("definitions",{}).get("subgraphs",[])}
    def scope(thing):
        by_id = {n["id"]:n for n in thing["nodes"]}
        output = {}
        for ident, node in by_id.items():
            values = node.get("widgets_values", [])
            if node["type"] == "Power Lora Loader (rgthree)":
                # Non-row values belong to the dynamic add-LoRA header controls.
                values = [v for v in values if isinstance(v,dict) and "lora" in v]
            elif node["type"] in subgraphs:
                values = []  # Frontend materializes proxies for connected outer inputs.
            elif node["type"] == "QuickRatio" and len(values) == 6 and values[-1] is None:
                values = values[:5]  # The canvas preview has no runtime input.
            elif node["type"] == "PromptGenOptions":
                values = [values[0].replace(chr(92), "/"), *values[1:]]
            sockets = {slot["name"]:slot["link"] for slot in node.get("inputs",[])
                       if slot.get("link") is not None}
            output[ident] = (node["type"],node.get("mode",0),values,sockets)
        def link_key(link):
            ident, source, source_slot, target, target_slot, kind = (
                (link[key] for key in ("id","origin_id","origin_slot","target_id","target_slot","type"))
                if isinstance(link,dict) else link
            )
            # Use the logical name of the target socket. Widget-only socket entries
            # may be omitted and shift slot indexes on frontend export.
            named = next((key for key,num in output[target][3].items() if num == ident),None) if target in output else None
            origin = thing["inputs"][source_slot]["id"] if source == -10 else source_slot
            return ident,(source,origin,target,named if named is not None else target_slot,kind)
        return output,dict(link_key(link) for link in thing["links"])
    return scope(graph),{s["id"]:scope(s) for s in graph.get("definitions",{}).get("subgraphs",[])}


def check_communication(original,saved):
    assert project_graph(original) == project_graph(saved), "Export changed runnable nodes, links or widget values"


def check_prompt(prompt):
    assert prompt["1024"]["class_type"] == "SaveImage"
    samplers = [node["inputs"] for node in prompt.values() if node["class_type"] == "ClownsharKSampler_Beta"]
    assert len(samplers) == 2
    samplers.sort(key=lambda n:n["steps_to_run"],reverse=True)
    assert [(n["sampler_name"],n["scheduler"],n["steps"],n["steps_to_run"],n["denoise"]) for n in samplers] == [
        ("linear/euler","beta",15,12,1.0),("exponential/res_4s_munthe-kaas","kl_optimal",15,3,0.27)]
    assert samplers[0]["seed"] == samplers[1]["seed"]
    sampler_ids = {k for k,node in prompt.items() if node["class_type"] == "ClownsharKSampler_Beta"}
    decoder, = [n["inputs"] for n in prompt.values() if n["class_type"] == "VAEDecode"]
    assert decoder["samples"][0] in sampler_ids and decoder["samples"][1] == 1
    pass1, pass2 = prompt["1019:506"]["inputs"], prompt["1019:509"]["inputs"]
    assert pass1["model"] == ["1011",0] and pass2["model"] == ["1012",0]
    assert prompt["1011"]["inputs"]["model"] == prompt["1012"]["inputs"]["model"] == ["1010",0]
    assert decoder["samples"] == ["1019:509",1]
    upscale = prompt["1019:507"]["inputs"]
    assert upscale["latent"] == ["1019:506",1] and upscale["scale"] == 1.6
    assert prompt["1019:508"]["inputs"] == {
        "switch": ["1004",0], "on_false": ["1019:506",1], "on_true": ["1019:507",0]}
    assert pass2["latent_image"] == ["1019:508",0]
    assert {pin: prompt["1015:315"]["inputs"][pin] for pin in ("switch","on_false","on_true")} == {
        "switch": ["1001",0], "on_false": ["1006",0], "on_true": ["1015:314",0]}
    assert prompt["1015:314"]["inputs"]["on_false"] == ["1015:310",0]
    assert prompt["1015:313"]["inputs"]["on_false"] == ["1015:311",0]
    assert prompt["1015:313"]["inputs"]["on_true"] == ["1015:312",0]
    assert prompt["1015:311"]["inputs"]["image"] == prompt["1015:312"]["inputs"]["image"] == ["1009",0]
    assert prompt["1001"]["inputs"]["value"] is False and prompt["1004"]["inputs"]["value"] is True
