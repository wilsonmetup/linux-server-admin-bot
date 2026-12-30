"""
Headers and limits of every answer, errors included.
Telegram Web shows the Mini App in a frame, so its site is the only one allowed to do it.
"""
from typing import Any, Awaitable, Callable

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY_BYTES = 10_000
POLICY = "; ".join(
    (
        "default-src 'none'",
        "script-src 'self' https://telegram.org",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors https://web.telegram.org",
    )
)


class SecurityMiddleware:
    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = POLICY
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        if scope["method"] not in ("GET", "HEAD") and not self._small_body(scope):
            answer = JSONResponse({"error": "body_too_large"}, status_code=413)
            await answer(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)

    @staticmethod
    def _small_body(scope: Any) -> bool:
        """The length must be declared: a body sent in pieces could be endless."""
        headers = dict(scope["headers"])
        length = headers.get(b"content-length", b"" if b"transfer-encoding" in headers else b"0")
        return length.isdigit() and int(length) <= MAX_BODY_BYTES
