import numpy as np

from splitintel.assembler import FrameRecord
from splitintel.classifier import Classifier
from splitintel.engine import InferenceEngine, Settings
from splitintel.protocol import HEADER_SIZE, build_datagrams, unpack_header


def _record(array, mtu=128):
    datagrams = build_datagrams(array, seq=3, ts_ms=1, mtu_payload=mtu)
    header = unpack_header(datagrams[0])
    chunks = {i: d[HEADER_SIZE:] for i, d in enumerate(datagrams)}
    raw = b"".join(chunks[i] for i in range(len(chunks)))
    return FrameRecord(addr=("127.0.0.1", 5005), header=header, chunks=chunks), raw


def test_engine_runs_without_model():
    array = np.random.default_rng(0).integers(0, 255, (48, 64, 3), dtype=np.uint8)
    record, raw = _record(array)
    engine = InferenceEngine(
        Settings(policy="importance", drop_rate=0.3, reconstruct="nearest"),
        classifier=Classifier("none"),
    )
    result = engine.process(record, raw)

    assert result["type"] == "frame"
    assert result["packets"]["total"] == record.total
    assert result["packets"]["dropped"] > 0
    assert result["recon_image"].startswith("data:image/jpeg;base64,")
    assert result["clean_image"].startswith("data:image/jpeg;base64,")
    assert result["prediction"] is None
    assert result["model"]["available"] is False
    assert result["stats"]["frames"] == 1


def test_engine_random_policy_drops_fraction():
    array = np.zeros((32, 32, 3), dtype=np.uint8)
    record, raw = _record(array, mtu=64)
    engine = InferenceEngine(
        Settings(policy="random", drop_rate=0.5, reconstruct="zero"),
        classifier=Classifier("none"),
        seed=0,
    )
    result = engine.process(record, raw)
    expected = round(0.5 * record.total)
    assert abs(result["packets"]["dropped"] - expected) <= 1


def test_engine_none_policy_keeps_all():
    array = np.zeros((32, 32, 3), dtype=np.uint8)
    record, raw = _record(array, mtu=64)
    engine = InferenceEngine(
        Settings(policy="none", drop_rate=0.9, reconstruct="mean"),
        classifier=Classifier("none"),
    )
    result = engine.process(record, raw)
    assert result["packets"]["dropped"] == 0
