#!/usr/bin/env bash
# On the GPU VM: fetch model files into ComfyUI. Resumable. usage: vm_download.sh s2v|ltx
set -uo pipefail
M=$HOME/ComfyUI/models; HF=https://huggingface.co
get() { # dir repo path
  mkdir -p "$M/$1"; local f="$M/$1/$(basename "$3")"
  [ -f "$f.ok" ] && return 0
  [ -L "$f" ] && [ -e "$f" ] && return 0
  rm -f "$([ -L "$f" ] && echo "$f")"
  curl -fL --retry 8 --retry-delay 5 -C - -s -o "$f" "$HF/$2/resolve/main/$3" && touch "$f.ok" && echo "ok $f" || echo "FAIL $f"
}
if [ "$1" = s2v ]; then
get diffusion_models Comfy-Org/Wan_2.2_ComfyUI_Repackaged split_files/diffusion_models/wan2.2_s2v_14B_fp8_scaled.safetensors &
get audio_encoders Comfy-Org/Wan_2.2_ComfyUI_Repackaged split_files/audio_encoders/wav2vec2_large_english_fp16.safetensors &
get text_encoders Comfy-Org/Wan_2.1_ComfyUI_repackaged split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors &
get vae Comfy-Org/Wan_2.2_ComfyUI_Repackaged split_files/vae/wan_2.1_vae.safetensors &
wait
elif [ "$1" = ltx ]; then
get checkpoints Lightricks/LTX-2.3-fp8 ltx-2.3-22b-dev-fp8.safetensors &
get text_encoders Comfy-Org/ltx-2 split_files/text_encoders/gemma_3_12B_it_fp4_mixed.safetensors &
get loras Comfy-Org/ltx-2.3 split_files/loras/ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors &
get latent_upscale_models Lightricks/LTX-2.3 ltx-2.3-spatial-upscaler-x2-1.1.safetensors &
wait
fi
echo "DOWNLOADS_DONE $1"
