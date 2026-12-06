"""Standalone UDP receiver for quick camera/UDP verification.

The full dashboard is the recommended receiver (`python -m splitintel serve`).
This stub reassembles frames with the shared protocol and writes JPEGs, useful
for checking the raw link before running the whole stack.
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from splitintel.assembler import FrameAssembler  # noqa: E402
from splitintel.protocol import decode_payload, to_uint8_rgb  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--out", default="frames")
    ap.add_argument("--limit", type=int, default=0, help="0 = run forever")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 * 1024 * 1024)
    sock.bind((args.host, args.port))
    print(f"listening on {args.host}:{args.port}, writing to {out}")

    assembler = FrameAssembler()
    saved = 0
    while args.limit == 0 or saved < args.limit:
        data, addr = sock.recvfrom(65535)
        assembled = assembler.add(data, addr)
        if assembled is None:
            continue
        record, raw = assembled
        rgb = to_uint8_rgb(decode_payload(raw, record.header))
        name = out / f"frame_{int(time.time() * 1000)}_{record.seq}.jpg"
        Image.fromarray(rgb[:, :, :3], mode="RGB").save(name, format="JPEG", quality=90)
        saved += 1
        print(f"saved {name} ({record.width}x{record.height}, {record.total} packets)")


if __name__ == "__main__":
    main()
