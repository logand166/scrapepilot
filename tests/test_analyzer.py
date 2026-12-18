"""Browser-backed tests for page analysis (local fixture website, no internet needed)."""

from __future__ import annotations

import pytest

from scrapepilot.engine.analyzer import analyze_url, fields_payload
from scrapepilot.engine.robots import RobotsChecker
from scrapepilot.errors import RobotsDisallowedError


def test_products_page_is_detected_with_fields_and_pagination(site_url: str) -> None:
    analysis = analyze_url(f"{site_url}/products.html")
    assert analysis.title == "Demo Shop - Products"
    assert analysis.candidates, "expected at least one repeated item group"
    top = analysis.candidates[0]
    assert top.count == 6
    field_names = [field.name for field in top.fields]
    for expected in ("link", "image_url", "title", "price", "description", "rating", "date"):
        assert expected in field_names
    first = {row["title"]: row for row in top.sample_rows}.get("Wireless Noise-Cancelling Headphones")
    assert first is not None, f"rows: {top.sample_rows[:2]}"
    assert first["price"] == "$199.99"
    assert first["link"].endswith("/product/1")
    assert first["image_url"] == "https://example.com/images/headphones.jpg"
    assert first["rating"] == "4.7"
    assert first["date"] == "2026-01-12"
    # The script builds cards after a timeout, so detection proves JS-rendered content is awaited.
    assert analysis.next_page is not None
    assert analysis.next_page.href == f"{site_url}/products-2.html"


def test_quotes_page_is_detected_without_pagination_on_last_page(site_url: str) -> None:
    analysis = analyze_url(f"{site_url}/quotes.html")
    top = analysis.candidates[0]
    assert top.count == 4
    field_names = [field.name for field in top.fields]
    assert "title" in field_names and "author" in field_names
    first = top.sample_rows[0]
    assert "great work" in first["title"]
    assert first["author"] == "Steve Jobs"
    assert analysis.next_page is not None
    assert analysis.next_page.href == f"{site_url}/quotes-2.html"

    last = analyze_url(f"{site_url}/quotes-2.html")
    assert last.candidates[0].count == 4
    assert last.next_page is None


def test_robots_disallowed_page_is_not_opened(site_url: str) -> None:
    with pytest.raises(RobotsDisallowedError):
        analyze_url(f"{site_url}/private/secret.html", robots=RobotsChecker())


def _variant_shop_html(transient_class: str = "gsx-ies-anchor") -> str:
    """Amazon-like search results: organic cards, an extra class that comes and goes, ads, old prices."""
    cards: list[str] = []
    for index in range(1, 5):
        extra = f" {transient_class}" if transient_class else ""
        cards.append(
            f"""
  <div class="s-result-item s-asin{extra}" data-component-type="s-search-result">
    <a class="a-link-normal s-no-outline" href="/dp/B00000000{index}/ref=img">
      <img class="s-image" src="https://img.test/{index}.jpg" alt="Hoodie {index}">
    </a>
    <h2 class="a-size-mini s-line-clamp-1">BrandX {index}</h2>
    <a class="a-link-normal s-line-clamp-3 s-link-style a-text-normal"
       href="/en/Hoodie-{index}/dp/B00000000{index}/ref=sr_1_{index}?qid=123&amp;sr=1-{index}">
      <h2 class="a-size-base-plus a-spacing-none a-color-base a-text-normal">Hoodie Number {index}</h2>
    </a>
    <span class="a-price" data-a-size="xl">
      <span class="a-offscreen">EGP {index}00.00</span><span aria-hidden="true">EGP{index}00.00</span>
    </span>
    <span class="a-price a-text-price" data-a-strike="true">
      <span class="a-offscreen">EGP {index}50.00</span><span aria-hidden="true">EGP{index}50.00</span>
    </span>
  </div>"""
        )
    for index in range(1, 3):
        extra = f" {transient_class}" if transient_class else ""
        cards.append(
            f"""
  <div class="s-result-item s-asin{extra} AdHolder" data-component-type="s-search-result">
    <a class="a-link-normal s-line-clamp-3 s-link-style a-text-normal"
       href="/sspa/click?ie=UTF8&amp;spc=ad{index}">
      <h2 class="a-size-base-plus a-spacing-none a-color-base a-text-normal">Sponsored Hoodie {index}</h2>
    </a>
    <span class="a-price">
      <span class="a-offscreen">EGP 999.00</span><span aria-hidden="true">EGP999.00</span>
    </span>
  </div>"""
        )
    return (
        '<!doctype html><html><head><meta charset="utf-8"><title>Variant shop</title></head><body>'
        '<div class="s-main-slot">' + "".join(cards) + "</div></body></html>"
    )


def test_organic_cards_ads_and_struck_prices_are_told_apart(tmp_path) -> None:
    from conftest import start_static_site

    site = tmp_path / "variant-site"
    site.mkdir()
    (site / "shop.html").write_text(_variant_shop_html(), encoding="utf-8")
    server, base = start_static_site(site)
    try:
        analysis = analyze_url(f"{base}/shop.html")
    finally:
        server.shutdown()
        server.server_close()

    top = analysis.candidates[0]
    assert top.count == 4
    # The explicit attribute plus the exclusion marker is far more stable than a long class chain.
    assert top.item_selector == '[data-component-type="s-search-result"]:not(.AdHolder)'
    assert [field.name for field in top.fields] == ["link", "image_url", "title", "price"]
    titles = [row["title"] for row in top.sample_rows]
    assert titles == ["Hoodie Number 1", "Hoodie Number 2", "Hoodie Number 3"]
    assert [row["price"] for row in top.sample_rows] == ["EGP 100.00", "EGP 200.00", "EGP 300.00"]
    assert "Sponsored" not in " ".join(titles)


def test_fields_payload_shape() -> None:
    from scrapepilot.models import FieldSpec

    payload = fields_payload(
        [FieldSpec(name="link", selector="a", attr="href", type="url"), FieldSpec(name="title", selector="h3")]
    )
    assert payload == [
        {"name": "link", "selector": "a", "attr": "href", "type": "url"},
        {"name": "title", "selector": "h3", "attr": "text", "type": "text"},
    ]
