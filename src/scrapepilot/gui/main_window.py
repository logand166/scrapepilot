"""Main window: dark sidebar navigation, stacked pages, and a slim status bar."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .icons import icon, render_icon_pixmap
from .pages.connections_page import ConnectionsPage
from .pages.dashboard_page import DashboardPage
from .pages.guide_page import GuidePage
from .pages.recipes_page import RecipesPage
from .pages.wizard_page import WizardPage
from .theme import repolish
from .widgets import LogoMark, app_icon, center_on_screen

_NAV: list[tuple[str, str, str]] = [
    ("home", "Home", "activity"),
    ("new", "New scrape", "plus"),
    ("recipes", "Recipes", "list"),
    ("connections", "Connections", "server"),
]
_RESOURCES: list[tuple[str, str, str]] = [
    ("guide", "Help & safety", "help"),
]


class MainWindow(QMainWindow):
    """ScrapePilot desktop shell that hosts every page and wires their signals together."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ScrapePilot")
        self.setWindowIcon(app_icon())
        self.resize(1320, 860)
        self.setMinimumSize(1080, 700)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._nav_icons: dict[str, str] = {}
        self._pages: dict[str, QWidget] = {}
        self._current: str = ""

        root = QWidget()
        root.setObjectName("Root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self._build_pages()
        self._build_status_bar()
        self._connect_signals()
        self.go_to("home")
        center_on_screen(self)

    # --------------------------------------------------------------- sidebar
    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 20, 16, 16)
        layout.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.addWidget(LogoMark(38))
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(0)
        name = QLabel("ScrapePilot")
        name.setObjectName("BrandName")
        caption = QLabel("Desktop scraping studio")
        caption.setObjectName("BrandCaption")
        brand_text.addWidget(name)
        brand_text.addWidget(caption)
        brand.addLayout(brand_text, 1)
        layout.addLayout(brand)
        layout.addSpacing(18)

        layout.addWidget(self._section_label("WORKSPACE"))
        for key, text, icon_name in _NAV:
            layout.addWidget(self._nav_button(key, text, icon_name))
        layout.addSpacing(10)
        layout.addWidget(self._section_label("RESOURCES"))
        for key, text, icon_name in _RESOURCES:
            layout.addWidget(self._nav_button(key, text, icon_name))

        layout.addStretch(1)

        tip = QFrame()
        tip.setObjectName("SidebarTip")
        tip_layout = QHBoxLayout(tip)
        tip_layout.setContentsMargins(12, 10, 12, 10)
        tip_layout.setSpacing(9)
        shield = QLabel()
        shield.setFixedSize(18, 18)
        shield.setPixmap(render_icon_pixmap("shield", "#818CF8", 18))
        shield.setStyleSheet("background: transparent;")
        tip_layout.addWidget(shield, 0, Qt.AlignmentFlag.AlignTop)
        tip_label = QLabel("Public pages only. robots.txt rules are respected and pages load one per second.")
        tip_label.setWordWrap(True)
        tip_layout.addWidget(tip_label, 1)
        layout.addWidget(tip)

        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        divider.setFixedHeight(1)
        layout.addSpacing(8)
        layout.addWidget(divider)
        layout.addSpacing(6)

        footer = QLabel(f"ScrapePilot v{__version__} · MIT License")
        footer.setObjectName("SidebarFooter")
        layout.addWidget(footer)
        return sidebar

    def _section_label(self, text: str) -> QLabel:
        widget = QLabel(text)
        widget.setObjectName("SidebarSection")
        widget.setContentsMargins(10, 4, 0, 2)
        return widget

    def _nav_button(self, key: str, text: str, icon_name: str) -> QPushButton:
        widget = QPushButton(text.replace("&", "&&"))
        widget.setProperty("nav", "true")
        widget.setCursor(Qt.CursorShape.PointingHandCursor)
        widget.setFixedHeight(40)
        widget.setIcon(icon(icon_name, "#94A3B8", 18))
        widget.setIconSize(QSize(18, 18))
        widget.clicked.connect(lambda _checked=False, key=key: self.go_to(key))
        self._nav_buttons[key] = widget
        self._nav_icons[key] = icon_name
        return widget

    # ----------------------------------------------------------------- pages
    def _build_pages(self) -> None:
        self._dashboard = DashboardPage()
        self._wizard = WizardPage()
        self._recipes = RecipesPage()
        self._connections = ConnectionsPage()
        self._guide = GuidePage()
        for key, page in (
            ("home", self._dashboard),
            ("new", self._wizard),
            ("recipes", self._recipes),
            ("connections", self._connections),
            ("guide", self._guide),
        ):
            self._pages[key] = page
            self.stack.addWidget(page)

    def _build_status_bar(self) -> None:
        bar = QStatusBar()
        bar.setSizeGripEnabled(False)
        self.setStatusBar(bar)
        self._status_label = QLabel("Ready")
        self._status_label.setObjectName("StatusText")
        bar.addWidget(self._status_label, 1)
        meta = QLabel("Local-first · No accounts · No telemetry")
        meta.setObjectName("StatusMeta")
        bar.addPermanentWidget(meta)

    def _connect_signals(self) -> None:
        self._dashboard.new_scrape_requested.connect(self.start_new_scrape)
        self._dashboard.open_recipes_requested.connect(lambda: self.go_to("recipes"))
        self._dashboard.open_connections_requested.connect(lambda: self.go_to("connections"))
        self._dashboard.open_recipe_requested.connect(self.open_recipe)

        self._wizard.recipes_changed.connect(self._recipes.refresh)
        self._wizard.navigate_recipes.connect(self.open_recipe)
        self._wizard.status_changed.connect(self.set_status)

        self._recipes.new_requested.connect(self.start_new_scrape)
        self._recipes.status_changed.connect(self.set_status)

        self._connections.connections_changed.connect(self._on_connections_changed)
        self._connections.status_changed.connect(self.set_status)

        self._guide.status_changed.connect(self.set_status)

    def _on_connections_changed(self) -> None:
        self._wizard.refresh_connections()

    # ------------------------------------------------------------ navigation
    def set_status(self, message: str) -> None:
        self._status_label.setText(message)

    def _activate(self, key: str) -> None:
        self._current = key
        self.stack.setCurrentWidget(self._pages[key])
        for nav_key, nav_button in self._nav_buttons.items():
            active = nav_key == key
            nav_button.setProperty("active", "true" if active else "false")
            nav_button.setIcon(icon(self._nav_icons[nav_key], "#FFFFFF" if active else "#94A3B8", 18))
            repolish(nav_button)

    def go_to(self, key: str) -> None:
        if key not in self._pages:
            return
        self._activate(key)
        self._refresh_page(key)

    def _refresh_page(self, key: str) -> None:
        if key == "home":
            self._dashboard.refresh()
            self.set_status("Ready")
        elif key == "new":
            self._wizard.refresh_connections()
            self.set_status("Ready")
        elif key == "recipes":
            if self._recipes.is_busy():
                self.set_status("A task is still running in Recipes...")
            else:
                self._recipes.refresh()
                self.set_status("Ready")
        elif key == "connections":
            if self._connections.is_busy():
                self.set_status("Still testing a connection...")
            else:
                self._connections.refresh()
                self.set_status("Ready")
        elif key == "guide":
            self.set_status("Ready")

    def start_new_scrape(self, url: str | None = None) -> None:
        self.go_to("new")
        if url:
            self._wizard.set_url(url)
        self._wizard.url_input.setFocus()

    def open_recipe(self, name: str) -> None:
        self._activate("recipes")
        if self._recipes.is_busy():
            self.set_status("A task is still running in Recipes. Wait for it to finish.")
            return
        self._recipes.refresh(select=name)
        self.set_status(f"Opened recipe '{name}'")

    # -------------------------------------------------------------- shutdown
    def any_busy(self) -> bool:
        return any(page.is_busy() for page in (self._wizard, self._recipes, self._connections))

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        if self.any_busy():
            QMessageBox.information(
                self,
                "Still working",
                "A scrape or database task is still running. Wait for it to finish before closing ScrapePilot.",
            )
            event.ignore()
            return
        for page in (self._wizard, self._recipes, self._connections):
            shutdown = getattr(page, "shutdown", None)
            if callable(shutdown):
                shutdown()
        event.accept()
