"""
Application constants and enums.
"""
from enum import Enum


class AlertType(str, Enum):
    """Metrics that can raise an alert."""

    CPU = "cpu"
    MEMORY = "memory"
    DISK = "disk"
    CONTAINER_CPU = "container_cpu"
    CONTAINER_MEMORY = "container_memory"
