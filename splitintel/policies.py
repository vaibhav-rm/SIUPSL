"""Gateway dropping policies, shared conceptually with the research code.

Policy names accepted by the dashboard:

    none                  keep every chunk
    random                drop uniformly at random
    burst                 drop one contiguous burst
    importance            drop the lowest-importance chunks (rank based)
    importance_threshold   drop chunks below an importance quantile
    hybrid                mix of random + burst + importance
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

POLICIES = (
    "none",
    "random",
    "burst",
    "importance",
    "importance_threshold",
    "hybrid",
)

RECONSTRUCTIONS = ("zero", "mean", "nearest", "blend")


def chunk_importance(
    chunks: Mapping[int, bytes], total: int, ptype: int
) -> np.ndarray:
    """Importance = byte variance (uint8) or RMS magnitude (float32)."""
    importance = np.zeros(total, dtype=np.float64)
    dtype = np.float32 if ptype == 2 else np.uint8
    for idx, chunk in chunks.items():
        if idx >= total or not chunk:
            continue
        values = np.frombuffer(chunk, dtype=dtype).astype(np.float64)
        if values.size == 0:
            continue
        if ptype == 2:
            importance[idx] = float(np.sqrt(np.mean(values * values)))
        else:
            importance[idx] = float(np.var(values))
    return importance


def choose_survivors(
    policy: str,
    drop_rate: float,
    importance: np.ndarray,
    rng: np.random.Generator,
) -> set[int]:
    total = len(importance)
    if total == 0:
        return set()
    drop_rate = float(np.clip(drop_rate, 0.0, 1.0))
    policy = policy if policy in POLICIES else "importance"

    if policy == "none" or drop_rate <= 0.0:
        return set(range(total))
    if drop_rate >= 1.0:
        return set()

    n_drop = int(round(drop_rate * total))
    n_drop = max(0, min(total, n_drop))
    if n_drop == 0:
        return set(range(total))

    if policy == "random":
        dropped = set(rng.choice(total, size=n_drop, replace=False).tolist())
    elif policy == "burst":
        start = int(rng.integers(0, max(1, total - n_drop + 1)))
        dropped = set(range(start, start + n_drop))
    elif policy == "importance_threshold":
        threshold = float(np.quantile(importance, drop_rate))
        dropped = {i for i in range(total) if importance[i] <= threshold}
        if not dropped:
            dropped = set(np.argsort(importance)[:n_drop].tolist())
    elif policy == "hybrid":
        n_random = int(round(n_drop * 0.4))
        n_burst = int(round(n_drop * 0.3))
        n_importance = max(0, n_drop - n_random - n_burst)
        dropped = set(rng.choice(total, size=n_random, replace=False).tolist())
        start = int(rng.integers(0, max(1, total - n_burst + 1)))
        dropped |= set(range(start, start + n_burst))
        remaining = [i for i in range(total) if i not in dropped]
        if n_importance and remaining:
            order = sorted(remaining, key=lambda i: importance[i])
            dropped |= set(order[:n_importance])
    else:  # "importance"
        order = np.argsort(importance)  # ascending: least important first
        dropped = set(order[:n_drop].tolist())

    return set(range(total)) - dropped


def survivor_stats(total: int, survivors: set[int]) -> dict:
    received = len(survivors)
    dropped = total - received
    return {
        "total": total,
        "received": received,
        "dropped": dropped,
        "drop_rate": (dropped / total) if total else 0.0,
    }
