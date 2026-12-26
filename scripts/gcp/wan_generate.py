#!/usr/bin/env python3
"""Run Wan 2.2 TI2V-5B image-to-video generation on the GCP L4 GPU VM.

Intended to be invoked with the Wan virtualenv (~/wan/venv/bin/python) where
torch, diffusers, transformers, accelerate, and huggingface_hub are installed.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

MODEL_ID = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
DEFAULT_NEGATIVE = (
    "blurry, low quality, jpeg artifacts, subtitles, text, watermark, "
    "deformed hands, extra fingers, distorted face, static frame"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image", type=Path, required=True, help="Start frame image path (PNG/JPG)")
    p.add_argument("--prompt", type=str, default="", help="Motion/scene prompt text")
    p.add_argument("--prompt-file", type=Path, default=None, help="Read prompt text from file")
    p.add_argument("--negative-prompt", type=str, default=DEFAULT_NEGATIVE)
    p.add_argument("--out", type=Path, required=True, help="Output MP4 path")
    p.add_argument("--width", type=int, default=704)
    p.add_argument("--height", type=int, default=1280)
    p.add_argument("--frames", type=int, default=121, help="Frame count (121 @ 24fps ≈ 5s)")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--steps", type=int, default=50)
    p.add_argument("--guidance-scale", type=float, default=5.0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--model", type=str, default=MODEL_ID)
    p.add_argument("--local-only", action="store_true", help="Fail instead of downloading missing weights")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    prompt = args.prompt_file.read_text(encoding="utf-8").strip() if args.prompt_file else args.prompt.strip()
    if not prompt:
        raise SystemExit("error: provide --prompt or --prompt-file")
    if not args.image.is_file():
        raise SystemExit(f"error: start image not found: {args.image}")

    import torch
    from PIL import Image, ImageOps
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
    from diffusers.utils import export_to_video

    t0 = time.time()
    vae = AutoencoderKLWan.from_pretrained(
        args.model, subfolder="vae", torch_dtype=torch.float32, local_files_only=args.local_only
    )
    pipe = WanImageToVideoPipeline.from_pretrained(
        args.model,
        vae=vae,
        torch_dtype=torch.bfloat16,
        image_encoder=None,
        image_processor=None,
        local_files_only=args.local_only,
    )
    pipe.enable_model_cpu_offload()
    pipe.vae.enable_tiling()
    load_s = time.time() - t0

    img = ImageOps.fit(Image.open(args.image).convert("RGB"), (args.width, args.height), Image.LANCZOS)
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    t1 = time.time()
    out = pipe(
        image=img,
        prompt=prompt,
        negative_prompt=args.negative_prompt,
        height=args.height,
        width=args.width,
        num_frames=args.frames,
        num_inference_steps=args.steps,
        guidance_scale=args.guidance_scale,
        generator=torch.Generator("cpu").manual_seed(args.seed),
    ).frames[0]
    gen_s = time.time() - t1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(out, str(args.out), fps=args.fps)

    peak_vram = round(torch.cuda.max_memory_allocated() / (2**30), 2) if torch.cuda.is_available() else 0.0
    timing = {
        "model": args.model,
        "load_s": round(load_s, 1),
        "generate_s": round(gen_s, 1),
        "peak_vram_gib": peak_vram,
        "size": [args.width, args.height],
        "frames": args.frames,
        "fps": args.fps,
        "steps": args.steps,
        "seed": args.seed,
        "output": str(args.out),
    }
    timing_path = args.out.with_suffix(".timing.json")
    timing_path.write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(timing, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
