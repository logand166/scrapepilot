"""Tests for the PySide6 desktop application, run headless with the offscreen Qt platform."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox
from sqlalchemy import create_engine

from scrapepilot import __version__
from scrapepilot.config import connections_file, utc_now
from scrapepilot.connections import ConnectionConfig
from scrapepilot.errors import StorageError
from scrapepilot.gui import services
from scrapepilot.gui.icons import icon, render_icon_pixmap
from scrapepilot.gui.main_window import MainWindow
from scrapepilot.gui.pages.connections_page import ConnectionDialog, ConnectionsPage
from scrapepilot.gui.pages.recipes_page import RecipesPage
from scrapepilot.gui.pages.wizard_page import WizardPage
from scrapepilot.gui.theme import build_stylesheet
from scrapepilot.gui.widgets import app_icon, app_pixmap
from scrapepilot.models import (
    CandidateGroup,
    Destination,
    FieldSpec,
    PageAnalysis,
    Recipe,
    RunStats,
)
from scrapepilot.recipes import RecipeStore
from scrapepilot.runner import PageResult
from scrapepilot.storage import build_records, ensure_table, write_records


@pytest.fixture(scope="session")
def qapp(tmp_path_factory: pytest.TempPathFactory) -> QApplication:
    from scrapepilot.gui.theme import apply_theme

    home = tmp_path_factory.mktemp("qapp-home")
    previous = os.environ.get("SCRAPEPILOT_HOME")
    os.environ["SCRAPEPILOT_HOME"] = str(home)
    app = QApplication.instance() or QApplication(["pytest"])
    apply_theme(app)
    if previous is None:
        os.environ.pop("SCRAPEPILOT_HOME", None)
    else:
        os.environ["SCRAPEPILOT_HOME"] = previous
    return app


def drain(qapp: QApplication, iterations: int = 12) -> None:
    for _ in range(iterations):
        qapp.processEvents()
        time.sleep(0.005)


def wait_idle(thing: Any, qapp: QApplication, timeout: float = 10.0) -> None:
    """Spin the Qt event loop until a page/dialog background worker finishes."""
    assert QApplication.instance() is qapp
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if not thing.is_busy():
            break
        time.sleep(0.005)
    drain(qapp)
    assert not thing.is_busy(), "background task did not finish in time"


FIELDS = [
    FieldSpec(name="title", selector="h2"),
    FieldSpec(name="price", selector=".price"),
    FieldSpec(name="link", selector="a", attr="href", type="url"),
]


def make_recipe(
    tmp_path: Path,
    *,
    name: str = "demo_products",
    with_rows: bool = True,
) -> Recipe:
    db_path = tmp_path / "gui.db"
    now = utc_now()
    recipe = Recipe(
        name=name,
        title="Demo Shop - Products",
        url="https://shop.test/list?page=1",
        item_selector="div.product",
        fields=FIELDS,
        follow_pagination=True,
        max_pages=3,
        table="demo_products",
        destination=Destination(type="sqlite", path=str(db_path)),
        created_at=now,
        updated_at=now,
        last_run_at=now,
    )
    RecipeStore().save(recipe)
    if with_rows:
        engine = create_engine(f"sqlite:///{db_path.resolve().as_posix()}")
        try:
            table = ensure_table(engine, recipe.table, recipe.fields)
            raw = [
                {"title": "Item A", "price": "$10", "link": "https://shop.test/p/1"},
                {"title": "Item B", "price": "$20", "link": "https://shop.test/p/2"},
                {"title": "Item C", "price": "$30", "link": "https://shop.test/p/3"},
            ]
            records, _ = build_records(
                raw,
                recipe.fields,
                page_url=recipe.url,
                job_id="job-1",
                scraped_at=now,
            )
            write_records(engine, table, records, "upsert")
        finally:
            engine.dispose()
    return recipe


def make_connection(name: str = "sales_db", dialect: str = "postgresql") -> ConnectionConfig:
    if dialect == "postgresql":
        return ConnectionConfig(
            name=name,
            dialect="postgresql",
            host="db.example.com",
            port=5432,
            database="sales",
            username="analyst",
            sslmode="require",
        )
    return ConnectionConfig(
        name=name,
        dialect="mysql",
        host="mysql.example.com",
        port=3306,
        database="shop",
        username="reader",
    )


def fake_stats(recipe: Recipe, *, inserted: int = 0, updated: int = 3, rows: int = 3) -> RunStats:
    now = utc_now()
    return RunStats(
        recipe=recipe.name,
        job_id="job-1",
        table=recipe.table,
        destination_label=services.destination_label(recipe),
        mode="upsert",
        pages_attempted=1,
        pages_succeeded=1,
        rows_extracted=rows,
        inserted=inserted,
        updated=updated,
        started_at=now,
        finished_at=now,
        duration_seconds=0.2,
    )


def fake_analysis() -> PageAnalysis:
    fields = [
        FieldSpec(name="title", selector="h2"),
        FieldSpec(name="price", selector=".price"),
        FieldSpec(name="link", selector="a", attr="href", type="url"),
        FieldSpec(name="description", selector="p.desc"),
    ]
    rows = [
        {
            "title": f"Product {index}",
            "price": f"${index * 10}",
            "link": f"https://shop.test/p/{index}",
            "description": f"Description {index}",
        }
        for index in range(1, 4)
    ]
    group = CandidateGroup(
        count=4,
        item_selector="div.product",
        fields=fields,
        sample_rows=rows,
        sample_title="Product 1",
        score=0.9,
        rank=1,
    )
    return PageAnalysis(
        url="https://shop.test/list?page=1",
        final_url="https://shop.test/list?page=1",
        title="Demo Shop - Products",
        candidates=[group],
        next_page=None,
    )


def fill_connection_dialog(dialog: ConnectionDialog, **overrides: str) -> None:
    values = {
        "name": "sales_db",
        "host": "db.example.com",
        "database": "sales",
        "user": "analyst",
        "password": "s3cret",
    }
    values.update(overrides)
    dialog.name_edit.setText(values["name"])
    dialog.host_edit.setText(values["host"])
    dialog.database_edit.setText(values["database"])
    dialog.user_edit.setText(values["user"])
    dialog.password_edit.setText(values["password"])


# ---------------------------------------------------------------------------
# Theme, icons, and main window shell
# ---------------------------------------------------------------------------


def test_theme_and_icons(qapp: QApplication) -> None:
    assert not icon("plus", "#FFFFFF", 16).isNull()
    assert not render_icon_pixmap("search", "#000000", 16).isNull()
    pixmap = app_pixmap(64)
    assert not pixmap.isNull()
    assert (pixmap.width(), pixmap.height()) == (64, 64)
    assert not app_icon().isNull()
    sheet = build_stylesheet("C:/check.svg")
    assert "url(C:/check.svg)" in sheet
    assert "__CHECK_ICON__" not in sheet
    assert 'QPushButton[variant="primary"]' in sheet
    assert "QCheckBox::indicator:checked" in sheet
    assert "image: none;" in build_stylesheet("")


def test_main_window_navigation_and_dashboard(
    qapp: QApplication,
    tmp_path: Path,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recipe = make_recipe(tmp_path)
    connections_file().write_text(
        json.dumps({"connections": [make_connection().model_dump(mode="json")]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(services, "connection_password_state", lambda name: "missing")

    window = MainWindow()
    window.show()
    qapp.processEvents()

    assert window.windowTitle() == "ScrapePilot"
    assert window._current == "home"
    assert window.stack.currentWidget() is window._dashboard
    assert window._nav_buttons["home"].property("active") == "true"
    assert window._nav_buttons["recipes"].property("active") == "false"
    assert window._dashboard.recipes_stat._value.text() == "1"
    assert window._dashboard.connections_stat._value.text() == "1"
    assert window._dashboard.delay_stat._value.text() == "1 sec"
    assert window._dashboard.recent_layout.count() >= 2  # one recent row + stretch

    window.start_new_scrape("https://example.com/listing")
    assert window._current == "new"
    assert window.stack.currentWidget() is window._wizard
    assert window._wizard.url_input.text() == "https://example.com/listing"
    assert window._nav_buttons["new"].property("active") == "true"

    window.open_recipe(recipe.name)
    assert window._current == "recipes"
    assert window.stack.currentWidget() is window._recipes
    assert window._recipes._recipe is not None
    assert window._recipes._recipe.name == recipe.name
    assert recipe.name in window._status_label.text()

    for key in ("connections", "guide", "home", "recipes", "new"):
        window.go_to(key)
        assert window._current == key
        assert window.stack.currentWidget() is window._pages[key]
        assert window._nav_buttons[key].property("active") == "true"
        assert window._status_label.text() in {"Ready", f"Opened recipe '{recipe.name}'"}

    assert window._connections.table.rowCount() == 1
    assert not window.any_busy()
    window.close()
    window.deleteLater()
    drain(qapp)


# ---------------------------------------------------------------------------
# New scrape wizard
# ---------------------------------------------------------------------------


def test_wizard_full_flow_with_mocked_backend(
    qapp: QApplication,
    tmp_path: Path,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysis = fake_analysis()
    analyzed_urls: list[str] = []

    def fake_analyze(url: str, *, headed: bool = False) -> PageAnalysis:
        analyzed_urls.append(url)
        return analysis

    monkeypatch.setattr(services, "analyze", fake_analyze)

    wizard = WizardPage()
    wizard.resize(1000, 800)
    wizard.show()
    wizard.refresh_connections()
    qapp.processEvents()

    statuses: list[str] = []
    wizard.status_changed.connect(statuses.append)
    wizard.set_url("https://shop.test/list?page=1")
    wizard.start_analysis()
    wait_idle(wizard, qapp)

    assert analyzed_urls == ["https://shop.test/list?page=1"]
    assert wizard.source_pill.text() == "1 group(s) found"
    assert wizard.details_card.isVisible()
    assert wizard.run_card.isVisible()
    assert wizard.page_title_label.text() == "Demo Shop - Products"
    assert wizard.groups_table.rowCount() == 1
    assert wizard.table_name_edit.text() == "shop"
    assert wizard.recipe_name_edit.text() == "shop"
    assert set(wizard._field_checks) == {"title", "price", "link", "description"}
    assert wizard.preview_table.columnCount() == 4
    assert wizard.preview_table.rowCount() == 3
    assert wizard.group_pill.text() == "4 item(s)"
    assert "First 3 of 4" in wizard.preview_caption.text()
    assert not wizard.pagination_check.isEnabled()
    assert "No Next link" in wizard.next_link_label.text()

    wizard._field_checks["description"].setChecked(False)
    qapp.processEvents()
    assert [field.name for field in wizard.selected_fields()] == ["title", "price", "link"]
    assert wizard.preview_table.columnCount() == 3
    assert "First 3 of 4" in wizard.preview_caption.text()

    db_path = tmp_path / "wizard.db"
    wizard.sqlite_path_edit.setText(str(db_path))
    wizard.table_name_edit.setText("demo_products")
    wizard.recipe_name_edit.setText("demo_products")
    assert wizard.dest_combo.currentData() == "sqlite"

    seen_runs: list[dict[str, Any]] = []

    def fake_run_saved_recipe(
        recipe: Recipe,
        *,
        pages: int | None = None,
        mode: str | None = None,
        headed: bool = False,
        on_page: Any = None,
    ) -> tuple[RunStats, Recipe]:
        seen_runs.append({"name": recipe.name, "headed": headed, "pages": pages, "mode": mode})
        if on_page is not None:
            on_page(PageResult(1, recipe.url, 4, 4, 0, 0, 0))
        stats = fake_stats(recipe, inserted=4, updated=0, rows=4)
        updated = recipe.model_copy(update={"last_run_at": utc_now(), "updated_at": utc_now()})
        RecipeStore().save(updated)
        return stats, updated

    monkeypatch.setattr(services, "run_saved_recipe", fake_run_saved_recipe)
    changed: list[bool] = []
    wizard.recipes_changed.connect(lambda: changed.append(True))

    wizard.start_run()
    wait_idle(wizard, qapp)

    assert seen_runs == [{"name": "demo_products", "headed": False, "pages": None, "mode": None}]
    assert services.recipe_exists("demo_products")
    saved = RecipeStore().load("demo_products")
    assert saved.table == "demo_products"
    assert saved.item_selector == "div.product"
    assert [field.name for field in saved.fields] == ["title", "price", "link"]
    assert saved.destination.type == "sqlite"
    assert Path(saved.destination.path or "").resolve() == db_path.resolve()
    assert saved.follow_pagination is False
    assert saved.max_pages == 1
    assert changed
    assert wizard.run_console.isVisible()
    log = wizard.run_console.toPlainText()
    assert "Recipe 'demo_products' saved" in log
    assert "Page 1: 4 found -> 4 new" in log
    assert "Done: 1 page(s) scraped, 4 row(s) found" in log
    assert wizard.run_summary.isVisible()
    assert wizard.run_summary._cards["found"]._value.text() == "4"
    assert wizard.run_summary._cards["new"]._value.text() == "4"
    assert wizard._recipe is not None
    assert wizard._recipe.last_run_at is not None
    assert statuses[-1] == "Finished scraping 'demo_products'"

    exports: list[tuple[str, str, bool]] = []

    def fake_export(recipe: Recipe, fmt: str, output_path: Path, *, include_metadata: bool = False) -> tuple[int, Path]:
        exports.append((recipe.name, fmt, include_metadata))
        output_path.write_text("title,price\nProduct 1,$10\n", encoding="utf-8")
        return 1, output_path

    monkeypatch.setattr(services, "export_recipe", fake_export)
    export_path = tmp_path / "wizard_export.csv"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(export_path), "CSV file (*.csv)")),
    )
    wizard.export_result("csv")
    wait_idle(wizard, qapp)
    assert exports == [("demo_products", "csv", False)]
    assert export_path.is_file()
    assert wizard.run_banner.isVisible()
    assert "Exported 1 row(s)" in wizard.run_banner._text.text()
    assert wizard.run_summary.csv_button.isEnabled()

    def failing_export(recipe: Recipe, fmt: str, output_path: Path, *, include_metadata: bool = False) -> Any:
        raise StorageError("disk full")

    monkeypatch.setattr(services, "export_recipe", failing_export)
    wizard.export_result("json")
    wait_idle(wizard, qapp)
    assert wizard.run_banner.isVisible()
    assert "disk full" in wizard.run_banner._text.text()
    assert wizard.run_summary.json_button.isEnabled()
    assert statuses[-1] == "Export failed"

    wizard.close()
    wizard.deleteLater()
    drain(qapp)


def test_wizard_rejects_bad_url_and_empty_analysis(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def fake_analyze(url: str, *, headed: bool = False) -> PageAnalysis:
        calls.append(url)
        return PageAnalysis(url=url, final_url=url, title="Empty Page", candidates=[], next_page=None)

    monkeypatch.setattr(services, "analyze", fake_analyze)

    wizard = WizardPage()
    wizard.resize(1000, 800)
    wizard.show()
    qapp.processEvents()

    wizard.set_url("ftp://example.com/data")
    wizard.start_analysis()
    qapp.processEvents()
    assert calls == []
    assert wizard.source_banner.isVisible()
    assert "Only http:// and https:// URLs are supported." in wizard.source_banner._text.text()

    wizard.set_url("https://shop.test/empty")
    wizard.start_analysis()
    wait_idle(wizard, qapp)
    assert calls == ["https://shop.test/empty"]
    assert wizard._analysis is None
    assert wizard._group is None
    assert wizard.groups_table.rowCount() == 0
    assert not wizard.details_card.isVisible()
    assert not wizard.run_card.isVisible()
    assert wizard.source_banner.isVisible()
    assert "No repeated item group was found" in wizard.source_banner._text.text()

    wizard.start_run()
    qapp.processEvents()
    assert not wizard.run_banner.isHidden()
    assert "Analyze a page and choose an item group first." in wizard.run_banner._text.text()

    wizard.close()
    wizard.deleteLater()
    drain(qapp)


# ---------------------------------------------------------------------------
# Recipes page
# ---------------------------------------------------------------------------


def test_recipes_page_preview_export_run_and_delete(
    qapp: QApplication,
    tmp_path: Path,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recipe = make_recipe(tmp_path)
    page = RecipesPage()
    page.resize(1200, 800)
    page.show()
    qapp.processEvents()

    statuses: list[str] = []
    page.status_changed.connect(statuses.append)
    page.refresh()
    qapp.processEvents()

    assert page.list_stack.currentIndex() == 0
    assert page.table.rowCount() == 1
    assert page.table.item(0, 0).text() == recipe.name
    assert page.table.item(0, 1).text() == "3"
    assert page.table.item(0, 2).text() == "3"
    assert page.table.item(0, 3).text() != "Never"
    assert page.list_caption.text() == "1 saved recipe(s)"
    assert page.detail_stack.currentIndex() == 1
    assert page._recipe is not None
    assert page._recipe.name == recipe.name
    assert page.name_label.text() == recipe.name
    assert page.url_label.text() == recipe.url
    assert page.meta_values["table"].text() == "demo_products"
    assert "SQLite |" in page.meta_values["destination"].text()
    assert page.meta_values["columns"].text() == "3 column(s)"
    assert "up to 3 page(s)" in page.meta_values["pagination"].text()
    assert "Upsert" in page.meta_values["mode"].text()
    assert page.fields_table.rowCount() == 3
    assert page.fields_table.item(2, 2).text() == "href"
    assert page.tabs.count() == 4
    assert '"name": "demo_products"' in page.json_view.toPlainText()
    assert page.preview_stack.currentIndex() == 1

    page.search_input.setText("nothing_matches")
    assert page.table.isRowHidden(0)
    page.search_input.setText("demo")
    assert not page.table.isRowHidden(0)
    page.search_input.clear()

    page._copy_json()
    qapp.processEvents()
    assert '"demo_products"' in QApplication.clipboard().text()

    page.tabs.setCurrentIndex(2)
    wait_idle(page, qapp)
    assert page.preview_stack.currentIndex() == 0
    assert page.preview_table.rowCount() == 3
    assert page.preview_table.columnCount() == 3
    headers = [
        page.preview_table.horizontalHeaderItem(column).text() for column in range(page.preview_table.columnCount())
    ]
    assert headers == ["title", "price", "link"]
    assert page.preview_table.item(0, 0).text() == "Item A"
    assert page.preview_table.item(2, 1).text() == "$30"
    assert page.preview_caption.text() == "Showing first 3 of 3 row(s)"

    csv_path = tmp_path / "export.csv"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(csv_path), "CSV file (*.csv)")),
    )
    page._export_current("csv")
    wait_idle(page, qapp)
    assert csv_path.is_file()
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    assert csv_text.splitlines()[0] == "title,price,link"
    assert "Item A,$10,https://shop.test/p/1" in csv_text
    assert page.banner.isVisible()
    assert "Exported 3 row(s)" in page.banner._text.text()
    assert page.export_csv_button.isEnabled()
    assert statuses[-1] == "Export complete"

    json_path = tmp_path / "export.json"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(json_path), "JSON file (*.json)")),
    )
    page._export_current("json")
    wait_idle(page, qapp)
    exported = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(exported) == 3
    assert set(exported[0]) == {"title", "price", "link"}
    assert exported[0]["title"] == "Item A"

    page.tabs.setCurrentIndex(0)
    seen: list[tuple[str, int, str, bool]] = []

    def fake_run(
        recipe_arg: Recipe,
        *,
        pages: int | None = None,
        mode: str | None = None,
        headed: bool = False,
        on_page: Any = None,
    ) -> tuple[RunStats, Recipe]:
        seen.append((recipe_arg.name, int(pages or 0), str(mode), headed))
        if on_page is not None:
            on_page(PageResult(1, recipe_arg.url, 3, 0, 3, 0, 0))
        updated = recipe_arg.model_copy(update={"last_run_at": utc_now(), "updated_at": utc_now()})
        RecipeStore().save(updated)
        return fake_stats(recipe_arg, inserted=0, updated=3, rows=3), updated

    monkeypatch.setattr(services, "run_saved_recipe", fake_run)
    changed: list[bool] = []
    page.recipes_changed.connect(lambda: changed.append(True))
    page.pages_spin.setValue(2)
    page._run_current()
    wait_idle(page, qapp)

    assert seen == [("demo_products", 2, "upsert", False)]
    assert changed
    assert page.run_console.isVisible()
    run_log = page.run_console.toPlainText()
    assert "Running 'demo_products' with up to 2 page(s)" in run_log
    assert "Page 1: 3 found -> 0 new, 3 updated" in run_log
    assert "Done: 1 page(s) scraped, 3 row(s) found" in run_log
    assert page.run_summary.isVisible()
    assert page.run_summary._cards["found"]._value.text() == "3"
    assert page.run_summary._cards["updated"]._value.text() == "3"
    assert page._recipe is not None
    assert page._recipe.last_run_at is not None
    assert page.meta_values["last_run"].text() != "Never"
    assert page._preview_dirty is True
    assert statuses[-1] == "Finished scraping 'demo_products'"

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes))
    page._delete_current()
    qapp.processEvents()
    assert services.list_recipes() == []
    assert page._recipe is None
    assert page.list_stack.currentIndex() == 1
    assert page.detail_stack.currentIndex() == 0
    assert page.banner.isVisible()
    assert "deleted" in page.banner._text.text()
    assert statuses[-1] == "Deleted recipe 'demo_products'"

    page.close()
    page.deleteLater()
    drain(qapp)


# ---------------------------------------------------------------------------
# Connection dialog and connections page
# ---------------------------------------------------------------------------


def test_connection_dialog_validation_success_and_errors(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dialog = ConnectionDialog()
    dialog.show()
    qapp.processEvents()
    assert dialog.windowTitle() == "New connection"
    assert dialog.dialect_combo.currentData() == "postgresql"
    assert dialog.port_spin.value() == 5432
    assert dialog.ssl_combo.isEnabled()
    assert dialog.ssl_note.isVisible()

    dialog._save()
    qapp.processEvents()
    assert dialog.banner.isVisible()
    assert "Connection names must" in dialog.banner._text.text()
    assert dialog.saved_config() is None

    fill_connection_dialog(dialog, name="sales_db", host="", database="sales", user="analyst", password="s3cret")
    dialog._save()
    qapp.processEvents()
    assert "Host cannot be empty." in dialog.banner._text.text()

    dialog.dialect_combo.setCurrentIndex(dialog.dialect_combo.findData("mysql"))
    qapp.processEvents()
    assert dialog.port_spin.value() == 3306
    assert not dialog.ssl_combo.isEnabled()
    assert not dialog.ssl_note.isVisible()

    dialog.dialect_combo.setCurrentIndex(dialog.dialect_combo.findData("postgresql"))
    qapp.processEvents()
    assert dialog.port_spin.value() == 5432
    assert dialog.ssl_combo.isEnabled()

    fill_connection_dialog(dialog)
    index = dialog.ssl_combo.findData("require")
    assert index >= 0
    dialog.ssl_combo.setCurrentIndex(index)
    dialog.password_toggle.click()
    assert dialog.password_edit.echoMode() == dialog.password_edit.EchoMode.Normal
    dialog.password_toggle.click()
    assert dialog.password_edit.echoMode() == dialog.password_edit.EchoMode.Password

    recorded: dict[str, Any] = {}

    def fake_save(config: ConnectionConfig, password: str, *, overwrite: bool = False) -> None:
        recorded["config"] = config
        recorded["password"] = password
        recorded["overwrite"] = overwrite

    monkeypatch.setattr(services, "list_connections", lambda: [])
    monkeypatch.setattr(services, "save_connection", fake_save)
    dialog._save()
    wait_idle(dialog, qapp)

    assert dialog.saved_config() is not None
    assert int(dialog.result()) == int(QDialog.DialogCode.Accepted)
    config = dialog.saved_config()
    assert config is not None
    assert config.name == "sales_db"
    assert config.dialect == "postgresql"
    assert config.host == "db.example.com"
    assert config.port == 5432
    assert config.database == "sales"
    assert config.username == "analyst"
    assert config.sslmode == "require"
    assert recorded["password"] == "s3cret"
    assert recorded["overwrite"] is False
    dialog.deleteLater()
    drain(qapp)

    duplicate = ConnectionDialog()
    duplicate.show()
    fill_connection_dialog(duplicate)
    monkeypatch.setattr(services, "list_connections", lambda: [make_connection()])
    duplicate._save()
    qapp.processEvents()
    assert duplicate.banner.isVisible()
    assert "already exists" in duplicate.banner._text.text()
    assert duplicate.saved_config() is None
    assert duplicate.save_button.isEnabled()
    duplicate.close()
    duplicate.deleteLater()

    failure = ConnectionDialog()
    failure.show()
    fill_connection_dialog(failure)
    monkeypatch.setattr(services, "list_connections", lambda: [])

    def failing_save(config: ConnectionConfig, password: str, *, overwrite: bool = False) -> None:
        raise StorageError("Could not connect to postgresql at db.example.com:5432 (test).")

    monkeypatch.setattr(services, "save_connection", failing_save)
    failure._save()
    wait_idle(failure, qapp)
    assert failure.saved_config() is None
    assert failure.banner.isVisible()
    assert "Could not connect to postgresql" in failure.banner._text.text()
    assert failure.save_button.isEnabled()
    assert failure.save_button.text() == "Test & save connection"
    assert not failure.is_busy()
    failure.close()
    failure.deleteLater()
    drain(qapp)


def test_connection_dialog_edit_mode(qapp: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    existing = make_connection()
    dialog = ConnectionDialog(existing=existing)
    dialog.show()
    qapp.processEvents()

    assert dialog.windowTitle() == "Edit connection"
    assert dialog.name_edit.text() == "sales_db"
    assert not dialog.name_edit.isEnabled()
    assert dialog.host_edit.text() == "db.example.com"
    assert dialog.database_edit.text() == "sales"
    assert dialog.user_edit.text() == "analyst"
    assert dialog.password_edit.text() == ""
    assert dialog.ssl_combo.currentData() == "require"
    assert dialog.save_button.text() == "Save changes"

    recorded: dict[str, Any] = {}

    def fake_save(config: ConnectionConfig, password: str, *, overwrite: bool = False) -> None:
        recorded["name"] = config.name
        recorded["password"] = password
        recorded["overwrite"] = overwrite

    monkeypatch.setattr(services, "save_connection", fake_save)
    dialog.password_edit.setText("new-secret")
    dialog._save()
    wait_idle(dialog, qapp)

    assert dialog.saved_config() is not None
    assert dialog.saved_config().name == "sales_db"
    assert recorded == {"name": "sales_db", "password": "new-secret", "overwrite": True}
    dialog.deleteLater()
    drain(qapp)


def test_connections_page_list_test_remove_and_empty(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pg = make_connection()
    mysql = make_connection(name="shop_mysql", dialect="mysql")
    available = [pg, mysql]
    states = {"sales_db": "saved", "shop_mysql": "unknown"}

    monkeypatch.setattr(services, "list_connections", lambda: list(available))
    monkeypatch.setattr(services, "connection_password_state", lambda name: states.get(name, "missing"))

    page = ConnectionsPage()
    page.resize(1100, 700)
    page.show()
    statuses: list[str] = []
    page.status_changed.connect(statuses.append)
    changed: list[bool] = []
    page.connections_changed.connect(lambda: changed.append(True))

    page.refresh()
    qapp.processEvents()
    assert page.stack.currentIndex() == 0
    assert page.table.rowCount() == 2
    assert page.table.columnCount() == 6
    assert page.selected_name() == "sales_db"
    assert page.table.item(0, 1).text() == "PostgreSQL"
    assert page.table.item(0, 2).text() == "db.example.com:5432"
    assert page.table.item(0, 3).text() == "sales"
    assert page.table.item(0, 4).text() == "analyst"
    assert page.table.item(0, 5).text() == "saved"
    assert page.table.item(1, 1).text() == "MySQL"
    assert page.table.item(1, 5).text() == "unknown"
    assert page.edit_button.isEnabled()
    assert page.test_button.isEnabled()
    assert page.remove_button.isEnabled()

    tested: list[str] = []
    monkeypatch.setattr(services, "test_saved_connection", lambda name: tested.append(name))
    page._test()
    wait_idle(page, qapp)
    assert tested == ["sales_db"]
    assert page.banner.isVisible()
    assert "Connection 'sales_db' is working." in page.banner._text.text()
    assert page.test_button.isEnabled()
    assert statuses[-1] == "Connection 'sales_db' is working"

    def failing_test(name: str) -> None:
        raise StorageError("Could not connect to postgresql at db.example.com:5432 (test).")

    monkeypatch.setattr(services, "test_saved_connection", failing_test)
    page._test()
    wait_idle(page, qapp)
    assert page.banner.isVisible()
    assert "Could not connect to postgresql" in page.banner._text.text()
    assert page.test_button.isEnabled()
    assert statuses[-1] == "Connection test failed"

    removed: list[str] = []

    def fake_remove(name: str) -> None:
        removed.append(name)
        available[:] = [config for config in available if config.name != name]

    monkeypatch.setattr(services, "remove_connection", fake_remove)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes))
    page._remove()
    qapp.processEvents()
    assert removed == ["sales_db"]
    assert page.table.rowCount() == 1
    assert page.selected_name() == "shop_mysql"
    assert page.banner.isVisible()
    assert "Connection 'sales_db' was removed." in page.banner._text.text()
    assert changed
    assert statuses[-1] == "Removed connection 'sales_db'"

    available.clear()
    page.refresh()
    qapp.processEvents()
    assert page.stack.currentIndex() == 1
    assert page.table.rowCount() == 0
    assert page.selected_config() is None
    assert not page.edit_button.isEnabled()
    assert not page.test_button.isEnabled()
    assert not page.remove_button.isEnabled()
    assert page.add_button.isEnabled()

    page.close()
    page.deleteLater()
    drain(qapp)


# ---------------------------------------------------------------------------
# GUI service helpers
# ---------------------------------------------------------------------------


def test_services_helpers_for_preview_labels_and_recipes(
    tmp_path: Path,
    isolated_home: Path,
) -> None:
    recipe = make_recipe(tmp_path, name="service_demo", with_rows=False)
    assert services.recipe_exists("service_demo")
    assert not services.recipe_exists("missing_recipe")
    assert [item.name for item in services.list_recipes()] == ["service_demo"]
    assert services.load_recipe("service_demo").url == recipe.url
    assert services.app_data_folder() == isolated_home
    assert services.sqlite_default_path().endswith("scrapepilot.db")
    assert "SQLite |" in services.destination_label(recipe)

    preview = services.read_recipe_rows(recipe)
    assert preview.columns == []
    assert preview.rows == []
    assert preview.total == 0

    connections_file().write_text(
        json.dumps({"connections": [make_connection().model_dump(mode="json")]}),
        encoding="utf-8",
    )
    server_recipe = recipe.model_copy(update={"destination": Destination(type="connection", name="sales_db")})
    assert services.destination_label(server_recipe) == "Postgresql | analyst@db.example.com:5432/sales"
    assert [config.name for config in services.list_connections()] == ["sales_db"]

    services.delete_recipe("service_demo")
    assert not services.recipe_exists("service_demo")
    assert services.list_recipes() == []


def test_cli_exposes_version_constant_and_gui_metadata() -> None:
    assert __version__ == "0.1.0"
    gui_icon = icon("file-text", "#4F46E5", 16)
    assert not gui_icon.isNull()
