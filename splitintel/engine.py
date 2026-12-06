"""Gateway + inference engine for the live path.

A frame arrives from the Pi already fully reassembled. The engine emulates the
network gateway (choosing which chunks the gateway would have dropped), then
reconstructs the payload and classifies it. Everything runs on the laptop; the
Pi only captures and transmits.
"""

from __future__ import annotations

import base64
import io
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import policies
from .assembler import FrameRecord
from .classifier import Classifier
from .protocol import decode_payload, to_uint8_rgb
from .reconstruct import reconstruct
from .store import MetricsStore


COLOR_FIXES = ("none", "swap", "invert", "swap_invert")


@dataclass
class Settings:
    policy: str = "importance"
    drop_rate: float = 0.2
    reconstruct: str = "nearest"
    classify_clean: bool = False
    color_fix: str = "swap"

    def to_dict(self) -> dict:
        return {
            "policy": self.policy,
            "drop_rate": self.drop_rate,
            "reconstruct": self.reconstruct,
            "classify_clean": self.classify_clean,
            "color_fix": self.color_fix,
        }

    def validate(self) -> None:
        if self.policy not in policies.POLICIES:
            raise ValueError(f"policy must be one of {policies.POLICIES}")
        if self.reconstruct not in policies.RECONSTRUCTIONS:
            raise ValueError(
                f"reconstruct must be one of {policies.RECONSTRUCTIONS}"
            )
        if self.color_fix not in COLOR_FIXES:
            raise ValueError(f"color_fix must be one of {COLOR_FIXES}")
        if not 0.0 <= self.drop_rate <= 1.0:
            raise ValueError("drop_rate must be in [0, 1]")


def apply_color_fix(rgb: np.ndarray, mode: str) -> np.ndarray:
    if mode == "swap":
        return np.ascontiguousarray(rgb[:, :, ::-1])
    if mode == "invert":
        return (255 - rgb).astype(np.uint8)
    if mode == "swap_invert":
        return (255 - rgb[:, :, ::-1]).astype(np.uint8)
    return rgb


def _encode_jpeg(rgb: np.ndarray, max_side: int = 480, quality: int = 75) -> str:
    image = Image.fromarray(np.ascontiguousarray(rgb[:, :, :3]), mode="RGB")
    if max(image.size) > max_side:
        scale = max_side / float(max(image.size))
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        image = image.resize(size, Image.BILINEAR)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


@dataclass
class Stats:
    frames: int = 0
    packets: int = 0
    dropped: int = 0
    fps: float = 0.0
    last_latency_ms: float = 0.0
    avg_latency_ms: float = 0.0
    _times: deque = field(default_factory=lambda: deque(maxlen=60))
    _latencies: deque = field(default_factory=lambda: deque(maxlen=120))

    def to_dict(self) -> dict:
        avg = float(np.mean(self._latencies)) if self._latencies else 0.0
        return {
            "frames": self.frames,
            "packets": self.packets,
            "dropped": self.dropped,
            "packet_drop_rate": (self.dropped / self.packets) if self.packets else 0.0,
            "fps": self.fps,
            "last_latency_ms": self.last_latency_ms,
            "avg_latency_ms": avg,
        }


class InferenceEngine:
    def __init__(
        self,
        settings: Settings,
        store: MetricsStore | None = None,
        classifier: Classifier | None = None,
        seed: int | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.classifier = classifier or Classifier("none")
        self.rng = np.random.default_rng(seed)
        self.stats = Stats()

    def update_settings(self, **changes) -> Settings:
        for key, value in changes.items():
            if value is None:
                continue
            if not hasattr(self.settings, key):
                continue
            setattr(self.settings, key, value)
        self.settings.validate()
        return self.settings

    @staticmethod
    def _chunks_per_row(record: FrameRecord) -> int:
        itemsize = 4 if record.ptype == 2 else 1
        row_stride = record.width * record.channels * itemsize
        chunk_size = record.chunk_size
        if chunk_size and row_stride % chunk_size == 0:
            return row_stride // chunk_size
        return 0

    def process(self, record: FrameRecord, raw: bytes) -> dict:
        started = time.monotonic()
        header = record.header

        importance = policies.chunk_importance(
            record.chunks, record.total, record.ptype
        )
        survivors = policies.choose_survivors(
            self.settings.policy,
            self.settings.drop_rate,
            importance,
            self.rng,
        )
        packet_stats = policies.survivor_stats(record.total, survivors)

        recon_bytes = reconstruct(
            record.chunks,
            payload_len=record.payload_len,
            chunk_size=record.chunk_size,
            total=record.total,
            survivors=survivors,
            strategy=self.settings.reconstruct,
            channels=record.channels,
            ptype=record.ptype,
            chunks_per_row=self._chunks_per_row(record),
        )

        clean_array = decode_payload(raw, header)
        recon_array = decode_payload(recon_bytes, header)
        clean_rgb = apply_color_fix(to_uint8_rgb(clean_array), self.settings.color_fix)
        recon_rgb = apply_color_fix(to_uint8_rgb(recon_array), self.settings.color_fix)

        prediction = self.classifier.predict(recon_rgb)
        clean_prediction = (
            self.classifier.predict(clean_rgb)
            if self.settings.classify_clean
            else None
        )

        latency_ms = (record.last_seen - record.first_seen) * 1000.0
        processing_ms = (time.monotonic() - started) * 1000.0
        latency_ms += processing_ms

        self.stats.frames += 1
        self.stats.packets += record.total
        self.stats.dropped += packet_stats["dropped"]
        now = time.monotonic()
        self.stats._times.append(now)
        if len(self.stats._times) > 1:
            span = self.stats._times[-1] - self.stats._times[0]
            self.stats.fps = (
                (len(self.stats._times) - 1) / span if span > 0 else 0.0
            )
        self.stats._latencies.append(latency_ms)
        self.stats.last_latency_ms = latency_ms

        result = {
            "type": "frame",
            "received_at": time.time(),
            "seq": record.seq,
            "source": {"host": record.addr[0], "port": record.addr[1]},
            "frame": {
                "width": record.width,
                "height": record.height,
                "channels": record.channels,
                "ptype": record.ptype,
            },
            "settings": self.settings.to_dict(),
            "packets": packet_stats,
            "partial": not record.complete,
            "latency_ms": round(latency_ms, 2),
            "processing_ms": round(processing_ms, 2),
            "clean_image": _encode_jpeg(clean_rgb),
            "recon_image": _encode_jpeg(recon_rgb),
            "prediction": prediction,
            "clean_prediction": clean_prediction,
            "stats": self.stats.to_dict(),
            "model": self.classifier.info,
        }

        if self.store is not None:
            try:
                result["id"] = self.store.insert(
                    {
                        "received_at": result["received_at"],
                        "seq": record.seq,
                        "width": record.width,
                        "height": record.height,
                        "channels": record.channels,
                        "ptype": record.ptype,
                        "policy": self.settings.policy,
                        "drop_rate": self.settings.drop_rate,
                        "reconstruct": self.settings.reconstruct,
                        "packets_total": packet_stats["total"],
                        "packets_received": packet_stats["received"],
                        "packets_dropped": packet_stats["dropped"],
                        "latency_ms": latency_ms,
                        "label": prediction["label"] if prediction else None,
                        "confidence": prediction["confidence"] if prediction else None,
                    }
                )
            except Exception:
                pass

        return result
