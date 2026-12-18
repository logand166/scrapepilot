"""Tests for schema management, duplicate-safe writes, and exports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from scrapepilot.errors import StorageError
from scrapepilot.models import FieldSpec
from scrapepilot.storage import build_records, ensure_table, export_table, write_records

FIELDS = [
    FieldSpec(name="link", selector="a", attr="href", type="url"),
    FieldSpec(name="title", selector="h3"),
    FieldSpec(name="price", selector=".price"),
]


def sqlite_engine(tmp_path: Path):
    return create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")


def test_ensure_table_creates_columns_and_metadata(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    table = ensure_table(engine, "products", FIELDS)
    assert table.name == "products"
    columns = {column["name"] for column in inspect(engine).get_columns("products")}
    assert columns == {"link", "title", "price", "_row_key", "_page_url", "_item_url", "_scraped_at", "_job_id"}
    pk = inspect(engine).get_pk_constraint("products")
    assert pk["constrained_columns"] == ["_row_key"]

    # Calling again is a no-op.
    ensure_table(engine, "products", FIELDS)
    engine.dispose()


def test_ensure_table_adds_new_field_columns(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    ensure_table(engine, "products", FIELDS)
    extended = FIELDS + [FieldSpec(name="rating", selector=".rating")]
    table = ensure_table(engine, "products", extended)
    columns = {column["name"] for column in inspect(engine).get_columns("products")}
    assert "rating" in columns
    assert "rating" in table.c
    engine.dispose()


def test_ensure_table_rejects_foreign_tables_and_bad_names(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)"))
    with pytest.raises(StorageError, match="does not look like a ScrapePilot table"):
        ensure_table(engine, "users", FIELDS)
    with pytest.raises(StorageError, match="Invalid table name"):
        ensure_table(engine, "bad name; DROP TABLE users", FIELDS)
    engine.dispose()


def test_build_records_is_stable_and_skips_duplicates() -> None:
    raw = [
        {"link": "https://shop.test/p/1#reviews", "title": "  Headphones ", "price": "$10"},
        {"link": "https://shop.test/p/1", "title": "Headphones (duplicate link)", "price": "$10"},
        {"link": "https://shop.test/p/2", "title": "Mouse", "price": "$5"},
    ]
    first, duplicates = build_records(
        raw, FIELDS, page_url="https://shop.test/list#top", job_id="job1", scraped_at="2026-01-01T00:00:00+00:00"
    )
    assert duplicates == 1
    assert len(first) == 2
    assert first[0]["title"] == "Headphones"
    assert first[0]["_item_url"] == "https://shop.test/p/1"
    assert first[0]["_page_url"] == "https://shop.test/list"
    assert first[0]["_job_id"] == "job1"
    assert len(first[0]["_row_key"]) == 64

    second, _ = build_records(
        raw, FIELDS, page_url="https://shop.test/list", job_id="job2", scraped_at="2026-02-01T00:00:00+00:00"
    )
    assert [row["_row_key"] for row in first] == [row["_row_key"] for row in second]


def test_build_records_without_url_fields_uses_page_and_values() -> None:
    fields = [FieldSpec(name="title", selector="h3"), FieldSpec(name="price", selector=".price")]
    page_a, _ = build_records(
        [{"title": "Widget", "price": "$1"}],
        fields,
        page_url="https://shop.test/page-1",
        job_id="j1",
        scraped_at="t",
    )
    page_b, _ = build_records(
        [{"title": "Widget", "price": "$1"}],
        fields,
        page_url="https://shop.test/page-2",
        job_id="j2",
        scraped_at="t",
    )
    assert page_a[0]["_row_key"] != page_b[0]["_row_key"]
    assert page_a[0]["_item_url"] is None


def test_build_records_recognises_the_same_amazon_product_across_link_variants() -> None:
    raw = [
        {
            "link": "https://www.amazon.eg/-/en/Some-Slug/dp/B0GL8XT4M4/ref=sr_1_5?_encoding=UTF8&qid=1&sr=1-5",
            "title": "Hoodie",
            "price": "EGP 359.99",
        },
        {
            "link": "https://www.amazon.eg/Other-Slug/dp/B0GL8XT4M4/ref=sr_1_9?th=1&psc=1",
            "title": "Hoodie (same product)",
            "price": "EGP 359.99",
        },
    ]
    records, duplicates = build_records(
        raw, FIELDS, page_url="https://www.amazon.eg/s?k=hoodies", job_id="job1", scraped_at="t"
    )
    assert duplicates == 1
    assert len(records) == 1
    assert records[0]["_item_url"] == "https://www.amazon.eg/dp/B0GL8XT4M4"
    assert records[0]["link"].startswith("https://www.amazon.eg/-/en/")


def _records(*items: tuple[str, str, str]) -> list[dict[str, str]]:
    raw = [{"link": link, "title": title, "price": price} for link, title, price in items]
    records, _ = build_records(raw, FIELDS, page_url="https://shop.test/", job_id="job1", scraped_at="t")
    return records


def test_write_records_upsert_and_append(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    table = ensure_table(engine, "products", FIELDS)

    batch = _records(("https://shop.test/1", "A", "$1"), ("https://shop.test/2", "B", "$2"))
    first = write_records(engine, table, batch, "upsert")
    assert first == {"inserted": 2, "updated": 0, "skipped_existing": 0}

    changed = _records(("https://shop.test/1", "A2", "$9"), ("https://shop.test/3", "C", "$3"))
    updated = write_records(engine, table, changed, "upsert")
    assert updated == {"inserted": 1, "updated": 1, "skipped_existing": 0}

    appended = write_records(engine, table, _records(("https://shop.test/2", "B-changed", "$0")), "append")
    assert appended == {"inserted": 0, "updated": 0, "skipped_existing": 1}

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT _item_url, title, price FROM products ORDER BY _item_url")).all()
    assert rows == [
        ("https://shop.test/1", "A2", "$9"),
        ("https://shop.test/2", "B", "$2"),
        ("https://shop.test/3", "C", "$3"),
    ]
    assert write_records(engine, table, [], "upsert") == {"inserted": 0, "updated": 0, "skipped_existing": 0}
    engine.dispose()


def test_write_records_handles_duplicate_keys_inside_one_batch(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    table = ensure_table(engine, "products", FIELDS)
    records = _records(("https://shop.test/1", "A", "$1"))
    records.append(dict(records[0], title="A again"))
    counts = write_records(engine, table, records, "upsert")
    # The first occurrence is inserted; the second one in the same batch is treated as existing and updated.
    assert counts == {"inserted": 1, "updated": 1, "skipped_existing": 0}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one() == 1
    engine.dispose()


def _seed_products(engine) -> None:
    table = ensure_table(engine, "products", FIELDS)
    write_records(
        engine,
        table,
        _records(("https://shop.test/1", 'Café, "quoted"', "$1"), ("https://shop.test/2", "B", "$2")),
        "upsert",
    )


def test_export_csv_excludes_metadata_by_default(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    _seed_products(engine)
    output = tmp_path / "exports" / "products.csv"
    count, written = export_table(engine, "products", "csv", output)
    assert (count, written) == (2, output)
    raw = output.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM so Excel opens it correctly.
    text_data = raw.decode("utf-8-sig")
    rows = list(csv.reader(text_data.splitlines()))
    assert rows[0] == ["link", "title", "price"]
    assert sorted(rows[1:]) == [
        ["https://shop.test/1", 'Café, "quoted"', "$1"],
        ["https://shop.test/2", "B", "$2"],
    ]
    engine.dispose()


def test_export_json_and_metadata(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    _seed_products(engine)
    output = tmp_path / "products.json"
    count, _ = export_table(engine, "products", "json", output, include_metadata=True)
    assert count == 2
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload) == 2
    assert {"link", "title", "price", "_row_key", "_page_url", "_scraped_at", "_job_id"} <= set(payload[0])
    engine.dispose()


def test_export_errors(tmp_path: Path) -> None:
    engine = sqlite_engine(tmp_path)
    with pytest.raises(StorageError, match="does not exist yet"):
        export_table(engine, "products", "csv", tmp_path / "out.csv")
    _seed_products(engine)
    with pytest.raises(StorageError, match="must be 'csv' or 'json'"):
        export_table(engine, "products", "xlsx", tmp_path / "out.xlsx")
    engine.dispose()
