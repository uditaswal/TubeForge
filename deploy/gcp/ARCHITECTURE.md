# GCP architecture and Terraform

Checked 25 Dec 2026 against project `tubeforge-prod-2026` (`terraform plan`: no changes). Setup steps and job commands: [README.md](README.md). GPU: [GPU.md](GPU.md).

```mermaid
flowchart LR
  subgraph home["Home server (dashboard, SQLite, gcloud, Terraform)"]
    cli["scripts/gcp/client.py"]
    veo["scripts/series/make_veo_clips.py"]
  end
  subgraph gcp["Google Cloud, asia-south1"]
    iap["IAP tunnel (SSH only)"]
    vm["VM tubeforge-dev<br/>n2-standard-8, 100 GB<br/>longform_job.py"]
    gcs[("Private bucket")]
  end
  vertex["Vertex AI Veo (us-central1)"]
  tts["Cloud Text-to-Speech"]
  cli --> iap --> vm
  vm -->|finished bundle| gcs
  vm -->|GOOGLE_TTS_API_KEY| tts
  cli -->|scp download| vm
  veo -->|API key| vertex
```

Veo does not use the VM or Terraform: it is an API call from the home server.

## What Terraform manages (`terraform/`)

| Resource | Purpose |
|---|---|
| APIs: compute, iam, iap, storage, texttospeech | Enabled, never disabled on destroy |
| `tubeforge-dev` VM | CPU renderer, Debian 13, OS Login, project SSH keys blocked |
| Service account `tubeforge-dev-vm` | Object access on the one bucket only |
| Storage bucket | Public access prevented, uniform access, not force-destroyed |
| Firewall: allow IAP SSH; deny other SSH and RDP | Applies to the VM's network tag only |
| Budget alerts | Only when `billing_account_id` is set; **currently not set** |

Not managed by Terraform: user IAM grants, API keys, `tubeforge-svc-acc`, quotas, Vertex AI, the default VPC and its open `default-allow-ssh`/`rdp` rules.

## Everyday commands

```bash
cd deploy/gcp/terraform && terraform plan
```

Run `terraform apply` only after reading the plan. `terraform destroy` deletes the VM and its disk.

## Cost: measured, 23-25 Dec 2026

Hourly CPU averages from Cloud Monitoring for the one run so far (about 31 hours): **29 of 32 hourly samples were under 5% CPU**; the render work was about 3 hours. The operator reports about 1,200 spent (not checked against billing). Most of it paid for an idle VM.

Rules:
1. Render locally when the home server can do it.
2. Start the VM only for a job, and use `download --wait --stop-after-job`.
3. `--stop-after-job` does not stop a VM whose job failed: run `client.py stop` yourself.
4. A stopped VM still bills its disk and the bucket.

A hard limit is **not yet in Terraform**. This block in `google_compute_instance.dev` would stop the VM after 4 hours ([Google docs](https://docs.cloud.google.com/compute/docs/instances/limit-vm-runtime)):

```hcl
scheduling {
  max_run_duration { seconds = 14400 }
  instance_termination_action = "STOP"
}
```

## Open risks
- Terraform state is local only, in this checkout. Removing the folder loses it; move it to a versioned bucket.
- `tubeforge-svc-acc` holds `roles/admin` and the Vertex API key `key_2_ai` acts as it. `roles/aiplatform.user` is already granted, so `admin` should be removed.
