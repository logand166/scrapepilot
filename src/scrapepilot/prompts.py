"""Thin wrappers around questionary with a consistent "cancel means KeyboardInterrupt" rule."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import questionary
from questionary import Choice


def _ask(question: Any) -> Any:
    answer = question.ask()
    if answer is None:
        raise KeyboardInterrupt
    return answer


def select(message: str, choices: Sequence[Choice | str], default: Any = None) -> Any:
    return _ask(questionary.select(message, choices=list(choices), default=default, qmark="?"))


def checkbox(message: str, choices: Sequence[Choice | str]) -> list[Any]:
    return list(_ask(questionary.checkbox(message, choices=list(choices), qmark="?")))


def confirm(message: str, default: bool = True) -> bool:
    return bool(_ask(questionary.confirm(message, default=default, qmark="?")))


def _with_default_hint(message: str, default: str) -> str:
    return f"{message} [{default}]" if default else message


def ask_text(message: str, default: str = "", validate: Callable[[str], bool | str] | None = None) -> str:
    """Ask for text. ``default`` is shown as a hint and used when the answer is empty.

    The default is deliberately not passed to questionary as its ``default``: that would
    pre-fill the input buffer, so typing a new value would append to the default instead of
    replacing it (typing "2" with default "3" would produce "32").
    """
    default_text = str(default)
    shown = _with_default_hint(message, default_text)

    def _validate(value: str) -> bool | str:
        effective = value.strip() or default_text
        if not effective.strip():
            return True
        if validate is None:
            return True
        return validate(effective)

    answer = str(_ask(questionary.text(shown, default="", validate=_validate, qmark="?")))
    return answer if answer.strip() else default_text


def ask_password(message: str, validate: Callable[[str], bool | str] | None = None) -> str:
    kwargs: dict[str, Any] = {"qmark": "?"}
    if validate is not None:
        kwargs["validate"] = validate
    return str(_ask(questionary.password(message, **kwargs)))


def parse_int_in_range(value: str, default: int, minimum: int, maximum: int) -> int:
    """Turn user input into an int (empty input means ``default``). Raises ValueError with friendly text."""
    text = (value or "").strip()
    if not text:
        number = default
    else:
        try:
            number = int(text)
        except ValueError:
            raise ValueError("Enter a whole number.") from None
    if number < minimum or number > maximum:
        raise ValueError(f"Enter a number between {minimum} and {maximum}.")
    return number


def ask_int(message: str, default: int, minimum: int, maximum: int) -> int:
    def validate(value: str) -> bool | str:
        try:
            parse_int_in_range(value, default, minimum, maximum)
        except ValueError as exc:
            return str(exc)
        return True

    shown = f"{message} (between {minimum} and {maximum})"
    answer = ask_text(shown, default=str(default), validate=validate)
    return parse_int_in_range(answer, default, minimum, maximum)
