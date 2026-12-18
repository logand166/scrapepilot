"""Tests for connection definitions, secure credential storage, and destination resolution."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import MetaData, Table
from sqlalchemy.dialects import mysql, postgresql
from sqlalchemy.schema import CreateTable

import scrapepilot.connections as connections
from scrapepilot.connections import (
    ConnectionConfig,
    ConnectionStore,
    build_url,
    resolve_destination,
    safe_db_error,
    validate_connection_name,
)
from scrapepilot.errors import ConnectionNotFoundError, InvalidInputError, StorageError
from scrapepilot.models import Destination, FieldSpec
from scrapepilot.storage import _table_columns


class FakeKeyring:
    def __init__(self) -> None:
        self.secrets: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.secrets.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.secrets[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        if (service, name) not in self.secrets:
            raise KeyError(name)
        del self.secrets[(service, name)]


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> FakeKeyring:
    fake = FakeKeyring()
    monkeypatch.setattr(connections.keyring, "get_password", fake.get_password)
    monkeypatch.setattr(connections.keyring, "set_password", fake.set_password)
    monkeypatch.setattr(connections.keyring, "delete_password", fake.delete_password)
    return fake


@pytest.fixture
def tested_connections(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def fake_test(config: ConnectionConfig, password: str) -> None:
        calls.append((config.name, password))

    monkeypatch.setattr(connections, "test_connection", fake_test)
    return calls


def pg_config(name: str = "warehouse") -> ConnectionConfig:
    return ConnectionConfig(
        name=name,
        dialect="postgresql",
        host="db.internal",
        port=5432,
        database="analytics",
        username="scraper",
        sslmode="require",
    )


@pytest.mark.parametrize("name", ["sales_db", "Warehouse-1", "a", "x" * 40])
def test_valid_connection_names(name: str) -> None:
    assert validate_connection_name(f"  {name} ") == name


@pytest.mark.parametrize("name", ["", "has space", "bad/name", "-leading", "_leading", "x" * 41, "semi;colon"])
def test_invalid_connection_names(name: str) -> None:
    with pytest.raises(InvalidInputError):
        validate_connection_name(name)


def test_build_url_postgresql_encodes_password_and_ssl() -> None:
    url = build_url(pg_config(), "p@ss:/word#1")
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db.internal"
    assert url.port == 5432
    assert url.database == "analytics"
    assert url.username == "scraper"
    assert url.password == "p@ss:/word#1"
    assert dict(url.query) == {"sslmode": "require"}
    rendered = url.render_as_string(hide_password=False)
    assert "p%40ss%3A%2Fword%231" in rendered
    assert "p@ss:/word#1" not in rendered
    assert str(url).count("***") == 1  # Default string form hides the password.


def test_build_url_mysql_defaults_and_no_ssl() -> None:
    config = ConnectionConfig(
        name="shop",
        dialect="mysql",
        host="127.0.0.1",
        port=3306,
        database="shop",
        username="root",
    )
    url = build_url(config, "secret")
    assert url.drivername == "mysql+pymysql"
    assert dict(url.query) == {}
    assert url.port == 3306


def test_table_ddl_compiles_for_postgresql_and_mysql() -> None:
    fields = [FieldSpec(name="link", selector="a", attr="href", type="url"), FieldSpec(name="title", selector="h3")]
    for dialect, marker in ((postgresql.dialect(), "VARCHAR(64)"), (mysql.dialect(), "VARCHAR(64)")):
        metadata = MetaData()
        table = Table("products", metadata, *_table_columns(fields))
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE products" in ddl
        assert "_row_key" in ddl
        assert marker in ddl
        assert ddl.count("TEXT") == 4
        assert table.primary_key.columns.keys() == ["_row_key"]


def test_connection_store_roundtrip_with_fake_keyring(
    fake_keyring: FakeKeyring, tested_connections: list[tuple[str, str]], tmp_path: Path, isolated_home: Path
) -> None:
    store = ConnectionStore()
    assert store.path == isolated_home / "connections.json"
    assert store.list_connections() == []

    config = pg_config()
    store.add(config, "s3cret!")
    assert tested_connections == [("warehouse", "s3cret!")]
    assert store.get("warehouse") == config
    assert store.get_password("warehouse") == "s3cret!"
    assert [item.name for item in store.list_connections()] == ["warehouse"]

    # The password never touches the plain JSON file.
    raw = store.path.read_text(encoding="utf-8")
    assert "s3cret!" not in raw
    assert "warehouse" in raw

    with pytest.raises(InvalidInputError, match="already exists"):
        store.add(config, "other")
    store.add(config, "new-password", overwrite=True)
    assert store.get_password("warehouse") == "new-password"
    # Overwrite tested the new password before replacing it.
    assert tested_connections[-1] == ("warehouse", "new-password")

    store.remove("warehouse")
    assert store.list_connections() == []
    assert store.get_password("warehouse") is None
    with pytest.raises(ConnectionNotFoundError):
        store.get("warehouse")
    with pytest.raises(ConnectionNotFoundError):
        store.remove("warehouse")


def test_failed_test_is_not_stored(
    fake_keyring: FakeKeyring, monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    def failing_test(config: ConnectionConfig, password: str) -> None:
        raise StorageError("Could not connect")

    monkeypatch.setattr(connections, "test_connection", failing_test)
    store = ConnectionStore()
    with pytest.raises(StorageError):
        store.add(pg_config("broken"), "pw")
    assert store.list_connections() == []
    assert fake_keyring.secrets == {}
    assert not store.path.exists()


def test_failed_keyring_write_rolls_back(
    fake_keyring: FakeKeyring, tested_connections: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_set(service: str, name: str, value: str) -> None:
        raise RuntimeError("Credential Manager is locked")

    monkeypatch.setattr(connections.keyring, "set_password", broken_set)
    store = ConnectionStore()
    with pytest.raises(StorageError, match="Credential Manager"):
        store.add(pg_config(), "pw")
    assert store.list_connections() == []
    assert fake_keyring.secrets == {}


def test_remove_keeps_going_when_keyring_entry_is_missing(
    fake_keyring: FakeKeyring, tested_connections: list[tuple[str, str]]
) -> None:
    store = ConnectionStore()
    store.add(pg_config(), "pw")
    fake_keyring.secrets.clear()
    store.remove("warehouse")
    assert store.list_connections() == []


def test_resolve_sqlite_destination(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    db_path = tmp_path / "nested" / "data.db"
    info = resolve_destination(Destination(type="sqlite", path=str(db_path)), store)
    try:
        assert info.kind == "sqlite"
        assert info.label == f"SQLite | {db_path.resolve()}"
        assert db_path.parent.is_dir()
    finally:
        info.engine.dispose()


def test_resolve_connection_destination_errors(fake_keyring: FakeKeyring, tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    with pytest.raises(ConnectionNotFoundError):
        resolve_destination(Destination(type="connection", name="missing"), store)

    # Simulate a saved connection whose password vanished from Credential Manager.
    store.path.write_text(
        '{"connections": [{"name": "pg", "dialect": "postgresql", "host": "h", "port": 5432, '
        '"database": "d", "username": "u"}]}',
        encoding="utf-8",
    )
    with pytest.raises(StorageError, match="password for connection 'pg' was not found"):
        resolve_destination(Destination(type="connection", name="pg"), store)


def test_safe_db_error_never_leaks_full_url() -> None:
    class FakeOrig(Exception):
        pass

    class FakeError(Exception):
        def __init__(self) -> None:
            super().__init__("SELECT 1")
            self.orig = FakeOrig("connection refused\nsecond line")

    message = safe_db_error(FakeError())
    assert message == "FakeOrig: connection refused"
