"""
Alerts of each container: CPU and memory against its own limits, and out of memory with cause and log.
"""
import time
from html import unescape
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.monitors import HealthMonitor, OomWatcher
from bot.services import AlertManager, ContainerMonitor, DockerManager, DockerUnavailable
from bot.utils.redact import redact
from config import settings

GB = 1024**3
WORKER, DB = "a" * 64, "b" * 64


class _Docker:
    def __init__(self):
        self.up, self.names, self.log = True, {WORKER: "shop-worker-1"}, ["start", "loading 5 GB"]
        self.state = {WORKER: "running", DB: "running"}

    def running_names(self):
        if not self.up:
            raise DockerUnavailable
        return dict(self.names)

    def states(self):
        return self.state

    def last_log_lines(self, cid, until, lines):
        return self.log


class _Cgroup:
    """The files of the kernel, written by the test."""

    def __init__(self, root):
        self.root = root
        self.write("", oom=0, kills=0)

    def write(self, cid, used=0, cache=0, limit="max", cpu="max 100000", usec=0, oom=0, kills=0):
        folder = self.root / "system.slice" / (f"docker-{cid}.scope" if cid else "")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "memory.events").write_text(f"low 0\nmax 9\noom {oom}\noom_kill {kills}\n")
        if cid:
            (folder / "memory.current").write_text(str(int(used + cache)))
            (folder / "memory.stat").write_text(f"anon {int(used)}\ninactive_file 0\nactive_file {int(cache)}\n")
            (folder / "memory.max").write_text(str(limit))
            (folder / "cpu.max").write_text(cpu)
            (folder / "cpu.stat").write_text(f"usage_usec {int(usec)}\nuser_usec 0\n")


@pytest.fixture
def docker():
    return _Docker()


@pytest.fixture
def cgroup(tmp_path):
    return _Cgroup(tmp_path / "cgroup")


@pytest.fixture
def bot():
    return SimpleNamespace(send_message=AsyncMock())


@pytest.fixture
def monitor(docker, cgroup, bot, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    server = SimpleNamespace(
        oom=0, get_cpu_average=lambda: 1.0,
        get_memory_metrics=lambda: SimpleNamespace(percent=1.0, used_gb=1, total_gb=30),
        get_disk_metrics=lambda: SimpleNamespace(percent=1.0, used_gb=1, total_gb=30),
    )
    server.get_oom_kills = lambda: server.oom
    containers = ContainerMonitor(docker, str(cgroup.root))
    result = HealthMonitor(
        server, AlertManager(80, 80, 90), SimpleNamespace(bot=bot), containers, OomWatcher(docker, containers)
    )
    result.outbox.chat_ids = [1]
    return result


def _sent(bot):
    return [call.kwargs["text"] for call in bot.send_message.await_args_list]


async def _checks(monitor, times):
    for _ in range(times):
        await monitor.check_system_health()


def _oom(monitor, cid=WORKER, name="shop-worker-1", ago=5):
    at = time.time() - ago
    monitor.oom_watcher.on_event(
        {"time": int(at), "timeNano": int(at * 1e9), "Actor": {"ID": cid, "Attributes": {"name": name}}}
    )


async def test_memory_over_95_percent_of_its_limit_is_told_with_the_name(monitor, cgroup, bot):
    cgroup.write(WORKER, used=0.96 * GB, limit=GB)
    await _checks(monitor, 4)

    [text] = _sent(bot)
    assert "Memoria alta in shop-worker-1: 96.0%" in text and "soglia (95%)" in text and "dedicati" in text


async def test_memory_at_95_percent_is_not_told(monitor, cgroup, bot):
    cgroup.write(WORKER, used=0.95 * GB, limit=GB)
    await _checks(monitor, 4)
    assert _sent(bot) == []


async def test_the_file_cache_of_a_database_is_not_used_memory(monitor, cgroup, bot):
    cgroup.write(WORKER, used=0.3 * GB, cache=0.68 * GB, limit=GB)
    await _checks(monitor, 4)
    assert _sent(bot) == []


@pytest.mark.parametrize("percent, told", [(99, True), (90, False)])
async def test_cpu_is_measured_on_the_cpus_of_the_container(monitor, cgroup, bot, monkeypatch, percent, told):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr("bot.services.container_monitor.time", SimpleNamespace(monotonic=lambda: clock.now))
    for i in range(5):
        clock.now = 1000 + i * 300
        cgroup.write(WORKER, used=1, limit=GB, cpu="200000 100000", usec=i * 300e6 * 2 * percent / 100)
        await _checks(monitor, 1)

    assert [("CPU alta in shop-worker-1: 99.0%" in t and "2 CPU dedicate" in t) for t in _sent(bot)] == [True] * told


async def test_two_containers_do_not_share_the_alert(monitor, docker, cgroup, bot):
    docker.names[DB] = "shop-db-1"
    for cid in (WORKER, DB):
        cgroup.write(cid, used=0.97 * GB, limit=GB)
    await _checks(monitor, 3)
    assert {t.split(" in ")[1].split(":")[0] for t in _sent(bot)} == {"shop-worker-1", "shop-db-1"}


async def test_the_alert_of_a_stopped_container_ends(monitor, docker, cgroup, bot):
    cgroup.write(WORKER, used=0.97 * GB, limit=GB)
    await _checks(monitor, 2)
    docker.names.clear()
    await _checks(monitor, 3)
    assert "Memoria tornata normale in shop-worker-1: il container non è più acceso" in _sent(bot)[1]
    assert monitor.alert_manager.subjects() == set()


async def test_docker_silent_does_not_end_the_alerts(monitor, docker, cgroup, bot):
    cgroup.write(WORKER, used=0.97 * GB, limit=GB)
    await _checks(monitor, 2)
    docker.up = False
    await _checks(monitor, 5)
    assert len(_sent(bot)) == 1


async def test_oom_for_its_own_limit(monitor, cgroup, bot):
    cgroup.write(WORKER, used=0.6 * GB, limit=GB)
    await _checks(monitor, 1)
    cgroup.write(WORKER, used=0.1 * GB, limit=GB, oom=1, kills=1)
    _oom(monitor)
    await monitor.check_container_ooms()

    [text] = _sent(bot)
    assert "Memoria esaurita in shop-worker-1" in text
    assert "<b>Causa:</b> il container ha superato il suo limite di 1.0 GB" in text
    assert "processo interno" in text and "(60%)" in text and "loading 5 GB" in text


async def test_oom_because_the_server_is_full(monitor, cgroup, bot):
    cgroup.write(WORKER, used=0.6 * GB, limit=GB, oom=3, kills=3)
    await _checks(monitor, 1)
    cgroup.write(WORKER, used=0.1 * GB, limit=GB, oom=3, kills=4)
    _oom(monitor)
    await monitor.check_container_ooms()
    assert "<b>Causa:</b> è finita la memoria del server" in _sent(bot)[0]


async def test_after_a_restart_the_cause_comes_from_the_parent_and_is_only_probable(monitor, cgroup, bot):
    cgroup.write("", oom=50, kills=20)
    cgroup.write(WORKER, used=0.6 * GB, limit=GB)
    await _checks(monitor, 1)
    (cgroup.root / "system.slice" / f"docker-{WORKER}.scope").rename(cgroup.root / "old")
    cgroup.write("", oom=51, kills=21)
    _oom(monitor)
    cgroup.write(WORKER, used=0.1 * GB, limit=GB)
    await monitor.check_container_ooms()
    assert "probabilmente il container ha superato" in _sent(bot)[0] and "si è riavviato" in _sent(bot)[0]


async def test_two_containers_dead_together_have_both_a_cause(monitor, docker, cgroup, bot):
    docker.names[DB] = "shop-db-1"
    docker.state = {WORKER: "exited", DB: "exited"}
    cgroup.write("", oom=50, kills=20)
    for cid in (WORKER, DB):
        cgroup.write(cid, used=0.6 * GB, limit=GB)
    await _checks(monitor, 1)
    cgroup.write("", oom=52, kills=22)
    for cid in (WORKER, DB):
        (cgroup.root / "system.slice" / f"docker-{cid}.scope").rename(cgroup.root / cid)
    _oom(monitor, ago=5)
    _oom(monitor, DB, "shop-db-1", ago=4)
    await monitor.check_container_ooms()
    assert ["probabilmente il container ha superato" in t and "fermo" in t for t in _sent(bot)] == [True, True]


async def test_a_loop_of_ooms_is_one_message_an_hour(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB)
    for _ in range(4):
        _oom(monitor)
        await monitor.check_container_ooms()
    assert len(_sent(bot)) == 1

    monitor.oom_watcher._told_at["shop-worker-1"] -= 3600
    await monitor.check_container_ooms()
    assert "(3 volte)" in _sent(bot)[1]


async def test_oom_during_a_silence_is_told_after_it(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB)
    monitor.silence.start(60)
    _oom(monitor)
    await monitor.check_container_ooms()
    assert _sent(bot) == []

    monitor.silence.clear()
    await monitor.check_container_ooms()
    assert "Memoria esaurita in shop-worker-1" in _sent(bot)[0]


async def test_the_server_message_names_the_containers(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB)
    await _checks(monitor, 1)
    _oom(monitor)
    monitor.system_monitor.oom = 1
    await _checks(monitor, 1)
    assert "Container coinvolti:</b> shop-worker-1" in _sent(bot)[0]


@pytest.mark.parametrize("text_line", ["<é&", "🔥"])
async def test_a_long_log_fits_in_a_telegram_message(text_line, monitor, docker, cgroup, bot):
    docker.log = [text_line * 500] * 12
    _oom(monitor)
    await monitor.check_container_ooms()
    [text] = _sent(bot)
    assert text.endswith("</pre>") and len(unescape(text).encode("utf-16-le")) / 2 < 4096


@pytest.mark.parametrize("line, secret", [
    ("url=postgresql://user:hunter2@db:5432/x", "hunter2"),
    ("Authorization: Bearer abc.def", "abc.def"),
    ('{"password": "due parole"}', "due parole"),
    ("SMTP_PASS=corta", "corta"),
    ("resetToken=xyz", "xyz"),
    ("GET /bot123456:AAH3kd93jfKD93jfkdKD93jfkd93jfKd/getMe", "AAH3kd93jfKD93jfkdKD93jfkd93jfKd"),
    (r'{"msg": "{\"password\": \"finta1\"}"}', "finta1"),
    ("Authorization: Token finto1", "finto1"),
    ("[('authorization', 'finto1')]", "finto1"),
    ("Cookie: a=1; sid=finto1", "finto1"),
    ("GET /cb?a=1&sig=finto1&code=finto2", "finto"),
    ("id AKIAABCDEFGHIJKLMNOP", "AKIA"),
    ("MIIEvQIBADANBgkqhkiG9w0BAQEFAASC+BKcwggSjAgEAAoIB/AQC7", "MIIE"),
    ("postgresql://u:pa/finto1@host/db", "finto1"),
    ("run --password finto1", "finto1"),
    ("mysql -u root -pfinto1 db", "finto1"),
    ("SMTP_PSW=finto1", "finto1"),
    ("PASSWORD=due finto1", "finto1"),
    ("using sk-proj-a1b2c3d4e5f6a1b2c3d4e5f6", "a1b2c3d4e5f6"),
])
def test_secrets_do_not_leave_with_the_log(line, secret):
    assert secret not in redact(line)


@pytest.mark.parametrize("line", [
    "[2026-12-30 11:00:01] Task agents.plan_period[7f8c1f52-0b7e-4e0f-9d3a-1f6c2b7a9e10] received in 3.2s",
    "celery@editorial-platform-worker-1 ready, 512 MB",
    "model ok input_tokens=1200 output_tokens: 300 in 4s",
    "KeyError: 'title' in /usr/local/lib/python3.11/site-packages/celery/app/trace.py line 453",
])
def test_a_normal_log_line_stays_readable(line):
    assert redact(line) == line


def test_log_pieces_are_joined_and_a_terminal_log_stays_as_it_is():
    frames = b"\x01\0\0\0\0\0\0\x05ciao\n" + b"\x02\0\0\0\0\0\0\x04a\nb\n"
    assert DockerManager._without_frames(frames) == b"ciao\na\nb\n"
    assert DockerManager._without_frames(b"ciao\n") == b"ciao\n"


def test_a_huge_word_does_not_block_the_bot():
    began = time.process_time()
    redact("a1b2" * 50_000)
    assert time.process_time() - began < 0.5


def test_the_log_is_asked_by_time_and_never_with_tail():
    asked = []

    def get(url, params):
        asked.append(params)
        return SimpleNamespace(content=b"una\n" if len(asked) == 1 else b"riga\n" * 20)

    manager = DockerManager()
    manager._client = SimpleNamespace(
        api=SimpleNamespace(_get=get, _url=lambda *a: "", _raise_for_status=lambda r: None)
    )
    assert manager.last_log_lines(WORKER, 1000.0, 12) == ["riga"] * 12
    assert [(p["since"], p["until"], "tail" in p) for p in asked] == [
        ("970.000", "1000.000", False), ("400.000", "1000.000", False),
    ]


def _restart(cgroup, **counters):
    folder = cgroup.root / "system.slice" / f"docker-{WORKER}.scope"
    folder.rename(cgroup.root / f"old{time.monotonic_ns()}")
    cgroup.write(WORKER, used=1, limit=GB, **counters)


async def test_after_a_restart_the_old_counters_do_not_change_the_cause(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB, oom=5, kills=1)
    await _checks(monitor, 1)
    _restart(cgroup, oom=2, kills=2)
    assert monitor.containers.explain_kill(WORKER).own_limit is True


async def test_an_old_limit_reached_without_kills_is_not_the_cause_of_a_later_kill(monitor, cgroup, bot):
    for counters in ({"oom": 1, "kills": 1}, {"oom": 3, "kills": 1}):
        cgroup.write(WORKER, used=1, limit=GB, **counters)
        await _checks(monitor, 1)
    cgroup.write(WORKER, used=1, limit=GB, oom=3, kills=2)
    assert monitor.containers.explain_kill(WORKER).own_limit is False


async def test_a_reading_between_the_kill_and_its_event_keeps_the_cause(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB)
    await _checks(monitor, 1)
    cgroup.write(WORKER, used=1, limit=GB, oom=1, kills=1)
    await _checks(monitor, 1)
    kills = monitor.containers.explain_kill(WORKER)
    assert (kills.own_limit, kills.certain) == (True, True)


async def test_an_oom_before_the_start_is_told_without_a_cause(monitor, cgroup, bot):
    cgroup.write(WORKER, used=1, limit=GB, oom=9, kills=9)
    monitor.oom_watcher._started = time.time()
    _oom(monitor, ago=30)
    await monitor.check_container_ooms()
    assert "non determinabile" in _sent(bot)[0]
