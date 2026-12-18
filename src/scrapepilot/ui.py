"""Terminal rendering helpers. All scraped/user text is wrapped in Text to avoid Rich markup issues."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import typer
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .config import log_file
from .errors import ScrapePilotError
from .models import CandidateGroup, PageAnalysis, RunStats

logger = logging.getLogger("scrapepilot")
console = Console(highlight=False)


def truncate(value: str, limit: int = 60) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 3)].rstrip() + "..."


def print_analysis(analysis: PageAnalysis) -> None:
    console.print()
    console.print(Text("Page: ", style="bold") + Text(analysis.title or "(untitled page)"))
    shown_url = analysis.final_url or analysis.url
    console.print(Text(shown_url, style="dim"))
    if analysis.final_url and analysis.final_url != analysis.url:
        console.print(Text(f"Redirected from: {analysis.url}", style="dim"))

    table = Table(
        title="Repeated item groups found",
        title_justify="left",
        title_style="bold",
        header_style="bold cyan",
        box=box.SIMPLE,
        pad_edge=False,
    )
    table.add_column("#", justify="right", style="bold", no_wrap=True)
    table.add_column("Items", justify="right", no_wrap=True)
    table.add_column("Detected fields")
    table.add_column("Example item")
    for group in analysis.candidates:
        field_names = ", ".join(field.name for field in group.fields)
        table.add_row(
            str(group.rank),
            str(group.count),
            Text(field_names),
            Text(truncate(group.sample_title, 70) or "(no text)"),
        )
    console.print(table)


def print_preview(rows: list[dict[str, str]], field_names: list[str], title: str) -> None:
    """Show the first few extracted items in a compact, width-aware preview.

    Long values are shortened in this preview only; the database still receives the full values.
    """
    if not rows or not field_names:
        return
    shortened = False

    def cell(value: str, limit: int) -> Text:
        nonlocal shortened
        text = str(value or "")
        shown = truncate(text, limit)
        if shown != text:
            shortened = True
        if not text:
            return Text("-", style="dim")
        return Text(shown)

    horizontal = len(field_names) <= 4 and (len(field_names) <= 3 or console.width >= 110)
    table = Table(
        title=title,
        title_justify="left",
        title_style="bold",
        header_style="bold cyan",
        box=box.SIMPLE,
        pad_edge=False,
    )
    if horizontal:
        per_column = max(18, (max(60, console.width) - 10) // len(field_names) - 3)
        table.add_column("#", justify="right", style="dim", no_wrap=True)
        for name in field_names:
            table.add_column(name, no_wrap=True)
        for index, row in enumerate(rows, start=1):
            table.add_row(
                str(index),
                *[cell(str(row.get(name, "") or ""), per_column) for name in field_names],
            )
    else:
        value_width = max(30, console.width - 26)
        table.add_column("#", justify="right", style="dim", no_wrap=True)
        table.add_column("Field", style="bold", no_wrap=True)
        table.add_column("Value", no_wrap=True)
        for index, row in enumerate(rows, start=1):
            for position, name in enumerate(field_names):
                table.add_row(
                    str(index) if position == 0 else "",
                    Text(name),
                    cell(str(row.get(name, "") or ""), value_width),
                )
            if index < len(rows) and hasattr(table, "add_section"):
                table.add_section()
    console.print(table)
    if shortened:
        console.print(Text("Long values are shortened in this preview only; full values are saved.", style="dim"))


def print_run_summary(stats: RunStats) -> None:
    console.print()
    if stats.ok:
        console.print(Text("Done.", style="bold green"))
    else:
        console.print(Text("Finished with warnings.", style="bold yellow"))

    table = Table(show_header=False, box=box.SIMPLE, pad_edge=False)
    table.add_column("Label", style="bold", no_wrap=True)
    table.add_column("Value", overflow="fold")

    table.add_row("Recipe", Text(stats.recipe))
    table.add_row("Saved to", Text(stats.destination_label))
    table.add_row("Table", Text(stats.table))
    table.add_row("Mode", Text(stats.mode))
    table.add_row("Pages scraped", Text(f"{stats.pages_succeeded} of {stats.pages_attempted}"))
    table.add_row("Rows found", Text(str(stats.rows_extracted)))
    table.add_row("New rows", Text(str(stats.inserted), style="green"))
    table.add_row("Updated rows", Text(str(stats.updated), style="cyan"))
    table.add_row("Already there (kept)", Text(str(stats.skipped_existing)))
    table.add_row("Duplicates skipped", Text(str(stats.duplicates_in_run)))
    table.add_row("Time", Text(f"{stats.duration_seconds:.1f}s"))
    console.print(table)

    if stats.errors:
        console.print(Text("Warnings", style="bold yellow"))
        for error in stats.errors:
            console.print(Text(f"  - {error}", style="yellow"))
    if stats.next_url and stats.ok:
        console.print(Text(f"More pages are available (not scraped): {stats.next_url}", style="dim"))


def print_next_steps(recipe_name: str, *, include_new_hint: bool = False) -> None:
    console.print()
    console.print(Text("Useful commands", style="bold"))
    console.print(Text(f"  .\\scrapepilot.cmd run {recipe_name}"))
    console.print(Text(f"  .\\scrapepilot.cmd run {recipe_name} --pages 5 --headed"))
    console.print(Text(f"  .\\scrapepilot.cmd export {recipe_name} --format csv"))
    console.print(Text(f"  .\\scrapepilot.cmd recipes show {recipe_name}"))
    if include_new_hint:
        console.print(Text("  .\\scrapepilot.cmd new <url>", style="dim"))


def print_fields(group: CandidateGroup) -> None:
    for field in group.fields:
        sample = ""
        if group.sample_rows:
            sample = str(group.sample_rows[0].get(field.name, "") or "")
        console.print(Text(f"  - {field.name}", style="bold") + Text(f": {truncate(sample, 80)}", style="dim"))


@contextmanager
def error_boundary() -> Iterator[None]:
    """Convert expected failures (and unexpected ones) into friendly CLI output."""
    try:
        yield
    except typer.Exit:
        raise
    except ScrapePilotError as exc:
        console.print()
        console.print(Text("Error: ", style="bold red") + Text(str(exc)))
        raise typer.Exit(code=1) from None
    except (KeyboardInterrupt, EOFError):
        console.print()
        console.print(Text("Cancelled.", style="yellow"))
        raise typer.Exit(code=130) from None
    except Exception as exc:  # noqa: BLE001 - last-resort guard for a friendly CLI
        logger.exception("Unexpected error")
        console.print()
        console.print(Text("Unexpected error: ", style="bold red") + Text(str(exc)))
        console.print(Text(f"Technical details were written to: {log_file()}", style="dim"))
        raise typer.Exit(code=1) from None
