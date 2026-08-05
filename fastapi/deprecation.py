from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from typing import TypeVar

from starlette.responses import Response

T = TypeVar("T")


def inherit_param(*values: T | None) -> T | None:
    """Return the first non-None value (nearest-wins inheritance)."""
    for value in values:
        if value is not None:
            return value
    return None


def format_rfc7231_datetime(dt: datetime) -> str:
    """Format a datetime as an RFC 7231 HTTP-date in GMT."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return format_datetime(dt, usegmt=True)


def format_iso8601_datetime(dt: datetime) -> str:
    """Format a datetime as ISO 8601 for OpenAPI extensions."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def successor_version_link(url: str) -> str:
    return f'<{url}>; rel="successor-version"'


def apply_deprecation_headers(
    response: Response,
    *,
    deprecated: bool | None = None,
    sunset: datetime | None = None,
    deprecation_date: datetime | None = None,
    successor_url: str | None = None,
) -> None:
    """
    Apply RFC 8898 Deprecation, RFC 8594 Sunset, and RFC 8288 Link headers.

    Existing Deprecation/Sunset headers are preserved. An existing Link header
    is merged by appending the successor-version link.
    """
    headers = response.headers

    if "deprecation" not in headers:
        if deprecation_date is not None:
            headers["Deprecation"] = format_rfc7231_datetime(deprecation_date)
        elif deprecated:
            headers["Deprecation"] = "true"

    if sunset is not None and "sunset" not in headers:
        headers["Sunset"] = format_rfc7231_datetime(sunset)

    if successor_url is not None:
        link_value = successor_version_link(successor_url)
        existing_link = headers.get("link")
        if existing_link is not None:
            headers["Link"] = f"{existing_link}, {link_value}"
        else:
            headers["Link"] = link_value
