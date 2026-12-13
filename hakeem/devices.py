from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import uuid

from fastapi import WebSocket


class DeviceUnavailable(RuntimeError):
    pass


@dataclass
class Connection:
    websocket: WebSocket
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class DeviceHub:
    """In-process phone connection and request/response bridge.

    Run a single Uvicorn worker: live WebSockets and pending calls intentionally
    live in this process. Persistent identity and permissions live in SQLite.
    """

    def __init__(self):
        self._connections: dict[str, Connection] = {}
        self._pending: dict[str, tuple[str, asyncio.Future]] = {}
        self._lock = asyncio.Lock()

    async def register(self, device_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[device_id] = Connection(websocket=websocket)

    async def unregister(self, device_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            current = self._connections.get(device_id)
            if current and current.websocket is websocket:
                self._connections.pop(device_id, None)
            abandoned = [
                call_id for call_id, (target, _) in self._pending.items()
                if target == device_id
            ]
            for call_id in abandoned:
                _, future = self._pending.pop(call_id)
                if not future.done():
                    future.set_exception(DeviceUnavailable("Device disconnected"))

    async def is_connected(self, device_id: str) -> bool:
        async with self._lock:
            return device_id in self._connections

    async def send(self, device_id: str, payload: dict) -> None:
        async with self._lock:
            connection = self._connections.get(device_id)
        if connection is None:
            raise DeviceUnavailable("Device is not connected")
        async with connection.send_lock:
            await connection.websocket.send_json(payload)

    async def invoke(
        self, device_id: str, tool_name: str, arguments: dict, timeout: float = 20.0
    ):
        call_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        async with self._lock:
            connection = self._connections.get(device_id)
            if connection is None:
                raise DeviceUnavailable("Device is not connected")
            self._pending[call_id] = (device_id, future)
        try:
            async with connection.send_lock:
                await connection.websocket.send_json({
                    "type": "tool_request",
                    "correlation_id": call_id,
                    "tool_name": tool_name,
                    "params": arguments,
                })
            return await asyncio.wait_for(future, timeout=max(1.0, min(timeout, 120.0)))
        except asyncio.TimeoutError as exc:
            raise DeviceUnavailable("Device tool timed out") from exc
        finally:
            async with self._lock:
                self._pending.pop(call_id, None)

    async def resolve(
        self, device_id: str, call_id: str, result=None, error: str | None = None
    ) -> bool:
        async with self._lock:
            pending = self._pending.get(call_id)
        if pending is None or pending[0] != device_id:
            return False
        future = pending[1]
        if future.done():
            return False
        if error:
            future.set_exception(DeviceUnavailable(error[:500]))
        else:
            future.set_result(result)
        return True
