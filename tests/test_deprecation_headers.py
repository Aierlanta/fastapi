from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, Response
from fastapi.deprecation import format_rfc7231_datetime, successor_version_link
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient


SUNSET = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
DEPRECATION_DATE = datetime(2025, 6, 1, 0, 0, 0, tzinfo=timezone.utc)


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


def test_sunset_emits_sunset_header_and_openapi():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=SUNSET)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_rfc7231_datetime(SUNSET)

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == SUNSET.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        deprecation_date=DEPRECATION_DATE,
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == format_rfc7231_datetime(DEPRECATION_DATE)

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["x-deprecation-date"] == DEPRECATION_DATE.isoformat()


def test_successor_url_emits_link_and_openapi():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="/v2/old",
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["link"] == successor_version_link("/v2/old")

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["x-successor-url"] == "/v2/old"


def test_successor_url_absolute():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="https://api.example.com/v2/items",
    )
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["link"] == successor_version_link(
        "https://api.example.com/v2/items"
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=SUNSET)
    def old(response: Response):
        response.headers["Deprecation"] = "custom"
        response.headers["Sunset"] = "Wed, 01 Jan 2025 00:00:00 GMT"
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "custom"
    assert response.headers["sunset"] == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2/old")
    def old(response: Response):
        response.headers["Link"] = '</docs>; rel="describedby"'
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert (
        response.headers["link"]
        == f'</docs>; rel="describedby", {successor_version_link("/v2/old")}'
    )


def test_router_and_include_router_inheritance():
    app = FastAPI()
    router = APIRouter(
        sunset=SUNSET,
        deprecation_date=DEPRECATION_DATE,
        successor_url="/v2/items",
        deprecated=True,
    )

    @router.get("/items")
    def items():
        return {"ok": True}

    app.include_router(router, prefix="/api")
    client = TestClient(app)
    response = client.get("/api/items")
    assert response.headers["deprecation"] == format_rfc7231_datetime(DEPRECATION_DATE)
    assert response.headers["sunset"] == format_rfc7231_datetime(SUNSET)
    assert response.headers["link"] == successor_version_link("/v2/items")

    operation = client.get("/openapi.json").json()["paths"]["/api/items"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == SUNSET.isoformat()
    assert operation["x-deprecation-date"] == DEPRECATION_DATE.isoformat()
    assert operation["x-successor-url"] == "/v2/items"


def test_include_router_params_override_included_router_defaults():
    app = FastAPI()
    router_sunset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    include_sunset = datetime(2028, 1, 1, tzinfo=timezone.utc)
    router = APIRouter(sunset=router_sunset, successor_url="/from-router")

    @router.get("/items")
    def items():
        return {"ok": True}

    app.include_router(
        router,
        prefix="/api",
        deprecated=True,
        sunset=include_sunset,
        successor_url="/from-include",
    )
    client = TestClient(app)
    response = client.get("/api/items")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_rfc7231_datetime(include_sunset)
    assert response.headers["link"] == successor_version_link("/from-include")


def test_route_level_overrides_ancestors():
    app = FastAPI(deprecated=True, sunset=SUNSET, successor_url="/app")
    router = APIRouter(
        deprecated=True,
        sunset=datetime(2027, 1, 1, tzinfo=timezone.utc),
        successor_url="/router",
    )
    route_sunset = datetime(2029, 6, 1, tzinfo=timezone.utc)

    @router.get(
        "/items",
        sunset=route_sunset,
        successor_url="/route",
        deprecation_date=DEPRECATION_DATE,
    )
    def items():
        return {"ok": True}

    app.include_router(router)
    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == format_rfc7231_datetime(DEPRECATION_DATE)
    assert response.headers["sunset"] == format_rfc7231_datetime(route_sunset)
    assert response.headers["link"] == successor_version_link("/route")


def test_fastapi_constructor_defaults_apply():
    app = FastAPI(
        deprecated=True,
        sunset=SUNSET,
        deprecation_date=DEPRECATION_DATE,
        successor_url="/v2",
    )

    @app.get("/items")
    def items():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == format_rfc7231_datetime(DEPRECATION_DATE)
    assert response.headers["sunset"] == format_rfc7231_datetime(SUNSET)
    assert response.headers["link"] == successor_version_link("/v2")


def test_deprecation_tracking_middleware():
    app = FastAPI()
    tracking = DeprecationTrackingMiddleware(app)

    @app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @app.get("/sunset", sunset=SUNSET)
    def sunset_route():
        return {"ok": True}

    @app.get("/both", deprecated=True, sunset=SUNSET)
    def both_route():
        return {"ok": True}

    @app.get("/ok")
    def ok_route():
        return {"ok": True}

    client = TestClient(tracking)
    client.get("/deprecated")
    client.get("/deprecated")
    client.get("/sunset")
    client.get("/both")
    client.get("/ok")

    stats = tracking.get_stats()
    assert stats["/deprecated"] == {"deprecated_hits": 2, "sunset_hits": 0}
    assert stats["/sunset"] == {"deprecated_hits": 0, "sunset_hits": 1}
    assert stats["/both"] == {"deprecated_hits": 1, "sunset_hits": 1}
    assert "/ok" not in stats

    copied = tracking.get_stats()
    copied["/deprecated"]["deprecated_hits"] = 999
    assert tracking.get_stats()["/deprecated"]["deprecated_hits"] == 2

    tracking.reset_stats()
    assert tracking.get_stats() == {}


def test_deprecation_tracking_middleware_skips_websocket():
    app = FastAPI()
    tracking = DeprecationTrackingMiddleware(app)

    @app.websocket("/ws")
    async def ws(websocket):
        await websocket.accept()
        await websocket.close()

    @app.get("/deprecated", deprecated=True)
    def d():
        return {"ok": True}

    client = TestClient(tracking)
    with client.websocket_connect("/ws") as websocket:
        pass
    assert tracking.get_stats() == {}

    client.get("/deprecated")
    assert tracking.get_stats()["/deprecated"]["deprecated_hits"] == 1


def test_deprecation_date_only_without_deprecated_flag():
    app = FastAPI()
    tracking = DeprecationTrackingMiddleware(app)

    @app.get("/old", deprecation_date=DEPRECATION_DATE)
    def old():
        return {"ok": True}

    client = TestClient(tracking)
    response = client.get("/old")
    assert response.headers["deprecation"] == format_rfc7231_datetime(DEPRECATION_DATE)
    assert "deprecated" not in client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert (
        client.get("/openapi.json").json()["paths"]["/old"]["get"]["x-deprecation-date"]
        == DEPRECATION_DATE.isoformat()
    )
    assert tracking.get_stats()["/old"] == {
        "deprecated_hits": 1,
        "sunset_hits": 0,
    }


def test_nested_include_nearest_wins():
    app = FastAPI(successor_url="/app")
    outer = APIRouter(successor_url="/outer")
    inner = APIRouter(successor_url="/inner")

    @inner.get("/items")
    def items():
        return {"ok": True}

    outer.include_router(inner, successor_url="/outer-include")
    app.include_router(outer, successor_url="/app-include")

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["link"] == successor_version_link("/outer-include")
