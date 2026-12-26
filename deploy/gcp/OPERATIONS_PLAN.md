# GCP predeployment review and operating plan

> Written before deployment. For what exists now, read [ARCHITECTURE.md](ARCHITECTURE.md).

Status: **IMPLEMENTED** planning; quota, estimates and deployment **NOT VERIFIED**. The local GCP worktree is behind `dev`; reconcile it after the active video work is complete. The active project is `tubeforge-prod-2026`, billing is linked, and the operator reports that a budget is set. Credit balance, expiry and service eligibility still need verification.

## 1. Prerequisites to resolve

- GCP project ID and linked billing account; currency; exact credit balance, expiration and service eligibility, especially Compute Engine, GPU, Spot, storage, networking and Text-to-Speech. The operator reports approximately ₹28,000 and 60 days; neither is independently verified. Do not paste service-account JSON, API keys or tokens into chat or Git.
- `gcloud` and Terraform are installed. Google Cloud CLI and Application Default Credentials are configured locally; the ADC quota project is `tubeforge-prod-2026`. Do not print or commit credentials.
- With access, inspect project billing linkage, enabled APIs, service-account permissions, OS Login, IAP tunneling permissions, the selected VPC and all higher-priority firewall rules. Verify availability and quota for the selected CPU instance in its zone, plus any chosen GPU/Spot quota and capacity. GPU availability differs by zone and can still be unavailable despite quota.
- Choose a billing currency and a real alert amount. Terraform budget is optional; alerts reset monthly by default and are not a hard cap, nor a 60-day credit-expiry budget. Confirm the alert recipient and whether the budget uses gross costs or net credits for the specific objective. Google offers spend caps only for eligible services; enforcement may lag and overages can be billed.

## 2. Recommended phases

1. **Development and CPU render pilot:** standard VM, e.g. 8 vCPU/32 GiB `n2-standard-8`, 100 GB disk. IAP SSH and OS Login; private dashboard accessed by a secured tunnel. Manually start/stop initially; bootstrap and copy or clone the approved revision, then set up agents and authenticate through their official flows. Do not copy local credential stores, .env, SSH keys or database by default. Dataset/model/music migration is a separately reviewed, licensed transfer.
2. **One bounded existing video pilot:** explicit cost/paid-call approval; Chirp credentials configured separately, no silent local voice substitution. Record elapsed time, CPU/RAM and actual SKU usage. Inspect real frames, audio and existing QA before declaring it verified. No automatic publishing.
3. **Elastic workers and GPU experiments:** keep orchestration and persistent data separate from ephemeral workers; add durable queue, leases, idempotency, checkpoints and fenced artifact promotion before Spot. Choose a model, license, VRAM, zone and measured requirements before selecting GPU. A GPU does not automatically accelerate CPU Chromium/FFmpeg paths.
4. **Series notification automation:** see `NOTIFICATION_AUTOMATION.md`; requires its own implementation and verification. A VM that is stopped cannot deliver notifications or advance timers without an always-available external controller. Do not promise unattended scheduling until that controller exists.

## 3. Budget worksheet

Use the actual rate from the Cloud Pricing Calculator or billing price list for the selected project, region and currency. Confirm taxes, currency conversion, service-specific credits, time and any discounts before deciding.

- `VM = hourly CPU machine rate × running hours` (plus GPU rate if a GPU VM requires a separate charge).
- `Disk = disk GB × monthly per-GB rate × months`, including stopped periods.
- Add external IP, GCS storage/operations, outbound network, Chirp, logging, API calls, artifact retention and taxes as applicable. Some products have free allowances or bundled pricing; confirm instead of assuming.
- Example allocation, **not a quote or agreed cap**: ₹28,000 − ₹5,000 reserve = ₹23,000 operational pool; across 60 days this averages ₹383/day. Actual costs, credits and eligible services are unknown; don't treat this as a daily spend limit. Start with a smaller approved pilot allocation and alert thresholds well below the available credit.
- Compare 4, 8 and 24 running hours/day for 60 days (240, 480, 1,440 VM hours) by multiplying each by the actual hourly rate; add other components above. Continuous operation may use a large fraction of the credits. Set project and account alerts and check billing frequently.

## 4. Cost and safety controls

- Budget email alerts alone are not a stop switch. Set alerts; explicitly stop VMs when idle; consider reviewed schedules with safeguards for active renders. Do not assume in-guest shutdown or preemption guarantees timely work preservation. Set job-level caps and concurrency separately from cloud billing alerts.
- Do not publish or use paid AI calls without the required explicit authorization. Existing IAM roles/network rules can override template assumptions: inspect a Terraform plan and the VPC before apply. No apply, API enablement, billing modification or resource creation has been performed.
- Current Terraform creates a standard VM with an external IP by default and IAP-focused SSH firewall rules, plus a bucket. Other pre-existing higher-priority firewall rules may allow access. Non-SSH ingress also needs review; OS Login and IAP user IAM grants remain manual. Bucket and persistent disk continue costing money after VM stop. No automatic stop, data backup, 60-day timer, worker queue, GPU, scheduler or notification system is implemented.

## Official references

- Google VM prices: https://cloud.google.com/products/compute/pricing/general-purpose
- Google GPU zones: https://docs.cloud.google.com/compute/docs/regions-zones/gpu-regions-zones
- Budget alerts and their limits: https://docs.cloud.google.com/billing/docs/how-to/budgets
- Spend cap eligibility and limitations: https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps
- Spot VM interruptions and persistent disk charges: https://docs.cloud.google.com/compute/docs/instances/spot
