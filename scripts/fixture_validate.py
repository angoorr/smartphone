"""Read-only ComfyUI validation route registered only in the CPU browser stage."""
from importlib import import_module
from itertools import product
from pathlib import Path
from uuid import uuid4

from aiohttp import web
from server import PromptServer

NODE_CLASS_MAPPINGS = {}


def smoke_routes(prompt):
    from nodes import NODE_CLASS_MAPPINGS as nodes

    switch = nodes["ComfySwitchNode"]
    choices = {}
    for auto, image, changes in product((False,True), repeat=3):
        settings = {"1001":auto, "1002":image, "1003":changes}
        current = "1015:315"
        while prompt[current]["class_type"] == "ComfySwitchNode":
            args = prompt[current]["inputs"]
            branch, = switch.check_lazy_status(settings[args["switch"][0]], on_false=None, on_true=None)
            current = args[branch][0]
        expected = "1006" if not auto else "1015:310" if not image else "1015:312" if changes else "1015:311"
        assert current == expected
        choices["".join(str(int(x)) for x in (auto,image,changes))] = current

    ratio = nodes["QuickRatio"]()
    native = ratio.get_dimensions("3:4",1152,16)
    base = ratio.get_dimensions("3:4",1280,80)
    assert native == (864,1152) and base == (960,1280)
    matching_gguf = prompt["1015:319"]["inputs"]["model"]
    module = import_module(nodes["PromptGenOptions"].__module__)
    manager = import_module("..py.model_manager", package=module.__package__)
    projector = Path(manager.get_mmproj_path(matching_gguf))
    assert projector.name == "mmproj-BF16.gguf" and projector.parent.name == "Elusarca_Qwen"
    return {"prompt_routes":choices,"native":native,"2k_base":base,"projector":projector.name}


@PromptServer.instance.routes.post("/elusarca-ci/validate")
async def validate_fixture(request):
    from execution import validate_prompt
    payload = await request.json()
    prompt = payload["prompt"]
    result = await validate_prompt(str(uuid4()), prompt, None)
    smoke = smoke_routes(prompt) if result[0] else None
    return web.json_response({"valid":result[0],"outputs":result[2],"errors":result[3],"route_smoke":smoke})
