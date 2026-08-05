from __future__ import annotations

from copy import deepcopy

from starlette.types import ASGIApp, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """Track hits to deprecated and sunset API routes.

    Per-path stats use the shape::

        {"deprecated_hits": int, "sunset_hits": int}

    * **deprecated hits**: the matched route has `deprecated=True` or a
      `deprecation_date`.
    * **sunset hits**: the matched route has a `sunset` value.

    Only HTTP scopes are tracked; other scopes (for example WebSocket) are
    passed through without recording.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        await self.app(scope, receive, send)

        route = scope.get("route")
        if route is None:
            return

        path = scope.get("path", "")
        is_deprecated = bool(
            getattr(route, "deprecated", None)
            or getattr(route, "deprecation_date", None)
        )
        has_sunset = getattr(route, "sunset", None) is not None
        if not is_deprecated and not has_sunset:
            return

        entry = self._stats.setdefault(
            path, {"deprecated_hits": 0, "sunset_hits": 0}
        )
        if is_deprecated:
            entry["deprecated_hits"] += 1
        if has_sunset:
            entry["sunset_hits"] += 1

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a deep copy of the current per-path deprecation stats."""
        return deepcopy(self._stats)

    def reset_stats(self) -> None:
        """Clear all recorded deprecation and sunset hit counters."""
        self._stats.clear()
