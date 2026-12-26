# GPU on GCP: when, what it costs, how to run Wan 2.2

**Status: VERIFIED (26 Dec 2026 IST).**
- **26 Dec pilot:** One Wan 2.2 TI2V-5B clip generated on a Spot L4 (`tubeforge-gpu-test`, since deleted) and compared by sampled frames with Veo.
- **26 Dec permanent Terraform GPU VM (`tubeforge-gpu`):** Provisioned via unified Terraform (`deploy/gcp/terraform/vm_gpu.tf`, `enable_gpu_vm = true`) in `asia-south1-b` (Spot `g2-standard-8`, NVIDIA L4 23,034 MiB, driver `580.196.07`, `200 GB` `pd-balanced`, **4-hour `max_run_duration` auto-stop cap**). Preloaded with TubeForge repo (`94426e2`), `.venv`, `data/music/` (`287 MB`), `models/` (`176 MB`), episode `art/` (`91 MB`), official Google Chrome (`/usr/bin/chromium`), `~/wan/venv`, `~/wan/wan_generate.py`, and full `Wan-AI/Wan2.2-TI2V-5B-Diffusers` weights (`32 GB` cached offline). Old CPU VM `tubeforge-dev` + 100 GB disk destroyed; `tubeforge-gpu` stopped (`TERMINATED`, ₹0/hr compute).

## Do you need it?

| Work | Use | GPU? |
|---|---|---|
| Long-form tech, Kahani, Shorts (Chromium + FFmpeg) | Home server, or GCP VM when faster 8 vCPUs are needed | No (CPU-bound) |
| Narration | Google Chirp / Vertex Gemini TTS | No |
| Mahabharata hero clips (small volume) | Veo API | No |
| Many AI video clips from an open model (Wan 2.2), or full model control | `tubeforge-gpu` (L4 24 GB) | Yes |

The home server (i3-5005U, 3.75 GB RAM, Intel graphics) cannot run AI video models.

## Numbers (USD & approx. INR @ ~₹85/USD)

| Option | Rate (check GCP Billing for exact INR) | One 4–5 s clip |
|---|---|---|
| `g2-standard-8` (L4, 24 GB) Spot | ~\$0.45/h (**~₹38–40/h**) | ~\$0.15–0.20 (**~₹13–17**) |
| `g2-standard-8` (L4, 24 GB) On-Demand | ~\$0.89/h (**~₹75–80/h**) | ~\$0.30–0.40 (**~₹25–34**) |
| Veo 3.1 Lite 1080p API | ~\$0.08/s | ~\$0.32–0.40 (**~₹27–34**) |
| `200 GB` `pd-balanced` disk (stopped or running) | ~\$20–24/mo (**~₹1,700–2,100/mo**, ~₹57–70/day) | Fixed monthly cost while VM exists |

- **Pilot timing (`g2-standard-8` Spot, `704x1280`, 121 frames @ 24 fps, 50 steps):** load 55s, generate 26m 13s, peak VRAM 17.2 GiB.
- **Bootstrap timing (`tubeforge-gpu`):** pip install 135s, 32 GB Wan weights download 183s (~5m 18s total); `131 GB` free on the 200 GB disk.

## Running Wan 2.2 on `tubeforge-gpu`

1. Start `tubeforge-gpu` (auto-stops after 4 hours max, or stop manually right after):
   ```bash
   python3 scripts/gcp/client.py --project tubeforge-prod-2026 --zone asia-south1-b --instance tubeforge-gpu start
   ```
2. Copy your start image + prompt and run `~/wan/wan_generate.py` (`--local-only` uses the cached 32 GB weights offline):
   ```bash
   gcloud compute scp --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap \
     start.png prompt.txt tubeforge-gpu:~/wan/

   gcloud compute ssh tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap \
     --command '~/wan/venv/bin/python ~/wan/wan_generate.py --image ~/wan/start.png --prompt-file ~/wan/prompt.txt --out ~/wan/clip.mp4 --local-only'
   ```
3. Download the generated clip and **stop the VM**:
   ```bash
   gcloud compute scp --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap \
     tubeforge-gpu:~/wan/clip.mp4 ./clip.mp4

   python3 scripts/gcp/client.py --project tubeforge-prod-2026 --zone asia-south1-b --instance tubeforge-gpu stop
   ```

## Managing via Terraform

The VM is declared in [terraform/vm_gpu.tf](terraform/vm_gpu.tf) (`enable_gpu_vm = true` in `terraform.tfvars`).
- **If `asia-south1-b` has a Spot stockout:** change `gpu_zone` to `"asia-south1-a"` or `"asia-south1-c"` (or switch `gpu_provisioning_model = "STANDARD"` for on-demand) and run `terraform apply`.
- **To stop the 200 GB disk charge completely** when you won't use GCP for weeks: set `enable_gpu_vm = false` and run `terraform apply` (destroys only the VM + disk; keeps the GCS bucket, SA, and IAP firewall rules).
