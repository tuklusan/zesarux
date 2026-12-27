#!/bin/bash
# Fresh Linux machine -> zx node. Usage: install-node.sh a|b
set -euo pipefail
ROLE=${1:?usage: install-node.sh a|b}
sudo apt-get update -qq
sudo apt-get install -y -qq pulseaudio libpulse0 libsndfile1 python3 curl git
# Tailscale (skip if present)
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
# Node software from repo main
[ -d /opt/zesarux ] || sudo git clone --depth 1 https://github.com/tuklusan/zesarux /opt/zesarux
cd /opt/zesarux/zx-lab
# Patched ZEsarUX: prebuilt beta amd64; on ARM build from source instead (see construction doc)
if [ "$(uname -m)" = x86_64 ]; then
  curl -sL -o /tmp/zx.tar.gz https://github.com/tuklusan/zesarux/releases/download/beta-1.0.0/zesarux-beta-1.0.0-linux-amd64.tar.gz
  mkdir -p /tmp/zx && tar xzf /tmp/zx.tar.gz -C /tmp/zx
  sudo cp "$(find /tmp/zx -name zesarux -type f | head -1)" zesarux
  sudo cp /tmp/zx/*/*.rom . 2>/dev/null || sudo cp /tmp/zx/*/*/*.rom . 2>/dev/null || true
  sudo chmod +x zesarux
fi
./zesarux --noconfigfile --vo null --ao null --experthelp > /tmp/help.txt 2>&1 || true
grep -m1 enable-external-audio /tmp/help.txt
echo "Now: sudo tailscale up --hostname=zx-$ROLE --advertise-tags=tag:ci"
echo "Then run proof: cd /opt/zesarux/zx-lab && timeout 600 python3 node.py $ROLE zx-$([ $ROLE = a ] && echo b || echo a)"
