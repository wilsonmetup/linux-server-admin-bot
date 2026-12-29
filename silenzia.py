"""
Silences the alerts for a while. Standard library only: a deploy script runs it as a separate process
(docker exec linux-server-admin-bot python silenzia.py 60) and the running bot finds the end time in the file.
"""
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

MAX_MINUTES = 24 * 60


def parse_minutes(text: str) -> int:
    match = re.fullmatch(r"(\d{1,4})\s*([mh]?)", text.strip().lower())
    minutes = int(match[1]) * (60 if match[2] == "h" else 1) if match else -1
    if not 0 <= minutes <= MAX_MINUTES:
        raise ValueError(text)
    return minutes


class Silence:
    """The end time stays in the file until the bot has told that the silence is over."""

    def __init__(self, folder) -> None:
        self.path = Path(folder) / "silenzio"

    def start(self, minutes: int) -> float:
        until = time.time() + minutes * 60
        draft = self.path.with_suffix(f".{os.getpid()}")
        draft.write_text(str(until))
        os.replace(draft, self.path)
        return until

    def until(self) -> Optional[float]:
        try:
            return float(self.path.read_text())
        except FileNotFoundError:
            return None
        except ValueError:
            return 0.0

    def active(self) -> bool:
        until = self.until()
        return until is not None and until > time.time()

    def expired(self) -> bool:
        until = self.until()
        return until is not None and until <= time.time()

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


def main(args: list) -> int:
    try:
        [duration] = args
        minutes = parse_minutes(duration)
    except ValueError:
        print("Uso: silenzia.py <durata>, per esempio 60, 45m o 2h (massimo 24h; 0 riattiva gli avvisi)", file=sys.stderr)
        return 2
    until = Silence(os.environ.get("DATA_DIR", "/data")).start(minutes)
    print(f"Avvisi in silenzio fino alle {time.strftime('%H:%M', time.localtime(until))}" if minutes else "Avvisi riattivati")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
