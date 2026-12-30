"""
Read-only view of Docker.
Uses only calls the socket proxy allows: /containers/<id>/json is never read, it exposes the env secrets.
"""
import json
import re
import zlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Iterator, List, Optional

import docker

from config import get_logger

logger = get_logger(__name__)

LOG_WINDOWS = (30, 600)


class DockerUnavailable(Exception):
    """Docker did not answer: not the same as having no containers."""


@dataclass
class ContainerInfo:
    """Container information."""
    id: str
    short_id: str
    name: str
    image: str
    status: str
    project: str = ""
    health: Optional[str] = None
    ports: Optional[str] = None
    service: str = ""
    status_text: str = ""
    full_name: str = ""


@dataclass
class ContainerDetail(ContainerInfo):
    """Container information with live resource usage."""
    uptime: Optional[str] = None
    created: Optional[str] = None
    ip_address: Optional[str] = None
    cpu_percent: Optional[float] = None
    memory_mb: Optional[float] = None
    memory_limit_mb: Optional[float] = None
    memory_percent: Optional[float] = None
    processes: Optional[int] = None
    network: Optional[tuple] = None
    disk: Optional[tuple] = None


@dataclass
class Project:
    """Containers of a Compose project; the ones started without Compose have an empty name."""
    name: str
    containers: List[ContainerInfo] = field(default_factory=list)

    @property
    def key(self) -> str:
        """Short and stable: Telegram allows 64 bytes in a button."""
        return project_key(self.name)

    @property
    def running(self) -> int:
        return sum(c.status == "running" for c in self.containers)


def count_states(containers: List[ContainerInfo]) -> Dict[str, int]:
    states = Counter(c.status for c in containers)
    return {
        "running": states["running"],
        "stopped": states["exited"] + states["dead"],
        "restarting": states["restarting"],
        "unhealthy": sum(c.health == "unhealthy" for c in containers),
    }


def project_key(name: str) -> str:
    return f"{zlib.crc32(name.encode()):x}"


class DockerManager:
    """Reads container state from Docker. The calls block: from the bot, run them in a thread."""

    def __init__(self) -> None:
        self._client = None

    def _api(self):
        if self._client is None:
            self._client = docker.from_env(timeout=10)
        return self._client.api

    def _raw_containers(self) -> List[dict]:
        try:
            return self._api().containers(all=True)
        except Exception as e:
            logger.warning(f"Docker did not answer: {type(e).__name__}: {e}")
            raise DockerUnavailable from e

    def running_names(self) -> Dict[str, str]:
        """Full name of each running container, by ID."""
        return {c["Id"]: self._base_fields(c)["name"] for c in self._raw_containers() if c.get("State") == "running"}

    def states(self) -> Dict[str, str]:
        return {c["Id"]: c.get("State", "") for c in self._raw_containers()}

    def oom_events(self, since: float) -> Iterator[dict]:
        """Wait for the OOM events and give them one by one, until the connection closes."""
        api = self._api()
        filters = json.dumps({"type": ["container"], "event": ["oom"]})
        params = {"since": int(since), "filters": filters}
        with api._get(api._url("/events"), params=params, stream=True, timeout=(10, None)) as response:
            api._raise_for_status(response)
            logger.info("Listening to the OOM events of the containers")
            for line in response.iter_lines(chunk_size=None):
                if line:
                    yield json.loads(line)

    def last_log_lines(self, container_id: str, until: float, lines: int) -> List[str]:
        """
        Last lines written before a moment. Not client.api.logs(): it calls inspect.
        No tail: Docker applies it before until, and after a restart only the lines of the new start would count.
        """
        api = self._api()
        found = []
        for seconds in LOG_WINDOWS:
            params = {"stdout": 1, "stderr": 1, "since": f"{until - seconds:.3f}", "until": f"{until:.3f}"}
            response = api._get(api._url("/containers/{0}/logs", container_id), params=params)
            api._raise_for_status(response)
            text = self._without_frames(response.content).decode("utf-8", "replace")
            found = [line.rstrip() for line in text.splitlines() if line.strip()][-lines:]
            if len(found) >= lines:
                break
        return found

    @staticmethod
    def _without_frames(data: bytes) -> bytes:
        """Without a terminal Docker puts 8 bytes before each piece: stream, three zeros, length."""
        pieces, at = [], 0
        while at < len(data):
            if data[at] > 2 or data[at + 1:at + 4] != b"\0\0\0":
                return data
            end = at + 8 + int.from_bytes(data[at + 4:at + 8], "big")
            pieces.append(data[at + 8:end])
            at = end
        return b"".join(pieces)

    def list_containers(self) -> List[ContainerInfo]:
        """List all containers, running first, named after their compose service when unique in the project."""
        raw = self._raw_containers()
        services = Counter((self._label(c, "project"), self._label(c, "service")) for c in raw)
        result = []
        for c in raw:
            fields = self._base_fields(c)
            service = self._label(c, "service")
            if service and services[(self._label(c, "project"), service)] == 1:
                fields["name"] = service
            result.append(ContainerInfo(**fields))

        status_order = {
            'running': 0,
            'restarting': 1,
            'paused': 2,
            'created': 3,
            'exited': 4,
            'dead': 5,
        }
        result.sort(key=lambda c: (status_order.get(c.status, 6), c.name.lower()))
        return result

    def list_projects(self) -> List[Project]:
        """Group the containers by Compose project, the ones without a project last."""
        projects = {}
        for container in self.list_containers():
            projects.setdefault(container.project, Project(container.project)).containers.append(container)
        return sorted(projects.values(), key=lambda p: (not p.name, p.name.lower()))

    @staticmethod
    def _label(raw: dict, name: str) -> str:
        return (raw.get("Labels") or {}).get(f"com.docker.compose.{name}") or ""

    def _base_fields(self, raw: dict) -> dict:
        health = re.search(r"\((?:health: )?(healthy|unhealthy|starting)\)", raw.get("Status", ""))
        full_name = raw["Names"][0].lstrip("/") if raw.get("Names") else raw["Id"][:12]
        return {
            "id": raw["Id"],
            "short_id": raw["Id"][:12],
            "name": full_name,
            "full_name": full_name,
            "image": raw.get("Image", ""),
            "status": raw.get("State", ""),
            "project": self._label(raw, "project"),
            "service": self._label(raw, "service"),
            "status_text": raw.get("Status", ""),
            "health": health.group(1) if health else None,
            "ports": self._format_ports(raw.get("Ports") or []),
        }

    @staticmethod
    def _format_ports(ports: List[dict]) -> Optional[str]:
        """Format port mappings to readable string (at most 3, IPv4 and IPv6 merged)."""
        labels = []
        for port in ports:
            label = f"{port['PrivatePort']}/{port['Type']}"
            if port.get("PublicPort"):
                label = f"{port['PublicPort']}→{label}"
            if label not in labels:
                labels.append(label)
        return ", ".join(labels[:3]) or None

    def get_container_by_id(self, container_id: str) -> Optional[ContainerDetail]:
        """Get a container with its resource usage, None if the ID (12+ characters) is unknown."""
        if len(container_id) < 12:
            return None
        raw = next((c for c in self._raw_containers() if c["Id"].startswith(container_id)), None)
        if raw is None:
            return None

        networks = (raw.get("NetworkSettings") or {}).get("Networks") or {}
        detail = ContainerDetail(
            **self._base_fields(raw),
            uptime=raw.get("Status"),
            created=datetime.fromtimestamp(raw["Created"]).strftime("%d/%m/%Y %H:%M"),
            ip_address=next((n["IPAddress"] for n in networks.values() if n.get("IPAddress")), None),
        )
        if detail.status == "running":
            self._add_usage(detail)
        return detail

    def _add_usage(self, detail: ContainerDetail) -> None:
        try:
            stats = self._client.api.stats(detail.id, stream=False)
            cpu, before = stats["cpu_stats"], stats["precpu_stats"]
            cpu_delta = cpu["cpu_usage"]["total_usage"] - before["cpu_usage"]["total_usage"]
            system_delta = cpu.get("system_cpu_usage", 0) - before.get("system_cpu_usage", 0)
            if system_delta > 0:
                detail.cpu_percent = round(cpu_delta / system_delta * cpu.get("online_cpus", 1) * 100, 2)

            memory = stats["memory_stats"]
            used = memory["usage"] - memory.get("stats", {}).get("inactive_file", 0)
            detail.memory_mb = round(used / 1024**2, 2)
            detail.memory_limit_mb = round(memory["limit"] / 1024**2, 2)
            detail.memory_percent = round(used / memory["limit"] * 100, 2)

            detail.processes = (stats.get("pids_stats") or {}).get("current")
            networks = (stats.get("networks") or {}).values()
            if networks:
                detail.network = tuple(sum(n[k] for n in networks) for k in ("rx_bytes", "tx_bytes"))
            transfers = (stats.get("blkio_stats") or {}).get("io_service_bytes_recursive")
            if transfers:
                detail.disk = tuple(
                    sum(t["value"] for t in transfers if t["op"].lower() == op) for op in ("read", "write")
                )
        except Exception as e:
            logger.warning(f"Could not get stats for container {detail.name}: {e}")
