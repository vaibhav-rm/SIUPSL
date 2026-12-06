# Live Dashboard + Raspberry Pi Guide

This guide runs the **live path** implemented in this repository:

```
Raspberry Pi (edge)                 Laptop / server
┌────────────────────┐   UDP :5005   ┌──────────────────────────────────┐
│ Pi camera capture  │ ───────────▶  │ reassemble 659 chunks/frame      │
│ 640x480 RGB frames │  32B header   │ gateway emulation (drop policy)  │
│ chunk + CRC        │  + payload    │ reconstruction (blend/nearest/…)  │
└────────────────────┘               │ MobileNetV2 classifier           │
                                     │ WebSocket → dashboard :8000      │
                                     └──────────────────────────────────┘
```

The Pi **only captures and transmits**. The gateway drop policy, missing-chunk
reconstruction, classifier and dashboard all run on the laptop. The gateway is
emulated inside the server after a full frame arrives, so you can change the
policy/loss live from the dashboard without touching the Pi.

> Scope note: the offline research matrix (three training strategies, full
> evaluation sweep, P4 demo) described in the top-level README was never
> committed to this repository. This document covers the working live system
> that is present now.

---

## 1. Install on the laptop (server + dashboard)

```bash
cd SIUPSL
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` already includes FastAPI, Uvicorn, WebSockets, NumPy and
PyTorch. MobileNetV2 ImageNet weights (~14 MB) are downloaded on first start;
if you are offline, run with `--model none` and the dashboard still shows the
stream, drops and reconstruction (just no predictions).

### Test without the Pi (recommended first)

Terminal A - start the server:

```bash
source .venv/bin/activate
python -m splitintel serve --udp-port 5005 --http-port 8000
```

Open <http://127.0.0.1:8000>.

Terminal B - send synthetic frames as if from the Pi:

```bash
source .venv/bin/activate
python scripts/simulate_pi.py --server 127.0.0.1 --port 5005 --fps 2
```

You should see the reconstructed/reference images, a prediction with top-5
bars, live packet-drop and latency stats, and rows in the history table.

---

## 2. Run with the Raspberry Pi

The Pi already produces frames with `edge/edge_node.py`. The protocol was
upgraded to v2 (dimensions in the header), so **re-copy `edge/` to the Pi**
after pulling this change.

From the laptop (using the Pi's LAN IP):

```bash
# find the edge folder location and copy it
scp -r edge <pi-user>@<PI_IP>:~/edge
```

On the Pi (one-time dependency install; Picamera2 comes from apt):

```bash
sudo apt update
sudo apt install -y python3-picamera2 python3-venv python3-pip
cd ~/edge
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
```

Start the server on the laptop:

```bash
cd SIUPSL
source .venv/bin/activate
python -m splitintel serve --udp-port 5005 --http-port 8000
```

On the Pi, send frames to the laptop:

```bash
cd ~/edge
source .venv/bin/activate
python edge_node.py --camera picamera2 \
  --width 640 --height 480 \
  --server <LAPTOP_IP> --port 5005 \
  --mode frame --interval-ms 500
```

Open the dashboard at `http://<LAPTOP_IP>:8000` (or `http://127.0.0.1:8000`
on the laptop). The Pi should report `frame N: 921600 bytes, 659 udp packets`.

### Which laptop IP?

The Pi must reach the laptop's **LAN IP** (same subnet as the Pi), not the WSL
virtual `172.x.x.x` address. If the server runs in WSL, either enable WSL2
mirrored networking (Windows 11) or run the server on Windows. See section 6.

---

## 3. Dashboard controls

| Control | Effect |
| --- | --- |
| Drop policy | `none`, `random`, `burst`, `importance` (rank), `importance_threshold`, `hybrid` |
| Drop rate | fraction of chunks the emulated gateway drops (0-100%) |
| Reconstruction | `blend` (default, averages rows above/below in the same column), `nearest`, `mean` (per-channel), `zero` |
| Color fix | `swap` (BGR→RGB, the Picamera2 default), `none`, `invert` (negative), `swap_invert` |
| Also classify clean frame | additionally classify the un-dropped frame for comparison (on by default) |
| Apply | pushes settings to the server; affects the next frames |
| Reset metrics | clears stored rows and in-memory counters |

The left image is reconstructed from surviving chunks; the right image is the
clean reference received from the Pi. The prediction card shows both: the
reconstructed-image prediction (what the split model can infer from incomplete
data) and the clean-reference prediction (best case).

`importance` drops the **lowest-energy chunks**, so the visual damage is
usually much smaller than the drop rate suggests; `random` and `burst` are
harsher. That is the point of the original research question.

---

## 4. Server options

```bash
python -m splitintel serve \
  --host 0.0.0.0 --udp-port 5005 \
  --http-host 0.0.0.0 --http-port 8000 \
  --policy importance --drop-rate 0.15 \
  --reconstruct blend \
  --model auto \
  --db experiments/live.db
```

- `--model auto|mobilenet|efficientnet_b0|resnet50|none`: `auto`/`mobilenet`
  load MobileNetV2 ImageNet weights; `efficientnet_b0` and `resnet50` are more
  accurate but heavier; `none` disables the classifier (stream still works).
- `--color-fix swap|none|invert|swap_invert` — initial colour correction
  (also live in the dashboard).
- `--seed N` makes the random drop decisions reproducible.
- `--classify-clean` / `--no-classify-clean` toggles the extra clean-frame
  prediction (on by default).

The JSON config in `configs/live.json` documents the same knobs.

---

## 5. Protocol

32-byte header per datagram (see `splitintel/protocol.py` and
`edge/transport.py`):

```
magic(4s "OV76") version(B) type(B) seq(H) width(H) height(H) channels(B)
flags(B) ts_ms(I) payload_len(I) chunk_size(H) idx(H) total(H) checksum(I)
```

- type 1 = uint8 image `H x W x C` (used by `--mode frame`)
- type 2 = little-endian float32 tensor (used by `--mode tensor`)
- checksum = CRC32 over the fully reassembled payload; complete frames with a
  bad checksum are dropped.
- Chunks are row-aligned and kept within the MTU: the chunk size is a divisor
  of the row stride (e.g. 960 B for 640x480 RGB), so a dropped packet removes a
  contiguous row segment and never shifts the rest of the image.
- Frames that lose datagrams to the network are finalized after 0.8 s and
  processed anyway, filling the missing chunks with the reconstruction
  strategy, so the dashboard never stalls.

---

## 6. WSL networking

The Pi cannot reach WSL2's NAT address. Two options:

**A. Run the server on Windows** (simplest). Install Python on Windows, run the
same commands, allow UDP 5005 and TCP 8000 through Windows Firewall.

**B. WSL2 mirrored networking** (Windows 11). In Windows PowerShell:

```powershell
notepad $env:USERPROFILE\.wslconfig
```

```ini
[wsl2]
networkingMode=mirrored
```

```powershell
wsl --shutdown
```

Reopen WSL; services in WSL are then reachable at the Windows LAN IP.

---

## 7. Troubleshooting

- **Colors swapped or negative**: use the **Color fix** dropdown on the
  dashboard (no Pi restart needed). `swap` fixes the usual Picamera2 BGR/RGB
  swap; `invert` fixes a photographic negative; `swap_invert` fixes both. The
  server sends colors raw from the Pi and applies this correction before
  display and classification.
- **Reconstructed image has bands/lines**: that is the drop policy working.
  Chunks are row-aligned and `blend` averages the chunks above and below in the
  same column band, so drops look like soft vertical smears instead of hard
  blocks. `nearest` copies one neighbour; `mean`/`zero` are cruder. Lower the
  drop rate to reduce visible damage.
- **Dashboard shows "waiting for frames"**: check the Pi's `--server` IP and
  that the laptop firewall allows UDP 5005. `curl http://<laptop>:8000/api/status`
  should show `packets_in` increasing.
- **Diagnose where frames stop** (`/api/status`):
  - `packets_in` stays 0 → packets are not reaching the server: wrong `--server`
    IP/port, firewall, or WSL NAT. Run the server on Windows or enable mirrored
    networking.
  - `bad_datagrams` grows while `packets_in` is 0 → the Pi is running the old
    edge client: re-copy `edge/` to the Pi (protocol v2) and restart
    `edge_node.py`.
  - `processing_errors` grows → see `last_error` in `/api/status` and the
    server console traceback.
  - `packets_in` and `completed_frames` grow but the UI is blank → browser
    WebSocket issue; reload the page.
- **Quick isolation test**: with the server running, in WSL/laptop run
  `python scripts/simulate_pi.py --server 127.0.0.1 --port 5005 --fps 2`.
  If frames appear, the server/dashboard are fine and the problem is the
  Pi→server link or the Pi's edge version.
- **`model: unavailable`**: torch/torchvision missing or weights not
  downloadable. Install torch, or use `--model none`.
- **Only part of the image updates**: that is the drop policy; lower the drop
  rate or switch to `importance`/`blend`.
- **Pi reports `Connection refused`**: that is SSH/scp, not UDP; unrelated to
  the data path once the edge script is on the Pi.
- **High latency on Pi 3B**: use 320x240 and a larger `--interval-ms`.

---

## 8. Files

```
splitintel/
  protocol.py      wire format, CRC, array<->bytes
  assembler.py     chunk reassembly + partial-frame finalization
  policies.py      gateway drop policies + importance
  reconstruct.py   zero / mean / nearest / blend reconstruction
  classifier.py    optional MobileNetV2 / EfficientNet / ResNet (PyTorch)
  engine.py        gateway + reconstruction + classification + metrics
  store.py         SQLite metrics (experiments/live.db)
  server.py        FastAPI + UDP ingest + WebSocket
  cli.py           `python -m splitintel serve`
  static/          dashboard (HTML/CSS/JS, no build step)
edge/
  edge_node.py     Pi capture -> UDP (Picamera2 or OV7670)
  transport.py     protocol v2 sender
  picamera2_capture.py
scripts/
  simulate_pi.py   synthetic/file frame sender for testing
```
