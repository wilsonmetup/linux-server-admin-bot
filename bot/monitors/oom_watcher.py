"""
Listens to the OOM events of Docker and prepares, for each container, a report with the cause and the last log lines.
"""
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

from bot.services.container_monitor import ContainerMonitor, MemoryReading, OomKills
from bot.services.docker_manager import DockerManager, DockerUnavailable
from bot.utils.redact import redact
from config import get_logger

logger = get_logger(__name__)

PAUSE_SECONDS = 3600
SETTLE_SECONDS = 3
RETRY_SECONDS = (5, 60)
BEFORE_START_SECONDS = 120
LOG_AFTER_SECONDS = 0.2
LOG_LINES = 12


@dataclass
class OomReport:
    name: str
    at: datetime
    kills: OomKills
    memory: Optional[MemoryReading] = None
    restarted: bool = False
    state: Optional[str] = None
    log: List[str] = field(default_factory=list)
    times: int = 1


@dataclass
class _Event:
    cid: str
    name: str
    at: float
    memory: Optional[MemoryReading]
    kills: OomKills
    times: int = 1


class OomWatcher:
    def __init__(self, docker: DockerManager, containers: ContainerMonitor) -> None:
        self.docker = docker
        self.containers = containers
        self._lock = threading.Lock()
        self._events: Dict[str, _Event] = {}
        self._reports: Dict[str, OomReport] = {}
        self._told_at: Dict[str, float] = {}
        self._names: set = set()
        self._started = 0.0

    def start(self) -> None:
        threading.Thread(target=self._listen, name="oom-events", daemon=True).start()

    def _listen(self) -> None:
        self._started = time.time()
        since, last, wait = self._started - BEFORE_START_SECONDS, 0, RETRY_SECONDS[0]
        try:
            self.containers.read()
        except DockerUnavailable:
            logger.warning("Containers not read at the start: the cause of a first OOM may be missing")
        while True:
            try:
                for event in self.docker.oom_events(since):
                    if event["timeNano"] <= last:
                        continue
                    last, since, wait = event["timeNano"], event["time"], RETRY_SECONDS[0]
                    self.on_event(event)
                logger.warning("The Docker event stream closed")
            except Exception as e:
                logger.warning(f"OOM events of the containers not available: {type(e).__name__}: {e}")
            time.sleep(wait)
            wait = min(wait * 2, RETRY_SECONDS[1])

    def on_event(self, event: dict) -> None:
        cid = event["Actor"]["ID"]
        name = event["Actor"].get("Attributes", {}).get("name") or cid[:12]
        logger.warning(f"Container out of memory: {name}")
        happened_before = event["timeNano"] / 1e9 < self._started
        kills = OomKills(own_limit=None, certain=False) if happened_before else self.containers.explain_kill(cid)
        with self._lock:
            before = self._events.get(cid)
            if before and (kills.own_limit is None or before.kills.certain):
                kills = before.kills
            self._names.add(name)
            self._events[cid] = _Event(
                cid, name, event["timeNano"] / 1e9,
                before.memory if before else self.containers.last_memory(cid),
                kills,
                before.times + 1 if before else 1,
            )

    def collect(self) -> None:
        """Turn the events into reports as soon as the container has settled: later the log would change."""
        with self._lock:
            ready = [e for e in self._events.values() if time.time() - e.at >= SETTLE_SECONDS]
            for event in ready:
                del self._events[event.cid]
        if ready:
            states = self._states()
            for event in ready:
                before = self._reports.get(event.name)
                self._reports[event.name] = OomReport(
                    event.name, datetime.fromtimestamp(event.at), event.kills, event.memory,
                    self.containers.restarted(event.cid, event.kills.scope),
                    None if states is None else states.get(event.cid, "removed"), self._log(event),
                    event.times + (before.times if before else 0),
                )
        self.containers.sample_memory()

    def due(self) -> List[OomReport]:
        """Reports to tell now, at most one an hour for each container: the ones in between are added up."""
        now = time.monotonic()
        names = [n for n in self._reports if now - self._told_at.get(n, float("-inf")) >= PAUSE_SECONDS]
        self._told_at.update(dict.fromkeys(names, now))
        return [self._reports.pop(name) for name in names]

    def take_names(self) -> List[str]:
        """Containers hit since the previous call."""
        with self._lock:
            names, self._names = sorted(self._names), set()
        return names

    def _states(self) -> Optional[Dict[str, str]]:
        try:
            return self.docker.states()
        except DockerUnavailable:
            return None

    def _log(self, event: _Event) -> List[str]:
        try:
            return [redact(line) for line in self.docker.last_log_lines(event.cid, event.at + LOG_AFTER_SECONDS, LOG_LINES)]
        except Exception as e:
            logger.warning(f"Log of {event.name} not available: {type(e).__name__}")
            return []
