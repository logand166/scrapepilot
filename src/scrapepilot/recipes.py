"""Persistent storage for scraping recipes (plain JSON files, one per recipe)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pydantic import ValidationError

from .config import recipes_dir
from .errors import RecipeNotFoundError, ScrapePilotError
from .models import RECIPE_NAME_RE, Recipe

logger = logging.getLogger("scrapepilot")


def _safe_recipe_name(name: str) -> str:
    value = (name or "").strip().lower()
    if not RECIPE_NAME_RE.match(value):
        raise InvalidRecipeName(
            "Recipe names must start with a letter or digit and use only lowercase letters, "
            "digits, and underscores (max 40 characters)."
        )
    return value


class InvalidRecipeName(ScrapePilotError):
    """The supplied recipe name is not a safe file/identifier name."""


class RecipeStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory) if directory else recipes_dir()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        return self.directory / f"{_safe_recipe_name(name)}.json"

    def exists(self, name: str) -> bool:
        try:
            return self._path(name).is_file()
        except InvalidRecipeName:
            return False

    def load(self, name: str) -> Recipe:
        path = self._path(name)
        if not path.is_file():
            raise RecipeNotFoundError(
                f"Recipe '{name}' was not found. Run 'scrapepilot recipes list' to see saved recipes."
            )
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return Recipe.model_validate(data)
        except (OSError, json.JSONDecodeError, ValidationError) as exc:
            logger.exception("Could not read recipe %s", path)
            raise ScrapePilotError(f"Recipe '{name}' could not be read ({path}): {exc}") from exc

    def save(self, recipe: Recipe) -> Path:
        path = self._path(recipe.name)
        temp = path.with_suffix(".json.tmp")
        payload = recipe.model_dump_json(indent=2)
        temp.write_text(payload + "\n", encoding="utf-8")
        os.replace(temp, path)
        return path

    def list_recipes(self) -> list[Recipe]:
        recipes: list[Recipe] = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                recipe = Recipe.model_validate(json.loads(path.read_text(encoding="utf-8")))
                recipes.append(recipe)
            except (OSError, json.JSONDecodeError, ValidationError) as exc:
                logger.warning("Skipping unreadable recipe %s: %s", path, exc)
        return sorted(recipes, key=lambda item: item.name)

    def delete(self, name: str) -> None:
        path = self._path(name)
        if not path.is_file():
            raise RecipeNotFoundError(f"Recipe '{name}' was not found.")
        path.unlink()
