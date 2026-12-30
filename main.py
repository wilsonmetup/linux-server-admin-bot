"""
Main application entry point.

Copyright 2026 Linux Server Admin Bot Contributors

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""
import asyncio
import signal
import sys
from typing import Optional

from telegram import BotCommand
from telegram.ext import AIORateLimiter, Application, CallbackQueryHandler, CommandHandler, ContextTypes

from bot import texts
from bot.handlers import CallbackHandlers, CommandHandlers
from bot.monitors import HealthMonitor, OomWatcher
from bot.screens import Screens
from bot.services import AlertManager, ContainerMonitor, DockerManager, SystemMonitor
from bot.utils import is_authorized
from config import get_logger, settings, setup_logging

logger = get_logger(__name__)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Errors no handler caught: write them in the log and tell the user, who would otherwise see nothing."""
    logger.error(f"Unhandled error: {type(context.error).__name__}: {context.error}")
    if update is None or not is_authorized(update):
        return
    try:
        await context.bot.send_message(chat_id=update.effective_chat.id, text=texts.GENERIC_ERROR)
    except Exception as e:
        logger.error(f"The user could not be told: {type(e).__name__}")


class BotApplication:
    """Main bot application."""

    def __init__(self) -> None:
        self.app: Optional[Application] = None
        self.health_monitor: Optional[HealthMonitor] = None

    async def initialize(self) -> None:
        """Initialize all services and bot application."""
        system_monitor = SystemMonitor()
        alert_manager = AlertManager(
            cpu_threshold=settings.cpu_alert_threshold,
            memory_threshold=settings.memory_alert_threshold,
            disk_threshold=settings.disk_alert_threshold,
            confirm_checks=settings.alert_confirm_checks,
            container_cpu_threshold=settings.container_cpu_alert_threshold,
            container_memory_threshold=settings.container_memory_alert_threshold,
        )
        self.app = (
            Application.builder()
            .token(settings.telegram_bot_token)
            .rate_limiter(AIORateLimiter(max_retries=3))
            .concurrent_updates(True)
            .build()
        )
        docker = DockerManager()
        containers = ContainerMonitor(docker, settings.cgroup_dir)
        self.health_monitor = HealthMonitor(
            system_monitor, alert_manager, self.app, containers, OomWatcher(docker, containers)
        )

        screens = Screens(system_monitor, alert_manager, docker, self.health_monitor.silence)
        commands = CommandHandlers(screens)
        for name in texts.COMMANDS:
            self.app.add_handler(CommandHandler(name, commands.command(name)))
        self.app.add_handler(CallbackQueryHandler(CallbackHandlers(screens).handle_callback))
        self.app.add_error_handler(on_error)
        logger.info("Bot application initialized successfully")

    async def start(self) -> None:
        """Start the bot application."""
        if not self.app:
            raise RuntimeError("Application not initialized")

        logger.info("Starting bot application...")

        # Start health monitor
        if self.health_monitor:
            self.health_monitor.start()

        # Start bot
        await self.app.initialize()
        await self.app.start()
        
        # Set bot commands menu (appears when user types "/" or clicks menu button)
        await self._set_bot_commands()
        
        await self.app.updater.start_polling(drop_pending_updates=True)

        logger.info("Bot is running! Press Ctrl+C to stop.")

    async def _set_bot_commands(self) -> None:
        """Set the bot commands menu visible in Telegram."""
        commands = [BotCommand(name, description) for name, description in texts.COMMANDS.items()]
        await self.app.bot.set_my_commands(commands)
        logger.info("Bot commands menu configured")

    async def stop(self) -> None:
        """Stop the bot application gracefully."""
        logger.info("Stopping bot application...")

        # Stop health monitor
        if self.health_monitor:
            self.health_monitor.stop()

        # Stop bot
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()

        logger.info("Bot application stopped")

    async def run(self) -> None:
        """Run the bot application."""
        await self.initialize()
        await self.start()

        # Wait for termination signal
        stop_event = asyncio.Event()

        def signal_handler(sig: int, frame: any) -> None:
            """Handle termination signals."""
            logger.info(f"Received signal {sig}, shutting down...")
            stop_event.set()

        # Register signal handlers
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

        # Wait for stop event
        await stop_event.wait()

        # Cleanup
        await self.stop()


async def main() -> None:
    """Main entry point."""
    # Setup logging
    setup_logging()

    logger.info("=" * 60)
    logger.info("Linux Server Admin Bot starting...")
    logger.info(f"Allowed users: {settings.allowed_user_ids}")
    logger.info("=" * 60)

    # Create and run bot application
    bot_app = BotApplication()

    try:
        await bot_app.run()
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received")
    except Exception as e:
        logger.critical(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)
    finally:
        logger.info("Bot application terminated")


if __name__ == "__main__":
    asyncio.run(main())
