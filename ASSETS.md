# Startup model downloads

The public sources below were pinned to exact Hugging Face revisions. Each file returned the expected length in a byte-range probe. The installer verifies SHA-256 of the complete file. The eight add-ons are available in either Power LoRA Loader.

| File as shown in ComfyUI | Bytes | Ranges |
|---|---:|---:|
| [krea2_turbo_nvfp4.safetensors](https://huggingface.co/Comfy-Org/Krea-2/resolve/588feaf955b08b9ac4723eeb751752ab045dba71/diffusion_models/krea2_turbo_nvfp4.safetensors) | 7,673,668,448 | 8 |
| [qwen3vl_4b_bf16.safetensors](https://huggingface.co/Comfy-Org/Qwen3-VL/resolve/6676014092425d9eb192d4f2974b5f04d5d6ca02/text_encoders/qwen3vl_4b_bf16.safetensors) | 8,875,719,384 | 10 |
| [wan_2.1_vae.safetensors](https://huggingface.co/Comfy-Org/Wan-2.1/resolve/d6258323e18f14c60d37899da97ca555f3118259/split_files/vae/wan_2.1_vae.safetensors) | 253,815,318 | 3 |
| [krea-smartphone-photo-slider.safetensors](https://huggingface.co/reverentelusarca/elusarcas-krea2-smartphone-photography-lora/resolve/de7c66a2f0078d2c17bcc02b1802f3e84104f285/krea-smartphone-photo-slider.safetensors) | 28,627,768 | 1 |
| [Elusarca_Qwen/Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q5_K_M.gguf](https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/resolve/656cb7ad4d195117c79944ff077a534cd4714819/Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q5_K_M.gguf) | 21,182,273,056 | 12 |
| [Elusarca_Qwen/mmproj-BF16.gguf](https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF/resolve/656cb7ad4d195117c79944ff077a534cd4714819/mmproj-BF16.gguf) | 931,145,920 | 3 |
| [Krea2_TextFusion_Refusal_Reduction.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/Capitan01R_Krea2_TextFusion_Refusal_Reduction_v2_FullRank.safetensors) | 2,603,651,944 | 4 |
| [Detailer-KREA2.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/Detailer-KREA2%20%281%29.safetensors) | 11,524,152 | 1 |
| [candid_snap_krea2_v2.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/candid_snap_krea2_v2.safetensors) | 234,702,976 | 1 |
| [instagram_aesthetic_krea2.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/instagram_aesthetic_krea2.safetensors) | 228,588,904 | 1 |
| [skindetails_krea2_loraholic.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/skindetails_krea2_loraholic.safetensors) | 7,203,000 | 1 |
| [snofs_krea_v1_6.safetensors](https://huggingface.co/Ashen3/SNOFS/resolve/679f59135c7a0b2496730e9725203fc98782ce27/Krea2/snofs_krea_v1_6.safetensors) | 1,562,410,216 | 3 |
| [snofs_photoSlider14B.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/snofs_photoSlider14B.safetensors) | 28,627,760 | 1 |
| [RealisticSnapshotKrea2V2.safetensors](https://huggingface.co/angoorr/LoRA-Stack-Krea2/resolve/a4d2514bf331f0c73d17ee2459095060ea415a25/RealisticSnapshotKrea2V2.safetensors) | 1,562,410,304 | 3 |

Public total: **45,184,369,150 bytes**. Eight add-ons: **6,239,119,256 bytes**. The default phone slider is already part of the first six public files.

The file named `snofs_photoSlider14B.safetensors` reports `ss_base_model_version=krea2` in its header. Its sampled keys and dimensions match the Krea 2 naming pattern. Individual render quality and compatibility still require a real GPU run.

The optional Mila is separate because the supplied URL requires authorization. The SesquiLSR Wan21 weight is verified and kept inside its pinned node pack.
