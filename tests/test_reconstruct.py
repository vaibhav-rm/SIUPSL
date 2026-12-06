import numpy as np

from splitintel.reconstruct import reconstruct


def _chunks(payload: bytes, chunk_size: int) -> dict[int, bytes]:
    total = (len(payload) + chunk_size - 1) // chunk_size
    return {
        i: payload[i * chunk_size : (i + 1) * chunk_size] for i in range(total)
    }


def test_zero_fill_leaves_holes():
    payload = bytes(range(20))
    chunks = _chunks(payload, 4)
    out = reconstruct(
        chunks,
        payload_len=20,
        chunk_size=4,
        total=5,
        survivors={0, 1, 4},
        strategy="zero",
        channels=1,
        ptype=1,
    )
    assert out[0:8] == payload[0:8]
    assert out[8:16] == b"\x00" * 8
    assert out[16:20] == payload[16:20]


def test_all_survivors_exact():
    payload = bytes(range(20))
    chunks = _chunks(payload, 4)
    out = reconstruct(
        chunks,
        payload_len=20,
        chunk_size=4,
        total=5,
        survivors=set(range(5)),
        strategy="nearest",
        channels=1,
        ptype=1,
    )
    assert out == payload


def test_nearest_copies_neighbour():
    payload = bytes([1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3])
    chunks = _chunks(payload, 4)
    out = reconstruct(
        chunks,
        payload_len=12,
        chunk_size=4,
        total=3,
        survivors={0, 2},
        strategy="nearest",
        channels=1,
        ptype=1,
    )
    # Middle chunk is equidistant; either neighbour is acceptable.
    assert out[4:8] in (b"\x01\x01\x01\x01", b"\x03\x03\x03\x03")


def test_mean_fills_with_constant():
    payload = np.full(12, 10, dtype=np.uint8).tobytes()
    chunks = _chunks(payload, 4)
    out = reconstruct(
        chunks,
        payload_len=12,
        chunk_size=4,
        total=3,
        survivors={0},
        strategy="mean",
        channels=1,
        ptype=1,
    )
    assert out == payload


def test_nearest_prefers_same_column_band():
    payload = bytes([10, 10, 20, 20, 30, 30, 40, 40])
    chunks = _chunks(payload, 2)
    out = reconstruct(
        chunks,
        payload_len=8,
        chunk_size=2,
        total=4,
        survivors={1, 2, 3},
        strategy="nearest",
        channels=1,
        ptype=1,
        chunks_per_row=2,
    )
    # chunk 0 (row 0, left half) should be filled from chunk 2 (row 1, left half),
    # not chunk 1 (row 0, right half).
    assert out[0:2] == bytes([30, 30])


def test_blend_averages_rows_above_and_below():
    payload = bytes([0, 0, 0, 0, 100, 100, 100, 100, 200, 200, 200, 200])
    chunks = _chunks(payload, 2)
    out = reconstruct(
        chunks,
        payload_len=12,
        chunk_size=2,
        total=6,
        survivors={0, 1, 3, 4, 5},
        strategy="blend",
        channels=1,
        ptype=1,
        chunks_per_row=2,
    )
    assert out[4:6] == bytes([100, 100])


def test_output_length_always_payload_len():
    payload = np.arange(37, dtype=np.uint8).tobytes()
    chunks = _chunks(payload, 5)
    for strategy in ("zero", "mean", "nearest"):
        out = reconstruct(
            chunks,
            payload_len=37,
            chunk_size=5,
            total=len(chunks),
            survivors={0, 3},
            strategy=strategy,
            channels=1,
            ptype=1,
        )
        assert len(out) == 37
