"""Playwright wrapper: launches Edge (preferred) or bundled Chromium and runs DOM scripts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from .. import __version__
from ..config import PAGE_TIMEOUT_MS, logger
from ..errors import BrowserUnavailableError, PageLoadError

_ANALYZER_JS = (Path(__file__).with_name("dom_analyzer.js")).read_text(encoding="utf-8")

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
    f"ScrapePilot/{__version__}"
)


def _abort_heavy_resources(route: Any) -> None:
    # Images stay enabled so layout-dependent detectors and lazy image attributes behave normally.
    if route.request.resource_type in {"font", "media"}:
        route.abort()
    else:
        route.continue_()


class BrowserSession:
    """One browser window/page used for sequential page visits."""

    def __init__(self, headed: bool = False, timeout_ms: int = PAGE_TIMEOUT_MS) -> None:
        self.headed = headed
        self.timeout_ms = timeout_ms
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None
        self.browser_name = ""

    def __enter__(self) -> BrowserSession:
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._launch_browser(self._playwright)
        except Exception as exc:
            self._playwright.stop()
            self._playwright = None
            logger.exception("Could not launch a browser")
            raise BrowserUnavailableError(
                "Could not start Microsoft Edge or Chromium. Install the bundled browser with:\n"
                "  python -m playwright install chromium\n"
                f"Details: {exc}"
            ) from exc

        self._context = self._browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent=_BROWSER_UA,
            locale="en-US",
        )
        self._context.route("**/*", _abort_heavy_resources)
        self.page = self._context.new_page()
        self.page.set_default_timeout(self.timeout_ms)
        return self

    def _launch_browser(self, playwright: Playwright) -> Browser:
        attempts: list[tuple[str, dict[str, Any]]] = [("Microsoft Edge", {"channel": "msedge"})]
        attempts.append(("Chromium", {}))
        errors: list[str] = []
        for name, kwargs in attempts:
            try:
                browser = playwright.chromium.launch(headless=not self.headed, **kwargs)
                self.browser_name = name
                logger.info("Launched %s (headed=%s)", name, self.headed)
                return browser
            except PlaywrightError as exc:
                errors.append(f"{name}: {str(exc).splitlines()[0]}")
        raise BrowserUnavailableError("; ".join(errors))

    def goto(self, url: str) -> None:
        page = self._require_page()
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                last_error = None
                break
            except PlaywrightError as exc:
                last_error = exc
                if attempt == 0:
                    page.wait_for_timeout(700)
        if last_error is not None:
            logger.warning("Failed to load %s: %s", url, last_error)
            raise PageLoadError(f"Could not load {url}: {str(last_error).splitlines()[0]}")
        # Give JavaScript-rendered pages a brief chance to finish. Some pages never go idle,
        # so a timeout here is normal and is ignored.
        try:
            page.wait_for_load_state("networkidle", timeout=4_000)
        except PlaywrightError:
            pass
        page.wait_for_timeout(500)

    def _require_page(self) -> Page:
        if self.page is None:
            raise BrowserUnavailableError("Browser page is not open.")
        return self.page

    def _ensure_analyzer(self) -> None:
        page = self._require_page()
        page.evaluate(_ANALYZER_JS)

    def analyze(self) -> dict[str, Any]:
        self._ensure_analyzer()
        page = self._require_page()
        result = page.evaluate("() => window.__scrapepilot.analyze()")
        return dict(result or {})

    def extract(self, item_selector: str, fields: list[dict[str, str]]) -> list[dict[str, str]]:
        self._ensure_analyzer()
        page = self._require_page()
        result = page.evaluate(
            "({ itemSelector, fields }) => window.__scrapepilot.extract(itemSelector, fields)",
            {"itemSelector": item_selector, "fields": fields},
        )
        return list(result or [])

    def detect_next(self) -> dict[str, Any] | None:
        self._ensure_analyzer()
        page = self._require_page()
        result = page.evaluate("() => window.__scrapepilot.detectNext()")
        return dict(result) if result else None

    def close(self) -> None:
        for obj in (self._context, self._browser):
            if obj is not None:
                try:
                    obj.close()
                except PlaywrightError:
                    pass
        self._context = None
        self._browser = None
        self.page = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
