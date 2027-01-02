"""On the GPU VM: transcribe each voice take with Whisper and score it against the written line. usage: vm_asr.py lines.json AUDIODIR"""
import difflib, json, pathlib, re, sys
import librosa, torch
from transformers import pipeline
lines = json.load(open(sys.argv[1])); folder = pathlib.Path(sys.argv[2])
asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", dtype=torch.float16, device="cuda")
norm = lambda s: re.sub(r"[^\u0900-\u097F ]|[।॥]|\u093C", "", s).strip()
rows = []
for f in sorted(folder.glob("*_l?_*.wav")):
    engine, key, voice, seed = f.stem.split("_")
    audio, _ = librosa.load(f, sr=16000)
    heard = asr({"raw": audio, "sampling_rate": 16000}, generate_kwargs={"language": "hindi", "task": "transcribe"})["text"]
    score = difflib.SequenceMatcher(None, norm(lines[key]["text"]), norm(heard)).ratio()
    rows.append({"file": f.name, "line": key, "score": round(score, 2), "seconds": round(len(audio) / 16000, 2), "heard": heard.strip()})
    print(json.dumps(rows[-1], ensure_ascii=False))
json.dump(rows, open(folder / "asr.json", "w"), ensure_ascii=False, indent=1)
