#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y git python3 python3-venv python3-pip ffmpeg chromium fonts-noto-core fonts-noto-color-emoji fonts-deva curl
