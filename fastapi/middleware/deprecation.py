from __future__ import annotations

from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunset-scheduled routes.

    Per-path counters are stored as
    ``{"deprecated_hits": int, "sunset_hits": int}``.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a copy of the per-path deprecation hit statistics."""
        return {
            path: {"deprecated_hits": counts["deprecated_hits"], "sunset_hits": counts["sunset_hits"]}
            for path, counts in self._stats.items()
        }

    def reset_stats(self) -> None:
        """Clear all tracked deprecation statistics."""
        self._stats.clear()

    def _record(self, path: str, *, deprecated: bool, sunset: bool) -> None:
        if not deprecated and not sunset:
            return
        counts = self._stats.setdefault(
            path, {"deprecated_hits": 0, "sunset_hits": 0}
        )
        if deprecated:
            counts["deprecated_hits"] += 1
        if sunset:
            counts["sunset_hits"] += 1

    @staticmethod
    def _resolve_route_source(scope: Scope) -> Any | None:
        route = scope.get("route")
        if route is None:
            return None
        fastapi_scope = scope.get("fastapi")
        if isinstance(fastapi_scope, dict):
            effective = fastapi_scope.get("effective_route_context")
            if (
                effective is not None
                and getattr(effective, "original_route", None) is route
            ):
                return effective
        return route

    @staticmethod
    def _coalesce(value: Any, fallback: Any) -> Any:
        if value is not None:
            return value
        return fallback

    def _route_flags(self, source: Any) -> tuple[bool, bool]:
        deprecated = getattr(source, "deprecated", None)
        deprecation_date = getattr(source, "deprecation_date", None)
        sunset = getattr(source, "sunset", None)
        owning = getattr(source, "_owning_router", None)
        if owning is not None:
            deprecated = self._coalesce(deprecated, getattr(owning, "deprecated", None))
            deprecation_date = self._coalesce(
                deprecation_date, getattr(owning, "deprecation_date", None)
            )
            sunset = self._coalesce(sunset, getattr(owning, "sunset", None))
        is_deprecated = bool(deprecated) or deprecation_date is not None
        has_sunset = sunset is not None
        return is_deprecated, has_sunset

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        await self.app(scope, receive, send)

        source = self._resolve_route_source(scope)
        if source is None:
            return
        is_deprecated, has_sunset = self._route_flags(source)
        if not is_deprecated and not has_sunset:
            return
        path = getattr(source, "path", None) or scope.get("path", "")
        self._record(path, deprecated=is_deprecated, sunset=has_sunset)
