"""
Messages the bot sends on its own. Repeats a delivery only when Telegram surely did not take it:
after a timeout while reading the answer the message may have arrived, and repeating would double it.
"""
import asyncio
from typing import List, Tuple

import httpx
from telegram.error import BadRequest, NetworkError, RetryAfter, TimedOut

from config import get_logger

logger = get_logger(__name__)

_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


def _surely_not_delivered(error: Exception) -> bool:
    if isinstance(error, RetryAfter) or isinstance(error.__cause__, _NEVER_SENT):
        return True
    answered_with_an_error = isinstance(error, NetworkError) and error.__cause__ is None
    return answered_with_an_error and not isinstance(error, (BadRequest, TimedOut))


class Outbox:
    def __init__(self, bot, chat_ids: List[int]) -> None:
        self.bot = bot
        self.chat_ids = chat_ids
        self._waiting: List[Tuple[int, str]] = []
        self._sending = asyncio.Lock()

    def add(self, text: str) -> None:
        self._waiting += [(chat_id, text) for chat_id in self.chat_ids]

    async def flush(self) -> None:
        async with self._sending:
            while self._waiting:
                chat_id, text = self._waiting[0]
                try:
                    await self.bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
                except Exception as e:
                    if _surely_not_delivered(e):
                        logger.warning(f"Telegram unreachable, {len(self._waiting)} messages waiting: {type(e).__name__}")
                        return
                    logger.error(f"Message to chat {chat_id} not repeated: {type(e).__name__}: {e}")
                self._waiting.pop(0)
