"""Laptop-side UDP receiver stub for bare OV7670 edge client.

Receives chunked frames and writes reconstructed JPEG/PNG files for verification.
"""

from __future__ import annotations

import argparse
import io
import socket
import struct
import time
import zlib
from pathlib import Path

from PIL import Image

HEADER_FMT = "!4sBBHIHHI"
HEADER_SIZE = struct.calcsize(HEADER_FMT)
MAGIC = b"OV76"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--out", default="frames")
    ap.add_argument("--width", type=int, default=160)
    ap.add_argument("--height", type=int, default=120)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.host, args.port))
    print(f"listening on {args.host}:{args.port}, writing to {out}")

    buffers = {}
    while True:
        data, addr = sock.recvfrom(65535)
        if len(data) < HEADER_SIZE:
            continue
        magic, ver, ptype, seq, ts_ms, idx, total, checksum = struct.unpack(HEADER_FMT, data[:HEADER_SIZE])
        if magic != MAGIC or ver != 1:
            continue
        chunk = data[HEADER_SIZE:]
        key = (addr[0], seq, ptype)
        buf = buffers.setdefault(key, {"total": total, "chunks": {}, "ts": ts_ms, "checksum": checksum})
        buf["chunks"][idx] = chunk
        if len(buf["chunks"]) != buf["total"]:
            continue
        payload = b"".join(buf["chunks"][i] for i in range(buf["total"]))
        del buffers[key]
        if (zlib.crc32(payload) & 0xFFFFFFFF) != checksum:
            print(f"checksum mismatch from {addr} seq={seq}")
            continue

        name = out / f"frame_{int(time.time()*1000)}_{addr[0].replace('.', '_')}_{seq}.jpg"
        if ptype == 1:
            # Raw RGB payload expected as HxWx3 bytes.
            try:
                img = Image.frombytes("RGB", (args.width, args.height), payload)
                img.save(name, format="JPEG", quality=90)
                print(f"saved {name}")
            except Exception as e:
                raw_path = name.with_suffix(".bin")
                raw_path.write_bytes(payload)
                print(f"saved raw {raw_path} ({e})")
        else:
            raw_path = name.with_suffix(".bin")
            raw_path.write_bytes(payload)
            print(f"saved tensor payload {raw_path}")


if __name__ == "__main__":
    main()
