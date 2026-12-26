# End-to-End Guide: GCP Render & GPU VM Setup, Data Transfer, Rendering & Local Import

This guide documents the complete, reproducible workflow from this home server to provision either the **GPU VM (`tubeforge-gpu`, active setup)** or **CPU-only VM (`tubeforge-dev`)** via Terraform, transfer the private git codebase and assets, run TubeForge long-form renders or Wan 2.2 AI video generation, download finished bundles back to this PC, import them into the local Docker Generations dashboard, and stop the VM.

---

## 1. Architecture & Data Flow

The home server stays the **control plane** (Docker dashboard on `127.0.0.1:62065`, SQLite DB, `gcloud`, `terraform`, `scripts/gcp/client.py`). The GCP VM is an **on-demand worker** behind Google's IAP TCP tunnel (no public SSH, no public RDP, no public API).

```mermaid
flowchart LR
  subgraph PC["Home Server (Control Plane)"]
    CFG["Repo (git bundle) + data/music + art + models"]
    CLI["scripts/gcp/client.py"]
    LOCAL["data/longform-tech/<slug> + tubeforge.db + Docker UI"]
  end

  subgraph GCP["Google Cloud (tubeforge-prod-2026, asia-south1)"]
    IAP["IAP TCP Tunnel (35.235.240.0/20 → TCP 22 only)"]
    VM["tubeforge-gpu (asia-south1-b)<br/>Spot g2-standard-8, NVIDIA L4 24 GB, 200 GB<br/>4h auto-stop cap<br/>make.py + wan_generate.py"]
    GCS[("Private GCS Bucket (asia-south1)<br/>fast staging & optional bundle backup")]
  end

  CFG -->|"Fast HTTPS upload (staging)"| GCS
  GCS -->|"~990 MiB/s same-region pull"| VM
  CLI -->|"IAP SSH / SCP"| IAP --> VM
  VM -->|"Download MP4 + sidecars"| IAP --> CLI --> LOCAL
```

---

## 2. One-Time PC Setup & Authentication

Both CLIs live under `~/.local/bin` (no sudo required): `~/.local/bin/gcloud` and `~/.local/bin/terraform` (`>= 1.5`).

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project tubeforge-prod-2026
```

Prerequisites on the GCP project (one-time, manual):
- Billing linked (and upgraded off free trial if using GPUs).
- Human Google account granted OS Login + IAP TCP Tunneling IAM roles.
- For GPU: `GPUs (all regions) >= 1` quota approved (`NVIDIA L4 GPUs` in `asia-south1` is already 1).

---

## 3. Provisioning with Unified Terraform (`deploy/gcp/terraform/`)

One Terraform root manages shared cloud resources (`main.tf`: APIs, `tubeforge-dev-vm` service account scoped strictly to `roles/storage.objectUser` on the artifacts bucket, private GCS bucket, IAP-only SSH + deny public SSH/RDP firewall rules, optional budget alerts) plus two toggleable VM files:
- **`vm_cpu.tf`** (`enable_cpu_vm`): `tubeforge-dev`, `n2-standard-8` (8 vCPU / 32 GB), Debian 13, `100 GB` `pd-balanced`, `startup.sh`.
- **`vm_gpu.tf`** (`enable_gpu_vm`): `tubeforge-gpu`, `g2-standard-8` (NVIDIA L4 24 GB + 8 vCPU / 32 GB), Ubuntu 24.04 CUDA (`common-cu129-ubuntu-2404-nvidia-580`), `200 GB` `pd-balanced`, Spot (`SPOT`) or On-Demand (`STANDARD`), `gpu_max_run_seconds = 14400` (4-hour hard auto-stop cap), `startup-gpu.sh` (installs FFmpeg, fonts, official `google-chrome-stable` `.deb`, and links `/usr/bin/chromium -> /usr/bin/google-chrome`).

```bash
cd deploy/gcp/terraform
cp terraform.tfvars.gpu.example terraform.tfvars   # or terraform.tfvars.example for CPU-only
# Edit project_id, bucket_name, gpu_zone (asia-south1-a / b / c), etc.
terraform init
terraform plan
terraform apply
```

> **Migrating from CPU VM to GPU VM cleanly:** Set `enable_cpu_vm = true` and `enable_gpu_vm = true` first, provision and verify `tubeforge-gpu`, then flip `enable_cpu_vm = false` and run `terraform apply` — Terraform destroys only `tubeforge-dev` and its 100 GB disk while keeping the GPU VM, bucket, SA, and firewall untouched.

> **Never commit** `terraform.tfvars`, `terraform.tfstate`, or `.env`. Live state is currently local in `/home/uditaswal/docker/projects/tubeforge/tubeforge-dev/deploy/gcp/terraform/terraform.tfstate`.

---

## 4. Fast Transfer of Private Git Repo & Assets (Without Copying SSH Keys)

Uploading hundreds of MB directly through IAP `scp` without NumPy runs at ~250 KB/s. Staging through the private `asia-south1` GCS bucket uploads over HTTPS and pulls inside the VM at **~990 MiB/s**, and deleting the staging folder immediately leaves zero lingering storage cost:

```bash
# 1. On this PC: create a full git bundle (main + dev) and asset archive (NO .env or DB!)
git bundle create ~/tmp/tubeforge.bundle main dev
tar -czf ~/tmp/tubeforge-assets.tar.gz --exclude='models/models' --exclude='*.lock' \
  data/music models data/longform-tech/*/art

# 2. Upload to private GCS staging prefix
gcloud storage cp ~/tmp/tubeforge.bundle ~/tmp/tubeforge-assets.tar.gz \
  gs://<YOUR_BUCKET>/tmp-bootstrap/
rm -f ~/tmp/tubeforge.bundle ~/tmp/tubeforge-assets.tar.gz

# 3. On tubeforge-gpu (via IAP SSH): pull, clone, extract, clean up GCS staging, install .venv
gcloud compute ssh tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap --command 'bash -s' <<'EOF'
set -euo pipefail
gcloud storage cp gs://<YOUR_BUCKET>/tmp-bootstrap/tubeforge.bundle gs://<YOUR_BUCKET>/tmp-bootstrap/tubeforge-assets.tar.gz /tmp/
rm -rf ~/tubeforge
git clone /tmp/tubeforge.bundle ~/tubeforge
cd ~/tubeforge && git checkout main && git remote set-url origin git@github.com:uditaswal/TubeForge.git
tar -xzf /tmp/tubeforge-assets.tar.gz -C ~/tubeforge
rm -f /tmp/tubeforge.bundle /tmp/tubeforge-assets.tar.gz
gcloud storage rm -r gs://<YOUR_BUCKET>/tmp-bootstrap/

mkdir -p ~/tubeforge/data/tmp
export TMPDIR=~/tubeforge/data/tmp
python3 -m venv ~/tubeforge/.venv
~/tubeforge/.venv/bin/pip install -q -U pip
~/tubeforge/.venv/bin/pip install -q -e ".[reference-renderer,alignment]"
EOF
```

### API Keys (Manual Operator Step)
Never put `.env` in Git, Terraform, or GCS. If you want Chirp 3 HD or Vertex Gemini TTS to run on the VM, copy **only** the required key(s) directly over IAP `scp` into `~/tubeforge/.env` (`chmod 600`):

```bash
# Example (create a minimal temp file with only GOOGLE_TTS_API_KEY, copy, then delete local temp):
gcloud compute scp --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap \
  /path/to/vm-tts-only.env tubeforge-gpu:~/tubeforge/.env
gcloud compute ssh tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap \
  --command 'chmod 600 ~/tubeforge/.env'
```

---

## 5. Wan 2.2 TI2V-5B Setup on `tubeforge-gpu`

Wan 2.2 uses its own CUDA virtualenv (`~/wan/venv`) and caches `32 GB` of model weights in `~/.cache/huggingface`:

```bash
mkdir -p ~/wan && cd ~/wan
python3 -m venv venv && . venv/bin/activate
pip install -U pip
pip install torch torchvision
pip install git+https://github.com/huggingface/diffusers transformers accelerate ftfy imageio imageio-ffmpeg sentencepiece pillow huggingface_hub
python -c 'from huggingface_hub import snapshot_download as d; d("Wan-AI/Wan2.2-TI2V-5B-Diffusers")'
```

Generate a clip offline using `scripts/gcp/wan_generate.py`:

```bash
~/wan/venv/bin/python ~/wan/wan_generate.py \
  --image start.png --prompt-file prompt.txt --out clip.mp4 --local-only
```

---

## 6. Running Long-Form Renders, Downloading Back & Importing Locally

```bash
export TUBEFORGE_GCP_PROJECT=tubeforge-prod-2026
export TUBEFORGE_GCP_ZONE=asia-south1-b
export TUBEFORGE_GCP_INSTANCE=tubeforge-gpu
export TUBEFORGE_GCP_REMOTE_ROOT=/home/udit_aswal37_gmail_com/tubeforge
export TUBEFORGE_GCP_BUCKET=tubeforge-prod-2026-794335687728-artifacts

# 1. Start VM & sync new episode config + artwork
python3 scripts/gcp/client.py start
python3 scripts/gcp/client.py sync-assets config/longform-tech/<slug>

# 2. Submit detached resumable render (check voice budget first!)
JOB_ID=$(python3 scripts/gcp/client.py submit config/longform-tech/<slug> \
  --stages check,voice,align,frames,audio,mux,describe,quizzes)
python3 scripts/gcp/client.py status "$JOB_ID"
python3 scripts/gcp/client.py logs "$JOB_ID" --lines 40

# 3. Wait, download bundle (final.mp4, thumbnail.png, description.txt, timeline.json, qa.json),
#    import into local Generations (Docker-safe relative --artifact-root data/artifacts), & stop VM:
python3 scripts/gcp/client.py download "$JOB_ID" ./data/longform-tech/<slug> \
  --wait --import-into /home/uditaswal/docker/projects/tubeforge/tubeforge-dev --stop-after-job
```

### Important Docker Path Rule
The local dashboard runs inside Docker (`youtube_video_producer-web-1`), where `tubeforge-dev/data` is mounted at `/app/data`. `scripts/import_videos.py` must always run with `cwd=/home/uditaswal/docker/projects/tubeforge/tubeforge-dev` and repo-relative `--artifact-root data/artifacts` (fixed in `scripts/gcp/client.py`); storing an absolute host path causes Generations to show `"artifact not found"`.

---

## 7. Measured Runs & INR Cost Reference (~₹85/USD)

| Milestone | Measured Result |
|---|---|
| **SD Ep 02 (`tubeforge-dev`, now destroyed)** | 38m 16s 1080p MP4 (1.02 GB), 141 Chirp chunks (34,893 chars), QA PASS (`-14.74 LUFS / -2.17 dBTP`), ~2h 35m wall time, Generations `8d56e385…` |
| **`tubeforge-gpu` bootstrap (26 Dec 2026)** | Spot `g2-standard-8` (`asia-south1-b`), NVIDIA L4 `23,034 MiB`, Wan 2.2 install `135s` + 32 GB download `183s`, GCS pull `989.7 MiB/s`, TubeForge check job `68e43f63…` PASS, Chrome headless PNG PASS, `131 GB` free, ~20m total runtime (~₹13 Spot compute), stopped (`TERMINATED`) |

| Cost Component | Approx. INR |
|---|---|
| `tubeforge-gpu` Spot compute (`g2-standard-8`, L4 24 GB) | ~₹38–40 / hr while running (**₹0/hr** while `TERMINATED`) |
| `tubeforge-gpu` On-Demand compute | ~₹75–80 / hr while running |
| `200 GB` `pd-balanced` disk (kept while stopped) | ~₹57–70 / day (~₹1,700–2,100 / month) |
| Deleted `tubeforge-dev` (`100 GB` disk) | Saved ~₹28–35 / day (~₹850–1,050 / month) |
