from __future__ import annotations

from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """
    Track hits to deprecated and sunsetting routes.

    Per-path stats: ``{"deprecated_hits": int, "sunset_hits": int}``.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    def get_stats(self) -> dict[str, dict[str, int]]:
        return {
            path: {"deprecated_hits": values["deprecated_hits"], "sunset_hits": values["sunset_hits"]}
            for path, values in self._stats.items()
        }

    def reset_stats(self) -> None:
        self._stats.clear()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                self._record_hit(scope)
            await send(message)

        await self.app(scope, receive, send_wrapper)

    def _record_hit(self, scope: Scope) -> None:
        route = scope.get("route")
        path = scope.get("path", "")
        if route is not None:
            path = getattr(route, "path", None) or getattr(route, "path_format", None) or path

        deprecated = getattr(route, "deprecated", None) if route is not None else None
        deprecation_date = (
            getattr(route, "deprecation_date", None) if route is not None else None
        )
        sunset = getattr(route, "sunset", None) if route is not None else None

        # Prefer effective route context values when present (included routers).
        fastapi_scope = scope.get("fastapi", {})
        if isinstance(fastapi_scope, dict):
            effective = fastapi_scope.get("effective_route_context")
            if effective is not None:
                deprecated = getattr(effective, "deprecated", deprecated)
                deprecation_date = getattr(
                    effective, "deprecation_date", deprecation_date
                )
                sunset = getattr(effective, "sunset", sunset)
                path = getattr(effective, "path", None) or path

        is_deprecated = bool(deprecated) or deprecation_date is not None
        has_sunset = sunset is not None
        if not is_deprecated and not has_sunset:
            return

        stats = self._stats.setdefault(
            path, {"deprecated_hits": 0, "sunset_hits": 0}
        )
        if is_deprecated:
            stats["deprecated_hits"] += 1
        if has_sunset:
            stats["sunset_hits"] += 1
