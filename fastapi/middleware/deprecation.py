from __future__ import annotations

from copy import deepcopy
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunset HTTP routes.

    Per-path counters are stored as::

        {"deprecated_hits": int, "sunset_hits": int}

    * **deprecated_hits** — route has `deprecated=True` or a `deprecation_date`
    * **sunset_hits** — route has a `sunset` value

    Only ASGI `http` scopes are tracked; websocket and other scopes are skipped.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a deep copy of the current per-path hit statistics."""
        return deepcopy(self._stats)

    def reset_stats(self) -> None:
        """Clear all tracked statistics."""
        self._stats.clear()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        await self.app(scope, receive, send)

        fastapi_scope = scope.get("fastapi")
        effective = None
        if isinstance(fastapi_scope, dict):
            effective = fastapi_scope.get("effective_route_context")
        route: Any = effective if effective is not None else scope.get("route")
        if route is None:
            return

        deprecated = bool(getattr(route, "deprecated", None))
        deprecation_date = getattr(route, "deprecation_date", None)
        sunset = getattr(route, "sunset", None)
        is_deprecated = deprecated or deprecation_date is not None
        has_sunset = sunset is not None
        if not is_deprecated and not has_sunset:
            return

        path = scope.get("path") or getattr(route, "path_format", None) or getattr(
            route, "path", ""
        )
        bucket = self._stats.setdefault(
            path, {"deprecated_hits": 0, "sunset_hits": 0}
        )
        if is_deprecated:
            bucket["deprecated_hits"] += 1
        if has_sunset:
            bucket["sunset_hits"] += 1
