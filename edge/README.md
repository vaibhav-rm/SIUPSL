# Edge client (Raspberry Pi 4 + bare OV7670)

This directory is a **Pi-side edge scaffold** for connecting a bare OV7670 to a Raspberry Pi 4 Model B.

## Important

- The main project code described in the root README (`splitintel/`, `edge/` gateway/inference UDP protocol, `scripts/check_udp_path.py`) is **not present** in this workspace snapshot.
- Bare OV7670 capture on Pi GPIO is **best-effort**. No DMA/PCLK-synced sampling; expect low FPS/corruption at high PCLK. Prefer OV7670+FIFO or CSI/USB camera when possible.
- Do **not** deploy the whole repo to the Pi. Deploy this `edge/` client on Pi; run gateway/inference/dashboard on laptop/server when those components are available.

## Files

- `ov7670_sccb.py` - SCCB register config over I2C.
- `native/ov7670_capture.c` - userspace GPIO polling capture helper.
- `capture.py` - Python wrapper + YUYV->RGB conversion.
- `transport.py` - chunked UDP sender.
- `edge_node.py` - Pi edge entrypoint.
- `receiver_stub.py` - laptop receiver for verifying camera/UDP path.
- `config.py` - pin/camera/network config.

## Wiring

See `../docs/OV7670_PI4_BARE.md`. Default assumes 3.3V module, I2C1 on GPIO2/3, XCLK on GPIO4, QQVGA YUYV.

## Pi install

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip python3-smbus i2c-tools build-essential
sudo raspi-config nonint do_i2c 0
# Add to /boot/firmware/config.txt and reboot:
# dtoverlay=clock,gpiopin=4,func=4
```

```bash
cd edge/native && make
cd ..
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
```

## Run

Laptop:

```bash
python edge/receiver_stub.py --host 0.0.0.0 --port 5005 --out frames
```

Pi:

```bash
cd edge
source .venv/bin/activate
sudo .venv/bin/python edge_node.py --server <LAPTOP_IP> --port 5005 --mode frame
```

For split-inference integration, replace `send_chunked` payload generation in `edge_node.py` with the project's 60-byte feature-packet protocol once `splitintel`/edge protocol code is available.
