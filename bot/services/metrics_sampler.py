"""
Takes a sample of the server and of the containers at each interval and writes it in the history.
A sample that fails is told in the log and does not stop the next ones.
"""
import asyncio
import time
from typing import Dict, List, Optional, Tuple

from bot.services.container_monitor import ContainerLoad, ContainerMonitor
from bot.services.docker_manager import DockerManager, DockerUnavailable, count_states
from bot.services.metrics_history import MetricsHistory
from bot.services.system_monitor import SystemMonitor
from config import get_logger

logger = get_logger(__name__)

PRUNE_SECONDS = 3600
NO_COUNTS = {"running": None, "stopped": None, "restarting": None, "unhealthy": None}


class MetricsSampler:
    def __init__(
        self,
        system: SystemMonitor,
        docker: DockerManager,
        containers: ContainerMonitor,
        history: MetricsHistory,
        interval: int,
    ) -> None:
        self.system = system
        self.docker = docker
        self.containers = containers
        self.history = history
        self.interval = interval
        self.loads: Dict[str, ContainerLoad] = {}
        self.loads_at: Optional[float] = None
        self.working = True
        self._pruned_at = float("-inf")

    async def run(self) -> None:
        try:
            await asyncio.to_thread(self.sample, time.time())
            self.working = True
        except Exception as e:
            self.working = False
            logger.error(f"Metrics sample not saved: {type(e).__name__}: {e}")

    def sample(self, now: float) -> None:
        # On the grid of the interval: a start a bit late must not leave a hole in the charts
        ts = round(now / self.interval) * self.interval
        cpu, memory, disk = self.system.get_cpu_average(), self.system.get_memory_metrics(), self.system.get_disk_metrics()
        counts, loads = self._containers()
        self.loads, self.loads_at = {load.id: load for load in loads}, now
        self.history.add(
            ts,
            {
                "cpu": cpu,
                "memory_used": memory.used, "memory_total": memory.total, "memory_percent": memory.percent,
                "swap_used": memory.swap_used, "swap_total": memory.swap_total, "swap_percent": memory.swap_percent,
                "disk_used": disk.used, "disk_total": disk.total, "disk_percent": disk.percent,
                **counts,
            },
            [(load.name, load.cpu_percent, load.memory_percent) for load in loads],
        )
        if time.monotonic() - self._pruned_at >= PRUNE_SECONDS:
            self.history.prune(now)
            self._pruned_at = time.monotonic()

    def _containers(self) -> Tuple[Dict[str, Optional[int]], List[ContainerLoad]]:
        try:
            return dict(count_states(self.docker.list_containers())), self.containers.read()
        except DockerUnavailable:
            return dict(NO_COUNTS), []
