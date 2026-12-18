"""Tests for the questionary prompt helpers (no interactive terminal needed)."""

from __future__ import annotations

from typing import Any

import pytest

from scrapepilot import prompts


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2", 2),
        ("  5 ", 5),
        ("", 3),
        ("   ", 3),
    ],
)
def test_parse_int_in_range_accepts_numbers_and_empty_input(value: str, expected: int) -> None:
    assert prompts.parse_int_in_range(value, default=3, minimum=1, maximum=100) == expected


@pytest.mark.parametrize("value", ["abc", "1.5", "0", "101", "-2"])
def test_parse_int_in_range_rejects_bad_values(value: str) -> None:
    with pytest.raises(ValueError):
        prompts.parse_int_in_range(value, default=3, minimum=1, maximum=100)


class _FakeQuestion:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    def ask(self) -> str:
        return self.answer


def _capture_text(monkeypatch: pytest.MonkeyPatch, answer: str) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def fake_text(message: str, **kwargs: Any) -> _FakeQuestion:
        captured["message"] = message
        captured.update(kwargs)
        return _FakeQuestion(answer)

    monkeypatch.setattr(prompts.questionary, "text", fake_text)
    return captured


def test_ask_text_shows_default_as_hint_without_prefilling(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_text(monkeypatch, "2")
    assert prompts.ask_text("Maximum pages", default="3") == "2"
    # The default must NOT be passed as questionary's default (that pre-fills the buffer).
    assert captured["default"] == ""
    assert "[3]" in captured["message"]
    assert captured["validate"]("2") is True


def test_ask_text_empty_answer_uses_default_and_validates_it(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_text(monkeypatch, "   ")
    assert prompts.ask_text("Table name", default="products") == "products"
    assert captured["validate"]("") is True

    seen: list[str] = []

    def only_ok(value: str) -> bool | str:
        seen.append(value)
        return "must be ok" if value != "ok" else True

    captured = _capture_text(monkeypatch, "")
    assert prompts.ask_text("Name", default="ok", validate=only_ok) == "ok"
    assert captured["validate"]("") is True
    assert captured["validate"]("bad") == "must be ok"
    assert seen == ["ok", "bad"]


def test_ask_text_validator_rejects_invalid_input(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_text(monkeypatch, "x")

    def positive(value: str) -> bool | str:
        return "must be positive" if not value.isdigit() else True

    prompts.ask_text("Count", default="4", validate=positive)
    assert captured["validate"]("x") == "must be positive"
    assert captured["validate"]("") is True


def test_ask_int_accepts_typed_value_and_default(monkeypatch: pytest.MonkeyPatch) -> None:
    _capture_text(monkeypatch, "2")
    assert prompts.ask_int("Maximum number of pages to scrape", default=3, minimum=1, maximum=100) == 2

    captured = _capture_text(monkeypatch, "")
    assert prompts.ask_int("Maximum number of pages to scrape", default=3, minimum=1, maximum=100) == 3
    assert captured["default"] == ""
    assert "between 1 and 100" in captured["message"]
    assert captured["validate"]("101") == "Enter a number between 1 and 100."
    assert captured["validate"]("abc") == "Enter a whole number."
    assert captured["validate"]("2") is True
