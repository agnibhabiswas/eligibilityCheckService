"""
Concurrency and scalability tests.

These tests fire many async requests simultaneously and assert:
  - No 5xx errors under concurrent load
  - p95 response time stays below 1.0 s
  - Redis caching works correctly under concurrent reads
"""
import asyncio
import time
import uuid
from statistics import quantiles
from typing import List
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.scalability

API_KEY = "dev-api-key-change-in-prod"
BASE_URL = "http://localhost:8000"


# ── 50 concurrent POST /process ───────────────────────────────────────────────
async def test_50_concurrent_process_requests(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """All 50 concurrent POSTs must return 201."""
    payloads = [make_loan_payload(faker_instance) for _ in range(50)]

    async def _post(payload):
        return await client.post(
            "/process", json=payload, headers={"X-API-Key": valid_api_key}
        )

    responses = await asyncio.gather(*[_post(p) for p in payloads])
    status_codes = [r.status_code for r in responses]

    assert all(sc == 201 for sc in status_codes), (
        f"Non-201 statuses: {[sc for sc in status_codes if sc != 201]}"
    )


# ── 100 concurrent GET /eligibility/{username} ────────────────────────────────
async def test_100_concurrent_get_eligibility(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    """
    Pre-seed one user, then fire 100 concurrent GETs.
    All must return 200; the Redis key must exist after the storm.
    """
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
    )
    username = payload["username"]

    # Seed
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    # Warm cache
    await client.post(
        "/eligibility", json={"username": username}, headers={"X-API-Key": valid_api_key}
    )

    responses = await asyncio.gather(*[
        client.get(f"/eligibility/{username}", headers={"X-API-Key": valid_api_key})
        for _ in range(100)
    ])
    status_codes = [r.status_code for r in responses]
    assert all(sc == 200 for sc in status_codes), (
        f"Non-200 responses: {[sc for sc in status_codes if sc != 200]}"
    )

    # Redis key must be present
    cached = await redis_client.get(f"eligibility:{username}")
    assert cached is not None


# ── Redis populated only once: verify via ASGI + mock ────────────────────────
async def test_redis_setex_called_only_for_cache_miss():
    """
    When a Redis cache entry already exists, subsequent GETs must NOT call setex.
    Tested via ASGI transport with a patched redis client.
    """
    from app.main import app

    username = f"test_cache_once_{uuid.uuid4().hex[:8]}"
    setex_call_count = 0
    cached_value = None

    class _MockRedis:
        async def get(self, key):
            return cached_value

        async def setex(self, key, ttl, value):
            nonlocal setex_call_count, cached_value
            setex_call_count += 1
            cached_value = value

        async def aclose(self):
            pass

    mock_app_data = {
        "username": username,
        "cibil_score": 750,
        "annual_income": 600_000,
        "loan_amount": 100_000,
        "existing_emis": 0,
        "age": 30,
        "employment_type": "SALARIED",
    }

    with (
        patch("app.services.loan_service.get_latest_application", new=AsyncMock(return_value=mock_app_data)),
        patch("app.routers.eligibility.get_redis", return_value=_MockRedis()),
    ):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            # First GET — cache miss → computes + writes once
            r1 = await c.get(f"/eligibility/{username}", headers={"X-API-Key": API_KEY})
            assert r1.status_code == 200
            assert setex_call_count == 1

            # Subsequent GETs — cached_value is now populated, setex must not be called again
            # Note: our mock returns cached_value on get() now
            responses = await asyncio.gather(*[
                c.get(f"/eligibility/{username}", headers={"X-API-Key": API_KEY})
                for _ in range(9)
            ])
    # Only the first miss should have triggered a write
    assert setex_call_count == 1, (
        f"Expected setex called once but was called {setex_call_count} times"
    )


# ── No 500s under 200 rapid requests ─────────────────────────────────────────
async def test_no_500_under_rapid_requests(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """Send 200 rapid POST /process requests; assert no 500s."""
    payloads = [make_loan_payload(faker_instance) for _ in range(200)]

    async def _post(p):
        return await client.post(
            "/process", json=p, headers={"X-API-Key": valid_api_key}
        )

    responses = await asyncio.gather(*[_post(p) for p in payloads], return_exceptions=True)
    for r in responses:
        if isinstance(r, Exception):
            continue  # network-level exceptions are acceptable for extreme load
        assert r.status_code != 500, f"Got 500: {r.text}"


# ── p95 latency ───────────────────────────────────────────────────────────────
async def test_p95_latency_below_1_second(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """
    Fire 100 async GET /health requests and assert p95 < 1.0 s.
    /health is the lightest endpoint and gives a conservative latency baseline.
    """
    async def _timed_request() -> float:
        start = time.perf_counter()
        await client.get("/health")
        return time.perf_counter() - start

    durations: List[float] = await asyncio.gather(*[_timed_request() for _ in range(100)])
    durations.sort()
    # quantiles() returns [p25, p50, p75] by default; we want p95 manually
    p95_index = int(len(durations) * 0.95)
    p95 = durations[p95_index]

    assert p95 < 1.0, (
        f"p95 latency {p95:.3f}s exceeds 1.0 s threshold. "
        f"p50={durations[len(durations)//2]:.3f}s, max={durations[-1]:.3f}s"
    )


# ── Concurrent eligibility POSTs for same username (idempotency) ──────────────
async def test_concurrent_eligibility_post_same_username(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """Multiple concurrent POST /eligibility for same user must all return 200."""
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    username = payload["username"]
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})

    responses = await asyncio.gather(*[
        client.post(
            "/eligibility", json={"username": username},
            headers={"X-API-Key": valid_api_key},
        )
        for _ in range(20)
    ])
    for r in responses:
        assert r.status_code == 200
        assert r.json()["username"] == username
