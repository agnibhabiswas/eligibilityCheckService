"""
Integration tests for POST /process.
Requires the full stack (postgres + redis + app) to be running.
"""
import uuid

import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.integration


# ── Happy path ────────────────────────────────────────────────────────────────
async def test_process_returns_201(post_and_process, cleanup_test_records):
    payload, response = await post_and_process()
    assert response.status_code == 201


async def test_process_response_body(post_and_process, cleanup_test_records):
    payload, response = await post_and_process()
    body = response.json()
    assert body["loan_id"] == payload["loan_id"]
    assert body["username"] == payload["username"]
    assert body["status"] == "received"


async def test_record_persisted_in_postgres(post_and_process, db_session, cleanup_test_records):
    payload, response = await post_and_process()
    assert response.status_code == 201

    row = await db_session.fetchrow(
        "SELECT * FROM loan_applications WHERE loan_id = $1", payload["loan_id"]
    )
    assert row is not None
    assert row["username"] == payload["username"]
    assert row["cibil_score"] == payload["cibil_score"]


# ── Duplicate loan_id ─────────────────────────────────────────────────────────
async def test_duplicate_loan_id_returns_409(
    post_and_process, faker_instance, client, valid_api_key, cleanup_test_records
):
    payload, first = await post_and_process()
    assert first.status_code == 201

    # Same loan_id, different username
    dup_payload = {**payload, "username": f"test_other_{uuid.uuid4().hex[:8]}"}
    second = await client.post(
        "/process", json=dup_payload, headers={"X-API-Key": valid_api_key}
    )
    assert second.status_code == 409


# ── Auth ──────────────────────────────────────────────────────────────────────
async def test_missing_api_key_returns_401(client, faker_instance):
    payload = make_loan_payload(faker_instance)
    response = await client.post("/process", json=payload)
    assert response.status_code == 401


async def test_wrong_api_key_returns_401(client, faker_instance, invalid_api_key):
    payload = make_loan_payload(faker_instance)
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": invalid_api_key}
    )
    assert response.status_code == 401


# ── Validation errors ─────────────────────────────────────────────────────────
async def test_missing_required_field_returns_422(client, valid_api_key, faker_instance):
    payload = make_loan_payload(faker_instance)
    del payload["cibil_score"]
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert any(e["loc"][-1] == "cibil_score" for e in detail)


async def test_invalid_employment_type_returns_422(
    client, valid_api_key, faker_instance
):
    payload = make_loan_payload(faker_instance, {"employment_type": "ROBOT"})
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 422


# ── CIBIL boundary values ─────────────────────────────────────────────────────
@pytest.mark.parametrize("cibil,expected_status", [
    (300, 201),
    (900, 201),
    (299, 422),
    (901, 422),
])
async def test_cibil_boundary_values(
    cibil, expected_status, client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(faker_instance, {"cibil_score": cibil})
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == expected_status


# ── Employment type variants ──────────────────────────────────────────────────
@pytest.mark.parametrize("et", ["SALARIED", "SELF_EMPLOYED", "UNEMPLOYED"])
async def test_all_valid_employment_types_accepted(
    et, client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(faker_instance, {"employment_type": et})
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 201


# ── Numeric edge cases ────────────────────────────────────────────────────────
async def test_very_large_loan_amount(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"annual_income": 99_999_999.99, "loan_amount": 1_000_000.00},
    )
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 201


async def test_very_large_annual_income(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"annual_income": 1_000_000_000.0, "loan_amount": 50_000.0},
    )
    response = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert response.status_code == 201
