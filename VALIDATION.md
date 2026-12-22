# RunPod package audit

## Linux startup fixture regression

[Run 51068472722 preflight](https://github.com/angoorr/smartphone/actions/runs/51068472722/artifacts/17551139155) recorded three canceled external HEAD fetches during initial import and WebSocket HTTP 101. The artifact redacted their URLs. The exact frontend build matched locally by SHA-256. Its starter graph supplies Hugging Face URLs for Z-Image Turbo, its Qwen encoder and the AE VAE. Its missing-model downloader makes HEAD requests to look up file metadata.

The previous preflight declared the starter-model fixtures but only created the Elusarca model fixtures. The earlier local harness populated the starter files separately, masking the Docker preflight discrepancy. The browser-stage fixture function now creates both sets and checks the starter names through the authenticated ComfyUI node registry before opening Chromium. Unexpected browser failures remain fatal. External request diagnostics now preserve a sanitized hostname without a full URL or query parameters.

Local A/B with the identical frontend bundle observed three external Hugging Face HEAD requests when the starter files were removed. With the corrected fixture function, neither initial import nor reopen sent those requests, the workflow round-trip passed, and ComfyUI validated the default queue output. The earlier Linux trace did not identify the exact moment the requests were canceled. The next validation-only Actions run is needed to verify the complete Linux build.

## Browser reopen fix after the Linux validation run

[GitHub Actions preflight evidence](https://github.com/angoorr/smartphone/actions/runs/51064156922/artifacts/17547844910) recorded one unresolved browser event. Chromium canceled a same-origin non-navigation GET XHR to `/internal/folder_paths` while activating the reopened workflow tab. The websocket was HTTP 101. Five RES4LYF settings events in the same diagnostic list had already been reconciled. The old test counted all six entries before considering the narrowly scoped folder lookup recheck. V07 and V08 were skipped when preflight stopped.

The revised check resolves the existing settings events first, then considers only unresolved events for the folder recheck. A single matching cancellation can be reconciled after the authenticated endpoint returns the expected nonempty model folder arrays. An injected HTTP 503 remained fatal in the same pinned local Chromium test. The captured CI evidence reproduces the classifier problem, and the local browser demonstrated successful reopen and default queue validation after a canceled lookup. A later local replay also caught a known RES4LYF setting request canceled during the diagnostic phase. That phase now uses the same exact payload checks and HTTP 200 requirement as the earlier phases. The repaired Linux run has yet to execute.

## Build fixes

- Fixed the source-validation step order. The previous ZIP failed in a clean Python 3.12 environment with `ModuleNotFoundError: No module named 'aiohttp'` because the validator imports the downloader. The revised Actions job installs its test dependencies first. The revised order passed in a fresh environment.
- Replaced the CUDA development stage and llama.cpp compilation with the upstream Linux x64 b13598 build from the same pinned commit. The outgoing development image had 3,973,716,026 compressed bytes. The new installer locks the two official archive sizes and SHA-256 digests and isolates the server's CUDA 12.8 libraries from ComfyUI's CUDA 13.0 runtime. The Linux smoke test verifies the server binary's reported commit and the presence of the CUDA backend. [Official llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b13598)
- Pinned the default runner to Ubuntu 24.04. Validation executes the production runtime check in a derivative Docker stage and exports its small result. This avoids exporting and unpacking a second full image for the non-publishing path. Publishing still pulls the exact platform digest from GHCR and runs its smoke test. Once a candidate has been pushed, publishing releases only the ephemeral job's BuildKit cache on GitHub-hosted runners to free space before that pull. [GitHub runner resources](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) Â· [Docker local exporter](https://docs.docker.com/build/exporters/local-tar/)

## Checks completed

- Verified that the workflow, placeholder, six node-pack manifest entries, and 14 public model locks match the previous ZIP byte-for-byte. The model download plan remains 52 ranges plus up to two for Mila. All 14 public sources returned the expected lengths in byte-range probes.
- Passed 58 checks in a fresh Python environment after installing CI requirements. These include 45 transfer checks, two queue checks, and 11 checks for registry behavior, layer checks, and the new release installer. GitHub Actions lint and archive integrity checks passed.
- Chromium on the pinned ComfyUI CPU test server imported the original workflow behind the authenticated gateway, exported it, and reopened it in a fresh browser context. ComfyUI accepted the default PNG output for queueing. The test confirmed the prompt branches, actual 3:4 ratio calculations, and projector discovery. It used test model files and did not render an image.
- Started the pinned JupyterLab 4.6.5 and Jupyter Server 2.21.1 locally with the package entry handler and a RunPod-style Host header. The wrong token returned HTTP 403. The correct token returned HTTP 200 for status and the Lab page.
- Compared the b13598 tag to the exact supplied source revision and verified the full Linux llama-server archive against its official SHA-256. Inspected that archive's actual server, CUDA backend and shared-library link layout. The CUDA support archive passed metadata and byte-range checks. CI verifies the complete support archive before installing it.
- Confirmed that the Dockerfile still requests a reusable zstd level 10 image with one system layer, four runtime payloads and one project overlay above CUDA. The publish gate measures the actual registry manifest and checks layer identity, compression and accessibility.

The complete Linux Docker build, GHCR push and pull, and GPU inference still require a GitHub runner and a provisioned GPU. No paid RunPod was started during the audit.
