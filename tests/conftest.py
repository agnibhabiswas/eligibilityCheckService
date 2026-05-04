"""
Global test fixtures.

Integration / e2e tests target the running service at http://localhost:8000.
Chaos tests use FastAPI's ASGI transport to inject dependency overrides.
"""
import asyncio
import os
import uuid
from typing import Any, Dict, Optional

import asyncpg
import httpx
import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from faker import Faker


@pytest.fixture(scope="session")
def event_loop():
    """Session-scoped event loop shared by all async session fixtures."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()

# ── Connection settings ───────────────────────────────────────────────────────
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
# asyncpg wants the plain postgresql:// scheme (no +asyncpg dialect prefix)
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/loandb"
)
TEST_REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379")


# ── Simple fixtures ───────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def faker_instance() -> Faker:
    return Faker()


@pytest.fixture(scope="session")
def valid_api_key() -> str:
    return os.getenv("API_KEY", "dev-api-key-change-in-prod")


@pytest.fixture(scope="session")
def invalid_api_key() -> str:
    return "totally-wrong-key-xyz-999"


# ── HTTP client (real service) ────────────────────────────────────────────────
@pytest_asyncio.fixture(scope="session")
async def client() -> httpx.AsyncClient:
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as c:
        yield c


# ── Payload helper (NOT a fixture — importable function) ─────────────────────
def make_loan_payload(faker: Faker, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return a valid loan application dict, optionally overriding specific fields."""
    payload: Dict[str, Any] = {
        "username": f"test_{faker.user_name()}_{faker.random_int(1000, 9999)}",
        "loan_id": str(uuid.uuid4()),
        "cibil_score": faker.random_int(700, 850),
        "annual_income": float(faker.random_int(400_000, 1_000_000)),
        "loan_amount": float(faker.random_int(50_000, 200_000)),
        "loan_tenure_months": faker.random_int(12, 120),
        "employment_type": "SALARIED",
        "existing_emis": float(faker.random_int(0, 5_000)),
        "age": faker.random_int(25, 55),
    }
    if overrides:
        payload.update(overrides)
    # Ensure loan_amount never exceeds 40 % of income unless caller explicitly set both
    if overrides is None or ("loan_amount" not in overrides and "annual_income" not in overrides):
        payload["loan_amount"] = min(payload["loan_amount"], payload["annual_income"] * 0.35)
    return payload


# ── Composite fixture: post + process ─────────────────────────────────────────
@pytest_asyncio.fixture
async def post_and_process(client: httpx.AsyncClient, valid_api_key: str, faker_instance: Faker):
    """Returns a callable that posts a loan payload and yields (payload, response)."""
    async def _inner(overrides: Optional[Dict[str, Any]] = None):
        payload = make_loan_payload(faker_instance, overrides)
        response = await client.post(
            "/process",
            json=payload,
            headers={"X-API-Key": valid_api_key},
        )
        return payload, response

    return _inner


# ── Direct DB connection (asyncpg) ────────────────────────────────────────────
@pytest_asyncio.fixture(scope="session")
async def db_session():
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    yield conn
    await conn.close()


# ── Direct Redis connection ───────────────────────────────────────────────────
@pytest_asyncio.fixture(scope="session")
async def redis_client():
    r = aioredis.from_url(TEST_REDIS_URL, decode_responses=True)
    yield r
    await r.aclose()


# ── Cleanup helper fixture ────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def cleanup_test_records(db_session, redis_client):
    """
    Wipe all rows / keys whose username starts with 'test_'.
    Tests that create records should include this fixture so that each test
    starts from a clean slate without depending on insertion order.
    """
    yield
    try:
        await db_session.execute(
            "DELETE FROM loan_applications WHERE username LIKE 'test_%'"
        )
    except Exception:
        pass
    try:
        keys = await redis_client.keys("eligibility:test_*")
        if keys:
            await redis_client.delete(*keys)
    except Exception:
        pass
