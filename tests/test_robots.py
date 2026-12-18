"""Tests for the robots.txt checker."""

from __future__ import annotations

from pathlib import Path
from urllib.robotparser import RobotFileParser

from conftest import start_static_site

from scrapepilot.engine.robots import RobotsChecker, RobotsRules


def test_allows_normal_pages_and_blocks_disallowed_paths(site_url: str) -> None:
    checker = RobotsChecker()
    allowed, reason = checker.check(f"{site_url}/products.html")
    assert allowed is True
    assert reason is None

    allowed, reason = checker.check(f"{site_url}/private/page.html")
    assert allowed is False
    assert reason is not None
    assert "robots.txt" in reason


def test_robots_is_cached_per_origin(site_url: str) -> None:
    checker = RobotsChecker()
    checker.check(f"{site_url}/products.html")
    assert list(checker._cache) == [site_url]
    checker.check(f"{site_url}/quotes.html")
    assert list(checker._cache) == [site_url]


def test_missing_robots_txt_means_allowed(temp_site: tuple[Path, str]) -> None:
    _, base = temp_site
    allowed, reason = RobotsChecker().check(f"{base}/anything.html")
    assert allowed is True
    assert reason is None


def test_robots_rules_are_parsed_with_user_agent_groups(tmp_path: Path) -> None:
    site = tmp_path / "robots-site"
    site.mkdir()
    (site / "robots.txt").write_text(
        "User-agent: *\nDisallow: /secret/\n\nUser-agent: ScrapePilot\nDisallow: /blocked/\n",
        encoding="utf-8",
    )
    server, base = start_static_site(site)
    try:
        checker = RobotsChecker()
        # A group for our own user agent takes precedence over the wildcard group.
        assert checker.check(f"{base}/blocked/x")[0] is False
        assert checker.check(f"{base}/public/x")[0] is True
    finally:
        server.shutdown()
        server.server_close()

    # Without a ScrapePilot-specific group, the wildcard rules apply.
    (site / "robots.txt").write_text("User-agent: *\nDisallow: /secret/\n", encoding="utf-8")
    server, base = start_static_site(site)
    try:
        checker = RobotsChecker()
        assert checker.check(f"{base}/secret/x")[0] is False
        assert checker.check(f"{base}/public/x")[0] is True
    finally:
        server.shutdown()
        server.server_close()


def test_unsupported_scheme_is_rejected() -> None:
    allowed, reason = RobotsChecker().check("ftp://example.com/file")
    assert allowed is False
    assert reason is not None


def test_parser_defaults_allow_unmentioned_paths() -> None:
    parser = RobotFileParser()
    parser.parse(["User-agent: *", "Disallow: /private/"])
    assert parser.can_fetch("ScrapePilot", "http://example.com/public") is True
    assert parser.can_fetch("ScrapePilot", "http://example.com/private/x") is False


def test_longest_match_wins_and_allow_overrides_a_broader_disallow() -> None:
    # Amazon.eg publishes exactly this pattern: "Disallow: /-/" followed by "Allow: /-/en/".
    rules = RobotsRules(
        "\n".join(
            [
                "User-agent: *",
                "Disallow: /-/",
                "Allow: /-/en/",
                "Disallow: /private/",
                "Allow: /private/public.html",
            ]
        )
    )
    assert rules.allowed("ScrapePilot", "https://www.amazon.eg/-/en/s?k=hoodies&page=2") is True
    assert rules.allowed("ScrapePilot", "https://www.amazon.eg/-/de/s?k=hoodies") is False
    assert rules.allowed("ScrapePilot", "https://www.amazon.eg/private/page.html") is False
    assert rules.allowed("ScrapePilot", "https://www.amazon.eg/private/public.html") is True
    assert rules.allowed("ScrapePilot", "https://www.amazon.eg/products") is True


def test_robots_wildcards_end_anchor_and_tie_break() -> None:
    rules = RobotsRules(
        "\n".join(
            [
                "User-agent: *",
                "Disallow: /*.pdf$",
                "Disallow: /search*q=",
                "Allow: /search?q=docs",
                "Disallow: /same",
                "Allow: /same",
                "Disallow:",
            ]
        )
    )
    assert rules.allowed("ScrapePilot", "https://example.com/files/report.pdf") is False
    assert rules.allowed("ScrapePilot", "https://example.com/files/report.pdf?download=1") is True
    assert rules.allowed("ScrapePilot", "https://example.com/search?q=shoes") is False
    assert rules.allowed("ScrapePilot", "https://example.com/search?q=docs") is True
    # Same length: the Allow rule wins.
    assert rules.allowed("ScrapePilot", "https://example.com/same") is True


def test_specific_user_agent_group_replaces_wildcard_group() -> None:
    rules = RobotsRules(
        "\n".join(
            [
                "User-agent: *",
                "Disallow: /",
                "",
                "User-agent: ScrapePilot",
                "User-agent: OtherBot",
                "Disallow: /private/",
                "",
                "User-agent: AnotherBot",
                "Disallow: /",
            ]
        )
    )
    assert rules.allowed("ScrapePilot", "https://example.com/products") is True
    assert rules.allowed("ScrapePilot", "https://example.com/private/x") is False
    assert rules.allowed("DifferentBot", "https://example.com/products") is False
