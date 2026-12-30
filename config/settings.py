"""
Configuration settings using Pydantic for validation and type safety.
"""
import logging
from typing import Any, List, Optional
from urllib.parse import urlsplit

from pydantic import Field, ValidationError, ValidationInfo, ValidatorFunctionWrapHandler, field_validator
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
        default=95, ge=1, le=100, description="Alert threshold for the memory given to a container (%)"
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

    # History of the metrics
    database_path: str = Field(default="", description="SQLite file; empty: monitoring.sqlite3 in data_dir")
    metrics_interval_seconds: int = Field(default=60, ge=10, le=3600, description="Seconds between two samples")
    history_retention_days: int = Field(default=30, ge=1, le=365, description="Days of history to keep")
    history_max_points: int = Field(default=300, ge=50, le=2000, description="Max points of a chart")

    # Mini App: without a URL the HTTP server does not start
    webapp_url: Optional[str] = Field(default=None, description="Public https address of the Mini App")
    webapp_host: str = Field(default="0.0.0.0", description="Address to listen on, inside the container")
    webapp_port: int = Field(default=8080, ge=1, le=65535, description="Port to listen on")
    webapp_auth_max_age_seconds: int = Field(
        default=300, ge=30, le=3600, description="Max age of the Telegram login data"
    )
    webapp_session_minutes: int = Field(default=60, ge=5, le=1440, description="Length of a Mini App session")
    webapp_rate_limit: int = Field(default=120, ge=10, description="Max API calls per minute and user")
    webapp_static_dir: str = Field(default="/app/webapp", description="Built frontend")

    @field_validator("webapp_url")
    @classmethod
    def validate_webapp_url(cls, v: Optional[str]) -> Optional[str]:
        """Telegram opens a Mini App only over https."""
        if not v or not v.strip():
            return None
        parts = urlsplit(v.strip())
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("WEBAPP_URL must be an https address")
        return v.strip()

    @field_validator(
        "metrics_interval_seconds", "history_retention_days", "history_max_points", "webapp_url", "webapp_port",
        "webapp_auth_max_age_seconds", "webapp_session_minutes", "webapp_rate_limit",
        mode="wrap",
    )
    @classmethod
    def optional_part(cls, v: Any, check: ValidatorFunctionWrapHandler, info: ValidationInfo) -> Any:
        """A mistake in the Mini App or in the history must not stop the alerts: back to the default."""
        try:
            return check(v)
        except ValidationError as e:
            name = info.field_name or ""
            default = cls.model_fields[name].default
            logging.getLogger(__name__).error(f"{name.upper()} ignored, using {default}: {e.errors()[0]['msg']}")
            return default

    @property
    def history_file(self) -> str:
        return self.database_path or f"{self.data_dir}/monitoring.sqlite3"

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
