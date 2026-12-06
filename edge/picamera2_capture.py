"""Raspberry Pi CSI camera capture via Picamera2 (Pi Camera Rev 1.3 / OV5647 etc.).

Note: libcamera/Picamera2's `RGB888` buffer is stored with the bytes in BGR
order on little-endian machines (the DRM fourcc packs R in the high byte).
We therefore swap by default to produce true RGB. Use `channel_order="rgb"` if
your build already returns RGB, and `invert=True` if the image is a photograph
negative.
"""

from __future__ import annotations

import numpy as np


class PiCamera2Capture:
    def __init__(
        self,
        width: int = 640,
        height: int = 480,
        channel_order: str = "bgr",
        invert: bool = False,
    ):
        self.width = width
        self.height = height
        self.channel_order = channel_order
        self.invert = invert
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
        frame = np.asarray(self.picam2.capture_array(), dtype=np.uint8)
        if frame.ndim == 3 and frame.shape[2] >= 3:
            frame = frame[:, :, :3]
        if self.channel_order == "bgr":
            # memory order is B,G,R -> swap to R,G,B
            frame = frame[:, :, ::-1]
        if self.invert:
            frame = 255 - frame
        return np.ascontiguousarray(frame)
