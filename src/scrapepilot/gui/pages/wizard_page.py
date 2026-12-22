"""The guided "New scrape" page: analyze a URL, choose fields, save to a database, run."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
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
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...config import DEFAULT_MAX_PAGES, MAX_PAGES_LIMIT, timestamp_slug, utc_now
from ...connections import ConnectionConfig
from ...errors import ScrapePilotError
from ...models import (
    CandidateGroup,
    Destination,
    FieldSpec,
    PageAnalysis,
    Recipe,
    default_table_name,
    normalize_identifier,
    normalize_recipe_name,
    resolve_url,
)
from ...runner import PageResult
from .. import services
from ..widgets import (
    Banner,
    BusyIndicator,
    Card,
    Console,
    RunSummary,
    Worker,
    button,
    clear_layout,
    icon_tile,
    label,
    page_header,
    wrap_in_scroll,
)


def _elide(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def _plain_item(value: str) -> QTableWidgetItem:
    item = QTableWidgetItem(value)
    item.setToolTip(value if value else "")
    return item


class WizardPage(QWidget):
    """Three-step scraping wizard backed by the same analyzer and runner as the CLI."""

    recipes_changed = Signal()
    navigate_recipes = Signal(str)
    status_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._analysis: PageAnalysis | None = None
        self._group: CandidateGroup | None = None
        self._field_checks: dict[str, QCheckBox] = {}
        self._worker: Worker | None = None
        self._recipe: Recipe | None = None
        self._connections: list[ConnectionConfig] = []
        self._recipe_name_touched = False
        self._starting = False
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 0)
        outer.setSpacing(14)
        outer.addWidget(
            page_header(
                "New scrape",
                "Point ScrapePilot at a public listing page, choose what to collect, and save it to your database.",
            )
        )

        inner = QWidget()
        content = QVBoxLayout(inner)
        content.setContentsMargins(0, 2, 0, 24)
        content.setSpacing(16)

        content.addWidget(self._build_source_card())
        content.addWidget(self._build_details_card())
        content.addWidget(self._build_run_card())
        content.addStretch(1)
        outer.addWidget(wrap_in_scroll(inner), 1)

    def _step_header(self, number: str, title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        badge = QLabel(number)
        badge.setProperty("role", "stepnum")
        badge.setFixedSize(24, 24)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(badge)
        row.addWidget(label(title, "steptitle"))
        return row

    def _build_source_card(self) -> Card:
        card = Card()
        header = self._step_header("1", "Source page")
        header.addStretch(1)
        self.source_pill = label("Not analyzed yet", "pill-muted")
        header.addWidget(self.source_pill)
        card.body.addLayout(header)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://books.toscrape.com/")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.setMinimumHeight(38)
        self.url_input.returnPressed.connect(self.start_analysis)
        row.addWidget(self.url_input, 1)
        self.analyze_button = button("Analyze page", icon_name="search", variant="primary")
        self.analyze_button.setMinimumHeight(38)
        self.analyze_button.clicked.connect(self.start_analysis)
        row.addWidget(self.analyze_button)
        card.body.addLayout(row)

        options = QHBoxLayout()
        self.headed_check = QCheckBox("Show the browser window while working")
        self.headed_check.setToolTip("Useful for pages that load slowly or to watch what ScrapePilot is doing.")
        options.addWidget(self.headed_check)
        options.addStretch(1)
        options.addWidget(label("Public listing pages only", "hint"))
        card.body.addLayout(options)

        self.source_busy = BusyIndicator()
        card.body.addWidget(self.source_busy)
        self.source_banner = Banner(closable=True)
        card.body.addWidget(self.source_banner)

        self.page_bar = QFrame()
        self.page_bar.setProperty("softbox", "true")
        bar = QHBoxLayout(self.page_bar)
        bar.setContentsMargins(12, 10, 12, 10)
        bar.setSpacing(10)
        bar.addWidget(icon_tile("globe", size=34))
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.page_title_label = label("", "value")
        self.page_title_label.setStyleSheet("font-weight: 600; background: transparent;")
        self.page_url_label = label("", "mono")
        self.page_url_label.setWordWrap(True)
        self.page_url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_col.addWidget(self.page_title_label)
        text_col.addWidget(self.page_url_label)
        bar.addLayout(text_col, 1)
        self.page_bar.hide()
        card.body.addWidget(self.page_bar)
        return card

    def _build_details_card(self) -> Card:
        self.details_card = Card()
        header = self._step_header("2", "Choose items, columns & pages")
        header.addStretch(1)
        self.group_pill = label("", "pill")
        header.addWidget(self.group_pill)
        self.details_card.body.addLayout(header)

        groups_label = QHBoxLayout()
        groups_label.addWidget(label("Detected item groups", "field"))
        groups_label.addWidget(label("Pick the group that looks like the list you want.", "hint"))
        groups_label.addStretch(1)
        self.details_card.body.addLayout(groups_label)

        self.groups_table = QTableWidget(0, 4)
        self.groups_table.setHorizontalHeaderLabels(["Group", "Items", "Fields", "Sample item"])
        self.groups_table.verticalHeader().setVisible(False)
        self.groups_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.groups_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.groups_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.groups_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.groups_table.setShowGrid(False)
        self.groups_table.setMinimumHeight(98)
        self.groups_table.setMaximumHeight(148)
        self.groups_table.verticalHeader().setDefaultSectionSize(32)
        groups_header = self.groups_table.horizontalHeader()
        groups_header.setFixedHeight(32)
        groups_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        groups_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        groups_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        groups_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.groups_table.itemSelectionChanged.connect(self._group_selected)
        self.details_card.body.addWidget(self.groups_table)

        # Columns to keep
        fields_box = QFrame()
        fields_box.setProperty("softbox", "true")
        fields_layout = QVBoxLayout(fields_box)
        fields_layout.setContentsMargins(14, 11, 14, 12)
        fields_layout.setSpacing(8)
        fields_title = QHBoxLayout()
        fields_title.addWidget(label("Columns to keep", "field"))
        fields_title.addWidget(label("Uncheck any column you do not need.", "hint"))
        fields_title.addStretch(1)
        fields_layout.addLayout(fields_title)
        self.fields_host = QWidget()
        self.fields_host.setObjectName("Transparent")
        self.fields_grid = QGridLayout(self.fields_host)
        self.fields_grid.setContentsMargins(0, 0, 0, 0)
        self.fields_grid.setHorizontalSpacing(24)
        self.fields_grid.setVerticalSpacing(6)
        fields_layout.addWidget(self.fields_host)
        self.details_card.body.addWidget(fields_box)

        # Preview
        preview_head = QHBoxLayout()
        preview_head.addWidget(label("Preview", "field"))
        preview_head.addStretch(1)
        self.preview_caption = label("", "hint")
        preview_head.addWidget(self.preview_caption)
        self.details_card.body.addLayout(preview_head)

        self.preview_table = QTableWidget(0, 0)
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.preview_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setWordWrap(False)
        self.preview_table.verticalHeader().setDefaultSectionSize(32)
        self.preview_table.horizontalHeader().setFixedHeight(32)
        self.preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.preview_table.setMinimumHeight(140)
        self.preview_table.setMaximumHeight(230)
        self.details_card.body.addWidget(self.preview_table)

        # Pagination
        pagination_box = QFrame()
        pagination_box.setProperty("softbox", "true")
        pag_layout = QVBoxLayout(pagination_box)
        pag_layout.setContentsMargins(14, 10, 14, 11)
        pag_layout.setSpacing(4)
        pag_row = QHBoxLayout()
        pag_row.setSpacing(10)
        self.pagination_check = QCheckBox("Follow pagination to the next pages")
        self.pagination_check.toggled.connect(self._pagination_toggled)
        pag_row.addWidget(self.pagination_check)
        pag_row.addSpacing(6)
        pag_row.addWidget(label("Max pages", "field"))
        self.max_pages_spin = QSpinBox()
        self.max_pages_spin.setRange(1, MAX_PAGES_LIMIT)
        self.max_pages_spin.setValue(DEFAULT_MAX_PAGES)
        self.max_pages_spin.setFixedWidth(78)
        pag_row.addWidget(self.max_pages_spin)
        pag_row.addStretch(1)
        pag_layout.addLayout(pag_row)
        self.next_link_label = label("", "hint", wrap=True)
        self.next_link_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pag_layout.addWidget(self.next_link_label)
        self.details_card.body.addWidget(pagination_box)
        self.details_card.hide()
        return self.details_card

    def _build_run_card(self) -> Card:
        self.run_card = Card()
        self.run_card.body.addLayout(self._step_header("3", "Destination & run"))

        self.dest_label = label("Destination", "field")
        self.run_card.body.addWidget(self.dest_label)
        self.dest_combo = QComboBox()
        self.dest_combo.currentIndexChanged.connect(self._destination_changed)
        self.run_card.body.addWidget(self.dest_combo)

        self.sqlite_row = QWidget()
        self.sqlite_row.setObjectName("Transparent")
        sqlite_layout = QHBoxLayout(self.sqlite_row)
        sqlite_layout.setContentsMargins(0, 0, 0, 0)
        sqlite_layout.setSpacing(8)
        self.sqlite_path_edit = QLineEdit(services.sqlite_default_path())
        self.sqlite_path_edit.setToolTip("Path of the SQLite database file. It is created automatically if missing.")
        sqlite_layout.addWidget(self.sqlite_path_edit, 1)
        self.browse_button = button("Browse...", icon_name="folder", tooltip="Choose an existing SQLite database file")
        self.browse_button.clicked.connect(self._browse_sqlite)
        sqlite_layout.addWidget(self.browse_button)
        self.run_card.body.addWidget(self.sqlite_row)

        self.connection_note = label("", "muted", wrap=True)
        self.connection_note.hide()
        self.run_card.body.addWidget(self.connection_note)

        name_row = QHBoxLayout()
        name_row.setSpacing(14)
        table_col = QVBoxLayout()
        table_col.setSpacing(4)
        table_col.addWidget(label("Table name", "field"))
        self.table_name_edit = QLineEdit()
        self.table_name_edit.setPlaceholderText("scraped_data")
        self.table_name_edit.textEdited.connect(self._table_name_edited)
        table_col.addWidget(self.table_name_edit)
        table_col.addWidget(label("Lowercase letters, digits and underscores.", "hint"))
        name_row.addLayout(table_col, 1)

        recipe_col = QVBoxLayout()
        recipe_col.setSpacing(4)
        recipe_col.addWidget(label("Recipe name", "field"))
        self.recipe_name_edit = QLineEdit()
        self.recipe_name_edit.setPlaceholderText("my_recipe")
        self.recipe_name_edit.textEdited.connect(self._recipe_name_edited)
        recipe_col.addWidget(self.recipe_name_edit)
        recipe_col.addWidget(label("Used to rerun this scrape later.", "hint"))
        name_row.addLayout(recipe_col, 1)
        self.run_card.body.addLayout(name_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.start_hint = label("The recipe is saved before scraping starts, so you can rerun it anytime.", "hint")
        action_row.addWidget(self.start_hint)
        action_row.addStretch(1)
        self.start_button = button("Save recipe & start scrape", icon_name="play", variant="primary")
        self.start_button.setMinimumHeight(40)
        self.start_button.clicked.connect(self.start_run)
        action_row.addWidget(self.start_button)
        self.run_card.body.addLayout(action_row)

        self.run_busy = BusyIndicator()
        self.run_card.body.addWidget(self.run_busy)
        self.run_console = Console(height=104)
        self.run_console.hide()
        self.run_card.body.addWidget(self.run_console)

        self.run_banner = Banner(closable=True)
        self.run_card.body.addWidget(self.run_banner)

        self.run_summary = RunSummary()
        self.run_summary.export_csv.connect(lambda: self.export_result("csv"))
        self.run_summary.export_json.connect(lambda: self.export_result("json"))
        self.run_summary.open_recipe.connect(self._open_recipe)
        self.run_summary.hide()
        self.run_card.body.addWidget(self.run_summary)
        self.run_card.hide()
        return self.run_card

    # ----------------------------------------------------------- lifecycle
    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def refresh_connections(self) -> None:
        current = self.dest_combo.currentData()
        self._connections = services.list_connections()
        self.dest_combo.blockSignals(True)
        self.dest_combo.clear()
        self.dest_combo.addItem("SQLite database file  ·  local, no setup needed", "sqlite")
        for config in self._connections:
            text = (
                f"{config.dialect.capitalize()}  ·  {config.name}  "
                f"({config.username}@{config.host}:{config.port}/{config.database})"
            )
            self.dest_combo.addItem(text, f"conn:{config.name}")
        index = self.dest_combo.findData(current)
        self.dest_combo.setCurrentIndex(index if index >= 0 else 0)
        self.dest_combo.blockSignals(False)
        self._destination_changed()

    def _destination_changed(self, *_args: Any) -> None:
        data = self.dest_combo.currentData() or "sqlite"
        if data == "sqlite":
            self.sqlite_row.show()
            self.connection_note.hide()
            return
        name = str(data).split(":", 1)[1]
        self.sqlite_row.hide()
        self.connection_note.setText(
            f"Rows will be saved to the saved connection '{name}'. "
            "Its password is read from Windows Credential Manager."
        )
        self.connection_note.show()

    def _browse_sqlite(self) -> None:
        current = self.sqlite_path_edit.text().strip() or services.sqlite_default_path()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Choose SQLite database file",
            current,
            "SQLite database (*.db);;All files (*)",
        )
        if path:
            self.sqlite_path_edit.setText(str(Path(path)))

    # ------------------------------------------------------------- analysis
    def set_url(self, url: str) -> None:
        self.url_input.setText(url)

    def start_analysis(self) -> None:
        if self.is_busy():
            return
        try:
            url = resolve_url(self.url_input.text())
        except ScrapePilotError as exc:
            self.source_banner.show_message("error", str(exc))
            return
        self.url_input.setText(url)
        self.source_banner.hide()
        self.run_banner.hide()
        self.analyze_button.setEnabled(False)
        self.analyze_button.setText("Analyzing...")
        self.source_busy.start("Opening the page and looking for repeated items...")
        self.status_changed.emit("Analyzing page...")
        headed = self.headed_check.isChecked()
        self._start_worker(
            lambda _emit: services.analyze(url, headed=headed),
            self._analysis_done,
            self._analysis_failed,
        )

    def _analysis_done(self, payload: Any) -> None:
        self._worker = None
        self.analyze_button.setEnabled(True)
        self.analyze_button.setText("Analyze page")
        self.source_busy.stop()
        analysis: PageAnalysis = payload
        self._analysis = analysis
        self._recipe_name_touched = False
        self._recipe = None
        self.run_summary.hide()
        self.run_console.hide()
        self.run_console.clear_log()
        self.run_banner.hide()
        self.run_busy.stop()

        title = analysis.title or "Untitled page"
        self.page_title_label.setText(title)
        self.page_url_label.setText(analysis.final_url or analysis.url)
        self.page_bar.show()
        self.source_pill.setText(f"{len(analysis.candidates)} group(s) found")
        self.source_pill.setProperty("role", "pill")
        self.source_pill.style().unpolish(self.source_pill)
        self.source_pill.style().polish(self.source_pill)

        candidates = analysis.candidates
        self.groups_table.blockSignals(True)
        self.groups_table.clearSelection()
        self.groups_table.setRowCount(len(candidates))
        for row, group in enumerate(candidates):
            field_names = ", ".join(field.name for field in group.fields[:4])
            if len(group.fields) > 4:
                field_names += ", ..."
            sample = ""
            if group.sample_rows:
                preferred = next(
                    (name for name in ("title", "name") if name in group.sample_rows[0]),
                    group.fields[0].name,
                )
                sample = group.sample_rows[0].get(preferred, "")
            values = [f"#{group.rank}", str(group.count), field_names, _elide(sample, 80)]
            for column, value in enumerate(values):
                item = _plain_item(value)
                if column == 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.groups_table.setItem(row, column, item)
        self.groups_table.blockSignals(False)

        suggested = default_table_name(analysis.final_url or analysis.url)
        self.table_name_edit.setText(suggested)
        self.recipe_name_edit.setText(suggested)
        self._recipe_name_touched = False

        self.details_card.show()
        self.run_card.show()
        if candidates:
            self._source_banner_clear()
            self.groups_table.selectRow(0)
            self._group_selected()
        else:
            self._group = None
            self.preview_table.clear()
            self.preview_table.setRowCount(0)
            self.preview_table.setColumnCount(0)
            self.preview_caption.setText("")
            self.group_pill.setText("No items")
            clear_layout(self.fields_grid)
            self._field_checks = {}
            self._analysis = None
            self.details_card.hide()
            self.run_card.hide()
            self.source_banner.show_message(
                "warning",
                "No repeated item group was found on this page. Check that the URL is a public listing page "
                "with several similar items (products, posts, results), then try again.",
            )
        self.status_changed.emit("Analysis complete - review the items and start the scrape")

    def _source_banner_clear(self) -> None:
        if self.source_banner.property("kind") in {"error", "warning"}:
            self.source_banner.hide()

    def _analysis_failed(self, message: str) -> None:
        self._worker = None
        self.analyze_button.setEnabled(True)
        self.analyze_button.setText("Analyze page")
        self.source_busy.stop()
        self.source_banner.show_message("error", message)
        self.status_changed.emit("Analysis failed")

    # --------------------------------------------------------------- groups
    def _group_selected(self) -> None:
        if not self._analysis:
            return
        row = self.groups_table.currentRow()
        if row < 0 or row >= len(self._analysis.candidates):
            return
        self._group = self._analysis.candidates[row]
        self.group_pill.setText(f"{self._group.count} item(s)")
        self._rebuild_field_checks(self._group)
        self._apply_pagination(self._group)
        self._refresh_preview()

    def _rebuild_field_checks(self, group: CandidateGroup) -> None:
        clear_layout(self.fields_grid)
        self._field_checks = {}
        for index, field in enumerate(group.fields):
            check = QCheckBox(field.name)
            check.setChecked(True)
            check.setToolTip(f"Type: {field.type}  ·  Attribute: {field.attr}\nSelector: {field.selector}")
            check.toggled.connect(self._refresh_preview)
            self.fields_grid.addWidget(check, index // 4, index % 4)
            self._field_checks[field.name] = check
        for column in range(4):
            self.fields_grid.setColumnStretch(column, 1)

    def selected_fields(self) -> list[FieldSpec]:
        if not self._group:
            return []
        return [field for field in self._group.fields if self._field_checks[field.name].isChecked()]

    def _refresh_preview(self, *_args: Any) -> None:
        if not self._group:
            return
        fields = self.selected_fields()
        rows = self._group.sample_rows
        names = [field.name for field in fields]
        self.preview_table.clear()
        self.preview_table.setColumnCount(len(names))
        if names:
            self.preview_table.setHorizontalHeaderLabels(names)
        self.preview_table.setRowCount(len(rows) if names else 0)
        for row_index, row in enumerate(rows):
            for col_index, name in enumerate(names):
                value = str(row.get(name, "") or "")
                self.preview_table.setItem(row_index, col_index, _plain_item(value))
        self.preview_caption.setText(
            f"First {len(rows)} of {self._group.count} item(s)" if names else "Select at least one column to preview"
        )
        visible_rows = max(len(rows), 1)
        self.preview_table.setFixedHeight(34 + min(visible_rows, 4) * 33 + (10 if len(rows) > 4 else 0))

    def _apply_pagination(self, group: CandidateGroup) -> None:
        next_page = self._analysis.next_page if self._analysis else None
        self.pagination_check.blockSignals(True)
        if next_page is not None:
            self.pagination_check.setEnabled(True)
            self.pagination_check.setChecked(True)
            self.max_pages_spin.setValue(DEFAULT_MAX_PAGES)
            self.max_pages_spin.setEnabled(True)
            text = next_page.text or "Next"
            self.next_link_label.setText(
                f"Next link ({next_page.reason or 'detected'}): {_elide(text, 40)}  ->  {_elide(next_page.href, 110)}"
            )
            self.next_link_label.setToolTip(next_page.href)
        else:
            self.pagination_check.setChecked(False)
            self.pagination_check.setEnabled(False)
            self.max_pages_spin.setValue(1)
            self.max_pages_spin.setEnabled(False)
            self.next_link_label.setText("No Next link was detected on this page - only this page will be scraped.")
            self.next_link_label.setToolTip("")
        self.pagination_check.blockSignals(False)
        _ = group

    def _pagination_toggled(self, checked: bool) -> None:
        has_next = self._analysis is not None and self._analysis.next_page is not None
        self.max_pages_spin.setEnabled(checked and has_next)

    # ------------------------------------------------------------ names sync
    def _table_name_edited(self, text: str) -> None:
        if not self._recipe_name_touched:
            self.recipe_name_edit.setText(text.strip().lower())

    def _recipe_name_edited(self, text: str) -> None:
        self._recipe_name_touched = bool(text.strip())

    # ------------------------------------------------------------------ run
    def start_run(self) -> None:
        if self.is_busy() or self._starting:
            return
        if not self._analysis or not self._group:
            self.run_banner.show_message("error", "Analyze a page and choose an item group first.")
            return
        fields = self.selected_fields()
        if not fields:
            self.run_banner.show_message("error", "Select at least one column to collect.")
            return

        suggested_table = self.table_name_edit.text().strip() or "scraped_data"
        table = normalize_identifier(suggested_table, fallback="scraped_data", max_len=40)
        self.table_name_edit.setText(table)
        raw_recipe = self.recipe_name_edit.text().strip() or table
        recipe_name = normalize_recipe_name(raw_recipe, fallback=table)
        self.recipe_name_edit.setText(recipe_name)

        data = self.dest_combo.currentData() or "sqlite"
        if data == "sqlite":
            raw_path = self.sqlite_path_edit.text().strip().strip('"').strip("'")
            if not raw_path:
                raw_path = services.sqlite_default_path()
            path = Path(raw_path).expanduser()
            if not path.is_absolute():
                path = Path.cwd() / path
            destination = Destination(type="sqlite", path=str(path.resolve()))
        else:
            destination = Destination(type="connection", name=str(data).split(":", 1)[1])

        if services.recipe_exists(recipe_name):
            answer = QMessageBox.question(
                self,
                "Overwrite recipe?",
                f"A recipe named '{recipe_name}' already exists. Overwrite it and run the scrape?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        next_page = self._analysis.next_page
        follow = bool(next_page is not None and self.pagination_check.isChecked())
        max_pages = self.max_pages_spin.value() if follow else 1
        follow_pagination = follow and max_pages > 1

        now = utc_now()
        recipe = Recipe(
            name=recipe_name,
            title=self._analysis.title,
            url=self._analysis.url,
            item_selector=self._group.item_selector,
            fields=fields,
            follow_pagination=follow_pagination,
            max_pages=max_pages,
            table=table,
            destination=destination,
            mode="upsert",
            created_at=now,
            updated_at=now,
        )
        try:
            services.save_recipe(recipe)
        except ScrapePilotError as exc:
            self.run_banner.show_message("error", str(exc))
            return

        self._starting = True
        self._recipe = recipe
        self.recipes_changed.emit()
        self.run_banner.hide()
        self.run_summary.hide()
        self.run_console.clear_log()
        self.run_console.show()
        self.run_console.add_line(f"Recipe '{recipe.name}' saved. Saving rows to '{recipe.table}'.")
        self.run_console.add_line(f"Starting browser for {recipe.url}")
        self.source_banner.hide()
        self.start_button.setEnabled(False)
        self.analyze_button.setEnabled(False)
        self.run_busy.start(f"Scraping up to {max_pages} page(s)...", maximum=max_pages)
        self.status_changed.emit(f"Running '{recipe.name}'...")
        headed = self.headed_check.isChecked()
        self._start_worker(
            lambda emit: services.run_saved_recipe(recipe, headed=headed, on_page=emit),
            self._run_done,
            self._run_failed,
            on_progress=self._page_done,
        )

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

    def _finish_run_widgets(self) -> None:
        self._starting = False
        self._worker = None
        self.start_button.setEnabled(True)
        self.analyze_button.setEnabled(True)
        self.run_busy.stop()

    def _run_done(self, payload: Any) -> None:
        self._finish_run_widgets()
        stats, updated_recipe = payload
        self._recipe = updated_recipe
        self.run_console.add_line(
            f"Done: {stats.pages_succeeded} page(s) scraped, {stats.rows_extracted} row(s) found, "
            f"{stats.inserted} new, {stats.updated} updated."
        )
        if stats.errors:
            self.run_banner.show_message("warning", "Some pages could not be scraped. Earlier pages were saved.")
        else:
            self.run_banner.hide()
        self.run_summary.show_stats(stats)
        self.run_summary.show()
        self.recipes_changed.emit()
        self.status_changed.emit(f"Finished scraping '{stats.recipe}'")

    def _run_failed(self, message: str) -> None:
        self._finish_run_widgets()
        self.run_console.add_line(f"! {message}")
        self.run_banner.show_message("error", message)
        self.run_summary.hide()
        self.recipes_changed.emit()
        self.status_changed.emit("Scrape failed")

    def _start_worker(
        self,
        fn: Callable[[Callable[[Any], None]], Any],
        on_ok: Callable[[Any], None],
        on_err: Callable[[str], None],
        *,
        on_progress: Callable[[Any], None] | None = None,
    ) -> None:
        worker = Worker(fn, self)
        self._worker = worker
        worker.succeeded.connect(on_ok)
        worker.failed.connect(on_err)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    # --------------------------------------------------------------- exports
    def export_result(self, fmt: str) -> None:
        if not self._recipe or self.is_busy():
            return
        default_name = f"{self._recipe.name}_{timestamp_slug()}.{fmt}"
        default_path = Path.cwd() / "exports" / default_name
        try:
            default_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        file_filter = "CSV file (*.csv)" if fmt == "csv" else "JSON file (*.json)"
        path, _ = QFileDialog.getSaveFileName(self, f"Export {fmt.upper()}", str(default_path), file_filter)
        if not path:
            return
        self._run_export(self._recipe, fmt, Path(path))

    def _run_export(self, recipe: Recipe, fmt: str, output_path: Path) -> None:
        self.run_banner.show_message("info", f"Exporting {fmt.upper()}...")
        self.run_summary.csv_button.setEnabled(False)
        self.run_summary.json_button.setEnabled(False)
        self._start_worker(
            lambda _emit: services.export_recipe(recipe, fmt, output_path, include_metadata=False),
            self._export_done,
            self._export_failed,
        )

    def _export_done(self, payload: Any) -> None:
        self._worker = None
        count, path = payload
        self.run_banner.show_message("success", f"Exported {count:,} row(s) to {path}")
        self.run_summary.csv_button.setEnabled(True)
        self.run_summary.json_button.setEnabled(True)
        self.status_changed.emit("Export complete")

    def _export_failed(self, message: str) -> None:
        self._worker = None
        self.run_banner.show_message("error", message)
        self.run_summary.csv_button.setEnabled(True)
        self.run_summary.json_button.setEnabled(True)
        self.status_changed.emit("Export failed")

    def _open_recipe(self) -> None:
        if self._recipe:
            self.navigate_recipes.emit(self._recipe.name)
