from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


def test_deprecated_emits_deprecation_true_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers
    assert "link" not in response.headers


def test_sunset_and_successor_headers_and_openapi():
    sunset = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        sunset=sunset,
        successor_url="/v2/items",
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Thu, 31 Dec 2026 23:59:59 GMT"
    assert response.headers["link"] == '</v2/items>; rel="successor-version"'

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()
    assert operation["x-successor-url"] == "/v2/items"


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        deprecation_date=deprecation_date,
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "Sun, 01 Jun 2025 12:00:00 GMT"

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["x-deprecation-date"] == deprecation_date.isoformat()


def test_preserves_existing_deprecation_and_sunset_and_merges_link():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
        successor_url="/v2",
    )
    def old():
        return JSONResponse(
            {"ok": True},
            headers={
                "Deprecation": "Mon, 01 Jan 2024 00:00:00 GMT",
                "Sunset": "Tue, 01 Jan 2030 00:00:00 GMT",
                "Link": '<https://example.com/docs>; rel="describedby"',
            },
        )

    response = TestClient(app).get("/old")
    assert response.headers["deprecation"] == "Mon, 01 Jan 2024 00:00:00 GMT"
    assert response.headers["sunset"] == "Tue, 01 Jan 2030 00:00:00 GMT"
    assert (
        response.headers["link"]
        == '<https://example.com/docs>; rel="describedby", </v2>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance_and_override():
    sunset_router = datetime(2027, 1, 1, tzinfo=timezone.utc)
    sunset_include = datetime(2028, 1, 1, tzinfo=timezone.utc)
    router = APIRouter(
        deprecated=True,
        sunset=sunset_router,
        successor_url="/from-router",
    )

    @router.get("/a")
    def a():
        return {"a": True}

    @router.get("/b", successor_url="/from-route")
    def b():
        return {"b": True}

    app = FastAPI()
    app.include_router(
        router,
        prefix="/api",
        sunset=sunset_include,
        successor_url="/from-include",
    )

    client = TestClient(app)

    response_a = client.get("/api/a")
    assert response_a.headers["deprecation"] == "true"
    assert response_a.headers["sunset"] == "Sat, 01 Jan 2028 00:00:00 GMT"
    assert response_a.headers["link"] == '</from-include>; rel="successor-version"'

    response_b = client.get("/api/b")
    assert response_b.headers["link"] == '</from-route>; rel="successor-version"'

    schema = client.get("/openapi.json").json()
    assert schema["paths"]["/api/a"]["get"]["x-sunset"] == sunset_include.isoformat()
    assert schema["paths"]["/api/a"]["get"]["x-successor-url"] == "/from-include"
    assert schema["paths"]["/api/b"]["get"]["x-successor-url"] == "/from-route"


def test_nested_router_nearest_wins():
    inner = APIRouter(deprecated=True, successor_url="/inner")
    outer = APIRouter(successor_url="/outer")

    @inner.get("/item")
    def item():
        return {"ok": True}

    outer.include_router(inner, prefix="/inner")
    app = FastAPI()
    app.include_router(outer, prefix="/api", successor_url="/app-include")

    response = TestClient(app).get("/api/inner/item")
    assert response.headers["deprecation"] == "true"
    assert response.headers["link"] == '</inner>; rel="successor-version"'


def test_fastapi_constructor_defaults():
    app = FastAPI(
        deprecated=True,
        sunset=datetime(2029, 5, 5, tzinfo=timezone.utc),
        successor_url="https://example.com/v2",
    )

    @app.get("/legacy")
    def legacy():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/legacy")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Sat, 05 May 2029 00:00:00 GMT"
    assert (
        response.headers["link"]
        == '<https://example.com/v2>; rel="successor-version"'
    )


def test_deprecation_tracking_middleware():
    tracked: list[DeprecationTrackingMiddleware] = []

    class Capture:
        def __init__(self, app: ASGIApp):
            self.app = DeprecationTrackingMiddleware(app)
            tracked.append(self.app)

        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            await self.app(scope, receive, send)

    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=datetime(2030, 1, 1, tzinfo=timezone.utc))
    def old():
        return {"ok": True}

    @app.get("/dated", deprecation_date=datetime(2024, 1, 1, tzinfo=timezone.utc))
    def dated():
        return {"ok": True}

    @app.get("/fine")
    def fine():
        return {"ok": True}

    app.add_middleware(Capture)
    client = TestClient(app)
    client.get("/old")
    client.get("/old")
    client.get("/dated")
    client.get("/fine")

    assert len(tracked) == 1
    middleware = tracked[0]
    stats = middleware.get_stats()
    assert stats["/old"] == {"deprecated_hits": 2, "sunset_hits": 2}
    assert stats["/dated"] == {"deprecated_hits": 1, "sunset_hits": 0}
    assert "/fine" not in stats

    copied = middleware.get_stats()
    copied["/old"]["deprecated_hits"] = 999
    assert middleware.get_stats()["/old"]["deprecated_hits"] == 2

    middleware.reset_stats()
    assert middleware.get_stats() == {}


def test_include_router_can_override_router_deprecated_default():
    router = APIRouter(deprecated=True)

    @router.get("/x")
    def x():
        return {"ok": True}

    app = FastAPI()
    app.include_router(router, deprecated=False)
    response = TestClient(app).get("/x")
    assert "deprecation" not in response.headers
    operation = TestClient(app).get("/openapi.json").json()["paths"]["/x"]["get"]
    assert "deprecated" not in operation


def test_absolute_successor_url():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="https://api.example.com/v2")
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert (
        response.headers["link"]
        == '<https://api.example.com/v2>; rel="successor-version"'
    )

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        return None

    middleware = DeprecationTrackingMiddleware(inner)

    import anyio

    async def run() -> None:
        await middleware({"type": "websocket", "path": "/ws"}, None, None)  # type: ignore[arg-type]

    anyio.run(run)
    assert middleware.get_stats() == {}
