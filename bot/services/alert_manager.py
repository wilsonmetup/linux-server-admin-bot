"""
Decides when a metric enters and leaves the alert state: one message for each change, none in between.
"""
from dataclasses import replace
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from bot.models import Alert
from config import get_logger
from config.constants import AlertType

logger = get_logger(__name__)


class AlertManager:
    """Keeps the alert state of each metric."""

    def __init__(
        self, cpu_threshold: float, memory_threshold: float, disk_threshold: float, confirm_checks: int = 2
    ) -> None:
        self.thresholds = {
            AlertType.CPU: cpu_threshold,
            AlertType.MEMORY: memory_threshold,
            AlertType.DISK: disk_threshold,
        }
        self.confirm_checks = confirm_checks
        self._active: Dict[AlertType, Alert] = {}
        self._pending: Dict[AlertType, Tuple[int, datetime]] = {}

    def check(self, alert_type: AlertType, percent: float, detail: str = "") -> Optional[Alert]:
        """Return the alert if it starts now, or the same alert with its end time if it ends now."""
        threshold = self.thresholds[alert_type]
        current = self._active.get(alert_type)
        if current:
            current.percent, current.detail = percent, detail

        if (percent > threshold) == (current is not None):
            self._pending.pop(alert_type, None)
            return None

        count, first = self._pending.get(alert_type, (0, datetime.now()))
        count += 1
        if count < self.confirm_checks:
            self._pending[alert_type] = (count, first)
            return None

        self._pending.pop(alert_type, None)
        if current:
            del self._active[alert_type]
            logger.info(f"Alert ended: {alert_type.value} at {percent:.1f}%")
            return replace(current, resolved=first)

        alert = Alert(alert_type, percent, threshold, detail, since=first)
        self._active[alert_type] = alert
        logger.warning(f"Alert started: {alert_type.value} at {percent:.1f}%")
        return alert

    def active(self) -> List[Alert]:
        return list(self._active.values())
