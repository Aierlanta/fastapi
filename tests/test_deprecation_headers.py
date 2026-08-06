from datetime import datetime, timezone
from email.utils import format_datetime

from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient


def test_deprecated_emits_deprecation_true_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers


def test_sunset_emits_rfc7231_header_and_openapi():
    sunset = datetime(2030, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_datetime(sunset, usegmt=True)

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    deprecation_date = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecated=True, deprecation_date=deprecation_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == format_datetime(
        deprecation_date, usegmt=True
    )
    assert response.headers["deprecation"] != "true"

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["x-deprecation-date"] == deprecation_date.isoformat()
    assert operation["deprecated"] is True


def test_successor_url_emits_link_and_openapi():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2/items")
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["link"] == '</v2/items>; rel="successor-version"'

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["x-successor-url"] == "/v2/items"


def test_successor_url_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="https://example.com/v2")
    def old(response: Response):
        response.headers["Link"] = '<https://example.com/docs>; rel="describedby"'
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert (
        response.headers["link"]
        == '<https://example.com/docs>; rel="describedby", '
        '<https://example.com/v2>; rel="successor-version"'
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    sunset = datetime(2031, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        sunset=sunset,
        deprecation_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    def old(response: Response):
        response.headers["Deprecation"] = "custom"
        response.headers["Sunset"] = "custom-sunset"
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["deprecation"] == "custom"
    assert response.headers["sunset"] == "custom-sunset"


def test_router_and_include_router_inheritance():
    sunset_router = datetime(2030, 5, 1, tzinfo=timezone.utc)
    sunset_include = datetime(2031, 5, 1, tzinfo=timezone.utc)
    router = APIRouter(deprecated=True, sunset=sunset_router)

    @router.get("/from-router")
    def from_router():
        return {"ok": True}

    @router.get("/route-override", sunset=datetime(2032, 1, 1, tzinfo=timezone.utc))
    def route_override():
        return {"ok": True}

    app = FastAPI()
    app.include_router(router, prefix="/api", sunset=sunset_include)

    client = TestClient(app)
    inherited = client.get("/api/from-router")
    assert inherited.headers["deprecation"] == "true"
    assert inherited.headers["sunset"] == format_datetime(sunset_include, usegmt=True)

    overridden = client.get("/api/route-override")
    assert overridden.headers["sunset"] == format_datetime(
        datetime(2032, 1, 1, tzinfo=timezone.utc), usegmt=True
    )


def test_fastapi_constructor_defaults_apply():
    sunset = datetime(2029, 12, 31, tzinfo=timezone.utc)
    app = FastAPI(deprecated=True, sunset=sunset, successor_url="/new")

    @app.get("/legacy")
    def legacy():
        return {"ok": True}

    response = TestClient(app).get("/legacy")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == format_datetime(sunset, usegmt=True)
    assert response.headers["link"] == '</new>; rel="successor-version"'


def test_deprecation_tracking_middleware():
    sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @app.get("/sunset-only", sunset=sunset)
    def sunset_route():
        return {"ok": True}

    @app.get("/normal")
    def normal_route():
        return {"ok": True}

    middleware = DeprecationTrackingMiddleware(app)
    client = TestClient(middleware)

    assert client.get("/deprecated").status_code == 200
    assert client.get("/deprecated").status_code == 200
    assert client.get("/sunset-only").status_code == 200
    assert client.get("/normal").status_code == 200

    stats = middleware.get_stats()
    assert stats["/deprecated"]["deprecated_hits"] == 2
    assert stats["/deprecated"]["sunset_hits"] == 0
    assert stats["/sunset-only"]["deprecated_hits"] == 0
    assert stats["/sunset-only"]["sunset_hits"] == 1
    assert "/normal" not in stats

    copied = middleware.get_stats()
    copied["/deprecated"]["deprecated_hits"] = 999
    assert middleware.get_stats()["/deprecated"]["deprecated_hits"] == 2

    middleware.reset_stats()
    assert middleware.get_stats() == {}


def test_deprecation_tracking_middleware_skips_non_http_scopes():
    async def asgi_app(scope, receive, send):
        if scope["type"] == "websocket":
            message = await receive()
            assert message["type"] == "websocket.connect"
            await send({"type": "websocket.accept"})
            await send({"type": "websocket.close", "code": 1000})

    middleware = DeprecationTrackingMiddleware(asgi_app)

    messages: list[dict] = []

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        messages.append(message)

    import anyio

    async def run():
        await middleware(
            {"type": "websocket", "path": "/ws", "headers": []},
            receive,
            send,
        )

    anyio.run(run)
    assert middleware.get_stats() == {}
    assert messages[0]["type"] == "websocket.accept"


def test_nested_include_nearest_wins_for_sunset():
    inner_sunset = datetime(2030, 1, 1, tzinfo=timezone.utc)
    outer_sunset = datetime(2035, 1, 1, tzinfo=timezone.utc)
    inner = APIRouter()

    @inner.get("/item")
    def item():
        return {"ok": True}

    mid = APIRouter()
    mid.include_router(inner, sunset=inner_sunset)

    app = FastAPI()
    app.include_router(mid, prefix="/api", sunset=outer_sunset)

    response = TestClient(app).get("/api/item")
    assert response.headers["sunset"] == format_datetime(inner_sunset, usegmt=True)


def test_deprecation_date_alone_emits_date_header():
    deprecation_date = datetime(2026, 1, 1, tzinfo=timezone.utc)
    app = FastAPI()

    @app.get("/old", deprecation_date=deprecation_date)
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["deprecation"] == format_datetime(
        deprecation_date, usegmt=True
    )
