"""Application configuration and structured logging setup."""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed environment settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "BookFlow AI Backend"
    app_version: str = "1.0.0"
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "https://bookflow-ai-phi.vercel.app"
    )

    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'bookflow.db').as_posix()}"
    upload_dir: str = "uploads"
    generated_dir: str = "generated"
    kdp_profile_dir: str = "kdp_profiles"
    max_upload_size_mb: int = Field(default=200, ge=1, le=2048)

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    ocr_engine: str = "auto"
    tesseract_cmd: str = ""
    ocr_dpi: int = Field(default=250, ge=72, le=600)
    scanned_text_threshold: int = Field(default=40, ge=0, le=500)

    target_workflow_seconds: int = Field(default=7200, ge=60)
    rate_limit_requests: int = Field(default=120, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    kdp_base_url: str = "https://kdp.amazon.com"
    kdp_headless: bool = False
    kdp_auth_timeout_seconds: int = Field(default=600, ge=30)
    kdp_action_timeout_ms: int = Field(default=30000, ge=1000)
    kdp_publish_button_timeout_seconds: int = Field(default=120, ge=15)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        return p if p.is_absolute() else (BACKEND_ROOT / p).resolve()

    @property
    def generated_path(self) -> Path:
        p = Path(self.generated_dir)
        return p if p.is_absolute() else (BACKEND_ROOT / p).resolve()

    @property
    def kdp_profile_path(self) -> Path:
        p = Path(self.kdp_profile_dir)
        return p if p.is_absolute() else (BACKEND_ROOT / p).resolve()

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        self.upload_path.mkdir(parents=True, exist_ok=True)
        self.generated_path.mkdir(parents=True, exist_ok=True)
        self.kdp_profile_path.mkdir(parents=True, exist_ok=True)


class SecretRedactingFilter(logging.Filter):
    """Prevents accidental leakage of API keys or bearer tokens in logs."""

    _patterns = (
        re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
        re.compile(r"(?i)(api[_-]?key|token|password|secret|authorization)\s*[:=]\s*([^\s,;'\"]+)"),
    )

    def __init__(self, secrets_to_mask: list[str] | None = None) -> None:
        super().__init__()
        self._secrets = [s for s in (secrets_to_mask or []) if s and len(s) >= 6]

    def _redact(self, text: str) -> str:
        masked = text
        for secret in self._secrets:
            masked = masked.replace(secret, "***REDACTED***")
        masked = self._patterns[0].sub("***REDACTED_KEY***", masked)
        masked = self._patterns[1].sub(r"\1=***REDACTED***", masked)
        return masked

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self._redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON for clean observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in ("job_id", "stage", "method", "path", "status_code", "duration_ms"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(settings: Settings | None = None) -> None:
    """Configure root structured logger with secret redaction."""
    cfg = settings or get_settings()
    level = getattr(logging, cfg.log_level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    handler = logging.StreamHandler()
    handler.setLevel(level)
    handler.setFormatter(StructuredJsonFormatter())
    handler.addFilter(SecretRedactingFilter([cfg.gemini_api_key]))

    root.handlers.clear()
    root.addHandler(handler)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    settings = Settings()
    settings.ensure_directories()
    return settings
