"""Helpers for HTTP deprecation / sunset signaling (RFC 8898, 8594, 8288)."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any, TypeVar

from starlette.datastructures import MutableHeaders

T = TypeVar("T")

_SUCCESSOR_REL = "successor-version"


def coalesce(*values: T | None) -> T | None:
    """Return the first value that is not ``None`` (nearest-wins helper)."""
    for value in values:
        if value is not None:
            return value
    return None


def format_http_date(dt: datetime) -> str:
    """Format a datetime as an RFC 7231 HTTP-date (GMT)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def format_iso8601(dt: datetime) -> str:
    """Format a datetime as ISO 8601 for OpenAPI extensions."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _header_present(headers: MutableHeaders, name: str) -> bool:
    name_lower = name.lower()
    return any(key.lower() == name_lower for key in headers.keys())


def _get_header(headers: MutableHeaders, name: str) -> str | None:
    name_lower = name.lower()
    for key, value in headers.items():
        if key.lower() == name_lower:
            return value
    return None


def apply_deprecation_headers(
    headers: MutableHeaders,
    *,
    deprecated: bool | None = None,
    sunset: datetime | None = None,
    deprecation_date: datetime | None = None,
    successor_url: str | None = None,
) -> None:
    """Apply Deprecation / Sunset / Link headers, preserving existing values.

    * ``deprecation_date`` takes precedence over ``deprecated=True`` for the
      ``Deprecation`` header value.
    * Existing ``Deprecation`` / ``Sunset`` headers are left untouched.
    * An existing ``Link`` header is merged by appending the successor link.
    """
    if not _header_present(headers, "Deprecation"):
        if deprecation_date is not None:
            headers["Deprecation"] = format_http_date(deprecation_date)
        elif deprecated:
            headers["Deprecation"] = "true"

    if sunset is not None and not _header_present(headers, "Sunset"):
        headers["Sunset"] = format_http_date(sunset)

    if successor_url is not None:
        successor_link = f'<{successor_url}>; rel="{_SUCCESSOR_REL}"'
        existing_link = _get_header(headers, "Link")
        if existing_link is None:
            headers["Link"] = successor_link
        else:
            headers["Link"] = f"{existing_link}, {successor_link}"


def is_route_deprecated(route: Any) -> bool:
    """Whether a route should count as deprecated for tracking / OpenAPI."""
    if getattr(route, "deprecation_date", None) is not None:
        return True
    return bool(getattr(route, "deprecated", None))
