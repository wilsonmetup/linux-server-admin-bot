"""
Inline keyboard buttons: each one replaces the message with its screen.
"""
from telegram import Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from bot import texts
from bot.screens import Screen, Screens
from bot.utils import is_authorized, rate_limit_wait
from config import get_logger, settings

logger = get_logger(__name__)

SIMPLE = ("status", "cpu", "memory", "disk", "temp", "uptime", "alerts", "help", "docker")


class CallbackHandlers:
    def __init__(self, screens: Screens) -> None:
        self.screens = screens

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Check who pressed the button, then show the screen it asks for."""
        query = update.callback_query
        if not is_authorized(update):
            return

        user = update.effective_user
        wait_time = rate_limit_wait(user.id, settings.rate_limit_calls, settings.rate_limit_period)
        try:
            await query.answer(texts.too_many_requests(wait_time) if wait_time else None)
        except BadRequest as e:
            logger.info(f"Button pressed too long ago to be confirmed: {e}")
        if wait_time or query.data == "noop":
            return

        logger.info(f"Callback from user {user.id}: {query.data}")
        try:
            screen = await self._screen(query.data)
        except Exception as e:
            logger.error(f"Error handling callback {query.data}: {e}", exc_info=True)
            screen = Screen(texts.GENERIC_ERROR)
        await self._show(query, screen)

    async def _screen(self, data: str) -> Screen:
        name, *args = data.split("|")
        if name == "menu_main":
            return await self.screens.main_menu()
        if name.startswith("cmd_") and name[4:] in SIMPLE:
            return await getattr(self.screens, name[4:])()
        if name in ("docker_list", "docker_page"):
            return await self.screens.docker()
        if name == "docker_project" and len(args) == 2:
            return await self.screens.project(args[0], int(args[1]))
        if name == "docker_detail" and len(args) == 1:
            return await self.screens.container(args[0])
        return Screen(texts.UNKNOWN_ACTION)

    @staticmethod
    async def _show(query, screen: Screen) -> None:
        """The charts of the previous version were photos: their text cannot be replaced, so answer below."""
        if query.message.photo:
            await query.message.chat.send_message(screen.text, parse_mode="HTML", reply_markup=screen.keyboard)
            return
        try:
            await query.edit_message_text(screen.text, parse_mode="HTML", reply_markup=screen.keyboard)
        except BadRequest as e:
            if "not modified" not in str(e):
                raise
