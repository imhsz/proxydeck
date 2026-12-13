from __future__ import annotations

import asyncio
import platform
import socket
import time
from collections import deque

import psutil

from .schemas import HistoryPoint, HostOverview, utc_now


class SystemOverview:
    def __init__(self, history_limit: int):
        self._history: deque[HistoryPoint] = deque(maxlen=history_limit)
        self._lock = asyncio.Lock()

    @staticmethod
    def host() -> HostOverview:
        memory = psutil.virtual_memory()
        return HostOverview(
            hostname=socket.gethostname(),
            platform=platform.platform(),
            cpuPercent=psutil.cpu_percent(interval=None),
            memoryPercent=memory.percent,
            memoryUsed=memory.used,
            memoryTotal=memory.total,
            uptimeSeconds=max(0, time.time() - psutil.boot_time()),
        )

    async def sample(self, running: int) -> None:
        host = await asyncio.to_thread(self.host)
        point = HistoryPoint(
            timestamp=utc_now(),
            cpuPercent=host.cpu_percent,
            memoryPercent=host.memory_percent,
            running=running,
        )
        async with self._lock:
            self._history.append(point)

    async def history(self) -> list[HistoryPoint]:
        async with self._lock:
            return list(self._history)
