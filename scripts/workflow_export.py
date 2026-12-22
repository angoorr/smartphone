"""Reference projection for ComfyUI frontend 1.61.13 graphToPrompt exports."""
from copy import deepcopy


def stages(graph):
    yield graph
    for subgraph in graph.get("definitions", {}).get("subgraphs", []):
        yield from stages(subgraph)


def expected_export(source):
    graph = deepcopy(source)
    for stage in stages(graph):
        root = stage is graph
        indexes = {link[0] if root else link["id"]: link for link in stage["links"]}
        for node in stage["nodes"]:
            # inputAsSerialisable emits no slot_index. Connected indexes live in the link table.
            for slot in node.get("inputs", []):
                slot.pop("slot_index", None)
            if root:
                for slot in node.get("inputs", []) + node.get("outputs", []):
                    slot.pop("localized_name", None)
            if "inputs" not in node:
                continue
            node["inputs"] = [
                slot for slot in node["inputs"]
                if not (isinstance(slot.get("widget"), dict) and "link" in slot
                        and slot["link"] is None and not slot.get("label"))
            ]
            for i, slot in enumerate(node["inputs"]):
                if slot.get("link") and slot["link"] in indexes:
                    link = indexes[slot["link"]]
                    if root:
                        link[4] = i
                    else:
                        link["target_slot"] = i
    return graph


def compare(expected, actual, path="workflow"):
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key, value in expected.items():
            if key not in actual:
                raise AssertionError(f"{path}.{key} missing")
            compare(value, actual[key], f"{path}.{key}")
        return
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            raise AssertionError(f"{path} length {len(expected)} -> {len(actual)}; expected {repr(expected)[:450]}, got {repr(actual)[:450]}")
        for i, (a, b) in enumerate(zip(expected, actual)):
            compare(a, b, f"{path}[{i}]")
        return
    if isinstance(expected, bool) != isinstance(actual, bool) or expected != actual:
        raise AssertionError(f"{path}: expected {repr(expected)[:300]}, got {repr(actual)[:300]}")


def check_export(original, actual):
    expected = expected_export(original)
    # Match identified entities independently of export sort order. Never sort sockets or widgets.
    actual = deepcopy(actual)
    for doc in (expected, actual):
        for stage in stages(doc):
            for node in stage["nodes"]:
                # LGraphNode only emits widget values when there are serializable widgets.
                node.setdefault("widgets_values", [])
                for port in node.get("outputs", []):
                    if "links" in port and port["links"] is None:
                        port["links"] = []
            for items in [stage["nodes"], stage.get("definitions", {}).get("subgraphs", []), stage["links"]]:
                ids = [obj["id"] if isinstance(obj, dict) else obj[0] for obj in items]
                if len(set(ids)) != len(ids):
                    raise AssertionError("Duplicate graph entity identifier")
                items.sort(key=lambda item: str(item["id"] if isinstance(item, dict) else item[0]))
    compare(expected, actual)

def raw_differences(before, after, path="workflow"):
    """Preserve changed paths and value hashes without leaking embedded prompts."""
    import hashlib
    import json

    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

    entries = []
    def walk(left, right, loc):
        if type(left) in (int,float) and type(right) in (int,float) and left == right:
            return
        if type(left) is not type(right):
            entries.append({"path":loc,"change":"type","expected":digest(left),"observed":digest(right)})
        elif isinstance(left, dict):
            for key in sorted(left.keys() | right.keys()):
                if key not in left or key not in right:
                    entries.append({"path":loc+"."+key,"change":"added" if key in right else "missing"})
                else:
                    walk(left[key],right[key],loc+"."+key)
        elif isinstance(left,list):
            if len(left)!=len(right):
                entries.append({"path":loc,"change":"length","expected":len(left),"observed":len(right)})
            for i,(a,b) in enumerate(zip(left,right)):
                walk(a,b,f"{loc}[{i}]")
        elif left!=right:
            entries.append({"path":loc,"change":"value","expected":digest(left),"observed":digest(right)})
    walk(before,after,path)
    return entries
