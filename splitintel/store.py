"""SQLite store for live inference metrics."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at REAL NOT NULL,
    seq INTEGER NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    channels INTEGER NOT NULL,
    ptype INTEGER NOT NULL,
    policy TEXT NOT NULL,
    drop_rate REAL NOT NULL,
    reconstruct TEXT NOT NULL,
    packets_total INTEGER NOT NULL,
    packets_received INTEGER NOT NULL,
    packets_dropped INTEGER NOT NULL,
    latency_ms REAL NOT NULL,
    label TEXT,
    confidence REAL
);
CREATE INDEX IF NOT EXISTS idx_frames_received_at ON frames(received_at);
"""


class MetricsStore:
    def __init__(self, path: str | Path = "experiments/live.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def insert(self, row: dict) -> int:
        columns = (
            "received_at",
            "seq",
            "width",
            "height",
            "channels",
            "ptype",
            "policy",
            "drop_rate",
            "reconstruct",
            "packets_total",
            "packets_received",
            "packets_dropped",
            "latency_ms",
            "label",
            "confidence",
        )
        values = tuple(row.get(c) for c in columns)
        placeholders = ",".join("?" for _ in columns)
        with self._lock:
            cur = self._conn.execute(
                f"INSERT INTO frames ({','.join(columns)}) VALUES ({placeholders})",
                values,
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM frames ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM frames").fetchone()
        return int(row["n"])

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM frames")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def touch(self) -> float:
        return time.time()
