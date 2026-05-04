"""
Integration tests for GET /health.
"""
import pytest
from unittest.mock import AsyncMock, patch

import httpx

pytestmark = pytest.mark.integration


# ── Happy path (live stack) ───────────────────────────────────────────────────
async def test_health_all_services_up(client):
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["postgres"] == "ok"
    assert body["redis"] == "ok"


async def test_health_response_schema(client):
    response = await client.get("/health")
    body = response.json()
    assert set(body.keys()) == {"status", "postgres", "redis"}
    assert body["status"] in ("ok", "error")
    assert body["postgres"] in ("ok", "error")
    assert body["redis"] in ("ok", "error")


# ── Simulated Redis failure ───────────────────────────────────────────────────
async def test_health_redis_down_reports_error(valid_api_key):
    """Patch check_redis_health to raise ConnectionError; assert redis='error'."""
    with patch(
        "app.main.check_redis_health",
        new=AsyncMock(side_effect=ConnectionError("redis unreachable")),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_get_app()),
            base_url="http://test",
        ) as c:
            r = await c.get("/health")

    assert r.status_code == 200
    assert r.json()["redis"] == "error"


async def test_health_redis_down_postgres_still_ok(valid_api_key):
    """Even when Redis is down, postgres should still be checked independently."""
    with patch(
        "app.main.check_redis_health",
        new=AsyncMock(return_value=False),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_get_app()),
            base_url="http://test",
        ) as c:
            r = await c.get("/health")

    body = r.json()
    assert body["redis"] == "error"
    assert body["status"] == "ok"


# ── Simulated Postgres failure ────────────────────────────────────────────────
async def test_health_postgres_down_reports_error():
    """Patch check_postgres_health to raise OperationalError; assert postgres='error'."""
    with patch(
        "app.main.check_postgres_health",
        new=AsyncMock(side_effect=Exception("could not connect to server")),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_get_app()),
            base_url="http://test",
        ) as c:
            r = await c.get("/health")

    assert r.status_code == 200
    assert r.json()["postgres"] == "error"


async def test_health_both_down():
    with (
        patch("app.main.check_postgres_health", new=AsyncMock(return_value=False)),
        patch("app.main.check_redis_health", new=AsyncMock(return_value=False)),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_get_app()),
            base_url="http://test",
        ) as c:
            r = await c.get("/health")

    body = r.json()
    assert body["postgres"] == "error"
    assert body["redis"] == "error"
    # Top-level status is still "ok" — the endpoint itself is alive
    assert body["status"] == "ok"


# ── Private helper ────────────────────────────────────────────────────────────
def _get_app():
    from app.main import app
    return app
