"""
Commands typed in chat: each one answers with its screen.
"""
from functools import partial
from typing import Callable

from telegram import Update
from telegram.ext import ContextTypes

from bot.screens import Screens
from bot.utils import standard_handler


class CommandHandlers:
    def __init__(self, screens: Screens) -> None:
        self.screens = screens

    def command(self, name: str) -> Callable:
        """Build the handler of a command: only /silenzia takes arguments."""
        show = self.screens.main_menu if name == "start" else getattr(self.screens, name)

        async def run(_self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            screen = await show(*context.args) if name == "silenzia" else await show()
            await update.message.reply_text(screen.text, parse_mode="HTML", reply_markup=screen.keyboard)

        run.__name__ = f"{name}_command"
        return partial(standard_handler(run), self)
