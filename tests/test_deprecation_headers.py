from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient
from starlette.testclient import TestClient as StarletteTestClient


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


def test_sunset_emits_sunset_header_and_openapi():
    sunset = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/items", deprecated=True, sunset=sunset)
    def read_items():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Thu, 31 Dec 2026 23:59:59 GMT"

    operation = client.app.openapi()["paths"]["/items"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == "2026-12-31T23:59:59+00:00"


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/items",
        deprecated=True,
        deprecation_date=deprecation_date,
    )
    def read_items():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == "Sun, 01 Jun 2025 12:00:00 GMT"

    operation = client.app.openapi()["paths"]["/items"]["get"]
    assert operation["x-deprecation-date"] == "2025-06-01T12:00:00+00:00"


def test_successor_url_emits_link_and_openapi():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2/items")
    def read_old():
        return {"ok": True}

    @app.get("/abs", deprecated=True, successor_url="https://api.example.com/v2")
    def read_abs():
        return {"ok": True}

    client = TestClient(app)
    relative = client.get("/old")
    assert relative.headers["link"] == '</v2/items>; rel="successor-version"'

    absolute = client.get("/abs")
    assert (
        absolute.headers["link"]
        == '<https://api.example.com/v2>; rel="successor-version"'
    )

    schema = client.app.openapi()
    assert schema["paths"]["/old"]["get"]["x-successor-url"] == "/v2/items"
    assert (
        schema["paths"]["/abs"]["get"]["x-successor-url"]
        == "https://api.example.com/v2"
    )


def test_preserve_existing_deprecation_and_sunset_headers():
    sunset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/items", deprecated=True, sunset=sunset, successor_url="/v2")
    def read_items(response: Response):
        response.headers["Deprecation"] = "Wed, 01 Jan 2020 00:00:00 GMT"
        response.headers["Sunset"] = "Wed, 01 Jan 2030 00:00:00 GMT"
        return {"ok": True}

    response = TestClient(app).get("/items")
    assert response.headers["deprecation"] == "Wed, 01 Jan 2020 00:00:00 GMT"
    assert response.headers["sunset"] == "Wed, 01 Jan 2030 00:00:00 GMT"
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_merge_existing_link_header():
    app = FastAPI()

    @app.get("/items", deprecated=True, successor_url="/v2")
    def read_items(response: Response):
        response.headers["Link"] = '</related>; rel="related"'
        return {"ok": True}

    response = TestClient(app).get("/items")
    assert (
        response.headers["link"]
        == '</related>; rel="related", </v2>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance():
    sunset_outer = datetime(2029, 1, 1, tzinfo=timezone.utc)
    sunset_include = datetime(2028, 6, 1, tzinfo=timezone.utc)
    deprecation_date = datetime(2026, 3, 1, tzinfo=timezone.utc)

    inner = APIRouter(
        deprecation_date=deprecation_date,
        successor_url="/from-inner-router",
    )

    @inner.get("/item")
    def read_item():
        return {"ok": True}

    outer = APIRouter(sunset=sunset_outer)
    # include_router params override the included router's own defaults for omitted
    # route values; nearest (inner include) wins over outer include/app defaults.
    outer.include_router(
        inner,
        prefix="/inner",
        successor_url="/from-inner-include",
    )

    app = FastAPI(deprecated=True)
    app.include_router(outer, prefix="/outer", sunset=sunset_include)

    client = TestClient(app)
    response = client.get("/outer/inner/item")
    assert response.headers["deprecation"] == "Sun, 01 Mar 2026 00:00:00 GMT"
    assert response.headers["sunset"] == "Thu, 01 Jun 2028 00:00:00 GMT"
    assert response.headers["link"] == '</from-inner-include>; rel="successor-version"'

    operation = client.app.openapi()["paths"]["/outer/inner/item"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == "2028-06-01T00:00:00+00:00"
    assert operation["x-deprecation-date"] == "2026-03-01T00:00:00+00:00"
    assert operation["x-successor-url"] == "/from-inner-include"


def test_route_level_overrides_ancestors():
    app = FastAPI(
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
        successor_url="/app-default",
    )

    @app.get(
        "/items",
        deprecated=False,
        sunset=datetime(2031, 1, 1, tzinfo=timezone.utc),
        successor_url="/route-level",
    )
    def read_items():
        return {"ok": True}

    response = TestClient(app).get("/items")
    # deprecated=False is an explicit route value, so no Deprecation: true
    assert "deprecation" not in response.headers
    assert response.headers["sunset"] == "Wed, 01 Jan 2031 00:00:00 GMT"
    assert response.headers["link"] == '</route-level>; rel="successor-version"'


def test_fastapi_constructor_defaults_apply():
    app = FastAPI(
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
        deprecation_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        successor_url="/v2",
    )

    @app.get("/items")
    def read_items():
        return {"ok": True}

    response = TestClient(app).get("/items")
    assert response.headers["deprecation"] == "Mon, 01 Jan 2024 00:00:00 GMT"
    assert response.headers["sunset"] == "Tue, 01 Jan 2030 00:00:00 GMT"
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_deprecation_tracking_middleware():
    from fastapi import WebSocket

    app = FastAPI()

    @app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @app.get(
        "/sunset",
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    def sunset_route():
        return {"ok": True}

    @app.get(
        "/both",
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
    )
    def both_route():
        return {"ok": True}

    @app.get("/ok")
    def ok_route():
        return {"ok": True}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()
        await websocket.receive_text()
        await websocket.send_text("ok")

    tracking = DeprecationTrackingMiddleware(app)
    client = StarletteTestClient(tracking)

    client.get("/deprecated")
    client.get("/deprecated")
    client.get("/sunset")
    client.get("/both")
    client.get("/ok")
    with client.websocket_connect("/ws") as websocket:
        websocket.send_text("hi")
        assert websocket.receive_text() == "ok"

    stats = tracking.get_stats()
    assert stats["/deprecated"] == {"deprecated_hits": 2, "sunset_hits": 0}
    assert stats["/sunset"] == {"deprecated_hits": 0, "sunset_hits": 1}
    assert stats["/both"] == {"deprecated_hits": 1, "sunset_hits": 1}
    assert "/ok" not in stats
    assert "/ws" not in stats

    copied = tracking.get_stats()
    copied["/deprecated"]["deprecated_hits"] = 999
    assert tracking.get_stats()["/deprecated"]["deprecated_hits"] == 2

    tracking.reset_stats()
    assert tracking.get_stats() == {}


def test_deprecation_date_alone_counts_as_deprecated_hit():
    app = FastAPI()

    @app.get(
        "/dated",
        deprecation_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    def dated():
        return {"ok": True}

    tracking = DeprecationTrackingMiddleware(app)
    StarletteTestClient(tracking).get("/dated")
    assert tracking.get_stats()["/dated"] == {
        "deprecated_hits": 1,
        "sunset_hits": 0,
    }


def test_naive_datetime_treated_as_utc():
    app = FastAPI()

    @app.get(
        "/items",
        deprecated=True,
        sunset=datetime(2026, 1, 1, 0, 0, 0),
        deprecation_date=datetime(2025, 1, 1, 0, 0, 0),
    )
    def read_items():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/items")
    assert response.headers["deprecation"] == "Wed, 01 Jan 2025 00:00:00 GMT"
    assert response.headers["sunset"] == "Thu, 01 Jan 2026 00:00:00 GMT"
    operation = client.app.openapi()["paths"]["/items"]["get"]
    assert operation["x-sunset"].startswith("2026-01-01T00:00:00")
    assert operation["x-deprecation-date"].startswith("2025-01-01T00:00:00")
