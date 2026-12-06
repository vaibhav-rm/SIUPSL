"""Wire protocol shared by the Pi edge client and the server.

Each frame / feature tensor is split into fixed-size chunks. Every datagram is
a fixed 32-byte header followed by the chunk payload:

    magic(4s) version(B) type(B) seq(H) width(H) height(H) channels(B)
    flags(B) ts_ms(I) payload_len(I) chunk_size(H) idx(H) total(H)
    checksum(I)

The checksum is the CRC32 of the fully reassembled payload, so the server can
validate a frame after all chunks arrive. Type 1 is uint8 image data
(H x W x C), type 2 is little-endian float32 tensor data.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

import numpy as np

MAGIC = b"OV76"
VERSION = 2

TYPE_U8 = 1
TYPE_F32 = 2

HEADER = struct.Struct("!4sBBHHHBBIIHHHI")
HEADER_SIZE = HEADER.size

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


@dataclass(frozen=True)
class PacketHeader:
    version: int
    ptype: int
    seq: int
    width: int
    height: int
    channels: int
    flags: int
    ts_ms: int
    payload_len: int
    chunk_size: int
    idx: int
    total: int
    checksum: int


def _u(value: int, bits: int) -> int:
    mask = (1 << bits) - 1
    value = int(value) & mask
    return value


def pack_header(
    *,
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
    flags: int = 0,
    version: int = VERSION,
) -> bytes:
    return HEADER.pack(
        MAGIC,
        _u(version, 8),
        _u(ptype, 8),
        _u(seq, 16),
        _u(width, 16),
        _u(height, 16),
        _u(channels, 8),
        _u(flags, 8),
        _u(ts_ms, 32),
        _u(payload_len, 32),
        _u(chunk_size, 16),
        _u(idx, 16),
        _u(total, 16),
        _u(checksum, 32),
    )


def unpack_header(data: bytes) -> PacketHeader | None:
    if len(data) < HEADER_SIZE:
        return None
    (
        magic,
        version,
        ptype,
        seq,
        width,
        height,
        channels,
        flags,
        ts_ms,
        payload_len,
        chunk_size,
        idx,
        total,
        checksum,
    ) = HEADER.unpack(data[:HEADER_SIZE])
    if magic != MAGIC or version != VERSION:
        return None
    return PacketHeader(
        version=version,
        ptype=ptype,
        seq=seq,
        width=width,
        height=height,
        channels=channels,
        flags=flags,
        ts_ms=ts_ms,
        payload_len=payload_len,
        chunk_size=chunk_size,
        idx=idx,
        total=total,
        checksum=checksum,
    )


def split_payload(payload: bytes, mtu_payload: int) -> list[bytes]:
    if mtu_payload <= 0:
        raise ValueError("mtu_payload must be positive")
    return [payload[i : i + mtu_payload] for i in range(0, len(payload), mtu_payload)]


def row_aligned_chunk_size(
    width: int, channels: int, itemsize: int, mtu_payload: int
) -> int:
    """Pick a chunk size that never crosses an image-row boundary and stays
    within the MTU (so datagrams are not IP-fragmented).

    Dropping such chunks removes contiguous row segments, which reconstruction
    can fill coherently instead of producing jagged mid-row byte glitches.
    """
    row_stride = int(width) * int(channels) * int(itemsize)
    if row_stride <= 0:
        return mtu_payload
    if row_stride <= mtu_payload:
        rows = max(1, mtu_payload // row_stride)
        return rows * row_stride
    # A row is larger than the MTU: use the largest divisor of the row that fits.
    for size in range(int(mtu_payload), 0, -1):
        if row_stride % size == 0:
            return size
    return mtu_payload


def build_datagrams(
    array: np.ndarray,
    *,
    seq: int,
    ts_ms: int,
    mtu_payload: int = 1400,
    ptype: int | None = None,
    row_aligned: bool = True,
) -> list[bytes]:
    """Pack an H x W x C array into datagram bytes (header + chunk)."""
    array = np.ascontiguousarray(array)
    if array.ndim != 3:
        raise ValueError(f"expected HxWxC array, got shape {array.shape}")
    height, width, channels = array.shape
    if ptype is None:
        ptype = TYPE_U8 if array.dtype == np.uint8 else TYPE_F32
    if ptype == TYPE_U8:
        wire = array.astype(np.uint8, copy=False)
    else:
        wire = array.astype("<f4", copy=False)

    payload = wire.tobytes(order="C")
    payload_len = len(payload)
    if row_aligned:
        chunk_size = row_aligned_chunk_size(
            width, channels, wire.dtype.itemsize, mtu_payload
        )
    else:
        chunk_size = mtu_payload
    chunks = split_payload(payload, chunk_size)
    total = len(chunks)
    checksum = zlib.crc32(payload) & 0xFFFFFFFF

    datagrams = []
    for idx, chunk in enumerate(chunks):
        header = pack_header(
            ptype=ptype,
            seq=seq,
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
        datagrams.append(header + chunk)
    return datagrams


def decode_payload(raw: bytes, header: PacketHeader) -> np.ndarray:
    if header.ptype == TYPE_U8:
        arr = np.frombuffer(raw, dtype=np.uint8)
        return arr.reshape(header.height, header.width, header.channels).copy()
    if header.ptype == TYPE_F32:
        arr = np.frombuffer(raw, dtype="<f4")
        return arr.reshape(header.height, header.width, header.channels).copy()
    raise ValueError(f"unknown payload type {header.ptype}")


def to_uint8_rgb(array: np.ndarray) -> np.ndarray:
    """Convert uint8 or ImageNet-normalized float data to displayable RGB."""
    if array.dtype == np.uint8:
        if array.ndim == 2:
            return np.repeat(array[:, :, None], 3, axis=2)
        return np.ascontiguousarray(array[:, :, :3])

    a = array.astype(np.float32)
    if a.ndim == 2:
        a = np.repeat(a[:, :, None], 3, axis=2)
    a = a[:, :, :3]
    if float(np.min(a)) < -0.5:
        a = a * IMAGENET_STD + IMAGENET_MEAN
    a = np.clip(a, 0.0, 1.0) * 255.0
    return a.astype(np.uint8)
