# GCP development, long-form rendering & GPU (Wan 2.2)

**VERIFIED (26 Dec 2026): Unified CPU/GPU Terraform (`vm_cpu.tf` + `vm_gpu.tf`), live Spot L4 GPU VM `tubeforge-gpu` (`asia-south1-b`) with Wan 2.2 TI2V-5B (`32 GB` cached), TubeForge `.venv`, `data/music`, `models`, headless Chrome, check-only render job `68e43f63…`, GCS probe, and old CPU VM `tubeforge-dev` destroyed via Terraform.** See [ARCHITECTURE.md](ARCHITECTURE.md), [END_TO_END_GUIDE.md](END_TO_END_GUIDE.md), [GPU.md](GPU.md), [PLAN.md](PLAN.md), [operating plan](OPERATIONS_PLAN.md), and [Telegram automation proposal](NOTIFICATION_AUTOMATION.md).

Nothing deploys automatically. A single Terraform root (`deploy/gcp/terraform/`) manages shared infrastructure (APIs, private GCS bucket, scoped VM service account, IAP-only SSH firewall rules, optional budget alerts) and lets you toggle **CPU-only**, **GPU-only**, or **both** VMs via `enable_cpu_vm` and `enable_gpu_vm` in `terraform.tfvars`. The TubeForge dashboard and SQLite database always stay local on this PC.

## Architecture and costs

Your workstation -> `gcloud` SSH/SCP over IAP -> Compute Engine VM (`tubeforge-gpu` Spot `g2-standard-8` L4 24 GB in `asia-south1-b`, or optional `tubeforge-dev` CPU `n2-standard-8`) -> `scripts/longform_tech/make.py` / `scripts/gcp/wan_generate.py` -> local VM disk -> `gcloud compute scp` download (and optional backup to the private GCS bucket via the VM's scoped `roles/storage.objectUser` service account).

Start and stop the VM explicitly. A stopped (`TERMINATED`) VM incurs **₹0/hr** compute charges, while its persistent boot disk (`200 GB` `pd-balanced` for GPU, `100 GB` for CPU) and stored GCS objects continue billing monthly storage until destroyed. The GPU profile includes a **4-hour `max_run_duration` (`14400` s) auto-stop safety cap** (`instance_termination_action = "STOP"`). Budget alerts, if configured, **are not a spending cap**.

## Provision (CPU-only, GPU-only, or both)

Prerequisites: an existing billing-enabled project (`tubeforge-prod-2026`), Terraform >= 1.5, Google Cloud CLI on the workstation, OS Login + IAP tunnel IAM permissions on your human account, and (for GPU) an upgraded non-trial billing account with `GPUs (all regions) >= 1` quota.

```sh
cd deploy/gcp/terraform

# Choose either the GPU profile (default active setup) or the CPU-only profile:
cp terraform.tfvars.gpu.example terraform.tfvars   # GPU: enable_gpu_vm=true, enable_cpu_vm=false
# OR:
cp terraform.tfvars.example terraform.tfvars       # CPU: enable_cpu_vm=true, enable_gpu_vm=false

# Edit project_id, unique bucket_name, region/zone/gpu_zone, provisioning model and optional budget.
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
terraform init
terraform plan
terraform apply
```

### Switching between CPU and GPU (zero duplicate infra)
- **GPU-only (current live state):** `enable_cpu_vm = false`, `enable_gpu_vm = true` (`tubeforge-gpu`, `g2-standard-8` Spot, `asia-south1-b`, `200 GB`).
- **CPU-only:** `enable_cpu_vm = true`, `enable_gpu_vm = false` (`tubeforge-dev`, `n2-standard-8`, `asia-south1-a`, `100 GB`).
- **Both temporarily (e.g. migration):** `enable_cpu_vm = true`, `enable_gpu_vm = true`, then flip the old one to `false` and run `terraform apply` to delete only the old VM + disk.

## Connect and bootstrap the VM

For `tubeforge-gpu` (Ubuntu 24.04 Deep Learning CUDA image), `startup-gpu.sh` installs FFmpeg, fonts, Python venv tools, official `google-chrome-stable` (`.deb`, avoiding Ubuntu's snap Chromium), and links `/usr/bin/chromium -> /usr/bin/google-chrome`.

```sh
gcloud compute ssh tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-b --tunnel-through-iap
```

To transfer the private git repo (`main` + `dev`) and large assets (`data/music/`, `models/`, `data/longform-tech/*/art/`) fast (~990 MiB/s inside `asia-south1`) without placing GitHub SSH keys on the VM, stage a `git bundle` + asset tarball through the private GCS bucket and delete the staging prefix immediately afterward — see step-by-step commands in [END_TO_END_GUIDE.md](END_TO_END_GUIDE.md).

Never copy `.env`, API keys, OAuth tokens, or database credentials into Git, Terraform variables, or the GCS bucket. If you need paid Chirp/Gemini TTS directly on the VM, copy only the required key(s) into `~/tubeforge/.env` (`chmod 600`) over IAP `scp`.

## Submit, download, import and auto-stop a long-form render

By default, `scripts/gcp/longform_job.py` renders into the resumable per-slug workspace `data/longform-tech/<slug>` (reusing pre-copied `art/`, cached `voice/`, `timeline.json`, and rendered segments; pass `--isolated` for a fresh `data/gcp-jobs/<id>/output` directory). A per-workspace `flock` lock prevents concurrent collisions, `status` detects dead/crashed PIDs, `TMPDIR` is set to disk-backed `data/tmp`, `thumbnail.py` runs automatically after `mux`, and `--gcs-bucket` backs up finished bundles to the private GCS bucket.

```sh
# Set once in your shell:
export TUBEFORGE_GCP_PROJECT=tubeforge-prod-2026
export TUBEFORGE_GCP_ZONE=asia-south1-b
export TUBEFORGE_GCP_INSTANCE=tubeforge-gpu
export TUBEFORGE_GCP_REMOTE_ROOT=/home/YOUR_OSLOGIN_USER/tubeforge
export TUBEFORGE_GCP_BUCKET=YOUR_ARTIFACT_BUCKET

# 1. Start the VM and push any new episode config + artwork:
python3 scripts/gcp/client.py start
python3 scripts/gcp/client.py sync-assets config/longform-tech/YOUR_CONFIG

# 2. Submit a render (voice/art may incur paid calls — confirm budget first):
JOB_ID=$(python3 scripts/gcp/client.py submit config/longform-tech/YOUR_CONFIG --stages check,voice,align,frames,audio,mux,describe,quizzes)
python3 scripts/gcp/client.py status "$JOB_ID"
python3 scripts/gcp/client.py logs "$JOB_ID" --lines 40

# 3. Wait, download full bundle, import into local Generations (Docker-safe relative path), and auto-stop:
python3 scripts/gcp/client.py download "$JOB_ID" ./data/longform-tech/YOUR_CONFIG \
  --wait --import-into /home/uditaswal/docker/projects/tubeforge/tubeforge-dev --stop-after-job
```

`--stop-after-job` stops the VM only after download (and optional local import) succeeds, so logs remain accessible if a job fails (stop manually with `python3 scripts/gcp/client.py stop` after inspecting a failed job).

## Run Wan 2.2 TI2V-5B on `tubeforge-gpu`

Wan 2.2 (`Wan-AI/Wan2.2-TI2V-5B-Diffusers`, 32 GB) is pre-cached in `~/.cache/huggingface` and its CUDA virtualenv is in `~/wan/venv`:

```sh
# On tubeforge-gpu (after starting it and copying start.png + prompt.txt):
~/wan/venv/bin/python ~/wan/wan_generate.py \
  --image start.png --prompt-file prompt.txt --out clip.mp4 --local-only
```

Stop the VM immediately when finished:

```sh
python3 scripts/gcp/client.py stop
```

`terraform destroy` deletes the VM(s) and boot disk(s); back up any unique files first. The non-empty GCS bucket is protected from forced deletion (`force_destroy = false`).
