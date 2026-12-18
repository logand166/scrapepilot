"""Pydantic models shared by the analyzer, recipes, runner, and storage."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .errors import InvalidInputError

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
RECIPE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,39}$")
CONNECTION_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
FIELD_TYPES = Literal["text", "url", "image"]


def normalize_identifier(raw: str, fallback: str = "data", max_len: int = 40) -> str:
    """Turn arbitrary text into a safe lowercase SQL identifier."""
    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^0-9a-zA-Z_]+", "_", text).strip("_").lower()
    text = re.sub(r"_+", "_", text)
    if not text:
        text = fallback
    if text[0].isdigit():
        text = f"t_{text}"
    return text[:max_len].rstrip("_") or fallback


def normalize_recipe_name(raw: str, fallback: str = "recipe") -> str:
    return normalize_identifier(raw, fallback=fallback, max_len=40)


def resolve_url(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        raise InvalidInputError("Please provide a URL.")
    if "://" not in value:
        value = "https://" + value
    if not re.match(r"^https?://", value, re.IGNORECASE):
        raise InvalidInputError("Only http:// and https:// URLs are supported.")
    return value


TRACKING_QUERY_PARAMS = frozenset(
    {
        "gclid",
        "fbclid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_",
        "_encoding",
        "qid",
        "sr",
        "dib",
        "dib_tag",
        "spc",
        "spm",
        "scm",
        "xpid",
        "content-id",
        "crid",
        "th",
        "psc",
        "tsp",
        "ssv",
        "linkcode",
        "ascsubtag",
        "smid",
    }
)
TRACKING_QUERY_PREFIXES = ("utm_", "pd_rd_", "pf_rd_", "mc_", "hsa_", "_hs")
REF_PATH_SEGMENT_RE = re.compile(r"^ref(?:=.*)?$", re.IGNORECASE)
PRODUCT_ID_RE = re.compile(r"^[A-Za-z0-9]{6,20}$")


def canonicalize_item_url(raw: str) -> str:
    """Return a clean, stable version of an item URL, used for row identity and ``_item_url``.

    - Drops fragments and common tracking parameters (utm_*, gclid, fbclid, Amazon's
      dib/qid/sr/ref, ...), and sorts the remaining query parameters.
    - Removes inline ``/ref=...`` path segments such as Amazon's ``/ref=sr_1_5``.
    - Normalizes product links that contain ``/dp/<id>`` or ``/gp/product/<id>`` to
      ``<scheme>://<host>/dp/<id>``, because the slug, locale prefix, and tracking query of
      such links can change from visit to visit for the same product.
    """
    value = (raw or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
    except ValueError:
        return value
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.netloc:
        return value.split("#", 1)[0]
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    netloc = host
    if parts.username:
        userinfo = parts.username + (f":{parts.password}" if parts.password else "")
        netloc = f"{userinfo}@{netloc}"
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{netloc}:{port}"

    segments = [segment for segment in parts.path.split("/") if segment]
    segments = [segment for segment in segments if not REF_PATH_SEGMENT_RE.match(segment)]

    for index, segment in enumerate(segments):
        low = segment.lower()
        if low == "dp" and index + 1 < len(segments) and PRODUCT_ID_RE.match(segments[index + 1]):
            return f"{scheme}://{netloc}/dp/{segments[index + 1]}"
        if (
            low == "product"
            and index >= 1
            and segments[index - 1].lower() == "gp"
            and index + 1 < len(segments)
            and PRODUCT_ID_RE.match(segments[index + 1])
        ):
            return f"{scheme}://{netloc}/dp/{segments[index + 1]}"

    path = "/" + "/".join(segments) if segments else "/"
    query_pairs = []
    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        low_key = key.lower()
        if low_key in TRACKING_QUERY_PARAMS or low_key.startswith(TRACKING_QUERY_PREFIXES):
            continue
        query_pairs.append((key, val))
    query_pairs.sort()
    return urlunsplit((scheme, netloc, path, urlencode(query_pairs), ""))


def _is_ip_or_local(host: str) -> bool:
    import ipaddress

    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def default_table_name(url: str) -> str:
    """Suggest a friendly table name: the domain for public sites, the page name for local ones."""
    from pathlib import PurePosixPath
    from urllib.parse import urlparse

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host or _is_ip_or_local(host):
        parts = [part for part in PurePosixPath(parsed.path or "/").parts if part not in {"/", ""}]
        stem = PurePosixPath(parts[0]).stem if parts else ""
        return normalize_identifier(stem or "scraped_data", fallback="scraped_data", max_len=32)
    labels = [part for part in host.split(".") if part and part != "www"]
    if len(labels) > 1:
        labels = labels[:-1]  # drop the public suffix / TLD
    name = "_".join(labels[-2:]) if labels else "scraped_data"
    return normalize_identifier(name, fallback="scraped_data", max_len=32)


class FieldSpec(BaseModel):
    """One value to extract from every repeated item."""

    name: str
    selector: str
    attr: str = "text"
    type: FIELD_TYPES = "text"

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        value = (value or "").strip().lower()
        if not IDENTIFIER_RE.match(value) or value.startswith("_"):
            raise ValueError("Field names must match [a-z_][a-z0-9_]* and must not start with '_'.")
        return value

    @field_validator("selector")
    @classmethod
    def _check_selector(cls, value: str) -> str:
        if not (value or "").strip():
            raise ValueError("Field selector cannot be empty.")
        return value.strip()

    @field_validator("attr")
    @classmethod
    def _check_attr(cls, value: str) -> str:
        return (value or "text").strip()


class Destination(BaseModel):
    type: Literal["sqlite", "connection"]
    path: str | None = None
    name: str | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> Destination:
        if self.type == "sqlite" and not self.path:
            raise ValueError("SQLite destinations need a path.")
        if self.type == "connection" and not self.name:
            raise ValueError("Server destinations need a connection name.")
        return self


class Recipe(BaseModel):
    version: int = 1
    name: str
    title: str = ""
    url: str
    item_selector: str
    fields: list[FieldSpec] = Field(min_length=1)
    follow_pagination: bool = False
    max_pages: int = Field(default=1, ge=1, le=100)
    table: str
    destination: Destination
    mode: Literal["upsert", "append"] = "upsert"
    created_at: str
    updated_at: str
    last_run_at: str | None = None

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not RECIPE_NAME_RE.match(value):
            raise ValueError("Recipe names must match [a-z0-9][a-z0-9_]{0,39}.")
        return value

    @field_validator("table")
    @classmethod
    def _check_table(cls, value: str) -> str:
        if not IDENTIFIER_RE.match(value):
            raise ValueError("Table names must match [a-z_][a-z0-9_]*.")
        return value

    @model_validator(mode="after")
    def _check_fields_unique(self) -> Recipe:
        names = [field.name for field in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("Field names must be unique.")
        return self


class CandidateGroup(BaseModel):
    count: int
    item_selector: str
    fields: list[FieldSpec]
    sample_rows: list[dict[str, str]] = Field(default_factory=list)
    sample_title: str = ""
    score: float = 0.0
    rank: int = 0


class NextPage(BaseModel):
    href: str
    text: str = ""
    score: float = 0.0
    reason: str = ""


class PageAnalysis(BaseModel):
    url: str
    final_url: str = ""
    title: str = ""
    candidates: list[CandidateGroup] = Field(default_factory=list)
    next_page: NextPage | None = None


class RunStats(BaseModel):
    recipe: str
    job_id: str
    table: str
    destination_label: str
    mode: str
    pages_attempted: int = 0
    pages_succeeded: int = 0
    rows_extracted: int = 0
    inserted: int = 0
    updated: int = 0
    skipped_existing: int = 0
    duplicates_in_run: int = 0
    next_url: str | None = None
    errors: list[str] = Field(default_factory=list)
    started_at: str
    finished_at: str | None = None
    duration_seconds: float = 0.0

    @property
    def rows_written(self) -> int:
        return self.inserted + self.updated

    @property
    def ok(self) -> bool:
        return not self.errors
