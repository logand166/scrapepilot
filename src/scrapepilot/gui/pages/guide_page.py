"""Help page: how ScrapePilot works, what it can and cannot do, storage locations, and tips."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import __version__
from .. import services
from ..icons import render_icon_pixmap
from ..widgets import (
    Card,
    button,
    divider,
    icon_tile,
    label,
    page_header,
    wrap_in_scroll,
)


def _icon_label(icon_name: str, color: str, size: int = 18) -> QLabel:
    holder = QLabel()
    holder.setFixedSize(size, size)
    holder.setPixmap(render_icon_pixmap(icon_name, color, size - 2))
    holder.setStyleSheet("background: transparent;")
    return holder


def _point(icon_name: str, color: str, title: str, text: str, *, wrap: bool = True) -> QWidget:
    row = QWidget()
    row.setObjectName("Transparent")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    layout.addWidget(_icon_label(icon_name, color, 18), 0, Qt.AlignmentFlag.AlignTop)
    col = QVBoxLayout()
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(1)
    col.addWidget(label(title, "field", wrap=True))
    col.addWidget(label(text, "muted", wrap=wrap))
    layout.addLayout(col, 1)
    return row


def _step(number: str, title: str, text: str) -> QWidget:
    row = QWidget()
    row.setObjectName("Transparent")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    badge = QLabel(number)
    badge.setProperty("role", "stepnum")
    badge.setFixedSize(24, 24)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
    col = QVBoxLayout()
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(1)
    col.addWidget(label(title, "field", wrap=True))
    col.addWidget(label(text, "muted", wrap=True))
    layout.addLayout(col, 1)
    return row


class GuidePage(QWidget):
    """Static documentation page rendered with native widgets."""

    status_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 0)
        outer.setSpacing(14)
        outer.addWidget(
            page_header(
                "Help & responsible use",
                "A quick tour of how ScrapePilot works, what it is built for, and where your data lives.",
            )
        )

        inner = QWidget()
        content = QVBoxLayout(inner)
        content.setContentsMargins(0, 2, 0, 24)
        content.setSpacing(16)

        content.addWidget(self._build_how_card())

        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addWidget(self._build_good_fit_card(), 1)
        columns.addWidget(self._build_out_of_scope_card(), 1)
        content.addLayout(columns)

        columns2 = QHBoxLayout()
        columns2.setSpacing(16)
        columns2.addWidget(self._build_tips_card(), 1)
        columns2.addWidget(self._build_storage_card(), 1)
        content.addLayout(columns2)

        content.addWidget(self._build_about_card())
        content.addStretch(1)
        outer.addWidget(wrap_in_scroll(inner), 1)

    def _build_how_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("How it works", "section"))
        card.body.addWidget(
            label(
                "ScrapePilot keeps the same engine as the command-line tool, with a visual workflow on top.",
                "muted",
                wrap=True,
            )
        )
        card.body.addSpacing(2)
        steps = [
            (
                "1",
                "Analyze the page",
                "Paste a public listing URL. A real Chromium-based browser opens it, waits for the content to render, "
                "and looks for elements that repeat in a pattern.",
            ),
            (
                "2",
                "Review what was detected",
                "Pick the repeated item group that matches the list you want, uncheck columns you do not need, and "
                "check the live preview before scraping.",
            ),
            (
                "3",
                "Choose where rows go",
                "SQLite is the default and needs no setup. PostgreSQL and MySQL servers can be added on the "
                "Connections page; passwords stay in Windows Credential Manager.",
            ),
            (
                "4",
                "Run, rerun, and export",
                "Saving creates a recipe file with the page URL, item selector, column selectors, pagination, and "
                "destination. Run it again whenever the page changes; export its table to CSV or JSON.",
            ),
        ]
        for number, title, text in steps:
            card.body.addWidget(_step(number, title, text))
        return card

    def _build_good_fit_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("A good fit", "section"))
        card.body.addSpacing(2)
        good = [
            ("Product listings", "Category pages, search results, and catalogues with repeated product cards."),
            ("Articles & posts", "Blog indexes, news lists, and announcement pages with titles, dates, and links."),
            ("Quotes, jobs, events", "Any public page with a structured, repeating list of entries."),
            ("Pagination", "Pages with a visible Next, Older, or numbered link to the following results page."),
        ]
        for title, text in good:
            card.body.addWidget(_point("check-circle", "#059669", title, text))
        return card

    def _build_out_of_scope_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("Not supported by design", "section"))
        card.body.addSpacing(2)
        out = [
            ("Login-protected pages", "Private dashboards, accounts, or anything behind a sign-in wall."),
            ("CAPTCHAs and anti-bot checks", "ScrapePilot does not bypass protections or disguise traffic."),
            (
                "Infinite scroll & detail pages",
                "Load-more-only pages and following links into each item are out of scope.",
            ),
            ("Scheduling & AI extraction", "Runs are started by you; selectors come from deterministic page analysis."),
        ]
        for title, text in out:
            card.body.addWidget(_point("alert", "#B45309", title, text))
        note = QFrame()
        note.setProperty("softbox", "true")
        note_layout = QHBoxLayout(note)
        note_layout.setContentsMargins(12, 10, 12, 10)
        note_layout.setSpacing(10)
        note_layout.addWidget(icon_tile("shield", color="#4338CA", size=32), 0, Qt.AlignmentFlag.AlignTop)
        note_layout.addWidget(
            label(
                "Before scraping a site, check its robots.txt and terms. Prefer pages that do not require a login, "
                "keep runs modest, and use the data responsibly.",
                "muted",
                wrap=True,
            ),
            1,
        )
        card.body.addSpacing(4)
        card.body.addWidget(note)
        return card

    def _build_tips_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("Tips for reliable recipes", "section"))
        card.body.addSpacing(2)
        tips = [
            (
                "Start from the first results page",
                "Open the unfiltered listing page so pagination and items are detected cleanly.",
            ),
            (
                "Prefer item URLs when available",
                "Rows are matched across reruns by their item URL, so canonical product or post URLs "
                "keep upserts accurate.",
            ),
            (
                "Keep the browser window optional",
                "Turn on 'Show the browser window' when a page loads slowly or you want to watch the analysis.",
            ),
            (
                "Pages load one per second",
                "That pause is intentional: it is gentle on the site and is always applied between pages.",
            ),
        ]
        for title, text in tips:
            card.body.addWidget(_point("info", "#4F46E5", title, text))
        return card

    def _build_storage_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("Where your data lives", "section"))
        card.body.addSpacing(2)
        app_dir = services.app_data_folder()
        sqlite_path = services.sqlite_default_path()
        rows = [
            ("App data folder", str(app_dir)),
            ("Recipes", str(app_dir / "recipes")),
            ("Default SQLite database", sqlite_path),
            ("Connections (no passwords)", str(app_dir / "connections.json")),
            ("Activity log", str(app_dir / "logs" / "scrapepilot.log")),
        ]
        for caption, value in rows:
            card.body.addWidget(label(caption, "field"))
            value_label = label(value, "mono", wrap=True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card.body.addWidget(value_label)
        card.body.addSpacing(2)
        open_button = button("Open data folder", icon_name="folder")
        open_button.clicked.connect(self._open_data_folder)
        card.body.addWidget(open_button, 0, Qt.AlignmentFlag.AlignLeft)
        card.body.addWidget(
            label(
                "Passwords for PostgreSQL/MySQL connections are never written to these files; they live in "
                "Windows Credential Manager under the 'scrapepilot' service.",
                "hint",
                wrap=True,
            )
        )
        return card

    def _build_about_card(self) -> Card:
        card = Card(margins=(20, 16, 20, 16), spacing=10)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(icon_tile("sparkles", size=38))
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(f"ScrapePilot {__version__}", "field"))
        col.addWidget(
            label(
                "Desktop preview built on the ScrapePilot scraping engine. "
                "MIT licensed, made for Windows with Python 3.12.",
                "muted",
                wrap=True,
            )
        )
        row.addLayout(col, 1)
        self.github_button = button("Open on GitHub", icon_name="external")
        self.github_button.clicked.connect(self._open_github)
        row.addWidget(self.github_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(row)
        card.body.addWidget(divider())
        card.body.addWidget(
            label(
                "The command line is still available: scrapepilot --help in a terminal. Recipes created in either "
                "place work in both.",
                "hint",
                wrap=True,
            )
        )
        return card

    # -------------------------------------------------------------- actions
    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(services.app_data_folder())))
        self.status_changed.emit("Opened the ScrapePilot data folder")

    def _open_github(self) -> None:
        QDesktopServices.openUrl(QUrl("https://github.com/logand166/scrapepilot"))
        self.status_changed.emit("Opened the GitHub repository")

    def is_busy(self) -> bool:
        return False
