"""On the GPU VM: Hindi takes from two local voice models. usage: vm_tts.py veena|chatterbox lines.json OUTDIR"""
import json, sys, time, pathlib
import torch, soundfile as sf
engine, lines, out = sys.argv[1], json.load(open(sys.argv[2])), pathlib.Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
VOICES = {"her": ["kavya", "maitri"], "him": ["agastya", "vinaya"]}
REF = {"her": "मुझे तुमसे कुछ कहना था। कई दिनों से सोच रही हूँ, पर कह नहीं पाई। आज सुन लो, फिर जो ठीक लगे वही करना।",
       "him": "मुझे तुमसे कुछ कहना था। कई दिनों से सोच रहा हूँ, पर कह नहीं पाया। आज सुन लो, फिर जो ठीक लगे वही करना।"}
start = time.time()
if engine == "veena":
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from snac import SNAC
    tok = AutoTokenizer.from_pretrained("maya-research/Veena", trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained("maya-research/Veena", dtype=torch.bfloat16, trust_remote_code=True).to("cuda").eval()
    snac = SNAC.from_pretrained("hubertsiuzdak/snac_24khz").eval().cuda()
    def say(text, speaker, seed):
        torch.manual_seed(seed)
        ids = [128259, *tok.encode(f"<spk_{speaker}> {text}", add_special_tokens=False), 128260, 128261, 128257]
        x = torch.tensor([ids], device="cuda")
        y = model.generate(x, attention_mask=torch.ones_like(x), max_new_tokens=min(int(len(text) * 1.3) * 7 + 21, 900), do_sample=True,
                           temperature=0.4, top_p=0.9, repetition_penalty=1.05, pad_token_id=128258, eos_token_id=[128258, 128262])
        t = [v - 128266 for v in y[0][len(ids):].tolist() if 128266 <= v < 128266 + 7 * 4096]
        c = [[], [], []]
        for i in range(0, len(t) - len(t) % 7, 7):
            f = t[i:i + 7]
            c[0].append(f[0]); c[1] += [f[1] - 4096, f[4] - 4 * 4096]
            c[2] += [f[2] - 2 * 4096, f[3] - 3 * 4096, f[5] - 5 * 4096, f[6] - 6 * 4096]
        codes = [torch.tensor(v, device="cuda").clamp(0, 4095).unsqueeze(0) for v in c]
        with torch.inference_mode():
            return snac.decode(codes).squeeze().cpu().numpy(), 24000
    for who, voices in VOICES.items():
        for v in voices:
            a, sr = say(REF[who], v, 1); sf.write(out / f"ref_{who}_{v}.wav", a, sr)
    for key, line in lines.items():
        for v in VOICES[line["who"]]:
            for seed in (1, 2):
                a, sr = say(line["text"], v, seed); sf.write(out / f"veena_{key}_{v}_s{seed}.wav", a, sr)
                print(key, v, seed, round(len(a) / sr, 2), "s", flush=True)
else:
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
    for key, line in lines.items():
        who = line["who"]
        for v in VOICES[who]:
            for seed in (1, 2):
                torch.manual_seed(seed)
                w = model.generate(line["text"], language_id="hi", audio_prompt_path=str(out / f"ref_{who}_{v}.wav"), exaggeration=0.7, cfg_weight=0.4)
                sf.write(out / f"chatter_{key}_{v}_s{seed}.wav", w.squeeze().cpu().numpy(), model.sr)
                print(key, v, seed, round(w.shape[-1] / model.sr, 2), "s", flush=True)
print("seconds", round(time.time() - start), "peak GB", round(torch.cuda.max_memory_allocated() / 1e9, 1))
