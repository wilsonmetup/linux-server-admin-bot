"""
Shape of the API answers. Times are UTC, sizes are bytes, percentages go from 0 to 100; null means not measured.
"""
import re
from datetime import datetime, timezone
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from bot.models import Alert, SystemStatus
from bot.services.container_monitor import ContainerLoad
from bot.services.docker_manager import ContainerDetail, ContainerInfo

Metric = Literal["cpu", "memory", "swap", "disk", "container_cpu", "container_memory"]
Range = Literal["1h", "6h", "24h", "7d", "30d"]
RANGE_SECONDS = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}


def utc(moment: datetime) -> datetime:
    """The services use the local time without a zone."""
    return moment.astimezone(timezone.utc)


def from_ts(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def maybe_ts(ts: Optional[float]) -> Optional[datetime]:
    return None if ts is None else from_ts(ts)


class LoginIn(BaseModel):
    init_data: str = Field(min_length=1, max_length=8192)


class SessionOut(BaseModel):
    token: str
    expires_at: datetime


class HealthOut(BaseModel):
    status: Literal["ok"] = "ok"


class CpuOut(BaseModel):
    percent: float
    cores: int
    per_core_percent: List[float]
    load_average: Optional[List[float]]


class SpaceOut(BaseModel):
    total_bytes: int
    used_bytes: int
    percent: float


class MemoryOut(SpaceOut):
    available_bytes: int


class DiskOut(SpaceOut):
    free_bytes: int
    mount_point: str


class SystemOut(BaseModel):
    collected_at: datetime
    cpu: CpuOut
    memory: MemoryOut
    swap: SpaceOut
    disk: DiskOut
    uptime_seconds: int
    boot_time: datetime

    @classmethod
    def build(cls, status: SystemStatus) -> "SystemOut":
        cpu, memory, disk = status.cpu, status.memory, status.disk
        return cls(
            collected_at=utc(status.timestamp),
            cpu=CpuOut(
                percent=cpu.percent,
                cores=cpu.count,
                per_core_percent=cpu.per_cpu,
                load_average=list(cpu.load_avg) if cpu.load_avg else None,
            ),
            memory=MemoryOut(
                total_bytes=memory.total, used_bytes=memory.used, available_bytes=memory.available, percent=memory.percent
            ),
            swap=SpaceOut(total_bytes=memory.swap_total, used_bytes=memory.swap_used, percent=memory.swap_percent),
            disk=DiskOut(
                total_bytes=disk.total, used_bytes=disk.used, free_bytes=disk.free, percent=disk.percent,
                mount_point=disk.mount_point,
            ),
            uptime_seconds=int(status.uptime_seconds),
            boot_time=utc(status.boot_time),
        )


class CountsOut(BaseModel):
    running: int
    stopped: int
    restarting: int
    unhealthy: int
    total: int


class DockerOut(BaseModel):
    available: bool
    counts: Optional[CountsOut]


class CollectorOut(BaseModel):
    working: bool
    last_sample_at: Optional[datetime]


class OverviewOut(BaseModel):
    collected_at: datetime
    system: SystemOut
    docker: DockerOut
    history: CollectorOut


class ContainerOut(BaseModel):
    """CPU and memory are measured against the limits of the container, or the whole server if it has none."""

    id: str
    name: str
    full_name: str
    image: str
    project: Optional[str]
    service: Optional[str]
    state: str
    health: Optional[str]
    exit_code: Optional[int]
    status_text: str
    ports: Optional[str]
    cpu_percent: Optional[float]
    cpu_limit_cores: Optional[float]
    memory_used_bytes: Optional[int]
    memory_limit_bytes: Optional[int]
    memory_percent: Optional[float]
    memory_limited: Optional[bool]

    @staticmethod
    def fields_of(info: ContainerInfo, load: Optional[ContainerLoad]) -> dict:
        exited = re.match(r"Exited \((\d+)\)", info.status_text)
        load = load if info.status == "running" else None
        return {
            "id": info.short_id,
            "name": info.name,
            "full_name": info.full_name,
            "image": info.image,
            "project": info.project or None,
            "service": info.service or None,
            "state": info.status,
            "health": info.health,
            "exit_code": int(exited[1]) if exited else None,
            "status_text": info.status_text,
            "ports": info.ports,
            "cpu_percent": round(load.cpu_percent, 1) if load and load.cpu_percent is not None else None,
            "cpu_limit_cores": load.cpus if load else None,
            "memory_used_bytes": load.memory_used if load else None,
            "memory_limit_bytes": load.memory_limit if load else None,
            "memory_percent": round(load.memory_percent, 1) if load else None,
            "memory_limited": load.memory_limited if load else None,
        }


class ContainersOut(BaseModel):
    usage_at: Optional[datetime]
    containers: List[ContainerOut]


class ContainerDetailOut(ContainerOut):
    collected_at: datetime
    processes: Optional[int]
    network_received_bytes: Optional[int]
    network_sent_bytes: Optional[int]
    disk_read_bytes: Optional[int]
    disk_written_bytes: Optional[int]

    @classmethod
    def build(cls, detail: ContainerDetail, load: Optional[ContainerLoad]) -> "ContainerDetailOut":
        received, sent = detail.network or (None, None)
        read, written = detail.disk or (None, None)
        return cls(
            **cls.fields_of(detail, load),
            collected_at=datetime.now(timezone.utc),
            processes=detail.processes,
            network_received_bytes=received,
            network_sent_bytes=sent,
            disk_read_bytes=read,
            disk_written_bytes=written,
        )


class PointOut(BaseModel):
    at: datetime
    avg: Optional[float]
    min: Optional[float]
    max: Optional[float]


class HistoryOut(BaseModel):
    """No points: no samples in this time. A point with null values: a hole, nothing was measured there."""

    metric: Metric
    container: Optional[str]
    unit: Literal["percent"] = "percent"
    range: Range
    start: datetime
    end: datetime
    step_seconds: int
    points: List[PointOut]


class AlertOut(BaseModel):
    type: str
    subject: Optional[str]
    percent: float
    threshold_percent: float
    detail: str
    started_at: datetime
    ended_at: Optional[datetime]

    @classmethod
    def build(cls, alert: Alert) -> "AlertOut":
        return cls(
            type=alert.alert_type.value,
            subject=alert.subject or None,
            percent=round(alert.percent, 1),
            threshold_percent=alert.threshold,
            detail=alert.detail,
            started_at=utc(alert.since),
            ended_at=utc(alert.resolved) if alert.resolved else None,
        )


class ThresholdOut(BaseModel):
    type: str
    percent: float


class AlertsOut(BaseModel):
    """The ended alerts are the ones since the bot started, at most 50: they are not saved."""

    active: List[AlertOut]
    ended: List[AlertOut]
    ended_known_since: datetime
    thresholds: List[ThresholdOut]
    check_interval_seconds: int
    silenced_until: Optional[datetime]
