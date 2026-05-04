"""
Chaos / negative / resilience tests.

All tests use FastAPI's ASGI transport so we can inject faults via
unittest.mock without needing a running server.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.chaos

API_KEY = "dev-api-key-change-in-prod"


@pytest.fixture
def app():
    from app.main import app as _app
    return _app


@pytest.fixture
def fake_faker():
    from faker import Faker
    return Faker()


def _client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


# ── Helper: minimal valid DB record ──────────────────────────────────────────
def _db_record(username: str) -> dict:
    return {
        "username": username,
        "cibil_score": 750,
        "annual_income": 600_000.0,
        "loan_amount": 100_000.0,
        "loan_tenure_months": 60,
        "employment_type": "SALARIED",
        "existing_emis": 0.0,
        "age": 30,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Redis failure — graceful degradation
# ══════════════════════════════════════════════════════════════════════════════

async def test_redis_timeout_graceful_degradation(app, fake_faker):
    """
    When Redis raises TimeoutError on every operation, /eligibility must
    still return 200 — falling back to Postgres computation, not caching.
    """
    username = f"test_chaos_{uuid.uuid4().hex[:8]}"

    class _FailingRedis:
        async def get(self, key):
            raise TimeoutError("Redis timed out")

        async def setex(self, key, ttl, value):
            raise TimeoutError("Redis timed out")

        async def aclose(self):
            pass

    with (
        patch("app.services.loan_service.get_latest_application",
              new=AsyncMock(return_value=_db_record(username))),
        patch("app.routers.eligibility.get_redis", return_value=_FailingRedis()),
    ):
        async with _client(app) as c:
            r = await c.post(
                "/eligibility",
                json={"username": username},
                headers={"X-API-Key": API_KEY},
            )

    assert r.status_code == 200, f"Expected 200 on Redis failure, got {r.status_code}"
    body = r.json()
    assert "eligible" in body


async def test_redis_timeout_on_get_falls_through_to_compute(app, fake_faker):
    """GET /eligibility/{username} must return 200 even when Redis.get raises."""
    username = f"test_chaos_{uuid.uuid4().hex[:8]}"

    class _FailingRedisGet:
        async def get(self, key):
            raise TimeoutError("Redis get timed out")

        async def setex(self, key, ttl, value):
            pass  # set succeeds (doesn't matter, already logged warning)

        async def aclose(self):
            pass

    with (
        patch("app.services.loan_service.get_latest_application",
              new=AsyncMock(return_value=_db_record(username))),
        patch("app.routers.eligibility.get_redis", return_value=_FailingRedisGet()),
    ):
        async with _client(app) as c:
            r = await c.get(
                f"/eligibility/{username}",
                headers={"X-API-Key": API_KEY},
            )

    assert r.status_code == 200
    assert r.json()["source"] == "computed"


# ══════════════════════════════════════════════════════════════════════════════
# Postgres failure
# ══════════════════════════════════════════════════════════════════════════════

async def test_postgres_failure_returns_503_or_500(app, fake_faker):
    """When Postgres raises OperationalError on save, endpoint returns 500."""
    payload = make_loan_payload(fake_faker)

    with patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(side_effect=Exception("could not connect to server")),
    ):
        async with _client(app) as c:
            r = await c.post(
                "/process", json=payload, headers={"X-API-Key": API_KEY}
            )

    assert r.status_code in (500, 503)


# ══════════════════════════════════════════════════════════════════════════════
# Malformed / invalid inputs
# ══════════════════════════════════════════════════════════════════════════════

async def test_malformed_json_body_returns_422(app):
    """Raw non-JSON body must trigger a 422 Unprocessable Entity."""
    async with _client(app) as c:
        r = await c.post(
            "/process",
            content=b"this is not json at all }{",
            headers={"X-API-Key": API_KEY, "Content-Type": "application/json"},
        )
    assert r.status_code == 422


async def test_extra_unknown_fields_are_stripped(app, fake_faker):
    """
    Pydantic extra='ignore': extra keys must be silently dropped, request succeeds.
    """
    payload = make_loan_payload(fake_faker)
    payload["extra_unknown_key"] = "should_be_ignored"
    payload["another_key"] = 99999

    with patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(return_value=None),
    ):
        async with _client(app) as c:
            r = await c.post(
                "/process", json=payload, headers={"X-API-Key": API_KEY}
            )

    assert r.status_code == 201
    body = r.json()
    assert "extra_unknown_key" not in body
    assert "another_key" not in body


async def test_extremely_long_username_returns_422(app):
    """Username over 255 chars must be rejected with 422."""
    long_username = "test_" + "a" * 10_000
    payload = {
        "username": long_username,
        "loan_id": str(uuid.uuid4()),
        "cibil_score": 750,
        "annual_income": 500_000.0,
        "loan_amount": 100_000.0,
        "loan_tenure_months": 60,
        "employment_type": "SALARIED",
        "existing_emis": 0.0,
        "age": 30,
    }
    async with _client(app) as c:
        r = await c.post(
            "/process", json=payload, headers={"X-API-Key": API_KEY}
        )
    assert r.status_code == 422


async def test_negative_cibil_score_returns_422(app):
    """Negative CIBIL is below Pydantic's ge=300 bound → 422."""
    payload = {
        "username": "test_neg_cibil",
        "loan_id": str(uuid.uuid4()),
        "cibil_score": -100,
        "annual_income": 500_000.0,
        "loan_amount": 100_000.0,
        "loan_tenure_months": 60,
        "employment_type": "SALARIED",
        "age": 30,
    }
    async with _client(app) as c:
        r = await c.post(
            "/process", json=payload, headers={"X-API-Key": API_KEY}
        )
    assert r.status_code == 422


# ══════════════════════════════════════════════════════════════════════════════
# Concurrent writes for same username
# ══════════════════════════════════════════════════════════════════════════════

async def test_concurrent_writes_same_username_no_data_race(
    client, valid_api_key, faker_instance, db_session, cleanup_test_records
):
    """
    Two concurrent POSTs for the same username with different loan_ids must
    both succeed (201) and leave exactly 2 records in the DB.
    """
    import asyncio
    username = f"test_concurrent_{uuid.uuid4().hex[:8]}"

    p1 = make_loan_payload(faker_instance, {"username": username})
    p2 = make_loan_payload(faker_instance, {"username": username})

    r1, r2 = await asyncio.gather(
        client.post("/process", json=p1, headers={"X-API-Key": valid_api_key}),
        client.post("/process", json=p2, headers={"X-API-Key": valid_api_key}),
    )

    assert r1.status_code == 201
    assert r2.status_code == 201

    count = await db_session.fetchval(
        "SELECT COUNT(*) FROM loan_applications WHERE username = $1", username
    )
    assert count == 2, f"Expected 2 records for concurrent inserts, got {count}"
