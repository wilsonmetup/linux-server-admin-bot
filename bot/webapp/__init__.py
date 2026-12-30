"""Mini App: private read-only API and static files."""
from bot.webapp.app import create_app
from bot.webapp.server import WebServer

__all__ = ["create_app", "WebServer"]
