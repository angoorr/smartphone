"""Run both web interfaces and the finite model installer."""
import base64
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen

ROOT = Path("/opt/ComfyUI")
SHARE = Path("/usr/local/share/runpod")
HERE = Path(__file__).parent


def credential(name):
    value = os.environ.get(name, "")
    if not value.strip() or value.startswith("{{") or "\n" in value or "\r" in value:
        raise RuntimeError(f"Set {name} to a resolved RunPod secret")
    return value


EDITOR_PATH = "/?elusarca-smartphone-v2=editor"
COMFY_USERNAME = "admin"


def public_comfy_enabled(env):
    value = env.get("COMFYUI_PUBLIC", "0").strip()
    if value not in ("", "0", "1"):
        raise RuntimeError("Set COMFYUI_PUBLIC to 1 for public access or leave it unset")
    return value == "1"


def comfy_headers(password):
    if password is None:
        return {}
    auth = base64.b64encode((COMFY_USERNAME+":"+password).encode()).decode()
    return {"Authorization": "Basic " + auth}


def render_gateway(hashed):
    auth = ""
    if hashed is not None:
        auth = f"basic_auth {{\n            admin {hashed}\n            comfy {hashed}\n        }}"
    return """{
    admin off
    auto_https off
    persist_config off
}
:8188 {
    @landing {
        method GET HEAD
        path /
        not query elusarca-smartphone-v2=editor
    }
    handle @landing {
        header Content-Type "text/html; charset=utf-8"
        header Cache-Control "no-store"
        header Referrer-Policy "no-referrer"
        respond "<!doctype html><title>ComfyUI</title><link rel='icon' href='data:,'><a href='/?elusarca-smartphone-v2=editor'>ComfyUI</a>" 200
    }
    handle {
        """ + auth + """
        reverse_proxy 127.0.0.1:8189 {
            header_up -Authorization
        }
    }
}
"""


def gateway_config(password):
    hashed = None
    if password is not None:
        result = subprocess.run(["caddy", "hash-password"], input=(password+"\n").encode(),
                                capture_output=True, check=True)
        hashed = result.stdout.decode().strip()
        if not hashed.startswith("$2"):
            raise RuntimeError("Caddy did not return a bcrypt hash")
    cfg = Path("/run/elusarca-smartphone-v2.Caddyfile")
    fd = os.open(cfg, os.O_WRONLY | os.O_TRUNC | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(render_gateway(hashed))
    return cfg


def jupyter_command():
    return ["/opt/jupyter/bin/jupyter-lab", "--no-browser", "--allow-root",
            "--ServerApp.ip=0.0.0.0", "--ServerApp.port=8888", "--ServerApp.port_retries=0",
            "--ServerApp.allow_remote_access=True", "--ServerApp.log_level=WARN",
            "--ServerApp.extra_services=jupyter_entry", f"--ServerApp.root_dir={ROOT}"]


def discovered(info, assets):
    loaders = {
        "diffusion_models": ("UNETLoader", "unet_name"),
        "text_encoders": ("CLIPLoader", "clip_name"),
        "vae": ("VAELoader", "vae_name"),
        "checkpoints": ("CheckpointLoaderSimple", "ckpt_name"),
        "loras": ("LoraLoaderModelOnly", "lora_name"),
    }
    for row in assets:
        folder, name = row["destination"].split("/", 1)
        if folder == "gguf" and name.rsplit("/",1)[-1].lower().startswith("mmproj"):
            continue  # The installer verifies the projector. Prompt Manager lists the main GGUF only.
        cls, field = ("PromptGenOptions", "model") if folder == "gguf" else loaders[folder]
        inputs = info[cls]["input"]
        options = inputs.get("required", {}).get(field) or inputs.get("optional", {})[field]
        if name not in [str(choice).replace(chr(92), "/") for choice in (options[0] if isinstance(options[0], list) else options[1]["options"])]:
            return False
    return True


def prepare_user_assets(profile):
    """Seed the optional frontend libraries on a fresh profile."""
    (profile / "subgraphs").mkdir(parents=True, exist_ok=True)
    try:
        with (profile / "comfy.templates.json").open("x", encoding="utf-8") as stream:
            stream.write("[]\n")
    except FileExistsError:
        pass


def serve(cpu=False, fixtures=False):
    jupyter = credential("JUPYTER_PASSWORD")
    comfy = None if public_comfy_enabled(os.environ) else credential("COMFYUI_PASSWORD")
    if comfy is None:
        print("ComfyUI public mode selected. The proxy URL grants access to the editor and API.", flush=True)
    cfg = gateway_config(comfy)
    prepare_user_assets(ROOT / "user/default")
    app_env = {k:v for k,v in os.environ.items()
               if k not in ("HF_TOKEN", "CIVITAI_TOKEN", "CHARACTER_LORA_URL", "JUPYTER_PASSWORD", "COMFYUI_PASSWORD")}
    model_env = {k:v for k,v in os.environ.items() if k not in ("JUPYTER_PASSWORD", "COMFYUI_PASSWORD")}
    commands = [
        ("comfy", [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8189", *(["--cpu"] if cpu else [])], app_env),
        ("gateway", ["caddy", "run", "--config", str(cfg), "--adapter", "caddyfile"], app_env),
        ("jupyter", jupyter_command(), {**app_env, "JUPYTER_TOKEN": jupyter}),
    ]
    if not fixtures:
        commands.append(("models", [sys.executable, str(HERE/"setup_models.py")], model_env))
    stopped = False
    def stop(*_):
        nonlocal stopped
        stopped = True
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    processes = {}
    state = Path("/run/elusarca-smartphone-v2-status.json")
    started = time.monotonic()
    assets = json.loads((SHARE/"assets.lock.json").read_text())
    if not fixtures:
        from setup_models import character_url, enabled_assets
        assets = enabled_assets(assets, os.environ)
    model_status = "fixtures" if fixtures else "running"
    previous = None
    print("Starting ComfyUI on port 8188 and token-protected JupyterLab on port 8888.", flush=True)
    try:
        for key,args,env in commands:
            processes[key] = subprocess.Popen(args, cwd=ROOT, env=env, start_new_session=True)
        while not stopped:
            for key,proc in list(processes.items()):
                code = proc.poll()
                if code is None:
                    continue
                if key != "models":
                    raise RuntimeError(f"{key} exited with status {code}")
                del processes[key]
                model_status = "verified" if code == 0 else "failed"
                if code:
                    print("WORKFLOW INCOMPLETE: model installer failed. Both web services stay available.", flush=True)
                else:
                    print(f"All models verified at process +{time.monotonic()-started:.1f}s", flush=True)
            c_ready = j_ready = choices = False
            try:
                # Wait for the backend listener before asking the gateway to proxy the health probe.
                with socket.create_connection(("127.0.0.1", 8189), timeout=0.5):
                    pass
                with urlopen(Request("http://127.0.0.1:8188/object_info",headers=comfy_headers(comfy)), timeout=2) as response:
                    info = json.load(response)
                    node_ids = {n["type"] for n in json.loads((SHARE/"nodes.json").read_text()) if n["kind"]=="backend"}
                    c_ready = node_ids.issubset(info)
                    configured = list(assets)
                    if model_status == "verified" and character_url(os.environ):
                        name = json.loads((ROOT/".model-staging/character-selection.json").read_text())
                        configured.append({"destination":name})
                    choices = c_ready and discovered(info,configured)
            except (OSError, ValueError, KeyError):
                pass
            try:
                with urlopen(Request("http://127.0.0.1:8888/api/status",headers={"Authorization":"token "+jupyter}), timeout=2) as response:
                    j_ready = "kernels" in json.load(response)
            except (OSError, ValueError):
                pass
            status = dict(comfy=c_ready,jupyter=j_ready,models=model_status,choices=choices,
                          local_ready=c_ready and j_ready and choices and model_status=="verified")
            if status != previous:
                tmp = state.with_suffix(".tmp")
                tmp.write_text(json.dumps(status)+"\n")
                tmp.replace(state)
                for key,label in (("comfy","ComfyUI"),("jupyter","JupyterLab")):
                    if status[key] and not (previous or {}).get(key):
                        print(f"{label} locally reachable at process +{time.monotonic()-started:.1f}s", flush=True)
                if status["local_ready"]:
                    print("Both services and verified model choices are locally ready. Open ports 8188 and 8888 in RunPod Connect.", flush=True)
                    print("=== TEMPLATE READY (inside Pod) ===", flush=True)
                previous = status
            time.sleep(2)
    finally:
        state.unlink(missing_ok=True)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for proc in processes.values():
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    pass
            if sig == signal.SIGTERM:
                deadline = time.monotonic()+8
                for proc in processes.values():
                    try:
                        proc.wait(timeout=max(0, deadline-time.monotonic()))
                    except subprocess.TimeoutExpired:
                        break
        for proc in processes.values():
            proc.wait()

if __name__ == "__main__":
    serve(cpu="--cpu-fixtures" in sys.argv,fixtures="--cpu-fixtures" in sys.argv)

