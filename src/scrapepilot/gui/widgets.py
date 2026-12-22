"""Shared widgets and helpers for the ScrapePilot desktop app."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..errors import ScrapePilotError
from ..models import RunStats
from .icons import icon, render_icon_pixmap
from .theme import COLORS, repolish

logger = logging.getLogger("scrapepilot.gui")


# ---------------------------------------------------------------------------
# Layout & widget helpers
# ---------------------------------------------------------------------------


def set_prop(widget: QWidget, name: str, value: Any) -> None:
    widget.setProperty(name, value)
    repolish(widget)


def vbox(
    margins: tuple[int, int, int, int] = (0, 0, 0, 0),
    spacing: int = 8,
    parent: QWidget | None = None,
) -> QVBoxLayout:
    layout = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def hbox(
    margins: tuple[int, int, int, int] = (0, 0, 0, 0),
    spacing: int = 8,
    parent: QWidget | None = None,
) -> QHBoxLayout:
    layout = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def label(
    text: str = "",
    role: str | None = None,
    *,
    wrap: bool = False,
    selectable: bool = False,
    parent: QWidget | None = None,
) -> QLabel:
    widget = QLabel(text, parent)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def button(
    text: str,
    *,
    icon_name: str | None = None,
    variant: str = "secondary",
    parent: QWidget | None = None,
    tooltip: str | None = None,
) -> QPushButton:
    widget = QPushButton(text, parent)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant and variant != "secondary":
        widget.setProperty("variant", variant)
    if icon_name:
        color = {
            "primary": "#FFFFFF",
            "danger": "#B91C1C",
            "ghost": "#475569",
            "success": "#047857",
            "link": "#4F46E5",
        }.get(variant, "#334155")
        widget.setIcon(icon(icon_name, color, 16))
        widget.setIconSize(QSize(16, 16))
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def divider() -> QFrame:
    line = QFrame()
    line.setProperty("divider", "true")
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    """White rounded panel with a ready-to-use vertical body layout."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        margins: tuple[int, int, int, int] = (20, 18, 20, 18),
        spacing: int = 12,
    ) -> None:
        super().__init__(parent)
        self.setProperty("card", "true")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)


class LogoMark(QWidget):
    """Small gradient logo tile that also serves as the window icon source."""

    def __init__(self, size: int = 36, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        size = float(self._size)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, size - 1.0, size - 1.0)
        gradient = QLinearGradient(0.0, 0.0, size, size)
        gradient.setColorAt(0.0, QColor("#6366F1"))
        gradient.setColorAt(1.0, QColor("#4338CA"))
        path = QPainterPath()
        path.addRoundedRect(rect, size * 0.28, size * 0.28)
        painter.fillPath(path, QBrush(gradient))
        font = QFont("Segoe UI", int(size * 0.46))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "S")
        painter.end()


def app_pixmap(size: int) -> QPixmap:
    """Paint the ScrapePilot logo tile at an exact pixel size."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = QRectF(1.0, 1.0, size - 2.0, size - 2.0)
    gradient = QLinearGradient(0.0, 0.0, float(size), float(size))
    gradient.setColorAt(0.0, QColor("#6366F1"))
    gradient.setColorAt(1.0, QColor("#4338CA"))
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.24, size * 0.24)
    painter.fillPath(path, QBrush(gradient))
    font = QFont("Segoe UI")
    font.setPixelSize(int(size * 0.5))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "S")
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    """Build the application/window icon from the gradient logo tile."""
    result = QIcon()
    for size in (32, 64, 256):
        result.addPixmap(app_pixmap(size))
    return result


def page_header(title: str, subtitle: str) -> QWidget:
    header = QWidget()
    header.setObjectName("PageHeader")
    layout = QVBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(label(title, "title"))
    subtitle_label = label(subtitle, "subtitle", wrap=True)
    layout.addWidget(subtitle_label)
    return header


def wrap_in_scroll(inner: QWidget) -> QWidget:
    """Place a centered, width-limited content column inside a vertical scroll area."""
    from PySide6.QtWidgets import QScrollArea

    scroll = QScrollArea()
    scroll.setObjectName("PageScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    wrapper = QWidget()
    wrapper.setObjectName("Transparent")
    outer = QHBoxLayout(wrapper)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    outer.addStretch(1)
    inner.setMaximumWidth(1080)
    inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    outer.addWidget(inner, 100)
    outer.addStretch(1)
    scroll.setWidget(wrapper)
    return scroll


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------


class Worker(QThread):
    """Run a blocking backend callable off the UI thread.

    The callable receives one argument: a ``progress`` callback that emits objects on the
    GUI thread. Results are delivered through ``succeeded`` or ``failed`` signals.
    """

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, fn: Callable[[Callable[[Any], None]], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            result = self._fn(self.progress.emit)
        except ScrapePilotError as exc:
            logger.info("Background task failed: %s", exc)
            self.failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Unexpected background task failure")
            self.failed.emit(f"Unexpected error: {exc}")
        else:
            self.succeeded.emit(result)


# ---------------------------------------------------------------------------
# Composite widgets
# ---------------------------------------------------------------------------


class Banner(QFrame):
    """Inline coloured message strip used for errors, success notes and info."""

    _STYLE = {
        "info": ("info", "#4338CA"),
        "success": ("check-circle", "#047857"),
        "warning": ("alert", "#B45309"),
        "error": ("alert", "#B91C1C"),
    }

    def __init__(self, parent: QWidget | None = None, *, closable: bool = False) -> None:
        super().__init__(parent)
        self.setProperty("banner", "true")
        self.setProperty("kind", "info")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 10, 9)
        layout.setSpacing(9)
        self._icon = QLabel()
        self._icon.setFixedSize(20, 20)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._text.setStyleSheet("background: transparent;")
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._text, 1)
        self._close: QPushButton | None = None
        if closable:
            self._close = QPushButton()
            self._close.setIcon(icon("x", "#475569", 14))
            self._close.setFixedSize(24, 24)
            self._close.setCursor(Qt.CursorShape.PointingHandCursor)
            self._close.setToolTip("Dismiss")
            self._close.setStyleSheet("QPushButton { border: none; background: transparent; padding: 2px; }")
            self._close.clicked.connect(self.hide)
            layout.addWidget(self._close, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def show_message(self, kind: str, text: str) -> None:
        icon_name, color = self._STYLE.get(kind, self._STYLE["info"])
        self._icon.setPixmap(render_icon_pixmap(icon_name, color, 18))
        self._text.setText(text)
        self.setProperty("kind", kind)
        repolish(self)
        self.show()


class BusyIndicator(QWidget):
    """A slim progress bar with a caption, used for analysis and server calls."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._label = label("", "muted")
        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(8)
        layout.addWidget(self._label)
        layout.addWidget(self._bar)
        self.hide()

    def start(self, text: str, maximum: int = 0) -> None:
        self._label.setText(text)
        self._bar.setRange(0, maximum)
        self._bar.setValue(0)
        self.show()

    def set_progress(self, value: int, text: str | None = None) -> None:
        if text is not None:
            self._label.setText(text)
        self._bar.setValue(value)

    def set_text(self, text: str) -> None:
        self._label.setText(text)

    def stop(self) -> None:
        self._bar.setRange(0, 1)
        self._bar.setValue(0)
        self.hide()


class Console(QPlainTextEdit):
    """Dark activity log that keeps only the most recent lines."""

    def __init__(self, parent: QWidget | None = None, *, height: int = 96) -> None:
        super().__init__(parent)
        self.setObjectName("Console")
        self.setReadOnly(True)
        self.setMaximumBlockCount(300)
        self.setMinimumHeight(height)
        self.setMaximumHeight(height + 70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def clear_log(self) -> None:
        self.clear()

    def add_line(self, text: str) -> None:
        self.appendPlainText(text)
        scrollbar = self.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())


class StatCard(QFrame):
    def __init__(self, caption: str, accent: str = "#0F172A", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("stat", "true")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(1)
        self._caption = label(caption, "statlabel")
        self._value = label("0", "statvalue")
        self._value.setStyleSheet(f"color: {accent}; background: transparent;")
        layout.addWidget(self._caption)
        layout.addWidget(self._value)
        self.setMinimumWidth(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: int | str) -> None:
        text = f"{value:,}" if isinstance(value, int) else value
        self._value.setText(text)


class RunSummary(QWidget):
    """Cards and actions shown after a scrape run finishes."""

    export_csv = Signal()
    export_json = Signal()
    open_recipe = Signal()

    def __init__(self, parent: QWidget | None = None, *, show_open_recipe: bool = True) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        self.title_label = label("Run complete", "section")
        layout.addWidget(self.title_label)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self._cards = {
            "found": StatCard("Rows found", COLORS["text"]),
            "new": StatCard("New", COLORS["primary"]),
            "updated": StatCard("Updated", "#0F766E"),
            "skipped": StatCard("Already there", "#475569"),
            "duplicates": StatCard("Duplicates skipped", "#B45309"),
        }
        for card in self._cards.values():
            stats_row.addWidget(card)
        layout.addLayout(stats_row)

        self.meta_label = label("", "muted", wrap=True)
        layout.addWidget(self.meta_label)
        self.error_label = label("", "muted", wrap=True)
        self.error_label.setStyleSheet("color: #B45309; background: transparent;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.csv_button = button("Export CSV", icon_name="download")
        self.json_button = button("Export JSON", icon_name="download")
        self.open_button = button("Open recipe", icon_name="arrow-right", variant="ghost")
        self.csv_button.clicked.connect(self.export_csv)
        self.json_button.clicked.connect(self.export_json)
        self.open_button.clicked.connect(self.open_recipe)
        actions.addWidget(self.csv_button)
        actions.addWidget(self.json_button)
        actions.addWidget(self.open_button)
        actions.addStretch(1)
        self._actions_row = actions
        if not show_open_recipe:
            self.open_button.hide()
        layout.addLayout(actions)

        self.clear()

    def clear(self) -> None:
        self._stats: RunStats | None = None
        self.title_label.setText("Run complete")
        for card in self._cards.values():
            card.set_value(0)
        self.meta_label.setText("")
        self.error_label.hide()
        self.error_label.setText("")
        for widget in (self.csv_button, self.json_button, self.open_button):
            widget.setEnabled(False)

    def show_stats(self, stats: RunStats) -> None:
        self._stats = stats
        self.title_label.setText("Run complete" if stats.ok else "Run finished with warnings")
        self._cards["found"].set_value(stats.rows_extracted)
        self._cards["new"].set_value(stats.inserted)
        self._cards["updated"].set_value(stats.updated)
        self._cards["skipped"].set_value(stats.skipped_existing)
        self._cards["duplicates"].set_value(stats.duplicates_in_run)
        parts = [
            f"Pages scraped: {stats.pages_succeeded} of {stats.pages_attempted}",
            f"Mode: {stats.mode}",
            f"Table: {stats.table}",
            f"Duration: {stats.duration_seconds:.1f}s",
        ]
        if stats.next_url:
            parts.append("More pages are available")
        self.meta_label.setText("  ·  ".join(parts))
        if stats.errors:
            self.error_label.setText("Errors:\n" + "\n".join(f"• {message}" for message in stats.errors))
            self.error_label.show()
        else:
            self.error_label.hide()
        for widget in (self.csv_button, self.json_button, self.open_button):
            widget.setEnabled(True)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)
        plate = QLabel()
        plate.setFixedSize(64, 64)
        plate.setAlignment(Qt.AlignmentFlag.AlignCenter)
        plate.setPixmap(render_icon_pixmap(icon_name, COLORS["primary"], 28))
        plate.setStyleSheet("background: #EEF2FF; border-radius: 32px;")
        layout.addWidget(plate, 0, Qt.AlignmentFlag.AlignHCenter)
        title_label = label(title, "emptytitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title_label)
        body = label(text, "emptytext", wrap=True)
        body.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        body.setMaximumWidth(360)
        layout.addWidget(body, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)


def small_dot(color: str, size: int = 8) -> QLabel:
    dot = QLabel()
    dot.setFixedSize(size, size)
    dot.setStyleSheet(f"background: {color}; border-radius: {size // 2}px;")
    return dot


def icon_tile(icon_name: str, color: str = "#4F46E5", background: str = "#EEF2FF", size: int = 36) -> QLabel:
    tile = QLabel()
    tile.setFixedSize(size, size)
    tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tile.setPixmap(render_icon_pixmap(icon_name, color, int(size * 0.5)))
    tile.setStyleSheet(f"background: {background}; border-radius: {size // 2}px;")
    return tile


def center_on_screen(widget: QWidget) -> None:
    screen = widget.screen()
    if screen is None:
        return
    geometry = widget.frameGeometry()
    geometry.moveCenter(screen.availableGeometry().center())
    widget.move(geometry.topLeft())


__all__ = [
    "Banner",
    "BusyIndicator",
    "Card",
    "Console",
    "EmptyState",
    "LogoMark",
    "RunSummary",
    "StatCard",
    "Worker",
    "app_icon",
    "button",
    "center_on_screen",
    "clear_layout",
    "divider",
    "hbox",
    "icon_tile",
    "label",
    "page_header",
    "set_prop",
    "small_dot",
    "vbox",
    "wrap_in_scroll",
]
