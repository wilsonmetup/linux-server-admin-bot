"""
Unit tests for SystemMonitor service.
"""
import pytest

from bot.services import SystemMonitor


@pytest.fixture
def system_monitor():
    """Create SystemMonitor instance for testing."""
    return SystemMonitor()


def test_get_cpu_metrics(system_monitor):
    """Test CPU metrics retrieval."""
    metrics = system_monitor.get_cpu_metrics(interval=0.1)
    
    assert metrics is not None
    assert 0 <= metrics.percent <= 100
    assert metrics.count > 0
    assert len(metrics.per_cpu) == metrics.count


def test_get_memory_metrics(system_monitor):
    """Test memory metrics retrieval."""
    metrics = system_monitor.get_memory_metrics()
    
    assert metrics is not None
    assert 0 <= metrics.percent <= 100
    assert metrics.total > 0
    assert metrics.used >= 0
    assert metrics.available >= 0
    assert metrics.total_gb > 0


def test_get_disk_metrics(system_monitor):
    """Test disk metrics retrieval."""
    metrics = system_monitor.get_disk_metrics("/")
    
    assert metrics is not None
    assert 0 <= metrics.percent <= 100
    assert metrics.total > 0
    assert metrics.used >= 0
    assert metrics.free >= 0
    assert metrics.mount_point == "/"


def test_get_system_status(system_monitor):
    """Test system status retrieval."""
    status = system_monitor.get_system_status()
    
    assert status is not None
    assert status.cpu is not None
    assert status.memory is not None
    assert status.disk is not None
    assert status.uptime_seconds > 0
    assert status.boot_time is not None


def test_cpu_average_covers_the_time_between_two_calls(system_monitor, monkeypatch):
    from collections import namedtuple
    times = namedtuple("times", "user system idle iowait guest guest_nice")
    readings = iter([times(100, 0, 100, 0, 0, 0), times(130, 10, 150, 10, 20, 0)])
    monkeypatch.setattr("bot.services.system_monitor.psutil.cpu_times", lambda: next(readings))

    assert system_monitor.get_cpu_average() is None
    # 100 s passed (guest time is already inside user): 60 idle or waiting for the disk, 40 busy
    assert system_monitor.get_cpu_average() == 40.0


def test_killed_processes_come_from_the_kernel_counter(system_monitor, tmp_path):
    vmstat = tmp_path / "vmstat"
    vmstat.write_text("nr_free_pages 5\noom_kill 826\noom_kill_x 1\n")

    assert system_monitor.get_oom_kills(str(vmstat)) == 826
    assert system_monitor.get_oom_kills(str(tmp_path / "missing")) is None


def test_the_cores_and_the_total_are_measured_together(monkeypatch):
    asked = []
    monkeypatch.setattr("psutil.cpu_percent", lambda interval, percpu=False: asked.append((interval, percpu)) or [10.0, 25.0])
    metrics = SystemMonitor().get_cpu_metrics()
    assert (metrics.percent, metrics.per_cpu, asked) == (17.5, [10.0, 25.0], [(1.0, True)])
