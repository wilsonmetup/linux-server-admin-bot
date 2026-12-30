"""
Runs the HTTP server inside the loop of the bot. If it cannot start, the bot goes on without it.
"""
import asyncio
import contextlib
import socket
from typing import Any, Iterator, Optional

import uvicorn

from config import get_logger

logger = get_logger(__name__)


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        """The signals belong to the bot, which stops this server too."""
        yield


class WebServer:
    def __init__(self, app: Any, host: str, port: int) -> None:
        self.host, self.port = host, port
        self._task: Optional[asyncio.Task] = None
        # The log is the one of the bot, which hides the token; no access log, so no query in it
        self._server = _Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                server_header=False,
                proxy_headers=False,
                lifespan="off",
                limit_concurrency=50,
                timeout_keep_alive=30,
                timeout_graceful_shutdown=5,
            )
        )

    def start(self) -> None:
        """Bind here and not in uvicorn, which ends the whole process when the port is taken."""
        try:
            listener = socket.create_server((self.host, self.port), backlog=128)
        except OSError as e:
            logger.error(f"Mini App not started, port {self.port} not available: {e}")
            return
        self._task = asyncio.create_task(self._server.serve(sockets=[listener]))
        self._task.add_done_callback(self._ended)
        logger.info(f"Mini App listening on port {self.port}")

    @staticmethod
    def _ended(task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception():
            logger.error(f"Mini App stopped: {type(task.exception()).__name__}")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._server.should_exit = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._task, 10)
