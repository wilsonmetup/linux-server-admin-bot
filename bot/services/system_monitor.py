"""
System monitoring service using psutil.
"""
from datetime import datetime
from typing import Optional

import psutil

from bot.models import CPUMetrics, DiskMetrics, MemoryMetrics, SystemStatus
from config import get_logger

logger = get_logger(__name__)


class SystemMonitor:
    """Service for monitoring system resources."""

    def __init__(self) -> None:
        self._cpu_before: Optional[tuple] = None

    def get_cpu_average(self) -> Optional[float]:
        """CPU usage between the previous call and this one, None the first time."""
        times = psutil.cpu_times()
        total = sum(times) - getattr(times, "guest", 0) - getattr(times, "guest_nice", 0)
        idle = times.idle + getattr(times, "iowait", 0)
        before, self._cpu_before = self._cpu_before, (total, idle)
        if before is None or total <= before[0]:
            return None
        return round(100 * (1 - (idle - before[1]) / (total - before[0])), 1)

    def get_oom_kills(self, path: str = "/proc/vmstat") -> Optional[int]:
        """Processes the kernel killed for lack of memory since boot, None where Linux does not say it."""
        try:
            with open(path) as vmstat:
                return next((int(line.split()[1]) for line in vmstat if line.startswith("oom_kill ")), None)
        except OSError:
            return None

    def get_cpu_metrics(self, interval: float = 1.0) -> CPUMetrics:
        """
        Get CPU usage metrics.

        Args:
            interval: Measurement interval in seconds

        Returns:
            CPU metrics
        """
        try:
            per_cpu = psutil.cpu_percent(interval=interval, percpu=True)
            cpu_percent = round(sum(per_cpu) / len(per_cpu), 1)
            cpu_count = psutil.cpu_count()
            
            # CPU frequency (may not be available in all systems)
            try:
                freq = psutil.cpu_freq()
                freq_current = freq.current if freq else None
                freq_min = freq.min if freq else None
                freq_max = freq.max if freq else None
            except Exception:
                freq_current = freq_min = freq_max = None

            # Load average
            load_avg = psutil.getloadavg() if hasattr(psutil, "getloadavg") else None

            return CPUMetrics(
                percent=cpu_percent,
                count=cpu_count,
                per_cpu=per_cpu,
                frequency_current=freq_current,
                frequency_min=freq_min,
                frequency_max=freq_max,
                load_avg=load_avg,
            )
        except Exception as e:
            logger.error(f"Error getting CPU metrics: {e}")
            raise

    def get_memory_metrics(self) -> MemoryMetrics:
        """
        Get memory usage metrics.

        Returns:
            Memory metrics
        """
        try:
            mem = psutil.virtual_memory()
            swap = psutil.swap_memory()

            return MemoryMetrics(
                total=mem.total,
                available=mem.available,
                used=mem.used,
                percent=mem.percent,
                swap_total=swap.total,
                swap_used=swap.used,
                swap_percent=swap.percent,
            )
        except Exception as e:
            logger.error(f"Error getting memory metrics: {e}")
            raise

    def get_disk_metrics(self, mount_point: str = "/") -> DiskMetrics:
        """
        Get disk usage metrics.

        Args:
            mount_point: Disk mount point to check

        Returns:
            Disk metrics
        """
        try:
            disk = psutil.disk_usage(mount_point)

            return DiskMetrics(
                total=disk.total,
                used=disk.used,
                free=disk.free,
                percent=disk.percent,
                mount_point=mount_point,
            )
        except Exception as e:
            logger.error(f"Error getting disk metrics for {mount_point}: {e}")
            raise

    def get_system_status(self) -> SystemStatus:
        """
        Get overall system status.

        Returns:
            System status summary
        """
        try:
            cpu = self.get_cpu_metrics()
            memory = self.get_memory_metrics()
            disk = self.get_disk_metrics()
            boot_time = datetime.fromtimestamp(psutil.boot_time())
            uptime = (datetime.now() - boot_time).total_seconds()

            return SystemStatus(
                cpu=cpu,
                memory=memory,
                disk=disk,
                uptime_seconds=uptime,
                boot_time=boot_time,
            )
        except Exception as e:
            logger.error(f"Error getting system status: {e}")
            raise

    def get_temperature(self) -> Optional[dict]:
        """
        Get system temperature sensors (if available).

        Returns:
            Dictionary with temperature readings or None
        """
        try:
            if hasattr(psutil, "sensors_temperatures"):
                temps = psutil.sensors_temperatures()
                return temps if temps else None
            return None
        except Exception as e:
            logger.warning(f"Temperature sensors not available: {e}")
            return None

    def get_uptime_info(self) -> dict:
        """
        Get detailed uptime information.

        Returns:
            Dictionary with uptime details
        """
        try:
            boot_time = datetime.fromtimestamp(psutil.boot_time())
            uptime_seconds = (datetime.now() - boot_time).total_seconds()
            
            # Calculate uptime components
            days = int(uptime_seconds // 86400)
            hours = int((uptime_seconds % 86400) // 3600)
            minutes = int((uptime_seconds % 3600) // 60)
            
            return {
                "boot_time": boot_time,
                "uptime_seconds": uptime_seconds,
                "days": days,
                "hours": hours,
                "minutes": minutes,
            }
        except Exception as e:
            logger.error(f"Error getting uptime info: {e}")
            raise
