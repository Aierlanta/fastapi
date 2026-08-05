from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient
from starlette.responses import Response
from starlette.websockets import WebSocket


def test_deprecated_true_emits_deprecation_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers
    assert "link" not in response.headers


def test_sunset_and_openapi_extension():
    sunset = datetime(2025, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Wed, 31 Dec 2025 12:00:00 GMT"

    operation = app.openapi()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_precedence_and_openapi():
    deprecation_date = datetime(2024, 6, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, deprecation_date=deprecation_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "Sat, 01 Jun 2024 00:00:00 GMT"

    operation = app.openapi()["paths"]["/old"]["get"]
    assert operation["x-deprecation-date"] == deprecation_date.isoformat()


def test_successor_url_relative_and_absolute():
    app = FastAPI()

    @app.get("/old-rel", deprecated=True, successor_url="/v2/items")
    def old_rel():
        return {"ok": True}

    @app.get(
        "/old-abs",
        deprecated=True,
        successor_url="https://api.example.com/v2/items",
    )
    def old_abs():
        return {"ok": True}

    client = TestClient(app)
    rel = client.get("/old-rel")
    assert rel.headers["link"] == '</v2/items>; rel="successor-version"'
    abs_resp = client.get("/old-abs")
    assert (
        abs_resp.headers["link"]
        == '<https://api.example.com/v2/items>; rel="successor-version"'
    )

    openapi = app.openapi()
    assert openapi["paths"]["/old-rel"]["get"]["x-successor-url"] == "/v2/items"
    assert (
        openapi["paths"]["/old-abs"]["get"]["x-successor-url"]
        == "https://api.example.com/v2/items"
    )


def test_preserve_existing_deprecation_and_sunset_headers():
    sunset = datetime(2025, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        sunset=sunset,
        successor_url="/new",
    )
    def old(response: Response):
        response.headers["Deprecation"] = "already-set"
        response.headers["Sunset"] = "already-sunset"
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "already-set"
    assert response.headers["sunset"] == "already-sunset"
    assert response.headers["link"] == '</new>; rel="successor-version"'


def test_merge_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/new")
    def old(response: Response):
        response.headers["Link"] = '<https://example.com/docs>; rel="help"'
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert (
        response.headers["link"]
        == '<https://example.com/docs>; rel="help", </new>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance():
    sunset_router = datetime(2026, 1, 1, tzinfo=timezone.utc)
    sunset_include = datetime(2027, 1, 1, tzinfo=timezone.utc)
    sunset_route = datetime(2028, 1, 1, tzinfo=timezone.utc)
    dep_date = datetime(2024, 1, 1, tzinfo=timezone.utc)

    app = FastAPI()
    router = APIRouter(
        deprecated=True,
        sunset=sunset_router,
        deprecation_date=dep_date,
        successor_url="/from-router",
    )

    @router.get("/inherited")
    def inherited():
        return {"ok": True}

    @router.get("/route-level", sunset=sunset_route, successor_url="/from-route")
    def route_level():
        return {"ok": True}

    app.include_router(
        router,
        prefix="/api",
        sunset=sunset_include,
        successor_url="/from-include",
    )

    inherited_route = next(
        r for r in app.routes if getattr(r, "path", None) == "/api/inherited"
    )
    route_level_route = next(
        r for r in app.routes if getattr(r, "path", None) == "/api/route-level"
    )

    # include_router overrides included router defaults for omitted route values
    assert inherited_route.sunset == sunset_include
    assert inherited_route.successor_url == "/from-include"
    assert inherited_route.deprecated is True
    assert inherited_route.deprecation_date == dep_date

    # route-level values win
    assert route_level_route.sunset == sunset_route
    assert route_level_route.successor_url == "/from-route"


def test_nested_router_nearest_wins():
    sunset_outer = datetime(2025, 1, 1, tzinfo=timezone.utc)
    sunset_inner = datetime(2026, 1, 1, tzinfo=timezone.utc)

    app = FastAPI()
    outer = APIRouter(sunset=sunset_outer, deprecated=True)
    inner = APIRouter(sunset=sunset_inner)

    @inner.get("/item")
    def item():
        return {"ok": True}

    outer.include_router(inner, prefix="/inner")
    app.include_router(outer, prefix="/outer")

    route = next(
        r for r in app.routes if getattr(r, "path", None) == "/outer/inner/item"
    )
    assert route.sunset == sunset_inner
    assert route.deprecated is True


def test_fastapi_constructor_defaults():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    deprecation_date = datetime(2029, 1, 1, tzinfo=timezone.utc)
    app = FastAPI(
        deprecated=True,
        sunset=sunset,
        deprecation_date=deprecation_date,
        successor_url="/v2",
    )

    @app.get("/items")
    def items():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == "Mon, 01 Jan 2029 00:00:00 GMT"
    assert response.headers["sunset"] == "Tue, 01 Jan 2030 00:00:00 GMT"
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_deprecation_tracking_middleware():
    sunset = datetime(2025, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/deprecated", deprecated=True)
    def deprecated_endpoint():
        return {"ok": True}

    @app.get("/sunset-only", sunset=sunset)
    def sunset_endpoint():
        return {"ok": True}

    @app.get("/both", deprecated=True, sunset=sunset)
    def both_endpoint():
        return {"ok": True}

    @app.get("/ok")
    def ok():
        return {"ok": True}

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket):
        await websocket.accept()
        await websocket.send_text("hello")
        await websocket.close()

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)

    assert client.get("/deprecated").status_code == 200
    assert client.get("/deprecated").status_code == 200
    assert client.get("/sunset-only").status_code == 200
    assert client.get("/both").status_code == 200
    assert client.get("/ok").status_code == 200

    with client.websocket_connect("/ws") as websocket:
        assert websocket.receive_text() == "hello"

    stats = middleware.get_stats()
    assert stats == {
        "/deprecated": {"deprecated_hits": 2, "sunset_hits": 0},
        "/sunset-only": {"deprecated_hits": 0, "sunset_hits": 1},
        "/both": {"deprecated_hits": 1, "sunset_hits": 1},
    }

    # copy semantics
    stats["/deprecated"]["deprecated_hits"] = 999
    assert middleware.get_stats()["/deprecated"]["deprecated_hits"] == 2

    middleware.reset_stats()
    assert middleware.get_stats() == {}


def test_deprecation_date_counts_as_deprecated_hit():
    deprecation_date = datetime(2024, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/dated", deprecation_date=deprecation_date)
    def dated():
        return {"ok": True}

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)
    assert client.get("/dated").status_code == 200
    assert middleware.get_stats() == {
        "/dated": {"deprecated_hits": 1, "sunset_hits": 0},
    }


def test_naive_datetime_treated_as_utc_for_headers():
    app = FastAPI()
    sunset = datetime(2025, 6, 15, 8, 30, 0)  # naive

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["sunset"] == "Sun, 15 Jun 2025 08:30:00 GMT"
