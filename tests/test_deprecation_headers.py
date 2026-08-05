from datetime import datetime, timezone
from email.utils import format_datetime

from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient


def _http_date(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return format_datetime(dt, usegmt=True)


def test_deprecated_emits_deprecation_true_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers


def test_sunset_emits_rfc7231_header_and_openapi_extension():
    sunset = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == _http_date(sunset)

    operation = app.openapi()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2025, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, deprecation_date=deprecation_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == _http_date(deprecation_date)

    operation = app.openapi()["paths"]["/old"]["get"]
    assert operation["x-deprecation-date"] == deprecation_date.isoformat()


def test_successor_url_emits_link_header_and_openapi_extension():
    app = FastAPI()

    @app.get(
        "/v1/items",
        deprecated=True,
        successor_url="/v2/items",
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/v1/items")
    assert response.headers["link"] == '</v2/items>; rel="successor-version"'

    operation = app.openapi()["paths"]["/v1/items"]["get"]
    assert operation["x-successor-url"] == "/v2/items"


def test_absolute_successor_url():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="https://api.example.com/v2/old",
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert (
        response.headers["link"]
        == '<https://api.example.com/v2/old>; rel="successor-version"'
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=datetime(2030, 1, 1, tzinfo=timezone.utc))
    def old(response: Response):
        response.headers["Deprecation"] = "custom"
        response.headers["Sunset"] = "Mon, 01 Jan 2099 00:00:00 GMT"
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "custom"
    assert response.headers["sunset"] == "Mon, 01 Jan 2099 00:00:00 GMT"


def test_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2")
    def old(response: Response):
        response.headers["Link"] = '</related>; rel="related"'
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert (
        response.headers["link"]
        == '</related>; rel="related", </v2>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance():
    sunset = datetime(2027, 6, 1, tzinfo=timezone.utc)
    router = APIRouter(deprecated=True, sunset=sunset, successor_url="/v2")

    @router.get("/items")
    def read_items():
        return []

    app = FastAPI()
    app.include_router(router, prefix="/api")

    client = TestClient(app)
    response = client.get("/api/items")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == _http_date(sunset)
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_include_router_overrides_included_router_defaults():
    router_sunset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    include_sunset = datetime(2028, 1, 1, tzinfo=timezone.utc)
    router = APIRouter(sunset=router_sunset)

    @router.get("/items")
    def read_items():
        return []

    app = FastAPI()
    app.include_router(router, sunset=include_sunset)

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["sunset"] == _http_date(include_sunset)


def test_route_level_overrides_router_defaults():
    router_sunset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    route_sunset = datetime(2029, 1, 1, tzinfo=timezone.utc)
    router = APIRouter(deprecated=True, sunset=router_sunset)

    @router.get("/items", sunset=route_sunset, deprecated=False)
    def read_items():
        return []

    app = FastAPI()
    app.include_router(router)

    client = TestClient(app)
    response = client.get("/items")
    assert "deprecation" not in response.headers
    assert response.headers["sunset"] == _http_date(route_sunset)


def test_nested_routers_nearest_wins():
    inner_sunset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    outer_sunset = datetime(2028, 1, 1, tzinfo=timezone.utc)
    inner = APIRouter()

    @inner.get("/items")
    def read_items():
        return []

    mid = APIRouter()
    mid.include_router(inner, sunset=inner_sunset)

    app = FastAPI()
    app.include_router(mid, sunset=outer_sunset)

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["sunset"] == _http_date(inner_sunset)


def test_fastapi_constructor_defaults():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    app = FastAPI(deprecated=True, sunset=sunset, successor_url="/new")

    @app.get("/items")
    def read_items():
        return []

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == _http_date(sunset)
    assert response.headers["link"] == '</new>; rel="successor-version"'


def test_deprecation_tracking_middleware():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    tracked_app = FastAPI()

    @tracked_app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @tracked_app.get("/sunset", sunset=sunset)
    def sunset_route():
        return {"ok": True}

    @tracked_app.get("/both", deprecated=True, sunset=sunset)
    def both_route():
        return {"ok": True}

    @tracked_app.get("/fresh")
    def fresh_route():
        return {"ok": True}

    middleware = DeprecationTrackingMiddleware(tracked_app)
    client = TestClient(middleware)

    assert client.get("/deprecated").status_code == 200
    assert client.get("/deprecated").status_code == 200
    assert client.get("/sunset").status_code == 200
    assert client.get("/both").status_code == 200
    assert client.get("/fresh").status_code == 200

    stats = middleware.get_stats()
    assert stats["/deprecated"] == {"deprecated_hits": 2, "sunset_hits": 0}
    assert stats["/sunset"] == {"deprecated_hits": 0, "sunset_hits": 1}
    assert stats["/both"] == {"deprecated_hits": 1, "sunset_hits": 1}
    assert "/fresh" not in stats

    # Copy semantics
    stats["/deprecated"]["deprecated_hits"] = 999
    assert middleware.get_stats()["/deprecated"]["deprecated_hits"] == 2

    middleware.reset_stats()
    assert middleware.get_stats() == {}


def test_deprecation_tracking_middleware_skips_websocket():
    from fastapi import WebSocket

    app = FastAPI()

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket):
        await websocket.accept()
        await websocket.close()

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)
    with client.websocket_connect("/ws"):
        pass
    assert middleware.get_stats() == {}


def test_deprecation_date_alone_emits_header_and_counts_as_deprecated():
    deprecation_date = datetime(2024, 6, 15, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecation_date=deprecation_date)
    def old():
        return {"ok": True}

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)
    response = client.get("/old")
    assert response.headers["deprecation"] == _http_date(deprecation_date)
    assert middleware.get_stats()["/old"]["deprecated_hits"] == 1
