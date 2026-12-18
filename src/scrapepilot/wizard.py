"""The interactive `scrapepilot new <url>` wizard."""

from __future__ import annotations

from pathlib import Path

from questionary import Choice
from rich.text import Text
from sqlalchemy import text

from . import prompts
from .config import DEFAULT_MAX_PAGES, MAX_PAGES_LIMIT, default_db_path, utc_now
from .connections import ConnectionStore, resolve_destination, safe_db_error
from .engine.analyzer import analyze_url
from .errors import StorageError
from .models import (
    Destination,
    FieldSpec,
    Recipe,
    RunStats,
    default_table_name,
    normalize_identifier,
    normalize_recipe_name,
    resolve_url,
)
from .recipes import RecipeStore
from .runner import PageResult, run_recipe
from .ui import (
    console,
    print_analysis,
    print_next_steps,
    print_preview,
    print_run_summary,
)


def _resolve_sqlite_path(raw: str) -> Path:
    value = (raw or "").strip().strip('"').strip("'")
    if not value:
        value = str(default_db_path())
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _check_destination(destination: Destination, connections: ConnectionStore) -> None:
    info = resolve_destination(destination, connections)
    try:
        with info.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # SQLAlchemy errors are wrapped into a safe message
        raise StorageError(f"Could not connect to the selected database: {safe_db_error(exc)}") from exc
    finally:
        info.engine.dispose()


def _choose_fields(group_fields: list[FieldSpec]) -> list[FieldSpec]:
    if len(group_fields) == 1:
        return group_fields
    if prompts.confirm(f"Use all {len(group_fields)} detected fields?", default=True):
        return group_fields

    choices = [
        Choice(title=f"{field.name}  [type: {field.type}]", value=field.name, checked=True) for field in group_fields
    ]
    while True:
        selected = prompts.checkbox("Select the columns to keep (space toggles, enter confirms)", choices)
        if selected:
            chosen = set(selected)
            return [field for field in group_fields if field.name in chosen]
        console.print("  Select at least one column.")


def _choose_destination(connections: ConnectionStore) -> tuple[Destination, Path | None]:
    saved = connections.list_connections()
    choices = [Choice(title="SQLite - local file, no setup needed (default)", value="sqlite")]
    for config in saved:
        title = (
            f"{config.dialect.capitalize()} - '{config.name}' "
            f"({config.username}@{config.host}:{config.port}/{config.database})"
        )
        choices.append(Choice(title=title, value=f"conn:{config.name}"))
    if not saved:
        console.print(
            "  No server connections saved yet. Add one anytime with: .\\scrapepilot.cmd connections add --help"
        )

    answer = prompts.select("Where should the data be saved?", choices, default="sqlite")
    if answer != "sqlite":
        name = answer.split(":", 1)[1]
        return Destination(type="connection", name=name), None

    default_path = str(default_db_path())
    raw_path = prompts.ask_text("SQLite database file", default=default_path)
    path = _resolve_sqlite_path(raw_path)
    return Destination(type="sqlite", path=str(path)), path


def _choose_recipe_name(recipes: RecipeStore, default_name: str) -> str:
    while True:
        raw = prompts.ask_text("Recipe name (used to rerun this scrape later)", default=default_name)
        name = normalize_recipe_name(raw or default_name, fallback=default_name)
        if raw.strip() and raw.strip().lower() != name:
            console.print(f"  Using recipe name: {name}")
        if not recipes.exists(name):
            return name
        if prompts.confirm(f"Recipe '{name}' already exists. Overwrite it?", default=False):
            return name


def run_new_wizard(url: str, *, headed: bool = False) -> RunStats:
    """Guide the user from a URL to rows stored in a database. Returns the run summary."""
    url = resolve_url(url)
    recipes = RecipeStore()
    connections = ConnectionStore()

    console.rule(Text("ScrapePilot - New scraping project", style="bold cyan"))
    console.print(Text(f"URL: {url}", style="dim"))
    console.print()

    with console.status("Opening the page and looking for repeated items...", spinner="dots"):
        analysis = analyze_url(url, headed=headed)
    print_analysis(analysis)

    group_choices = [
        Choice(
            title=f"{group.rank}. {group.count} items  |  fields: {', '.join(field.name for field in group.fields)}",
            value=str(group.rank),
        )
        for group in analysis.candidates
    ]
    default_rank = str(analysis.candidates[0].rank)
    selected_rank = prompts.select("Which group do you want to scrape?", group_choices, default=default_rank)
    group = next(candidate for candidate in analysis.candidates if str(candidate.rank) == selected_rank)

    console.print()
    print_preview(
        group.sample_rows[:3],
        [field.name for field in group.fields],
        f"Preview - first {min(3, len(group.sample_rows))} of {group.count} item(s)",
    )

    fields = _choose_fields(group.fields)
    if len(fields) != len(group.fields):
        print_preview(
            [{field.name: row.get(field.name, "") for field in fields} for row in group.sample_rows[:3]],
            [field.name for field in fields],
            "Preview with the selected columns",
        )

    follow_pagination = False
    max_pages = 1
    next_page = analysis.next_page
    if next_page is not None:
        console.print()
        console.print(
            Text("Pagination: ", style="bold")
            + Text(f"found a likely Next link ({next_page.reason}) -> {next_page.href}")
        )
        if prompts.confirm("Follow pagination to the next pages?", default=True):
            max_pages = prompts.ask_int(
                "Maximum number of pages to scrape",
                default=DEFAULT_MAX_PAGES,
                minimum=1,
                maximum=MAX_PAGES_LIMIT,
            )
            follow_pagination = max_pages > 1
    else:
        console.print(Text("Pagination: no Next link was detected on the first page. Only this page will be used."))

    console.print()
    destination, sqlite_path = _choose_destination(connections)

    suggested_table = default_table_name(analysis.final_url or url)
    raw_table = prompts.ask_text("Database table name", default=suggested_table)
    table = normalize_identifier(raw_table or suggested_table, fallback=suggested_table, max_len=40)
    if raw_table.strip().lower() != table:
        console.print(f"  Using table name: {table}")

    recipe_name = _choose_recipe_name(recipes, table)

    with console.status("Checking the destination...", spinner="dots"):
        _check_destination(destination, connections)

    now = utc_now()
    recipe = Recipe(
        name=recipe_name,
        title=analysis.title,
        url=url,
        item_selector=group.item_selector,
        fields=fields,
        follow_pagination=follow_pagination,
        max_pages=max_pages,
        table=table,
        destination=destination,
        mode="upsert",
        created_at=now,
        updated_at=now,
    )
    recipes.save(recipe)

    if sqlite_path is not None:
        where = f"SQLite file: {sqlite_path}"
    else:
        where = f"saved connection '{destination.name}'"
    console.print()
    console.rule(Text("Scraping", style="bold cyan"))
    console.print(Text(f"Recipe '{recipe.name}' saved. Saving rows to {where}, table '{table}'."))
    console.print()

    def on_page(result: PageResult) -> None:
        console.print(
            Text(f"  Page {result.page_number}: ", style="bold")
            + Text(
                f"{result.rows_found} found -> {result.inserted} new, {result.updated} updated, "
                f"{result.skipped_existing} already there, {result.duplicates_in_run} duplicate(s) skipped"
            )
        )

    stats = run_recipe(recipe, connection_store=connections, headed=headed, on_page=on_page)
    recipe = recipe.model_copy(update={"last_run_at": utc_now(), "updated_at": utc_now()})
    recipes.save(recipe)
    print_run_summary(stats)
    print_next_steps(recipe.name, include_new_hint=True)
    return stats
