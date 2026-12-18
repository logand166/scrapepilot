"""Tests for the JSON recipe store."""

from __future__ import annotations

from pathlib import Path

import pytest

from scrapepilot.config import utc_now
from scrapepilot.errors import RecipeNotFoundError
from scrapepilot.models import Destination, FieldSpec, Recipe
from scrapepilot.recipes import InvalidRecipeName, RecipeStore


def make_recipe(name: str = "demo", **overrides: object) -> Recipe:
    now = utc_now()
    data: dict[str, object] = {
        "name": name,
        "title": "Demo page",
        "url": "https://example.com/",
        "item_selector": "article",
        "fields": [FieldSpec(name="title", selector="h2")],
        "table": "demo",
        "destination": Destination(type="sqlite", path="C:/tmp/demo.db"),
        "created_at": now,
        "updated_at": now,
    }
    data.update(overrides)
    return Recipe(**data)


def test_save_load_list_delete(tmp_path: Path) -> None:
    store = RecipeStore(tmp_path / "recipes")
    assert store.list_recipes() == []
    assert store.exists("demo") is False

    path = store.save(make_recipe("demo"))
    store.save(make_recipe("other"))
    assert path.is_file()
    assert store.exists("demo") is True

    loaded = store.load("demo")
    assert loaded.name == "demo"
    assert loaded.fields[0].name == "title"

    listed = [recipe.name for recipe in store.list_recipes()]
    assert listed == ["demo", "other"]

    store.delete("demo")
    assert store.exists("demo") is False
    with pytest.raises(RecipeNotFoundError):
        store.load("demo")
    with pytest.raises(RecipeNotFoundError):
        store.delete("demo")


def test_recipe_names_cannot_escape_the_folder(tmp_path: Path) -> None:
    store = RecipeStore(tmp_path / "recipes")
    for bad in ["../evil", "a/b", "a\\b", "", "with space", "x" * 50]:
        with pytest.raises(InvalidRecipeName):
            store.load(bad)
        assert store.exists(bad) is False
    # Names are normalized to lowercase before lookup.
    store.save(make_recipe("demo"))
    assert store.exists("Demo") is True
    assert store.load("Demo").name == "demo"


def test_unreadable_recipe_files_are_reported(tmp_path: Path) -> None:
    store = RecipeStore(tmp_path / "recipes")
    store.save(make_recipe("demo"))
    (store.directory / "broken.json").write_text("{not json", encoding="utf-8")
    # Broken files are skipped when listing, but loading a specific broken name explains the problem.
    assert [recipe.name for recipe in store.list_recipes()] == ["demo"]
    with pytest.raises(Exception, match="could not be read"):
        store.load("broken")


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path: Path) -> None:
    store = RecipeStore(tmp_path / "recipes")
    store.save(make_recipe("demo"))
    leftovers = list(store.directory.glob("*.tmp"))
    assert leftovers == []
