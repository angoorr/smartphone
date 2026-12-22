# Elusarca Smartphone Production — setup, exact models, node dependencies and validation
**Version 2 • 22 December 2026**

Target: natural, candid smartphone photography with optional local Qwen prompting and a 2048-pixel long-edge master (default 1536 × 2048). This is a new workflow derived from the recovered Elusarca JSON and the attached Beyond Reality four-mode director. It does not replace the original/portable workflows.

## Start here

- Bundle: unzip into a folder on your RunPod (or local PC). Import **Elusarca_Smartphone_Production_V2.json** into ComfyUI.
- Use the installer from the active Python environment of an existing, **recent Krea2-capable** ComfyUI installation. A fresh isolated pod is preferred. The installer stages the exact GGUF/vision pair, diffusion weights, LoRA weights, bundled Sesqui model, node packs, placeholder and workflow. It does not create or deploy a paid pod.
- **Install the placeholder even before manual mode:** copy `elusarca_inspiration_placeholder.png` to `ComfyUI/input/`. Native ComfyUI may validate image widgets even if lazy execution will skip that branch. Replace the placeholder with your own image before selecting a vision mode.
- Character LoRA is ON by default in both stages. The source attachment selects `mila-volkov.safetensors`. The previously supplied download link returned **HTTP 401** without authentication; bring your own exact file or authorized Hugging Face access. I did not invent a character trigger.
- Auto prompting starts OFF. 2K and color correction start ON. The LoRA trigger field is blank and editable; write all active LoRA trigger words once, including the exact character token. Remove inactive tokens when turning LoRAs OFF. The generated prompt and the exact final prompt are displayed separately.
- No Grok API, no ControlNet, face/eye/skin detailers, camera filters, extra image generators, comparison nodes, third sampler, Auryg sampler or proprietary private batch-loader dependency. Four prompt *modes* are offered by three nested native lazy gates; the fourth front-panel switch enables 2K. The optional original Aiorbust batch uploader was not imported because the requested single image upload already covers reference + edits modes.

## 1. Exact models and installation paths

| Filename | Destination relative to ComfyUI | Gating / access |
|---|---|---|
| krea2_turbo_nvfp4.safetensors | models/diffusion_models/ | Public Comfy-Org repack; official upstream gated |
| qwen3vl_4b_bf16.safetensors | models/text_encoders/ | Public |
| wan_2.1_vae.safetensors | models/vae/ | Public |
| krea-smartphone-photo-slider.safetensors | models/loras/ | Public |
| mila-volkov.safetensors | models/loras/ | **HTTP 401** without credentials; access not verified |
| Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q5_K_M.gguf | models/gguf/Elusarca_Qwen/ | Public |
| mmproj-BF16.gguf | models/gguf/Elusarca_Qwen/ | Public |
| upscaler_Wan21.safetensors | custom_nodes/SesquiLSR/models/ | Bundled in pinned public SesquiLSR repository |

### Direct model download URLs

1. Krea 2 Turbo NVFP4 (7.67 GB):  
   https://huggingface.co/Comfy-Org/Krea-2/resolve/main/diffusion_models/krea2_turbo_nvfp4.safetensors  
   SHA-256 `61527003b2d537055494d01bc8efe51d6e86e64192ba23e3721a5647231fe394`
2. Qwen3-VL 4B BF16 diffusion text encoder (8.88 GB):  
   https://huggingface.co/Comfy-Org/Qwen3-VL/resolve/main/text_encoders/qwen3vl_4b_bf16.safetensors  
   SHA-256 `36f3ff447ef59201722e8f9ce6020c9819fdcfba6aa2608c4e09b1c0ce114e34`  
   CLIPLoader: type **krea2**, device default. This is not the auto-prompter.
3. Wan 2.1 VAE (254 MB):  
   https://huggingface.co/Comfy-Org/Wan-2.1/resolve/main/split_files/vae/wan_2.1_vae.safetensors  
   SHA-256 `2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b`
4. Elusarca published smartphone slider (28.6 MB):  
   https://huggingface.co/reverentelusarca/elusarcas-krea2-smartphone-photography-lora/resolve/main/krea-smartphone-photo-slider.safetensors  
   SHA-256 `6468a57747ee8953036aedc28eba2034ad6355789151f4f85ef63260ed3fa2ce`  
   [Author's model card](https://huggingface.co/reverentelusarca/elusarcas-krea2-smartphone-photography-lora). The original local filename `krea-amateur-slider-test2.safetensors` could not be verified; do not assume the published weights are identical to that historical test file.
5. Character LoRA — previous user-provided mirror (401 in unauthenticated HEAD check):  
   https://huggingface.co/angoorr/character-loras/resolve/main/mila-volkov.safetensors  
   Exact required name if using the attachment's character: **mila-volkov.safetensors**. If using a different trained Krea2 character LoRA, select your file independently in both Pass 1 and Pass 2 Power LoRA Loaders and write its exact trigger. The 401 response does not distinguish private/gated/missing access; no assertion of public availability. Authenticate through your authorized account or use `--character-file /path/to/mila-volkov.safetensors`.
6. Requested DavidAU Qwen 3.8 27B Q5_K_M MTP (21.2 GB, not a substitute):  
   https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/resolve/main/Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q5_K_M.gguf
7. Requested matching vision projector (931 MB):  
   https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/resolve/main/mmproj-BF16.gguf  
   [Repository/files](https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/tree/main) — both exact files confirmed. Model author reports vision tested; joint runtime test pending. Installer verifies LFS SHA-256/size from resolved HF revision before moving files into place.
8. SesquiLSR Wan 2.1 (12,264,656 bytes verified in GitHub metadata):  
   https://github.com/LoganBooker/SesquiLSR/blob/ea7626acf1aa6f849fbd8d8621493d02c00c49a3/models/upscaler_Wan21.safetensors  
   Direct raw: https://raw.githubusercontent.com/LoganBooker/SesquiLSR/ea7626acf1aa6f849fbd8d8621493d02c00c49a3/models/upscaler_Wan21.safetensors  
   Do not install to normal upscale_models folder. Supplied with node pack.

**Gated upstream:** https://huggingface.co/krea/Krea-2-Turbo — review and accept Krea community license if obtaining upstream weights; linked Comfy-Org repack did not display a gate. Review license for influencer use. Current public linked model pages (other than inaccessible character mirror) did not display gated access. Create a read token if needed at https://huggingface.co/settings/tokens . Never put tokens into JSON or Git; use an environment variable or secret manager.

**Model size:** ~38.96 GB decimal before character weight, node/runtime installation and caches. Provision at least **55–65 GB available disk** (more for compilation and existing models). Qwen weights alone ~22.13 GB decimal (~20.6 GiB); do not hold them resident alongside diffusion. This executor had 20 GB workspace storage, no torch/CUDA GPU, so weights cannot be downloaded here. The bundle contains a deployment installer, not the actual model binaries. Source references and static node schemas were checked; no downloads/inference confirmed.

### Exact historical files not located
- krea-amateur-slider-test2.safetensors — unpublished original local name; public author slider selected.
- krea/krea2-anti-refusal.safetensors and krea/krea-4mm4.safetensors — original inactive, not used in new workflow.
- mila-volkov.safetensors — exact requested filename from attached graph; known mirror authorization unverified. Supply your own.
No other hidden detection, image detail or upscaler weights required.

## 2. Required node packs and runtime

| Pack | Exact node(s) used | Source pinned for installation |
|---|---|---|
| ComfyUI core | UNETLoader, CLIPLoader, VAELoader, CLIPTextEncode, EmptyLatentImage, VAEDecode, PreviewImage/SaveImage, PreviewAny, PrimitiveBoolean, PrimitiveInt, PrimitiveStringMultiline, StringConcatenate, StringTrim, ComfySwitchNode, LoadImage, MarkdownNote | https://github.com/Comfy-Org/ComfyUI/tree/b1ad8eef27e0f997dafdf89c967608c42bb826ab |
| RES4LYF | ClownsharKSampler_Beta (twice), SeedGenerator | https://github.com/ClownsharkBatwing/RES4LYF/tree/419de2d7c78f415dde9aa352a7231820ebfc17a4 |
| rgthree-comfy | Power Lora Loader (rgthree) twice | https://github.com/rgthree/rgthree-comfy/tree/274be266c91a00b99123230ba6b7cba210e48fd5 |
| EllangoK post-processing | ColorCorrect | https://github.com/EllangoK/ComfyUI-post-processing-nodes/tree/c49a05254795403648f2c1774b6f5ea39f96e7d5 |
| SesquiLSR | SesquiLatentUpscale | https://github.com/LoganBooker/SesquiLSR/tree/ea7626acf1aa6f849fbd8d8621493d02c00c49a3 |
| Prompt Manager | PromptGenerator, PromptGenOptions | https://github.com/FranckyB/ComfyUI-Prompt-Manager/tree/68ab6683730faec2b1a8c66819e7a9fdb64baed1 |
| QuickRatio | QuickRatio | https://github.com/Dragon7108/ComfyUI-QuickRatio/tree/18f22591a823be579045352dd01d6acbb503568b |
| llama.cpp | llama-server CUDA; local multimodal server used by Prompt Manager | https://github.com/ggml-org/llama.cpp/tree/a1798caa4710c4e0a59bdad63f2e8aae69e1b65f |

Core must be recent enough for native Krea 2 NVFP4, native lazy switches and native subgraphs. Pinned core revision is a source-reference candidate, not a tested environment lock. Do not blindly downgrade or replace a working user's ComfyUI. If building a new environment, install core per official guide with a GPU-compatible torch build first. RTX 4090 (Ada) has no native Blackwell NVFP4 acceleration, so use a supported ComfyUI dequantization path and monitor VRAM; RTX 5090 supports native NVFP4. NVIDIA 5090 needs a compatible modern CUDA/Torch build (e.g. CUDA 12.8+ toolchain support); do not force a 4090-only stack on Blackwell.

- [ComfyUI installation](https://github.com/Comfy-Org/ComfyUI#installing), [core requirements](https://github.com/Comfy-Org/ComfyUI/blob/b1ad8eef27e0f997dafdf89c967608c42bb826ab/requirements.txt)
- [Official Krea 2 ComfyUI docs](https://github.com/Comfy-Org/docs/blob/main/tutorials/image/krea/krea-2.mdx)
- [RES4LYF requirements](https://github.com/ClownsharkBatwing/RES4LYF/blob/419de2d7c78f415dde9aa352a7231820ebfc17a4/requirements.txt)
- [Prompt Manager requirements](https://github.com/FranckyB/ComfyUI-Prompt-Manager/blob/68ab6683730faec2b1a8c66819e7a9fdb64baed1/requirements.txt)
- [Prompt Manager README / installation](https://github.com/FranckyB/ComfyUI-Prompt-Manager)
- [llama.cpp build docs](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md), [multimodal docs](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md), [releases](https://github.com/ggml-org/llama.cpp/releases)
- [PyTorch installation](https://pytorch.org/get-started/locally/)
- [Hugging Face hub Python package](https://pypi.org/project/huggingface-hub/)

Use existing Comfy torch/CUDA; pack requirements include OpenCV, matplotlib, PyWavelets, NumPy, and huggingface_hub as applicable. Installer installs requirements found in pinned repositories and runs pip check. Build llama-server requires CMake, nvcc and compatible C++/CUDA toolchain. On RunPod use the same Python/venv as ComfyUI; existing packs at different revisions are not overwritten by installer.

## 3. Install on a pod

Open a terminal in the extracted bundle directory. Existing ComfyUI is assumed at /workspace/ComfyUI; adapt path. Set HF_TOKEN securely if authorized access needed.

```bash
# Use active ComfyUI Python environment.
python install_elusarca.py --comfy /workspace/ComfyUI --build-llama --character-file /path/to/mila-volkov.safetensors
```

If you already have a recent working CUDA llama-server on PATH, drop --build-llama. If you have authorized access to the original character mirror, omit --character-file. If no character file is available, use --skip-character and turn the character row OFF in both independent Power LoRA Loaders before queueing. The workflow defaults remain character ON as requested.

The script refuses mismatching preexisting models or dirty/mismatched node pack checkouts rather than silently overwrite. It checks HF metadata and verifies file headers and SHA-256 before the atomic placement. If it stops, read the error and correct the exact missing item; no blind alternate download. Pins identify inspected upstream code, not a tested joint environment.

Start ComfyUI normally after the install. In ComfyUI Settings → Prompt Manager:
- Backend: **llama.cpp**.
- Custom Llama Path: folder containing llama-server (installer prints it; typical build path /workspace/ComfyUI/elusarca_llama_cpp/build/bin).
- Verify that right GGUF is selected in the options node inside the prompt director, with relative path `Elusarca_Qwen/Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q5_K_M.gguf`. The source uses recursive folder discovery and exactly-one-mmproj sibling fallback. Keep only one mmproj in that subfolder. Do not leave alternate GGUF or projector with same relative name elsewhere.
- Check Qwen server logs for correct model and projector. Prompt Manager can fall back if the model is missing or vision projector not found, so do not treat fallback as success. Check registry before first automatic run.
- llama.cpp model compatibility and MTP capability require actual smoke tests. Non-thinking and no JSON output; no speculative acceleration forced. Qwen options: 8192 context, temp .5, top_k20, top_p .9, min_p .05, repetition penalty 1.0; max_length widget 768 is documented as CLIP-backend-only, not an enforced llama.cpp token cap. Prompt requests ~70–160 words. Server stops and clears VRAM after selected generation.

```bash
python preflight_elusarca.py --comfy /workspace/ComfyUI --url http://127.0.0.1:8188
```

The registry check verifies node names and important sampler / loader / GGUF selections and model files. Use --skip-character on preflight if applicable. This is not CUDA inference or a guarantee of no runtime error.

## 4. How to use the four prompt modes

| Mode | 01 Auto prompt | 02 Inspiration | 03 Written edits |
|---|---|---|---|
| Manual | OFF | ignored | ignored |
| Rough idea → full prompt | ON | OFF | ignored |
| Inspiration photo → full prompt | ON | ON | OFF |
| Inspiration photo + changes → full prompt | ON | ON | ON |

Enter a full prompt, rough idea or requested changes in the same multiline field. Upload inspiration in Group 03. The image is only for prompt writing, never image-to-image latent conditioning. In photo-only mode the rough idea is ignored. The selected description is shown separately from the final prompt after identity and trigger concatenation. The prompt director reuses the attached three generators and three native lazy switch relationships; internalizes options/checkpoint, replaces the long style suffix instruction, uses actual newlines instead of literal backslash-n and trims empty trailing whitespace. No network API prompting. The prompt model is separate from the diffusion Qwen3-VL text encoder.

## 5. Model branch and 2K strategy

**Version 2:** both rgthree Power LoRA loaders receive their MODEL directly from the checkpoint. Pass 1 has mila-volkov @0.8 and the published smartphone slider @1.5. Pass 2 has a separate mila-volkov @0.8 row, with no smartphone slider by default. Neither loader receives the output of the other. Set different strengths, models or row toggles independently. The old shared Character LoRA Both Passes switch and shared character gate are removed. To disable character entirely, turn both character rows OFF and remove the corresponding trigger/identity. Both samplers use the same final conditioning and shared seed; changing a character row does not automatically change the shared trigger field.

| Setting | Pass 1 | Pass 2 |
|---|---|---|
| Node | ClownsharKSampler_Beta | ClownsharKSampler_Beta |
| sampler/scheduler | linear/euler / beta | exponential/res_4s_munthe-kaas / kl_optimal |
| Total / executed steps | 15 / 12 | 15 / 3 |
| Denoise | 1.0 | 0.27 |
| CFG / eta | 1 / 0.5 | 1 / 0.5 |
| BongMath / mode | true / standard | true / standard |
| Phone slider | 1.5 | OFF |
| Character | 0.8 independent | 0.8 independent |

Both seeds wired to the same original SeedGenerator. Use fixed seed for comparisons. Pass 1 denoised slot → optional SesquiLSR (Wan2.1/1.60/half true) → Pass 2 → denoised slot → regular VAE decode → Color Correct 0/0/+3/+1/−20/1 → both preview + native PNG SaveImage. Same as original except new model/latent/prompt options and corrected save branch.

### Aspect ratio presets (Group 5)

Choose the ratio from the existing public **Quick Ratio** node's `preset` dropdown. The resolution-budget subgraph sets the longer base side to 1152 (2K OFF) or 1280 (2K ON) and links its dimensions to the single Empty Latent Image. Both passes therefore follow the same framing; SesquiLSR remains at 1.6× and is skipped entirely when 2K is OFF.

Research: [native Resolution Selector](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_resolution.py) uses fixed-megapixel buckets and lacks 4:5. [QuickRatio](https://github.com/Dragon7108/ComfyUI-QuickRatio) provides a longer-edge budget, alignment and 12 built-in presets; [pinned actual Python code](https://github.com/Dragon7108/ComfyUI-QuickRatio/blob/18f22591a823be579045352dd01d6acbb503568b/quick_ratio_node.py) was fetched and executed to verify every preset. No custom-authored node or extra model is introduced. Auryg sampler pack remains excluded. The upstream [JS extension](https://github.com/Dragon7108/ComfyUI-QuickRatio/blob/18f22591a823be579045352dd01d6acbb503568b/web/js/quickratio_live.js) adds a preview and a socket wrapper; its badge reads widget values, not linked execution values, so use this table and the actual saved PNG dimensions rather than relying on the badge. Frontend interaction still needs a live test.

| Ratio | 2K OFF (native) | 2K ON first pass | 2K ON output |
|---|---:|---:|---:|
| 1:1 | 1152x1152 | 1280x1280 | 2048x2048 |
| 11:17 | 752x1152 | 800x1280 | 1280x2048 |
| 16:9 | 1152x640 | 1280x720 | 2048x1152 |
| 9:16 | 640x1152 | 720x1280 | 1152x2048 |
| 4:3 | 1152x864 | 1280x960 | 2048x1536 |
| 3:4 | 864x1152 | 960x1280 | 1536x2048 |
| 21:9 | 1152x496 | 1280x560 | 2048x896 |
| 9:21 | 496x1152 | 560x1280 | 896x2048 |
| 3:2 | 1152x768 | 1280x880 | 2048x1408 |
| 2:3 | 768x1152 | 880x1280 | 1408x2048 |
| 5:4 | 1152x928 | 1280x1040 | 2048x1664 |
| 4:5 | 928x1152 | 1040x1280 | 1664x2048 |

**Dimension alignment:** OFF rounds the shorter edge to 16 px. ON rounds the shorter base edge to 80 px; 80 × 1.6 = 128, preserving a 16-pixel output grid for Krea's patch geometry with no post-resize/crop. Thus 3:4, 4:3, 9:16, 16:9 and 1:1 are exact in 2K mode; other presets are intentionally close, not mathematically exact. 4:5 is 1664×2048, 2:3 is 1408×2048. For strict ratios, crop externally (e.g. 4:5 to 1632×2040, 2:3 to 1344×2016) or use a separate export tool. No extra image processing is included. The upstream custom-ratio entry is available, but extreme custom ratios are not validated; choose built-in ratios for production. Square 2K has the highest pixel load, so monitor VRAM. The original 3:4 baseline and master remain exactly 864×1152 and 1536×2048. Social platforms can resize/recompress these masters.

Reference baseline: manual mode, both character rows OFF, 3:4 preset, 2K OFF, color ON, no identity/triggers, original prompt (below), shared fixed seed if comparing. Original saved seed was set to randomize, not confirmed image-specific. Original published vs historical test LoRA equivalence unverified.

Original manual prompt: middle-aged Caucasian man with a bald head and beard, wearing a dark graphic t-shirt and athletic shorts, grilling meat on a stone outdoor kitchen at night, flames rising from the grill, holding tongs, standing in the right third of the frame, medium shot from slightly below eye level, handheld casual angle with slight tilt, foreground includes grill grates, tongs, and spatula resting on counter edge, partially cropped by left frame, warm ambient lighting under range hood, background shows awning and night sky through glass railing

## 6. Verification and smoke-test checklist

Static results in VALIDATION.txt. Full graph: 25 external nodes, 27 external links; four subgraphs with 38 internal nodes, 71 internal links. Checked all link/port types/backrefs, acyclic dependencies and subgraph I/O, 9 group membership, nonoverlap including titles, all 8 prompt-toggle truth combinations and 4 2K/color combinations by symbolic traversal; matched original two sampler widgets, shared seed, base model/encoder/VAE, original color correction and denoised slot wiring. Renderer uses exact saved JSON rectangles, not a screenshot of a running frontend. The preview images are illustrative placeholders, no generated photography claimed.
 
After setup:
1. Ensure registry/preflight passes. Run manual at baseline resolution without vision and without character. Confirm 864x1152 PNG; fixed seed for compares.
2. Enable both independent character rows, enter true trained trigger; compare both passes at fixed seed. Test 0.6/0.8/1.0 if needed. Verify LoRA patch loading on both model branches, smartphone only in first.
3. Select 3:4, enable 2K; expect 1536x2048 and second sampler refinement. Check actual resolution, GPU memory, photographic texture.
4. Text-only: Qwen only once, image ignored. Test vision image-only and vision + written edits, inspect final prompt. Confirm exact GGUF/projector from console. All auto modes use sequential Qwen shutdown + VRAM release; before using 4090, verify adequate memory and use partial offload or CPU if necessary, not a simultaneous second model. Current Prompt Manager may choose auto GPU offload or CPU fallback; no claim that it will fully fit on 24 GB. If CUDA/model or projector fails, capture logs; do not lower quantization or switch models without consent.
5. Reload workflow; confirm controls, image preview, save path, no missing nodes. Core frontend may size dynamic widgets differently than layout mock, so verify visual rectangles after actual import. PNG files save under ComfyUI/output/Elusarca_Smartphone.
6. No actual GPU inference, live ComfyUI import, model-weight download, or paid pod deployment occurred here. Cannot certify runtime-free errors without these checks.

## 7. Technical source evidence

- [Original author workflow](https://drive.google.com/file/d/1Zv9J0_XkpsIhb5_Zdi0_mkRUUgIEGPJf/view?usp=sharing), [Elusarca slider discussion](https://www.reddit.com/r/comfyui/comments/1v2ycn5/elusarcas_krea_2_smartphone_photography_slider/).
- [Original dual sampler recipe](https://www.reddit.com/r/StableDiffusion/comments/1v2ns63/krea2_ksampler_recommendations_for_quality/).
- [RES4LYF sampler actual source](https://github.com/ClownsharkBatwing/RES4LYF/blob/419de2d7c78f415dde9aa352a7231820ebfc17a4/beta/samplers.py)
- [rgthree actual model-only LoRA handling](https://github.com/rgthree/rgthree-comfy/blob/274be266c91a00b99123230ba6b7cba210e48fd5/py/power_lora_loader.py)
- [Native lazy switch implementation](https://github.com/Comfy-Org/ComfyUI/blob/b1ad8eef27e0f997dafdf89c967608c42bb826ab/comfy_extras/nodes_logic.py), [native string concatenation/trim](https://github.com/Comfy-Org/ComfyUI/blob/b1ad8eef27e0f997dafdf89c967608c42bb826ab/comfy_extras/nodes_string.py).
- [SesquiLSR node source and model support](https://github.com/LoganBooker/SesquiLSR/blob/ea7626acf1aa6f849fbd8d8621493d02c00c49a3/nodes.py), [benchmark/readme](https://github.com/LoganBooker/SesquiLSR): authors report Wan21 1.5x LPIPS 0.0999 vs bicubic 0.2153 on 4 test images, not a universal or full Krea2 result.
- [PromptGenOptions exact schema](https://github.com/FranckyB/ComfyUI-Prompt-Manager/blob/68ab6683730faec2b1a8c66819e7a9fdb64baed1/nodes/prompt_generator_options.py), [PromptGenerator runtime](https://github.com/FranckyB/ComfyUI-Prompt-Manager/blob/68ab6683730faec2b1a8c66819e7a9fdb64baed1/nodes/prompt_generator.py), [recursive GGUF discovery + same-folder projector detection](https://github.com/FranckyB/ComfyUI-Prompt-Manager/blob/68ab6683730faec2b1a8c66819e7a9fdb64baed1/py/model_manager.py).
- [Auryg alternative](https://github.com/Auryg/Krea-2-Two-Stage-Sampler) — researched only. Its sigma-locked handoff differs from separately scheduled Clownshark passes; intentionally NOT required or installed.
