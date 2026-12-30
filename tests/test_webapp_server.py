"""
The Mini App lives with the bot: it starts and stops with it, and it is missing without a URL.
"""
import signal
import socket
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from telegram import MenuButtonDefault, MenuButtonWebApp

from bot import texts
from bot.utils.keyboards import get_app_keyboard
from bot.webapp import WebServer
from config import settings
from config.settings import Settings
from main import BotApplication

URL = "https://monitor.example.com"


async def _hello(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
    await send({"type": "http.response.body", "body": b"ok"})


async def test_it_answers_in_the_loop_of_the_bot_and_leaves_the_signals_alone():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    before = signal.getsignal(signal.SIGTERM)
    server = WebServer(_hello, "127.0.0.1", port)
    server.start()
    async with httpx.AsyncClient() as client:
        answer = await client.get(f"http://127.0.0.1:{port}/")
    assert answer.text == "ok" and "server" not in answer.headers
    assert signal.getsignal(signal.SIGTERM) is before
    await server.stop()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), 1)


async def test_a_port_already_taken_does_not_stop_the_bot():
    with socket.create_server(("127.0.0.1", 0)) as taken:
        server = WebServer(_hello, "127.0.0.1", taken.getsockname()[1])
        server.start()
        await server.stop()


@pytest.fixture
async def application(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))

    async def build(url):
        monkeypatch.setattr(settings, "webapp_url", url)
        app = BotApplication()
        await app.initialize()
        return app

    return build


@pytest.mark.parametrize("url", [None, URL])
async def test_the_server_exists_only_with_a_url_and_the_history_always(application, url):
    app = await application(url)
    assert (app.web_server is not None) == bool(url)
    assert app.health_monitor.sampler is not None


@pytest.mark.parametrize("url, kind", [(None, MenuButtonDefault), (URL, MenuButtonWebApp)])
async def test_the_menu_button_is_only_for_the_listed_users(application, url, kind):
    app = await application(url)
    app.app = AsyncMock()
    await app._set_menu_button()
    calls = app.app.bot.set_chat_menu_button.await_args_list
    assert [c.kwargs["chat_id"] for c in calls] == settings.allowed_user_ids
    assert all(isinstance(c.kwargs["menu_button"], kind) for c in calls)


async def test_a_menu_button_refused_by_telegram_does_not_stop_the_bot(application):
    app = await application(URL)
    app.app = AsyncMock()
    app.app.bot.set_chat_menu_button.side_effect = RuntimeError
    await app._set_menu_button()


def test_the_button_opens_the_configured_address():
    assert "app" in texts.COMMANDS
    assert get_app_keyboard(URL).inline_keyboard[0][0].web_app.url == URL


@pytest.mark.parametrize("url, good", [("", True), (URL, True), ("http://a.it", False), ("monitor", False)])
def test_only_https_addresses(url, good):
    assert Settings(webapp_url=url).webapp_url == (url if good and url else None)


def test_a_mistake_in_the_optional_part_does_not_stop_the_bot(caplog):
    wrong = Settings(webapp_url="http://a.it", metrics_interval_seconds="5", webapp_port="x", webapp_rate_limit="0")
    assert (wrong.metrics_interval_seconds, wrong.webapp_port, wrong.webapp_rate_limit) == (60, 8080, 120)
    assert "WEBAPP_URL ignored" in caplog.text and "a.it" not in caplog.text
    with pytest.raises(ValidationError):
        Settings(cpu_alert_threshold="x")
