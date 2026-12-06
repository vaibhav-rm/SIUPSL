"""FastAPI server: UDP frame ingest + gateway emulation + WebSocket dashboard."""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .assembler import FrameAssembler
from .classifier import Classifier
from .engine import InferenceEngine, Settings
from .protocol import unpack_header
from .store import MetricsStore

STATIC_DIR = Path(__file__).resolve().parent / "static"


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    udp_port: int = 5005
    policy: str = "importance"
    drop_rate: float = 0.2
    reconstruct: str = "nearest"
    color_fix: str = "swap"
    model: str = "auto"
    db: str = "experiments/live.db"
    seed: int | None = None
    classify_clean: bool = False


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)

    async def broadcast(self, message: dict) -> None:
        if not self.clients:
            return
        text = json.dumps(message)
        async with self._lock:
            clients = list(self.clients)
        dead = []
        for ws in clients:
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.clients.discard(ws)


@dataclass
class Runtime:
    engine: InferenceEngine
    assembler: FrameAssembler
    store: MetricsStore
    hub: Hub
    queue: asyncio.Queue
    executor: ThreadPoolExecutor
    packets_in: int = 0
    bad_datagrams: int = 0
    completed_frames: int = 0
    processing_errors: int = 0
    last_error: str | None = None
    last_datagram: dict | None = None
    model_info: dict = field(default_factory=dict)


class UDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    def datagram_received(self, data: bytes, addr) -> None:
        header = unpack_header(data)
        if header is None:
            self.runtime.bad_datagrams += 1
            if self.runtime.last_datagram is None:
                self.runtime.last_datagram = {
                    "bytes": len(data),
                    "magic": data[:4].decode("latin-1", "replace"),
                    "version": data[4] if len(data) > 4 else None,
                    "source": addr[0],
                }
                print(
                    f"[splitintel] rejected datagram from {addr[0]}: "
                    f"magic={self.runtime.last_datagram['magic']!r} "
                    f"version={self.runtime.last_datagram['version']} "
                    f"(server expects protocol v2; re-copy edge/ to the Pi)",
                    file=sys.stderr,
                    flush=True,
                )
            return
        self.runtime.packets_in += 1
        result = self.runtime.assembler.add(data, addr)
        if result is None:
            return
        self.runtime.completed_frames += 1
        _enqueue(self.runtime, result[0], result[1])


def _enqueue(runtime: Runtime, record, raw: bytes) -> None:
    queue = runtime.queue
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait((record, raw))
    except asyncio.QueueFull:
        pass


async def _consume(runtime: Runtime) -> None:
    loop = asyncio.get_running_loop()
    while True:
        record, raw = await runtime.queue.get()
        try:
            result = await loop.run_in_executor(
                runtime.executor, runtime.engine.process, record, raw
            )
            await runtime.hub.broadcast(result)
        except Exception as exc:  # keep the stream alive
            runtime.processing_errors += 1
            runtime.last_error = "".join(
                traceback.format_exception_only(type(exc), exc)
            ).strip()
            traceback.print_exc()
            await runtime.hub.broadcast(
                {"type": "error", "message": f"processing failed: {exc}"}
            )
        finally:
            runtime.queue.task_done()


async def _expire(runtime: Runtime) -> None:
    while True:
        await asyncio.sleep(0.4)
        for record, raw, _complete in runtime.assembler.finalize_stale():
            _enqueue(runtime, record, raw)


class SettingsUpdate(BaseModel):
    policy: str | None = None
    drop_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    reconstruct: str | None = None
    classify_clean: bool | None = None
    color_fix: str | None = None


def create_app(config: ServerConfig | None = None) -> FastAPI:
    config = config or ServerConfig()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        classifier = Classifier(config.model)
        store = MetricsStore(config.db)
        settings = Settings(
            policy=config.policy,
            drop_rate=config.drop_rate,
            reconstruct=config.reconstruct,
            classify_clean=config.classify_clean,
            color_fix=config.color_fix,
        )
        engine = InferenceEngine(
            settings, store=store, classifier=classifier, seed=config.seed
        )
        runtime = Runtime(
            engine=engine,
            assembler=FrameAssembler(timeout_s=5.0),
            store=store,
            hub=Hub(),
            queue=asyncio.Queue(maxsize=8),
            executor=ThreadPoolExecutor(max_workers=1, thread_name_prefix="infer"),
            model_info=classifier.info,
        )
        app.state.runtime = runtime
        app.state.config = config

        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: UDPProtocol(runtime),
            local_addr=(config.host, config.udp_port),
        )
        try:
            sock = transport.get_extra_info("socket")
            if sock is not None:
                import socket as _socket

                sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_RCVBUF, 8 * 1024 * 1024)
        except Exception:
            pass

        tasks = [
            asyncio.create_task(_consume(runtime)),
            asyncio.create_task(_expire(runtime)),
        ]
        app.state.udp_transport = transport
        print(
            f"[splitintel] UDP ingest listening on {config.host}:{config.udp_port} | "
            f"dashboard http://{config.host}:8000 | model={classifier.info['name']} "
            f"({classifier.info['available']})",
            flush=True,
        )
        if not classifier.available:
            print(
                f"[splitintel] classifier unavailable: {classifier.error}",
                file=sys.stderr,
                flush=True,
            )
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            transport.close()
            runtime.executor.shutdown(wait=False)
            store.close()

    app = FastAPI(title="SIUPSL live split-inference demo", lifespan=lifespan)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(str(STATIC_DIR / "index.html"))

    @app.get("/api/status")
    async def status():
        runtime: Runtime = app.state.runtime
        return {
            "settings": runtime.engine.settings.to_dict(),
            "model": runtime.model_info,
            "stats": runtime.engine.stats.to_dict(),
            "packets_in": runtime.packets_in,
            "bad_datagrams": runtime.bad_datagrams,
            "completed_frames": runtime.completed_frames,
            "processing_errors": runtime.processing_errors,
            "last_error": runtime.last_error,
            "last_datagram": runtime.last_datagram,
            "partial_frames": len(runtime.assembler),
            "udp_port": config.udp_port,
            "stored_frames": runtime.store.count(),
        }

    @app.post("/api/settings")
    async def update_settings(update: SettingsUpdate):
        runtime: Runtime = app.state.runtime
        try:
            settings = runtime.engine.update_settings(**update.model_dump())
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})
        message = {"type": "settings", "settings": settings.to_dict()}
        await runtime.hub.broadcast(message)
        return {"settings": settings.to_dict()}

    @app.get("/api/history")
    async def history(limit: int = 50):
        runtime: Runtime = app.state.runtime
        return {"rows": runtime.store.recent(limit=max(1, min(limit, 500)))}

    @app.post("/api/reset")
    async def reset():
        runtime: Runtime = app.state.runtime
        runtime.store.clear()
        runtime.engine.stats = type(runtime.engine.stats)()
        runtime.packets_in = 0
        return {"ok": True}

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        runtime: Runtime = app.state.runtime
        await runtime.hub.connect(ws)
        try:
            await ws.send_text(
                json.dumps(
                    {
                        "type": "hello",
                        "settings": runtime.engine.settings.to_dict(),
                        "model": runtime.model_info,
                        "stats": runtime.engine.stats.to_dict(),
                    }
                )
            )
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            await runtime.hub.disconnect(ws)

    return app
