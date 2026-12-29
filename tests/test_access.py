"""
Who the bot answers, how often, and what ends up in its logs.
"""
import logging
import os
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import healthcheck
from bot.handlers import BasicHandlers, CallbackHandlers, DockerHandlers, SystemHandlers
from bot.monitors import HealthMonitor
from bot.utils import authorized_only, decorators
from config import setup_logging, settings

GENERIC_ERROR = "❌ Something went wrong. The details are in the bot log."
ALLOWED = settings.allowed_user_ids[0]
STRANGER = ALLOWED + 1


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    decorators._rate_limit_storage.clear()


def _update(user_id, chat_type="private", data=None):
    query = SimpleNamespace(
        data=data,
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
        message=SimpleNamespace(photo=None),
    )
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, username="someone"),
        effective_chat=SimpleNamespace(id=1, type=chat_type),
        message=SimpleNamespace(reply_text=AsyncMock()),
        callback_query=query,
    )


async def _command(update):
    ran = AsyncMock()

    @authorized_only
    async def handler(self, update, context):
        await ran()

    await handler(None, update, None)
    return ran.await_count


async def test_allowed_user_in_private_chat_is_served():
    assert await _command(_update(ALLOWED)) == 1


@pytest.mark.parametrize("user_id, chat", [(STRANGER, "private"), (ALLOWED, "group"), (ALLOWED, "channel")])
async def test_everyone_else_gets_silence(user_id, chat):
    update = _update(user_id, chat, data="menu_main")

    assert await _command(update) == 0
    await CallbackHandlers(None, None).handle_callback(update, None)

    update.message.reply_text.assert_not_awaited()
    update.callback_query.answer.assert_not_awaited()
    update.callback_query.edit_message_text.assert_not_awaited()


async def test_buttons_share_the_rate_limit():
    handlers = CallbackHandlers(None, None)
    updates = [_update(ALLOWED, data="menu_main") for _ in range(settings.rate_limit_calls + 1)]

    for update in updates:
        await handlers.handle_callback(update, None)

    assert all(u.callback_query.edit_message_text.await_count == 1 for u in updates[:-1])
    last = updates[-1].callback_query
    last.edit_message_text.assert_not_awaited()
    assert "Rate limit" in last.answer.await_args.args[0]


def test_token_never_reaches_the_log(capsys):
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    try:
        setup_logging()
        try:
            raise RuntimeError(f"bad token {settings.telegram_bot_token}")
        except RuntimeError as e:
            root.critical(f"Fatal error: {e}", exc_info=True)
        out = capsys.readouterr().out
    finally:
        root.handlers[:], root.level = handlers, level

    assert "Fatal error: bad token <token>" in out
    assert "RuntimeError: bad token <token>" in out
    assert settings.telegram_bot_token not in out


class _Broken:
    """A service whose every method fails with a message that carries the token."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise RuntimeError(f"https://api.telegram.org/bot{settings.telegram_bot_token}/getMe")
        return fail


@pytest.mark.parametrize("handlers, command", [
    (SystemHandlers, "status_command"), (SystemHandlers, "cpu_command"), (SystemHandlers, "memory_command"),
    (SystemHandlers, "disk_command"), (SystemHandlers, "temp_command"), (SystemHandlers, "uptime_command"),
    (DockerHandlers, "docker_command"), (BasicHandlers, "alerts_command"),
])
async def test_a_failing_command_answers_without_the_error_text(handlers, command):
    update = _update(ALLOWED)
    update.message.chat = SimpleNamespace(send_action=AsyncMock())

    await getattr(handlers(_Broken()), command)(update, Mock(bot=AsyncMock()))

    update.message.reply_text.assert_awaited_once_with(GENERIC_ERROR)


async def test_an_unexpected_error_in_a_handler_answers_without_its_text():
    update = _update(ALLOWED)

    @decorators.error_handler
    async def handler(self, update, context):
        _Broken().anything()

    await handler(None, update, None)
    update.message.reply_text.assert_awaited_once_with(GENERIC_ERROR)


async def test_a_failing_button_answers_without_the_error_text():
    update = _update(ALLOWED, data="cmd_status")

    await CallbackHandlers(_Broken(), None).handle_callback(update, None)

    edit = update.callback_query.edit_message_text
    edit.assert_awaited_once()
    assert edit.await_args.args[0] == GENERIC_ERROR


async def test_heartbeat_is_written_only_when_telegram_answers(tmp_path, monkeypatch):
    beat = tmp_path / "heartbeat"
    monkeypatch.setattr(settings, "heartbeat_file", str(beat))
    app = Mock(bot=Mock(get_me=AsyncMock(side_effect=RuntimeError("network down"))))
    monitor = HealthMonitor(None, None, app)

    await monitor.beat()
    assert not beat.exists()

    app.bot.get_me = AsyncMock()
    await monitor.beat()
    assert healthcheck.is_alive(str(beat))


def test_healthcheck_fails_without_a_recent_heartbeat(tmp_path):
    beat = tmp_path / "heartbeat"
    assert not healthcheck.is_alive(str(beat))

    beat.touch()
    old = time.time() - healthcheck.MAX_AGE_SECONDS - 1
    os.utime(beat, (old, old))
    assert not healthcheck.is_alive(str(beat))
