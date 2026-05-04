"""
Contract tests: every endpoint response is validated against a JSON Schema.
Also verifies invariants:
  - eligible=true  → failed_reasons is [] or null
  - eligible=false → failed_reasons is a non-empty list of strings
"""
import uuid
from typing import Any, Dict

import jsonschema
import pytest

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.contract

# ── JSON Schemas ──────────────────────────────────────────────────────────────

SCHEMA_PROCESS_201 = {
    "type": "object",
    "required": ["loan_id", "username", "status"],
    "properties": {
        "loan_id": {"type": "string"},
        "username": {"type": "string"},
        "status": {"type": "string", "enum": ["received"]},
    },
    "additionalProperties": False,
}

SCHEMA_ELIGIBILITY_ELIGIBLE = {
    "type": "object",
    "required": ["username", "eligible", "failed_reasons", "evaluated_at"],
    "properties": {
        "username": {"type": "string"},
        "eligible": {"type": "boolean", "enum": [True]},
        "failed_reasons": {"type": "array", "items": {}, "maxItems": 0},
        "evaluated_at": {"type": "string"},
        "source": {"type": ["string", "null"]},
    },
    "additionalProperties": False,
}

SCHEMA_ELIGIBILITY_INELIGIBLE = {
    "type": "object",
    "required": ["username", "eligible", "failed_reasons", "evaluated_at"],
    "properties": {
        "username": {"type": "string"},
        "eligible": {"type": "boolean", "enum": [False]},
        "failed_reasons": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
        },
        "evaluated_at": {"type": "string"},
        "source": {"type": ["string", "null"]},
    },
    "additionalProperties": False,
}

SCHEMA_ELIGIBILITY_CACHED = {
    "type": "object",
    "required": ["username", "eligible", "failed_reasons", "evaluated_at", "source"],
    "properties": {
        "username": {"type": "string"},
        "eligible": {"type": "boolean"},
        "failed_reasons": {"type": "array", "items": {"type": "string"}},
        "evaluated_at": {"type": "string"},
        "source": {"type": "string", "enum": ["cache", "computed"]},
    },
    "additionalProperties": False,
}

SCHEMA_HEALTH_200 = {
    "type": "object",
    "required": ["status", "postgres", "redis"],
    "properties": {
        "status": {"type": "string"},
        "postgres": {"type": "string", "enum": ["ok", "error"]},
        "redis": {"type": "string", "enum": ["ok", "error"]},
    },
    "additionalProperties": False,
}


def _validate(instance: Dict[str, Any], schema: Dict[str, Any]) -> None:
    jsonschema.validate(instance=instance, schema=schema)


# ── /health ───────────────────────────────────────────────────────────────────
async def test_health_response_schema(client):
    r = await client.get("/health")
    _validate(r.json(), SCHEMA_HEALTH_200)


# ── POST /process 201 ─────────────────────────────────────────────────────────
async def test_process_201_schema(client, valid_api_key, faker_instance, cleanup_test_records):
    payload = make_loan_payload(faker_instance)
    r = await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    assert r.status_code == 201
    _validate(r.json(), SCHEMA_PROCESS_201)


# ── POST /eligibility eligible ────────────────────────────────────────────────
async def test_eligibility_eligible_schema(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
    )
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    r = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    assert r.status_code == 200
    body = r.json()
    _validate(body, SCHEMA_ELIGIBILITY_ELIGIBLE)
    assert body["failed_reasons"] == []


# ── POST /eligibility ineligible ──────────────────────────────────────────────
async def test_eligibility_ineligible_schema(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 500, "employment_type": "UNEMPLOYED"},
    )
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    r = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    assert r.status_code == 200
    body = r.json()
    _validate(body, SCHEMA_ELIGIBILITY_INELIGIBLE)
    assert len(body["failed_reasons"]) > 0
    assert all(isinstance(reason, str) for reason in body["failed_reasons"])


# ── GET /eligibility/{username} cached ────────────────────────────────────────
async def test_eligibility_get_cached_schema(
    client, valid_api_key, faker_instance, redis_client, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30},
    )
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    # Seed the cache via POST /eligibility
    await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    # GET returns cached or computed — both should match the schema
    r = await client.get(
        f"/eligibility/{payload['username']}", headers={"X-API-Key": valid_api_key}
    )
    assert r.status_code == 200
    _validate(r.json(), SCHEMA_ELIGIBILITY_CACHED)


# ── Invariant: eligible=true → empty failed_reasons ──────────────────────────
async def test_eligible_true_has_empty_failed_reasons(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 800, "annual_income": 700_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 35, "employment_type": "SALARIED"},
    )
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    r = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    body = r.json()
    if body["eligible"]:
        assert body["failed_reasons"] == []


# ── Invariant: eligible=false → non-empty failed_reasons list of strings ──────
async def test_ineligible_false_has_string_reasons(
    client, valid_api_key, faker_instance, cleanup_test_records
):
    payload = make_loan_payload(
        faker_instance,
        {"cibil_score": 400, "employment_type": "UNEMPLOYED", "age": 65},
    )
    await client.post("/process", json=payload, headers={"X-API-Key": valid_api_key})
    r = await client.post(
        "/eligibility",
        json={"username": payload["username"]},
        headers={"X-API-Key": valid_api_key},
    )
    body = r.json()
    assert body["eligible"] is False
    assert isinstance(body["failed_reasons"], list)
    assert len(body["failed_reasons"]) >= 1
    assert all(isinstance(s, str) for s in body["failed_reasons"])
