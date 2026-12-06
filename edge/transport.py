"""Simple UDP transport for edge frames/packets.

This is a minimal edge->server transport for the bare OV7670 client. It is not
the full 60-byte feature-packet protocol described in the main README, because
that code is absent in this workspace snapshot.
"""

from __future__ import annotations

import socket
import struct
import time
import zlib

MAGIC = b"OV76"
VERSION = 1
TYPE_FRAME = 1
TYPE_TENSOR = 2


class UDPTransport:
    def __init__(self, host: str, port: int, mtu_payload: int = 1400):
        self.addr = (host, port)
        self.mtu_payload = mtu_payload
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.seq = 0

    def close(self) -> None:
        self.sock.close()

    def send_chunked(self, payload: bytes, payload_type: int = TYPE_FRAME) -> int:
        ts_ms = int(time.time() * 1000) & 0xFFFFFFFF
        total_chunks = (len(payload) + self.mtu_payload - 1) // self.mtu_payload
        checksum = zlib.crc32(payload) & 0xFFFFFFFF
        sent = 0
        for idx in range(total_chunks):
            chunk = payload[idx * self.mtu_payload : (idx + 1) * self.mtu_payload]
            header = struct.pack(
                "!4sBBHIHHI",
                MAGIC,
                VERSION,
                payload_type,
                self.seq & 0xFFFF,
                ts_ms,
                idx,
                total_chunks,
                checksum,
            )
            self.sock.sendto(header + chunk, self.addr)
            sent += 1
        self.seq = (self.seq + 1) & 0xFFFF
        return sent
