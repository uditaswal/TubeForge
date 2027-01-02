"""On the GPU VM: one talking shot through a local ComfyUI, following the official templates.
usage: vm_comfy.py s2v|ltx SHOT TAG [--width W --height H --steps N --seconds S --seed N]
Reads ~/aivid/shots.json, stills/<still>.png and shotaudio/SHOT.wav. Writes out/TAG.mp4 and appends out/timing.jsonl."""
import argparse, json, math, shutil, subprocess, time, urllib.request, uuid
from pathlib import Path

A = argparse.ArgumentParser()
A.add_argument("model", choices=["s2v", "ltx"]); A.add_argument("shot"); A.add_argument("tag")
A.add_argument("--width", type=int); A.add_argument("--height", type=int); A.add_argument("--steps", type=int, default=20)
A.add_argument("--seconds", type=float); A.add_argument("--seed", type=int); A.add_argument("--audio")
A.add_argument("--still", help="stills/NAME.png instead of the shot's own"); A.add_argument("--prompt", help="instead of the shot's own")
a = A.parse_args()
H = Path.home(); W = H / "aivid"; COMFY = H / "ComfyUI"
cfg = json.loads((W / "shots.json").read_text())[a.shot]
seconds = a.seconds or cfg["seconds"]; seed = a.seed or cfg["seed"]
still = a.still or {"shot1": "wide", "shot2": "her", "shot3": "him"}[a.shot]
if a.prompt: cfg["prompt"] = a.prompt
(COMFY / "input").mkdir(exist_ok=True)
shutil.copy(W / "stills" / f"{still}.png", COMFY / "input" / f"{still}.png")
wav = f"{a.tag}.wav" if a.audio else f"{a.shot}.wav"
shutil.copy(W / (a.audio or f"shotaudio/{a.shot}.wav"), COMFY / "input" / wav)

g = {}
def n(kind, **inputs):
    key = str(len(g) + 1); g[key] = {"class_type": kind, "inputs": inputs}; return key
def o(key, slot=0): return [key, slot]

if a.model == "s2v":
    width, height, fps = a.width or 720, a.height or 1280, 16
    length = math.ceil((seconds * fps - 1) / 4) * 4 + 1
    neg = "色调艳丽，过曝，静态，细节模糊不清，字幕，画面静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，手指融合，杂乱的背景, glasses disappearing, face changing"
    unet = n("UNETLoader", unet_name="wan2.2_s2v_14B_fp8_scaled.safetensors", weight_dtype="default")
    clip = n("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default")
    vae = n("VAELoader", vae_name="wan_2.1_vae.safetensors")
    enc = n("AudioEncoderLoader", audio_encoder_name="wav2vec2_large_english_fp16.safetensors")
    aud = n("LoadAudio", audio=wav)
    feat = n("AudioEncoderEncode", audio_encoder=o(enc), audio=o(aud))
    img = n("LoadImage", image=f"{still}.png")
    pos = n("CLIPTextEncode", text=cfg["prompt"], clip=o(clip)); negn = n("CLIPTextEncode", text=neg, clip=o(clip))
    model = n("ModelSamplingSD3", model=o(unet), shift=8)
    s2v = n("WanSoundImageToVideo", positive=o(pos), negative=o(negn), vae=o(vae), width=width, height=height, length=length,
            batch_size=1, audio_encoder_output=o(feat), ref_image=o(img))
    ks = n("KSampler", model=o(model), seed=seed, steps=a.steps, cfg=6.0, sampler_name="uni_pc", scheduler="simple",
           positive=o(s2v, 0), negative=o(s2v, 1), latent_image=o(s2v, 2), denoise=1.0)
    first = n("LatentCut", samples=o(ks), dim="t", index=0, amount=1)
    joined = n("LatentConcat", samples1=o(first), samples2=o(ks), dim="t")
    dec = n("VAEDecode", samples=o(joined), vae=o(vae))
    frames = n("ImageFromBatch", image=o(dec), batch_index=3, length=4096)
    video = n("CreateVideo", images=o(frames), fps=fps, audio=o(aud))
else:
    width, height, fps = a.width or 1088, a.height or 1920, 24
    length = math.ceil((seconds * fps - 1) / 8) * 8 + 1
    ckpt = "ltx-2.3-22b-dev-fp8.safetensors"
    base = n("CheckpointLoaderSimple", ckpt_name=ckpt)
    avae = n("LTXVAudioVAELoader", ckpt_name=ckpt)
    clip = n("LTXAVTextEncoderLoader", text_encoder="gemma_3_12B_it_fp4_mixed.safetensors", ckpt_name=ckpt, device="default")
    model = n("LoraLoaderModelOnly", model=o(base), lora_name="ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors", strength_model=0.5)
    pos = n("CLIPTextEncode", text=cfg["prompt"], clip=o(clip)); zero = n("ConditioningZeroOut", conditioning=o(pos))
    cond = n("LTXVConditioning", positive=o(pos), negative=o(zero), frame_rate=float(fps))
    img = n("LoadImage", image=f"{still}.png")
    big = n("ImageScale", image=o(img), upscale_method="lanczos", width=width, height=height, crop="center")
    pre = n("LTXVPreprocess", image=o(big), img_compression=18)
    empty = n("EmptyLTXVLatentVideo", width=width // 2, height=height // 2, length=length, batch_size=1)
    i1 = n("LTXVImgToVideoInplace", vae=o(base, 2), image=o(pre), latent=o(empty), strength=0.7, bypass=False)
    aud = n("LoadAudio", audio=wav)
    trim = n("TrimAudioDuration", audio=o(aud), start_index=0.0, duration=float(length / fps))
    alat = n("LTXVAudioVAEEncode", audio=o(trim), audio_vae=o(avae))
    mask = n("SolidMask", value=0.0, width=1024, height=1024)
    amask = n("SetLatentNoiseMask", samples=o(alat), mask=o(mask))
    av1 = n("LTXVConcatAVLatent", video_latent=o(i1), audio_latent=o(amask))
    g1 = n("CFGGuider", model=o(model), positive=o(cond, 0), negative=o(cond, 1), cfg=1.0)
    s1 = n("SamplerCustomAdvanced", noise=o(n("RandomNoise", noise_seed=seed)), guider=o(g1), sampler=o(n("KSamplerSelect", sampler_name="euler")),
           sigmas=o(n("ManualSigmas", sigmas="1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0")), latent_image=o(av1))
    sep = n("LTXVSeparateAVLatent", av_latent=o(s1))
    upm = n("LatentUpscaleModelLoader", model_name="ltx-2.3-spatial-upscaler-x2-1.1.safetensors")
    up = n("LTXVLatentUpsampler", samples=o(sep, 0), upscale_model=o(upm), vae=o(base, 2))
    i2 = n("LTXVImgToVideoInplace", vae=o(base, 2), image=o(pre), latent=o(up), strength=1.0, bypass=False)
    crop = n("LTXVCropGuides", positive=o(cond, 0), negative=o(cond, 1), latent=o(sep, 0))
    av2 = n("LTXVConcatAVLatent", video_latent=o(i2), audio_latent=o(sep, 1))
    g2 = n("CFGGuider", model=o(model), positive=o(crop, 0), negative=o(crop, 1), cfg=1.0)
    s2 = n("SamplerCustomAdvanced", noise=o(n("RandomNoise", noise_seed=seed + 1)), guider=o(g2), sampler=o(n("KSamplerSelect", sampler_name="euler")),
           sigmas=o(n("ManualSigmas", sigmas="0.85, 0.7250, 0.4219, 0.0")), latent_image=o(av2))
    sep2 = n("LTXVSeparateAVLatent", av_latent=o(s2))
    frames = n("VAEDecodeTiled", samples=o(sep2, 0), vae=o(base, 2), tile_size=768, overlap=64, temporal_size=4096, temporal_overlap=4)
    video = n("CreateVideo", images=o(frames), fps=float(fps), audio=o(aud))
n("SaveVideo", video=o(video), filename_prefix=f"aivid/{a.tag}", format="auto", codec="auto")

(W / "keepalive").parent.mkdir(exist_ok=True); Path("/tmp/keepalive").touch()
def api(path, data=None):
    req = urllib.request.Request("http://127.0.0.1:8188" + path, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))
start = time.time()
try:
    pid = api("/prompt", {"prompt": g, "client_id": uuid.uuid4().hex})["prompt_id"]
except urllib.error.HTTPError as e:
    raise SystemExit(e.read().decode()[:3000])
peak = 0
while True:
    time.sleep(10); Path("/tmp/keepalive").touch()
    mem = int(subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]).split()[0]); peak = max(peak, mem)
    h = api(f"/history/{pid}")
    if pid in h: break
st = h[pid]["status"]
if st.get("status_str") != "success":
    raise SystemExit(json.dumps(st)[-3000:])
files = [f for v in h[pid]["outputs"].values() for key in v.values() if isinstance(key, list) for f in key if isinstance(f, dict) and "filename" in f]
(W / "out").mkdir(exist_ok=True)
shutil.copy(COMFY / "output" / files[0]["subfolder"] / files[0]["filename"], W / "out" / f"{a.tag}.mp4")
rec = {"tag": a.tag, "model": a.model, "shot": a.shot, "width": width, "height": height, "frames": length, "fps": fps,
       "steps": a.steps if a.model == "s2v" else "8+3 distilled", "seed": seed, "seconds_wall": round(time.time() - start), "peak_vram_mib": peak}
with open(W / "out" / "timing.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
print(json.dumps(rec))
