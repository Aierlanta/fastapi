from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any

from starlette.responses import Response


def coalesce_deprecated_value(*values: Any) -> Any:
    """Return the first value that is not ``None`` (route-nearest wins)."""
    for value in values:
        if value is not None:
            return value
    return None


def route_own_deprecated_value(route_value: Any, router_value: Any) -> Any:
    """Return a route value only when it is not merely the router's default.

    Used while including routers so ``include_router(...)`` parameters can
    override the included router's defaults for omitted route-level values.
    When the route value equals the included router's default, it is treated as
    inherited (omitted) for precedence purposes.
    """
    if route_value is None:
        return None
    if route_value == router_value:
        return None
    return route_value


def format_rfc7231_datetime(value: datetime) -> str:
    """Format a datetime as an RFC 7231 HTTP-date (GMT)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return format_datetime(value, usegmt=True)


def apply_deprecation_headers(
    response: Response,
    *,
    deprecated: bool | None = None,
    sunset: datetime | None = None,
    deprecation_date: datetime | None = None,
    successor_url: str | None = None,
) -> None:
    """Apply RFC 8898 / 8594 / 8288 deprecation headers when not already set.

    * ``Deprecation`` and ``Sunset`` are preserved if the response already has
      them (case-insensitive).
    * ``Link`` successor entries are merged by appending when ``Link`` exists.
    """
    headers = response.headers

    if "deprecation" not in headers:
        if deprecation_date is not None:
            headers["Deprecation"] = format_rfc7231_datetime(deprecation_date)
        elif deprecated:
            headers["Deprecation"] = "true"

    if "sunset" not in headers and sunset is not None:
        headers["Sunset"] = format_rfc7231_datetime(sunset)

    if successor_url is not None:
        successor_link = f'<{successor_url}>; rel="successor-version"'
        existing_link = headers.get("link")
        if existing_link:
            headers["Link"] = f"{existing_link}, {successor_link}"
        else:
            headers["Link"] = successor_link
