"""
What reaches the chat, and when: alerts, killed processes, silence, delivery with Telegram unreachable.
"""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from telegram.error import BadRequest, NetworkError, RetryAfter, TimedOut

from bot.monitors import HealthMonitor
from bot.services import AlertManager
from config import settings


def _caused(error, cause):
    error.__cause__ = cause
    return error


class _Server:
    """A server whose readings the test decides."""

    def __init__(self):
        self.cpu, self.memory, self.disk, self.oom = 10.0, 10.0, 10.0, 100
        self.slow = 0

    def get_cpu_average(self):
        time.sleep(self.slow)
        return self.cpu

    def get_memory_metrics(self):
        return SimpleNamespace(percent=self.memory, used_gb=3.0, total_gb=3.7)

    def get_disk_metrics(self):
        return SimpleNamespace(percent=self.disk, used_gb=54.0, total_gb=75.0)

    def get_oom_kills(self):
        return self.oom


@pytest.fixture
def server():
    return _Server()


@pytest.fixture
def bot():
    return SimpleNamespace(send_message=AsyncMock())


@pytest.fixture
def start(server, bot, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))

    def _start():
        monitor = HealthMonitor(server, AlertManager(80, 80, 90, confirm_checks=2), SimpleNamespace(bot=bot))
        monitor.outbox.chat_ids = [1]
        return monitor

    return _start


def _sent(bot):
    return [call.kwargs["text"] for call in bot.send_message.await_args_list]


async def _checks(monitor, times):
    for _ in range(times):
        await monitor.check_system_health()


async def test_high_memory_is_told_once_and_then_its_end(start, server, bot):
    monitor = start()
    server.memory = 91.0
    await _checks(monitor, 6)
    server.memory = 40.0
    await _checks(monitor, 6)

    first, last = _sent(bot)
    assert "Memoria alta" in first and "91.0%" in first
    assert "Memoria tornata normale" in last


async def test_killed_processes_are_told_with_their_number(start, server, bot):
    monitor = start()
    await _checks(monitor, 2)
    assert _sent(bot) == []

    server.oom = 109
    await _checks(monitor, 2)

    [text] = _sent(bot)
    assert "9 processi" in text


async def test_more_kills_within_the_hour_wait_and_are_added_up(start, server, bot, monkeypatch):
    monitor = start()
    await _checks(monitor, 1)
    server.oom = 101
    await _checks(monitor, 1)
    server.oom = 104
    await _checks(monitor, 1)
    server.oom = 106
    await _checks(monitor, 1)
    assert len(_sent(bot)) == 1

    monitor._oom_told_at -= 3600
    await _checks(monitor, 1)
    assert "5 processi" in _sent(bot)[1]


async def test_kills_during_a_bot_restart_are_not_lost(start, server, bot):
    await _checks(start(), 1)
    server.oom = 103
    await _checks(start(), 1)

    assert "3 processi" in _sent(bot)[0]


async def test_the_counter_restarts_with_the_server(start, server, bot):
    await _checks(start(), 1)
    server.oom = 2
    await _checks(start(), 1)

    assert "2 processi" in _sent(bot)[0]


async def test_without_the_kernel_counter_nothing_breaks(start, server, bot):
    server.oom, server.memory = None, 95.0
    await _checks(start(), 2)

    assert len(_sent(bot)) == 1


async def test_silence_holds_messages_and_tells_what_is_still_open(start, server, bot):
    monitor = start()
    await _checks(monitor, 1)
    monitor.silence.start(60)
    server.memory, server.oom = 95.0, 104
    await _checks(monitor, 3)
    await monitor.tick()
    assert _sent(bot) == []

    monitor.silence.start(0)
    await monitor.tick()
    await _checks(monitor, 2)
    await monitor.tick()

    over, kills = _sent(bot)
    assert "Silenzio terminato" in over and "Memoria" in over and "95.0%" in over
    assert "4 processi" in kills


async def test_silence_ends_well_when_nothing_is_open(start, server, bot):
    monitor = start()
    monitor.silence.start(0)
    await monitor.tick()

    assert "Nessun problema aperto" in _sent(bot)[0]


async def test_silence_survives_a_restart(start, server, bot):
    start().silence.start(60)
    server.memory = 95.0
    monitor = start()
    await _checks(monitor, 3)
    await monitor.tick()

    assert _sent(bot) == []


@pytest.mark.parametrize("error", [
    _caused(NetworkError("x"), httpx.ConnectError("no network")),
    _caused(TimedOut(), httpx.ConnectTimeout("x")),
    _caused(TimedOut(), httpx.PoolTimeout("x")),
    NetworkError("Bad Gateway"),
    RetryAfter(1),
], ids=["no-network", "connect-timeout", "pool-timeout", "bad-gateway", "flood"])
async def test_a_message_telegram_did_not_take_is_sent_again(start, bot, error):
    monitor = start()
    monitor.outbox.add("ciao")
    bot.send_message.side_effect = [error, None]

    await monitor.tick()
    await monitor.tick()
    await monitor.tick()

    assert _sent(bot) == ["ciao", "ciao"]


@pytest.mark.parametrize("error", [
    _caused(TimedOut(), httpx.ReadTimeout("x")),
    _caused(NetworkError("x"), httpx.ReadError("x")),
    BadRequest("Chat not found"),
], ids=["read-timeout", "read-error", "refused"])
async def test_a_message_maybe_arrived_or_refused_is_not_repeated(start, bot, error):
    monitor = start()
    monitor.outbox.add("ciao")
    bot.send_message.side_effect = [error, None]

    await monitor.tick()
    await monitor.tick()

    assert len(_sent(bot)) == 1


async def test_a_wrong_chat_does_not_stop_the_others(start, bot):
    monitor = start()
    monitor.outbox.chat_ids = [1, 2]
    monitor.outbox.add("ciao")
    bot.send_message.side_effect = [BadRequest("Chat not found"), None]

    await monitor.tick()

    assert [c.kwargs["chat_id"] for c in bot.send_message.await_args_list] == [1, 2]


async def test_two_flushes_together_send_one_message(start, bot):
    monitor = start()
    monitor.outbox.add("ciao")

    async def slow(**kwargs):
        await asyncio.sleep(0.05)

    bot.send_message.side_effect = slow
    await asyncio.gather(monitor.tick(), monitor.tick())

    assert len(_sent(bot)) == 1


async def test_the_check_does_not_block_the_bot(start, server):
    server.slow = 0.4
    monitor = start()
    began = time.monotonic()
    check = asyncio.create_task(monitor.check_system_health())
    await asyncio.sleep(0.01)

    assert time.monotonic() - began < 0.2
    await check


async def test_the_samples_are_taken_on_their_grid(start):
    monitor = start()
    monitor.sampler = SimpleNamespace(run=AsyncMock(__name__="run"))
    monitor.start()
    try:
        assert monitor.scheduler.get_job("sampler").next_run_time.timestamp() % settings.metrics_interval_seconds == 0
    finally:
        monitor.stop()
