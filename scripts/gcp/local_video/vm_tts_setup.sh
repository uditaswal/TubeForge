#!/usr/bin/env bash
# On the GPU VM: a small venv on top of ComfyUI's torch, for the two local Hindi voices.
set -euo pipefail
V=$HOME/aivid/tts; BASE=$HOME/wan/venv/lib/python3.12/site-packages
[ -d "$V" ] || python3 -m venv "$V"
SP=$("$V/bin/python" -c 'import site;print(site.getsitepackages()[0])'); echo "$BASE" > "$SP/zz_base.pth"
"$V/bin/pip" -q install snac soundfile bitsandbytes accelerate librosa conformer s3tokenizer resemble-perth omegaconf pyloudnorm diffusers safetensors
"$V/bin/pip" -q install --no-deps chatterbox-tts
"$V/bin/python" -c 'import torch,transformers;print(torch.__version__,transformers.__version__)'
from=$( "$V/bin/python" -c 'from chatterbox.mtl_tts import ChatterboxMultilingualTTS;print("chatterbox ok")' 2>&1 | tail -3 ); echo "$from"
echo TTS_READY
