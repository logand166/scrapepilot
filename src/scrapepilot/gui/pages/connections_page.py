"""Connections page and the add/edit dialog for PostgreSQL and MySQL servers."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...connections import DEFAULT_PORTS, ConnectionConfig, validate_connection_name
from ...errors import InvalidInputError, ScrapePilotError
from .. import services
from ..icons import icon
from ..widgets import (
    Banner,
    BusyIndicator,
    Card,
    EmptyState,
    Worker,
    button,
    divider,
    icon_tile,
    label,
    page_header,
)


class ConnectionDialog(QDialog):
    """Collect connection details and test them before saving the password."""

    def __init__(self, parent: QWidget | None = None, *, existing: ConnectionConfig | None = None) -> None:
        super().__init__(parent)
        self._existing = existing
        self._worker: Worker | None = None
        self._saved: ConnectionConfig | None = None
        self._last_default_port = DEFAULT_PORTS["postgresql"]
        self.setWindowTitle("Edit connection" if existing else "New connection")
        self.setModal(True)
        self.setMinimumWidth(540)
        self._build_ui()
        if existing is not None:
            self._prefill(existing)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(14)

        title = QLabel("Edit database connection" if self._existing else "New database connection")
        title.setObjectName("DialogTitle")
        subtitle = QLabel(
            "ScrapePilot contacts the server to test these details before saving. "
            "The password is stored in Windows Credential Manager, never in recipe files."
        )
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        outer.addWidget(title)
        outer.addWidget(subtitle)

        body = QFrame()
        body.setObjectName("DialogBody")
        grid = QGridLayout(body)
        grid.setContentsMargins(18, 16, 18, 18)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("sales_db")
        self.name_edit.setMaxLength(40)
        self.dialect_combo = QComboBox()
        self.dialect_combo.addItem("PostgreSQL", "postgresql")
        self.dialect_combo.addItem("MySQL", "mysql")
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("localhost or db.example.com")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(DEFAULT_PORTS["postgresql"])
        self.port_spin.setFixedWidth(96)
        self.database_edit = QLineEdit()
        self.database_edit.setPlaceholderText("database name")
        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("database user")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("password")
        self.password_toggle = QPushButton()
        self.password_toggle.setCheckable(True)
        self.password_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.password_toggle.setIcon(icon("eye", "#475569", 16))
        self.password_toggle.setFixedWidth(38)
        self.password_toggle.setToolTip("Show password")
        self.password_toggle.toggled.connect(self._toggle_password)
        self.ssl_combo = QComboBox()
        self.ssl_combo.addItem("Driver default (prefer)", "")
        for mode in ("disable", "prefer", "require", "verify-ca", "verify-full"):
            self.ssl_combo.addItem(mode, mode)
        self.ssl_note = label("PostgreSQL only.", "hint")

        # Row 0: name | type
        grid.addWidget(label("Name", "field"), 0, 0)
        grid.addWidget(self.name_edit, 0, 1)
        grid.addWidget(label("Type", "field"), 0, 2)
        grid.addWidget(self.dialect_combo, 0, 3)

        # Row 1: host | port
        grid.addWidget(label("Host", "field"), 1, 0)
        grid.addWidget(self.host_edit, 1, 1)
        grid.addWidget(label("Port", "field"), 1, 2)
        grid.addWidget(self.port_spin, 1, 3, Qt.AlignmentFlag.AlignLeft)

        # Row 2: database | user
        grid.addWidget(label("Database", "field"), 2, 0)
        grid.addWidget(self.database_edit, 2, 1)
        grid.addWidget(label("User", "field"), 2, 2)
        grid.addWidget(self.user_edit, 2, 3)

        # Row 3: password | ssl
        grid.addWidget(label("Password", "field"), 3, 0)
        password_row = QHBoxLayout()
        password_row.setContentsMargins(0, 0, 0, 0)
        password_row.setSpacing(6)
        password_row.addWidget(self.password_edit, 1)
        password_row.addWidget(self.password_toggle)
        grid.addLayout(password_row, 3, 1)
        grid.addWidget(label("SSL mode", "field"), 3, 2)
        ssl_col = QVBoxLayout()
        ssl_col.setContentsMargins(0, 0, 0, 0)
        ssl_col.setSpacing(2)
        ssl_col.addWidget(self.ssl_combo)
        ssl_col.addWidget(self.ssl_note)
        grid.addLayout(ssl_col, 3, 3)
        outer.addWidget(body)

        self.name_note = label(
            "Letters, digits, hyphens and underscores. Used in recipe files to refer to this server.",
            "hint",
            wrap=True,
        )
        outer.addWidget(self.name_note)
        if self._existing is not None:
            self.name_edit.setEnabled(False)
            self.name_note.setText(
                f"Editing '{self._existing.name}'. The connection name stays the same so existing recipes "
                "keep working. Re-enter the password to save changes."
            )

        self.banner = Banner()
        outer.addWidget(self.banner)
        self.busy = BusyIndicator()
        outer.addWidget(self.busy)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.cancel_button = button("Cancel", variant="ghost")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = button(
            "Save changes" if self._existing else "Test & save connection",
            icon_name="check",
            variant="primary",
        )
        self.save_button.setMinimumHeight(36)
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        outer.addLayout(buttons)

        self.dialect_combo.currentIndexChanged.connect(self._dialect_changed)
        self.dialect_combo.setCurrentIndex(0)
        self._dialect_changed()
        self.name_edit.setFocus()

    def _prefill(self, config: ConnectionConfig) -> None:
        self.name_edit.setText(config.name)
        index = self.dialect_combo.findData(config.dialect)
        if index >= 0:
            self.dialect_combo.setCurrentIndex(index)
        self.host_edit.setText(config.host)
        self.port_spin.setValue(config.port)
        self.database_edit.setText(config.database)
        self.user_edit.setText(config.username)
        ssl_index = self.ssl_combo.findData(config.sslmode or "")
        if ssl_index >= 0:
            self.ssl_combo.setCurrentIndex(ssl_index)
        self.password_edit.setFocus()

    def _dialect_changed(self, *_args: Any) -> None:
        dialect = str(self.dialect_combo.currentData() or "postgresql")
        default_port = DEFAULT_PORTS[dialect]
        if self.port_spin.value() in (self._last_default_port, DEFAULT_PORTS["postgresql"], DEFAULT_PORTS["mysql"]):
            self.port_spin.setValue(default_port)
        self._last_default_port = default_port
        is_postgres = dialect == "postgresql"
        self.ssl_combo.setEnabled(is_postgres)
        if not is_postgres:
            self.ssl_combo.setCurrentIndex(0)
        self.ssl_note.setVisible(is_postgres)

    def _toggle_password(self, checked: bool) -> None:
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)
        self.password_toggle.setToolTip("Hide password" if checked else "Show password")

    # ---------------------------------------------------------------- saving
    def _form_widgets(self) -> list[QWidget]:
        return [
            self.name_edit,
            self.dialect_combo,
            self.host_edit,
            self.port_spin,
            self.database_edit,
            self.user_edit,
            self.password_edit,
            self.password_toggle,
            self.ssl_combo,
            self.cancel_button,
            self.save_button,
        ]

    def _set_busy(self, busy: bool) -> None:
        for widget in self._form_widgets():
            widget.setEnabled(not busy)
        if not busy:
            if self._existing is not None:
                self.name_edit.setEnabled(False)
            self._dialect_changed()

    def _fail(self, message: str, focus: QWidget | None = None) -> None:
        self.banner.show_message("error", message)
        if focus is not None:
            focus.setFocus()

    def _save(self) -> None:
        if self.is_busy():
            return
        self.banner.hide()
        try:
            name = validate_connection_name(self.name_edit.text())
        except InvalidInputError as exc:
            self._fail(str(exc), self.name_edit)
            return
        dialect = str(self.dialect_combo.currentData() or "postgresql")
        host = self.host_edit.text().strip()
        if not host:
            self._fail("Host cannot be empty.", self.host_edit)
            return
        database = self.database_edit.text().strip()
        if not database:
            self._fail("Database cannot be empty.", self.database_edit)
            return
        username = self.user_edit.text().strip()
        if not username:
            self._fail("User cannot be empty.", self.user_edit)
            return
        password = self.password_edit.text()
        if not password:
            self._fail("Password cannot be empty.", self.password_edit)
            return
        sslmode = None
        if dialect == "postgresql":
            sslmode = str(self.ssl_combo.currentData() or "") or None
        try:
            config = ConnectionConfig(
                name=name,
                dialect=dialect,
                host=host,
                port=int(self.port_spin.value()),
                database=database,
                username=username,
                sslmode=sslmode,
            )
        except ValidationError as exc:
            self._fail(f"Please check the connection details: {exc.errors()[0].get('msg', 'invalid value')}")
            return

        overwrite = self._existing is not None
        if not overwrite:
            try:
                if any(item.name == config.name for item in services.list_connections()):
                    self._fail(
                        f"A connection named '{config.name}' already exists. Choose another name or edit it instead.",
                        self.name_edit,
                    )
                    return
            except ScrapePilotError as exc:
                self._fail(str(exc))
                return

        self.busy.start("Testing the connection and saving credentials...")
        self._set_busy(True)
        self.save_button.setText("Testing...")

        def work(_emit: Any) -> ConnectionConfig:
            services.save_connection(config, password, overwrite=overwrite)
            return config

        worker = Worker(work, self)
        self._worker = worker
        worker.succeeded.connect(self._save_done)
        worker.failed.connect(self._save_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _save_done(self, payload: Any) -> None:
        self._worker = None
        self._saved = payload
        self.busy.stop()
        self.accept()

    def _save_failed(self, message: str) -> None:
        self._worker = None
        self.busy.stop()
        self._set_busy(False)
        self.save_button.setText("Save changes" if self._existing else "Test & save connection")
        self._fail(message)

    # ------------------------------------------------------------- lifecycle
    def saved_config(self) -> ConnectionConfig | None:
        return self._saved

    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def reject(self) -> None:
        if self.is_busy():
            return
        super().reject()

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        if self.is_busy():
            event.ignore()
            return
        super().closeEvent(event)


class ConnectionsPage(QWidget):
    """List, add, edit, test, and remove saved PostgreSQL/MySQL connections."""

    status_changed = Signal(str)
    connections_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._connections: list[ConnectionConfig] = []
        self._worker: Worker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 18)
        outer.setSpacing(14)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        header_row.addWidget(
            page_header(
                "Connections",
                "PostgreSQL and MySQL servers for your scraped rows. Passwords are kept in Windows Credential Manager.",
            ),
            1,
        )
        self.add_button = button("Add connection", icon_name="plus", variant="primary")
        self.add_button.setMinimumHeight(38)
        self.add_button.clicked.connect(self._add)
        header_row.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(header_row)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.edit_button = button("Edit", icon_name="edit")
        self.test_button = button("Test", icon_name="check")
        self.remove_button = button("Remove", icon_name="trash", variant="danger")
        self.refresh_button = button("Refresh", icon_name="refresh", variant="ghost")
        self.edit_button.clicked.connect(self._edit)
        self.test_button.clicked.connect(self._test)
        self.remove_button.clicked.connect(self._remove)
        self.refresh_button.clicked.connect(lambda: self.refresh())
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.test_button)
        toolbar.addWidget(self.remove_button)
        toolbar.addStretch(1)
        toolbar.addWidget(self.refresh_button)
        outer.addLayout(toolbar)

        self.banner = Banner(closable=True)
        outer.addWidget(self.banner)

        self.busy = BusyIndicator()
        outer.addWidget(self.busy)

        card = Card(margins=(16, 16, 16, 16), spacing=12)
        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Server", "Database", "User", "Password"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(36)
        header = self.table.horizontalHeader()
        header.setFixedHeight(34)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.cellDoubleClicked.connect(lambda _row, _col: self._edit())
        self.stack.addWidget(self.table)
        self.stack.addWidget(
            EmptyState(
                "server",
                "No saved connections yet",
                "Add a PostgreSQL or MySQL server to send scraped rows straight to your database. "
                "SQLite is built in and needs no setup, so a connection is optional.",
            )
        )
        card.body.addWidget(self.stack, 1)
        card.body.addWidget(divider())
        note = QHBoxLayout()
        note.setSpacing(10)
        note.addWidget(icon_tile("shield", size=32), 0, Qt.AlignmentFlag.AlignTop)
        note.addWidget(
            label(
                "Passwords are stored in Windows Credential Manager under the service name 'scrapepilot'. "
                "Connections are tested before they are saved, and recipe files only store the connection name.",
                "muted",
                wrap=True,
            ),
            1,
        )
        card.body.addLayout(note)
        outer.addWidget(card, 1)

    # -------------------------------------------------------------- loading
    def refresh(self, select: str | None = None) -> None:
        if self.is_busy():
            return
        self.banner.hide()
        try:
            connections = services.list_connections()
        except ScrapePilotError as exc:
            self.banner.show_message("error", str(exc))
            connections = []
        current = select if select is not None else self.selected_name()
        self._connections = connections
        self.stack.setCurrentIndex(0 if connections else 1)

        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(connections))
        selected_row = -1
        for row, config in enumerate(connections):
            state = services.connection_password_state(config.name)
            values = [
                config.name,
                "PostgreSQL" if config.dialect == "postgresql" else "MySQL",
                f"{config.host}:{config.port}",
                config.database,
                config.username,
                "saved" if state == "saved" else ("missing" if state == "missing" else "unknown"),
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, config.name)
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if column == 5:
                    color = "#047857" if state == "saved" else "#B45309"
                    item.setForeground(QBrush(QColor(color)))
                self.table.setItem(row, column, item)
            if current == config.name:
                selected_row = row
        if connections and selected_row < 0:
            selected_row = 0
        if selected_row >= 0:
            self.table.selectRow(selected_row)
        self.table.blockSignals(False)
        self._update_buttons()

    def selected_name(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return str(value) if value else None

    def selected_config(self) -> ConnectionConfig | None:
        name = self.selected_name()
        if not name:
            return None
        return next((config for config in self._connections if config.name == name), None)

    def _update_buttons(self) -> None:
        busy = self.is_busy()
        has_selection = self.selected_config() is not None
        self.add_button.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        self.edit_button.setEnabled(not busy and has_selection)
        self.test_button.setEnabled(not busy and has_selection)
        self.remove_button.setEnabled(not busy and has_selection)
        self.table.setEnabled(not busy)

    # -------------------------------------------------------------- actions
    def _add(self) -> None:
        if self.is_busy():
            return
        dialog = ConnectionDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved_config() is not None:
            config = dialog.saved_config()
            assert config is not None
            self.refresh(select=config.name)
            self.banner.show_message("success", f"Connection '{config.name}' was tested and saved.")
            self.status_changed.emit(f"Saved connection '{config.name}'")
            self.connections_changed.emit()

    def _edit(self) -> None:
        if self.is_busy():
            return
        existing = self.selected_config()
        if existing is None:
            return
        dialog = ConnectionDialog(self, existing=existing)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved_config() is not None:
            config = dialog.saved_config()
            assert config is not None
            self.refresh(select=config.name)
            self.banner.show_message("success", f"Connection '{config.name}' was updated and tested.")
            self.status_changed.emit(f"Updated connection '{config.name}'")
            self.connections_changed.emit()

    def _test(self) -> None:
        if self.is_busy():
            return
        name = self.selected_name()
        if not name:
            return
        self.banner.hide()
        self.busy.start(f"Testing connection '{name}'...")
        self._worker = None
        self.table.setEnabled(False)
        self.add_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        for widget in (self.edit_button, self.test_button, self.remove_button):
            widget.setEnabled(False)
        worker = Worker(lambda _emit: services.test_saved_connection(name), self)
        self._worker = worker
        worker.succeeded.connect(lambda _result, name=name: self._test_done(name))
        worker.failed.connect(self._test_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _test_done(self, name: str) -> None:
        self._worker = None
        self.busy.stop()
        self.refresh(select=name)
        self.banner.show_message("success", f"Connection '{name}' is working.")
        self.status_changed.emit(f"Connection '{name}' is working")

    def _test_failed(self, message: str) -> None:
        self._worker = None
        self.busy.stop()
        self._update_buttons()
        self.banner.show_message("error", message)
        self.status_changed.emit("Connection test failed")

    def _remove(self) -> None:
        if self.is_busy():
            return
        config = self.selected_config()
        if config is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove connection?",
            f"Remove the saved connection '{config.name}' and its password from Windows Credential Manager?\n\n"
            "Tables and rows already in the database are not touched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            services.remove_connection(config.name)
        except ScrapePilotError as exc:
            self.banner.show_message("error", str(exc))
            return
        remaining = [item.name for item in self._connections if item.name != config.name]
        self.refresh(select=remaining[0] if remaining else None)
        self.banner.show_message("success", f"Connection '{config.name}' was removed.")
        self.status_changed.emit(f"Removed connection '{config.name}'")
        self.connections_changed.emit()

    # ------------------------------------------------------------ lifecycle
    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def shutdown(self) -> None:
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait(5000)
