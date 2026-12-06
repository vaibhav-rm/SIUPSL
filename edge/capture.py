"""Bare OV7670 frame capture via native GPIO polling helper.

This is intentionally simple: the C helper samples D0-D7 on PCLK edges and
writes one raw YUYV frame to stdout. Linux userspace polling is not reliable at
high pixel clocks; use reduced XCLK/PCLK settings.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from config import EdgeConfig


class OV7670Capture:
    def __init__(self, config: EdgeConfig, helper_path: Optional[Path] = None):
        self.config = config
        self.helper_path = helper_path or Path(__file__).resolve().parent / "native" / "ov7670_capture"

    def capture_raw(self, timeout_ms: int = 2000) -> bytes:
        cfg = self.config
        if not self.helper_path.exists():
            raise FileNotFoundError(
                f"Capture helper not found: {self.helper_path}. Build it with `make -C edge/native`."
            )
        cmd = [
            str(self.helper_path),
            "--width", str(cfg.camera.width),
            "--height", str(cfg.camera.height),
            "--vsync", str(cfg.pins.vsync),
            "--href", str(cfg.pins.href),
            "--pclk", str(cfg.pins.pclk),
            "--d0-d7", ",".join(str(p) for p in cfg.pins.d0_d7),
            "--frames", "1",
            "--timeout-ms", str(timeout_ms),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"OV7670 capture failed ({proc.returncode}): {err}")
        expected = cfg.camera.width * cfg.camera.height * 2
        data = proc.stdout
        if len(data) != expected:
            raise RuntimeError(f"Expected {expected} bytes, got {len(data)}")
        return data

    def raw_to_rgb(self, raw: bytes) -> np.ndarray:
        """Convert YUYV422 bytes to RGB uint8 array HxWx3."""
        w, h = self.config.camera.width, self.config.camera.height
        yuyv = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 2)
        y0 = yuyv[..., 0].astype(np.float32)
        u = yuyv[..., 1].astype(np.float32) - 128.0
        # YUYV packed as Y0 U Y1 V repeating; reshape to pairs.
        yuyv_pairs = yuyv.reshape(h, w // 2, 4).astype(np.float32)
        y0 = yuyv_pairs[..., 0]
        u = yuyv_pairs[..., 1] - 128.0
        y1 = yuyv_pairs[..., 2]
        v = yuyv_pairs[..., 3] - 128.0

        def yuv2rgb(y, u, v):
            r = np.clip(y + 1.402 * v, 0, 255)
            g = np.clip(y - 0.344136 * u - 0.714136 * v, 0, 255)
            b = np.clip(y + 1.772 * u, 0, 255)
            return np.stack([r, g, b], axis=-1)

        rgb0 = yuv2rgb(y0, u, v)
        rgb1 = yuv2rgb(y1, u, v)
        rgb = np.empty((h, w, 3), dtype=np.uint8)
        rgb[:, 0::2, :] = rgb0.astype(np.uint8)
        rgb[:, 1::2, :] = rgb1.astype(np.uint8)
        return rgb

    def capture_rgb(self, timeout_ms: int = 2000) -> np.ndarray:
        return self.raw_to_rgb(self.capture_raw(timeout_ms=timeout_ms))
