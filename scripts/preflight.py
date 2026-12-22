"""Run isolated CPU preflight. Only a complete successful result permits production."""
import base64
from copy import deepcopy
import hashlib
from importlib.metadata import distribution
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from evidence import identity
from start_services import COMFY_USERNAME, EDITOR_PATH, ROOT, SHARE, discovered

READY = """() => window.app?.rootGraph === window.graph && !!window.graph
 && app.extensionManager?.workflow?.tabsRestored === true
 && app.extensionManager?.spinner === false
 && !!app.extensionManager?.workflow?.activeWorkflow
 && typeof app.canvas?.setGraph === 'function' && typeof app.loadGraphData === 'function'
 && !!window.LiteGraph?.registered_node_types?.["QuickRatio"]
 && !!window.LiteGraph?.registered_node_types?.["Power Lora Loader (rgthree)"]"""
URL = "http://127.0.0.1:8188"
source = ROOT/"user/default/workflows/Original.json"
report = Path(sys.argv[1])
gates = {f"V{i:02}":"NOT_RUN" for i in range(1,9)}
stage = "setup"

FRONTEND_VERSION = "1.62.3"
CI_EDITOR_SETTINGS = {
    "Comfy.InstalledVersion": FRONTEND_VERSION,
    "Comfy.TutorialCompleted": True,
    "Comfy.Templates.HasOpenedLibrary": True,
}


# The pinned frontend restores its bundled Z-Image starter graph before import.
# Give that disposable graph the same filename-only fixtures as the shipped graph.
CI_STARTER_MODEL_FIXTURES = (
    "diffusion_models/z_image_turbo_bf16.safetensors",
    "text_encoders/qwen_3_4b.safetensors",
    "vae/ae.safetensors",
)


def prepare_model_fixtures(models, assets):
    graph_fixtures = tuple(asset["destination"] for asset in assets)
    for destination in (*graph_fixtures, *CI_STARTER_MODEL_FIXTURES):
        path = models / destination
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def prepare_editor_profile(profile):
    """Start the workflow test with a known post-onboarding editor profile."""
    (profile/"subgraphs").mkdir(exist_ok=True)
    (profile/"comfy.templates.json").write_text("[]", encoding="utf-8")
    (profile/"comfy.settings.json").write_text(
        json.dumps(CI_EDITOR_SETTINGS)+"\n", encoding="utf-8"
    )


def verify_editor_profile(settings):
    for key, expected in CI_EDITOR_SETTINGS.items():
        actual = settings.get(key)
        if type(actual) is not type(expected) or actual != expected:
            raise AssertionError(f"ComfyUI did not load the expected CI setting {key}")


def read(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=10) as r:
        return r.read()


def deny(url):
    try:
        read(url)
    except HTTPError as e:
        assert e.code in (401,403)
        return
    raise AssertionError("Protected route did not deny anonymous request")


class BrowserDiagnosticsError(AssertionError):
    def __init__(self, events):
        super().__init__("Unexpected browser activity")
        self.events = events


def safe_frontend_exception(description, origin):
    """Keep a JS exception signature and local bundle frames without user data."""
    headline = description.splitlines()[0].strip() if description else ""
    known_names = {
        "Error", "TypeError", "RangeError", "ReferenceError", "SyntaxError",
        "DataCloneError", "InvalidStateError", "AbortError",
    }
    name = headline.split(":", 1)[0]
    if name not in known_names:
        return None
    frames = []
    local_frame = re.compile(
        re.escape(origin) + r"(/assets/[A-Za-z0-9_-]+\.js):(\d+):(\d+)"
    )
    for line in description.splitlines()[1:]:
        match = local_frame.search(line)
        if not match:
            continue
        path, line_no, column = match.groups()
        frames.append({"path":path, "line":int(line_no), "column":int(column)})
        if len(frames) == 8:
            break
    evidence = {"name":name, "frames":frames}
    if (name == "TypeError" and "Cannot read properties of null (reading 'map')" in headline
        and "at collectReservedLinkIds (" in description
        and any(f["path"].startswith("/assets/litegraph-") for f in frames)):
        evidence["signature"] = "null floating-link array in LiteGraph"
    elif name == "DataCloneError":
        evidence["signature"] = "structured data could not be cloned"
    return evidence


FOLDER_PATHS = "/internal/folder_paths"


def single_canceled_get(events):
    if len(events) != 1:
        return False
    event = events[0]
    return (
        event["kind"] == "request failed"
        and event["network_error"] == "net::ERR_ABORTED"
        and event["method"] == "GET"
        and not event["navigation"]
    )


def superseded_folder_scan(events):
    return (
        single_canceled_get(events)
        and events[0]["origin"] == "local"
        and events[0]["path"] == FOLDER_PATHS
        and events[0]["resource_type"] == "xhr"
        and events[0]["stage"].endswith(("workflow import", "active workflow tab"))
    )


def isolated_cancel(events):
    return (
        single_canceled_get(events)
        and events[0]["path"] is None
        and events[0]["resource_type"] in ("fetch", "xhr", "image", "other")
    )


def inspect_with_replay(browser, workflow, label):
    try:
        return inspect(browser, workflow, label)
    except BrowserDiagnosticsError as error:
        if not isolated_cancel(error.events):
            raise
        print(f"{label} observed one canceled GET. Replaying once in a fresh browser context.", flush=True)
        return inspect(browser, workflow, label, evidence_suffix="-retry")


def inspect(browser, doc, label, evidence_suffix=""):
    global stage
    from playwright.sync_api import expect
    credentials = {"username":COMFY_USERNAME,"password":comfy} if comfy is not None else None
    with browser.new_context(http_credentials=credentials, service_workers="block") as session:
        # Isolate the pinned editor's external crash-reporting endpoint in CI.
        def editor_telemetry(url):
            parsed=urlsplit(url)
            return (parsed.scheme=="https" and parsed.netloc=="o4507954455314432.ingest.us.sentry.io"
                    and parsed.path=="/api/4508621568475136/envelope/")
        session.route(editor_telemetry,lambda route: route.fulfill(status=204))
        page = session.new_page()
        # Exercise Chromium's native authentication challenge. HTTP request interception
        # does not populate the credentials Chromium reuses for the WebSocket upgrade.
        errors = []
        challenges = []
        sockets = {}
        upgrades = []
        startup_folder_requests = set()
        workflow_responses = set()
        canceled_settings = {}
        empty_preview_path = "/api/impact/get/pb_id_image"
        empty_preview_id = None
        finisher_reads = {"/koo/finisher/presets", "/koo/finisher/lut_config"}
        sampler_settings = {"topClownDog", "enableDebugLogs", "displayCategory"}
        palette_path = "/api/settings/Comfy.CustomColorPalettes"
        folder_paths_rechecked = False
        cdp = session.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Runtime.enable")
        frontend_exceptions = []
        def console_exception(event):
            if event.get("type") != "error" or len(frontend_exceptions) >= 8:
                return
            for arg in event.get("args", []):
                if arg.get("subtype") != "error":
                    continue
                detail = safe_frontend_exception(arg.get("description", ""), URL)
                if detail:
                    frontend_exceptions.append({"stage":stage, **detail})
                    break
        cdp.on("Runtime.consoleAPICalled", console_exception)
        cdp.on("Network.webSocketCreated",lambda event:sockets.update({event["requestId"]:event["url"]}))
        def handshake(event):
            socket = urlsplit(sockets.get(event["requestId"],""))
            if socket.netloc == urlsplit(URL).netloc and socket.path == "/ws":
                upgrades.append(event["response"]["status"])
        cdp.on("Network.webSocketHandshakeResponseReceived",handshake)
        def record(kind, url="", status=None):
            path = urlsplit(url).path
            # Distinguish reviewed local routes without exposing query strings or user-data paths.
            is_local = urlsplit(url).netloc == urlsplit(URL).netloc
            if not is_local:
                path = None
            elif path.startswith(("/api/userdata/", "/userdata/")):
                path = "/api/userdata/<file>"
            elif path == FOLDER_PATHS:
                pass
            elif path == "/reslyf/settings" or path in finisher_reads:
                pass
            elif path.startswith("/internal/"):
                path = "/internal/<route>"
            elif path.startswith(("/api/", "/assets/", "/extensions/", "/scripts/", "/rgthree/api/")):
                if not re.fullmatch(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]*", path):
                    path = "/<local editor resource>"
            elif path not in ("/", "/object_info", "/ws", "/extensions", "/settings", "/prompt", "/queue"):
                path = None
            errors.append({"kind":kind,"path":path,"status":status})
        page.on("pageerror", lambda error:record("page exception"))
        def http_response(response):
            if response.status < 400:
                url = urlsplit(response.url)
                if url.netloc == urlsplit(URL).netloc and response.status == 200:
                    workflow_responses.add((response.request.method,url.path))
                return
            if (stage.endswith("browser navigation") and response.status == 401
                and response.url == URL+EDITOR_PATH and response.request.is_navigation_request()
                and response.headers.get("www-authenticate","").lower().startswith("basic ")):
                challenges.append(401)
                return
            record("HTTP response",response.url,response.status)
        page.on("response",http_response)
        def request_failed(request):
            record("request failed", request.url)
            reason = request.failure or ""
            errors[-1]["network_error"] = reason if re.fullmatch(r"net::ERR_[A-Z0-9_]+", reason) else None
            errors[-1]["method"] = request.method
            errors[-1]["resource_type"] = request.resource_type
            errors[-1]["navigation"] = request.is_navigation_request()
            errors[-1]["origin"] = (
                "local" if urlsplit(request.url).netloc == urlsplit(URL).netloc
                else "external" if urlsplit(request.url).scheme in ("http", "https") else "inline"
            )
            errors[-1]["stage"] = stage
            if errors[-1]["origin"] == "external":
                host = urlsplit(request.url).hostname
                if host and re.fullmatch(r"[a-z0-9.-]{1,253}", host):
                    errors[-1]["external_host"] = host
            if (editor_telemetry(request.url) and request.method == "POST"
                and not request.is_navigation_request() and reason=="net::ERR_ABORTED"):
                errors[-1]["reconciled"]="isolated editor telemetry request canceled"
            if (errors[-1]["path"] == empty_preview_path and empty_preview_id
                and parse_qs(urlsplit(request.url).query) == {"id": [empty_preview_id]}):
                errors[-1]["saved_empty_preview"] = True
            if errors[-1]["path"] == "/reslyf/settings":
                try:
                    value = request.post_data_json
                    if isinstance(value,dict) and set(value) == {"setting","value"} and value["setting"] in sampler_settings and type(value["value"]) is bool:
                        canceled_settings[len(errors)-1] = value
                        errors[-1]["reviewed_sampler_setting"] = value["setting"]
                except (ValueError, TypeError):
                    pass
        def track_folder_paths(request):
            if urlsplit(request.url).netloc == urlsplit(URL).netloc and urlsplit(request.url).path == FOLDER_PATHS:
                startup_folder_requests.add(request)

        page.on("request", track_folder_paths)
        page.on("requestfinished", lambda request: startup_folder_requests.discard(request))
        page.on("requestfailed", lambda request: startup_folder_requests.discard(request))
        page.on("requestfailed", request_failed)
        page.on("console", lambda msg:record("console error",msg.location.get("url",""))
                if msg.type=="error" else None)
        page.add_init_script("window.rejections=[]; addEventListener('unhandledrejection',e=>rejections.push(String(e.reason?.stack||e.reason)))")
        try:
            stage=f"{label}: browser navigation"
            response = page.goto(URL+"/")
            assert response and response.status==200, "Landing page did not return HTTP 200"
            with page.expect_navigation(url=URL+EDITOR_PATH) as navigation:
                page.get_by_role("link",name="ComfyUI",exact=True).click()
            assert navigation.value.status==200 and navigation.value.url==URL+EDITOR_PATH, "Protected editor did not open"
            assert len(challenges)<=1, "Unexpected repeated authentication challenges"
            stage=f"{label}: editor readiness"
            page.wait_for_function(READY, timeout=120000)
            stage=f"{label}: startup model scan"
            deadline = time.monotonic() + 15
            while startup_folder_requests and time.monotonic() < deadline:
                page.wait_for_timeout(50)
            assert not startup_folder_requests, "Startup folder-path lookup did not finish"
            stage=f"{label}: workflow import"
            loaded = page.evaluate("async ([doc,name])=>await app.loadGraphData(doc,true,true,name)", [doc,label])
            if loaded is False:
                detail = next((item for item in frontend_exceptions if item["stage"] == stage), None)
                reason = (detail.get("signature", detail["name"]) if detail
                          else "see captured frontend diagnostics")
                raise AssertionError(f"ComfyUI refused to load the workflow ({reason})")
            stage=f"{label}: active workflow tab"
            page.wait_for_function("""name => app.canvas.graph===app.rootGraph &&
                app.extensionManager?.workflow?.activeWorkflow?.path?.includes(name)""",arg=label)
            expect(page.get_by_text("Missing Node Types",exact=True)).not_to_be_visible()
            stage=f"{label}: graph export"
            graph = page.evaluate("""async()=>{ const result=await app.graphToPrompt();
                return {...result, presentation:app.rootGraph._nodes.map(n=>({id:n.id,title:n.title,pos:Array.from(n.pos),size:Array.from(n.size)}))}; }""")
            # Save the export before checking browser diagnostics so a late error cannot hide it.
            (report / (label+"-export.json")).write_text(json.dumps(graph))
            stage=f"{label}: authenticated WebSocket"
            # Wait for the actual editor connection, before the context closes.
            deadline=time.monotonic()+10
            while 101 not in upgrades and time.monotonic()<deadline:
                page.wait_for_timeout(100)
            assert 101 in upgrades, "ComfyUI WebSocket did not authenticate"
            stage=f"{label}: browser diagnostics"
            for _ in page.evaluate("window.rejections || []"):
                record("unhandled promise rejection")
            verified_sampler_settings = set()
            verified_empty_preview = False
            for index,event in enumerate(errors.copy()):
                path,method = event.get("path"),event.get("method")
                watched_cancel = (
                    event["kind"] == "request failed" and event.get("origin") == "local"
                    and event.get("network_error") == "net::ERR_ABORTED" and not event.get("navigation")
                    and event.get("resource_type") == "fetch"
                    and event["stage"].endswith(("workflow import", "active workflow tab"))
                )
                if (watched_cancel and method == "GET" and path == empty_preview_path
                      and event.get("saved_empty_preview")):
                    status = page.evaluate("""async ([route,id]) => {
                        const response = await fetch(route+'?'+new URLSearchParams({id}),
                            {cache:'no-store', signal:AbortSignal.timeout(5000)});
                        return response.status;
                    }""",[empty_preview_path,empty_preview_id])
                    if status == 204:
                        verified_empty_preview = True
                        event["reconciled"] = "saved empty PreviewBridge lookup returned 204"
                elif watched_cancel and (method,path) in workflow_responses and (
                        (method == "GET" and path in finisher_reads) or (method == "POST" and path == palette_path)):
                    event["reconciled"] = "same-route request completed"
                elif (index in canceled_settings and event.get("origin") == "local"
                      and method == "POST" and event.get("resource_type") == "fetch"
                      and not event.get("navigation") and event.get("network_error") == "net::ERR_ABORTED"
                      and (watched_cancel or event["stage"].endswith((
                          "editor readiness", "browser diagnostics")))):
                    result = page.evaluate("""async value => {
                        const response = await fetch('/reslyf/settings', {method:'POST',
                          headers:{'Content-Type':'application/json'}, body: JSON.stringify(value),
                          signal:AbortSignal.timeout(5000)});
                        return response.status;
                    }""", canceled_settings[index])
                    if result == 200:
                        setting = canceled_settings[index]
                        verified_sampler_settings.add((setting["setting"],setting["value"]))
                        event["reconciled"] = "reviewed sampler setting replay returned 200"
            def reconcile_sampler_duplicates():
                for index,setting in canceled_settings.items():
                    event = errors[index]
                    if (event["stage"].endswith("browser diagnostics")
                            and event["origin"] == "local" and event["method"] == "POST"
                            and event["resource_type"] == "fetch" and not event["navigation"]
                            and event["network_error"] == "net::ERR_ABORTED"
                            and (setting["setting"],setting["value"]) in verified_sampler_settings):
                        event["reconciled"] = "matching browser replay resolved with HTTP 200"

            reconcile_sampler_duplicates()
            if verified_empty_preview:
                for event in errors:
                    if (event.get("saved_empty_preview") and event.get("path") == empty_preview_path
                        and event.get("method") == "GET" and event.get("origin") == "local"
                        and event.get("network_error") == "net::ERR_ABORTED"
                        and event.get("resource_type") == "fetch" and not event.get("navigation")
                        and event.get("stage") == f"{label}: browser diagnostics"):
                        event["reconciled"] = "identical saved-empty lookup completed with 204"
            unresolved = [event for event in errors if "reconciled" not in event]
            if superseded_folder_scan(unresolved):
                stage=f"{label}: folder-path lookup recheck"
                # Evaluate the lone unresolved scan after reconciling sampler settings.
                folder_paths_rechecked = page.evaluate("""async path => {
                    const response = await fetch(path, {cache:'no-store', signal:AbortSignal.timeout(5000)});
                    if (!response.ok) return false;
                    const folders = await response.json();
                    return ['diffusion_models','text_encoders','vae','loras']
                        .every(key => Array.isArray(folders[key]) && folders[key].length > 0);
                }""", FOLDER_PATHS)
                assert folder_paths_rechecked, "Recheck did not return the expected model folders"
                unresolved[0]["reconciled"] = "fresh folder scan returned expected paths"
                stage=f"{label}: browser diagnostics"
            # The rechecks can generate errors after the initial diagnostic snapshot.
            if page.evaluate("window.rejections?.length || 0") and not any(
                    event["kind"] == "unhandled promise rejection" for event in errors):
                record("unhandled promise rejection")
            reconcile_sampler_duplicates()
            if any("reconciled" not in event for event in errors):
                raise BrowserDiagnosticsError(errors.copy())
            return graph
        finally:
            (report/(label+evidence_suffix+"-browser.json")).write_text(json.dumps({"events":errors,"basic_challenges":challenges,"websocket_status":upgrades,
                "folder_paths_rechecked":folder_paths_rechecked, "frontend_exceptions":frontend_exceptions},indent=2))


def compare(original, current, label):
    global stage
    from graph_contract import check_communication, check_prompt
    from workflow_export import raw_differences
    stage=f"{label}: persisted workflow representation"
    differences = raw_differences(original,current["workflow"])
    (report/f"{label}-diff.json").write_text(json.dumps({"raw":differences},indent=2))
    check_communication(original,current["workflow"])
    gates["V02"]=gates["V03"]=gates["V04"]="PASS"
    stage=f"{label}: compiled API prompt"
    check_prompt(current["output"])
    gates["V05"]="PASS"
    stage=f"{label}: live layout"
    assert {str(n["id"]) for n in original["nodes"]} == {str(n["id"]) for n in current["presentation"]}
    gates["V06"]="PASS"


def missing_node_schemas(info, nodes):
    required={node["type"] for node in nodes if node["kind"]=="backend"}
    return sorted(required-info.keys())


def run():
    global stage, comfy
    from playwright.sync_api import sync_playwright
    original = json.loads(source.read_bytes())
    audit = json.loads((SHARE/"graph-audit.json").read_text())
    workflows = [(source,original,"ElusarcaV2")]
    for path,_,_ in workflows:
        assert hashlib.sha256(path.read_bytes()).hexdigest()==audit[path.stem]["sha256"]
    gates["V01"]="PASS"
    prepare_editor_profile(source.parent.parent)
    assets = json.loads((SHARE/"assets.lock.json").read_text())
    prepare_model_fixtures(ROOT/"models", assets + [{"destination":"loras/mila-volkov.safetensors"}])
    comfy,jupyter=secrets.token_urlsafe(32),secrets.token_urlsafe(32)+"+&/="
    proc = subprocess.Popen([sys.executable,str(Path(__file__).with_name("start_services.py")),"--cpu-fixtures"],
                            env={**os.environ,"COMFYUI_PUBLIC":"0","COMFYUI_PASSWORD":comfy,"JUPYTER_PASSWORD":jupyter})
    try:
        stage="authenticated services"
        auth = {"Authorization":"Basic "+base64.b64encode((COMFY_USERNAME+":"+comfy).encode()).decode()}
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Service supervisor exited")
            try:
                data=json.loads(read(URL+"/object_info",auth))
                status=json.loads(read("http://127.0.0.1:8888/api/status?"+urlencode({"token":jupyter}),
                                       {"Host":"fixture-8888.proxy.runpod.net","X-Forwarded-Proto":"https"}))
                break
            except OSError:
                time.sleep(2)
        else:
            raise RuntimeError("Authenticated service startup timed out")
        assert "kernels" in status
        assert b"ComfyUI</a>" in read(URL+"/?token=fixture-unused")
        deny(URL+EDITOR_PATH)
        deny(URL+"/object_info")
        deny(URL+"/ws")
        deny("http://127.0.0.1:8888/api/status")
        assert b"jupyter-config-data" in read("http://127.0.0.1:8888/lab",{"Authorization":"token "+jupyter})
        for path,_,_ in workflows:
            assert read(URL+"/api/userdata/workflows%2F"+path.name,auth)==path.read_bytes()
        stage="required node schemas"
        absent=missing_node_schemas(data,json.loads((SHARE/"nodes.json").read_text()))
        if absent:
            evidence["missing_node_classes"]=absent
            print("Missing node schemas: "+json.dumps(absent),flush=True)
            raise AssertionError("Required node schemas are missing")
        stage="model discovery and scheduler schemas"
        assert discovered(data, assets), "Fixed model dropdowns did not contain the locked filenames"
        from graph_contract import check_schema
        check_schema(data, assets)
        starter_assets = [{"destination": destination} for destination in CI_STARTER_MODEL_FIXTURES]
        assert discovered(data, starter_assets), "Starter workflow model fixtures were not discovered"
        stage="disposable editor profile"
        verify_editor_profile(json.loads(read(URL+"/api/settings", auth)))
        stage="editor import, export and reopen"
        frontend = distribution("comfyui-frontend-package")
        assert frontend.version==FRONTEND_VERSION
        bundle = Path(frontend.locate_file("comfyui_frontend_package/static/assets"))
        evidence["frontend"] = {"version":frontend.version,"bundles":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in bundle.glob("index-*.js")}}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(args=["--no-sandbox","--disable-dev-shm-usage"])
            compiled = {}
            for _,workflow,label in workflows:
                first=inspect_with_replay(browser,workflow,label)
                compare(workflow,first,label+"-initial")
                second=inspect_with_replay(browser,first["workflow"],label+"Reopened")
                compare(workflow,second,label+"-reopened")
                assert second["output"]==first["output"], "Reopened graph compiles differently"
                compiled[label]=first["output"]
            stage="default workflow queue validation"
            req = Request(URL+"/elusarca-ci/validate", data=json.dumps({"prompt": compiled["ElusarcaV2"]}).encode(),
                          headers={**auth,"Content-Type":"application/json"})
            with urlopen(req,timeout=25) as response:
                result = json.load(response)
            if not result["valid"] or "1024" not in result["outputs"]:
                evidence["invalid_node_ids"] = sorted(result["errors"])
                raise AssertionError("SaveImage did not validate")
            assert len(result["route_smoke"]["prompt_routes"]) == 8
            (report/"api-smoke.json").write_text(json.dumps({"validated_outputs": result["outputs"], "route_smoke":result["route_smoke"]}))
            gates["V07"]="PASS"
            browser.close()
        for path,_,_ in workflows:
            assert hashlib.sha256(path.read_bytes()).hexdigest()==audit[path.stem]["sha256"]
        gates["V08"]="PASS"
    finally:
        proc.terminate()
        proc.wait(timeout=15)

evidence = {}

def main():
    code=1
    error=None
    try:
        run()
        code=0
    except Exception as exc:
        # Export only source locations, never exception arguments which can contain workflow data.
        import traceback
        error=type(exc).__name__
        if isinstance(exc, BrowserDiagnosticsError):
            fields = ("kind", "path", "status", "network_error", "method", "stage", "origin", "external_host")
            evidence["unresolved_browser_events"] = [
                {key: event[key] for key in fields if key in event}
                for event in exc.events if "reconciled" not in event
            ]
        evidence["frames"] = [{"file":Path(f.filename).name,"line":f.lineno,"function":f.name}
                              for f in traceback.extract_tb(exc.__traceback__)]
        where=evidence["frames"][-1]
        print(f"Preflight failed at {stage}: {error} ({where['file']}:{where['line']} in {where['function']})",flush=True)
    (report/"status").write_text(f"{code}\n")
    (report/"result.json").write_text(json.dumps(dict(status="PASS" if code==0 else "FAIL",run=sys.argv[2],
        inputs=identity(),failing_stage=None if code==0 else stage,exception=error,gates=gates,**evidence),indent=2))


if __name__ == "__main__":
    main()
