"""Raspberry Pi edge client.

Supports:
- `--camera picamera2` for Raspberry Pi CSI camera (Rev 1.3 / OV5647, etc.)
- `--camera ov7670` for bare OV7670 over SCCB + GPIO polling helper (best-effort)

This runs on the Pi and sends frames/tensors over UDP to a laptop/server.
It is an integration scaffold: the full split-DNN packet protocol is missing
from this workspace snapshot.
"""

from __future__ import annotations

import argparse
import time

import numpy as np
from PIL import Image

from config import EdgeConfig
from transport import TYPE_FRAME, UDPTransport


def preprocess(rgb: np.ndarray, size: int = 160) -> np.ndarray:
    img = Image.fromarray(rgb, mode="RGB").resize((size, size))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    # Simple normalize; replace with project-specific normalization when integrating.
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    arr = (arr - mean) / std
    return arr.astype(np.float32)


def make_capture(args, cfg: EdgeConfig):
    if args.camera == "picamera2":
        from picamera2_capture import PiCamera2Capture

        return PiCamera2Capture(width=args.width, height=args.height)
    if args.camera == "ov7670":
        from capture import OV7670Capture
        from ov7670_sccb import OV7670SCCB

        if not args.no_config:
            with OV7670SCCB(bus=cfg.camera.i2c_bus, addr=cfg.camera.i2c_addr) as cam:
                cam.configure(width=cfg.camera.width, height=cfg.camera.height, fmt=cfg.camera.frame_format)
                print(f"OV7670 configured at i2c-{cfg.camera.i2c_bus} addr 0x{cfg.camera.i2c_addr:02x}")
        return OV7670Capture(cfg)
    raise ValueError(f"unknown camera: {args.camera}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", choices=["picamera2", "ov7670"], default="picamera2")
    ap.add_argument("--server", default=None, help="Laptop/server IP")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--i2c-bus", type=int, default=1)
    ap.add_argument("--i2c-addr", type=lambda x: int(x, 0), default=0x21)
    ap.add_argument("--mode", choices=["frame", "tensor"], default="frame")
    ap.add_argument("--frames", type=int, default=0, help="0 = run forever")
    ap.add_argument("--interval-ms", type=int, default=200)
    ap.add_argument("--size", type=int, default=160, help="Preprocess output size")
    ap.add_argument("--no-config", action="store_true", help="Skip OV7670 SCCB config")
    args = ap.parse_args()

    cfg = EdgeConfig()
    cfg.camera.i2c_bus = args.i2c_bus
    cfg.camera.i2c_addr = args.i2c_addr
    cfg.camera.width = args.width
    cfg.camera.height = args.height
    cfg.mode = args.mode
    if args.server:
        cfg.network.server_host = args.server
    if args.port:
        cfg.network.server_port = args.port

    cap = make_capture(args, cfg)
    tx = UDPTransport(cfg.network.server_host, cfg.network.server_port, cfg.network.mtu_payload)
    print(f"sending {cfg.mode} from {args.camera} to {cfg.network.server_host}:{cfg.network.server_port}")

    sent_frames = 0
    try:
        if hasattr(cap, "open") and args.camera == "picamera2":
            cap.open()
        while args.frames == 0 or sent_frames < args.frames:
            t0 = time.time()
            rgb = cap.capture_rgb() if args.camera == "picamera2" else cap.capture_rgb(timeout_ms=2500)
            if cfg.mode == "tensor":
                tensor = preprocess(rgb, size=args.size)
                payload = tensor.astype(np.float32).tobytes(order="C")
                ptype = 2
            else:
                frame = np.asarray(Image.fromarray(rgb).resize((args.width, args.height)), dtype=np.uint8)
                payload = frame.tobytes()
                ptype = TYPE_FRAME
            packets = tx.send_chunked(payload, payload_type=ptype)
            sent_frames += 1
            dt = (time.time() - t0) * 1000
            print(f"frame {sent_frames}: {len(payload)} bytes, {packets} udp packets, {dt:.1f} ms")
            sleep_s = max(0.0, args.interval_ms / 1000.0 - (time.time() - t0))
            if sleep_s:
                time.sleep(sleep_s)
    finally:
        if hasattr(cap, "close"):
            cap.close()
        tx.close()


if __name__ == "__main__":
    main()
