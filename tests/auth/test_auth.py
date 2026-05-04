"""
Exhaustive authentication tests for every endpoint that requires X-API-Key.
"""
import uuid

import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.auth


@pytest.fixture
def sample_payload(faker_instance):
    return make_loan_payload(faker_instance)


# ── Missing header ────────────────────────────────────────────────────────────
async def test_process_no_header_returns_401(client, sample_payload):
    r = await client.post("/process", json=sample_payload)
    assert r.status_code == 401


async def test_eligibility_post_no_header_returns_401(client):
    r = await client.post("/eligibility", json={"username": "test_user"})
    assert r.status_code == 401


async def test_eligibility_get_no_header_returns_401(client):
    r = await client.get("/eligibility/test_user")
    assert r.status_code == 401


# ── Empty string key ──────────────────────────────────────────────────────────
async def test_process_empty_key_returns_401(client, sample_payload):
    r = await client.post(
        "/process", json=sample_payload, headers={"X-API-Key": ""}
    )
    assert r.status_code == 401


async def test_eligibility_post_empty_key_returns_401(client):
    r = await client.post(
        "/eligibility", json={"username": "test_user"}, headers={"X-API-Key": ""}
    )
    assert r.status_code == 401


# ── Tampered key (valid_key + extra chars) ────────────────────────────────────
async def test_process_tampered_key_returns_401(client, sample_payload, valid_api_key):
    r = await client.post(
        "/process", json=sample_payload, headers={"X-API-Key": valid_api_key + "x"}
    )
    assert r.status_code == 401


async def test_eligibility_tampered_key_returns_401(client, valid_api_key):
    r = await client.post(
        "/eligibility",
        json={"username": "test_user"},
        headers={"X-API-Key": valid_api_key + "TAMPERED"},
    )
    assert r.status_code == 401


# ── SQL injection in key value ────────────────────────────────────────────────
async def test_process_sql_injection_in_key_returns_401(client, sample_payload):
    r = await client.post(
        "/process",
        json=sample_payload,
        headers={"X-API-Key": "' OR '1'='1"},
    )
    assert r.status_code == 401


async def test_eligibility_sql_injection_in_key_returns_401(client):
    r = await client.post(
        "/eligibility",
        json={"username": "test_user"},
        headers={"X-API-Key": "'; DROP TABLE loan_applications; --"},
    )
    assert r.status_code == 401


# ── Key in query param (must be rejected — header-only delivery) ──────────────
async def test_process_key_in_query_param_returns_401(client, sample_payload, valid_api_key):
    r = await client.post(
        f"/process?api_key={valid_api_key}", json=sample_payload
    )
    assert r.status_code == 401


async def test_eligibility_key_in_query_param_returns_401(client, valid_api_key):
    r = await client.post(
        f"/eligibility?api_key={valid_api_key}",
        json={"username": "test_user"},
    )
    assert r.status_code == 401


# ── Valid key passes through ──────────────────────────────────────────────────
async def test_valid_key_passes_to_logic(client, valid_api_key, faker_instance, cleanup_test_records):
    payload = make_loan_payload(faker_instance)
    r = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    # 201 means auth passed (business logic ran)
    assert r.status_code == 201


# ── Case-insensitive header name (HTTP/1.1 RFC 7230) ─────────────────────────
async def test_lowercase_header_name_accepted(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """HTTP headers are case-insensitive; lowercase 'x-api-key' must work."""
    payload = make_loan_payload(faker_instance)
    r = await client.post(
        "/process", json=payload, headers={"x-api-key": valid_api_key}
    )
    assert r.status_code == 201


async def test_mixed_case_header_name_accepted(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    """X-Api-Key (mixed) should also be accepted per HTTP case-insensitivity."""
    payload = make_loan_payload(faker_instance)
    r = await client.post(
        "/process", json=payload, headers={"X-Api-Key": valid_api_key}
    )
    assert r.status_code == 201


# ── Wrong key (completely different) ─────────────────────────────────────────
async def test_completely_wrong_key_returns_401(client, sample_payload, invalid_api_key):
    r = await client.post(
        "/process", json=sample_payload, headers={"X-API-Key": invalid_api_key}
    )
    assert r.status_code == 401


# ── Error response body ───────────────────────────────────────────────────────
async def test_401_response_has_detail_field(client, sample_payload):
    r = await client.post("/process", json=sample_payload)
    body = r.json()
    assert "detail" in body
