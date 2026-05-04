"""
End-to-end scenario tests: full lifecycle from /process → /eligibility → cache.
"""
import uuid

import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.e2e


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 1 — Happy path: eligible customer
# POST /process → 201 → POST /eligibility → eligible=true →
# GET /eligibility/{username} → source=cache → Redis key exists
# ══════════════════════════════════════════════════════════════════════════════
async def test_scenario_happy_path_eligible(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {
            "cibil_score": 780,
            "annual_income": 800_000,
            "loan_amount": 250_000,
            "existing_emis": 0,
            "age": 35,
            "employment_type": "SALARIED",
        },
    )
    username = payload["username"]

    # Step 1: POST /process
    proc = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc.status_code == 201, f"Expected 201, got {proc.status_code}: {proc.text}"
    assert proc.json()["status"] == "received"

    # Step 2: POST /eligibility
    elig = await client.post(
        "/eligibility",
        json={"username": username},
        headers={"X-API-Key": valid_api_key},
    )
    assert elig.status_code == 200
    elig_body = elig.json()
    assert elig_body["eligible"] is True
    assert elig_body["failed_reasons"] == []

    # Step 3: GET /eligibility/{username} → cache hit
    get_resp = await client.get(
        f"/eligibility/{username}", headers={"X-API-Key": valid_api_key}
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["source"] == "cache"

    # Step 4: Redis key exists
    cached = await redis_client.get(f"eligibility:{username}")
    assert cached is not None, "Expected Redis to hold the eligibility result"


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 2 — Ineligible due to low CIBIL score
# POST /process with cibil=650 → POST /eligibility → eligible=false,
# "cibil_score" in failed_reasons
# ══════════════════════════════════════════════════════════════════════════════
async def test_scenario_ineligible_low_cibil(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {
            "cibil_score": 650,
            "annual_income": 600_000,
            "loan_amount": 100_000,
            "existing_emis": 0,
            "age": 30,
            "employment_type": "SALARIED",
        },
    )

    proc = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc.status_code == 201

    elig = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    assert elig.status_code == 200
    body = elig.json()
    assert body["eligible"] is False
    assert "cibil_score" in body["failed_reasons"]


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 3 — Borderline customer: all values at exact thresholds → eligible
# cibil=700, age=21, FOIR=0.5, LTV=0.4
# ══════════════════════════════════════════════════════════════════════════════
async def test_scenario_borderline_exact_thresholds(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    # annual_income = 300_000, monthly = 25_000
    # existing_emis = 12_500 → FOIR = 0.5 exactly
    # loan_amount = 120_000 → LTV = 120_000/300_000 = 0.4 exactly
    payload = make_loan_payload(
        faker_instance,
        {
            "cibil_score": 700,
            "annual_income": 300_000,
            "loan_amount": 120_000,
            "existing_emis": 12_500,
            "age": 21,
            "employment_type": "SALARIED",
        },
    )

    proc = await client.post(
        "/process", json=payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc.status_code == 201

    elig = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    assert elig.status_code == 200
    body = elig.json()
    assert body["eligible"] is True, (
        f"Borderline customer should be eligible. Failures: {body['failed_reasons']}"
    )
    assert body["failed_reasons"] == []


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 4 — Data update and re-evaluation
# POST /process for same username with new loan_id and lower CIBIL →
# POST /eligibility → assert ineligible (uses latest record)
# ══════════════════════════════════════════════════════════════════════════════
async def test_scenario_data_update_reuses_latest_record(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    username = f"test_update_{uuid.uuid4().hex[:8]}"

    # First application — eligible
    first_payload = make_loan_payload(
        faker_instance,
        {
            "username": username,
            "cibil_score": 780,
            "annual_income": 600_000,
            "loan_amount": 100_000,
            "existing_emis": 0,
            "age": 35,
            "employment_type": "SALARIED",
        },
    )
    proc1 = await client.post(
        "/process", json=first_payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc1.status_code == 201

    # Second application — same username, new loan_id, low CIBIL
    second_payload = make_loan_payload(
        faker_instance,
        {
            "username": username,
            "cibil_score": 580,  # deliberately low
            "annual_income": 600_000,
            "loan_amount": 100_000,
            "existing_emis": 0,
            "age": 35,
            "employment_type": "SALARIED",
        },
    )
    proc2 = await client.post(
        "/process", json=second_payload, headers={"X-API-Key": valid_api_key}
    )
    assert proc2.status_code == 201

    # Evaluate — must use the latest (low CIBIL) record
    elig = await client.post(
        "/eligibility",
        json={"username": username},
        headers={"X-API-Key": valid_api_key},
    )
    assert elig.status_code == 200
    body = elig.json()
    assert body["eligible"] is False
    assert "cibil_score" in body["failed_reasons"], (
        "Expected cibil_score to be a failure reason when latest CIBIL is 580"
    )
