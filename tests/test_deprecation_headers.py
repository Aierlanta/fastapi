from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, Response
from fastapi.deprecation import format_rfc7231_datetime, successor_version_link
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient


def test_deprecated_true_emits_deprecation_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers
    assert "link" not in response.headers


def test_sunset_emits_sunset_header_and_openapi():
    sunset = datetime(2030, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_rfc7231_datetime(sunset)

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2024, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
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
    assert response.headers["deprecation"] == format_rfc7231_datetime(deprecation_date)

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-deprecation-date"] == deprecation_date.isoformat()


def test_successor_url_emits_link_and_openapi():
    app = FastAPI()

    @app.get("/v1/items", deprecated=True, successor_url="/v2/items")
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/v1/items")
    assert response.headers["link"] == successor_version_link("/v2/items")

    operation = client.get("/openapi.json").json()["paths"]["/v1/items"]["get"]
    assert operation["x-successor-url"] == "/v2/items"


def test_absolute_successor_url():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="https://api.example.com/v2",
    )
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["link"] == successor_version_link(
        "https://api.example.com/v2"
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=datetime(2030, 1, 1, tzinfo=timezone.utc))
    def old(response: Response):
        response.headers["Deprecation"] = "Sat, 01 Jun 2024 00:00:00 GMT"
        response.headers["Sunset"] = "Wed, 01 Jan 2025 00:00:00 GMT"
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["deprecation"] == "Sat, 01 Jun 2024 00:00:00 GMT"
    assert response.headers["sunset"] == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2")
    def old(response: Response):
        response.headers["Link"] = '</docs>; rel="service-doc"'
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["link"] == (
        '</docs>; rel="service-doc", ' + successor_version_link("/v2")
    )


def test_router_and_include_router_inheritance():
    sunset = datetime(2031, 1, 1, tzinfo=timezone.utc)
    router = APIRouter(deprecated=True, sunset=sunset, successor_url="/v2")

    @router.get("/items")
    def read_items():
        return []

    app = FastAPI()
    app.include_router(router, prefix="/api")

    client = TestClient(app)
    response = client.get("/api/items")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_rfc7231_datetime(sunset)
    assert response.headers["link"] == successor_version_link("/v2")

    operation = client.get("/openapi.json").json()["paths"]["/api/items"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()
    assert operation["x-successor-url"] == "/v2"


def test_include_router_overrides_included_router_defaults():
    router = APIRouter(
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
        successor_url="/from-router",
    )

    @router.get("/items")
    def read_items():
        return []

    override_sunset = datetime(2035, 5, 5, tzinfo=timezone.utc)
    app = FastAPI()
    app.include_router(
        router,
        prefix="/api",
        sunset=override_sunset,
        successor_url="/from-include",
    )

    response = TestClient(app).get("/api/items")
    assert response.headers["sunset"] == format_rfc7231_datetime(override_sunset)
    assert response.headers["link"] == successor_version_link("/from-include")


def test_route_level_overrides_ancestors():
    router = APIRouter(
        deprecated=True,
        sunset=datetime(2030, 1, 1, tzinfo=timezone.utc),
        successor_url="/router",
    )
    route_sunset = datetime(2040, 1, 1, tzinfo=timezone.utc)

    @router.get(
        "/items",
        sunset=route_sunset,
        successor_url="/route",
        deprecation_date=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )
    def read_items():
        return []

    app = FastAPI()
    app.include_router(
        router,
        sunset=datetime(2035, 1, 1, tzinfo=timezone.utc),
        successor_url="/include",
    )

    response = TestClient(app).get("/items")
    assert response.headers["sunset"] == format_rfc7231_datetime(route_sunset)
    assert response.headers["link"] == successor_version_link("/route")
    assert response.headers["deprecation"] == format_rfc7231_datetime(
        datetime(2020, 1, 1, tzinfo=timezone.utc)
    )


def test_app_level_defaults_inherited():
    sunset = datetime(2032, 2, 2, tzinfo=timezone.utc)
    app = FastAPI(
        deprecated=True,
        sunset=sunset,
        successor_url="/v2",
        deprecation_date=datetime(2022, 2, 2, tzinfo=timezone.utc),
    )

    @app.get("/legacy")
    def legacy():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/legacy")
    assert response.headers["deprecation"] == format_rfc7231_datetime(
        datetime(2022, 2, 2, tzinfo=timezone.utc)
    )
    assert response.headers["sunset"] == format_rfc7231_datetime(sunset)
    assert response.headers["link"] == successor_version_link("/v2")

    operation = client.get("/openapi.json").json()["paths"]["/legacy"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()
    assert (
        operation["x-deprecation-date"]
        == datetime(2022, 2, 2, tzinfo=timezone.utc).isoformat()
    )
    assert operation["x-successor-url"] == "/v2"


def test_nested_router_nearest_wins():
    inner = APIRouter(sunset=datetime(2030, 1, 1, tzinfo=timezone.utc))
    outer = APIRouter(sunset=datetime(2040, 1, 1, tzinfo=timezone.utc))

    @inner.get("/x")
    def read_x():
        return {"ok": True}

    outer.include_router(inner, prefix="/inner")
    app = FastAPI()
    app.include_router(outer, prefix="/outer")

    response = TestClient(app).get("/outer/inner/x")
    # Inner router is nearer than outer when route omits the value.
    assert response.headers["sunset"] == format_rfc7231_datetime(
        datetime(2030, 1, 1, tzinfo=timezone.utc)
    )


def test_deprecation_tracking_middleware():
    held: list[DeprecationTrackingMiddleware] = []

    class Capture(DeprecationTrackingMiddleware):
        def __init__(self, app):  # type: ignore[no-untyped-def]
            super().__init__(app)
            held.append(self)

    app = FastAPI()
    app.add_middleware(Capture)

    @app.get("/old", deprecated=True, sunset=datetime(2030, 1, 1, tzinfo=timezone.utc))
    def old():
        return {"ok": True}

    @app.get("/fine")
    def fine():
        return {"ok": True}

    client = TestClient(app)
    client.get("/old")
    client.get("/old")
    client.get("/fine")

    mw = held[0]

    # Non-http scopes must not be tracked; invoke middleware directly.
    async def _run_websocket_scope() -> None:
        async def receive() -> dict:
            return {"type": "websocket.disconnect", "code": 1000}

        async def send(message: dict) -> None:
            return None

        await mw(
            {"type": "websocket", "path": "/ws", "headers": []},
            receive,
            send,
        )

    import anyio

    anyio.run(_run_websocket_scope)

    stats = mw.get_stats()
    assert stats["/old"] == {"deprecated_hits": 2, "sunset_hits": 2}
    assert "/fine" not in stats
    assert "/ws" not in stats

    # copy semantics
    stats["/old"]["deprecated_hits"] = 99
    assert mw.get_stats()["/old"]["deprecated_hits"] == 2

    mw.reset_stats()
    assert mw.get_stats() == {}


def test_deprecation_date_only_counts_as_deprecated_hit():
    held: list[DeprecationTrackingMiddleware] = []

    class Capture(DeprecationTrackingMiddleware):
        def __init__(self, app):  # type: ignore[no-untyped-def]
            super().__init__(app)
            held.append(self)

    app = FastAPI()
    app.add_middleware(Capture)

    @app.get(
        "/dated",
        deprecation_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    def dated():
        return {"ok": True}

    TestClient(app).get("/dated")
    assert held[0].get_stats()["/dated"] == {
        "deprecated_hits": 1,
        "sunset_hits": 0,
    }
