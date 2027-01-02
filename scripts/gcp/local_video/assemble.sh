#!/usr/bin/env bash
# Join three shot clips into one 10 s 1080x1920 file. usage: assemble.sh OUT.mp4 CLIPDIR PREFIX local|veo
# local: dialogue from ../shotaudio over a quiet synthesized room tone, cut to 2.75/3.5/3.75 s. veo: Veo's own sound, full 4 s clips so no line is cut.
set -euo pipefail
out=$1; dir=$2; prefix=$3; mode=$4; audio=${AUDIO:-$(dirname "$dir")/shotaudio}
read -ra secs <<<"${SECS:-2.75 3.5 3.75}"; inputs=(); graph=""; n=0
for i in 1 2 3; do
  clip="$dir/${prefix}_shot$i.mp4"; len=${secs[$((i-1))]}; [ "$mode" = veo ] && len=4
  [ -s "$clip" ] || { echo "missing $clip (skipped)"; continue; }
  inputs+=(-i "$clip"); v=$n; n=$((n+1))
  if [ "$mode" = local ]; then inputs+=(-i "$audio/shot$i.wav"); a=$n; n=$((n+1)); else a=$v; fi
  graph+="[$v:v]trim=0:$len,setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps=24,setsar=1[v$i];"
  graph+="[$a:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:$len,asetpts=PTS-STARTPTS[a$i];"
  concat+="[v$i][a$i]"; count=$((${count:-0}+1))
done
graph+="${concat}concat=n=$count:v=1:a=1[v][dry];anoisesrc=color=brown:r=48000:a=0.012,aformat=channel_layouts=stereo,lowpass=f=600[room];[dry][room]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89[a]"
ffmpeg -v error -y "${inputs[@]}" -filter_complex "$graph" -map "[v]" -map "[a]" -c:v libx264 -crf 17 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k "$out"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$out"
