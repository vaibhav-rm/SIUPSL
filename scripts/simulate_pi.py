"""Send synthetic or file-based frames to the dashboard server as if from the Pi.

Useful for testing the full pipeline without the Pi attached.

    python scripts/simulate_pi.py --server 127.0.0.1 --port 5005 --fps 2
    python scripts/simulate_pi.py --server 127.0.0.1 --image my.jpg
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "edge"))

from transport import UDPTransport  # noqa: E402


def synthetic_frame(width: int, height: int, t: float) -> np.ndarray:
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)
    grid_x, grid_y = np.meshgrid(x, y)
    r = (np.sin(2 * np.pi * (grid_x + t)) * 0.5 + 0.5) * 255.0
    g = grid_y * 255.0
    b = ((grid_x + grid_y + t) % 1.0) * 255.0
    frame = np.stack([r, g, b], axis=-1).astype(np.uint8)

    cx = int((0.5 + 0.35 * np.sin(2 * np.pi * t)) * width)
    cy = int((0.5 + 0.25 * np.cos(2 * np.pi * t)) * height)
    radius = max(6, min(width, height) // 10)
    yy, xx = np.ogrid[:height, :width]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= radius**2
    frame[mask] = [255, 230, 60]
    return frame


def load_sources(pattern: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in pattern:
        path = Path(item)
        if path.is_dir():
            files.extend(sorted(path.glob("*.jpg")))
            files.extend(sorted(path.glob("*.png")))
        elif path.exists():
            files.append(path)
        else:
            raise FileNotFoundError(item)
    return files


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--fps", type=float, default=2.0)
    ap.add_argument("--frames", type=int, default=0, help="0 = run forever")
    ap.add_argument("--image", action="append", default=[], help="image file or directory")
    ap.add_argument("--mtu", type=int, default=1400)
    args = ap.parse_args()

    tx = UDPTransport(args.server, args.port, args.mtu)
    files = load_sources(args.image) if args.image else []
    interval = 1.0 / args.fps if args.fps > 0 else 0.0

    print(
        f"sending {'images' if files else 'synthetic frames'} to "
        f"{args.server}:{args.port} at {args.fps} fps"
    )
    sent = 0
    t0 = time.time()
    try:
        while args.frames == 0 or sent < args.frames:
            if files:
                path = files[sent % len(files)]
                image = Image.open(path).convert("RGB")
                image = image.resize((args.width, args.height))
                frame = np.asarray(image, dtype=np.uint8)
            else:
                frame = synthetic_frame(args.width, args.height, sent / max(1.0, args.fps))
            packets, nbytes = tx.send_array(frame)
            sent += 1
            if sent % 10 == 0 or sent == 1:
                print(f"frame {sent}: {nbytes} bytes in {packets} packets")
            sleep = interval - ((time.time() - t0) % interval if interval else 0)
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        pass
    finally:
        tx.close()
        print(f"sent {sent} frames")


if __name__ == "__main__":
    main()
