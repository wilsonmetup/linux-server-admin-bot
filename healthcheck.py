"""
Container healthcheck: healthy only if Telegram answered the bot recently (see HealthMonitor.beat).
"""
import os
import sys
import time

HEARTBEAT_FILE = "/tmp/heartbeat"
MAX_AGE_SECONDS = 150


def is_alive(path: str = HEARTBEAT_FILE) -> bool:
    try:
        return time.time() - os.path.getmtime(path) < MAX_AGE_SECONDS
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(0 if is_alive() else 1)
