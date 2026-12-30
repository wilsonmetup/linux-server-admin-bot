"""
History of the metrics: what is written comes back, holes stay holes, old samples go away.
"""
import os
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from bot.services import DockerUnavailable, MetricsHistory, MetricsSampler, SystemMonitor
from bot.services.container_monitor import ContainerLoad
from bot.services.metrics_history import DAY, step_for

T = 1_800_000_000 // 3600 * 3600
GB = 1024**3


def host(cpu=10.0, memory=50.0):
    return {
        "cpu": cpu, "memory_used": 1, "memory_total": 2, "memory_percent": memory, "swap_used": 0, "swap_total": 0,
        "swap_percent": 0.0, "disk_used": 1, "disk_total": 4, "disk_percent": 25.0,
        "running": 3, "stopped": 0, "restarting": 0, "unhealthy": 0,
    }


@pytest.fixture
def history(tmp_path):
    return MetricsHistory(str(tmp_path / "h.sqlite3"), retention_days=30)


def test_samples_are_grouped_with_average_min_and_max(history):
    for i, cpu in enumerate([10, 20, 60]):
        history.add(T + i * 60, host(cpu=cpu), [])
    [point] = history.series("cpu", T, T + 299, 300).points
    assert (point.ts, point.avg, point.min, point.max) == (T, 30, 10, 60)


def test_a_time_without_samples_is_a_hole_and_not_a_value(history):
    history.add(T, host(), [])
    history.add(T + 240, host(), [])
    assert [p.avg for p in history.series("cpu", T, T + 240, 60).points] == [10, None, None, None, 10]


def test_the_step_in_progress_is_not_a_hole(history):
    history.add(T, host(), [])
    assert [p.ts for p in history.series("cpu", T, T + 65, 60).points] == [T]


def test_a_new_history_has_no_points(history):
    assert history.series("cpu", T, T + DAY, 300).points == []
    assert history.last_ts() is None


def test_a_cpu_not_measured_yet_is_not_zero(history):
    history.add(T, host(cpu=None), [])
    assert history.series("cpu", T, T + 59, 60).points == []
    assert history.series("memory", T, T + 59, 60).points[0].avg == 50


def test_each_container_has_its_own_series(history):
    history.add(T, host(), [("shop-api-1", 5.0, 40.0), ("shop-db-1", None, 70.0)])
    assert history.series("container_memory", T, T + 59, 60, "shop-db-1").points[0].avg == 70
    assert history.series("container_cpu", T, T + 59, 60, "shop-db-1").points == []
    assert history.series("container_memory", T, T + 59, 60, "x' OR 1=1 --").points == []


def test_only_samples_older_than_the_retention_are_deleted(history):
    for ts in (T - 30 * DAY - 1, T - 30 * DAY, T):
        history.add(ts, host(), [("a", 1.0, 1.0)])
    assert history.prune(T) == 1
    with sqlite3.connect(history.path) as db:
        for table in ("samples", "container_samples"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 2


def test_the_history_survives_a_new_bot_and_only_its_user_reads_it(history):
    history.add(T, host(), [])
    assert MetricsHistory(str(history.path), 30).last_ts() == T
    assert os.stat(history.path).st_mode & 0o077 == 0


def test_reading_while_writing_does_not_fail(history):
    errors = []

    def work(call):
        try:
            for i in range(60):
                call(i)
        except Exception as e:
            errors.append(e)

    calls = [lambda i: history.add(T + i, host(), [("a", 1.0, 1.0)])] + [lambda i: history.series("cpu", T, T + 60, 60)] * 3
    threads = [threading.Thread(target=work, args=(call,)) for call in calls]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []


@pytest.mark.parametrize("seconds, interval, step", [
    (3600, 60, 60), (21600, 60, 120), (DAY, 60, 300), (7 * DAY, 60, 3600), (30 * DAY, 60, 10800), (3600, 600, 600),
])
def test_long_times_have_longer_steps_and_never_too_many_points(seconds, interval, step):
    assert step_for(seconds, interval, 300) == step
    assert seconds / step <= 300


class _Docker:
    up = True

    def list_containers(self):
        if not self.up:
            raise DockerUnavailable
        return [SimpleNamespace(status="running", health="unhealthy"), SimpleNamespace(status="exited", health=None)]


@pytest.fixture
def sampler(history):
    load = ContainerLoad("shop-api-1", 12.0, 2, True, GB // 2, GB, True, "a" * 64)
    return MetricsSampler(SystemMonitor(), _Docker(), SimpleNamespace(read=lambda: [load]), history, 60)


def _rows(history):
    with sqlite3.connect(history.path) as db:
        return db.execute("SELECT ts, running, stopped, unhealthy FROM samples").fetchall()


def test_a_sample_a_bit_late_goes_in_its_place(sampler, history):
    for now in (T + 0.2, T + 60.9, T + 119.9):
        sampler.sample(now)
    assert [row[0] for row in _rows(history)] == [T, T + 60, T + 120]
    assert history.series("container_memory", T, T + 59, 60, "shop-api-1").points[0].avg == 50


def test_without_docker_the_server_is_still_measured_and_the_counts_are_unknown(sampler, history):
    sampler.sample(T)
    sampler.docker.up = False
    sampler.sample(T + 60)
    assert _rows(history) == [(T, 1, 1, 1), (T + 60, None, None, None)]
    assert sampler.loads == {}


async def test_an_error_of_the_database_does_not_stop_the_next_samples(sampler, history, tmp_path):
    good, history.path = history.path, tmp_path / "missing" / "h.sqlite3"
    await sampler.run()
    assert not sampler.working
    history.path = good
    await sampler.run()
    assert sampler.working and history.last_ts()


def test_a_folder_that_is_missing_is_an_error_of_the_database(tmp_path):
    with pytest.raises(sqlite3.Error):
        MetricsHistory(str(tmp_path / "none" / "h.sqlite3"), 30).last_ts()
