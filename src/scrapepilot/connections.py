"""Saved PostgreSQL/MySQL connection definitions, with passwords kept in Windows Credential Manager."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

import keyring
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

from .config import KEYRING_SERVICE, connections_file
from .errors import ConnectionNotFoundError, InvalidInputError, StorageError
from .models import CONNECTION_NAME_RE

logger = logging.getLogger("scrapepilot")

Dialect = Literal["postgresql", "mysql"]
DEFAULT_PORTS: dict[str, int] = {"postgresql": 5432, "mysql": 3306}


class ConnectionConfig(BaseModel):
    name: str
    dialect: Dialect
    host: str
    port: int = Field(ge=1, le=65535)
    database: str
    username: str
    sslmode: str | None = None


@dataclass(frozen=True)
class DestinationInfo:
    engine: Engine
    label: str
    kind: str


def validate_connection_name(name: str) -> str:
    value = (name or "").strip()
    if not CONNECTION_NAME_RE.match(value):
        raise InvalidInputError(
            "Connection names must start with a letter or digit and use only letters, digits, "
            "hyphens, and underscores (max 40 characters)."
        )
    return value


def build_url(config: ConnectionConfig, password: str) -> URL:
    """Build the SQLAlchemy URL for a saved connection. Passwords are URL-encoded safely."""
    if config.dialect == "postgresql":
        drivername = "postgresql+psycopg"
        query = {"sslmode": config.sslmode} if config.sslmode else {}
    else:
        drivername = "mysql+pymysql"
        query = {}
    return URL.create(
        drivername,
        username=config.username,
        password=password,
        host=config.host,
        port=config.port,
        database=config.database,
        query=query,
    )


def safe_db_error(exc: Exception) -> str:
    """Return a concise database error message without connection URLs or passwords."""
    orig = getattr(exc, "orig", None)
    if orig is not None:
        message = str(orig).strip().splitlines()[0]
        return f"{type(orig).__name__}: {message}" if message else type(orig).__name__
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def create_db_engine(config: ConnectionConfig, password: str) -> Engine:
    url = build_url(config, password)
    try:
        return create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 10},
        )
    except Exception as exc:  # e.g. a missing optional driver
        raise StorageError(f"Could not prepare the {config.dialect} driver: {safe_db_error(exc)}") from exc


def test_connection(config: ConnectionConfig, password: str) -> None:
    engine = create_db_engine(config, password)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.info("Connection test failed for %s/%s: %s", config.dialect, config.name, safe_db_error(exc))
        raise StorageError(
            f"Could not connect to {config.dialect} at {config.host}:{config.port} "
            f"(database '{config.database}', user '{config.username}').\n"
            f"Details: {safe_db_error(exc)}"
        ) from exc
    finally:
        engine.dispose()


class ConnectionStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else connections_file()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    # ----- non-secret JSON -----
    def _load(self) -> dict[str, ConnectionConfig]:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            items = raw.get("connections", raw) if isinstance(raw, dict) else raw
            result: dict[str, ConnectionConfig] = {}
            for entry in items or []:
                config = ConnectionConfig.model_validate(entry)
                result[config.name] = config
            return result
        except (OSError, json.JSONDecodeError, ValidationError, TypeError) as exc:
            logger.exception("Could not read connections file %s", self.path)
            raise StorageError(f"Connections file could not be read ({self.path}): {exc}") from exc

    def _save(self, configs: dict[str, ConnectionConfig]) -> None:
        ordered = sorted(configs.values(), key=lambda c: c.name)
        payload = {"connections": [cfg.model_dump(mode="json") for cfg in ordered]}
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, self.path)

    # ----- password storage -----
    def get_password(self, name: str) -> str | None:
        try:
            return keyring.get_password(KEYRING_SERVICE, name)
        except Exception as exc:
            logger.exception("keyring.get_password failed for %s", name)
            raise StorageError(f"Could not read the saved password from Windows Credential Manager: {exc}") from exc

    def _set_password(self, name: str, password: str) -> None:
        try:
            keyring.set_password(KEYRING_SERVICE, name, password)
        except Exception as exc:
            logger.exception("keyring.set_password failed for %s", name)
            raise StorageError(f"Could not save the password in Windows Credential Manager: {exc}") from exc

    def _delete_password(self, name: str) -> None:
        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except Exception as exc:  # missing entry or unavailable backend
            logger.info("Could not delete keyring entry for %s: %s", name, exc)

    # ----- public API -----
    def list_connections(self) -> list[ConnectionConfig]:
        return sorted(self._load().values(), key=lambda c: c.name)

    def get(self, name: str) -> ConnectionConfig:
        configs = self._load()
        config = configs.get(name)
        if config is None:
            raise ConnectionNotFoundError(
                f"Connection '{name}' was not found. Run 'scrapepilot connections list' or add it with "
                "'scrapepilot connections add'."
            )
        return config

    def add(self, config: ConnectionConfig, password: str, *, overwrite: bool = False) -> None:
        configs = self._load()
        if config.name in configs and not overwrite:
            raise InvalidInputError(
                f"Connection '{config.name}' already exists. Choose another name or pass --overwrite."
            )
        # Verify before storing anything.
        test_connection(config, password)
        try:
            self._set_password(config.name, password)
        except StorageError:
            self._delete_password(config.name)
            raise
        configs[config.name] = config
        self._save(configs)

    def remove(self, name: str) -> None:
        configs = self._load()
        if name not in configs:
            raise ConnectionNotFoundError(f"Connection '{name}' was not found.")
        del configs[name]
        self._save(configs)
        self._delete_password(name)


def resolve_destination(destination, store: ConnectionStore) -> DestinationInfo:
    """Create an engine and a friendly label from a recipe Destination."""
    if destination.type == "sqlite":
        path = Path(destination.path or "").expanduser()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not create the SQLite folder '{path.parent}': {exc}") from exc
        url = f"sqlite:///{path.resolve().as_posix()}"
        engine = create_engine(url)
        return DestinationInfo(engine=engine, label=f"SQLite | {path.resolve()}", kind="sqlite")

    config = store.get(destination.name or "")
    password = store.get_password(config.name)
    if password is None:
        raise StorageError(
            f"The password for connection '{config.name}' was not found in Windows Credential Manager. "
            f"Re-add the connection with 'scrapepilot connections add'."
        )
    engine = create_db_engine(config, password)
    label = f"{config.dialect.capitalize()} | {config.username}@{config.host}:{config.port}/{config.database}"
    return DestinationInfo(engine=engine, label=label, kind=config.dialect)


def destination_label_for(destination, store: ConnectionStore) -> str:
    """Return a friendly destination label without opening a database connection."""
    if destination.type == "sqlite":
        return f"SQLite | {Path(destination.path or '').expanduser().resolve()}"
    config = store.get(destination.name or "")
    return f"{config.dialect.capitalize()} | {config.username}@{config.host}:{config.port}/{config.database}"


def connection_url_for_display(config: ConnectionConfig) -> str:
    """Display helper: never includes the password."""
    user = quote_plus(config.username)
    host = f"{config.host}:{config.port}"
    return f"{config.dialect}://{user}@{host}/{config.database}"
