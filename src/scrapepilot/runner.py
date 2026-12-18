"""Run a saved recipe end to end: browser -> extract -> normalize -> database."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urldefrag

from playwright.sync_api import Error as PlaywrightError

from .config import MAX_PAGES_LIMIT, RATE_LIMIT_SECONDS, utc_now
from .connections import ConnectionStore, resolve_destination
from .engine.analyzer import fields_payload
from .engine.browser import BrowserSession
from .engine.robots import RobotsChecker
from .errors import InvalidInputError, PageLoadError, RobotsDisallowedError, ScrapeError
from .models import Recipe, RunStats
from .storage import build_records, ensure_table, write_records

logger = logging.getLogger("scrapepilot")


@dataclass(frozen=True)
class PageResult:
    page_number: int
    url: str
    rows_found: int
    inserted: int
    updated: int
    skipped_existing: int
    duplicates_in_run: int


PageCallback = Callable[[PageResult], None]


def run_recipe(
    recipe: Recipe,
    *,
    connection_store: ConnectionStore | None = None,
    pages: int | None = None,
    mode: str | None = None,
    headed: bool = False,
    rate_limit_seconds: float = RATE_LIMIT_SECONDS,
    on_page: PageCallback | None = None,
    robots: RobotsChecker | None = None,
) -> RunStats:
    """Execute a recipe and return a summary. Raises ScrapePilotError for fatal problems.

    Pages after the first that fail (network error, robots block, or zero extracted rows)
    are recorded in stats.errors; data already saved on earlier pages is kept.
    """
    run_mode = (mode or recipe.mode).lower()
    if run_mode not in {"upsert", "append"}:
        raise InvalidInputError("Mode must be 'upsert' or 'append'.")

    if pages is None:
        max_pages = recipe.max_pages if recipe.follow_pagination else 1
        follow = recipe.follow_pagination
        if not follow:
            max_pages = 1
    else:
        max_pages = max(1, min(int(pages), MAX_PAGES_LIMIT))
        follow = recipe.follow_pagination or max_pages > 1

    store = connection_store or ConnectionStore()
    checker = robots or RobotsChecker()
    job_id = uuid.uuid4().hex
    started_at = utc_now()
    start_clock = time.perf_counter()
    stats = RunStats(
        recipe=recipe.name,
        job_id=job_id,
        table=recipe.table,
        destination_label="",
        mode=run_mode,
        started_at=started_at,
    )
    destination = resolve_destination(recipe.destination, store)
    stats.destination_label = destination.label
    engine = destination.engine

    try:
        table = ensure_table(engine, recipe.table, recipe.fields)
        payload = fields_payload(recipe.fields)
        visited: set[str] = set()
        url = recipe.url
        page_number = 0

        with BrowserSession(headed=headed) as browser:
            while page_number < max_pages:
                current = urldefrag(url)[0]
                if current in visited:
                    break
                visited.add(current)
                page_number += 1
                stats.pages_attempted += 1

                if page_number > 1 and rate_limit_seconds > 0:
                    time.sleep(rate_limit_seconds)

                allowed, reason = checker.check(url)
                if not allowed:
                    if page_number == 1:
                        raise RobotsDisallowedError(reason or f"robots.txt does not allow fetching {url}")
                    stats.errors.append(f"Stopped before page {page_number}: {reason}")
                    break

                try:
                    browser.goto(url)
                    raw_rows: list[dict[str, Any]] = browser.extract(recipe.item_selector, payload)
                    # Always look for "Next" when pagination is enabled, even on the last allowed page,
                    # so the summary can tell the user that more pages are available.
                    next_info = browser.detect_next() if follow else None
                except (PageLoadError, PlaywrightError) as exc:
                    message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
                    if page_number == 1:
                        raise ScrapeError(f"Could not load or extract page 1 ({url}): {message}") from exc
                    stats.errors.append(f"Stopped at page {page_number} ({url}): {message}")
                    break

                if not raw_rows:
                    message = (
                        f"No items matched the saved selectors on page {page_number} ({url}). "
                        "The site layout may have changed; create a fresh recipe with 'scrapepilot new <url>'."
                    )
                    if page_number == 1:
                        raise ScrapeError(message)
                    stats.errors.append(message)
                    break

                stats.pages_succeeded += 1
                stats.rows_extracted += len(raw_rows)
                records, duplicates = build_records(
                    raw_rows,
                    recipe.fields,
                    page_url=url,
                    job_id=job_id,
                    scraped_at=utc_now(),
                )
                counts = write_records(engine, table, records, run_mode)
                stats.duplicates_in_run += duplicates
                stats.inserted += counts["inserted"]
                stats.updated += counts["updated"]
                stats.skipped_existing += counts["skipped_existing"]

                if on_page is not None:
                    on_page(
                        PageResult(
                            page_number=page_number,
                            url=url,
                            rows_found=len(raw_rows),
                            inserted=counts["inserted"],
                            updated=counts["updated"],
                            skipped_existing=counts["skipped_existing"],
                            duplicates_in_run=duplicates,
                        )
                    )

                next_url: str | None = None
                if follow and next_info and next_info.get("href"):
                    next_candidate = urldefrag(str(next_info["href"]))[0]
                    if next_candidate not in visited and next_candidate != current:
                        next_url = next_candidate

                if next_url is None:
                    stats.next_url = None
                    break
                if page_number >= max_pages:
                    stats.next_url = next_url
                    break
                url = next_url
    finally:
        engine.dispose()
        stats.finished_at = utc_now()
        stats.duration_seconds = round(time.perf_counter() - start_clock, 2)

    return stats
