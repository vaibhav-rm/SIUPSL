import numpy as np

from splitintel.assembler import FrameAssembler
from splitintel.protocol import HEADER_SIZE, build_datagrams


def test_assembler_reassembles_out_of_order():
    array = np.random.default_rng(0).integers(0, 255, (20, 24, 3), dtype=np.uint8)
    datagrams = build_datagrams(array, seq=5, ts_ms=1, mtu_payload=64)
    assembler = FrameAssembler()

    order = list(range(len(datagrams)))
    np.random.default_rng(1).shuffle(order)
    result = None
    for i in order:
        result = assembler.add(datagrams[i], ("127.0.0.1", 5005))
        if result is not None:
            break

    assert result is not None
    record, raw = result
    assert record.seq == 5
    assert record.total == len(datagrams)
    assert len(raw) == array.nbytes


def test_assembler_incomplete_returns_none():
    array = np.zeros((20, 24, 3), dtype=np.uint8)
    datagrams = build_datagrams(array, seq=1, ts_ms=1, mtu_payload=64)
    assembler = FrameAssembler()
    assert assembler.add(datagrams[0], ("127.0.0.1", 5005)) is None
    assert len(assembler) == 1


def test_assembler_drops_corrupt_frame():
    array = np.zeros((20, 24, 3), dtype=np.uint8)
    datagrams = build_datagrams(array, seq=2, ts_ms=1, mtu_payload=64)
    corrupt = bytearray(datagrams[-1])
    corrupt[-1] ^= 0xFF
    assembler = FrameAssembler()
    result = None
    for i, datagram in enumerate(datagrams):
        payload = bytes(corrupt) if i == len(datagrams) - 1 else datagram
        result = assembler.add(payload, ("127.0.0.1", 5005))
    assert result is None


def test_header_prepended():
    array = np.zeros((4, 4, 3), dtype=np.uint8)
    datagrams = build_datagrams(array, seq=0, ts_ms=0, mtu_payload=10)
    assert all(len(d) > HEADER_SIZE for d in datagrams)
