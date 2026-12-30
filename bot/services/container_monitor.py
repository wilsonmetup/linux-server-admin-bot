"""
CPU and memory of each container against its own limits, read from the cgroup files of the host.
Docker tells the CPU limit only in inspect, which stays closed because it returns the env secrets.
"""
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from bot.services.docker_manager import DockerManager
from config import get_logger

logger = get_logger(__name__)

SHARED_SECONDS = 10


@dataclass
class ContainerLoad:
    """Usage of a running container; without a limit of its own, the limit is the whole server."""

    name: str
    cpu_percent: Optional[float]
    cpus: float
    cpu_limited: bool
    memory_used: int
    memory_limit: int
    memory_limited: bool
    id: str = ""

    @property
    def memory_percent(self) -> float:
        return 100 * self.memory_used / self.memory_limit


@dataclass
class MemoryReading:
    used: int
    limit: int
    limited: bool
    at: datetime


@dataclass
class OomKills:
    """What the kernel counters say about a container after an OOM."""

    own_limit: Optional[bool]
    certain: bool
    scope: Optional[int] = None


class ContainerMonitor:
    """The calls block: from the bot, run them in a thread."""

    def __init__(self, docker: DockerManager, cgroup_dir: str) -> None:
        self.docker = docker
        self.root = Path(cgroup_dir)
        self._names: Dict[str, str] = {}
        self._cpu_before: Dict[str, Tuple[int, float]] = {}
        self._memory: Dict[str, MemoryReading] = {}
        self._events: Dict[Path, Tuple[Optional[int], int, int]] = {}
        self._scopes: Dict[str, Optional[int]] = {}
        self._shared: Tuple[float, bool] = (float("-inf"), False)
        self._told_missing = False
        self._lock = threading.RLock()

    def read(self) -> List[ContainerLoad]:
        """Usage of the running containers; the CPU is the average since the previous call, None the first time."""
        self._names = self.docker.running_names()
        for known in (self._cpu_before, self._memory, self._scopes):
            for cid in set(known) - set(self._names):
                del known[cid]
        self.sample_memory()
        loads = [load for load in map(self._load, self._names) if load]
        if self._names and not loads and not self._told_missing:
            self._told_missing = True
            logger.warning(f"No container found under {self.root}: container CPU and memory are not checked")
        return loads

    def sample_memory(self) -> None:
        """Keep a recent memory reading of the known containers, to show what came before an OOM."""
        with self._lock:
            self._sample_memory()

    def _sample_memory(self) -> None:
        for cid in list(self._names):
            folder = self._folder(cid)
            reading = folder and self._read_memory(folder)
            if reading:
                self._memory[cid] = reading
                self._scopes[cid] = self._inode(folder)
                self._follow(folder)
                self._follow(folder.parent)

    def last_memory(self, cid: str) -> Optional[MemoryReading]:
        return self._memory.get(cid)

    def explain_kill(self, cid: str) -> OomKills:
        """
        Tell if the container hit its own limit or the server ran out of memory. To be called as soon as it happens.
        If the container is already gone, so are its counters: then the ones of the parent answer, for all together.
        """
        with self._lock:
            return self._explain_kill(cid)

    def _explain_kill(self, cid: str) -> OomKills:
        folder, scope = self._folder(cid), self._scopes.get(cid)
        ooms, kills = self._take_rise(folder) if folder else (0, 0)
        shared = [self._take_rise(p) for p in (self.root / "system.slice", self.root / "docker") if p.is_dir()]
        if any(rise[1] > 0 for rise in shared):
            self._shared = (time.monotonic(), any(rise[0] > 0 for rise in shared))
        if kills > 0:
            return OomKills(own_limit=ooms > 0, certain=True, scope=scope)
        recent = time.monotonic() - self._shared[0] <= SHARED_SECONDS
        return OomKills(own_limit=self._shared[1] if recent else None, certain=False, scope=scope)

    def restarted(self, cid: str, scope: Optional[int]) -> bool:
        """A restart gives the container a new cgroup folder."""
        folder = self._folder(cid)
        if folder is None:
            return False
        if scope is None:
            return (self._read_events(folder) or (0, 0))[1] == 0
        return self._inode(folder) != scope

    def _follow(self, folder: Path) -> None:
        """Move the starting point ahead, except when a kill is there and its event is still to come."""
        if folder not in self._events or self._rise(folder)[1] == 0:
            self._mark(folder)

    def _mark(self, folder: Path) -> None:
        self._events[folder] = (self._inode(folder), *(self._read_events(folder) or (0, 0)))

    def _take_rise(self, folder: Path) -> Tuple[int, int]:
        rise = self._rise(folder)
        self._mark(folder)
        return rise

    @staticmethod
    def _inode(folder: Path) -> Optional[int]:
        try:
            return folder.stat().st_ino
        except OSError:
            return None

    def _rise(self, folder: Path) -> Tuple[int, int]:
        """A new folder on the same path is a restart: its counters start from zero."""
        ooms, kills = self._read_events(folder) or (0, 0)
        inode, ooms_before, kills_before = self._events.get(folder, (None, 0, 0))
        if inode != self._inode(folder) or kills < kills_before:
            return ooms, kills
        return ooms - ooms_before, kills - kills_before

    def _folder(self, cid: str) -> Optional[Path]:
        for folder in (self.root / "system.slice" / f"docker-{cid}.scope", self.root / "docker" / cid):
            if folder.is_dir():
                return folder
        return None

    def _load(self, cid: str) -> Optional[ContainerLoad]:
        folder, memory = self._folder(cid), self._memory.get(cid)
        if folder is None or memory is None:
            return None
        try:
            quota, period = (folder / "cpu.max").read_text().split()
            limited = quota != "max"
            cpus = int(quota) / int(period) if limited else float(os.cpu_count() or 1)
            used, now = self._numbers(folder / "cpu.stat")["usage_usec"], time.monotonic()
        except (OSError, ValueError, KeyError):
            return None
        before, self._cpu_before[cid] = self._cpu_before.get(cid), (used, now)
        percent = None
        if before and used >= before[0] and now > before[1]:
            percent = min(100.0, 100 * (used - before[0]) / ((now - before[1]) * 1_000_000 * cpus))
        return ContainerLoad(
            self._names[cid], percent, cpus, limited, memory.used, memory.limit, memory.limited, cid
        )

    def _read_memory(self, folder: Path) -> Optional[MemoryReading]:
        """The file cache is left out: the kernel frees it before killing, and a database always fills it."""
        try:
            stat = self._numbers(folder / "memory.stat")
            cache = stat.get("inactive_file", 0) + stat.get("active_file", 0)
            used = max(0, int((folder / "memory.current").read_text()) - cache)
            limit = (folder / "memory.max").read_text().strip()
        except (OSError, ValueError):
            return None
        limited = limit != "max"
        total = int(limit) if limited else psutil.virtual_memory().total
        return MemoryReading(used, total, limited, datetime.now())

    def _read_events(self, folder: Path) -> Optional[Tuple[int, int]]:
        try:
            events = self._numbers(folder / "memory.events")
            return events["oom"], events["oom_kill"]
        except (OSError, ValueError, KeyError):
            return None

    @staticmethod
    def _numbers(path: Path) -> Dict[str, int]:
        return {key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())}
