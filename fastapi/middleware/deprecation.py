from __future__ import annotations

import threading
from typing import Any

from fastapi.deprecation import get_deprecation_info
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class DeprecationTrackingMiddleware:
    """
    Track hits to deprecated and sunset routes.

    Per-path counters are stored as
    ``{"deprecated_hits": int, "sunset_hits": int}``.

    * **deprecated_hits** — the matched route has ``deprecated=True`` or a
      ``deprecation_date``.
    * **sunset_hits** — the matched route has a ``sunset`` value.

    Only ``http`` scopes are tracked; other scopes (for example WebSocket) are
    passed through without recording.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._stats: dict[str, dict[str, int]] = {}
        self._lock = threading.Lock()

    def get_stats(self) -> dict[str, dict[str, int]]:
        """Return a copy of the per-path deprecation hit statistics."""
        with self._lock:
            return {
                path: {
                    "deprecated_hits": values["deprecated_hits"],
                    "sunset_hits": values["sunset_hits"],
                }
                for path, values in self._stats.items()
            }

    def reset_stats(self) -> None:
        """Clear all recorded statistics."""
        with self._lock:
            self._stats.clear()

    def _record(self, path: str, *, deprecated: bool, sunset: bool) -> None:
        if not deprecated and not sunset:
            return
        with self._lock:
            entry = self._stats.setdefault(
                path, {"deprecated_hits": 0, "sunset_hits": 0}
            )
            if deprecated:
                entry["deprecated_hits"] += 1
            if sunset:
                entry["sunset_hits"] += 1

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                route = _resolve_route(scope)
                if route is not None:
                    info = get_deprecation_info(route)
                    path = _resolve_path(scope, route)
                    self._record(
                        path,
                        deprecated=info.is_deprecated,
                        sunset=info.has_sunset,
                    )
            await send(message)

        await self.app(scope, receive, send_wrapper)


def _resolve_route(scope: Scope) -> Any | None:
    fastapi_scope = scope.get("fastapi")
    if isinstance(fastapi_scope, dict):
        effective = fastapi_scope.get("effective_route_context")
        if effective is not None:
            return effective
    return scope.get("route")


def _resolve_path(scope: Scope, route: Any) -> str:
    path = getattr(route, "path_format", None) or getattr(route, "path", None)
    if isinstance(path, str) and path:
        return path
    return scope.get("path", "")
