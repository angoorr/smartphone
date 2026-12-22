"""Check that published GHCR blobs serve exact bytes without downloading layers."""
import base64
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from runtime_layers import manifest_layers


def registry_token(repository, actor, credential):
    query = urlencode({"service": "ghcr.io", "scope": f"repository:{repository}:pull"})
    request = Request(f"https://ghcr.io/token?{query}")
    if credential:
        if not actor:
            raise ValueError("GHCR actor is required for authenticated access")
        basic = base64.b64encode(f"{actor}:{credential}".encode()).decode()
        request.add_unredirected_header("Authorization", f"Basic {basic}")
    with urlopen(request, timeout=15) as response:
        return json.load(response)["token"]


def sample_blob(repository, token, digest, size, position):
    request = Request(f"https://ghcr.io/v2/{repository}/blobs/{digest}",
                      headers={"Range": f"bytes={position}-{position}", "Accept-Encoding": "identity"})
    # Signed CDN redirects may use another origin. Keep the bearer header on GHCR.
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    expected = f"bytes {position}-{position}/{size}"
    with urlopen(request, timeout=15) as response:
        if (response.status != 206 or response.headers.get("Content-Range") != expected
                or response.headers.get("Content-Encoding", "identity") != "identity"
                or len(response.read(2)) != 1):
            raise ValueError("expected an identity-encoded one-byte HTTP 206 matching the descriptor size")


def audit(repository, path, actor="", credential=""):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*", repository):
        raise ValueError("Expected a lowercase GHCR owner/image path")
    layers = list(dict.fromkeys(manifest_layers(path)))
    token = registry_token(repository, actor, credential)

    def probe(job):
        digest, size, position = job
        start = time.monotonic()
        for attempt in range(3):
            try:
                sample_blob(repository, token, digest, size, position)
                return {"digest": digest, "size": size, "position": position, "status": 206,
                        "elapsed_seconds": round(time.monotonic() - start, 3)}
            except (OSError, HTTPException, ValueError) as exc:
                if attempt == 2 or (isinstance(exc, HTTPError) and exc.code in (401, 403)):
                    reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
                    raise ValueError(f"{digest} at byte {position}/{size} failed ({reason})") from None
                time.sleep(2 ** attempt)

    samples = [(digest, size, offset) for digest, size in layers
               for offset in sorted({min(1, size-1), size//2, size-1})]
    with ThreadPoolExecutor(max_workers=6) as workers:
        return {"registry": "ghcr.io", "repository": repository, "samples": list(workers.map(probe, samples))}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: check_registry_blobs.py OWNER/IMAGE AMD64-MANIFEST.json")
    try:
        print(json.dumps(audit(sys.argv[1], Path(sys.argv[2]), os.getenv("GITHUB_ACTOR", ""),
                               os.getenv("REGISTRY_TOKEN", "")), indent=2))
    except (OSError, HTTPException, KeyError, ValueError) as exc:
        # HTTP exceptions can otherwise print transient signed CDN URLs.
        reason = str(exc) if type(exc) is ValueError and str(exc).startswith(("sha256:", "Expected")) else type(exc).__name__
        raise SystemExit(f"Registry blob check failed: {reason}") from None
