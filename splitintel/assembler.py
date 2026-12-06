"""Reassemble chunked datagrams into complete frames."""

from __future__ import annotations

import time
import zlib
from dataclasses import dataclass, field
from typing import Hashable

from .protocol import HEADER_SIZE, PacketHeader, unpack_header


@dataclass
class FrameRecord:
    addr: tuple
    header: PacketHeader
    chunks: dict[int, bytes] = field(default_factory=dict)
    first_seen: float = field(default_factory=time.monotonic)
    last_seen: float = field(default_factory=time.monotonic)

    @property
    def seq(self) -> int:
        return self.header.seq

    @property
    def ptype(self) -> int:
        return self.header.ptype

    @property
    def width(self) -> int:
        return self.header.width

    @property
    def height(self) -> int:
        return self.header.height

    @property
    def channels(self) -> int:
        return self.header.channels

    @property
    def chunk_size(self) -> int:
        return self.header.chunk_size

    @property
    def total(self) -> int:
        return self.header.total

    @property
    def payload_len(self) -> int:
        return self.header.payload_len

    @property
    def ts_ms(self) -> int:
        return self.header.ts_ms

    @property
    def checksum(self) -> int:
        return self.header.checksum

    @property
    def complete(self) -> bool:
        return len(self.chunks) >= self.total and self.total > 0

    def missing(self) -> list[int]:
        return [i for i in range(self.total) if i not in self.chunks]

    def assemble(self) -> bytes:
        out = bytearray(self.payload_len)
        for idx, chunk in self.chunks.items():
            offset = idx * self.chunk_size
            if offset >= self.payload_len:
                continue
            end = min(offset + len(chunk), self.payload_len)
            out[offset:end] = chunk[: end - offset]
        return bytes(out)


class FrameAssembler:
    """Collect datagrams by (source, seq, type) until a frame is complete."""

    def __init__(self, timeout_s: float = 5.0, partial_timeout_s: float = 0.8) -> None:
        self.timeout_s = timeout_s
        self.partial_timeout_s = partial_timeout_s
        self.buffers: dict[Hashable, FrameRecord] = {}

    def add(
        self, data: bytes, addr: tuple, now: float | None = None
    ) -> tuple[FrameRecord, bytes] | None:
        header = unpack_header(data)
        if header is None:
            return None
        now = time.monotonic() if now is None else now
        payload = data[HEADER_SIZE:]

        key = (addr[0], addr[1], header.seq, header.ptype)
        record = self.buffers.get(key)
        if record is None:
            record = FrameRecord(addr=addr, header=header, first_seen=now, last_seen=now)
            self.buffers[key] = record

        record.chunks[header.idx] = payload
        record.last_seen = now

        if not record.complete:
            return None

        raw = record.assemble()
        del self.buffers[key]
        if (zlib.crc32(raw) & 0xFFFFFFFF) != record.checksum:
            return None
        return record, raw

    def expire(self, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        stale = [k for k, r in self.buffers.items() if now - r.last_seen > self.timeout_s]
        for key in stale:
            del self.buffers[key]
        return len(stale)

    def finalize_stale(
        self, now: float | None = None
    ) -> list[tuple[FrameRecord, bytes, bool]]:
        """Return frames that are done arriving.

        Complete frames are normally emitted by ``add``; this catches frames
        that never completed because real UDP lost some datagrams. Missing
        chunks are left as zeros and flagged so the server can still apply
        reconstruction and keep the stream flowing.
        """
        now = time.monotonic() if now is None else now
        ready: list[tuple[FrameRecord, bytes, bool]] = []
        for key, record in list(self.buffers.items()):
            if now - record.last_seen < self.partial_timeout_s:
                continue
            raw = record.assemble()
            ready.append((record, raw, record.complete))
            del self.buffers[key]
        return ready

    def __len__(self) -> int:
        return len(self.buffers)
