"""UDP transport for the Pi edge client (protocol v2, shared with the server).

Each datagram is a 32-byte header + chunk. See splitintel/protocol.py on the
server side for the matching parser.
"""

from __future__ import annotations

import socket
import struct
import time
import zlib

import numpy as np

MAGIC = b"OV76"
VERSION = 2
HEADER = struct.Struct("!4sBBHHHBBIIHHHI")
TYPE_U8 = 1
TYPE_F32 = 2


def _pack_header(
    ptype: int,
    seq: int,
    width: int,
    height: int,
    channels: int,
    ts_ms: int,
    payload_len: int,
    chunk_size: int,
    idx: int,
    total: int,
    checksum: int,
) -> bytes:
    return HEADER.pack(
        MAGIC,
        VERSION & 0xFF,
        ptype & 0xFF,
        seq & 0xFFFF,
        width & 0xFFFF,
        height & 0xFFFF,
        channels & 0xFF,
        0,
        ts_ms & 0xFFFFFFFF,
        payload_len & 0xFFFFFFFF,
        chunk_size & 0xFFFF,
        idx & 0xFFFF,
        total & 0xFFFF,
        checksum & 0xFFFFFFFF,
    )


def _row_aligned_chunk_size(
    width: int, channels: int, itemsize: int, mtu_payload: int
) -> int:
    row_stride = int(width) * int(channels) * int(itemsize)
    if row_stride <= 0:
        return mtu_payload
    if row_stride <= mtu_payload:
        rows = max(1, mtu_payload // row_stride)
        return rows * row_stride
    for size in range(int(mtu_payload), 0, -1):
        if row_stride % size == 0:
            return size
    return mtu_payload


class UDPTransport:
    def __init__(self, host: str, port: int, mtu_payload: int = 1400):
        self.addr = (host, port)
        self.mtu_payload = mtu_payload
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.seq = 0

    def close(self) -> None:
        self.sock.close()

    def send_array(self, array: np.ndarray, ptype: int | None = None) -> tuple[int, int]:
        """Send an H x W x C array. Returns (datagrams_sent, payload_bytes)."""
        array = np.ascontiguousarray(array)
        if array.ndim != 3:
            raise ValueError(f"expected HxWxC array, got {array.shape}")
        height, width, channels = array.shape
        if ptype is None:
            ptype = TYPE_U8 if array.dtype == np.uint8 else TYPE_F32
        wire = array.astype(np.uint8, copy=False) if ptype == TYPE_U8 else array.astype("<f4", copy=False)
        payload = wire.tobytes(order="C")
        payload_len = len(payload)
        chunk_size = _row_aligned_chunk_size(
            width, channels, wire.dtype.itemsize, self.mtu_payload
        )
        chunks = [
            payload[i : i + chunk_size] for i in range(0, payload_len, chunk_size)
        ]
        total = len(chunks)
        checksum = zlib.crc32(payload) & 0xFFFFFFFF
        ts_ms = int(time.time() * 1000) & 0xFFFFFFFF

        for idx, chunk in enumerate(chunks):
            header = _pack_header(
                ptype=ptype,
                seq=self.seq,
                width=width,
                height=height,
                channels=channels,
                ts_ms=ts_ms,
                payload_len=payload_len,
                chunk_size=chunk_size,
                idx=idx,
                total=total,
                checksum=checksum,
            )
            self.sock.sendto(header + chunk, self.addr)

        self.seq = (self.seq + 1) & 0xFFFF
        return total, payload_len
