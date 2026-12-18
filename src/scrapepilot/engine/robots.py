"""Small robots.txt checker (RFC 9309 style) with per-origin caching and conservative defaults.

Python's stdlib ``urllib.robotparser`` returns the first matching rule instead of the most
specific one, so a file with ``Disallow: /-/`` followed by ``Allow: /-/en/`` (as used by
Amazon) would wrongly block every ``/-/en/...`` page. This module applies the standard
longest-match rule instead, supporting ``*`` wildcards and the trailing ``$`` anchor.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from ..config import ROBOTS_AGENT, logger

MAX_ROBOTS_BYTES = 512 * 1024
ROBOTS_TIMEOUT_SECONDS = 8.0

_PERCENT_RE = re.compile(r"%([0-9a-fA-F]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _normalize_percent(value: str) -> str:
    """Decode percent-encoded unreserved characters and uppercase the remaining escapes."""

    def replace(match: re.Match[str]) -> str:
        char = chr(int(match.group(1), 16))
        if char in _UNRESERVED:
            return char
        return "%" + match.group(1).upper()

    return _PERCENT_RE.sub(replace, value)


@dataclass(frozen=True)
class _Rule:
    allow: bool
    pattern: str
    regex: re.Pattern[str]
    specificity: int

    def matches(self, target: str) -> bool:
        return self.regex.match(target) is not None


def _build_rule(allow: bool, raw_pattern: str) -> _Rule:
    pattern = raw_pattern.strip()
    if not pattern.startswith(("/", "*")):
        pattern = "/" + pattern
    pattern = _normalize_percent(pattern)
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    parts = [".*" if char == "*" else re.escape(char) for char in body]
    regex = re.compile("".join(parts) + ("$" if anchored else ""))
    return _Rule(allow=allow, pattern=pattern, regex=regex, specificity=len(body))


class RobotsRules:
    """Parsed robots.txt rules: user-agent group selection plus longest-match Allow/Disallow."""

    def __init__(self, text: str) -> None:
        self._groups: list[tuple[list[str], list[_Rule]]] = []
        agents: list[str] = []
        rules: list[_Rule] = []
        rules_started = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            field, value = line.split(":", 1)
            field = field.strip().lower()
            value = value.strip()
            if field == "user-agent":
                if rules_started:
                    self._groups.append((agents, rules))
                    agents, rules, rules_started = [], [], False
                if value:
                    agents.append(value.lower())
            elif field in {"allow", "disallow"}:
                if not agents:
                    continue  # rules before any User-agent line are ignored
                rules_started = True
                if not value:
                    # "Disallow:" with an empty value means "allow everything"; "Allow:" is a no-op.
                    continue
                rules.append(_build_rule(field == "allow", value))
        if agents:
            self._groups.append((agents, rules))

    def _rules_for(self, user_agent: str) -> list[_Rule]:
        token = user_agent.split("/", 1)[0].strip().lower()
        specific: list[_Rule] = []
        wildcard: list[_Rule] = []
        has_specific = False
        for agents, rules in self._groups:
            if any(agent != "*" and agent in token for agent in agents):
                has_specific = True
                specific.extend(rules)
            if "*" in agents:
                wildcard.extend(rules)
        return specific if has_specific else wildcard

    def allowed(self, user_agent: str, url: str) -> bool:
        parts = urlsplit(url)
        target = _normalize_percent(parts.path or "/")
        if parts.query:
            target += "?" + _normalize_percent(parts.query)
        best: _Rule | None = None
        for rule in self._rules_for(user_agent):
            if not rule.matches(target):
                continue
            if best is None or rule.specificity > best.specificity:
                best = rule
            elif rule.specificity == best.specificity and rule.allow and not best.allow:
                best = rule  # on a tie, the Allow rule wins
        return best is None or best.allow


class RobotsChecker:
    """Fetches and caches robots.txt per origin and answers can_fetch questions."""

    def __init__(self, user_agent: str = ROBOTS_AGENT, timeout: float = ROBOTS_TIMEOUT_SECONDS) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        # origin -> RobotsRules | None (None means robots.txt is unavailable => allow)
        self._cache: dict[str, RobotsRules | None] = {}

    def _fetch(self, origin: str) -> RobotsRules | None:
        url = origin.rstrip("/") + "/robots.txt"
        request = Request(url, headers={"User-Agent": f"{self.user_agent} (polite web scraper)"})
        try:
            with urlopen(request, timeout=self.timeout) as response:  # noqa: S310 - http/https validated by caller
                if getattr(response, "status", 200) != 200:
                    return None
                raw = response.read(MAX_ROBOTS_BYTES)
        except HTTPError as exc:
            # RFC 9309 style behaviour: 4xx means "no usable robots.txt"; 5xx is treated
            # leniently here so a temporarily broken robots.txt does not block the tool.
            logger.info("robots.txt for %s returned HTTP %s", origin, exc.code)
            return None
        except (URLError, TimeoutError, OSError) as exc:
            logger.info("robots.txt for %s could not be fetched: %s", origin, exc)
            return None

        return RobotsRules(raw.decode("utf-8", errors="replace"))

    def check(self, url: str) -> tuple[bool, str | None]:
        """Return (allowed, reason_if_blocked). Never raises for network problems."""
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False, f"Unsupported URL: {url}"
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._cache:
            self._cache[origin] = self._fetch(origin)
        rules = self._cache[origin]
        if rules is None:
            return True, None
        allowed = rules.allowed(self.user_agent, url)
        if allowed:
            return True, None
        return (
            False,
            f"robots.txt at {origin}/robots.txt does not allow ScrapePilot to fetch: {url}",
        )
