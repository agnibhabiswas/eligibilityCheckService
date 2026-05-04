"""
Integration tests for POST /eligibility and GET /eligibility/{username}.
"""
import asyncio
import uuid

import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.integration

# ── Helpers ───────────────────────────────────────────────────────────────────

async def _seed_and_evaluate(client, valid_api_key, faker, overrides=None):
    """Helper: POST /process then POST /eligibility, return (payload, elig_response)."""
    payload = make_loan_payload(faker, overrides)
    proc = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc.status_code == 201
    elig = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    return payload, elig


# ── Eligible path ─────────────────────────────────────────────────────────────
async def test_eligible_path_returns_200(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    payload, response = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["eligible"] is True
    assert body["failed_reasons"] == []


async def test_eligible_result_cached_in_redis(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    payload, response = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
    )
    assert response.status_code == 200
    cached = await redis_client.get(f"eligibility:{payload['username']}")
    assert cached is not None


# ── Ineligible path ───────────────────────────────────────────────────────────
async def test_ineligible_path(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload, response = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 600, "employment_type": "UNEMPLOYED"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["eligible"] is False
    assert len(body["failed_reasons"]) > 0
    assert "cibil_score" in body["failed_reasons"]
    assert "employment_type" in body["failed_reasons"]


# ── Unknown username → 404 ────────────────────────────────────────────────────
async def test_unknown_username_returns_404(client, valid_api_key):
    response = await client.post(
        "/eligibility",
        json={"username": f"ghost_{uuid.uuid4().hex}"},
        headers={"X-API-Key": valid_api_key},
    )
    assert response.status_code == 404


# ── Cache behaviour: GET /eligibility/{username} ──────────────────────────────
async def test_get_eligibility_cache_hit(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    # Seed record and compute eligibility (populates Redis)
    payload, _ = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    username = payload["username"]

    # First GET: may compute (source=computed) or hit cache
    first = await client.get(
        f"/eligibility/{username}", headers={"X-API-Key": valid_api_key}
    )
    assert first.status_code == 200

    # Second GET: must hit cache
    second = await client.get(
        f"/eligibility/{username}", headers={"X-API-Key": valid_api_key}
    )
    assert second.status_code == 200
    assert second.json()["source"] == "cache"


async def test_get_eligibility_cache_ttl_set(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    payload, _ = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    username = payload["username"]

    await client.get(f"/eligibility/{username}", headers={"X-API-Key": valid_api_key})

    ttl = await redis_client.ttl(f"eligibility:{username}")
    assert ttl > 0, "Expected Redis TTL to be set"
    assert ttl <= 300, "TTL should not exceed configured 300 s"


async def test_get_eligibility_cache_miss_recomputes(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    """Simulate TTL expiry by manually deleting the Redis key."""
    payload, _ = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    username = payload["username"]
    # Warm the cache
    await client.get(f"/eligibility/{username}", headers={"X-API-Key": valid_api_key})

    # Simulate expiry
    await redis_client.delete(f"eligibility:{username}")

    # GET after expiry — must re-compute
    response = await client.get(
        f"/eligibility/{username}", headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 200
    assert response.json()["source"] == "computed"


# ── Concurrent eligibility checks ─────────────────────────────────────────────
async def test_concurrent_eligibility_checks(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload, _ = await _seed_and_evaluate(
        client, valid_api_key, faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    username = payload["username"]

    tasks = [
        client.post(
            "/eligibility",
            json={"username": username},
            headers={"X-API-Key": valid_api_key},
        )
        for _ in range(5)
    ]
    responses = await asyncio.gather(*tasks)
    for r in responses:
        assert r.status_code == 200
        assert r.json()["username"] == username


# ── Auth on POST /eligibility ─────────────────────────────────────────────────
async def test_post_eligibility_without_key_returns_401(client):
    response = await client.post("/eligibility", json={"username": "test_x"})
    assert response.status_code == 401


async def test_get_eligibility_without_key_returns_401(client):
    response = await client.get("/eligibility/test_x")
    assert response.status_code == 401
