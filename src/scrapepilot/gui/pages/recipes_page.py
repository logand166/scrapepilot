"""Recipes page: manage saved recipes, run them, preview stored rows, and export."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...config import MAX_PAGES_LIMIT, timestamp_slug
from ...errors import ScrapePilotError
from ...models import Recipe
from ...runner import PageResult
from .. import services
from ..services import TablePreview
from ..widgets import (
    Banner,
    BusyIndicator,
    Card,
    Console,
    EmptyState,
    RunSummary,
    Worker,
    button,
    divider,
    icon_tile,
    label,
    page_header,
)


def _elide(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def _format_when(value: str | None) -> str:
    if not value:
        return "Never"
    return value.replace("T", " ")[:16] + " UTC"


def _cell(value: str, *, tooltip: str | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(value)
    item.setToolTip(tooltip if tooltip is not None else value)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class RecipesPage(QWidget):
    """Left: list of saved recipes. Right: details and actions for the selected one."""

    status_changed = Signal(str)
    new_requested = Signal()
    recipes_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._recipes: list[Recipe] = []
        self._recipe: Recipe | None = None
        self._selected_name: str | None = None
        self._worker: Worker | None = None
        self._worker_kind: str = ""
        self._preview_dirty = True
        self._preview_loaded_for: str | None = None
        self._loading = False
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 18)
        outer.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)
        header_row.addWidget(
            page_header(
                "Recipes",
                "Reusable scraping setups. Run them again anytime, inspect saved rows, or export to CSV and JSON.",
            ),
            1,
        )
        self.new_button = button("New scrape", icon_name="plus", variant="primary")
        self.new_button.setMinimumHeight(38)
        self.new_button.clicked.connect(self.new_requested)
        header_row.addWidget(self.new_button, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(header_row)

        self.banner = Banner(closable=True)
        outer.addWidget(self.banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_list_card())
        splitter.addWidget(self._build_detail_card())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([430, 760])
        outer.addWidget(splitter, 1)

    def _build_list_card(self) -> Card:
        card = Card(margins=(14, 14, 14, 14), spacing=10)
        card.setMinimumWidth(360)
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search recipes...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._filter_rows)
        search_row.addWidget(self.search_input, 1)
        self.remove_button = button("Delete", icon_name="trash", variant="danger")
        self.remove_button.setToolTip("Delete the selected recipe file (database rows stay)")
        self.remove_button.clicked.connect(self._delete_current)
        search_row.addWidget(self.remove_button)
        card.body.addLayout(search_row)

        self.list_stack = QStackedWidget()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Recipe", "Columns", "Pages", "Last run"])
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setFixedHeight(34)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.list_stack.addWidget(self.table)

        empty = EmptyState(
            "file-text",
            "No saved recipes yet",
            "Create your first recipe from a public listing page with the New scrape button above.",
        )
        self.list_stack.addWidget(empty)
        card.body.addWidget(self.list_stack, 1)

        self.list_caption = label("", "hint")
        self.list_caption.setAlignment(Qt.AlignmentFlag.AlignRight)
        card.body.addWidget(self.list_caption)
        return card

    def _build_detail_card(self) -> Card:
        card = Card(margins=(18, 16, 18, 16), spacing=10)
        card.setMinimumWidth(480)
        self.detail_stack = QStackedWidget()
        self.detail_empty = EmptyState(
            "arrow-right",
            "Select a recipe",
            "Pick a saved recipe on the left to see its fields, run it, preview its table, or export its rows.",
        )
        self.detail_stack.addWidget(self.detail_empty)
        self.detail_stack.addWidget(self._build_detail_body())
        card.body.addWidget(self.detail_stack)
        return card

    def _build_detail_body(self) -> QWidget:
        body = QWidget()
        body.setObjectName("Transparent")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header with name and URL
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(icon_tile("file-text", size=40))
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.name_label = label("", "x")
        self.name_label.setStyleSheet("font-size: 14pt; font-weight: 700; color: #0F172A; background: transparent;")
        self.url_label = label("", "mono", wrap=True)
        self.url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_col.addWidget(self.name_label)
        text_col.addWidget(self.url_label)
        head.addLayout(text_col, 1)
        layout.addLayout(head)

        # Metadata box
        meta_box = QFrame()
        meta_box.setProperty("softbox", "true")
        meta_box.setStyleSheet('QFrame[softbox="true"] { background: #F8FAFC; border: 1px solid #E2E8F0; }')
        grid = QGridLayout(meta_box)
        grid.setContentsMargins(14, 10, 14, 10)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        self.meta_values: dict[str, QLabel] = {}
        entries = [
            ("table", "Table"),
            ("destination", "Destination"),
            ("columns", "Columns"),
            ("pagination", "Pagination"),
            ("mode", "Default write mode"),
            ("last_run", "Last run"),
        ]
        for index, (key, caption) in enumerate(entries):
            row, col = divmod(index, 2)
            cell = QVBoxLayout()
            cell.setSpacing(0)
            cell.addWidget(label(caption, "statlabel"))
            value = label("", "value", wrap=True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell.addWidget(value)
            self.meta_values[key] = value
            container = QWidget()
            container.setObjectName("Transparent")
            container.setLayout(cell)
            grid.addWidget(container, row, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addWidget(meta_box)

        # Export buttons
        export_row = QHBoxLayout()
        export_row.setSpacing(8)
        self.export_csv_button = button("Export CSV", icon_name="download")
        self.export_json_button = button("Export JSON", icon_name="download")
        self.copy_json_button = button("Copy JSON", icon_name="code", variant="ghost")
        self.export_csv_button.clicked.connect(lambda: self._export_current("csv"))
        self.export_json_button.clicked.connect(lambda: self._export_current("json"))
        self.copy_json_button.clicked.connect(self._copy_json)
        export_row.addWidget(self.export_csv_button)
        export_row.addWidget(self.export_json_button)
        export_row.addWidget(self.copy_json_button)
        export_row.addStretch(1)
        layout.addLayout(export_row)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_run_tab(), "Run")
        self.tabs.addTab(self._build_fields_tab(), "Fields")
        self.tabs.addTab(self._build_data_tab(), "Data")
        self.tabs.addTab(self._build_json_tab(), "JSON")
        self.tabs.currentChanged.connect(self._tab_changed)
        layout.addWidget(self.tabs, 1)
        return body

    def _build_run_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("Transparent")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(2, 12, 2, 2)
        layout.setSpacing(10)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(label("Max pages", "field"))
        self.pages_spin = QSpinBox()
        self.pages_spin.setRange(1, MAX_PAGES_LIMIT)
        self.pages_spin.setFixedWidth(78)
        controls.addWidget(self.pages_spin)
        controls.addSpacing(10)
        controls.addWidget(label("Write mode", "field"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(250)
        self.mode_combo.addItem("Update existing rows (upsert)", "upsert")
        self.mode_combo.addItem("Keep existing rows unchanged (append)", "append")
        controls.addWidget(self.mode_combo, 1)
        layout.addLayout(controls)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.headed_check = QCheckBox("Show the browser window while scraping")
        action_row.addWidget(self.headed_check)
        action_row.addStretch(1)
        self.run_button = button("Run recipe", icon_name="play", variant="primary")
        self.run_button.setMinimumHeight(38)
        self.run_button.clicked.connect(self._run_current)
        action_row.addWidget(self.run_button)
        layout.addLayout(action_row)

        layout.addWidget(
            label(
                "Upsert refreshes rows with the same item URL; append keeps existing rows untouched. "
                "Scraping waits one second between pages and always checks robots.txt.",
                "hint",
                wrap=True,
            )
        )
        layout.addWidget(divider())

        self.run_busy = BusyIndicator()
        layout.addWidget(self.run_busy)
        self.run_console = Console(height=112)
        self.run_console.hide()
        layout.addWidget(self.run_console)
        self.run_banner = Banner(closable=True)
        layout.addWidget(self.run_banner)
        self.run_summary = RunSummary(show_open_recipe=False)
        self.run_summary.export_csv.connect(lambda: self._export_current("csv"))
        self.run_summary.export_json.connect(lambda: self._export_current("json"))
        self.run_summary.hide()
        layout.addWidget(self.run_summary)
        layout.addStretch(1)
        return tab

    def _build_fields_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("Transparent")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(2, 12, 2, 2)
        layout.setSpacing(8)
        self.fields_table = QTableWidget(0, 4)
        self.fields_table.setHorizontalHeaderLabels(["Column", "Type", "Attribute", "Selector"])
        self.fields_table.verticalHeader().setVisible(False)
        self.fields_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fields_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fields_table.setShowGrid(False)
        self.fields_table.setAlternatingRowColors(True)
        self.fields_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fields_table.verticalHeader().setDefaultSectionSize(32)
        header = self.fields_table.horizontalHeader()
        header.setFixedHeight(32)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.fields_table, 1)
        layout.addWidget(
            label(
                "Columns are extracted from each item matched by the recipe's item selector. "
                "The item URL (if any) is used for duplicate detection across reruns.",
                "hint",
                wrap=True,
            )
        )
        return tab

    def _build_data_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("Transparent")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(2, 12, 2, 2)
        layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.preview_caption = label("", "muted")
        row.addWidget(self.preview_caption, 1)
        self.refresh_button = button("Refresh", icon_name="refresh")
        self.refresh_button.clicked.connect(self._load_preview)
        row.addWidget(self.refresh_button)
        layout.addLayout(row)

        self.preview_stack = QStackedWidget()
        self.preview_table = QTableWidget(0, 0)
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.preview_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setWordWrap(False)
        self.preview_table.verticalHeader().setDefaultSectionSize(32)
        self.preview_table.horizontalHeader().setFixedHeight(32)
        self.preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.preview_table.horizontalHeader().setStretchLastSection(True)
        self.preview_stack.addWidget(self.preview_table)
        self.preview_empty = EmptyState(
            "table",
            "No saved rows yet",
            "Run this recipe once and its table will appear here for a quick look.",
        )
        self.preview_stack.addWidget(self.preview_empty)
        layout.addWidget(self.preview_stack, 1)
        return tab

    def _build_json_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("Transparent")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(2, 12, 2, 2)
        layout.setSpacing(8)
        layout.addWidget(
            label(
                "This is the recipe file stored in your app-data folder. Share it to reuse the same scrape elsewhere.",
                "hint",
                wrap=True,
            )
        )
        self.json_view = QPlainTextEdit()
        self.json_view.setObjectName("JsonView")
        self.json_view.setReadOnly(True)
        self.json_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.json_view, 1)
        return tab

    # ------------------------------------------------------------- data load
    def refresh(self, select: str | None = None) -> None:
        """Reload the recipe list from disk and keep or move the selection."""
        if self.is_busy():
            self.status_changed.emit("A task is still running...")
            return
        self.banner.hide()
        target = select or self._selected_name
        chosen = self._load_table(target)
        if chosen is None:
            self._clear_detail()
            return
        self._show_recipe(chosen)

    def _load_table(self, select: str | None) -> str | None:
        try:
            recipes = services.list_recipes()
        except ScrapePilotError as exc:
            self.banner.show_message("error", str(exc))
            recipes = []
        self._recipes = recipes
        self.list_stack.setCurrentIndex(0 if recipes else 1)
        self.list_caption.setText(f"{len(recipes)} saved recipe(s)" if recipes else "")

        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(recipes))
        for row, recipe in enumerate(recipes):
            pages = recipe.max_pages if recipe.follow_pagination else 1
            values = [
                _cell(recipe.name, tooltip=recipe.url),
                _cell(str(len(recipe.fields))),
                _cell(str(pages)),
                _cell(_format_when(recipe.last_run_at)),
            ]
            values[0].setData(Qt.ItemDataRole.UserRole, recipe.name)
            for column, item in enumerate(values):
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                elif column == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, column, item)

        selected_row = -1
        if recipes:
            names = [recipe.name for recipe in recipes]
            if select and select in names:
                selected_row = names.index(select)
            elif self._selected_name and self._selected_name in names:
                selected_row = names.index(self._selected_name)
            else:
                selected_row = 0
            self.table.selectRow(selected_row)
        self.table.blockSignals(False)
        self._filter_rows(self.search_input.text())
        if selected_row < 0:
            self._selected_name = None
            return None
        self._selected_name = recipes[selected_row].name
        return self._selected_name

    def _filter_rows(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is None:
                continue
            recipe = next((r for r in self._recipes if r.name == item.data(Qt.ItemDataRole.UserRole)), None)
            haystack = f"{item.text()} {recipe.url if recipe else ''}".lower()
            self.table.setRowHidden(row, bool(needle) and needle not in haystack)

    def _selection_changed(self) -> None:
        if self._loading or self.is_busy():
            return
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        if not name or (name == self._selected_name and self._recipe is not None):
            return
        self._show_recipe(str(name))

    def _show_recipe(self, name: str, *, reset_run: bool = True) -> None:
        try:
            recipe = services.load_recipe(name)
        except ScrapePilotError as exc:
            self.banner.show_message("error", str(exc))
            self._clear_detail()
            return
        self._recipe = recipe
        self._selected_name = recipe.name
        self.detail_stack.setCurrentIndex(1)
        self._update_meta(recipe)
        self._fill_fields(recipe)
        self.json_view.setPlainText(recipe.model_dump_json(indent=2))
        self._reset_preview()
        if reset_run:
            self.run_banner.hide()
            self.run_busy.stop()
            self.run_console.clear_log()
            self.run_console.hide()
            self.run_summary.hide()
            self.pages_spin.setValue(min(recipe.max_pages if recipe.follow_pagination else 1, MAX_PAGES_LIMIT))
            index = self.mode_combo.findData(recipe.mode)
            self.mode_combo.setCurrentIndex(index if index >= 0 else 0)
            self.headed_check.setChecked(False)
        self._set_selection_busy(False)
        self.tabs.setCurrentIndex(0)

    def _update_meta(self, recipe: Recipe) -> None:
        destination = services.destination_label(recipe)
        self.name_label.setText(recipe.name)
        self.url_label.setText(recipe.url or "(no URL)")
        self.meta_values["table"].setText(recipe.table)
        self.meta_values["destination"].setText(destination)
        self.meta_values["columns"].setText(f"{len(recipe.fields)} column(s)")
        if recipe.follow_pagination:
            self.meta_values["pagination"].setText(f"Follows Next links, up to {recipe.max_pages} page(s)")
        else:
            self.meta_values["pagination"].setText("Single page")
        mode_text = "Upsert (refresh existing rows)" if recipe.mode == "upsert" else "Append (keep existing rows)"
        self.meta_values["mode"].setText(mode_text)
        self.meta_values["last_run"].setText(_format_when(recipe.last_run_at))

    def _fill_fields(self, recipe: Recipe) -> None:
        self.fields_table.setRowCount(len(recipe.fields))
        for row, field in enumerate(recipe.fields):
            self.fields_table.setItem(row, 0, _cell(field.name))
            self.fields_table.setItem(row, 1, _cell(field.type))
            self.fields_table.setItem(row, 2, _cell(field.attr))
            self.fields_table.setItem(row, 3, _cell(field.selector))
        self.fields_table.resizeColumnToContents(0)
        self.fields_table.resizeColumnToContents(1)
        self.fields_table.resizeColumnToContents(2)

    def _clear_detail(self) -> None:
        self._recipe = None
        self._selected_name = None
        self.detail_stack.setCurrentIndex(0)
        self.run_banner.hide()
        self.run_summary.hide()
        self.run_console.hide()
        self.run_busy.stop()
        self._reset_preview()
        self._update_action_buttons()

    def _reset_preview(self) -> None:
        self._preview_dirty = True
        self._preview_loaded_for = None
        self.preview_table.clear()
        self.preview_table.setRowCount(0)
        self.preview_table.setColumnCount(0)
        self.preview_stack.setCurrentIndex(1)
        self.preview_caption.setText("Open this tab to load saved rows." if self._recipe else "")

    def _tab_changed(self, index: int) -> None:
        if index == 2 and self._recipe is not None and self._preview_dirty and not self.is_busy():
            self._load_preview()

    # --------------------------------------------------------------- actions
    def _copy_json(self) -> None:
        if not self._recipe:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._recipe.model_dump_json(indent=2))
            self.status_changed.emit("Recipe JSON copied to the clipboard")

    def _run_current(self) -> None:
        if self._recipe is None or self.is_busy():
            return
        recipe = self._recipe
        pages = int(self.pages_spin.value())
        mode = str(self.mode_combo.currentData() or "upsert")
        headed = self.headed_check.isChecked()
        self.run_banner.hide()
        self.run_summary.hide()
        self.run_console.clear_log()
        self.run_console.show()
        self.run_console.add_line(f"Running '{recipe.name}' with up to {pages} page(s), mode {mode}.")
        self.run_console.add_line(f"Source: {recipe.url}")
        self.run_busy.start(f"Scraping up to {pages} page(s)...", maximum=pages)
        self.status_changed.emit(f"Running '{recipe.name}'...")
        self._set_selection_busy(True)

        worker = Worker(
            lambda emit: services.run_saved_recipe(recipe, pages=pages, mode=mode, headed=headed, on_page=emit),
            self,
        )
        self._worker = worker
        self._worker_kind = "run"
        worker.progress.connect(self._page_done)
        worker.succeeded.connect(self._run_done)
        worker.failed.connect(self._run_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _page_done(self, payload: Any) -> None:
        result: PageResult = payload
        self.run_busy.set_progress(
            result.page_number,
            f"Page {result.page_number} done · {result.rows_found} item(s) found",
        )
        self.run_console.add_line(
            f"Page {result.page_number}: {result.rows_found} found -> {result.inserted} new, "
            f"{result.updated} updated, {result.skipped_existing} already there, "
            f"{result.duplicates_in_run} duplicate(s) skipped"
        )

    def _run_done(self, payload: Any) -> None:
        self._worker = None
        stats, updated = payload
        self._recipe = updated
        self.run_busy.stop()
        self._set_selection_busy(False)
        self.run_console.add_line(
            f"Done: {stats.pages_succeeded} page(s) scraped, {stats.rows_extracted} row(s) found, "
            f"{stats.inserted} new, {stats.updated} updated."
        )
        if stats.errors:
            self.run_banner.show_message(
                "warning",
                "Some pages could not be scraped. Rows from earlier pages were saved.",
            )
        else:
            self.run_banner.hide()
        self.run_summary.show_stats(stats)
        self.run_summary.show()
        self._preview_dirty = True
        self._preview_loaded_for = None
        self._load_table(updated.name)
        self._recipe = updated
        self._selected_name = updated.name
        self._update_meta(updated)
        self.json_view.setPlainText(updated.model_dump_json(indent=2))
        self.status_changed.emit(f"Finished scraping '{stats.recipe}'")
        self.recipes_changed.emit()

    def _run_failed(self, message: str) -> None:
        self._worker = None
        self.run_busy.stop()
        self._set_selection_busy(False)
        self.run_console.add_line(f"! {message}")
        self.run_console.show()
        self.run_banner.show_message("error", message)
        self.run_summary.hide()
        self.status_changed.emit("Scrape failed")
        self.recipes_changed.emit()

    def _delete_current(self) -> None:
        if self._recipe is None or self.is_busy():
            return
        recipe = self._recipe
        answer = QMessageBox.question(
            self,
            "Delete recipe?",
            f"Delete the recipe '{recipe.name}'?\n\n"
            f"Only the recipe file is removed. Rows already saved in '{recipe.table}' stay in the database.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            services.delete_recipe(recipe.name)
        except ScrapePilotError as exc:
            self.banner.show_message("error", str(exc))
            return
        self.banner.show_message("success", f"Recipe '{recipe.name}' deleted. Its database rows were kept.")
        self.status_changed.emit(f"Deleted recipe '{recipe.name}'")
        self._recipe = None
        self._selected_name = None
        self._clear_detail()
        remaining = [r.name for r in self._recipes if r.name != recipe.name]
        selected = self._load_table(remaining[0] if remaining else None)
        if selected:
            self._show_recipe(selected)
        self.recipes_changed.emit()

    def _export_current(self, fmt: str) -> None:
        if self._recipe is None or self.is_busy():
            return
        recipe = self._recipe
        default_path = Path.cwd() / "exports" / f"{recipe.name}_{timestamp_slug()}.{fmt}"
        try:
            default_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        file_filter = "CSV file (*.csv)" if fmt == "csv" else "JSON file (*.json)"
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export {fmt.upper()} - {recipe.name}", str(default_path), file_filter
        )
        if not path:
            return
        self.banner.show_message("info", f"Exporting {fmt.upper()}...")
        self.status_changed.emit(f"Exporting {fmt.upper()}...")
        self._set_selection_busy(True)
        self.run_summary.csv_button.setEnabled(False)
        self.run_summary.json_button.setEnabled(False)
        worker = Worker(
            lambda _emit: services.export_recipe(recipe, fmt, Path(path), include_metadata=False),
            self,
        )
        self._worker = worker
        self._worker_kind = "export"
        worker.succeeded.connect(self._export_done)
        worker.failed.connect(self._export_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _export_done(self, payload: Any) -> None:
        self._worker = None
        count, path = payload
        self._set_selection_busy(False)
        self.banner.show_message("success", f"Exported {count:,} row(s) to {path}")
        self.run_summary.csv_button.setEnabled(True)
        self.run_summary.json_button.setEnabled(True)
        self.status_changed.emit("Export complete")

    def _export_failed(self, message: str) -> None:
        self._worker = None
        self._set_selection_busy(False)
        self.banner.show_message("error", message)
        self.run_summary.csv_button.setEnabled(True)
        self.run_summary.json_button.setEnabled(True)
        self.status_changed.emit("Export failed")

    # --------------------------------------------------------------- preview
    def _load_preview(self) -> None:
        if self._recipe is None or self.is_busy():
            return
        recipe = self._recipe
        self.preview_caption.setText("Loading saved rows...")
        self._set_selection_busy(True)
        worker = Worker(lambda _emit: services.read_recipe_rows(recipe, limit=100), self)
        self._worker = worker
        self._worker_kind = "preview"
        worker.succeeded.connect(self._preview_done)
        worker.failed.connect(self._preview_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _preview_done(self, payload: Any) -> None:
        self._worker = None
        preview: TablePreview = payload
        self._preview_dirty = False
        self._preview_loaded_for = self._recipe.name if self._recipe else None
        if not preview.rows:
            self.preview_table.clear()
            self.preview_table.setRowCount(0)
            self.preview_table.setColumnCount(0)
            self.preview_caption.setText(f"Table '{self._recipe.table}' has no rows yet." if self._recipe else "")
            self.preview_stack.setCurrentIndex(1)
            self._set_selection_busy(False)
            return
        self.preview_caption.setText(f"Showing first {len(preview.rows)} of {preview.total:,} row(s)")
        self.preview_table.clear()
        self.preview_table.setColumnCount(len(preview.columns))
        self.preview_table.setHorizontalHeaderLabels(preview.columns)
        self.preview_table.setRowCount(len(preview.rows))
        for row_index, row in enumerate(preview.rows):
            for col_index, value in enumerate(row):
                self.preview_table.setItem(row_index, col_index, _cell(value))
        self.preview_table.resizeColumnsToContents()
        for col in range(self.preview_table.columnCount()):
            if self.preview_table.columnWidth(col) > 260:
                self.preview_table.setColumnWidth(col, 260)
        self.preview_stack.setCurrentIndex(0)
        self._set_selection_busy(False)

    def _preview_failed(self, message: str) -> None:
        self._worker = None
        self.preview_caption.setText("Could not load saved rows.")
        self.banner.show_message("error", message)
        self._set_selection_busy(False)
        self.status_changed.emit("Could not load table preview")

    # ------------------------------------------------------------- busy state
    def _set_selection_busy(self, busy: bool) -> None:
        self._loading = busy
        self.table.setEnabled(not busy)
        self.search_input.setEnabled(not busy)
        self.run_button.setEnabled(not busy and self._recipe is not None)
        self.refresh_button.setEnabled(not busy and self._recipe is not None)
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        busy = self.is_busy()
        has_recipe = self._recipe is not None
        self.remove_button.setEnabled(has_recipe and not busy)
        self.new_button.setEnabled(True)
        self.export_csv_button.setEnabled(has_recipe and not busy)
        self.export_json_button.setEnabled(has_recipe and not busy)
        self.copy_json_button.setEnabled(has_recipe)

    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def shutdown(self) -> None:
        """Wait briefly for a running preview/export worker so Qt objects are not destroyed mid-run."""
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait(5000)
