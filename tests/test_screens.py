"""
Every screen is valid for Telegram, buttons survive its errors, and the application is wired to use them.
"""
import re
from html.parser import HTMLParser
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from telegram.error import BadRequest, TimedOut

from bot import texts
from bot.handlers import CallbackHandlers, CommandHandlers
from bot.screens import Screens
from bot.services import AlertManager, SystemMonitor
from bot.utils import decorators
from config import settings
from config.constants import AlertType
from main import BotApplication
from silenzia import Silence

USER = settings.allowed_user_ids[0]


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    decorators._rate_limit_storage.clear()


@pytest.fixture
def screens(tmp_path):
    alerts = AlertManager(80, 80, 90, confirm_checks=1)
    alerts.check(AlertType.MEMORY, 95.0)
    monitor = SystemMonitor()
    monitor.get_temperature = lambda: {"core<temp>": [SimpleNamespace(label="A&B", current=50.0, high=80.0, critical=None)]}
    return Screens(monitor, alerts, None, Silence(tmp_path))


class _Telegram(HTMLParser):
    """Refuses what Telegram refuses: unknown tags, tags left open, a bare < or &."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.open = []

    def handle_starttag(self, tag, attrs):
        assert tag in {"b", "i", "code", "pre", "a"}, tag
        self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_entityref(self, name):
        assert name in {"lt", "gt", "amp", "quot"}, name

    def handle_data(self, data):
        assert "<" not in data and "&" not in data, data


def _valid(text):
    parser = _Telegram()
    parser.feed(text)
    parser.close()
    assert parser.open == []
    assert 0 < len(re.sub("<.*?>", "", text)) <= 4096
    return text


@pytest.mark.parametrize("name", ["main_menu", "help", "status", "cpu", "memory", "disk", "temp", "uptime", "alerts", "author"])
async def test_every_screen_is_valid_html(screens, name):
    screen = await getattr(screens, name)()
    _valid(screen.text)


def test_alert_messages_are_valid_html():
    alerts = AlertManager(80, 80, 90, confirm_checks=1)
    started = alerts.check(AlertType.MEMORY, 95.0, "3 < 4 & 5")
    _valid(texts.alert_started(started))
    _valid(texts.silence_over(alerts.active()))
    _valid(texts.alert_ended(alerts.check(AlertType.MEMORY, 10.0)))
    _valid(texts.oom_kills(1))


def _update(data=None):
    query = SimpleNamespace(data=data, answer=AsyncMock(), edit_message_text=AsyncMock(), message=SimpleNamespace(photo=None))
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=USER, username="someone"),
        effective_chat=SimpleNamespace(id=1, type="private"),
        message=SimpleNamespace(reply_text=AsyncMock()),
        callback_query=query,
    )


async def _command(screens, name, *args):
    update = _update()
    await CommandHandlers(screens).command(name)(update, Mock(bot=AsyncMock(), args=list(args)))
    return update.message.reply_text.await_args.args[0]


async def test_silence_from_the_chat(screens):
    assert "fino alle" in await _command(screens, "silenzia", "2h")
    assert screens.silence.active()
    assert "Silenzio attivo" in (await screens.alerts()).text

    assert "Avvisi riattivati" in await _command(screens, "silenzia", "0")
    assert not screens.silence.active()


@pytest.mark.parametrize("args", [[], ["ciao"], ["99h"], ["60", "2"]])
async def test_a_wrong_silence_explains_how_to_write_it(screens, args):
    assert "/silenzia 60" in await _command(screens, "silenzia", *args)
    assert screens.silence.until() is None


async def test_every_command_in_the_menu_answers(screens):
    for name in texts.COMMANDS:
        if name not in ("docker", "silenzia"):
            assert await _command(screens, name)


async def test_refresh_without_changes_is_not_an_error(screens):
    update = _update("cmd_disk")
    edit = update.callback_query.edit_message_text
    edit.side_effect = BadRequest("Message is not modified: specified new message content is the same")

    await CallbackHandlers(screens).handle_callback(update, None)

    assert edit.await_count == 1


async def test_a_button_pressed_long_ago_still_works(screens):
    update = _update("cmd_disk")
    update.callback_query.answer.side_effect = BadRequest("Query is too old and response timeout expired")

    await CallbackHandlers(screens).handle_callback(update, None)

    update.callback_query.edit_message_text.assert_awaited_once()


async def _application(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    application = BotApplication()
    await application.initialize()
    return application.app


async def test_the_application_serves_more_than_one_request_and_waits_when_telegram_says_so(tmp_path, monkeypatch):
    app = await _application(tmp_path, monkeypatch)

    assert app.update_processor.max_concurrent_updates > 1
    assert app.bot.rate_limiter._max_retries > 0


async def test_an_error_nobody_caught_reaches_the_user(tmp_path, monkeypatch):
    app = await _application(tmp_path, monkeypatch)
    [handler] = app.error_handlers
    context = SimpleNamespace(error=TimedOut(), bot=SimpleNamespace(send_message=AsyncMock()))

    await handler(_update(), context)
    await handler(None, context)

    context.bot.send_message.assert_awaited_once_with(chat_id=1, text=texts.GENERIC_ERROR)
