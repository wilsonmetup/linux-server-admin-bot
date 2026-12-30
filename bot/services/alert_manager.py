"""
Decides when a metric enters and leaves the alert state: one message for each change, none in between.
"""
from collections import deque
from dataclasses import replace
from datetime import datetime
from typing import Deque, Dict, List, Optional, Set, Tuple

from bot.models import Alert
from config import get_logger
from config.constants import AlertType

logger = get_logger(__name__)

ENDED_KEPT = 50


class AlertManager:
    """Keeps the alert state of each metric; for the containers, of each one by name."""

    def __init__(
        self,
        cpu_threshold: float,
        memory_threshold: float,
        disk_threshold: float,
        confirm_checks: int = 2,
        container_cpu_threshold: float = 95,
        container_memory_threshold: float = 95,
    ) -> None:
        self.thresholds = {
            AlertType.CPU: cpu_threshold,
            AlertType.MEMORY: memory_threshold,
            AlertType.DISK: disk_threshold,
            AlertType.CONTAINER_CPU: container_cpu_threshold,
            AlertType.CONTAINER_MEMORY: container_memory_threshold,
        }
        self.confirm_checks = confirm_checks
        self._active: Dict[Tuple[AlertType, str], Alert] = {}
        self._pending: Dict[Tuple[AlertType, str], Tuple[int, datetime]] = {}
        self._ended: Deque[Alert] = deque(maxlen=ENDED_KEPT)

    def check(self, alert_type: AlertType, percent: float, detail: str = "", subject: str = "") -> Optional[Alert]:
        """Return the alert if it starts now, or the same alert with its end time if it ends now."""
        key = (alert_type, subject)
        threshold = self.thresholds[alert_type]
        current = self._active.get(key)
        if current:
            current.percent, current.detail = percent, detail

        if (percent > threshold) == (current is not None):
            self._pending.pop(key, None)
            return None

        count, first = self._pending.get(key, (0, datetime.now()))
        count += 1
        if count < self.confirm_checks:
            self._pending[key] = (count, first)
            return None

        self._pending.pop(key, None)
        if current:
            del self._active[key]
            logger.info(f"Alert ended: {alert_type.value} {subject} at {percent:.1f}%")
            ended = replace(current, resolved=first)
            self._ended.append(ended)
            return ended

        alert = Alert(alert_type, percent, threshold, detail, since=first, subject=subject)
        self._active[key] = alert
        logger.warning(f"Alert started: {alert_type.value} {subject} at {percent:.1f}%")
        return alert

    def subjects(self) -> Set[str]:
        """Containers with an open alert, or about to have one."""
        return {subject for _, subject in [*self._active, *self._pending] if subject}

    def active(self) -> List[Alert]:
        return list(self._active.values())

    def ended(self) -> List[Alert]:
        """Last alerts that ended since the bot started, the newest first."""
        return list(reversed(self._ended))
