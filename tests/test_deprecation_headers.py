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

    client = TestClient(app)
    response = client.get("/old")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "sunset" not in response.headers


def test_sunset_emits_rfc7231_header_and_openapi():
    sunset = _dt(2026, 12, 31)
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=sunset)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Thu, 31 Dec 2026 00:00:00 GMT"

    schema = app.openapi()
    operation = schema["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-sunset"] == sunset.isoformat()


def test_deprecation_date_takes_precedence_over_deprecated_true():
    dep_date = _dt(2025, 6, 1)
    app = FastAPI()

    @app.get("/old", deprecated=True, deprecation_date=dep_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "Sun, 01 Jun 2025 00:00:00 GMT"

    schema = app.openapi()
    operation = schema["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-deprecation-date"] == dep_date.isoformat()


def test_deprecation_date_alone_marks_deprecated_in_openapi():
    dep_date = _dt(2025, 1, 15)
    app = FastAPI()

    @app.get("/old", deprecation_date=dep_date)
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "Wed, 15 Jan 2025 00:00:00 GMT"

    schema = app.openapi()
    operation = schema["paths"]["/old"]["get"]
    assert operation["deprecated"] is True
    assert operation["x-deprecation-date"] == dep_date.isoformat()


def test_successor_url_relative_and_absolute():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2/items")
    def old_rel():
        return {"ok": True}

    @app.get(
        "/legacy",
        deprecated=True,
        successor_url="https://api.example.com/v2/legacy",
    )
    def old_abs():
        return {"ok": True}

    client = TestClient(app)
    rel = client.get("/old")
    assert rel.headers["link"] == '</v2/items>; rel="successor-version"'

    abs_resp = client.get("/legacy")
    assert (
        abs_resp.headers["link"]
        == '<https://api.example.com/v2/legacy>; rel="successor-version"'
    )

    schema = app.openapi()
    assert schema["paths"]["/old"]["get"]["x-successor-url"] == "/v2/items"
    assert (
        schema["paths"]["/legacy"]["get"]["x-successor-url"]
        == "https://api.example.com/v2/legacy"
    )


def test_preserves_existing_deprecation_and_sunset_headers():
    app = FastAPI()

    @app.get("/old", deprecated=True, sunset=_dt(2030, 1, 1))
    def old(response: Response):
        response.headers["Deprecation"] = "custom-dep"
        response.headers["Sunset"] = "custom-sunset"
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["deprecation"] == "custom-dep"
    assert response.headers["sunset"] == "custom-sunset"


def test_merges_existing_link_header():
    app = FastAPI()

    @app.get("/old", deprecated=True, successor_url="/v2")
    def old(response: Response):
        response.headers["Link"] = '</docs>; rel="describedby"'
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert (
        response.headers["link"]
        == '</docs>; rel="describedby", </v2>; rel="successor-version"'
    )


def test_router_and_include_router_inheritance():
    sunset_router = _dt(2027, 1, 1)
    sunset_include = _dt(2028, 1, 1)
    dep_app = _dt(2024, 1, 1)

    app = FastAPI(deprecation_date=dep_app)
    router = APIRouter(sunset=sunset_router)

    @router.get("/from-router")
    def from_router():
        return {"ok": True}

    @router.get("/route-override", sunset=_dt(2029, 6, 1))
    def route_override():
        return {"ok": True}

    app.include_router(router, prefix="/api", sunset=sunset_include)

    client = TestClient(app)

    # include_router sunset overrides included router's default
    r1 = client.get("/api/from-router")
    assert r1.headers["sunset"] == "Sat, 01 Jan 2028 00:00:00 GMT"
    assert r1.headers["deprecation"] == "Mon, 01 Jan 2024 00:00:00 GMT"

    # route-level sunset wins
    r2 = client.get("/api/route-override")
    assert r2.headers["sunset"] == "Fri, 01 Jun 2029 00:00:00 GMT"


def test_nested_router_nearest_wins():
    inner = APIRouter(sunset=_dt(2031, 1, 1))
    outer = APIRouter(sunset=_dt(2030, 1, 1))

    @inner.get("/item")
    def item():
        return {"ok": True}

    outer.include_router(inner, prefix="/inner")
    app = FastAPI()
    app.include_router(outer, prefix="/outer", sunset=_dt(2029, 1, 1))

    client = TestClient(app)
    response = client.get("/outer/inner/item")
    # nearest is inner router default (no include override on inner include)
    assert response.headers["sunset"] == "Wed, 01 Jan 2031 00:00:00 GMT"


def test_fastapi_constructor_defaults_propagate():
    app = FastAPI(
        deprecated=True,
        sunset=_dt(2035, 1, 1),
        successor_url="/v2",
    )

    @app.get("/x")
    def x():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/x")
    assert response.headers["deprecation"] == "true"
    assert response.headers["sunset"] == "Mon, 01 Jan 2035 00:00:00 GMT"
    assert response.headers["link"] == '</v2>; rel="successor-version"'


def test_deprecation_tracking_middleware():
    app = FastAPI()
    app.add_middleware(DeprecationTrackingMiddleware)

    @app.get("/deprecated", deprecated=True)
    def deprecated_route():
        return {"ok": True}

    @app.get("/sunset-only", sunset=_dt(2030, 1, 1))
    def sunset_route():
        return {"ok": True}

    @app.get("/both", deprecated=True, sunset=_dt(2030, 1, 1))
    def both():
        return {"ok": True}

    @app.get("/ok")
    def ok():
        return {"ok": True}

    client = TestClient(app)
    client.get("/deprecated")
    client.get("/deprecated")
    client.get("/sunset-only")
    client.get("/both")
    client.get("/ok")

    mw = _find_deprecation_middleware(app)
    stats = mw.get_stats()
    assert stats["/deprecated"]["deprecated_hits"] == 2
    assert stats["/deprecated"]["sunset_hits"] == 0
    assert stats["/sunset-only"]["deprecated_hits"] == 0
    assert stats["/sunset-only"]["sunset_hits"] == 1
    assert stats["/both"]["deprecated_hits"] == 1
    assert stats["/both"]["sunset_hits"] == 1
    assert "/ok" not in stats

    copied = mw.get_stats()
    copied["/deprecated"]["deprecated_hits"] = 999
    assert mw.get_stats()["/deprecated"]["deprecated_hits"] == 2

    mw.reset_stats()
    assert mw.get_stats() == {}


def test_deprecation_tracking_ignores_non_http_scope():
    recorded: list[str] = []

    async def inner(scope, receive, send):
        recorded.append(scope["type"])

    mw = DeprecationTrackingMiddleware(inner)

    async def run():
        await mw({"type": "websocket", "path": "/ws"}, None, None)
        await mw({"type": "lifespan"}, None, None)

    import anyio

    anyio.run(run)
    assert recorded == ["websocket", "lifespan"]
    assert mw.get_stats() == {}


def test_naive_datetime_treated_as_utc():
    app = FastAPI()

    @app.get("/old", sunset=datetime(2026, 1, 1), deprecation_date=datetime(2025, 1, 1))
    def old():
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/old")
    assert response.headers["sunset"] == "Thu, 01 Jan 2026 00:00:00 GMT"
    assert response.headers["deprecation"] == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_include_router_overrides_included_router_defaults():
    router = APIRouter(deprecated=True, successor_url="/old-successor")

    @router.get("/x")
    def x():
        return {"ok": True}

    app = FastAPI()
    app.include_router(
        router,
        deprecated=False,
        successor_url="/new-successor",
        deprecation_date=_dt(2025, 5, 5),
    )

    client = TestClient(app)
    response = client.get("/x")
    # include_router deprecation_date applies; deprecated=False means no "true"
    assert response.headers["deprecation"] == "Mon, 05 May 2025 00:00:00 GMT"
    assert response.headers["link"] == '</new-successor>; rel="successor-version"'


def _find_deprecation_middleware(app: FastAPI) -> DeprecationTrackingMiddleware:
    # After TestClient runs, middleware is wrapped; walk the ASGI stack.
    current = app.middleware_stack
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, DeprecationTrackingMiddleware):
            return current
        current = getattr(current, "app", None)
    # Fallback: build stack if needed
    app.middleware_stack = app.build_middleware_stack()
    current = app.middleware_stack
    seen.clear()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, DeprecationTrackingMiddleware):
            return current
        current = getattr(current, "app", None)
    raise AssertionError("DeprecationTrackingMiddleware not found")
