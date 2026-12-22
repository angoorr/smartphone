# RunPod package audit

## Build fixes

- Fixed the source-validation step order. The previous ZIP failed in a clean Python 3.12 environment with `ModuleNotFoundError: No module named 'aiohttp'` because the validator imports the downloader. The revised Actions job installs its test dependencies first. The revised order passed in a fresh environment.
- Replaced the CUDA development stage and llama.cpp compilation with the upstream Linux x64 b13598 build from the same pinned commit. The outgoing development image had 3,973,716,026 compressed bytes. The new installer locks the two official archive sizes and SHA-256 digests and isolates the server's CUDA 12.8 libraries from ComfyUI's CUDA 13.0 runtime. The Linux smoke test verifies the server binary's reported commit and the presence of the CUDA backend. [Official llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b13598)
- Pinned the default runner to Ubuntu 24.04. Validation executes the production runtime check in a derivative Docker stage and exports its small result. This avoids exporting and unpacking a second full image for the non-publishing path. Publishing still pulls the exact platform digest from GHCR and runs its smoke test. Once a candidate has been pushed, publishing releases only the ephemeral job's BuildKit cache on GitHub-hosted runners to free space before that pull. [GitHub runner resources](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) · [Docker local exporter](https://docs.docker.com/build/exporters/local-tar/)

## Checks completed

- Verified that the workflow, placeholder, six node-pack manifest entries, and 14 public model locks match the previous ZIP byte-for-byte. The model download plan remains 52 ranges plus up to two for Mila. All 14 public sources returned the expected lengths in byte-range probes.
- Passed 58 checks in a fresh Python environment after installing CI requirements. These include 45 transfer checks, two queue checks, and 11 checks for registry behavior, layer checks, and the new release installer. GitHub Actions lint and archive integrity checks passed.
- Chromium on the pinned ComfyUI CPU test server imported the original workflow behind the authenticated gateway, exported it, and reopened it in a fresh browser context. ComfyUI accepted the default PNG output for queueing. The test confirmed the prompt branches, actual 3:4 ratio calculations, and projector discovery. It used test model files and did not render an image.
- Started the pinned JupyterLab 4.6.5 and Jupyter Server 2.21.1 locally with the package entry handler and a RunPod-style Host header. The wrong token returned HTTP 403. The correct token returned HTTP 200 for status and the Lab page.
- Compared the b13598 tag to the exact supplied source revision and verified the full Linux llama-server archive against its official SHA-256. Inspected that archive's actual server, CUDA backend and shared-library link layout. The CUDA support archive passed metadata and byte-range checks. CI verifies the complete support archive before installing it.
- Confirmed that the Dockerfile still requests a reusable zstd level 10 image with one system layer, four runtime payloads and one project overlay above CUDA. The publish gate measures the actual registry manifest and checks layer identity, compression and accessibility.

The complete Linux Docker build, GHCR push and pull, and GPU inference still require a GitHub runner and a provisioned GPU. No paid RunPod was started during the audit.
