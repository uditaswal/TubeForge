#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y \
  git python3 python3-venv python3-pip \
  ffmpeg fonts-noto-core fonts-noto-color-emoji fonts-deva \
  curl ca-certificates gnupg rsync

# Install official Google Chrome (.deb) instead of Ubuntu's snap Chromium stub
# so headless Playwright/TubeForge captures work cleanly with --user-data-dir.
if ! command -v google-chrome >/dev/null 2>&1; then
  tmp_deb="$(mktemp /tmp/google-chrome-XXXXXX.deb)"
  curl -fsSL https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb -o "$tmp_deb"
  apt-get install -y "$tmp_deb"
  rm -f "$tmp_deb"
fi

# Provide /usr/bin/chromium for renderers that check that path directly.
if [ ! -e /usr/bin/chromium ] && [ -x /usr/bin/google-chrome ]; then
  ln -sf /usr/bin/google-chrome /usr/bin/chromium
fi
