"""
Configuration settings using Pydantic for validation and type safety.
"""
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Telegram Configuration
    telegram_bot_token: str = Field(..., description="Telegram Bot API Token")
    telegram_allowed_user_ids: str = Field(
        ..., description="Comma-separated list of allowed user IDs"
    )

    # Alert Thresholds
    cpu_alert_threshold: int = Field(
        default=80, ge=1, le=100, description="CPU usage alert threshold (%)"
    )
    memory_alert_threshold: int = Field(
        default=80, ge=1, le=100, description="Memory usage alert threshold (%)"
    )
    disk_alert_threshold: int = Field(
        default=90, ge=1, le=100, description="Disk usage alert threshold (%)"
    )

    container_cpu_alert_threshold: int = Field(
        default=95, ge=1, le=100, description="Alert threshold for the CPU given to a container (%)"
    )
    container_memory_alert_threshold: int = Field(
        default=70, ge=1, le=100, description="Alert threshold for the memory given to a container (%)"
    )

    # Alert Settings
    alert_check_interval: int = Field(
        default=300, ge=60, description="Alert check interval in seconds"
    )
    alert_confirm_checks: int = Field(
        default=2, ge=1, description="Checks in a row needed to start or end an alert"
    )

    # Rate Limiting
    rate_limit_calls: int = Field(default=30, ge=1, description="Max calls per period")
    rate_limit_period: int = Field(default=60, ge=1, description="Rate limit period in seconds")

    # Logging
    log_level: str = Field(default="INFO", description="Logging level")

    # Healthcheck
    heartbeat_file: str = Field(
        default="/tmp/heartbeat", description="Touched each time Telegram answers"
    )

    # Silence and killed processes counter: a volume, to survive a restart
    data_dir: str = Field(default="/data", description="Folder of the bot state")

    # CPU and memory of the containers
    cgroup_dir: str = Field(default="/host/cgroup", description="Where the host /sys/fs/cgroup is mounted")

    @field_validator("telegram_allowed_user_ids")
    @classmethod
    def validate_user_ids(cls, v: str) -> str:
        """Validate that user IDs are comma-separated integers."""
        try:
            user_ids = [int(uid.strip()) for uid in v.split(",")]
            if not user_ids:
                raise ValueError("At least one user ID must be provided")
            return v
        except ValueError as e:
            raise ValueError(f"Invalid user IDs format: {e}") from e

    @property
    def allowed_user_ids(self) -> List[int]:
        """Get list of allowed user IDs as integers."""
        return [int(uid.strip()) for uid in self.telegram_allowed_user_ids.split(",")]


# Global settings instance
settings = Settings()
