# Edge client (Raspberry Pi)

The Pi-side edge client captures camera frames and streams them to the laptop
server (`splitintel`), which runs gateway drop emulation, reconstruction, the
classifier and the dashboard.

Supported cameras:

- `--camera picamera2` — Raspberry Pi CSI camera (Pi Camera Rev 1.3 / OV5647,
  etc.). Recommended.
- `--camera ov7670` — bare OV7670 over SCCB + GPIO polling helper (best-effort,
  low FPS; see `../docs/OV7670_PI4_BARE.md`).

Full setup: `../docs/LIVE_DASHBOARD.md` and `../docs/PI3B_PICAMERA_SETUP.md`.

## Files

- `edge_node.py` — capture, optional preprocessing, UDP send
- `transport.py` — protocol v2 sender (32-byte header + CRC32)
- `picamera2_capture.py` — CSI camera capture
- `ov7670_sccb.py`, `capture.py`, `native/` — bare OV7670 path
- `receiver_stub.py` — optional raw UDP verifier (the dashboard is preferred)
- `config.py` — pins / camera / network defaults
- `requirements-pi.txt` — Pi-only Python deps

## Install on the Pi

```bash
sudo apt update
sudo apt install -y python3-picamera2 python3-pip python3-venv
cd ~/edge
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
```

## Run

```bash
source .venv/bin/activate
python edge_node.py --camera picamera2 --width 640 --height 480 \
  --server <LAPTOP_LAN_IP> --port 5005 --mode frame --interval-ms 500
```

Color: Picamera2 `RGB888` is BGR in memory, so the default
`--channel-order bgr` swaps to true RGB. Use `--channel-order rgb` if your
build already returns RGB, and add `--invert` if the image looks like a
negative.

`--mode tensor` sends ImageNet-normalized float32 tensors instead of raw RGB
(protocol type 2). Leave `--mode frame` for the dashboard demo.

The Pi only transmits; start the laptop server first:

```bash
# laptop, repo root
python -m splitintel serve --udp-port 5005 --http-port 8000
```
