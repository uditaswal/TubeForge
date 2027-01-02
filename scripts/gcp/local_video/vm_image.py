"""On the GPU VM: one still through ComfyUI. usage: vm_image.py chroma|qwen|qwen_edit TAG PROMPT_FILE [ref.png ...]
Writes out/TAG.png and appends out/image_timing.jsonl."""
import json, shutil, subprocess, sys, time, urllib.error, urllib.request, uuid
from pathlib import Path

kind, tag, prompt_file, *refs = sys.argv[1:]
H = Path.home(); W = H / "aivid"; COMFY = H / "ComfyUI"
text = Path(prompt_file).read_text().strip()
WIDTH, HEIGHT, SEED = 928, 1664, 7
g = {}
def n(cls, **inputs):
    key = str(len(g) + 1); g[key] = {"class_type": cls, "inputs": inputs}; return key
def o(key, slot=0): return [key, slot]

latent = n("EmptySD3LatentImage", width=WIDTH, height=HEIGHT, batch_size=1)
if kind == "chroma":
    unet = n("UNETLoader", unet_name="Chroma1-HD-fp8mixed-final.safetensors", weight_dtype="default")
    clip = n("CLIPLoader", clip_name="t5xxl_fp8_e4m3fn_scaled.safetensors", type="chroma", device="default")
    vae = n("VAELoader", vae_name="ae.safetensors")
    pos = n("CLIPTextEncode", text=text, clip=o(clip)); neg = n("CLIPTextEncode", text="low quality, blurry, deformed hands", clip=o(clip))
    model, steps, cfg, sched = o(unet), 30, 3.8, "beta"
else:
    unet = n("UNETLoader", unet_name="qwen_image_2512_fp8_e4m3fn.safetensors" if kind == "qwen" else "qwen_image_edit_2511_fp8mixed.safetensors", weight_dtype="default")
    clip = n("CLIPLoader", clip_name="qwen_2.5_vl_7b_fp8_scaled.safetensors", type="qwen_image", device="default")
    vae = n("VAELoader", vae_name="qwen_image_vae.safetensors")
    shifted = n("ModelSamplingAuraFlow", model=o(unet), shift=3.1)
    model, steps, cfg, sched = o(shifted), 40, 4.0, "simple"
    if kind == "qwen":
        pos = n("CLIPTextEncode", text=text, clip=o(clip)); neg = n("CLIPTextEncode", text=" ", clip=o(clip))
    else:
        (COMFY / "input").mkdir(exist_ok=True)
        images = {}
        for i, ref in enumerate(refs[:3], 1):
            shutil.copy(ref, COMFY / "input" / f"{tag}_ref{i}.png")
            load = n("LoadImage", image=f"{tag}_ref{i}.png")
            images[f"image{i}"] = o(n("ImageScaleToTotalPixels", image=o(load), upscale_method="lanczos", megapixels=1.0, resolution_steps=1))
        enc_pos = n("TextEncodeQwenImageEditPlus", clip=o(clip), vae=o(vae), prompt=text, **images)
        enc_neg = n("TextEncodeQwenImageEditPlus", clip=o(clip), vae=o(vae), prompt=" ", **images)
        pos = n("FluxKontextMultiReferenceLatentMethod", conditioning=o(enc_pos), reference_latents_method="index_timestep_zero")
        neg = n("FluxKontextMultiReferenceLatentMethod", conditioning=o(enc_neg), reference_latents_method="index_timestep_zero")
        model = o(n("CFGNorm", model=model, strength=1.0))
ks = n("KSampler", model=model, seed=SEED, steps=steps, cfg=cfg, sampler_name="euler", scheduler=sched,
       positive=o(pos), negative=o(neg), latent_image=o(latent), denoise=1.0)
n("SaveImage", images=o(n("VAEDecode", samples=o(ks), vae=o(vae))), filename_prefix=f"aivid/{tag}")

def api(path, data=None):
    req = urllib.request.Request("http://127.0.0.1:8188" + path, data=json.dumps(data).encode() if data else None, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))
start = time.time()
try:
    pid = api("/prompt", {"prompt": g, "client_id": uuid.uuid4().hex})["prompt_id"]
except urllib.error.HTTPError as error:
    raise SystemExit(error.read().decode()[:2000])
peak = 0
while True:
    time.sleep(5); Path("/tmp/keepalive").touch()
    peak = max(peak, int(subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]).split()[0]))
    history = api(f"/history/{pid}")
    if pid in history: break
status = history[pid]["status"]
if status.get("status_str") != "success":
    raise SystemExit(json.dumps(status)[-2000:])
image = next(f for v in history[pid]["outputs"].values() for f in v.get("images", []))
(W / "out").mkdir(exist_ok=True)
shutil.copy(COMFY / "output" / image["subfolder"] / image["filename"], W / "out" / f"{tag}.png")
record = {"tag": tag, "model": kind, "size": [WIDTH, HEIGHT], "steps": steps, "seconds_wall": round(time.time() - start), "peak_vram_mib": peak}
with open(W / "out" / "image_timing.jsonl", "a") as handle: handle.write(json.dumps(record) + "\n")
print(json.dumps(record))
