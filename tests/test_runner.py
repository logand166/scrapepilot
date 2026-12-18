"""End-to-end runner tests against the local fixture website (Edge/Chromium required)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text

import scrapepilot.runner as runner
from scrapepilot.config import utc_now
from scrapepilot.connections import ConnectionStore
from scrapepilot.engine.analyzer import analyze_url
from scrapepilot.errors import (
    ConnectionNotFoundError,
    InvalidInputError,
    RobotsDisallowedError,
    ScrapeError,
)
from scrapepilot.models import Destination, FieldSpec, PageAnalysis, Recipe, RunStats
from scrapepilot.runner import PageResult, run_recipe

PAGE_ONE_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>Broken pagination</title></head>
<body>
  <article class="item"><h3>Alpha</h3><a href="/p/alpha">details</a></article>
  <article class="item"><h3>Beta</h3><a href="/p/beta">details</a></article>
  <a rel="next" href="missing.html">Next</a>
</body></html>
"""


@pytest.fixture(scope="module")
def products_analysis(site_url_module: str) -> PageAnalysis:
    return analyze_url(f"{site_url_module}/products.html")


@pytest.fixture(scope="module")
def site_url_module() -> str:
    from conftest import FIXTURE_SITE, start_static_site

    server, base = start_static_site(FIXTURE_SITE)
    try:
        yield base
    finally:
        server.shutdown()
        server.server_close()


def recipe_from_analysis(
    analysis: PageAnalysis,
    db_path: Path,
    *,
    name: str = "products",
    table: str = "products",
    **overrides: Any,
) -> Recipe:
    now = utc_now()
    top = analysis.candidates[0]
    data: dict[str, Any] = {
        "name": name,
        "title": analysis.title,
        "url": analysis.url,
        "item_selector": top.item_selector,
        "fields": top.fields,
        "follow_pagination": True,
        "max_pages": 3,
        "table": table,
        "destination": Destination(type="sqlite", path=str(db_path)),
        "mode": "upsert",
        "created_at": now,
        "updated_at": now,
    }
    data.update(overrides)
    return Recipe(**data)


def db_rows(db_path: Path) -> list[tuple[str, str, str]]:
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            return [
                (row[0], row[1], row[2])
                for row in conn.execute(text("SELECT title, price, _item_url FROM products ORDER BY _item_url"))
            ]
    finally:
        engine.dispose()


def test_run_scrapes_pagination_and_reports_counts(products_analysis: PageAnalysis, tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    recipe = recipe_from_analysis(products_analysis, db_path)
    seen: list[PageResult] = []

    stats = run_recipe(recipe, rate_limit_seconds=0.0, on_page=seen.append)

    assert isinstance(stats, RunStats)
    assert stats.ok is True
    assert stats.errors == []
    assert stats.pages_attempted == 2
    assert stats.pages_succeeded == 2
    assert stats.rows_extracted == 11
    assert stats.inserted == 11
    assert stats.updated == 0
    assert stats.skipped_existing == 0
    assert stats.next_url is None
    assert stats.destination_label.startswith("SQLite | ")
    assert stats.duration_seconds >= 0
    assert stats.finished_at is not None
    assert [(page.page_number, page.rows_found, page.inserted) for page in seen] == [(1, 6, 6), (2, 5, 5)]

    rows = db_rows(db_path)
    assert len(rows) == 11
    titles = {title for title, _, _ in rows}
    assert "Wireless Noise-Cancelling Headphones" in titles
    assert "USB-C Docking Station" in titles


def test_second_run_updates_and_append_mode_skips(products_analysis: PageAnalysis, tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    recipe = recipe_from_analysis(products_analysis, db_path)

    first = run_recipe(recipe, rate_limit_seconds=0.0)
    assert first.inserted == 11

    second = run_recipe(recipe, rate_limit_seconds=0.0)
    assert (second.inserted, second.updated, second.skipped_existing) == (0, 11, 0)
    assert second.rows_extracted == 11

    appended = run_recipe(recipe, rate_limit_seconds=0.0, pages=1, mode="append")
    assert (appended.pages_succeeded, appended.inserted, appended.updated, appended.skipped_existing) == (1, 0, 0, 6)
    assert len(db_rows(db_path)) == 11


def test_pages_limit_reports_next_url_and_rate_limit_between_pages(
    products_analysis: PageAnalysis, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "shop.db", max_pages=5)
    sleeps: list[float] = []
    monkeypatch.setattr(runner.time, "sleep", lambda seconds: sleeps.append(seconds))

    stats = run_recipe(recipe, pages=1, rate_limit_seconds=1.0)
    assert stats.pages_succeeded == 1
    assert stats.inserted == 6
    assert stats.next_url == f"{products_analysis.url.rsplit('/', 1)[0]}/products-2.html"
    assert sleeps == []

    full = run_recipe(recipe, rate_limit_seconds=1.0)
    assert full.pages_succeeded == 2
    assert sleeps == [1.0]


def test_no_pagination_only_reads_one_page(
    products_analysis: PageAnalysis, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "shop.db", follow_pagination=False, max_pages=1)
    stats = run_recipe(recipe, rate_limit_seconds=0.0)
    assert stats.pages_succeeded == 1
    assert stats.rows_extracted == 6
    assert stats.inserted == 6
    assert stats.next_url is None

    # --pages 2 can still override a one-page recipe, because the Next link is detected on the fly.
    overridden = run_recipe(recipe, pages=2, rate_limit_seconds=0.0, mode="append")
    assert overridden.pages_succeeded == 2
    assert overridden.skipped_existing == 6
    assert overridden.inserted == 5


def test_invalid_mode_is_rejected(products_analysis: PageAnalysis, tmp_path: Path) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "shop.db", mode="append")
    with pytest.raises(InvalidInputError):
        run_recipe(recipe, mode="replace")


def test_robots_blocked_first_page_raises(products_analysis: PageAnalysis, site_url: str, tmp_path: Path) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "shop.db", url=f"{site_url}/private/list.html")
    with pytest.raises(RobotsDisallowedError):
        run_recipe(recipe, rate_limit_seconds=0.0)
    engine = create_engine(f"sqlite:///{(tmp_path / 'shop.db').as_posix()}")
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one() == 0
    finally:
        engine.dispose()


def test_first_page_with_no_matching_items_raises(products_analysis: PageAnalysis, tmp_path: Path) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "shop.db", item_selector="div.does-not-exist")
    with pytest.raises(ScrapeError, match="No items matched"):
        run_recipe(recipe, rate_limit_seconds=0.0)


def test_later_page_failure_keeps_first_page_rows(
    products_analysis: PageAnalysis, temp_site: tuple[Path, str], tmp_path: Path
) -> None:
    site_dir, base = temp_site
    (site_dir / "page1.html").write_text(PAGE_ONE_HTML, encoding="utf-8")
    db_path = tmp_path / "broken.db"
    recipe = recipe_from_analysis(
        products_analysis,
        db_path,
        name="broken",
        table="products",
        url=f"{base}/page1.html",
        item_selector="article.item",
        fields=[FieldSpec(name="title", selector="h3")],
        max_pages=3,
    )
    stats = run_recipe(recipe, rate_limit_seconds=0.0)
    assert stats.pages_attempted == 2
    assert stats.pages_succeeded == 1
    assert stats.inserted == 2
    assert stats.ok is False
    assert len(stats.errors) == 1
    assert "page 2" in stats.errors[0]
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            titles = [row[0] for row in conn.execute(text("SELECT title FROM products ORDER BY title"))]
    finally:
        engine.dispose()
    assert titles == ["Alpha", "Beta"]


def test_saved_recipe_keeps_working_when_an_incidental_card_class_disappears(
    temp_site: tuple[Path, str], tmp_path: Path
) -> None:
    from test_analyzer import _variant_shop_html

    site_dir, base = temp_site
    page = site_dir / "shop.html"
    page.write_text(_variant_shop_html("gsx-ies-anchor"), encoding="utf-8")
    analysis = analyze_url(f"{base}/shop.html")
    top = analysis.candidates[0]
    assert top.count == 4
    assert top.item_selector == '[data-component-type="s-search-result"]:not(.AdHolder)'

    db_path = tmp_path / "variant.db"
    recipe = recipe_from_analysis(analysis, db_path, name="variant", table="products")

    # A later visit serves the same page without the "gsx-ies-anchor" class on the cards.
    page.write_text(_variant_shop_html(""), encoding="utf-8")
    stats = run_recipe(recipe, rate_limit_seconds=0.0)
    assert stats.ok is True
    assert stats.pages_succeeded == 1
    assert stats.rows_extracted == 4
    assert stats.inserted == 4
    assert stats.duplicates_in_run == 0

    rows = db_rows(db_path)
    assert [title for title, _, _ in rows] == [
        "Hoodie Number 1",
        "Hoodie Number 2",
        "Hoodie Number 3",
        "Hoodie Number 4",
    ]
    assert [price for _, price, _ in rows] == ["EGP 100.00", "EGP 200.00", "EGP 300.00", "EGP 400.00"]
    assert [url.rsplit("/", 1)[-1] for _, _, url in rows] == [
        "B000000001",
        "B000000002",
        "B000000003",
        "B000000004",
    ]

    # The same product linked again with a different slug/tracking query is not duplicated.
    page.write_text(
        _variant_shop_html("").replace(
            "/en/Hoodie-2/dp/B000000002/ref=sr_1_2?qid=123&amp;sr=1-2",
            "/en/Other-Slug/dp/B000000002/ref=sr_1_9?qid=999&amp;sr=1-9",
        ),
        encoding="utf-8",
    )
    again = run_recipe(recipe, rate_limit_seconds=0.0)
    assert (again.inserted, again.updated, again.duplicates_in_run) == (0, 4, 0)
    assert len(db_rows(db_path)) == 4


def test_missing_connection_is_reported(products_analysis: PageAnalysis, tmp_path: Path) -> None:
    recipe = recipe_from_analysis(products_analysis, tmp_path / "unused.db")
    recipe = recipe.model_copy(update={"destination": Destination(type="connection", name="ghost")})
    with pytest.raises(ConnectionNotFoundError):
        run_recipe(recipe, connection_store=ConnectionStore(tmp_path / "connections.json"))
