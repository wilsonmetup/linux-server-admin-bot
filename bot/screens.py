"""
What each command and button shows: text and keyboard, the same for both.
Readings run in a thread, so a slow Docker or server does not stop the bot.
"""
import asyncio
from dataclasses import dataclass
from typing import Optional

from telegram import InlineKeyboardMarkup

from bot import texts
from bot.services import AlertManager, DockerManager, DockerUnavailable, SystemMonitor
from bot.services.docker_manager import project_key
from bot.utils.keyboards import (
    get_app_keyboard,
    get_back_to_main_keyboard,
    get_container_detail_keyboard,
    get_container_list_keyboard,
    get_docker_menu_keyboard,
    get_docker_retry_keyboard,
    get_main_menu_keyboard,
)
from config import settings
from silenzia import Silence, parse_minutes

PER_PAGE = 10


@dataclass
class Screen:
    text: str
    keyboard: Optional[InlineKeyboardMarkup] = None

    def __post_init__(self) -> None:
        self.keyboard = self.keyboard or get_back_to_main_keyboard()


class Screens:
    def __init__(
        self, system: SystemMonitor, alerts: AlertManager, docker: DockerManager, silence: Silence
    ) -> None:
        self.system = system
        self.alert_manager = alerts
        self.docker_manager = docker
        self.silence = silence

    async def main_menu(self) -> Screen:
        return Screen(texts.WELCOME, get_main_menu_keyboard())

    async def help(self) -> Screen:
        return Screen(texts.help_text())

    async def app(self) -> Screen:
        if not settings.webapp_url:
            return Screen(texts.APP_OFF)
        return Screen(texts.APP, get_app_keyboard(settings.webapp_url))

    async def author(self) -> Screen:
        return Screen(texts.AUTHOR)

    async def status(self) -> Screen:
        return Screen(texts.status(await asyncio.to_thread(self.system.get_system_status)))

    async def cpu(self) -> Screen:
        return Screen(texts.cpu(await asyncio.to_thread(self.system.get_cpu_metrics)))

    async def memory(self) -> Screen:
        return Screen(texts.memory(await asyncio.to_thread(self.system.get_memory_metrics)))

    async def disk(self) -> Screen:
        return Screen(texts.disk(await asyncio.to_thread(self.system.get_disk_metrics)))

    async def temp(self) -> Screen:
        sensors = await asyncio.to_thread(self.system.get_temperature)
        return Screen(texts.temperature(sensors) if sensors else texts.NO_TEMPERATURE)

    async def uptime(self) -> Screen:
        return Screen(texts.uptime(await asyncio.to_thread(self.system.get_uptime_info)))

    async def alerts(self) -> Screen:
        return Screen(texts.alerts(self.alert_manager.thresholds, self.alert_manager.active(), self.silence.until()))

    async def silenzia(self, *args: str) -> Screen:
        try:
            [duration] = args
            minutes = parse_minutes(duration)
        except ValueError:
            return Screen(texts.SILENCE_USAGE)
        until = self.silence.start(minutes)
        return Screen(texts.silence_on(until) if minutes else texts.SILENCE_OFF)

    async def docker(self) -> Screen:
        try:
            projects = await asyncio.to_thread(self.docker_manager.list_projects)
        except DockerUnavailable:
            return Screen(texts.DOCKER_DOWN, get_docker_retry_keyboard("cmd_docker"))
        states = [c.status for p in projects for c in p.containers]
        stopped = sum(state in ("exited", "dead") for state in states)
        return Screen(
            texts.docker_menu(states.count("running"), stopped, len(states)), get_docker_menu_keyboard(projects)
        )

    async def project(self, key: str, page: int) -> Screen:
        try:
            projects = await asyncio.to_thread(self.docker_manager.list_projects)
        except DockerUnavailable:
            return Screen(texts.DOCKER_DOWN, get_docker_retry_keyboard(f"docker_project|{key}|{page}"))
        project = next((p for p in projects if p.key == key), None)
        if project is None:
            return await self.docker()
        pages = (len(project.containers) - 1) // PER_PAGE + 1
        page = min(max(page, 0), pages - 1)
        shown = project.containers[page * PER_PAGE:(page + 1) * PER_PAGE]
        return Screen(
            texts.project(project.name, project.running, len(project.containers)),
            get_container_list_keyboard(shown, key, page, pages),
        )

    async def container(self, container_id: str) -> Screen:
        try:
            detail = await asyncio.to_thread(self.docker_manager.get_container_by_id, container_id)
        except DockerUnavailable:
            return Screen(texts.DOCKER_DOWN, get_docker_retry_keyboard(f"docker_detail|{container_id}"))
        if detail is None:
            return Screen(texts.CONTAINER_NOT_FOUND, get_docker_retry_keyboard("cmd_docker"))
        return Screen(texts.container(detail), get_container_detail_keyboard(detail.short_id, project_key(detail.project)))
