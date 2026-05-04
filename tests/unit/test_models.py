"""
Pydantic v2 schema validation unit tests.
No HTTP — tests the model layer directly.
"""
import uuid

import pytest
from pydantic import ValidationError

from app.models import LoanApplicationRequest, EligibilityRequest, EmploymentType

pytestmark = pytest.mark.unit

VALID_BASE = {
    "username": "test_user_1",
    "loan_id": str(uuid.uuid4()),
    "cibil_score": 750,
    "annual_income": 500_000.0,
    "loan_amount": 100_000.0,
    "loan_tenure_months": 60,
    "employment_type": "SALARIED",
    "existing_emis": 0.0,
    "age": 30,
}


# ── Happy-path ────────────────────────────────────────────────────────────────
def test_valid_payload_parses():
    m = LoanApplicationRequest(**VALID_BASE)
    assert m.username == "test_user_1"
    assert m.cibil_score == 750
    assert m.employment_type == EmploymentType.SALARIED
    assert m.existing_emis == 0.0


def test_existing_emis_defaults_to_zero():
    data = {k: v for k, v in VALID_BASE.items() if k != "existing_emis"}
    m = LoanApplicationRequest(**data)
    assert m.existing_emis == 0.0


def test_extra_fields_are_silently_ignored():
    data = {**VALID_BASE, "unknown_field": "should_be_dropped"}
    m = LoanApplicationRequest(**data)
    assert not hasattr(m, "unknown_field")


def test_loan_id_is_uuid():
    m = LoanApplicationRequest(**VALID_BASE)
    assert isinstance(str(m.loan_id), str)
    # Ensure round-trip is valid UUID
    uuid.UUID(str(m.loan_id))


# ── Missing required fields ───────────────────────────────────────────────────
@pytest.mark.parametrize("missing_field", [
    "username", "loan_id", "cibil_score", "annual_income",
    "loan_amount", "loan_tenure_months", "employment_type", "age",
])
def test_missing_required_field_raises(missing_field):
    data = {k: v for k, v in VALID_BASE.items() if k != missing_field}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields_in_error = [e["loc"][0] for e in exc_info.value.errors()]
    assert missing_field in fields_in_error


# ── CIBIL score boundaries ────────────────────────────────────────────────────
@pytest.mark.parametrize("cibil,should_pass", [
    (300, True),
    (900, True),
    (299, False),
    (901, False),
    (700, True),
    (0, False),
    (-1, False),
])
def test_cibil_score_range(cibil, should_pass):
    data = {**VALID_BASE, "cibil_score": cibil}
    if should_pass:
        m = LoanApplicationRequest(**data)
        assert m.cibil_score == cibil
    else:
        with pytest.raises(ValidationError) as exc_info:
            LoanApplicationRequest(**data)
        fields = [e["loc"][0] for e in exc_info.value.errors()]
        assert "cibil_score" in fields


# ── Loan amount ───────────────────────────────────────────────────────────────
def test_negative_loan_amount_raises():
    data = {**VALID_BASE, "loan_amount": -1000.0}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields = [e["loc"][0] for e in exc_info.value.errors()]
    assert "loan_amount" in fields


def test_zero_loan_amount_raises():
    data = {**VALID_BASE, "loan_amount": 0.0}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields = [e["loc"][0] for e in exc_info.value.errors()]
    assert "loan_amount" in fields


# ── Annual income ─────────────────────────────────────────────────────────────
def test_negative_annual_income_raises():
    data = {**VALID_BASE, "annual_income": -500_000.0}
    with pytest.raises(ValidationError):
        LoanApplicationRequest(**data)


# ── Employment type ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("et,should_pass", [
    ("SALARIED", True),
    ("SELF_EMPLOYED", True),
    ("UNEMPLOYED", True),
    ("FREELANCER", False),
    ("salaried", False),      # case-sensitive
    ("", False),
    ("null", False),
])
def test_employment_type_validation(et, should_pass):
    data = {**VALID_BASE, "employment_type": et}
    if should_pass:
        m = LoanApplicationRequest(**data)
        assert m.employment_type.value == et
    else:
        with pytest.raises(ValidationError):
            LoanApplicationRequest(**data)


# ── Age ───────────────────────────────────────────────────────────────────────
def test_age_zero_raises():
    data = {**VALID_BASE, "age": 0}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields = [e["loc"][0] for e in exc_info.value.errors()]
    assert "age" in fields


def test_negative_age_raises():
    data = {**VALID_BASE, "age": -5}
    with pytest.raises(ValidationError):
        LoanApplicationRequest(**data)


# ── loan_id UUID format ────────────────────────────────────────────────────────
def test_invalid_uuid_for_loan_id_raises():
    data = {**VALID_BASE, "loan_id": "not-a-uuid"}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields = [e["loc"][0] for e in exc_info.value.errors()]
    assert "loan_id" in fields


def test_valid_uuid_string_is_accepted():
    data = {**VALID_BASE, "loan_id": str(uuid.uuid4())}
    m = LoanApplicationRequest(**data)
    assert m.loan_id is not None


# ── Wrong types ───────────────────────────────────────────────────────────────
def test_cibil_score_as_string_raises():
    data = {**VALID_BASE, "cibil_score": "seven-fifty"}
    with pytest.raises(ValidationError):
        LoanApplicationRequest(**data)


def test_annual_income_as_string_raises():
    data = {**VALID_BASE, "annual_income": "five lakhs"}
    with pytest.raises(ValidationError):
        LoanApplicationRequest(**data)


# ── EligibilityRequest ────────────────────────────────────────────────────────
def test_eligibility_request_valid():
    r = EligibilityRequest(username="john_doe")
    assert r.username == "john_doe"


def test_eligibility_request_empty_username_raises():
    with pytest.raises(ValidationError):
        EligibilityRequest(username="")


def test_eligibility_request_missing_username_raises():
    with pytest.raises(ValidationError):
        EligibilityRequest()


# ── existing_emis negative ────────────────────────────────────────────────────
def test_negative_existing_emis_raises():
    data = {**VALID_BASE, "existing_emis": -100.0}
    with pytest.raises(ValidationError) as exc_info:
        LoanApplicationRequest(**data)
    fields = [e["loc"][0] for e in exc_info.value.errors()]
    assert "existing_emis" in fields
