"""
History of the metrics in SQLite. One writer, the sampler; the API only reads.
Each call opens its own connection, because the calls come from different threads.
"""
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

DAY = 86400
STEPS = (10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, DAY)
HOST_COLUMNS = {"cpu": "cpu", "memory": "memory_percent", "swap": "swap_percent", "disk": "disk_percent"}
CONTAINER_COLUMNS = {"container_cpu": "cpu", "container_memory": "memory_percent"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    ts INTEGER PRIMARY KEY,
    cpu REAL,
    memory_used INTEGER NOT NULL, memory_total INTEGER NOT NULL, memory_percent REAL NOT NULL,
    swap_used INTEGER NOT NULL, swap_total INTEGER NOT NULL, swap_percent REAL NOT NULL,
    disk_used INTEGER NOT NULL, disk_total INTEGER NOT NULL, disk_percent REAL NOT NULL,
    running INTEGER, stopped INTEGER, restarting INTEGER, unhealthy INTEGER
);
CREATE TABLE IF NOT EXISTS container_samples (
    name TEXT NOT NULL, ts INTEGER NOT NULL, cpu REAL, memory_percent REAL NOT NULL,
    PRIMARY KEY (name, ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS container_samples_ts ON container_samples (ts);
"""


@dataclass
class Point:
    """Values of a piece of time; without samples they are None, so the chart shows a hole."""

    ts: int
    avg: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None


@dataclass
class Series:
    step: int
    points: List[Point]


def step_for(seconds: int, interval: int, max_points: int) -> int:
    """The smallest step that is not shorter than the sampling and does not pass the max points."""
    needed = max(interval, seconds / max_points)
    return next((step for step in STEPS if step >= needed), DAY)


class MetricsHistory:
    def __init__(self, path: str, retention_days: int) -> None:
        self.path = Path(path)
        self.retention_days = retention_days
        self._ready = False

    def _open(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    def _prepare(self) -> None:
        if self._ready and self.path.exists():
            return
        try:
            self.path.touch(mode=0o600, exist_ok=True)
        except OSError as e:
            raise sqlite3.OperationalError(f"{self.path}: {e.strerror}") from e
        with closing(self._open()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        self._ready = True

    def add(
        self, ts: int, host: Dict[str, Optional[float]], containers: Iterable[Tuple[str, Optional[float], float]]
    ) -> None:
        """Write a sample of the server and of its containers (name, CPU, memory), all or nothing."""
        self._prepare()
        columns, holes = ", ".join(host), ", ".join("?" * len(host))
        with closing(self._open()) as db, db:
            db.execute(f"INSERT OR REPLACE INTO samples (ts, {columns}) VALUES (?, {holes})", (ts, *host.values()))
            db.executemany(
                "INSERT OR REPLACE INTO container_samples (name, ts, cpu, memory_percent) VALUES (?, ?, ?, ?)",
                [(name, ts, cpu, memory) for name, cpu, memory in containers],
            )

    def prune(self, now: float) -> int:
        """Delete what is older than the retention, return how many samples of the server went away."""
        self._prepare()
        oldest = int(now) - self.retention_days * DAY
        with closing(self._open()) as db, db:
            db.execute("DELETE FROM container_samples WHERE ts < ?", (oldest,))
            return db.execute("DELETE FROM samples WHERE ts < ?", (oldest,)).rowcount

    def last_ts(self) -> Optional[int]:
        self._prepare()
        with closing(self._open()) as db:
            last: Optional[int] = db.execute("SELECT max(ts) FROM samples").fetchone()[0]
            return last

    def series(self, metric: str, start: int, end: int, step: int, container: str = "") -> Series:
        """Average, min and max of each step; no points at all if there is no sample in the whole time."""
        self._prepare()
        column, table, where = HOST_COLUMNS.get(metric), "samples", ""
        values: Tuple[str, ...] = ()
        if column is None:
            column, table, where, values = CONTAINER_COLUMNS[metric], "container_samples", "name = ? AND ", (container,)
        query = (
            f"SELECT ts / ? * ?, avg({column}), min({column}), max({column}) FROM {table} "
            f"WHERE {where}ts BETWEEN ? AND ? AND {column} IS NOT NULL GROUP BY 1"
        )
        with closing(self._open()) as db:
            found = {row[0]: Point(*row) for row in db.execute(query, (step, step, *values, start, end))}
        if not found:
            return Series(step, [])
        # The step in progress may not have its sample yet: it is not a hole
        last = end // step * step
        times = range(start // step * step, last + 1, step)
        return Series(step, [found.get(ts, Point(ts)) for ts in times if ts != last or ts in found])
