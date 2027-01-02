# Local AI setup: owner’s guide

This setup was built to test whether local open-weight models can produce a 10-second vertical Hindi drama clip well enough to justify buying a GPU. The test uses two fictional adults in a warm room at night, across three shots: a wide shot, her close-up, and his close-up. Google Veo 3.1 is the comparison point. The longer-term goal is to keep Claude’s $20 plan as the only paid AI service, with Claude orchestrating local models.

The rebuild uses the scripts in `scripts/gcp/local_video/`. It has been run once on one VM; a second rebuild from an empty VM has not been tried.

## Architecture

```text
 Phone or computer
        |
        | Tailscale private network + HTTPS
        v
 Google Cloud VM: g2-standard-8, Mumbai
 32 GB RAM | NVIDIA L4 24 GB VRAM | 400 GB disk
        |
        +-- Tailscale Serve
        |     +-- HTTPS 443  --> Open WebUI --> Ollama --> chat/code models
        |     +-- HTTPS 8443 --> ComfyUI --> image/video models
        |
        +-- Claude Code / Codex CLI / OpenCode
        |     +-- Owner must log in
        |     +-- comfy-mcp installed; Claude registration not yet tested
        |              |
        |              +--> ComfyUI
        |
        +-- systemd services
              +-- tf-webui
              +-- tf-comfyui
              +-- tf-idle --> powers off VM after 60 idle minutes
```

The application servers listen on the VM’s loopback interface. Tailscale is installed but has not yet been logged in. ComfyUI has no password of its own, so access to its Tailscale endpoint needs to be treated carefully.

## Concepts to explain in an interview

- **GPU VRAM, system RAM, and disk:** VRAM is the GPU’s working memory; RAM is the computer’s main working memory; disk stores files when they are not being actively used. This VM has 24 GB of GPU VRAM, 32 GB of RAM, and a 400 GB disk. Only one large model fits on the GPU at a time. A model can partly use system RAM when it does not fit in VRAM, as with the installed Qwen4 model; it was still the faster of the two (see the measurement below).

- **Model weights and quantization:** Weights are the stored numbers that define a trained model. Quantization stores them at lower precision to reduce their size. In this setup, `fp8` and `Q4_K_M` identify different reduced-precision formats. For example, the Qwen3.8-27B Q4_K_M build is about 17 GB and fits on the GPU; the Qwen4-35B-A3B Q4_K_M build is about 37 GB and partly uses system RAM.

- **Diffusion versus an LLM:** The chat and coding models serve language tasks through Ollama. The image and video models run through ComfyUI workflows to generate visual media. Their workflows and outputs differ: a chat response is text, while the media workflow produces images or video.

- **Text encoder and VAE:** the text encoder turns your prompt into numbers the image or video model can follow (T5 for Chroma, Qwen2.5-VL for Qwen-Image, Gemma 3 for LTX, umT5 for Wan). The VAE converts between real pixels and the small "latent" space the diffusion model works in, which is why each family needs its own VAE file.

- **LoRA, distillation, and step count:** a LoRA is a small add-on file that changes a big model's behaviour. A distillation LoRA teaches it to finish in far fewer denoising steps. The LTX shots used a distilled LoRA with 8 steps plus 3 refinement steps; Wan S2V ran 20 steps without one, one reason it was so much slower.

- **Latent upscaling:** LTX first generates at half resolution, enlarges the latent, then refines it with a few extra steps. This is cheaper than generating at full size from the start.

- **Audio-driven video:** LTX-2.3 takes an image and audio to make talking video; Wan 2.2 S2V is a speech-to-video model. In the shots compared, LTX was roughly 10–15 times faster and had better lip sync.

- **Abliteration:** The installed Qwen chat models are community “abliterated” builds described as having refusal behaviour removed. That claim has not been verified in this experiment.

- **Licences:** A model’s licence governs its permitted use. The recorded licences include Apache 2.0 for Chroma1-HD, Qwen-Image-2512, Veena, and the two Wan models; MIT for Chatterbox multilingual; and the LTX-2.x Community License for LTX-2.3. The recorded LTX licence permits free commercial use under $10 million in annual revenue. Check the applicable licence before using a model commercially; licences for other listed components are **not measured**.

- **OpenAI- and Anthropic-compatible APIs:** Ollama exposes APIs compatible with both styles, allowing a client that supports those interfaces to communicate with local models. The client-specific configuration has not been recorded.

- **MCP:** The installed `comfy-mcp` is an early-preview ComfyUI MCP server intended to let Claude drive ComfyUI. It is installed in `~/comfymcp`, but registration with Claude Code has not been done or tested.

- **Agent harness:** Here, the harness is the collection of tools around the models: Ollama serves chat models, Open WebUI provides browser chat, ComfyUI provides visual workflows and an API, and coding agents can orchestrate work. OpenCode, Codex CLI, and Claude Code are installed, but the owner must log in.

- **Tailscale and Serve:** Tailscale provides the intended connection to the VM. The supplied script runs `tailscale up` and configures `tailscale serve` to route HTTPS port 443 to Open WebUI and port 8443 to ComfyUI. MagicDNS and HTTPS certificates must be enabled in the Tailscale admin console.

- **systemd:** The VM uses services named `tf-comfyui`, `tf-webui`, and `tf-idle` to manage the applications and idle shutdown. The idle service powers off the VM after 60 idle minutes with no GPU load and no download.

- **Spot versus on-demand:** The recorded VM prices are about Rs 46/hour for Spot and Rs 83.15/hour for on-demand, before tax. The experiment’s local cost calculation uses the on-demand rate. Spot interruption behaviour for this setup is **not measured**.

Measured on the L4 (one 400-token coding prompt each): Qwen4-35B-A3B about 43 tokens/s (40% on CPU, 60% on GPU; first load 235 s); Qwen3.8-27B about 15 tokens/s (all on GPU; first load 86 s).

## What is installed

| Component | Recorded version or location | Status |
|---|---|---|
| Ollama | 0.40.26, `127.0.0.1:11434` | Context 32768; unloads after 5 minutes idle |
| Open WebUI | 0.14.3, `127.0.0.1:3000` | First account created becomes admin |
| ComfyUI | 0.50.0, `127.0.0.1:8188` | No password of its own |
| OpenCode | 2.7.0 | Installed, not logged in |
| Codex CLI | 0.180.0 | Installed, not logged in |
| Claude Code | 2.1.358 | Installed, not logged in |
| comfy-mcp | `~/comfymcp` | Installed; Claude registration not done or tested |
| Tailscale | 1.106.6 | Installed, not logged in |

The recorded models are:

| Use | Models |
|---|---|
| Chat and code | Qwen3.8-27B abliterated Q4_K_M, about 17 GB; Qwen4-35B-A3B abliterated Q4_K_M, about 37 GB |
| Images | Chroma1-HD fp8, 9.2 GB; Qwen-Image-2512 fp8, 20 GB; Qwen-Image-Edit 2511 for reference-picture editing |
| Video | LTX-2.3 22B; Wan 2.2 S2V 14B; Wan 2.2 I2V 14B, downloaded but not yet tested |
| Speech | Veena and Chatterbox multilingual locally; Gemini 3.1 Flash TTS in the paid cloud |

## Rebuild the setup

1. **VM.** Terraform in `deploy/gcp/terraform` creates `tubeforge-gpu` (see `deploy/gcp/GPU.md`). ComfyUI and its Python environment (`~/wan/venv`) were already on this VM from earlier work.
2. **Disk.** Grows while the VM runs; it cannot shrink.

```bash
~/.local/bin/gcloud compute disks resize tubeforge-gpu --size=400GB --zone=asia-south1-b --project=tubeforge-prod-2026
```

Then on the VM:

```bash
sudo growpart /dev/nvme0n1 1 && sudo resize2fs /dev/nvme0n1p1
```

3. **Copy the scripts to `~/aivid` on the VM**, then install the harness, and download models (both safe to run again):

```bash
cd ~/aivid && ./vm_harness_install.sh
```

```bash
cd ~/aivid && ./vm_harness_models.sh && ./vm_download.sh ltx && ./vm_download.sh s2v
```

4. **Chat models:**

```bash
ollama pull hf.co/mradermacher/Huihui-Qwen3.8-27B-abliterated-GGUF:Q4_K_M
```

```bash
ollama pull hf.co/mradermacher/Qwen4-35B-A3B-abliterated-GGUF:Q4_K_M
```

The image-editing model is one extra file, `qwen_image_edit_2511_fp8mixed.safetensors` from `Comfy-Org/Qwen-Image-Edit_ComfyUI`, placed in `~/ComfyUI/models/diffusion_models`.

5. **Phone access.** Turn on MagicDNS and HTTPS certificates in the Tailscale admin console, then run `~/tailscale-enable.sh` on the VM and open the login link.
6. **Agents.** Run `claude`, `codex` or `opencode` on the VM and log in yourself.

## Daily use

Start the VM (from your server; the Google Cloud phone app can also do it):

```bash
~/.local/bin/gcloud compute instances start tubeforge-gpu --zone=asia-south1-b --project=tubeforge-prod-2026
```

Without Tailscale, tunnel the two web pages through your server, then forward ports 3000 and 8188 from your laptop:

```bash
~/.local/bin/gcloud compute ssh tubeforge-gpu --zone=asia-south1-b --project=tubeforge-prod-2026 --tunnel-through-iap -- -L 3000:127.0.0.1:3000 -L 8188:127.0.0.1:8188
```

Stop it when finished:

```bash
~/.local/bin/gcloud compute instances stop tubeforge-gpu --zone=asia-south1-b --project=tubeforge-prod-2026
```

The disk is billed while the VM is off. Use one large model at a time. For talking shots, start from a still with a front three-quarter face and parted lips, render a short test first, and check contact sheets.

## Performance and cost

The recorded prices are before tax:

| Item | Recorded cost |
|---|---:|
| On-demand VM | About Rs 83.15/hour, including Rs 54.55/hour for the GPU |
| Spot VM | About Rs 46/hour |
| `pd-balanced` disk | Rs 11.229 per GiB-month; 400 GB about Rs 4,492/month, even with the VM off |
| Veo comparison cut | Three 4-second clips, 12 seconds billed at $0.40/second: $4.80; no retries billed |
| Gemini TTS | 12 takes, about 1,300 output audio tokens: about $0.03 at $20 per million |
| Claude plan | $20 plan; the intended only paid AI after the experiment |

Local compute cost is **VM hours × Rs 83.15** at the recorded on-demand rate, plus disk and any other applicable charges. Total experiment cost is **not measured**.

| Render | Measured on the L4 |
|---|---|
| LTX-2.3, 1088×1920, 24 fps, about 4-second shot, 8+3 distilled steps | 160–360 seconds, typically about 190 seconds; peak VRAM 22.4 GB |
| Wan 2.2 S2V, 720×1280, 16 fps, 20 steps, 2.75-second shot | 1,970 seconds |
| Wan 2.2 S2V, same settings, 3.5-second shot | 2,787 seconds |
| Wan 2.2 S2V, same settings, 3.75-second shot | 3,089 seconds |

In the compared shots, LTX was about 10–15 times faster than S2V and gave better lip sync. Veo had the best acting, particularly in his close-up. These are results from the tested shots, not a general benchmark.

## Troubleshooting

- **A service is unavailable:** Check its status and logs:

  ```bash
  systemctl status tf-comfyui tf-webui tf-idle
  journalctl -u tf-comfyui -u tf-webui -u tf-idle
  ```

- **Phone cannot connect:** Confirm Tailscale login is complete, MagicDNS and HTTPS certificates are enabled, and the helper has been run. The recorded setup had not yet been logged in or tested remotely.

- **ComfyUI access needs protection:** ComfyUI has no password of its own. Review who can reach its Tailscale endpoint before enabling access.

- **A model does not fit or runs slowly:** Only one large model fits in the 24 GB GPU at a time. Qwen4-35B-A3B is about 37 GB and partly uses system RAM; it was still the faster of the two (see the measurement below).

- **Disk space is tight:** The recorded disk was expanded from 200 to 400 GB while the VM was running. Disk shrinking is unavailable; identify the correct disk and filesystem before resizing.

- **A talking shot drifts or looks wrong:** Try a stronger starting still and a short test. In the recorded LTX tests, a front three-quarter still with parted lips worked after five failures with his first still. Even then, he sometimes smiled during a sad line and the edge of her face entered the frame.

- **Wan S2V output has visual artifacts:** The tested shots showed exaggerated pouting, smearing on glasses and earrings, and fake subtitle gibberish in his shot. Inspect contact sheets before committing to longer renders.

- **Claude cannot drive ComfyUI:** `comfy-mcp` is installed, but Claude Code registration and the connection have not yet been completed or tested.

- **The VM stops unexpectedly:** Check `tf-idle` status and logs. Its recorded purpose is to power off the VM after 60 idle minutes with no GPU load and no download. Other causes are **not measured**.
## Memory: add swap before video models (2 Jan)
On the 32 GB VM, ComfyUI was killed for lack of memory when LTX-2.3 loaded after an image model. A 24 GB swap file (`/swapfile`, in `/etc/fstab`) fixed it. That leaves about 20 GB of free disk.
