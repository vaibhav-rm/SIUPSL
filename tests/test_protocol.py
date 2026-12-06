import numpy as np
import pytest

from splitintel.protocol import (
    HEADER_SIZE,
    TYPE_F32,
    TYPE_U8,
    build_datagrams,
    decode_payload,
    pack_header,
    unpack_header,
)


def _roundtrip(array: np.ndarray, ptype: int, mtu: int = 128):
    datagrams = build_datagrams(array, seq=7, ts_ms=1234, mtu_payload=mtu)
    assert len(datagrams) > 1
    header = unpack_header(datagrams[0])
    assert header is not None
    assert header.seq == 7
    assert header.total == len(datagrams)
    assert header.width == array.shape[1]
    assert header.height == array.shape[0]
    assert header.channels == array.shape[2]

    payload = b"".join(d[HEADER_SIZE:] for d in datagrams)
    decoded = decode_payload(payload, header)
    return header, decoded


def test_uint8_roundtrip():
    array = np.random.default_rng(0).integers(0, 255, (24, 32, 3), dtype=np.uint8)
    header, decoded = _roundtrip(array, TYPE_U8)
    assert header.ptype == TYPE_U8
    np.testing.assert_array_equal(decoded, array)


def test_float32_roundtrip():
    array = np.random.default_rng(1).standard_normal((16, 16, 3)).astype(np.float32)
    header, decoded = _roundtrip(array, TYPE_F32)
    assert header.ptype == TYPE_F32
    np.testing.assert_allclose(decoded, array, rtol=0, atol=1e-6)


def test_header_size_is_32():
    assert HEADER_SIZE == 32


def test_rejects_bad_magic():
    good = pack_header(
        ptype=TYPE_U8,
        seq=1,
        width=2,
        height=2,
        channels=3,
        ts_ms=1,
        payload_len=12,
        chunk_size=4,
        idx=0,
        total=3,
        checksum=0,
    )
    assert unpack_header(b"XXXX" + good[4:]) is None


def test_short_datagram_ignored():
    assert unpack_header(b"OV7") is None
