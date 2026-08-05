from datetime import datetime, timezone

from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.testclient import TestClient


def _dt(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=timezone.utc)


def test_deprecated_emits_deprecation_true_header():
    app = FastAPI()

    @app.get("/old", deprecated=True)
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers


def test_sunset_emits_rfc7231_and_openapi_x_sunset():
    sunset = _dt(2026, 12, 31)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Thu, 31 Dec 2026 00:00:00 GMT"

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    dep_date = _dt(2025, 1, 15)
    app = FastAPI()

    @app.get("/old", deprecated=True, deprecation_date=dep_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "Wed, 15 Jan 2025 00:00:00 GMT"

    operation = client.get("/openapi.json").json()["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-deprecation-date"] == dep_date.isoformat()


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


def test_absolute_successor_url():
    app = FastAPI()

    @app.get(
        "/old",
        deprecated=True,
        successor_url="https://api.example.com/v2/items",
    )
    def old():
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert (
        response.headers["link"]
        == '<https://api.example.com/v2/items>; rel="successor-version"'
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=_dt(2026, 1, 1))
    def old(response: Response):
        response.headers["Deprecation"] = "Sat, 01 Jan 2000 00:00:00 GMT"
        response.headers["Sunset"] = "Sat, 01 Jan 2000 00:00:00 GMT"
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert response.headers["deprecation"] == "Sat, 01 Jan 2000 00:00:00 GMT"
    assert response.headers["sunset"] == "Sat, 01 Jan 2000 00:00:00 GMT"


def test_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2")
    def old(response: Response):
        response.headers["Link"] = '<https://example.com/docs>; rel="help"'
        return {"ok": True}

    response = TestClient(app).get("/old")
    assert (
        response.headers["link"]
        == '<https://example.com/docs>; rel="help", </v2>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance():
    sunset_router = _dt(2027, 6, 1)
    sunset_include = _dt(2028, 6, 1)
    router = APIRouter(deprecated=True, sunset=sunset_router)

    @router.get("/a")
    def a():
        return {"a": True}

    @router.get("/b", sunset=_dt(2029, 1, 1))
    def b():
        return {"b": True}

    app = FastAPI()
    app.include_router(router, prefix="/api", sunset=sunset_include)

    client = TestClient(app)

    response_a = client.get("/api/a")
    # include_router sunset overrides included router default when route omits
    assert response_a.headers["deprecation"] == "true"
    assert response_a.headers["sunset"] == "Thu, 01 Jun 2028 00:00:00 GMT"

    response_b = client.get("/api/b")
    # route-level sunset wins
    assert response_b.headers["sunset"] == "Mon, 01 Jan 2029 00:00:00 GMT"


def test_fastapi_constructor_defaults():
    app = FastAPI(
        deprecated=True,
        sunset=_dt(2030, 1, 1),
        successor_url="/v2",
    )

    @app.get("/x")
    def x():
        return {"x": True}

    response = TestClient(app).get("/x")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Tue, 01 Jan 2030 00:00:00 GMT"
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_nested_router_nearest_wins():
    inner = APIRouter(sunset=_dt(2027, 1, 1))

    @inner.get("/item")
    def item():
        return {"ok": True}

    middle = APIRouter(sunset=_dt(2028, 1, 1))
    middle.include_router(inner, sunset=_dt(2026, 1, 1))

    app = FastAPI(sunset=_dt(2029, 1, 1))
    app.include_router(middle, prefix="/api")

    response = TestClient(app).get("/api/item")
    # nearest include_router param (inner include) wins
    assert response.headers["sunset"] == "Thu, 01 Jan 2026 00:00:00 GMT"


def test_deprecation_tracking_middleware():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=_dt(2026, 1, 1))
    def old():
        return {"ok": True}

    @app.get("/dated", deprecation_date=_dt(2025, 1, 1))
    def dated():
        return {"ok": True}

    @app.get("/fine")
    def fine():
        return {"ok": True}

    tracking = DeprecationTrackingMiddleware(app)
    client = TestClient(tracking)

    assert client.get("/old").status_code == 200
    assert client.get("/old").status_code == 200
    assert client.get("/dated").status_code == 200
    assert client.get("/fine").status_code == 200

    stats = tracking.get_stats()
    assert stats["/old"]["deprecated_hits"] == 2
    assert stats["/old"]["sunset_hits"] == 2
    assert stats["/dated"]["deprecated_hits"] == 1
    assert stats["/dated"]["sunset_hits"] == 0
    assert "/fine" not in stats

    copied = tracking.get_stats()
    copied["/old"]["deprecated_hits"] = 999
    assert tracking.get_stats()["/old"]["deprecated_hits"] == 2

    tracking.reset_stats()
    assert tracking.get_stats() == {}


def test_middleware_skips_websocket():
    from starlette.websockets import WebSocket

    app = FastAPI()

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        await websocket.close()

    tracking = DeprecationTrackingMiddleware(app)
    client = TestClient(tracking)
    with client.websocket_connect("/ws") as websocket:
        pass
    assert tracking.get_stats() == {}
