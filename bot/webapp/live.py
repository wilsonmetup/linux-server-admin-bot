"""
Current readings for the API. They block, so they run in a thread; a short cache lets more pages share one reading.
"""
import asyncio
import time
from typing import Any, Callable, Dict, List, Optional

from bot.models import SystemStatus
from bot.services import DockerManager, MetricsSampler, SystemMonitor
from bot.services.container_monitor import ContainerLoad
from bot.services.docker_manager import ContainerDetail, ContainerInfo

FRESH_SECONDS = 5
TIMEOUT_SECONDS = 15


class _Cached:
    """One reading at a time; an error is kept as well, or a Docker that hangs would be asked by everyone in turn."""

    def __init__(self, read: Callable[[], Any]) -> None:
        self._read = read
        self._lock = asyncio.Lock()
        self._at = float("-inf")
        self._value: Any = None
        self._error: Optional[Exception] = None

    async def get(self) -> Any:
        async with self._lock:
            if time.monotonic() - self._at >= FRESH_SECONDS:
                self._value = self._error = None
                try:
                    self._value = await in_thread(self._read)
                except Exception as e:
                    self._error = e
                self._at = time.monotonic()
            if self._error:
                raise self._error
            return self._value


async def in_thread(read: Callable, *args: Any) -> Any:
    return await asyncio.wait_for(asyncio.to_thread(read, *args), TIMEOUT_SECONDS)


class LiveData:
    def __init__(self, system: SystemMonitor, docker: DockerManager, sampler: MetricsSampler) -> None:
        self.docker = docker
        self.sampler = sampler
        self._system = _Cached(system.get_system_status)
        self._containers = _Cached(docker.list_containers)

    async def system(self) -> SystemStatus:
        status: SystemStatus = await self._system.get()
        return status

    async def containers(self) -> List[ContainerInfo]:
        found: List[ContainerInfo] = await self._containers.get()
        return found

    async def container(self, container_id: str) -> Optional[ContainerDetail]:
        detail: Optional[ContainerDetail] = await in_thread(self.docker.get_container_by_id, container_id)
        return detail

    @property
    def loads(self) -> Dict[str, ContainerLoad]:
        return self.sampler.loads
