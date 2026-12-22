"""ScrapePilot command line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich import box
from rich.table import Table
from rich.text import Text

from . import __version__, prompts
from .config import (
    MAX_PAGES_LIMIT,
    configure_logging,
    make_console_streams_safe,
    timestamp_slug,
    utc_now,
)
from .connections import (
    DEFAULT_PORTS,
    ConnectionConfig,
    ConnectionStore,
    resolve_destination,
    test_connection,
    validate_connection_name,
)
from .errors import InvalidInputError, StorageError
from .models import RunStats
from .recipes import RecipeStore
from .runner import PageResult, run_recipe
from .storage import export_table
from .ui import (
    console,
    error_boundary,
    print_next_steps,
    print_run_summary,
    truncate,
)
from .wizard import run_new_wizard

app = typer.Typer(
    name="scrapepilot",
    help=(
        "A friendly web scraping CLI for Windows. Turn a public listing page into rows in "
        "SQLite, PostgreSQL, or MySQL - no selectors required."
    ),
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
    rich_markup_mode="rich",
)
recipes_app = typer.Typer(
    help="List, inspect, and delete saved recipes.",
    no_args_is_help=True,
    add_completion=False,
)
connections_app = typer.Typer(
    help="Manage saved PostgreSQL/MySQL connections. Passwords go to Windows Credential Manager.",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(recipes_app, name="recipes")
app.add_typer(connections_app, name="connections")


def _print_page_result(result: PageResult) -> None:
    console.print(
        Text(f"  Page {result.page_number}: ", style="bold")
        + Text(
            f"{result.rows_found} found -> {result.inserted} new, {result.updated} updated, "
            f"{result.skipped_existing} already there, {result.duplicates_in_run} duplicate(s) skipped"
        )
    )


# ---------------------------------------------------------------------------
# Core commands
# ---------------------------------------------------------------------------


@app.command()
def new(
    url: Annotated[str, typer.Argument(help="Public page URL to analyze and scrape.")],
    headed: Annotated[bool, typer.Option("--headed", help="Show the browser window while working.")] = False,
) -> None:
    """Create a new scraping recipe with a guided wizard, then run it."""
    exit_code = 0
    with error_boundary():
        stats = run_new_wizard(url, headed=headed)
        exit_code = 1 if stats.errors else 0
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command()
def run(
    name: Annotated[str, typer.Argument(help="Name of a saved recipe.")],
    pages: Annotated[
        int | None,
        typer.Option("--pages", "-p", min=1, max=MAX_PAGES_LIMIT, help="Override the maximum number of pages."),
    ] = None,
    mode: Annotated[
        str | None,
        typer.Option("--mode", help="'upsert' updates existing rows; 'append' keeps existing rows unchanged."),
    ] = None,
    headed: Annotated[bool, typer.Option("--headed", help="Show the browser window while working.")] = False,
) -> None:
    """Run a saved recipe again and save fresh data to its configured database."""
    exit_code = 0
    with error_boundary():
        store = RecipeStore()
        connections = ConnectionStore()
        recipe = store.load(name)
        if mode is not None:
            mode = mode.lower()
            if mode not in {"upsert", "append"}:
                raise InvalidInputError("--mode must be either 'upsert' or 'append'.")

        console.rule(Text(f"ScrapePilot - Running '{recipe.name}'", style="bold cyan"))
        console.print(Text(recipe.url, style="dim"))
        console.print()
        stats: RunStats = run_recipe(
            recipe,
            connection_store=connections,
            pages=pages,
            mode=mode,
            headed=headed,
            on_page=_print_page_result,
        )
        recipe = recipe.model_copy(update={"last_run_at": utc_now(), "updated_at": utc_now()})
        store.save(recipe)
        print_run_summary(stats)
        print_next_steps(recipe.name)
        exit_code = 1 if stats.errors else 0
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command()
def export(
    name: Annotated[str, typer.Argument(help="Recipe whose database table should be exported.")],
    fmt: Annotated[str, typer.Option("--format", "-f", help="Export format: csv or json.")] = "csv",
    output: Annotated[
        str | None,
        typer.Option("--output", "-o", help="Output file path. Defaults to .\\exports\\<recipe>_<time>.<format>."),
    ] = None,
    include_metadata: Annotated[
        bool,
        typer.Option("--include-metadata", help="Also include internal columns such as _row_key and _scraped_at."),
    ] = False,
) -> None:
    """Export a recipe's table to CSV (UTF-8 for Excel) or JSON."""
    with error_boundary():
        fmt = fmt.lower().strip()
        if fmt not in {"csv", "json"}:
            raise InvalidInputError("--format must be 'csv' or 'json'.")
        recipe = RecipeStore().load(name)
        if output:
            output_path = Path(output).expanduser()
            if not output_path.is_absolute():
                output_path = Path.cwd() / output_path
            output_path = output_path.resolve()
        else:
            output_path = (Path.cwd() / "exports" / f"{recipe.name}_{timestamp_slug()}.{fmt}").resolve()

        destination = resolve_destination(recipe.destination, ConnectionStore())
        try:
            count, written_path = export_table(
                destination.engine,
                recipe.table,
                fmt,
                output_path,
                include_metadata=include_metadata,
            )
        finally:
            destination.engine.dispose()

        console.print()
        console.print(Text("Export complete.", style="bold green"))
        console.print(Text("Rows exported: ", style="bold") + Text(str(count)))
        console.print(Text("File: ", style="bold") + Text(str(written_path)))
        if not include_metadata:
            console.print(
                Text(
                    "Internal columns starting with '_' were excluded. Use --include-metadata to keep them.",
                    style="dim",
                )
            )


@app.command()
def gui() -> None:
    """Open the ScrapePilot desktop app (visual wizard, recipes, connections, and data preview)."""
    exit_code = 0
    with error_boundary():
        try:
            from .gui.app import main as gui_main
        except ImportError as exc:
            raise InvalidInputError(
                "The desktop app needs PySide6. Reinstall ScrapePilot with:\n"
                "  .venv\\Scripts\\python.exe -m pip install -e ."
            ) from exc
        exit_code = gui_main()
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command()
def version() -> None:
    """Show the ScrapePilot version."""
    console.print(Text(f"ScrapePilot {__version__}"))


# ---------------------------------------------------------------------------
# Recipes
# ---------------------------------------------------------------------------


@recipes_app.command("list")
def recipes_list() -> None:
    """List saved recipes."""
    recipes = RecipeStore().list_recipes()
    if not recipes:
        console.print("No recipes yet. Create one with: .\\scrapepilot.cmd new <url>")
        return
    table = Table(header_style="bold cyan", box=box.SIMPLE, pad_edge=False)
    table.add_column("Name", style="bold", no_wrap=True)
    table.add_column("Page")
    table.add_column("Fields", justify="right")
    table.add_column("Table", no_wrap=True)
    table.add_column("Pages", justify="right")
    table.add_column("Last run", no_wrap=True)
    for recipe in recipes:
        table.add_row(
            Text(recipe.name),
            Text(truncate(recipe.url, 45)),
            Text(str(len(recipe.fields))),
            Text(recipe.table),
            Text(str(recipe.max_pages if recipe.follow_pagination else 1)),
            Text(recipe.last_run_at or "never"),
        )
    console.print(table)
    console.print(Text("Inspect one with: .\\scrapepilot.cmd recipes show <name>", style="dim"))


@recipes_app.command("show")
def recipes_show(name: Annotated[str, typer.Argument(help="Recipe name.")]) -> None:
    """Show the full JSON definition of a recipe."""
    with error_boundary():
        recipe = RecipeStore().load(name)
        console.print_json(data=json.loads(recipe.model_dump_json()))


@recipes_app.command("delete")
def recipes_delete(
    name: Annotated[str, typer.Argument(help="Recipe name.")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Delete without asking for confirmation.")] = False,
) -> None:
    """Delete a saved recipe. The database table and its rows are kept."""
    with error_boundary():
        store = RecipeStore()
        recipe = store.load(name)
        console.print(
            Text("This deletes only the recipe file; rows already saved in ", style="dim")
            + Text(f"'{recipe.table}'", style="bold")
            + Text(" stay in the database.", style="dim")
        )
        if not yes and not prompts.confirm(f"Delete recipe '{recipe.name}'?", default=False):
            console.print("Not deleted.")
            return
        store.delete(recipe.name)
        console.print(Text(f"Recipe '{recipe.name}' deleted.", style="bold green"))


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------


def _normalize_dialect(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value in {"postgresql", "postgres", "pg"}:
        return "postgresql"
    if value in {"mysql", "mariadb"}:
        return "mysql"
    raise InvalidInputError("--type must be 'postgresql' or 'mysql'.")


@connections_app.command("add")
def connections_add(
    name: Annotated[str, typer.Option("--name", "-n", help="Short name used in recipes, e.g. 'sales_db'.")],
    dialect: Annotated[str, typer.Option("--type", "-t", help="Database type: postgresql or mysql.")],
    host: Annotated[str, typer.Option("--host", help="Server hostname or IP address.")],
    database: Annotated[str, typer.Option("--database", "-d", help="Database name.")],
    username: Annotated[str, typer.Option("--user", "-u", help="Database username.")],
    port: Annotated[
        int | None,
        typer.Option("--port", help="Server port (defaults: PostgreSQL 5432, MySQL 3306)."),
    ] = None,
    sslmode: Annotated[
        str | None,
        typer.Option("--sslmode", help="PostgreSQL only: disable, prefer, require, verify-ca, or verify-full."),
    ] = None,
    overwrite: Annotated[bool, typer.Option("--overwrite", help="Replace a connection with the same name.")] = False,
) -> None:
    """Save and test a PostgreSQL or MySQL connection (password is asked securely and never shown)."""
    with error_boundary():
        db_type = _normalize_dialect(dialect)
        conn_name = validate_connection_name(name)
        store = ConnectionStore()
        exists = any(item.name == conn_name for item in store.list_connections())
        if exists and not overwrite:
            raise InvalidInputError(f"Connection '{conn_name}' already exists. Add --overwrite to replace it.")
        clean_host = host.strip()
        clean_database = database.strip()
        clean_username = username.strip()
        if not clean_host:
            raise InvalidInputError("--host cannot be empty.")
        if not clean_database:
            raise InvalidInputError("--database cannot be empty.")
        if not clean_username:
            raise InvalidInputError("--user cannot be empty.")
        if port is not None and not (1 <= port <= 65535):
            raise InvalidInputError("--port must be between 1 and 65535.")
        if sslmode is not None:
            clean_ssl = sslmode.strip().lower()
            if db_type != "postgresql":
                raise InvalidInputError("--sslmode is only supported for PostgreSQL connections.")
            if clean_ssl not in {"disable", "prefer", "require", "verify-ca", "verify-full"}:
                raise InvalidInputError("--sslmode must be disable, prefer, require, verify-ca, or verify-full.")
        else:
            clean_ssl = None

        config = ConnectionConfig(
            name=conn_name,
            dialect=db_type,
            host=clean_host,
            port=port or DEFAULT_PORTS[db_type],
            database=clean_database,
            username=clean_username,
            sslmode=clean_ssl if db_type == "postgresql" else None,
        )

        def non_empty_password(value: str) -> bool | str:
            return True if value else "Password cannot be empty."

        password = prompts.ask_password("Password (stored in Windows Credential Manager)", validate=non_empty_password)
        with console.status("Testing the connection and saving credentials...", spinner="dots"):
            store.add(config, password, overwrite=overwrite)
        console.print(
            Text("Connection saved: ", style="bold green")
            + Text(
                f"{config.name} ({config.dialect}://{config.username}@{config.host}:{config.port}/{config.database})"
            )
        )
        console.print(Text("Use it from 'new' or update a recipe's destination in its JSON file.", style="dim"))


@connections_app.command("list")
def connections_list() -> None:
    """List saved database connections (passwords are never displayed)."""
    with error_boundary():
        store = ConnectionStore()
        configs = store.list_connections()
        if not configs:
            console.print("No saved connections yet. Add one with: .\\scrapepilot.cmd connections add --help")
            return
        table = Table(header_style="bold cyan", box=box.SIMPLE, pad_edge=False)
        table.add_column("Name", style="bold", no_wrap=True)
        table.add_column("Type", no_wrap=True)
        table.add_column("Host", no_wrap=True)
        table.add_column("Port", justify="right")
        table.add_column("Database")
        table.add_column("User")
        table.add_column("Password")
        for config in configs:
            try:
                has_password = store.get_password(config.name) is not None
                password_state = "saved" if has_password else "missing"
            except StorageError:
                password_state = "unknown"
            table.add_row(
                Text(config.name),
                Text(config.dialect),
                Text(config.host),
                Text(str(config.port)),
                Text(config.database),
                Text(config.username),
                Text(password_state, style="green" if password_state == "saved" else "yellow"),
            )
        console.print(table)


@connections_app.command("test")
def connections_test(name: Annotated[str, typer.Argument(help="Saved connection name.")]) -> None:
    """Test a saved connection using its stored password."""
    with error_boundary():
        store = ConnectionStore()
        config = store.get(name)
        password = store.get_password(config.name)
        if password is None:
            raise StorageError(f"The password for connection '{config.name}' is missing. Re-add it with --overwrite.")
        with console.status(f"Testing '{config.name}'...", spinner="dots"):
            test_connection(config, password)
        console.print(Text(f"Connection '{config.name}' is working.", style="bold green"))


@connections_app.command("remove")
def connections_remove(
    name: Annotated[str, typer.Argument(help="Saved connection name.")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Remove without asking for confirmation.")] = False,
) -> None:
    """Remove a saved connection and its password. Existing database tables are untouched."""
    with error_boundary():
        store = ConnectionStore()
        config = store.get(name)
        if not yes and not prompts.confirm(f"Remove connection '{config.name}' and its saved password?", default=False):
            console.print("Not removed.")
            return
        store.remove(config.name)
        console.print(Text(f"Connection '{config.name}' removed.", style="bold green"))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    make_console_streams_safe()
    configure_logging()
    app()


if __name__ == "__main__":
    main()
