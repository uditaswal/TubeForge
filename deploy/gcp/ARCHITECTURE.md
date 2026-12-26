# GCP architecture and Terraform

Checked 26 Dec 2026 against project `tubeforge-prod-2026`. Setup steps and commands: [README.md](README.md), [END_TO_END_GUIDE.md](END_TO_END_GUIDE.md). GPU benchmarks & costs: [GPU.md](GPU.md).

```mermaid
flowchart LR
  subgraph home["Home server (dashboard, SQLite, gcloud, Terraform)"]
    cli["scripts/gcp/client.py"]
    veo["scripts/series/make_veo_clips.py"]
  end
  subgraph gcp["Google Cloud, asia-south1"]
    iap["IAP tunnel (SSH only)"]
    vm["VM tubeforge-gpu (asia-south1-b)<br/>g2-standard-8 Spot, L4 24 GB, 200 GB<br/>4h auto-stop cap<br/>longform_job.py + wan_generate.py"]
    gcs[("Private bucket (asia-south1)")]
  end
  vertex["Vertex AI Veo / Gemini TTS (us-central1)"]
  tts["Cloud Text-to-Speech"]
  cli --> iap --> vm
  vm -->|finished bundle| gcs
  vm -->|GOOGLE_TTS_API_KEY| tts
  cli -->|scp download| vm
  veo -->|API key| vertex
```

Veo and local Vertex Gemini TTS do not use the VM or Terraform: they are API calls from the home server.

## What Terraform manages (`deploy/gcp/terraform/`)

A single Terraform root supports toggling **CPU-only** (`vm_cpu.tf`), **GPU-only** (`vm_gpu.tf`), or **both** without duplicating shared infrastructure:

| File / Resource | Purpose | Current Live State (26 Dec 2026) |
|---|---|---|
| `main.tf` — APIs (`compute`, `iam`, `iap`, `storage`, `texttospeech`) | Enabled, never disabled on destroy | Active |
| `main.tf` — Service account `tubeforge-dev-vm` | `roles/storage.objectUser` on the one artifacts bucket only | Active |
| `main.tf` — Private GCS bucket | Public access prevented, uniform access, `force_destroy = false` | Active (`asia-south1`) |
| `main.tf` — Firewall: allow IAP SSH; deny other SSH and RDP | Applies to VMs carrying tag `tubeforge-dev-iap-ssh` | Active |
| `vm_cpu.tf` — `tubeforge-dev` (`enable_cpu_vm`) | Optional CPU renderer (`n2-standard-8`, Debian 13, 100 GB) | **Disabled / Destroyed** (`enable_cpu_vm = false`) |
| `vm_gpu.tf` — `tubeforge-gpu` (`enable_gpu_vm`) | Spot `g2-standard-8` (NVIDIA L4 24 GB), Ubuntu 24.04 CUDA, 200 GB, 4h `max_run_duration` auto-stop, OS Login, Chrome + FFmpeg + Wan 2.2 | **Active, `TERMINATED`** (`enable_gpu_vm = true`, `asia-south1-b`) |
| `main.tf` — Budget alerts | Only when `billing_account_id` is set | Currently not set |

Not managed by Terraform: user IAM grants, API keys, `tubeforge-svc-acc`, quotas, Vertex AI, the default VPC and its pre-existing rules.

## Everyday commands

Live Terraform state lives locally (git-ignored) in `/home/uditaswal/docker/projects/tubeforge/tubeforge-dev/deploy/gcp/terraform/terraform.tfstate`.

```bash
cd deploy/gcp/terraform && terraform plan
```

Run `terraform apply` only after reading the plan. Toggle `enable_cpu_vm` / `enable_gpu_vm` in `terraform.tfvars` to switch or remove a VM cleanly without touching the bucket, service account, or firewall rules.

## Cost: measured, 23–26 Dec 2026

- **23–25 Dec (`tubeforge-dev` idle lesson):** Hourly CPU averages over ~31 hours showed **29 of 32 hourly samples under 5% CPU** (~3 hours actual render work; operator reported ~₹1,200 spent, mostly paying for an idle VM). `tubeforge-dev` and its 100 GB disk are now destroyed.
- **26 Dec (`tubeforge-gpu` bootstrap):** Full creation + Wan 2.2 install + 32 GB weights + repo/music/models + verification + stop took **~20 minutes** (~₹13 Spot compute). The VM is now `TERMINATED` (₹0/hr compute; `200 GB` `pd-balanced` disk bills ~₹57–70/day while kept).

Rules:
1. Render locally when the home server can do it.
2. Start `tubeforge-gpu` only for a job, and use `download --wait --stop-after-job`.
3. `--stop-after-job` does not stop a VM whose job failed: run `client.py stop` yourself. A hard **4-hour `max_run_duration` (`14400` s)** stop cap is enforced in `vm_gpu.tf` as a backstop.
4. A stopped VM still bills its `200 GB` disk and the GCS bucket. Destroy `google_compute_instance.gpu[0]` (`enable_gpu_vm = false`) if you won't use GCP for weeks.

## Open risks
- Terraform state is local only, in `tubeforge-dev/deploy/gcp/terraform/`. Removing that folder loses state; move it to a versioned GCS state bucket.
- `tubeforge-svc-acc` holds `roles/admin` and the Vertex API key `key_2_ai` acts as it. `roles/aiplatform.user` is already granted, so `admin` should be removed.
