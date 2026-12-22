# RunPod settings

| Field | Value |
|---|---|
| Template name | Elusarca Smartphone Production V2 |
| Template type | NVIDIA GPU Pod, linux/amd64 |
| Container image | Exact digest from `runpod-image-reference.txt` after CI publication |
| First GPU to validate | 1 × RTX PRO 6000 Blackwell, 96 GB VRAM. This gives the Qwen vision model and 2K preview room. RTX 5090 with 32 GB is a lower-memory candidate, especially in Manual mode. |
| Host | CUDA 13.0-compatible NVIDIA driver, preferably 64 GB or more system RAM |
| Container disk | 100 GB. Public files account for 45.184 GB before Mila, the unpacked image, staging, outputs and logs. |
| Volume disk | 0 GB by default |
| Network volume | None |
| Expose HTTP ports | `8188,8888` |
| TCP ports | Leave blank |
| Start command | Leave blank |
| Required secrets | `COMFYUI_PASSWORD` with username `admin`, and `JUPYTER_PASSWORD` |
| Private model | `HF_TOKEN` when using the exact Mila mirror, or `CHARACTER_LORA_URL` for your own authorized source |
| Default installer | 14 workers, or 15 with Mila. 52 public ranges, or up to 54 with Mila. 96 connections maximum. |

Use registry read credentials when the GHCR image is private. Use RunPod secret bindings for passwords and the Hugging Face token. Copy outputs to durable storage before stopping the Pod. The model staging directory supports resumability while the same container filesystem exists.

The pinned upstream CUDA 12.8 llama-server includes Ada and Blackwell support. ComfyUI uses its separate PyTorch CUDA 13.0 runtime. The 5090 and RTX PRO 6000 are the intended Blackwell options. Minimum VRAM for the 2K + vision combination has yet to be measured.

[RunPod custom templates](https://docs.runpod.io/pods/templates/create-custom-template) · [RunPod credentials and secrets](https://docs.runpod.io/get-started/credentials) · [RunPod storage](https://docs.runpod.io/pods/storage/types) · [NVIDIA RTX PRO 6000](https://www.nvidia.com/en-us/products/workstations/professional-desktop-gpus/rtx-pro-6000/) · [NVIDIA RTX 5090](https://www.nvidia.com/en-us/geforce/graphics-cards/50-series/rtx-5090/)
