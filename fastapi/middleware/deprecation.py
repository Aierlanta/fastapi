from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunset HTTP routes.

    Per-path stats look like::

        {"deprecated_hits": int, "sunset_hits": int}

    Only ``http`` scopes are tracked; other scopes (for example websockets)
    are passed through unchanged.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a copy of the current per-path deprecation stats."""
        return {
            path: {"deprecated_hits": values["deprecated_hits"], "sunset_hits": values["sunset_hits"]}
            for path, values in self._stats.items()
        }

    def reset_stats(self) -> None:
        """Clear all tracked deprecation stats."""
        self._stats.clear()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                self._record_hit(scope)
            await send(message)

        await self.app(scope, receive, send_wrapper)

    def _record_hit(self, scope: Scope) -> None:
        route_info = _get_deprecation_route_info(scope)
        if route_info is None:
            return

        deprecated = getattr(route_info, "deprecated", None)
        deprecation_date = getattr(route_info, "deprecation_date", None)
        sunset = getattr(route_info, "sunset", None)

        is_deprecated = bool(deprecated) or deprecation_date is not None
        has_sunset = sunset is not None
        if not is_deprecated and not has_sunset:
            return

        path = _stats_path(scope, route_info)
        entry = self._stats.setdefault(
            path, {"deprecated_hits": 0, "sunset_hits": 0}
        )
        if is_deprecated:
            entry["deprecated_hits"] += 1
        if has_sunset:
            entry["sunset_hits"] += 1


def _get_deprecation_route_info(scope: Scope) -> Any | None:
    fastapi_scope = scope.get("fastapi")
    if isinstance(fastapi_scope, dict):
        effective = fastapi_scope.get("effective_route_context")
        if effective is not None:
            return effective
    return scope.get("route")


def _stats_path(scope: Scope, route_info: Any) -> str:
    path = getattr(route_info, "path_format", None) or getattr(route_info, "path", None)
    if isinstance(path, str) and path:
        return path
    return scope.get("path", "")
