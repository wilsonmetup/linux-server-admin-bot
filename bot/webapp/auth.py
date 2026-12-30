"""
Who is calling: Telegram signs the login data with the bot token, https://core.telegram.org/bots/webapps
The login data is good for a few minutes only, so it is exchanged for a session signed by the bot.
"""
import hashlib
import hmac
import json
import time
from typing import Collection, Optional
from urllib.parse import parse_qsl

CLOCK_SKEW_SECONDS = 30


class NotAuthenticated(Exception):
    """Login data or session missing, forged or too old."""


class NotAllowed(Exception):
    """A real Telegram user who is not in the list."""


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


class Authenticator:
    def __init__(self, bot_token: str, allowed: Collection[int], max_age: int, session_seconds: int) -> None:
        self._login_key = _hmac(b"WebAppData", bot_token)
        self._session_key = _hmac(b"MiniAppSession", bot_token)
        self.allowed = frozenset(allowed)
        self.max_age = max_age
        self.session_seconds = session_seconds

    def login(self, init_data: str, now: Optional[float] = None) -> int:
        """Return the user ID, read only after the signature is verified."""
        now = time.time() if now is None else now
        try:
            pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
            fields = dict(pairs)
            if len(fields) != len(pairs):
                raise ValueError("repeated field")
            signature = bytes.fromhex(fields.pop("hash"))
            lines = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
            if not hmac.compare_digest(signature, _hmac(self._login_key, lines)):
                raise ValueError("wrong signature")
            age = now - int(fields["auth_date"])
            if not -CLOCK_SKEW_SECONDS <= age <= self.max_age + CLOCK_SKEW_SECONDS:
                raise ValueError("too old")
            user_id = int(json.loads(fields["user"])["id"])
        except (KeyError, TypeError, ValueError):
            raise NotAuthenticated from None
        return self._check_allowed(user_id)

    def open_session(self, user_id: int, now: Optional[float] = None) -> tuple[str, int]:
        expires = int(time.time() if now is None else now) + self.session_seconds
        body = f"{user_id}.{expires}"
        return f"{body}.{_hmac(self._session_key, body).hex()}", expires

    def check_session(self, token: str, now: Optional[float] = None) -> int:
        try:
            body, signature = token.rsplit(".", 1)
            if not hmac.compare_digest(bytes.fromhex(signature), _hmac(self._session_key, body)):
                raise ValueError("wrong signature")
            user_id, expires = map(int, body.split("."))
        except ValueError:
            raise NotAuthenticated from None
        if expires <= (time.time() if now is None else now):
            raise NotAuthenticated
        return self._check_allowed(user_id)

    def _check_allowed(self, user_id: int) -> int:
        if user_id not in self.allowed:
            raise NotAllowed
        return user_id
