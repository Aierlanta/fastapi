from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any

from starlette.responses import Response

SUCCESSOR_VERSION_REL = "successor-version"


def _first_not_none(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def format_rfc7231_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return format_datetime(value.astimezone(timezone.utc), usegmt=True)


def format_iso8601_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def build_successor_link(successor_url: str) -> str:
    return f'<{successor_url}>; rel="{SUCCESSOR_VERSION_REL}"'


def _header_keys_lower(response: Response) -> set[str]:
    return {key.decode("latin-1").lower() for key, _ in response.headers.raw}


def apply_deprecation_headers(
    response: Response,
    *,
    deprecated: bool | None = None,
    deprecation_date: datetime | None = None,
    sunset: datetime | None = None,
    successor_url: str | None = None,
) -> None:
    existing = _header_keys_lower(response)

    if "deprecation" not in existing:
        if deprecation_date is not None:
            response.headers["Deprecation"] = format_rfc7231_datetime(deprecation_date)
        elif deprecated:
            response.headers["Deprecation"] = "true"

    if sunset is not None and "sunset" not in existing:
        response.headers["Sunset"] = format_rfc7231_datetime(sunset)

    if successor_url is not None:
        new_link = build_successor_link(successor_url)
        if "link" in existing:
            current = response.headers["link"]
            response.headers["link"] = f"{current}, {new_link}"
        else:
            response.headers["Link"] = new_link
