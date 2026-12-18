"""Paths, constants, logging, and small cross-cutting helpers."""

from __future__ import annotations

import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import platformdirs

from . import __version__

APP_NAME = "ScrapePilot"
USER_AGENT = f"ScrapePilot/{__version__}"
ROBOTS_AGENT = "ScrapePilot"
KEYRING_SERVICE = "scrapepilot"
RATE_LIMIT_SECONDS = 1.0
DEFAULT_MAX_PAGES = 3
MAX_PAGES_LIMIT = 100
PAGE_TIMEOUT_MS = 30_000

logger = logging.getLogger("scrapepilot")


def app_dir() -> Path:
    """Return the per-user application directory (overridable for tests)."""
    override = os.environ.get("SCRAPEPILOT_HOME")
    base = Path(override).expanduser() if override else Path(platformdirs.user_data_dir(APP_NAME, appauthor=False))
    base.mkdir(parents=True, exist_ok=True)
    return base


def recipes_dir() -> Path:
    path = app_dir() / "recipes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_db_path() -> Path:
    return app_dir() / "scrapepilot.db"


def connections_file() -> Path:
    return app_dir() / "connections.json"


def log_file() -> Path:
    path = app_dir() / "logs" / "scrapepilot.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def configure_logging() -> None:
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        handler = logging.FileHandler(log_file(), encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)


def make_console_streams_safe() -> None:
    """Avoid crashes when a legacy Windows code page cannot render scraped text."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="replace")
        except (ValueError, OSError):
            pass


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def timestamp_slug() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")
