# Elusarca Smartphone Production V2 for RunPod

This is the Docker and GitHub Actions source package. The supplied workflow is stored byte-for-byte at `workflows/Original.json`. It opens in Manual mode with the 2K master and Color Correct enabled. The saved 3:4 preset produces a 1536 × 2048 PNG when rendering succeeds. The package preserves both ClownShark passes, the two independent Power LoRA loaders, the SesquiLSR branch, and the native lazy switches. See the bundled [workflow guide](WORKFLOW_GUIDE.md) for controls and sampler settings. That guide also documents its standalone installer for existing ComfyUI setups. Use this package's Docker workflow for RunPod.

## Build and launch

1. Extract the ZIP at the root of a GitHub repository, including the dotfiles and `.github`. A push to `main` runs validation on Ubuntu 24.04. It builds the final Linux image and exports the smoke-test result.
2. In GitHub Actions, run **Elusarca Smartphone Production V2 image validation** with **publish_candidate** checked. The image goes to `ghcr.io/<owner>/elusarca-smartphone-production-v2`. A source validation run produces browser evidence. A successful publish run also produces the image-reference artifact.
3. Copy `runpod-image-reference.txt` from **elusarca-smartphone-published-image** into the RunPod Container Image field. Follow [RunPod settings](RUNPOD_SETTINGS.md) for ports, authentication and storage.
4. Open ComfyUI through Connect on port 8188. Select `Original.json` from Workflows if the editor opens the starter canvas, and refresh the editor after the required downloads finish. JupyterLab is available on port 8888.
5. Supply Mila before your first render, or switch off its row in both Power LoRA loaders. Enter the exact trained trigger in **ALL active LoRA trigger words** only if the character is active. The eight additional models are installed as choices and start out inactive.

## Mila and optional Qwen prompting

The preserved workflow has `mila-volkov.safetensors` enabled in both passes. The mirror returns HTTP 401 anonymously. An authorized `HF_TOKEN` enables the bundled mirror by default. To use another copy, set `CHARACTER_LORA_URL` and use `CHARACTER_LORA_FILENAME=mila-volkov.safetensors` only if it is the exact Mila file. To skip the default mirror while using a token for another purpose, set `DOWNLOAD_BUNDLED_MILA=0`. Alternatively upload the real file to `/opt/ComfyUI/models/loras/mila-volkov.safetensors` in JupyterLab and refresh ComfyUI. A different character is installed under `models/loras/character/`. Choose it in both loaders and use its own trigger.

The template installs the upstream Linux x64 llama.cpp b13598 release from the exact workflow-pinned commit. It verifies the server and CUDA 12.8 support archives before installation. The startup wrapper applies the CUDA 12.8 library path only to llama-server. Prompt Manager defaults to llama.cpp. The selected Qwen 3.8 GGUF and its single matching projector share `models/gguf/Elusarca_Qwen/`. For photo-based modes, replace the packaged inspiration placeholder with your own photo. The default Manual path avoids Qwen inference.

## Model and image delivery

Fourteen public models total **45.184 GB**, including **6.239 GB** of the eight requested add-ons. Startup schedules all enabled files, with 52 planned fixed ranges and up to two extra ranges for Mila under a 96-connection ceiling. Small LoRAs use one resumable range. The default worker count admits all files, so a ready transfer claims the next free slot. Each transfer gets integrity checks before appearing in a loader. Installer failures print the affected asset while both interfaces stay available.

The image uses a pinned CUDA base followed by one OS layer, four runtime payload layers and one release overlay. Publishing uses OCI zstd level 10 and reuses the exact runtime digest across compatible app-only changes. CI records actual layer sizes, passes the candidate through a registry range probe, and pulls the exact linux/amd64 image on the runner before promoting it. PyTorch, the node packs and the verified llama-server release ship in the runtime. The bundled 12.26 MB SesquiLSR Wan 2.1 weight stays in its required custom-node directory. Public download weights and browser fixtures are kept outside the shipped image.

At 50 MB/s sustained aggregate throughput, the public models alone take around 15 minutes before finalization, excluding the image pull. At 100 MB/s the transfer takes about 7½ minutes. Both are arithmetic estimates. Compare RunPod system logs for image pull and extraction, and container logs for weight transfer and verification.

[RunPod custom template documentation](https://docs.runpod.io/pods/templates/create-custom-template) · [Docker image exporter compression](https://docs.docker.com/build/exporters/#zstd-compression-levels)
