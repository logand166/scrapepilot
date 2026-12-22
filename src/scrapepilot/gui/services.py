"""Backend operations used by the GUI, kept separate from the widgets for easy testing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import MetaData, Table, func, inspect, select

from ..config import app_dir, default_db_path, utc_now
from ..connections import (
    ConnectionConfig,
    ConnectionStore,
    destination_label_for,
    resolve_destination,
    safe_db_error,
    test_connection,
)
from ..engine.analyzer import analyze_url
from ..errors import ScrapePilotError, StorageError
from ..models import PageAnalysis, Recipe, RunStats
from ..recipes import RecipeStore
from ..runner import PageCallback, run_recipe
from ..storage import export_table


@dataclass(frozen=True)
class TablePreview:
    """A small page of rows read from a recipe's table for display in the GUI."""

    columns: list[str]
    rows: list[list[str]]
    total: int


def analyze(url: str, *, headed: bool = False) -> PageAnalysis:
    return analyze_url(url, headed=headed)


def run_saved_recipe(
    recipe: Recipe,
    *,
    pages: int | None = None,
    mode: str | None = None,
    headed: bool = False,
    on_page: PageCallback | None = None,
) -> tuple[RunStats, Recipe]:
    """Run a recipe, then persist its last-run timestamps. Returns (stats, updated_recipe)."""
    stats = run_recipe(
        recipe,
        connection_store=ConnectionStore(),
        pages=pages,
        mode=mode,
        headed=headed,
        on_page=on_page,
    )
    updated = recipe.model_copy(update={"last_run_at": utc_now(), "updated_at": utc_now()})
    RecipeStore().save(updated)
    return stats, updated


def save_recipe(recipe: Recipe) -> Path:
    return RecipeStore().save(recipe)


def list_recipes() -> list[Recipe]:
    return RecipeStore().list_recipes()


def load_recipe(name: str) -> Recipe:
    return RecipeStore().load(name)


def recipe_exists(name: str) -> bool:
    return RecipeStore().exists(name)


def delete_recipe(name: str) -> None:
    RecipeStore().delete(name)


def export_recipe(
    recipe: Recipe,
    fmt: str,
    output_path: Path,
    *,
    include_metadata: bool = False,
) -> tuple[int, Path]:
    destination = resolve_destination(recipe.destination, ConnectionStore())
    try:
        return export_table(
            destination.engine,
            recipe.table,
            fmt,
            output_path,
            include_metadata=include_metadata,
        )
    finally:
        destination.engine.dispose()


def read_recipe_rows(recipe: Recipe, limit: int = 100) -> TablePreview:
    """Read up to ``limit`` rows from the recipe's table without failing when it is empty."""
    destination = resolve_destination(recipe.destination, ConnectionStore())
    engine = destination.engine
    try:
        if not inspect(engine).has_table(recipe.table):
            return TablePreview(columns=[], rows=[], total=0)
        metadata = MetaData()
        table = Table(recipe.table, metadata, autoload_with=engine)
        columns = [column for column in table.columns if not column.name.startswith("_")]
        if not columns:
            columns = list(table.columns)
        with engine.connect() as conn:
            total = int(conn.execute(select(func.count()).select_from(table)).scalar_one())
            result = conn.execute(select(*columns).limit(limit))
            rows = [["" if value is None else str(value) for value in row] for row in result.all()]
        return TablePreview(columns=[column.name for column in columns], rows=rows, total=total)
    except ScrapePilotError:
        raise
    except Exception as exc:
        raise StorageError(f"Could not read table '{recipe.table}': {safe_db_error(exc)}") from exc
    finally:
        engine.dispose()


def destination_label(recipe: Recipe) -> str:
    try:
        return destination_label_for(recipe.destination, ConnectionStore())
    except Exception:
        if recipe.destination.type == "sqlite":
            return f"SQLite | {recipe.destination.path}"
        return f"Connection | {recipe.destination.name}"


def list_connections() -> list[ConnectionConfig]:
    return ConnectionStore().list_connections()


def connection_password_state(name: str) -> str:
    try:
        return "saved" if ConnectionStore().get_password(name) is not None else "missing"
    except ScrapePilotError:
        return "unknown"


def save_connection(config: ConnectionConfig, password: str, *, overwrite: bool = False) -> None:
    ConnectionStore().add(config, password, overwrite=overwrite)


def test_saved_connection(name: str) -> None:
    store = ConnectionStore()
    config = store.get(name)
    password = store.get_password(config.name)
    if password is None:
        raise StorageError(
            f"The password for connection '{name}' is missing from Windows Credential Manager. "
            "Save the connection again to store it."
        )
    test_connection(config, password)


def remove_connection(name: str) -> None:
    ConnectionStore().remove(name)


def sqlite_default_path() -> str:
    return str(default_db_path())


def app_data_folder() -> Path:
    return app_dir()
