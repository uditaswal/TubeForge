# GPU on GCP: when, what it costs, how to enable

**Status: VERIFIED for one image-to-video test clip (26 Dec 2026 IST).** One Wan 2.2 TI2V-5B clip was generated on a Spot L4 and compared by sampled frames with the Veo clip from the same start frame and prompt. The VM `tubeforge-gpu-test` and its disk have since been removed (checked 26 Dec 2026).

## Do you need it?

| Work | Use | GPU? |
|---|---|---|
| Long-form tech, Kahani, Shorts (Chromium + FFmpeg) | Home server, or the CPU VM when too slow | No |
| Narration | Google Chirp | No |
| Mahabharata hero clips | Veo API | No |
| Many AI video clips from an open model, or control over the model | GPU VM | Yes |

The home server (i3-5005U, 3.75 GB RAM, Intel graphics) cannot run AI video models.

## Numbers

| Option | Price (third-party, check before spending) | One 5 s clip |
|---|---|---|
| `g2-standard-8` (L4, 24 GB) on demand | [about $0.89/h](https://sparecores.com/server/gcp/g2-standard-8) | about $0.15-0.37 |
| Same, Spot | [about $0.45/h](https://www.devzero.io/instances/gcp/g2-standard-8) | about $0.08-0.19 |
| Veo 3.1 Lite 1080p | [about $0.08/s](https://replicate.com/google/veo-3.1-lite/readme) | about $0.40 |

- The clip costs in the table were estimated before the pilot at 10-25 minutes per clip; the pilot measured 26 minutes.
- The only published figure: [Wan 2.2 TI2V-5B](https://github.com/Wan-Video/Wan2.2) (Apache 2.0, 24 GB minimum) makes a 5 s 720p clip in under 9 minutes on an RTX 4090, which is faster than an L4.
- Setup, model download, idle time, disk and rejected clips are extra. A T4 (16 GB) is below the model's stated minimum.

**Decision:** Mahabharata uses Veo. Consider a GPU only for a planned batch (dozens of clips), after a 2-hour Spot pilot records real minutes per clip and the quality is accepted next to Veo.

## Measured pilot (one clip)

`g2-standard-8` Spot, diffusers `WanImageToVideoPipeline` with CPU offload, 704x1280, 121 frames at 24 fps, 50 steps, seed 42.

| Step | Time |
|---|---|
| Python packages | 3 min 14 s |
| Weights download (32 GB cache) | 3 min 28 s |
| Model load | 55 s |
| Generation (denoise 21 min 19 s, then decode) | 26 min 13 s |
| VM running, create to stopped | about 38 min |

Peak GPU memory 17.2 GiB. The clip was not watched in motion. In sampled frames hands, faces and costumes held up; it did not show the requested camera push-in, golden petals or bow, which the Veo clip did.

Estimated cost (third-party rate, billing not checked): about $0.20 per clip of GPU time against about $0.32 for a 4 s Veo Lite clip, at lower resolution. The 100 GB disk is about $12 a month, so keeping such a disk only pays off above roughly 90 clips a month. Scripts and output are in `data/hosted/gpu-test/` of the main checkout (not in git). The VM no longer exists, so another test means creating one again.

## Enable it

1. Console > Billing. If the account is a **free trial**, upgrade it: [trials cannot add GPUs](https://docs.cloud.google.com/free). After upgrading, spend beyond the credit is charged to you.
2. Console > Billing > Budgets & alerts: create a budget. It alerts; it does not stop spending.
3. Console > IAM & Admin > Quotas: request **GPUs (all regions) = 1**. `NVIDIA L4 GPUs` and its preemptible quota in `asia-south1` are already 1. Wait for the approval email.
4. Create the VM (Spot, stops itself after 2 hours, IAP-only SSH through the existing tag):

```bash
gcloud compute instances create tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-a \
  --machine-type g2-standard-8 --provisioning-model SPOT --instance-termination-action STOP \
  --max-run-duration 2h --maintenance-policy TERMINATE \
  --image-project deeplearning-platform-release --image-family common-cu129-ubuntu-2404-nvidia-580 \
  --boot-disk-size 200GB --boot-disk-type pd-balanced --metadata install-nvidia-driver=True \
  --tags tubeforge-dev-iap-ssh --no-service-account --no-scopes
```

5. Check the GPU:

```bash
gcloud compute ssh tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-a --tunnel-through-iap --command nvidia-smi
```

6. When finished, delete it so the 200 GB disk stops billing:

```bash
gcloud compute instances delete tubeforge-gpu --project tubeforge-prod-2026 --zone asia-south1-a
```
