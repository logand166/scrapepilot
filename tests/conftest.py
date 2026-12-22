"""Shared pytest fixtures: a local fixture website and an isolated app-data folder."""

from __future__ import annotations

import functools
import os
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

# Qt tests run headless unless the caller explicitly chooses a platform.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FIXTURE_SITE = Path(__file__).parent / "fixtures" / "site"


class QuietHandler(SimpleHTTPRequestHandler):
    """Static file handler that does not spam the test output with request logs."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def start_static_site(directory: Path) -> tuple[ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="session")
def site_url() -> Iterator[str]:
    server, base = start_static_site(FIXTURE_SITE)
    try:
        yield base
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def temp_site(tmp_path: Path) -> Iterator[tuple[Path, str]]:
    """A throwaway static website rooted at ``tmp_path / 'site'``."""
    directory = tmp_path / "site"
    directory.mkdir()
    server, base = start_static_site(directory)
    try:
        yield directory, base
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every test away from the user's real ScrapePilot app-data folder."""
    home = tmp_path / "app-home"
    home.mkdir()
    monkeypatch.setenv("SCRAPEPILOT_HOME", str(home))
    return home
