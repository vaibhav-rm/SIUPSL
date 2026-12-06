#!/usr/bin/env bash
set -euo pipefail

# Raspberry Pi 4 setup for bare OV7670 edge client.
# Run from repo root or edge/; requires sudo for apt/raspi-config.

sudo apt update
sudo apt install -y python3-venv python3-pip python3-smbus i2c-tools build-essential

if command -v raspi-config >/dev/null 2>&1; then
  sudo raspi-config nonint do_i2c 0 || true
fi

CFG=/boot/firmware/config.txt
[ -f "$CFG" ] || CFG=/boot/config.txt
if [ -f "$CFG" ] && ! grep -q 'dtoverlay=clock,gpiopin=4,func=4' "$CFG"; then
  echo 'dtoverlay=clock,gpiopin=4,func=4' | sudo tee -a "$CFG"
  echo "Added GPCLK overlay to $CFG. Reboot required."
fi

cd "$(dirname "$0")/../native"
make

cd ..
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-pi.txt

echo "Done. Verify camera with: i2cdetect -y 1"
