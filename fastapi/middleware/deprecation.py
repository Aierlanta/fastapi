from __future__ import annotations

import copy
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from fastapi.deprecation import DeprecationInfo, merge_deprecation_info


def _deprecation_info_from_scope(scope: Scope) -> DeprecationInfo | None:
    fastapi_scope = scope.get("fastapi")
    if isinstance(fastapi_scope, dict):
        effective = fastapi_scope.get("effective_route_context")
        if effective is not None:
            return DeprecationInfo(
                deprecated=getattr(effective, "deprecated", None),
                sunset=getattr(effective, "sunset", None),
                deprecation_date=getattr(effective, "deprecation_date", None),
                successor_url=getattr(effective, "successor_url", None),
            )

    route = scope.get("route")
    if route is None:
        return None
    return merge_deprecation_info(
        DeprecationInfo(
            deprecated=getattr(route, "deprecated", None),
            sunset=getattr(route, "sunset", None),
            deprecation_date=getattr(route, "deprecation_date", None),
            successor_url=getattr(route, "successor_url", None),
        ),
        getattr(route, "_router_deprecation", None),
    )


def _tracking_path(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path_format", None) or getattr(route, "path", None)
    if isinstance(path, str) and path:
        return path
    return scope.get("path", "")


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunsetting HTTP routes.

    Stats are stored per path as
    ``{"deprecated_hits": int, "sunset_hits": int}``.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                info = _deprecation_info_from_scope(scope)
                if info is not None and (info.is_deprecated or info.has_sunset):
                    path = _tracking_path(scope)
                    bucket = self._stats.setdefault(
                        path, {"deprecated_hits": 0, "sunset_hits": 0}
                    )
                    if info.is_deprecated:
                        bucket["deprecated_hits"] += 1
                    if info.has_sunset:
                        bucket["sunset_hits"] += 1
            await send(message)

        await self.app(scope, receive, send_wrapper)

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a deep copy of the current per-path statistics."""
        return copy.deepcopy(self._stats)

    def reset_stats(self) -> None:
        """Clear all tracked statistics."""
        self._stats.clear()
