# GCP development and long-form rendering (first slice)

**VERIFIED (VM + IAP SSH + free check-only job + GCS bucket sync); paid full render pilot awaits explicit go-ahead.** See [PLAN.md](PLAN.md), [operating plan](OPERATIONS_PLAN.md), and [Telegram automation proposal](NOTIFICATION_AUTOMATION.md). Nothing deploys automatically. A single standard 8-vCPU VM (`n2-standard-8`) acts as a fast remote render worker while the dashboard and SQLite database stay local. Rendering and voice calls cost money; inspect the selected stages and estimate costs before running them. Review each video for originality, quality and rights; no pipeline can guarantee YouTube monetization.

## Architecture and costs

Your workstation -> `gcloud` SSH over IAP -> standard Compute Engine VM -> existing `scripts/longform_tech/make.py` -> local VM disk -> `gcloud compute scp` download. Terraform also creates a private GCS bucket for later backups/worker artifacts; the helper uploads finished bundles to it only when `--gcs-bucket` is set. The VM's service account has bucket object access, not project-wide Storage permissions. OS Login requires granting your human account appropriate OS Login and IAP tunnel permissions, plus any Compute permissions required by your organization. Follow the Google IAP and OS Login guides; Terraform does not grant a human account access.

Start and stop the VM explicitly. A stopped VM avoids running compute charges, but disks, IPs and stored objects can continue to cost money. The default `n2-standard-8`, 100 GB disk and region are examples, not a price quote or a GPU selection. Confirm quota, regional availability, pricing and whether this specific promotional credit applies to Compute Engine, Chirp, storage and egress. Budget alerts, if configured, **are not a spending cap**, and cloud costs can arrive late. No auto-shutdown is configured because it could interrupt a render or development session; stop it yourself and monitor billing. Set a separate, lower operational threshold than the credit amount if you want a reserve. An external IP is enabled by default for package downloads; SSH rules allow IAP and deny other IPv4 sources, subject to higher-priority existing VPC rules and organizational policies. Set `external_ip = false` only if outbound access such as Cloud NAT is already provided. Review all existing VPC firewall rules before apply.

For scale: use a durable queue, checkpointed storage, idempotent jobs and fenced output promotion, then launch ephemeral CPU/GPU workers with a scale-to-zero controller. Spot VMs need retry after interruption and quota/capacity planning. Avoid an unauthenticated public render API or a shared static API key. This later architecture is **not implemented**. Use local GPU video generation only after selecting a model, license, GPU, quota and storage; the current renderer may be CPU-bound and attaching a GPU alone will not speed it up.

## Provision (operator action)

Prerequisites: an existing billing-enabled project, Terraform >= 1.5, Google Cloud CLI on the workstation, and permissions to enable APIs, create resources and optionally create billing budgets. The default VPC must exist, or specify another existing network. Resource creation and ongoing usage can incur charges. Terraform state may contain infrastructure metadata; protect it and do not commit state, tfvars or secrets.

```sh
cd deploy/gcp/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit project_id, unique bucket_name, region/zone, machine type and optional budget.
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
terraform init
terraform plan
# Review the plan and costs before applying.
terraform apply
```

An optional `billing_account_id` creates 50%, 80% and 100% project budget alerts. Enter the account's actual billing currency. The account and caller must have required billing permissions; project creation, credit attachment and quotas are not automated. Threshold alerts do not cap charges.

## Connect and prepare the VM

```sh
gcloud compute ssh tubeforge-dev --project YOUR_PROJECT_ID --zone asia-south1-a --tunnel-through-iap
# On the VM: use your authenticated repository transport, then choose the desired commit.
git clone YOUR_REPOSITORY_URL ~/tubeforge
cd ~/tubeforge
python3 -m venv .venv
.venv/bin/pip install -e '.[reference-renderer,alignment]'
```

The startup script installs FFmpeg, Chromium, fonts, Git and Python 3. Debian package installation runs on first boot; check `/var/log/syslog` or `journalctl -u google-startup-scripts.service` if dependencies are missing. Only tracked files arrive via clone: transfer required config, music, assets, models and cached output separately, respecting their licenses. Never copy `.env`, API keys, OAuth tokens, database credentials or agent session files into Git, Terraform variables or the artifact bucket. Provision only the credentials required by the chosen pipeline using a secure method. The current long-form Chirp integration reads `GOOGLE_TTS_API_KEY` (environment or root `.env`); the VM service account alone does not configure that API-key path. Verify Chirp credit eligibility and obtain authorization before a paid voice stage. Install and sign in to Codex/Claude/Antigravity using their official instructions and your own accounts if desired; they are not installed or authenticated by Terraform.

For a web dashboard, bind the app to loopback on the VM and use an SSH tunnel; do not expose it directly to the internet. Full Compose stack setup, database migration, writer runner sockets and remote-dashboard operation are not automated here.

## Submit, download, import and auto-stop a long-form render

By default, `scripts/gcp/longform_job.py` renders into the resumable per-slug workspace `data/longform-tech/<slug>` (reusing pre-copied `art/`, cached `voice/`, `timeline.json`, and already-rendered segments; pass `--isolated` for a fresh `data/gcp-jobs/<id>/output` directory). A per-workspace `flock` lock prevents concurrent collisions, `status` detects dead/crashed PIDs, `TMPDIR` is set to disk-backed `data/tmp`, `thumbnail.py` runs automatically after `mux`, and `--gcs-bucket` backs up finished bundles to the private GCS bucket via the VM's service account. A failed backup leaves the job `completed` and records `gcs_error`, which `download` prints as a warning.

```sh
# Set once in your shell (replace with your actual values):
export TUBEFORGE_GCP_PROJECT=tubeforge-prod-2026
export TUBEFORGE_GCP_ZONE=asia-south1-a
export TUBEFORGE_GCP_INSTANCE=tubeforge-dev
export TUBEFORGE_GCP_REMOTE_ROOT=/home/YOUR_OSLOGIN_USER/tubeforge
export TUBEFORGE_GCP_BUCKET=YOUR_ARTIFACT_BUCKET

# 1. Start the VM and push any new episode config + artwork:
python3 scripts/gcp/client.py start
python3 scripts/gcp/client.py sync-assets config/longform-tech/YOUR_CONFIG

# 2. Submit a render (voice/art may incur paid calls — confirm budget first):
JOB_ID=$(python3 scripts/gcp/client.py submit config/longform-tech/YOUR_CONFIG --stages check,voice,align,frames,audio,mux,describe,quizzes)
python3 scripts/gcp/client.py status "$JOB_ID"
python3 scripts/gcp/client.py logs "$JOB_ID" --lines 40

# 3. Wait, download full bundle, import into local Generations, and auto-stop the VM:
python3 scripts/gcp/client.py download "$JOB_ID" ./data/gcp-downloads/YOUR_CONFIG \
  --wait --import-into /home/uditaswal/docker/projects/tubeforge/tubeforge-dev --stop-after-job
```

`--stop-after-job` only stops the VM after download (and optional local import) succeeds, so logs remain accessible if a job fails. You can also control VM uptime explicitly with `vm-status`, `start`, `stop`, and `cancel <JOB_ID>`.

The helper writes `data/gcp-jobs/<id>/status.json` and `render.log` on the VM. A final MP4 must exist for a `mux` job to report completion, but completion does not imply that media QA or editorial review passed. Review `qa.json`, the contact sheet, the actual video and voice. Storage and outputs persist on the VM boot disk until deleted; back up anything needed before destroying the VM.

```sh
gcloud compute instances stop tubeforge-dev --project YOUR_PROJECT_ID --zone asia-south1-a
gcloud compute instances start tubeforge-dev --project YOUR_PROJECT_ID --zone asia-south1-a
```

`terraform destroy` deletes the VM and its boot disk; copy required data first. The non-empty bucket is protected from forced deletion, but Terraform state and external backups still require care.
