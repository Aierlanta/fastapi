from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient
from starlette.types import Receive, Scope, Send


def test_deprecated_true_emits_deprecation_header():
    app = FastAPI()

    @app.get("/items", deprecated=True)
    def read_items():
        return {"ok": True}

    response = TestClient(app).get("/items")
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
    def read_old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Thu, 31 Dec 2026 23:59:59 GMT"
    assert response.headers["link"] == '</v2/items>; rel="successor-version"'

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == "2026-12-31T23:59:59+00:00"
    assert operation["x-successor-url"] == "/v2/items"


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/legacy",
        deprecated=True,
        deprecation_date=deprecation_date,
    )
    def read_legacy():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/legacy")
    assert response.headers["deprecation"] == "Sun, 01 Jun 2025 12:00:00 GMT"

    operation = client.get("/openapi.json").json()["paths"]["/legacy"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-deprecation-date"] == "2025-06-01T12:00:00+00:00"


def test_preserve_existing_deprecation_and_sunset_headers():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/custom", deprecated=True, sunset=sunset)
    def read_custom():
        return Response(
            content=b"ok",
            headers={
                "Deprecation": "already-set",
                "Sunset": "Wed, 01 Jan 2025 00:00:00 GMT",
            },
        )

    response = TestClient(app).get("/custom")
    assert response.headers["deprecation"] == "already-set"
    assert response.headers["sunset"] == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_merge_link_header_with_successor():
    app = FastAPI()

    @app.get("/custom", deprecated=True, successor_url="/v2")
    def read_custom():
        return Response(
            content=b"ok",
            headers={"Link": '</docs>; rel="describedby"'},
        )

    response = TestClient(app).get("/custom")
    assert (
        response.headers["link"]
        == '</docs>; rel="describedby", </v2>; rel="successor-version"'
    )


def test_fastapi_and_router_inheritance_and_include_override():
    d1 = datetime(2030, 1, 1, tzinfo=timezone.utc)
    d2 = datetime(2031, 1, 1, tzinfo=timezone.utc)
    d3 = datetime(2032, 1, 1, tzinfo=timezone.utc)

    app = FastAPI(deprecated=True, sunset=d1, successor_url="/app-default")

    @app.get("/from-app")
    def from_app():
        return {"ok": True}

    router = APIRouter(sunset=d1, successor_url="/router-default")

    @router.get("/from-router")
    def from_router():
        return {"ok": True}

    @router.get("/route-level", sunset=d3, successor_url="/route")
    def route_level():
        return {"ok": True}

    app.include_router(
        router,
        prefix="/api",
        sunset=d2,
        successor_url="/include-override",
    )

    client = TestClient(app)

    app_response = client.get("/from-app")
    assert app_response.headers["deprecation"] == "true"
    assert app_response.headers["sunset"] == "Tue, 01 Jan 2030 00:00:00 GMT"
    assert app_response.headers["link"] == '</app-default>; rel="successor-version"'

    included = client.get("/api/from-router")
    assert included.headers["sunset"] == "Wed, 01 Jan 2031 00:00:00 GMT"
    assert included.headers["link"] == '</include-override>; rel="successor-version"'

    route_response = client.get("/api/route-level")
    assert route_response.headers["sunset"] == "Thu, 01 Jan 2032 00:00:00 GMT"
    assert route_response.headers["link"] == '</route>; rel="successor-version"'


def test_nested_include_nearest_wins():
    d_inner = datetime(2030, 1, 1, tzinfo=timezone.utc)
    d_mid = datetime(2031, 1, 1, tzinfo=timezone.utc)
    d_outer = datetime(2032, 1, 1, tzinfo=timezone.utc)

    inner = APIRouter(deprecation_date=d_inner)
    mid = APIRouter()
    app = FastAPI()

    @inner.get("/item")
    def read_item():
        return {"ok": True}

    mid.include_router(inner, deprecation_date=d_mid)
    app.include_router(mid, deprecation_date=d_outer)

    response = TestClient(app).get("/item")
    assert response.headers["deprecation"] == "Wed, 01 Jan 2031 00:00:00 GMT"


def test_deprecation_tracking_middleware():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @app.get("/sunset-only", sunset=sunset)
    def sunset_route():
        return {"ok": True}

    @app.get("/both", deprecated=True, sunset=sunset)
    def both_route():
        return {"ok": True}

    @app.get("/normal")
    def normal_route():
        return {"ok": True}

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)

    client.get("/deprecated")
    client.get("/sunset-only")
    client.get("/both")
    client.get("/both")
    client.get("/normal")

    stats = middleware.get_stats()
    assert stats["/deprecated"] == {"deprecated_hits": 1, "sunset_hits": 0}
    assert stats["/sunset-only"] == {"deprecated_hits": 0, "sunset_hits": 1}
    assert stats["/both"] == {"deprecated_hits": 2, "sunset_hits": 2}
    assert "/normal" not in stats

    # copy semantics
    stats["/both"]["deprecated_hits"] = 999
    assert middleware.get_stats()["/both"]["deprecated_hits"] == 2

    middleware.reset_stats()
    assert middleware.get_stats() == {}


def test_deprecation_tracking_middleware_skips_non_http():
    async def noop_app(scope: Scope, receive: Receive, send: Send) -> None:
        return None

    middleware = DeprecationTrackingMiddleware(noop_app)

    async def receive() -> dict:
        return {"type": "websocket.connect"}

    async def send(message: dict) -> None:
        return None

    scope: Scope = {
        "type": "websocket",
        "path": "/deprecated",
        "headers": [],
        "route": type("R", (), {"deprecated": True, "sunset": None})(),
    }

    import anyio

    anyio.run(middleware, scope, receive, send)
    assert middleware.get_stats() == {}


def test_absolute_successor_url():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="https://api.example.com/v2/items",
    )
    def read_old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert (
        response.headers["link"]
        == '<https://api.example.com/v2/items>; rel="successor-version"'
    )
