"""Optional image classifier.

Uses torch + torchvision MobileNetV2 (ImageNet weights) when available. If the
model cannot be loaded (no torch, no weights, offline), the server still runs
and reports that classification is unavailable instead of failing the stream.
"""

from __future__ import annotations

import threading

import numpy as np


class Classifier:
    def __init__(self, model: str = "auto") -> None:
        self.model_name = "none"
        self.available = False
        self.error: str | None = None
        self._model = None
        self._transform = None
        self._labels: list[str] | None = None
        self._lock = threading.Lock()
        self._load(model)

    @property
    def info(self) -> dict:
        return {
            "name": self.model_name,
            "available": self.available,
            "error": self.error,
        }

    def _load(self, model: str) -> None:
        if model == "none":
            return
        try:
            import torch  # noqa: F401
            import torchvision
        except Exception as exc:  # pragma: no cover - environment dependent
            self.error = f"torch/torchvision unavailable: {exc}"
            return

        name = "mobilenet_v2" if model in ("auto", "mobilenet") else model
        try:
            if name == "mobilenet_v2":
                weights = torchvision.models.MobileNet_V2_Weights.IMAGENET1K_V1
                net = torchvision.models.mobilenet_v2(weights=weights)
            elif name == "efficientnet_b0":
                weights = torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1
                net = torchvision.models.efficientnet_b0(weights=weights)
            elif name == "resnet50":
                weights = torchvision.models.ResNet50_Weights.IMAGENET1K_V2
                net = torchvision.models.resnet50(weights=weights)
            else:
                self.error = f"unknown model: {model}"
                return
            net.eval()
            self._model = net
            self._labels = list(weights.meta["categories"])
            self._transform = weights.transforms()
            self.model_name = name
            self.available = True
        except Exception as exc:  # pragma: no cover - network/weights dependent
            self.error = f"could not load {name} weights: {exc}"

    def predict(self, rgb: np.ndarray, topk: int = 5) -> dict | None:
        if not self.available or self._model is None:
            return None
        from PIL import Image
        import torch

        image = Image.fromarray(np.ascontiguousarray(rgb[:, :, :3]), mode="RGB")
        tensor = self._transform(image).unsqueeze(0)
        with self._lock, torch.no_grad():
            logits = self._model(tensor)[0]
            probs = torch.softmax(logits, dim=0)
            values, indices = torch.topk(probs, k=min(topk, probs.numel()))
        top5 = [
            {"label": self._labels[int(i)], "confidence": float(v)}
            for v, i in zip(values, indices)
        ]
        return {
            "label": top5[0]["label"],
            "confidence": top5[0]["confidence"],
            "top5": top5,
        }
