"""
Read-only view of Docker.
Uses only calls the socket proxy allows: /containers/<id>/json is never read, it exposes the env secrets.
"""
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from config import get_logger

logger = get_logger(__name__)

# Try to import docker, handle if not installed
try:
    import docker
    DOCKER_SDK_AVAILABLE = True
except ImportError:
    DOCKER_SDK_AVAILABLE = False
    docker = None


@dataclass
class ContainerInfo:
    """Container information."""
    id: str
    short_id: str
    name: str
    image: str
    status: str
    health: Optional[str] = None
    ports: Optional[str] = None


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


class DockerManager:
    """Reads container state from Docker."""

    def __init__(self) -> None:
        """Initialize DockerManager."""
        self._client = None
        self._error_message: Optional[str] = None

    def is_available(self) -> bool:
        """Check if Docker answers now."""
        if not DOCKER_SDK_AVAILABLE:
            self._error_message = "Docker SDK not installed"
            return False

        try:
            if self._client is None:
                self._client = docker.from_env(timeout=10)
            self._client.ping()
            self._error_message = None
            return True
        except Exception as e:
            self._error_message = str(e)
            logger.warning(f"Docker is not available: {e}")
            return False

    def get_error_message(self) -> Optional[str]:
        """Get the error message if Docker is not available."""
        return self._error_message

    def _raw_containers(self) -> List[dict]:
        return self._client.api.containers(all=True)

    def list_containers(self) -> List[ContainerInfo]:
        """List all containers, running first, named after their compose service when that is unique."""
        if not self.is_available():
            return []

        try:
            raw = self._raw_containers()
        except Exception as e:
            logger.error(f"Error listing containers: {e}")
            return []

        services = Counter(self._service(c) for c in raw)
        result = []
        for c in raw:
            fields = self._base_fields(c)
            service = self._service(c)
            if service and services[service] == 1:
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

    @staticmethod
    def _service(raw: dict) -> Optional[str]:
        return (raw.get("Labels") or {}).get("com.docker.compose.service")

    def _base_fields(self, raw: dict) -> dict:
        health = re.search(r"\((?:health: )?(healthy|unhealthy|starting)\)", raw.get("Status", ""))
        return {
            "id": raw["Id"],
            "short_id": raw["Id"][:12],
            "name": raw["Names"][0].lstrip("/") if raw.get("Names") else raw["Id"][:12],
            "image": raw.get("Image", ""),
            "status": raw.get("State", ""),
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

    def get_container_count(self) -> dict:
        """
        Get container count summary.
        
        Returns:
            Dictionary with total, running, stopped counts
        """
        containers = self.list_containers()
        
        running = sum(1 for c in containers if c.status == 'running')
        stopped = sum(1 for c in containers if c.status in ['exited', 'dead'])
        other = len(containers) - running - stopped
        
        return {
            'total': len(containers),
            'running': running,
            'stopped': stopped,
            'other': other,
        }

    def get_status_emoji(self, status: str) -> str:
        """Get emoji for container status."""
        status_emojis = {
            'running': '🟢',
            'restarting': '🔄',
            'paused': '⏸️',
            'created': '📦',
            'exited': '🔴',
            'dead': '💀',
        }
        return status_emojis.get(status, '❓')

    def get_container_by_id(self, container_id: str) -> Optional[ContainerDetail]:
        """Get a container with its resource usage, None if the ID (12+ characters) is unknown."""
        if len(container_id) < 12 or not self.is_available():
            return None

        try:
            raw = next((c for c in self._raw_containers() if c["Id"].startswith(container_id)), None)
            if raw is None:
                return None

            networks = (raw.get("NetworkSettings") or {}).get("Networks") or {}
            detail = ContainerDetail(
                **self._base_fields(raw),
                uptime=raw.get("Status"),
                created=datetime.fromtimestamp(raw["Created"]).strftime("%Y-%m-%d %H:%M:%S"),
                ip_address=next((n["IPAddress"] for n in networks.values() if n.get("IPAddress")), None),
            )
        except Exception as e:
            logger.error(f"Error getting container {container_id}: {e}")
            return None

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
        except Exception as e:
            logger.warning(f"Could not get stats for container {detail.name}: {e}")

    def get_containers_page(self, page: int = 0, per_page: int = 10) -> tuple:
        """
        Get a page of containers.
        
        Args:
            page: Page number (0-indexed)
            per_page: Number of containers per page
            
        Returns:
            Tuple of (containers_list, total_count, total_pages)
        """
        all_containers = self.list_containers()
        total = len(all_containers)
        total_pages = (total + per_page - 1) // per_page if total > 0 else 1
        
        start = page * per_page
        end = start + per_page
        
        return all_containers[start:end], total, total_pages
