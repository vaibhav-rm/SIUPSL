# Raspberry Pi 3B + Pi Camera Rev 1.3 Setup (for this project)

This guide sets up the **edge/client** role on a Raspberry Pi 3B with a Raspberry Pi Camera Rev 1.3 (OV5647, CSI). The laptop/server runs the gateway, inference server, and dashboard.

## What goes where

- **Pi 3B (edge node)**: camera capture + preprocessing + (future) front-model split inference + UDP send.
- **Laptop/server**: gateway drop policy + reconstruction + remaining DNN layers + dashboard/API.
- **Do not copy the whole repo to the Pi.** Copy only `edge/` (and this doc if you want). The full project components (`splitintel/`, dashboard, real UDP gateway/server protocol) are not present in this workspace snapshot anyway.

## 1. Hardware

- Raspberry Pi 3B (or 3B+), decent 5V power supply.
- Pi Camera Rev 1.3 ribbon cable.
- Network connection between Pi and laptop (same Wi-Fi/LAN).

Connect camera:
1. Power off Pi.
2. Lift the CSI connector latch (the plastic clip next to the HDMI port on Pi 3B).
3. Insert ribbon with contacts facing the HDMI side (blue backing facing Ethernet/USB side) - confirm for your cable orientation.
4. Lock latch, power on.

## 2. Install Raspberry Pi OS

- Use **Raspberry Pi OS Bookworm (32-bit)** Lite or Desktop via Raspberry Pi Imager.
- Enable SSH and configure Wi-Fi in Imager settings if headless.
- Boot and update:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo reboot
```

## 3. Enable/test camera

On Bookworm, camera uses libcamera/Picamera2 (no legacy `raspistill` by default).

```bash
sudo apt install -y python3-picamera2 python3-opencv python3-pip python3-venv \
  git i2c-tools build-essential
rpicam-hello --list-cameras
rpicam-still -o test.jpg
```

You should see the OV5647 camera listed. `test.jpg` confirms capture works.

If using SSH/headless, copy `test.jpg` to your laptop to inspect.

## 4. Copy edge client to Pi

From your laptop (from this repo root):

```bash
scp -r edge pi@<PI_IP>:~/edge
```

Or clone/copy only the `edge/` folder.

## 5. Install edge Python deps

```bash
cd ~/edge
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-pi.txt
```

`--system-site-packages` is important so the venv can use system `picamera2`.

## 6. Verify UDP path (camera -> laptop)

On laptop:

```bash
python edge/receiver_stub.py --host 0.0.0.0 --port 5005 --out frames --width 640 --height 480
```

On Pi:

```bash
cd ~/edge
source .venv/bin/activate
python edge_node.py --camera picamera2 --width 640 --height 480 --server <LAPTOP_IP> --port 5005 --mode frame --interval-ms 500
```

You should see saved JPEG frames on the laptop in `frames/`.

## 7. How this maps to the full project

The intended full pipeline (from project README) is:

```text
Pi camera -> preprocess -> front DNN layers -> packetize + importance -> UDP
  -> laptop gateway (drops packets) -> laptop inference server (reconstruct + back DNN) -> dashboard
```

This workspace snapshot only includes the README/logs plus this `edge/` scaffold. To run the real split-inference system you need the missing `splitintel/` and gateway/server code. Once available:

- Run gateway/server/dashboard on laptop.
- Run Pi edge node pointed at laptop gateway IP/port.
- Use `--mode tensor`/feature-packet mode after integrating the project's packet format (60-byte header + float32 payload).

## 8. Pi 3B performance notes

- Pi 3B is slower than Pi 4; keep capture resolution modest (640x480 or 320x240).
- Real split DNN inference on Pi 3B may need a lightweight model or lower input size.
- Use a good power supply; camera + Wi-Fi + CPU load can brown out weak adapters.
- For lower latency, use Ethernet instead of Wi-Fi.

## 9. Troubleshooting

- `No cameras available`: reseat ribbon, check `rpicam-hello --list-cameras`, confirm Bookworm and updated firmware.
- `picamera2` import fails: install `python3-picamera2` via apt and recreate venv with `--system-site-packages`.
- Receiver gets nothing: check laptop firewall, confirm Pi can ping laptop, confirm correct `--server` IP.
- Slow/choppy: increase `--interval-ms`, reduce resolution.
