import json, sys, wave
from pathlib import Path
import numpy as np
sys.path.insert(0, "src")
from tubeforge.media import voice
root = Path("/home/uditaswal/docker/projects/tubeforge/Youtube_Video_Producer")
tts = voice.kokoro_tts(root/"models/kokoro-v1.0.int8.onnx", root/"models/voices-v1.0.bin", speed=1.05, lang="hi")
lines = [
 "मार्क्स का स्ट्रेस तुम्हारी प्रेप खा रहा है, और गीता का एक श्लोक रास्ता दिखाता है।",
 "महाभारत में श्री कृष्ण अर्जुन को कर्म समझाते हैं। अपने काम पर तुम्हारा हक है।",
 "फल मतलब रिज़ल्ट। श्लोक कहता है, सिर्फ़ रिज़ल्ट के लिए काम मत करो।",
 "और ये रहा प्लॉट ट्विस्ट। रिज़ल्ट पक्का नहीं, फिर भी अपना काम मत छोड़ो।",
 "मान लो मार्क्स का स्ट्रेस है। रैंक प्रेडिक्ट करते रहने से अच्छा, एक मॉक क्वेश्चन सॉल्व करो।",
 "कल का रिज़ल्ट अभी लॉक नहीं होगा। आज का प्लान हो सकता है। अगला स्टेप लिखो।",
]
out=[]; gap=0.35
for i,t in enumerate(lines):
    s,r = tts(t,"hm_omega"); out.append((s,r)); print(i, round(len(s)/r,2), flush=True)
rate = out[0][1]; parts=[]; starts=[]; pos=0.0
for s,_ in out:
    starts.append(round(pos,2)); parts.append(s); parts.append(np.zeros(int(gap*rate),dtype=np.float32)); pos += len(s)/rate+gap
v=np.concatenate(parts)
np.save("/home/uditaswal/tmp/gita/voice.npy", v); json.dump({"rate":rate,"starts":starts,"dur":len(v)/rate}, open("/home/uditaswal/tmp/gita/voice.json","w"))
print("total", round(len(v)/rate,1), starts)
