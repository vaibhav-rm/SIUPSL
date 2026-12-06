"""Raspberry Pi CSI camera capture via Picamera2 (Pi Camera Rev 1.3 / OV5647 etc.)."""

from __future__ import annotations

import numpy as np


class PiCamera2Capture:
    def __init__(self, width: int = 160, height: int = 120):
        self.width = width
        self.height = height
        self.picam2 = None

    def open(self) -> None:
        from picamera2 import Picamera2  # type: ignore

        self.picam2 = Picamera2()
        config = self.picam2.create_still_configuration(
            main={"size": (self.width, self.height), "format": "RGB888"}
        )
        self.picam2.configure(config)
        self.picam2.start()

    def close(self) -> None:
        if self.picam2 is not None:
            self.picam2.stop()
            self.picam2.close()
            self.picam2 = None

    def __enter__(self) -> "PiCamera2Capture":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def capture_rgb(self) -> np.ndarray:
        if self.picam2 is None:
            self.open()
        frame = self.picam2.capture_array()
        # Picamera2 RGB888 gives HxWx3 uint8.
        return np.asarray(frame, dtype=np.uint8)
