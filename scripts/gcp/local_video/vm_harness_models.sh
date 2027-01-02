#!/usr/bin/env bash
# On the GPU VM: fetch the image and video models for the harness into ComfyUI (resumable). Chat models come through Ollama.
set -uo pipefail
M=$HOME/ComfyUI/models
hf=https://huggingface.co
get() { # get REPO PATH_IN_REPO DIR
  local out="$M/$3/$(basename "$2")"
  mkdir -p "$M/$3"
  [ -e "$out.ok" ] && return 0
  echo "$(date -u +%T) start $(basename "$2")"
  for _ in 1 2 3 4 5; do
    touch /tmp/keepalive
    curl -fsSL -C - --retry 5 -o "$out" "$hf/$1/resolve/main/$2" && { touch "$out.ok"; echo "$(date -u +%T) done $(basename "$2") $(stat -c %s "$out")"; return 0; }
    sleep 10
  done
  echo "FAILED $2"
}
get silveroxides/Chroma1-HD-fp8-scaled Chroma1-HD-fp8mixed-final.safetensors diffusion_models
get comfyanonymous/flux_text_encoders t5xxl_fp8_e4m3fn_scaled.safetensors text_encoders
get Comfy-Org/Lumina_Image_2.0_Repackaged split_files/vae/ae.safetensors vae
get Comfy-Org/Qwen-Image_ComfyUI split_files/diffusion_models/qwen_image_2512_fp8_e4m3fn.safetensors diffusion_models
get Comfy-Org/Qwen-Image_ComfyUI split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors text_encoders
get Comfy-Org/Qwen-Image_ComfyUI split_files/vae/qwen_image_vae.safetensors vae
for f in high low; do
  get Comfy-Org/Wan_2.2_ComfyUI_Repackaged split_files/diffusion_models/wan2.2_i2v_${f}_noise_14B_fp8_scaled.safetensors diffusion_models
  get Comfy-Org/Wan_2.2_ComfyUI_Repackaged split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_${f}_noise.safetensors loras
done
echo MODELS_DONE
