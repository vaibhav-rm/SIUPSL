# Raspberry Pi 3B + Pi Camera Rev 1.3 Setup

This sets up the **Pi edge role** on a Raspberry Pi 3B with a Pi Camera Rev 1.3
(OV5647, CSI). The laptop runs the server: gateway drop emulation,
reconstruction, MobileNetV2 classification and the live dashboard.

See [LIVE_DASHBOARD.md](LIVE_DASHBOARD.md) for the full system guide.

## What goes where

- **Pi 3B**: camera capture + UDP send. Copy only `edge/`.
- **Laptop/server**: `splitintel` (UDP ingest, drop policy, reconstruction,
  classifier, dashboard). Run from the repo root.

## 1. Hardware

- Raspberry Pi 3B (or 3B+), good 5V supply.
- Pi Camera Rev 1.3 ribbon cable.
- Pi and laptop on the same LAN/Wi-Fi.

Connect the camera with the Pi powered off: lift the CSI latch, insert the
ribbon, lock the latch, power on.

## 2. Raspberry Pi OS

Use **Raspberry Pi OS Bookworm (32-bit)** Lite or Desktop. Enable SSH and Wi-Fi
in Raspberry Pi Imager if headless. Then:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo reboot
```

## 3. Enable and test the camera

```bash
sudo apt install -y python3-picamera2 python3-pip python3-venv
rpicam-hello --list-cameras     # should list the OV5647
rpicam-still -o test.jpg        # confirms capture
```

## 4. Copy the edge client to the Pi

From the laptop repo root:

```bash
scp -r edge <pi-user>@<PI_IP>:~/edge
```

Re-copy after pulling updates: the UDP protocol is now v2 (frame dimensions are
carried in the header), so an old `edge/` will not be understood by the server.

## 5. Install edge dependencies on the Pi

```bash
cd ~/edge
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-pi.txt
```

`--system-site-packages` lets the venv use the apt-installed `picamera2`.

## 6. Start the laptop server + dashboard

On the laptop (repo root):

```bash
source .venv/bin/activate
pip install -r requirements.txt
python -m splitintel serve --udp-port 5005 --http-port 8000
```

Open <http://127.0.0.1:8000>. First start downloads MobileNetV2 weights; use
`--model none` to skip the classifier.

## 7. Send frames from the Pi

```bash
cd ~/edge
source .venv/bin/activate
python edge_node.py --camera picamera2 \
  --width 640 --height 480 \
  --server <LAPTOP_LAN_IP> --port 5005 \
  --mode frame --interval-ms 500
```

Use the laptop's LAN IP (the Pi must reach it). If the server runs in WSL, see
the WSL networking section of [LIVE_DASHBOARD.md](LIVE_DASHBOARD.md).

The Pi prints e.g. `frame 1: 921600 bytes, 960 udp packets`; the dashboard then
shows the reconstructed and reference images, prediction, drop statistics and
latency. Change policy/drop rate/reconstruction live from the dashboard.

Colors: the edge client sends the camera buffer raw (`--channel-order rgb`
default). Use the dashboard's **Color fix** dropdown to correct it live:
`swap` for the usual Picamera2 BGR/RGB swap, `invert` for a negative,
`swap_invert` for both. No Pi restart is needed.

## 8. Optional: verify the raw link first

```bash
# laptop
python edge/receiver_stub.py --port 5005 --out frames
# pi
python edge_node.py --camera picamera2 --server <LAPTOP_LAN_IP> --port 5005
```

This only saves raw frames; the dashboard is the full pipeline.

## 9. Pi 3B performance notes

- Prefer 640x480 or 320x240; Pi 3B is CPU-limited.
- Prefer Ethernet over Wi-Fi for fewer transmit stalls.
- Use a solid 5V/2.5A supply (camera + Wi-Fi + CPU can brown out weak adapters).
- Increase `--interval-ms` if frames arrive slowly.

## 10. Troubleshooting

- `No cameras available`: reseat the ribbon, run `rpicam-hello --list-cameras`,
  ensure Bookworm + updated firmware.
- `picamera2` import fails: install `python3-picamera2` via apt and recreate the
  venv with `--system-site-packages`.
- Dashboard waiting for frames: check the `--server` IP, that the laptop
  firewall allows UDP 5005, and `curl http://<laptop>:8000/api/status`
  (`packets_in` should rise).
- `Connection refused` while copying files is SSH, not the UDP data path.
