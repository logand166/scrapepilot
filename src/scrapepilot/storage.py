"""Database schema management, duplicate-safe writes, and CSV/JSON export."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag

from sqlalchemy import Column, MetaData, String, Table, Text, insert, inspect, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .connections import safe_db_error
from .errors import StorageError
from .models import IDENTIFIER_RE, FieldSpec, canonicalize_item_url

logger = logging.getLogger("scrapepilot")

META_COLUMNS: tuple[tuple[str, str], ...] = (
    ("_row_key", "key"),
    ("_page_url", "page"),
    ("_item_url", "item"),
    ("_scraped_at", "scraped_at"),
    ("_job_id", "job"),
)
META_NAMES = tuple(name for name, _ in META_COLUMNS)
REQUIRED_EXISTING_COLUMNS = ("_page_url", "_item_url", "_scraped_at", "_job_id")


def _table_columns(fields: list[FieldSpec]) -> list[Column]:
    columns: list[Column] = [Column(field.name, Text(), nullable=True) for field in fields]
    columns.extend(
        [
            Column("_row_key", String(64), primary_key=True),
            Column("_page_url", Text(), nullable=False),
            Column("_item_url", Text(), nullable=True),
            Column("_scraped_at", String(32), nullable=False),
            Column("_job_id", String(32), nullable=False),
        ]
    )
    return columns


def _reflect(engine: Engine, table_name: str) -> Table:
    metadata = MetaData()
    return Table(table_name, metadata, autoload_with=engine)


def ensure_table(engine: Engine, table_name: str, fields: list[FieldSpec]) -> Table:
    """Create the destination table if needed and add any newly introduced field columns."""
    if not IDENTIFIER_RE.match(table_name):
        raise StorageError(f"Invalid table name: {table_name!r}")
    field_names = [field.name for field in fields]
    if len(set(field_names)) != len(field_names):
        raise StorageError("Recipe field names must be unique.")
    if any(name.startswith("_") for name in field_names):
        raise StorageError("Field names must not start with '_' (reserved for metadata columns).")

    try:
        inspector = inspect(engine)
        if not inspector.has_table(table_name):
            metadata = MetaData()
            Table(table_name, metadata, *_table_columns(fields)).create(engine)
            return _reflect(engine, table_name)

        existing = {column["name"] for column in inspector.get_columns(table_name)}
        if "_row_key" not in existing:
            raise StorageError(
                f"Table '{table_name}' already exists but does not look like a ScrapePilot table "
                "(the _row_key column is missing). Choose another table name."
            )
        missing = [name for name in field_names + list(REQUIRED_EXISTING_COLUMNS) if name not in existing]
        if missing:
            preparer = engine.dialect.identifier_preparer
            quoted_table = preparer.quote(table_name)
            with engine.begin() as conn:
                for column_name in missing:
                    quoted_column = preparer.quote(column_name)
                    conn.execute(text(f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} TEXT"))
            logger.info("Added %d column(s) to table %s: %s", len(missing), table_name, missing)
        return _reflect(engine, table_name)
    except StorageError:
        raise
    except Exception as exc:
        logger.exception("ensure_table failed for %s", table_name)
        raise StorageError(f"Could not prepare table '{table_name}': {safe_db_error(exc)}") from exc


def _chunks(values: list[str], size: int = 500) -> Iterable[list[str]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def write_records(engine: Engine, table: Table, records: list[dict[str, Any]], mode: str) -> dict[str, int]:
    """Insert/update one page of records inside a single transaction.

    Existing rows are detected by _row_key. In 'upsert' mode they are updated with fresh values;
    in 'append' mode they are left untouched. This is portable across SQLite, PostgreSQL, and MySQL.
    """
    counts = {"inserted": 0, "updated": 0, "skipped_existing": 0}
    if not records:
        return counts

    keys = [record["_row_key"] for record in records]
    try:
        with engine.begin() as conn:
            existing: set[str] = set()
            for chunk in _chunks(keys):
                found = conn.execute(select(table.c._row_key).where(table.c._row_key.in_(chunk))).scalars()
                existing.update(found)

            for record in records:
                key = record["_row_key"]
                if key in existing:
                    if mode == "upsert":
                        values = {name: value for name, value in record.items() if name != "_row_key"}
                        conn.execute(update(table).where(table.c._row_key == key).values(**values))
                        counts["updated"] += 1
                    else:
                        counts["skipped_existing"] += 1
                else:
                    conn.execute(insert(table).values(**record))
                    existing.add(key)
                    counts["inserted"] += 1
    except SQLAlchemyError as exc:
        logger.exception("write_records failed for table %s", table.name)
        raise StorageError(f"Could not write rows to table '{table.name}': {safe_db_error(exc)}") from exc
    return counts


def build_records(
    raw_rows: list[dict[str, Any]],
    fields: list[FieldSpec],
    *,
    page_url: str,
    job_id: str,
    scraped_at: str,
) -> tuple[list[dict[str, Any]], int]:
    """Normalize extracted rows, compute stable keys, and remove duplicates inside this page."""
    field_names = [field.name for field in fields]
    url_fields = [field.name for field in fields if field.type == "url"]
    page_clean = urldefrag(page_url)[0]
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicates = 0

    for raw in raw_rows:
        values = {name: str(raw.get(name, "") or "").strip() for name in field_names}
        item_url: str | None = None
        for name in url_fields:
            if values.get(name):
                item_url = canonicalize_item_url(values[name]) or None
                break
        if item_url:
            identity = item_url
        else:
            canonical = json.dumps(
                {name: values[name] for name in sorted(field_names)},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            identity = page_clean + "|" + canonical
        row_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        if row_key in seen:
            duplicates += 1
            continue
        seen.add(row_key)
        record: dict[str, Any] = dict(values)
        record.update(
            {
                "_row_key": row_key,
                "_page_url": page_clean,
                "_item_url": item_url,
                "_scraped_at": scraped_at,
                "_job_id": job_id,
            }
        )
        records.append(record)
    return records, duplicates


def table_exists(engine: Engine, table_name: str) -> bool:
    try:
        return inspect(engine).has_table(table_name)
    except Exception as exc:
        raise StorageError(f"Could not inspect the database: {safe_db_error(exc)}") from exc


def export_table(
    engine: Engine,
    table_name: str,
    fmt: str,
    output_path: Path,
    *,
    include_metadata: bool = False,
) -> tuple[int, Path]:
    """Export a table to CSV (UTF-8 with BOM for Excel) or JSON. Returns (row_count, path)."""
    fmt = fmt.lower()
    if fmt not in {"csv", "json"}:
        raise StorageError("Export format must be 'csv' or 'json'.")
    if not table_exists(engine, table_name):
        raise StorageError(f"Table '{table_name}' does not exist yet. Run the recipe first.")
    try:
        table = _reflect(engine, table_name)
        columns = [column for column in table.columns if include_metadata or not column.name.startswith("_")]
        if not columns:
            raise StorageError(f"Table '{table_name}' has no data columns to export.")
        with engine.connect() as conn:
            result = conn.execute(select(*columns))
            headers = list(result.keys())
            rows = [list(row) for row in result.all()]
    except StorageError:
        raise
    except Exception as exc:
        logger.exception("Export failed for table %s", table_name)
        raise StorageError(f"Could not read table '{table_name}': {safe_db_error(exc)}") from exc

    output_path = Path(output_path).expanduser()
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "csv":
            with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(headers)
                for row in rows:
                    writer.writerow(["" if value is None else value for value in row])
        else:
            payload = [
                {header: ("" if value is None else value) for header, value in zip(headers, row, strict=True)}
                for row in rows
            ]
            output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise StorageError(f"Could not write export file '{output_path}': {exc}") from exc
    return len(rows), output_path
