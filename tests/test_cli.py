"""CLI tests using Typer's runner. Browser-backed commands use the local fixture site."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import create_engine, text
from typer.testing import CliRunner

from scrapepilot.cli import app
from scrapepilot.config import utc_now
from scrapepilot.models import Destination, FieldSpec, Recipe
from scrapepilot.recipes import RecipeStore

runner = CliRunner()


def flat(output: str) -> str:
    return " ".join(output.split())


def quote_recipe(db_path: Path, url: str, name: str = "quotes_demo") -> Recipe:
    now = utc_now()
    return Recipe(
        name=name,
        title="Demo Quotes",
        url=url,
        item_selector="div.quote-list > div.quote",
        fields=[FieldSpec(name="title", selector="span.text"), FieldSpec(name="author", selector="small.author")],
        follow_pagination=False,
        max_pages=1,
        table="quotes_demo",
        destination=Destination(type="sqlite", path=str(db_path)),
        created_at=now,
        updated_at=now,
    )


def test_version_and_help() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "ScrapePilot 0.1.0" in result.output

    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("new", "run", "export", "recipes", "connections", "gui"):
        assert command in result.output


def test_empty_lists_show_helpful_hints() -> None:
    result = runner.invoke(app, ["recipes", "list"])
    assert result.exit_code == 0
    assert "No recipes yet" in result.output

    result = runner.invoke(app, ["connections", "list"])
    assert result.exit_code == 0
    assert "No saved connections yet" in result.output


def test_missing_recipe_errors_are_friendly() -> None:
    result = runner.invoke(app, ["run", "does_not_exist"])
    assert result.exit_code == 1
    assert "Error:" in result.output
    assert "was not found" in result.output
    assert "Traceback" not in result.output

    result = runner.invoke(app, ["export", "does_not_exist"])
    assert result.exit_code == 1
    assert "was not found" in result.output


def test_invalid_recipe_name_is_rejected(tmp_path: Path) -> None:
    result = runner.invoke(app, ["recipes", "show", "../secret"])
    assert result.exit_code == 1
    assert "Recipe names must" in result.output


def test_recipes_show_and_delete(tmp_path: Path) -> None:
    store = RecipeStore()
    store.save(quote_recipe(tmp_path / "unused.db", "https://example.com/"))

    result = runner.invoke(app, ["recipes", "show", "quotes_demo"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["name"] == "quotes_demo"
    assert payload["table"] == "quotes_demo"

    result = runner.invoke(app, ["recipes", "delete", "quotes_demo", "--yes"])
    assert result.exit_code == 0
    assert "deleted" in result.output
    assert store.exists("quotes_demo") is False


def test_connection_add_validates_arguments_before_asking_for_a_password() -> None:
    result = runner.invoke(
        app,
        ["connections", "add", "--name", "x", "--type", "oracle", "--host", "h", "--database", "d", "--user", "u"],
    )
    assert result.exit_code == 1
    assert "must be 'postgresql' or 'mysql'" in result.output

    result = runner.invoke(
        app,
        [
            "connections",
            "add",
            "--name",
            "bad name",
            "--type",
            "mysql",
            "--host",
            "h",
            "--database",
            "d",
            "--user",
            "u",
        ],
    )
    assert result.exit_code == 1
    assert "Connection names must" in result.output

    result = runner.invoke(
        app,
        [
            "connections",
            "add",
            "--name",
            "blind",
            "--type",
            "mysql",
            "--host",
            "h",
            "--database",
            "d",
            "--user",
            "u",
            "--port",
            "99999",
        ],
    )
    assert result.exit_code == 1
    assert "--port must be between 1 and 65535" in result.output

    result = runner.invoke(
        app,
        [
            "connections",
            "add",
            "--name",
            "pg",
            "--type",
            "postgresql",
            "--host",
            "h",
            "--database",
            "d",
            "--user",
            "u",
            "--sslmode",
            "sometimes",
        ],
    )
    assert result.exit_code == 1
    assert "--sslmode must be" in result.output


def test_connection_add_refuses_to_overwrite_without_flag(isolated_home: Path) -> None:
    (isolated_home / "connections.json").write_text(
        json.dumps(
            {
                "connections": [
                    {
                        "name": "warehouse",
                        "dialect": "postgresql",
                        "host": "db.internal",
                        "port": 5432,
                        "database": "analytics",
                        "username": "scraper",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    result = runner.invoke(
        app,
        [
            "connections",
            "add",
            "--name",
            "warehouse",
            "--type",
            "postgresql",
            "--host",
            "db.internal",
            "--database",
            "analytics",
            "--user",
            "scraper",
        ],
    )
    assert result.exit_code == 1
    assert "already exists" in result.output
    assert "--overwrite" in result.output


def test_run_invalid_mode_is_friendly(tmp_path: Path) -> None:
    RecipeStore().save(quote_recipe(tmp_path / "unused.db", "https://example.com/"))
    result = runner.invoke(app, ["run", "quotes_demo", "--mode", "replace"])
    assert result.exit_code == 1
    assert "--mode must be either 'upsert' or 'append'" in result.output


def test_run_and_export_end_to_end(site_url: str, tmp_path: Path) -> None:
    db_path = tmp_path / "quotes.db"
    RecipeStore().save(quote_recipe(db_path, f"{site_url}/quotes.html"))

    result = runner.invoke(app, ["run", "quotes_demo"])
    assert result.exit_code == 0, result.output
    text_out = flat(result.output)
    assert "Page 1:" in text_out
    assert "4 found -> 4 new" in text_out
    assert "Done." in text_out

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT title, author FROM quotes_demo ORDER BY author")).all()
    finally:
        engine.dispose()
    assert ("“Quality is not an act, it is a habit.”", "Aristotle") in rows
    assert len(rows) == 4

    # The recipe now remembers when it last ran.
    saved = RecipeStore().load("quotes_demo")
    assert saved.last_run_at is not None

    # Running again in append mode keeps the existing rows and adds nothing.
    result = runner.invoke(app, ["run", "quotes_demo", "--mode", "append"])
    assert result.exit_code == 0, result.output
    assert "4 found -> 0 new" in flat(result.output)
    assert "4 already there" in flat(result.output)

    csv_path = tmp_path / "exports" / "quotes.csv"
    result = runner.invoke(app, ["export", "quotes_demo", "--format", "csv", "--output", str(csv_path)])
    assert result.exit_code == 0, result.output
    assert "Rows exported: 4" in flat(result.output)
    content = csv_path.read_text(encoding="utf-8-sig").splitlines()
    assert content[0] == "title,author"
    assert len(content) == 5
    assert "Steve Jobs" in content[1]

    json_path = tmp_path / "exports" / "quotes.json"
    result = runner.invoke(app, ["export", "quotes_demo", "-f", "json", "--include-metadata", "-o", str(json_path)])
    assert result.exit_code == 0, result.output
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(payload) == 4
    assert "_row_key" in payload[0]
    assert payload[0]["title"].startswith("“")


def test_export_rejects_unknown_format(tmp_path: Path) -> None:
    RecipeStore().save(quote_recipe(tmp_path / "unused.db", "https://example.com/"))
    result = runner.invoke(app, ["export", "quotes_demo", "--format", "xlsx"])
    assert result.exit_code == 1
    assert "--format must be 'csv' or 'json'" in result.output
