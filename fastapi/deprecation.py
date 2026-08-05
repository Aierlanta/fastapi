from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.responses import Response


@dataclass(frozen=True)
class DeprecationInfo:
    """Resolved deprecation metadata for a path operation."""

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


def first_not_none(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def merge_deprecation_info(*sources: DeprecationInfo | None) -> DeprecationInfo:
    return DeprecationInfo(
        deprecated=first_not_none(
            *(s.deprecated for s in sources if s is not None)
        ),
        sunset=first_not_none(*(s.sunset for s in sources if s is not None)),
        deprecation_date=first_not_none(
            *(s.deprecation_date for s in sources if s is not None)
        ),
        successor_url=first_not_none(
            *(s.successor_url for s in sources if s is not None)
        ),
    )


def format_http_date(dt: datetime) -> str:
    """Format a datetime as an RFC 7231 HTTP-date (IMF-fixdate)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return format_datetime(dt, usegmt=True)


def format_iso8601(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def successor_link_value(successor_url: str) -> str:
    return f'<{successor_url}>; rel="successor-version"'


def _header_keys(headers: MutableHeaders) -> set[str]:
    return {key.decode("latin-1").lower() for key, _ in headers.raw}


def apply_deprecation_headers(
    response: Response,
    info: DeprecationInfo,
) -> None:
    """Apply RFC 8898 / 8594 / 8288 deprecation headers to a response.

    Existing ``Deprecation`` and ``Sunset`` headers are preserved.
    An existing ``Link`` header is merged by appending the successor link.
    """
    if not info.is_deprecated and info.sunset is None and info.successor_url is None:
        return

    headers = response.headers
    existing = _header_keys(headers)

    if "deprecation" not in existing:
        if info.deprecation_date is not None:
            headers["Deprecation"] = format_http_date(info.deprecation_date)
        elif info.deprecated:
            headers["Deprecation"] = "true"

    if info.sunset is not None and "sunset" not in existing:
        headers["Sunset"] = format_http_date(info.sunset)

    if info.successor_url is not None:
        link_value = successor_link_value(info.successor_url)
        if "link" in existing:
            headers["Link"] = f"{headers['Link']}, {link_value}"
        else:
            headers["Link"] = link_value


def deprecation_openapi_extra(info: DeprecationInfo) -> dict[str, Any]:
    """Build OpenAPI extension fields for deprecation metadata."""
    extra: dict[str, Any] = {}
    if info.sunset is not None:
        extra["x-sunset"] = format_iso8601(info.sunset)
    if info.deprecation_date is not None:
        extra["x-deprecation-date"] = format_iso8601(info.deprecation_date)
    if info.successor_url is not None:
        extra["x-successor-url"] = info.successor_url
    return extra
