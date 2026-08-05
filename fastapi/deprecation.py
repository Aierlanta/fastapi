"""Helpers for RFC 8898 / 8594 / 8288 deprecation HTTP signaling."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any

from starlette.responses import Response


def coalesce(*values: Any) -> Any:
    """Return the first value that is not ``None``."""
    for value in values:
        if value is not None:
            return value
    return None


def format_rfc7231_datetime(dt: datetime) -> str:
    """Format a datetime as an RFC 7231 HTTP-date (GMT)."""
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
    """Build an RFC 8288 Link value for ``rel="successor-version"``."""
    return f'<{url}>; rel="successor-version"'


@dataclass(frozen=True)
class DeprecationInfo:
    deprecated: bool | None = None
    sunset: datetime | None = None
    deprecation_date: datetime | None = None
    successor_url: str | None = None

    @property
    def is_deprecated(self) -> bool:
        return bool(self.deprecated) or self.deprecation_date is not None

    @property
    def has_sunset(self) -> bool:
        return self.sunset is not None


def get_deprecation_info(route: Any) -> DeprecationInfo:
    """
    Resolve deprecation metadata from a route or effective route context.

    Route-level fields win. Owner/router defaults (``_*_default``) apply only
    when the route was added directly and has not been re-resolved through an
    include context.
    """
    deprecated = getattr(route, "deprecated", None)
    sunset = getattr(route, "sunset", None)
    deprecation_date = getattr(route, "deprecation_date", None)
    successor_url = getattr(route, "successor_url", None)

    if hasattr(route, "_deprecated_default"):
        deprecated = coalesce(deprecated, getattr(route, "_deprecated_default", None))
        sunset = coalesce(sunset, getattr(route, "_sunset_default", None))
        deprecation_date = coalesce(
            deprecation_date, getattr(route, "_deprecation_date_default", None)
        )
        successor_url = coalesce(
            successor_url, getattr(route, "_successor_url_default", None)
        )

    return DeprecationInfo(
        deprecated=deprecated,
        sunset=sunset,
        deprecation_date=deprecation_date,
        successor_url=successor_url,
    )


def _header_names(response: Response) -> set[str]:
    return {name.decode("latin-1").lower() for name, _ in response.headers.raw}


def apply_deprecation_headers(response: Response, info: DeprecationInfo) -> None:
    """
    Apply Deprecation / Sunset / Link headers when not already present.

    Existing ``Deprecation`` and ``Sunset`` headers are preserved
    (case-insensitive). An existing ``Link`` header is merged by appending the
    successor-version link.
    """
    existing = _header_names(response)

    if "deprecation" not in existing:
        if info.deprecation_date is not None:
            response.headers["Deprecation"] = format_rfc7231_datetime(
                info.deprecation_date
            )
        elif info.deprecated:
            response.headers["Deprecation"] = "true"

    if "sunset" not in existing and info.sunset is not None:
        response.headers["Sunset"] = format_rfc7231_datetime(info.sunset)

    if info.successor_url is not None:
        link_value = successor_version_link(info.successor_url)
        if "link" in existing:
            # MutableHeaders is case-insensitive; append per RFC 8288 list form.
            response.headers["Link"] = f"{response.headers['Link']}, {link_value}"
        else:
            response.headers["Link"] = link_value
