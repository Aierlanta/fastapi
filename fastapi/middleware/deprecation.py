from __future__ import annotations

from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunset-marked routes.

    Stats are keyed by request path and look like::

        {"deprecated_hits": int, "sunset_hits": int}
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    def get_stats(self) -> dict[str, dict[str, int]]:
        return {
            path: {
                "deprecated_hits": values["deprecated_hits"],
                "sunset_hits": values["sunset_hits"],
            }
            for path, values in self._stats.items()
        }

    def reset_stats(self) -> None:
        self._stats.clear()

    def _route_info(self, scope: Scope) -> tuple[bool, bool]:
        fastapi_scope = scope.get("fastapi")
        route: Any | None = None
        if isinstance(fastapi_scope, dict):
            route = fastapi_scope.get("effective_route_context")
        if route is None:
            route = scope.get("route")
        if route is None:
            return False, False
        deprecated = bool(getattr(route, "deprecated", None)) or (
            getattr(route, "deprecation_date", None) is not None
        )
        has_sunset = getattr(route, "sunset", None) is not None
        return deprecated, has_sunset

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)
        path = scope.get("path", "")
        is_deprecated, has_sunset = self._route_info(scope)
        if not is_deprecated and not has_sunset:
            return
        entry = self._stats.setdefault(path, {"deprecated_hits": 0, "sunset_hits": 0})
        if is_deprecated:
            entry["deprecated_hits"] += 1
        if has_sunset:
            entry["sunset_hits"] += 1
