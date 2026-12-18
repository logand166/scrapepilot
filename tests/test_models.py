"""Tests for Pydantic models and normalization helpers."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from scrapepilot.config import utc_now
from scrapepilot.errors import InvalidInputError
from scrapepilot.models import (
    Destination,
    FieldSpec,
    Recipe,
    RunStats,
    canonicalize_item_url,
    default_table_name,
    normalize_identifier,
    normalize_recipe_name,
    resolve_url,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Products 2024!", "products_2024"),
        ("  Hello---World  ", "hello_world"),
        ("2024 sales", "t_2024_sales"),
        ("___", "data"),
        ("", "data"),
        ("مبيعات", "data"),
        ("Café Menu", "cafe_menu"),
    ],
)
def test_normalize_identifier(raw: str, expected: str) -> None:
    assert normalize_identifier(raw) == expected


def test_normalize_identifier_fallback_and_truncation() -> None:
    assert normalize_identifier("!!!", fallback="products") == "products"
    long = normalize_identifier("a" * 80, max_len=40)
    assert len(long) == 40
    assert normalize_recipe_name("My Reviews!") == "my_reviews"


def test_resolve_url_adds_scheme_and_rejects_other_schemes() -> None:
    assert resolve_url("example.com/list") == "https://example.com/list"
    assert resolve_url("  http://example.com  ") == "http://example.com"
    with pytest.raises(InvalidInputError):
        resolve_url("")
    with pytest.raises(InvalidInputError):
        resolve_url("ftp://example.com/file")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://books.toscrape.com/", "books_toscrape"),
        ("https://www.quotes.toscrape.com/page/2/", "quotes_toscrape"),
        ("http://127.0.0.1:8000/products.html", "products"),
        ("http://localhost:5000/", "scraped_data"),
        ("https://news.ycombinator.com/", "news_ycombinator"),
    ],
)
def test_default_table_name(url: str, expected: str) -> None:
    assert default_table_name(url) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://www.amazon.eg/-/en/ISTANBUL-MODEL-Hoodie/dp/B0GL8XT4M4/ref=sr_1_5?_encoding=UTF8&qid=1&sr=1-5",
            "https://www.amazon.eg/dp/B0GL8XT4M4",
        ),
        (
            "https://www.amazon.eg/gp/product/B0DHRZQC52?smid=A1&th=1",
            "https://www.amazon.eg/dp/B0DHRZQC52",
        ),
        (
            "https://example.com/items/42?utm_source=news&b=2&a=1#reviews",
            "https://example.com/items/42?a=1&b=2",
        ),
        ("https://example.com/page?ref=home&gclid=xyz", "https://example.com/page"),
        ("http://example.com:8080/a/ref=abc/b", "http://example.com:8080/a/b"),
        ("https://example.com/", "https://example.com/"),
        ("", ""),
    ],
)
def test_canonicalize_item_url(raw: str, expected: str) -> None:
    assert canonicalize_item_url(raw) == expected


def test_canonicalize_item_url_is_stable_for_amazon_variants() -> None:
    first = canonicalize_item_url("https://www.amazon.eg/-/en/Some-Slug/dp/B0GL8XT4M4/ref=sr_1_5?dib=abc&qid=1")
    second = canonicalize_item_url("https://www.amazon.eg/Other-Slug/dp/B0GL8XT4M4?th=1&psc=1")
    assert first == second == "https://www.amazon.eg/dp/B0GL8XT4M4"


def test_field_spec_rejects_bad_names_and_empty_selector() -> None:
    with pytest.raises(ValidationError):
        FieldSpec(name="_hidden", selector=".x")
    with pytest.raises(ValidationError):
        FieldSpec(name="bad name", selector=".x")
    with pytest.raises(ValidationError):
        FieldSpec(name="title", selector="   ")
    field = FieldSpec(name="Title", selector="  h3  ")
    assert field.name == "title"
    assert field.selector == "h3"


def _recipe(**overrides: object) -> Recipe:
    now = utc_now()
    base: dict[str, object] = {
        "name": "demo",
        "url": "https://example.com/",
        "item_selector": "article",
        "fields": [FieldSpec(name="title", selector="h2")],
        "table": "demo_table",
        "destination": Destination(type="sqlite", path="C:/tmp/demo.db"),
        "created_at": now,
        "updated_at": now,
    }
    base.update(overrides)
    return Recipe(**base)


def test_recipe_validation_rules() -> None:
    recipe = _recipe()
    assert recipe.version == 1
    assert recipe.mode == "upsert"
    assert recipe.max_pages == 1

    with pytest.raises(ValidationError):
        _recipe(name="Bad Name")
    with pytest.raises(ValidationError):
        _recipe(table="1table")
    with pytest.raises(ValidationError):
        _recipe(fields=[])
    with pytest.raises(ValidationError):
        _recipe(
            fields=[
                FieldSpec(name="title", selector="h2"),
                FieldSpec(name="title", selector="h3"),
            ]
        )
    with pytest.raises(ValidationError):
        Destination(type="sqlite")
    with pytest.raises(ValidationError):
        Destination(type="connection")


def test_run_stats_helpers() -> None:
    stats = RunStats(
        recipe="demo",
        job_id="abc",
        table="demo",
        destination_label="SQLite | demo.db",
        mode="upsert",
        inserted=3,
        updated=2,
        started_at=utc_now(),
    )
    assert stats.rows_written == 5
    assert stats.ok is True
    stats.errors.append("page 2 failed")
    assert stats.ok is False
