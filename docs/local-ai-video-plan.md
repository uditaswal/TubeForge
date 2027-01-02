<!-- Bullets only: the owner writes the script. Drafted with agy from measured facts, 2 Jan 2027. -->
# Local AI Video Experiment — Talking Points & Integration Plan (Measured 2 Jan 2027)

## A) YouTube Video Talking Points: Explaining the Local AI Setup

- **Experiment goal**
  - Produce a 10 s, 9:16 Hindi drama clip (two fictional adults, warm room at night, 3 shots: wide, her close-up, his close-up) using local open-weight models.
  - Compare results against Google Veo 3.1 to decide whether to buy a GPU.
  - Target end state: keep only a $20 Claude plan as paid AI, with Claude orchestrating local models.
- **Cloud VM hardware and storage**
  - Google Cloud `g2-standard-8` in `asia-south1-b` (Mumbai): NVIDIA L4 24 GB GPU (peak VRAM observed: 22.4 GB) and 32 GB RAM.
  - Disk expanded live from 200 GB to 400 GB `pd-balanced` without reboot (`gcloud disks resize`, `growpart`, `resize2fs`); disks cannot shrink.
  - Hard hardware constraint: only one large model fits on the 24 GB GPU at a time.
- **Cloud costs (Cloud Billing Catalog, INR, before tax)**
  - On-demand VM: about Rs 83.15/hour (GPU Rs 54.55 + CPU and RAM).
  - Spot VM: about Rs 46/hour.
  - `pd-balanced` storage: Rs 11.229 per GiB-month, so 400 GB costs about Rs 4,492/month even while the VM is powered off.
  - Local GPU purchase price/ROI comparison: not measured.
- **Software harness on the VM**
  - **Ollama 0.40.26** (`127.0.0.1:11434`): serves chat/coding models (32768 context, unloads after 5 min idle) with OpenAI-compatible and Anthropic-compatible APIs.
  - **Open WebUI 0.14.3** (`127.0.0.1:3000`): browser chat UI (first account created becomes admin).
  - **ComfyUI 0.50.0** (`127.0.0.1:8188`): node-graph GUI and API for image and video generation; has no password of its own.
  - **Coding agents installed**: OpenCode 2.7.0, Codex CLI 0.180.0, Claude Code 2.1.358 (not logged in; owner logs in).
  - **MCP bridge**: `comfy-mcp` (Comfy's early-preview MCP server) installed in `~/comfymcp` so Claude can drive ComfyUI; registration with Claude Code is not yet done or tested.
  - **Remote access**: Tailscale 1.106.6 installed (not logged in); `~/tailscale-enable.sh` runs `tailscale up` then `tailscale serve` (port 443 -> Open WebUI, port 8443 -> ComfyUI); requires MagicDNS and HTTPS certificates enabled in the Tailscale admin console.
  - **Automation & idle shutdown**: `systemd` services `tf-comfyui`, `tf-webui`, and `tf-idle` (powers the VM off after 60 idle minutes with no GPU load and no download).
- **Installed models**
  - **Chat/code**:
    - `Qwen3.8-27B` abliterated `Q4_K_M` (~17 GB, fits in GPU VRAM).
    - `Qwen4-35B-A3B` abliterated `Q4_K_M` (~37 GB, runs partly in system RAM; ~43 tokens/s).
    - Note: community "abliterated" builds have refusal behaviour removed and are not verified by us.
  - **Image**:
    - `Chroma1-HD fp8` (9.2 GB, Apache 2.0, uncensored).
    - `Qwen-Image-2512 fp8` (20 GB, Apache 2.0, text-to-image).
    - `Qwen-Image-Edit 2511` (reference-picture editing).
  - **Video**:
    - `LTX-2.3 22B` (image + audio to talking video; LTX-2.x Community License: free commercial use under $10M annual revenue).
    - `Wan 2.2 S2V 14B` (speech to video, Apache 2.0).
    - `Wan 2.2 I2V 14B` (Apache 2.0, downloaded, not yet tested).
  - **Speech tested**:
    - `Veena` (Apache 2.0, Hindi, local).
    - `Chatterbox` multilingual (MIT, local).
    - `Gemini 3.1 Flash TTS` (paid cloud).

## B) YouTube Video Talking Points: Local Video Generation vs. Veo 3.1

- **Evaluation caveat**
  - Visual quality was judged from contact sheets only; nobody listened to the audio (audio quality and speech comparison: not measured).
  - `Wan 2.2 I2V 14B` quality and speed: not measured (downloaded, not yet tested).
- **Render speed on NVIDIA L4 (24 GB)**
  - **LTX-2.3** (1088x1920, 24 fps, ~4 s shot, 8+3 distilled steps): 160–360 s per shot, typically ~190 s; peak VRAM 22.4 GB.
  - **Wan 2.2 S2V** (720x1280, 16 fps, 20 steps): 1970 s for a 2.75 s shot, 2787 s for a 3.5 s shot, 3089 s for a 3.75 s shot.
  - **Speed & sync comparison**: LTX-2.3 was ~10–15x faster than Wan 2.2 S2V and delivered better lip sync in the compared shots.
  - **Veo 3.1 render time**: not measured.
- **Visual & acting quality**
  - **Veo 3.1**: best acting overall, especially on his close-up; however, his first start still was refused 3 times by a safety filter (not billed).
  - **LTX-2.3**:
    - Wide shot: good, though restrained in the newest take.
    - Her close-up: very good, with slight odd teeth in places.
    - His close-up (weakest shot): first still failed 5 times (face drifted into another man); a new still with a front three-quarter face and parted lips worked, but he sometimes smiles during a sad line and the edge of her face enters the frame.
  - **Wan 2.2 S2V**:
    - Held the man's identity well.
    - Serious faults: burned-in fake subtitle gibberish in his shot, exaggerated pouting on her, smearing on glasses and earrings, and lower frame rate (16 fps).
- **Cost comparison**
  - **Veo 3.1**: 3 clips x 4 s = 12 s billed at $0.40/second (official page states "per 1 count") = $4.80 for one 12 s cut; safety-filter retries were not billed.
  - **Gemini 3.1 Flash TTS**: 12 takes (~1,300 output audio tokens) cost about $0.03 at $20 per million tokens.
  - **Local VM**: VM hours x Rs 83.15/hour on-demand (or ~Rs 46/hour Spot), plus ~Rs 4,492/month fixed cost for the 400 GB `pd-balanced` disk even when powered off; exact total VM hours for the 3-shot cut: not measured.
- **Key workflow lessons learned**
  - The starting still matters most: use a front three-quarter face with the mouth slightly open.
  - Render one short test shot first before committing to full takes.
  - Inspect props (such as glasses and earrings) on contact sheets to catch smearing early.

## C) Plan Bullets: Adding "Generate with My Local AI" to TubeForge

- **Connectivity & authentication setup (prerequisites on the VM)**
  - Log in to Tailscale (`1.106.6`), enable MagicDNS and HTTPS certificates in the Tailscale admin console, and run `~/tailscale-enable.sh` to expose Open WebUI on port 443 and ComfyUI on port 8443.
  - Account for security: ComfyUI `0.50.0` (`127.0.0.1:8188`) has no password of its own, so rely on Tailscale access rather than exposing port 8188 publicly.
  - Register and test `comfy-mcp` (`~/comfymcp`) with Claude Code (`2.1.358`) after owner login if Claude-driven orchestration is used; end-to-end MCP reliability: not measured.
- **Backend integration surfaces**
  - **Image & video generation**: call the ComfyUI `0.50.0` API (local `127.0.0.1:8188` or via Tailscale port 8443).
  - **Chat/script/code orchestration**: call Ollama `0.40.26` (`127.0.0.1:11434`) via its OpenAI-compatible or Anthropic-compatible API, or orchestrate through Claude ($20 plan).
  - **TubeForge app architecture & existing provider interface**: not measured.
- **VRAM & model lifecycle management**
  - Enforce sequential job execution across large models because only one large model fits on the 24 GB NVIDIA L4 at a time (LTX-2.3 alone peaks at 22.4 GB VRAM).
  - Coordinate with Ollama's 5-minute idle unload when switching between LLM (`Qwen3.8-27B` ~17 GB; `Qwen4-35B-A3B` ~37 GB) and ComfyUI image/video models (`Chroma1-HD fp8` 9.2 GB, `Qwen-Image-2512 fp8` 20 GB, `Qwen-Image-Edit 2511`, `LTX-2.3 22B`, `Wan 2.2 S2V 14B`).
  - Handle VM wake/power state around `tf-idle` (powers VM off after 60 minutes with no GPU load and no download); wake-on-demand mechanism and startup latency: not measured.
- **Default local pipeline & model selection**
  - Default talking-video backend to **LTX-2.3 22B** (1088x1920, 24 fps, 8+3 distilled steps, ~190 s typical per ~4 s shot) rather than **Wan 2.2 S2V 14B** (10–15x slower, 16 fps, subtitle gibberish and prop smearing).
  - Note licensing in app configuration: `LTX-2.3` uses the LTX-2.x Community License (free commercial use under $10M annual revenue); `Wan 2.2` and `Chroma1-HD` / `Qwen-Image-2512` / `Veena` are Apache 2.0; `Chatterbox` is MIT.
  - Benchmark `Wan 2.2 I2V 14B` (downloaded, not yet tested) and `Qwen4-35B-A3B` (~43 tokens/s vs ~15 for Qwen3.8-27B; quality not compared) before exposing them as options.
  - Choose and verify speech backend (`Veena` for local Hindi, `Chatterbox` multilingual local, or `Gemini 3.1 Flash TTS` at ~$0.03 per 12 takes); local TTS audio quality and latency: not measured.
- **Workflow guardrails in TubeForge UI**
  - Guide start-still generation/editing (`Chroma1-HD`, `Qwen-Image-2512`, `Qwen-Image-Edit 2511`) toward front three-quarter faces with mouths slightly open.
  - Support a "short test render first" step before full-length generation.
  - Generate and surface contact sheets for user inspection (checking identity drift, expressions, framing bleed, and props like glasses and earrings) plus audio playback review (not yet evaluated in the experiment).
- **Cost & operations visibility**
  - Track estimated local compute cost using VM active hours x Rs 83.15/hour on-demand (or ~Rs 46/hour Spot) alongside the fixed ~Rs 4,492/month 400 GB disk charge, so users can compare against Veo 3.1 ($0.40/s, $4.80 per 12 s cut).
  - Plan storage hygiene early since the 400 GB `pd-balanced` disk cannot shrink.

- **Chat speed, measured after the draft:** Measured on the L4 (one 400-token coding prompt each): Qwen4-35B-A3B about 43 tokens/s (40% on CPU, 60% on GPU; first load 235 s); Qwen3.8-27B about 15 tokens/s (all on GPU; first load 86 s).
