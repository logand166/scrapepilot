"""High-level page analysis used by the interactive wizard."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from ..errors import RobotsDisallowedError, ScrapeError
from ..models import CandidateGroup, NextPage, PageAnalysis, normalize_identifier
from .browser import BrowserSession
from .robots import RobotsChecker

logger = logging.getLogger("scrapepilot")


def _clean_groups(raw_groups: list[dict]) -> list[CandidateGroup]:
    groups: list[CandidateGroup] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_groups):
        try:
            group = CandidateGroup.model_validate(raw)
        except ValidationError as exc:
            logger.info("Skipping invalid candidate group %s: %s", index, exc)
            continue
        if group.item_selector in seen:
            continue
        seen.add(group.item_selector)
        group.rank = len(groups) + 1
        groups.append(group)
    return groups


def analyze_url(url: str, *, headed: bool = False, robots: RobotsChecker | None = None) -> PageAnalysis:
    """Open a public page, find repeated item groups, and detect pagination."""
    checker = robots or RobotsChecker()
    allowed, reason = checker.check(url)
    if not allowed:
        raise RobotsDisallowedError(reason or f"robots.txt does not allow fetching {url}")

    with BrowserSession(headed=headed) as browser:
        browser.goto(url)
        raw = browser.analyze()
        next_raw = browser.detect_next()

    candidates = _clean_groups(list(raw.get("groups") or []))
    next_page = NextPage.model_validate(next_raw) if next_raw else None
    analysis = PageAnalysis(
        url=url,
        final_url=str(raw.get("url") or url),
        title=str(raw.get("title") or ""),
        candidates=candidates,
        next_page=next_page,
    )
    if not analysis.candidates:
        raise ScrapeError(
            "No repeated item groups were found on this page.\n"
            "Try a public listing page (products, articles, search results, galleries). "
            "Pages that need clicks, logins, or are blocked by the site's anti-bot protection "
            "are not supported in this demo."
        )
    return analysis


def fields_payload(fields: list) -> list[dict[str, str]]:
    """Convert FieldSpec objects (or dicts) into the plain payload the JS extractor expects."""
    payload: list[dict[str, str]] = []
    for field in fields:
        data = field.model_dump() if hasattr(field, "model_dump") else dict(field)
        payload.append(
            {
                "name": normalize_identifier(str(data["name"]), fallback="field", max_len=40),
                "selector": str(data["selector"]),
                "attr": str(data.get("attr") or "text"),
                "type": str(data.get("type") or "text"),
            }
        )
    return payload
