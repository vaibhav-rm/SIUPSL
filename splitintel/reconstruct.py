"""Reconstruct a payload from the chunks that survived the gateway."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np


def reconstruct(
    chunks: Mapping[int, bytes],
    *,
    payload_len: int,
    chunk_size: int,
    total: int,
    survivors: set[int],
    strategy: str = "zero",
    channels: int = 3,
    ptype: int = 1,
    chunks_per_row: int = 0,
) -> bytes:
    """Return a full-length payload with missing chunks filled in."""
    received = sorted(i for i in survivors if i in chunks)
    out = bytearray(payload_len)

    # Always write the survivors first.
    for idx in received:
        offset = idx * chunk_size
        if offset >= payload_len:
            continue
        chunk = chunks[idx]
        end = min(offset + len(chunk), payload_len)
        out[offset:end] = chunk[: end - offset]

    if len(received) == total or strategy == "zero":
        return bytes(out)

    if strategy == "mean":
        _fill_mean(out, chunks, received, payload_len, chunk_size, channels, ptype)
    elif strategy == "nearest":
        _fill_nearest(
            out,
            chunks,
            received,
            payload_len,
            chunk_size,
            total,
            chunks_per_row,
        )
    elif strategy == "blend":
        _fill_blend(
            out,
            chunks,
            received,
            payload_len,
            chunk_size,
            total,
            chunks_per_row,
            ptype,
        )
    return bytes(out)


def _fill_mean(
    out: bytearray,
    chunks: Mapping[int, bytes],
    received: list[int],
    payload_len: int,
    chunk_size: int,
    channels: int,
    ptype: int,
) -> None:
    if not received:
        return
    dtype = np.float32 if ptype == 2 else np.uint8
    joined = np.concatenate(
        [np.frombuffer(chunks[i], dtype=dtype) for i in received if chunks[i]]
    )
    if joined.size == 0:
        return
    if ptype == 2:
        fill = np.full(chunk_size, float(joined.mean()), dtype="<f4")
        fill_bytes = fill.tobytes()
    else:
        # Estimate a per-channel mean and tile it across the missing bytes.
        channels = max(1, channels)
        means = [
            float(joined[i::channels].mean()) if joined[i::channels].size else 0.0
            for i in range(channels)
        ]
        pattern = np.array(
            [means[i % channels] for i in range(chunk_size)], dtype=np.uint8
        )
        fill_bytes = pattern.tobytes()

    present = set(received)
    for idx in range((payload_len + chunk_size - 1) // chunk_size):
        if idx in present:
            continue
        offset = idx * chunk_size
        if offset >= payload_len:
            break
        end = min(offset + chunk_size, payload_len)
        out[offset:end] = fill_bytes[: end - offset]


def _fill_nearest(
    out: bytearray,
    chunks: Mapping[int, bytes],
    received: list[int],
    payload_len: int,
    chunk_size: int,
    total: int,
    chunks_per_row: int = 0,
) -> None:
    if not received:
        return
    present = set(received)
    for idx in range(total):
        if idx in present:
            continue
        nearest = None
        if chunks_per_row > 1:
            # Prefer the same column band in the nearest other row: copying the
            # other half of the same row would put right-column colours into
            # the left columns and look like garbage.
            column = idx % chunks_per_row
            candidates = [r for r in received if r % chunks_per_row == column]
            if candidates:
                row = idx // chunks_per_row
                nearest = min(
                    candidates, key=lambda r: abs(r // chunks_per_row - row)
                )
        if nearest is None:
            nearest = min(received, key=lambda r: abs(r - idx))
        offset = idx * chunk_size
        if offset >= payload_len:
            break
        chunk = chunks[nearest]
        end = min(offset + len(chunk), payload_len)
        out[offset:end] = chunk[: end - offset]


def _fill_blend(
    out: bytearray,
    chunks: Mapping[int, bytes],
    received: list[int],
    payload_len: int,
    chunk_size: int,
    total: int,
    chunks_per_row: int,
    ptype: int,
) -> None:
    """Average the nearest chunk above and below in the same column band.

    Vertical averaging hides the hard seams that make ``nearest`` look blocky
    while keeping real structure from both neighbours. For float payloads or
    non-row-aligned chunking there is nothing sensible to average, so fall
    back to ``nearest``.
    """
    if not received:
        return
    if ptype != 1 or chunks_per_row <= 1:
        _fill_nearest(
            out, chunks, received, payload_len, chunk_size, total, chunks_per_row
        )
        return

    present = set(received)
    by_column: dict[int, list[int]] = {}
    for idx in received:
        by_column.setdefault(idx % chunks_per_row, []).append(idx)

    for idx in range(total):
        if idx in present:
            continue
        offset = idx * chunk_size
        if offset >= payload_len:
            break
        end = min(offset + chunk_size, payload_len)
        length = end - offset
        column = idx % chunks_per_row
        row = idx // chunks_per_row

        candidates = by_column.get(column, [])
        above = [r for r in candidates if r // chunks_per_row < row]
        below = [r for r in candidates if r // chunks_per_row > row]
        upper = max(above) if above else None
        lower = min(below) if below else None

        if upper is not None and lower is not None:
            first = np.frombuffer(chunks[upper], dtype=np.uint8)[:length]
            second = np.frombuffer(chunks[lower], dtype=np.uint8)[:length]
            count = min(first.size, second.size, length)
            if count == 0:
                continue
            blended = ((first[:count].astype(np.uint16) + second[:count]) // 2).astype(
                np.uint8
            )
            out[offset : offset + count] = blended.tobytes()
        else:
            source = upper if upper is not None else lower
            if source is None:
                source = min(received, key=lambda r: abs(r - idx))
            chunk = chunks[source][:length]
            out[offset : offset + len(chunk)] = chunk
