"""Home page: hero, quick counts, recent recipes, and a short quick-start guide."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ...errors import ScrapePilotError
from ...models import Recipe
from .. import services
from ..icons import icon
from ..widgets import (
    Card,
    StatCard,
    button,
    clear_layout,
    divider,
    icon_tile,
    label,
    page_header,
    wrap_in_scroll,
)


def _elide(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def _step_row(number: str, title: str, text: str) -> QWidget:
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
    title_label = label(title, "field")
    body_label = label(text, "muted", wrap=True)
    col.addWidget(title_label)
    col.addWidget(body_label)
    layout.addLayout(col, 1)
    return row


class DashboardPage(QWidget):
    """Landing page with a friendly overview and shortcuts into the main workflows."""

    new_scrape_requested = Signal()
    open_recipes_requested = Signal()
    open_connections_requested = Signal()
    open_recipe_requested = Signal(str)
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
                "Home",
                "Scrape public listing pages into your database without writing selectors by hand.",
            )
        )

        inner = QWidget()
        content = QVBoxLayout(inner)
        content.setContentsMargins(0, 2, 0, 24)
        content.setSpacing(16)

        content.addWidget(self._build_hero())

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.recipes_stat = StatCard("Saved recipes", "#4338CA")
        self.connections_stat = StatCard("Database connections", "#0F766E")
        self.delay_stat = StatCard("Delay between pages", "#B45309")
        stats_row.addWidget(self.recipes_stat)
        stats_row.addWidget(self.connections_stat)
        stats_row.addWidget(self.delay_stat)
        content.addLayout(stats_row)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addWidget(self._build_recent_card(), 3)
        columns.addWidget(self._build_quickstart_card(), 2)
        content.addLayout(columns)
        content.addStretch(1)

        outer.addWidget(wrap_in_scroll(inner), 1)

    # ------------------------------------------------------------------ hero
    def _build_hero(self) -> QFrame:
        hero = QFrame()
        hero.setObjectName("HeroCard")
        layout = QHBoxLayout(hero)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(8)
        eyebrow = label("SCRAPEPILOT DESKTOP", "x")
        eyebrow.setObjectName("HeroEyebrow")
        left.addWidget(eyebrow)
        title = label("Turn public listing pages into clean rows.", "x")
        title.setObjectName("HeroTitle")
        title.setWordWrap(True)
        left.addWidget(title)
        subtitle = label(
            "Analyze a page, choose the columns you need, and save straight to SQLite, "
            "PostgreSQL, or MySQL. No selectors to write.",
            "x",
        )
        subtitle.setObjectName("HeroSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setMaximumWidth(620)
        left.addWidget(subtitle)
        left.addSpacing(6)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.hero_new_button = button("Start a new scrape", icon_name="plus")
        self.hero_new_button.setObjectName("HeroPrimary")
        self.hero_new_button.setIcon(icon("plus", "#3730A3", 16))
        self.hero_new_button.setMinimumHeight(40)
        self.hero_new_button.clicked.connect(self.new_scrape_requested)
        actions.addWidget(self.hero_new_button)
        self.hero_recipes_button = button("Browse recipes", icon_name="list")
        self.hero_recipes_button.setObjectName("HeroSecondary")
        self.hero_recipes_button.setIcon(icon("list", "#FFFFFF", 16))
        self.hero_recipes_button.setMinimumHeight(40)
        self.hero_recipes_button.clicked.connect(self.open_recipes_requested)
        actions.addWidget(self.hero_recipes_button)
        actions.addStretch(1)
        left.addLayout(actions)

        layout.addLayout(left, 1)

        mark = QLabel("S")
        mark.setObjectName("HeroMark")
        mark.setFixedSize(84, 84)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        return hero

    # ---------------------------------------------------------------- recent
    def _build_recent_card(self) -> Card:
        card = Card()
        head = QHBoxLayout()
        head.addWidget(label("Recent recipes", "section"))
        head.addStretch(1)
        self.view_all_button = button("View all", icon_name="arrow-right", variant="ghost")
        self.view_all_button.clicked.connect(self.open_recipes_requested)
        head.addWidget(self.view_all_button)
        card.body.addLayout(head)
        card.body.addWidget(divider())
        self.recent_host = QWidget()
        self.recent_host.setObjectName("Transparent")
        self.recent_layout = QVBoxLayout(self.recent_host)
        self.recent_layout.setContentsMargins(0, 2, 0, 0)
        self.recent_layout.setSpacing(6)
        card.body.addWidget(self.recent_host)
        return card

    def _build_quickstart_card(self) -> Card:
        card = Card()
        card.body.addWidget(label("Quick start", "section"))
        card.body.addSpacing(2)
        card.body.addWidget(
            _step_row(
                "1",
                "Paste a public listing URL",
                "Search results, category pages, or any page with a repeated list of items.",
            )
        )
        card.body.addWidget(
            _step_row(
                "2",
                "Pick the items and columns",
                "ScrapePilot finds the repeated group and fills in selectors for you.",
            )
        )
        card.body.addWidget(
            _step_row(
                "3",
                "Choose where rows go",
                "A local SQLite file (default) or a PostgreSQL / MySQL connection.",
            )
        )
        card.body.addWidget(
            _step_row(
                "4",
                "Run and export",
                "Rerun a saved recipe anytime; export its table to CSV or JSON in one click.",
            )
        )
        card.body.addSpacing(4)
        card.body.addWidget(divider())
        note = QHBoxLayout()
        note.setSpacing(10)
        note.addWidget(icon_tile("shield", size=32), 0, Qt.AlignmentFlag.AlignTop)
        note_text = label(
            "Public pages only. robots.txt rules are respected, pages are read one per second, "
            "and no login or CAPTCHA is bypassed.",
            "muted",
            wrap=True,
        )
        note.addWidget(note_text, 1)
        card.body.addLayout(note)
        self.connections_link = button("Manage connections", icon_name="server", variant="ghost")
        self.connections_link.clicked.connect(self.open_connections_requested)
        card.body.addWidget(self.connections_link, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    # -------------------------------------------------------------- refresh
    def refresh(self) -> None:
        """Reload recipe and connection summaries from the app-data folder."""
        try:
            recipes = services.list_recipes()
        except ScrapePilotError:
            recipes = []
        try:
            connections = services.list_connections()
        except ScrapePilotError:
            connections = []

        self.recipes_stat.set_value(len(recipes))
        self.connections_stat.set_value(len(connections))
        self.delay_stat.set_value("1 sec")

        clear_layout(self.recent_layout)
        if not recipes:
            empty = QWidget()
            empty.setObjectName("Transparent")
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(0, 18, 0, 14)
            empty_layout.setSpacing(8)
            plate = icon_tile("file-text", size=48)
            empty_layout.addWidget(plate, 0, Qt.AlignmentFlag.AlignHCenter)
            title = label("No recipes yet", "emptytitle")
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            empty_layout.addWidget(title)
            body = label(
                "Create your first recipe from any public listing page. It takes about a minute.",
                "emptytext",
                wrap=True,
            )
            body.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            empty_layout.addWidget(body)
            create_button = button("Create your first recipe", icon_name="plus", variant="primary")
            create_button.clicked.connect(self.new_scrape_requested)
            empty_layout.addWidget(create_button, 0, Qt.AlignmentFlag.AlignHCenter)
            empty_layout.addSpacing(4)
            self.recent_layout.addWidget(empty)
            return

        ordered = sorted(
            recipes,
            key=lambda recipe: (recipe.last_run_at or "", recipe.updated_at or "", recipe.name),
            reverse=True,
        )
        for recipe in ordered[:5]:
            self.recent_layout.addWidget(self._recent_row(recipe))
        self.recent_layout.addStretch(1)

    def _recent_row(self, recipe: Recipe) -> QWidget:
        row = QWidget()
        row.setObjectName("Transparent")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(10)
        layout.addWidget(icon_tile("file-text", size=34))
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        name = label(recipe.name, "field")
        url = label(_elide(recipe.url, 54), "hint")
        col.addWidget(name)
        col.addWidget(url)
        layout.addLayout(col, 1)
        pages = recipe.max_pages if recipe.follow_pagination else 1
        meta = label(f"{len(recipe.fields)} cols · {pages} page(s)", "hint")
        layout.addWidget(meta)
        open_button = button("Open", icon_name="chevron-right", variant="ghost")
        open_button.clicked.connect(lambda _checked=False, name=recipe.name: self.open_recipe_requested.emit(name))
        layout.addWidget(open_button)
        return row

    def is_busy(self) -> bool:
        return False
