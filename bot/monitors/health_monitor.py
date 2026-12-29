"""
Periodic checks and what the bot tells on its own initiative.
Readings run in a thread: with the server under pressure they are slow, and the bot must keep answering.
"""
import asyncio
import time
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from telegram.ext import Application

from bot import texts
from bot.services import AlertManager, Outbox, SystemMonitor
from config import get_logger, settings
from config.constants import AlertType
from silenzia import Silence

logger = get_logger(__name__)

OOM_PAUSE_SECONDS = 3600


class HealthMonitor:
    """Background health monitoring service."""

    def __init__(self, system_monitor: SystemMonitor, alert_manager: AlertManager, bot_app: Application) -> None:
        self.system_monitor = system_monitor
        self.alert_manager = alert_manager
        self.bot_app = bot_app
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.silence = Silence(settings.data_dir)
        self.outbox = Outbox(bot_app.bot, settings.allowed_user_ids)
        self._oom_file = Path(settings.data_dir) / "oom_kill"
        self._oom_told = self._read_oom_told()
        self._oom_told_at = float("-inf")

    async def beat(self) -> None:
        """Touch the heartbeat file if Telegram answers: the container healthcheck reads its age."""
        try:
            await self.bot_app.bot.get_me()
            Path(settings.heartbeat_file).touch()
        except Exception as e:
            logger.warning(f"Telegram did not answer the heartbeat: {type(e).__name__}")

    async def check_system_health(self) -> None:
        """Read the metrics; outside a silence, tell what changed."""
        try:
            readings, kills = await asyncio.to_thread(self._read)
            changes = [self.alert_manager.check(*reading) for reading in readings]
            if self.silence.until() is not None:
                return
            for change in filter(None, changes):
                self.outbox.add(texts.alert_ended(change) if change.resolved else texts.alert_started(change))
            self._check_kills(kills)
            await self.outbox.flush()
        except Exception as e:
            logger.error(f"Error checking system health: {e}", exc_info=True)

    async def tick(self) -> None:
        """Close an expired silence and retry the messages that did not leave."""
        try:
            if self.silence.active():
                return
            if self.silence.expired():
                self.silence.clear()
                self.outbox.add(texts.silence_over(self.alert_manager.active()))
            await self.outbox.flush()
        except Exception as e:
            logger.error(f"Error sending messages: {e}", exc_info=True)

    def _read(self) -> tuple:
        cpu = self.system_monitor.get_cpu_average()
        memory = self.system_monitor.get_memory_metrics()
        disk = self.system_monitor.get_disk_metrics()
        readings = [
            (AlertType.MEMORY, memory.percent, f"{memory.used_gb:.1f} GB su {memory.total_gb:.1f} GB"),
            (AlertType.DISK, disk.percent, f"{disk.used_gb:.1f} GB su {disk.total_gb:.1f} GB"),
        ]
        if cpu is not None:
            readings.append((AlertType.CPU, cpu, "media dall'ultimo controllo"))
        return readings, self.system_monitor.get_oom_kills()

    def _check_kills(self, kills: Optional[int]) -> None:
        """Tell new killed processes, at most once an hour: the ones in between are added up."""
        if kills is None:
            return
        if self._oom_told is None:
            self._remember_kills(kills)
        if kills < self._oom_told:
            self._oom_told = 0
        new = kills - self._oom_told
        if new and time.monotonic() - self._oom_told_at >= OOM_PAUSE_SECONDS:
            self.outbox.add(texts.oom_kills(new))
            self._oom_told_at = time.monotonic()
            self._remember_kills(kills)

    def _read_oom_told(self) -> Optional[int]:
        try:
            return int(self._oom_file.read_text())
        except (OSError, ValueError):
            return None

    def _remember_kills(self, kills: int) -> None:
        self._oom_told = kills
        try:
            self._oom_file.write_text(str(kills))
        except OSError as e:
            logger.warning(f"Killed processes counter not saved: {e}")

    def start(self) -> None:
        """Start the scheduler."""
        self.system_monitor.get_cpu_average()
        self.scheduler = AsyncIOScheduler()
        for job, seconds in (
            (self.check_system_health, settings.alert_check_interval),
            (self.beat, 30),
            (self.tick, 30),
        ):
            self.scheduler.add_job(job, trigger=IntervalTrigger(seconds=seconds), id=job.__name__)
        self.scheduler.start()
        logger.info(f"Health monitor started (interval: {settings.alert_check_interval}s)")

    def stop(self) -> None:
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()
