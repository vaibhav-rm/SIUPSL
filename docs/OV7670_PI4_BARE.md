# Bare OV7670 to Raspberry Pi 4 Model B (8GB)

This is a **best-effort** bare-wire integration. The OV7670 is a DVP parallel camera, not a CSI/Picamera2 camera. Raspberry Pi Linux GPIO sampling is not a real-time parallel camera interface; expect low FPS, possible frame drops/corruption, and sensitivity to XCLK/PCLK settings. A FIFO breakout (AL422B) or MCU bridge is the reliable option.

## What runs where

- **Pi 4**: `edge/` client only - configures OV7670 over SCCB, captures frames, preprocesses, sends UDP packets.
- **Laptop/server**: the rest of this project (gateway/inference/dashboard). This workspace snapshot does not contain those services; the edge client can also send to the included `edge/receiver_stub.py` for capture verification.

Do **not** copy the whole research repo/runtime to the Pi unless you intentionally want it there. Copy `edge/` and its Pi requirements.

## Wiring (default pin map)

Use **3.3V only**. Confirm your OV7670 breakout is 3.3V IO tolerant; many "5V" modules have regulators but still need care with IO.

| OV7670 pin | Pi pin | BCM GPIO | Notes |
|---|---:|---:|---|
| 3V3 | 1 | 3.3V | Power |
| GND | 6 | GND | Common ground |
| SIO_C / SCL | 5 | GPIO3 | I2C1 SCL, SCCB clock |
| SIO_D / SDA | 3 | GPIO2 | I2C1 SDA, SCCB data |
| XCLK | 7 | GPIO4 | GPCLK0, ~12-24MHz depending config |
| PCLK | 11 | GPIO17 | Pixel clock input from camera |
| VSYNC | 13 | GPIO27 | Frame sync |
| HREF | 15 | GPIO22 | Line valid |
| D0 | 29 | GPIO5 | Data bus bit 0 |
| D1 | 31 | GPIO6 | |
| D2 | 33 | GPIO13 | |
| D3 | 35 | GPIO19 | |
| D4 | 37 | GPIO26 | |
| D5 | 36 | GPIO16 | |
| D6 | 38 | GPIO20 | |
| D7 | 40 | GPIO21 | Data bus bit 7 |
| RESET | 3.3V or GPIO | - | Tie high if unused |
| PWDN | GND or GPIO | - | Tie low if unused |

You can change the data/sync pins in `edge/config.py`, but keep XCLK on GPIO4 (GPCLK0) unless you also change clock setup.

## Pi setup

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip python3-smbus i2c-tools \
  git build-essential pigpio python3-pigpio
sudo raspi-config nonint do_i2c 0
# Enable GPCLK0 on GPIO4. Add to /boot/firmware/config.txt (Bookworm) or /boot/config.txt:
# dtoverlay=clock,gpiopin=4,func=4
# Reboot after changing config.txt.
```

Verify SCCB/I2C after wiring and reboot:

```bash
i2cdetect -y 1
# Expect 0x21 or 0x30 depending on module.
```

## Build native capture helper

The native helper does tight polling via `/dev/gpiomem`. It is still userspace and best-effort.

```bash
cd edge/native
make
```

## Install Python deps on Pi

```bash
cd edge
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
```

## Run

On laptop (receiver stub):

```bash
python edge/receiver_stub.py --host 0.0.0.0 --port 5005 --out frames
```

On Pi (edge client):

```bash
cd edge
source .venv/bin/activate
sudo .venv/bin/python edge_node.py --server <LAPTOP_IP> --port 5005 --mode frame
```

`sudo` is required for `/dev/gpiomem` access by the native capture helper; alternatively add appropriate group permissions.

## Limitations

- No DMA/PCLK-synchronized sampling. High PCLK rates will corrupt frames.
- Default config targets **QQVGA 160x120 YUYV** with reduced PCLK/dividers for the best chance of capture.
- Frame rate will be low (often <1-5 FPS depending on settings and load).
- This does not implement the full split-DNN packetization from the missing `splitintel` code. It provides a real camera-to-UDP edge path and a hook point for feature-packet sending.
- If capture is unstable, lower XCLK/PCLK further, reduce resolution, or use an OV7670 FIFO module.
