"""
Unit tests for the pure eligibility evaluation function.
No I/O — only in-process function calls.
"""
import pytest
from app.services.eligibility import evaluate

pytestmark = pytest.mark.unit

# Each tuple: (params_dict, expected_eligible, expected_failed_reasons_subset)
# expected_failed_reasons_subset: all listed reasons MUST appear in failed_reasons.
CASES = [
    # ── All passing ─────────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 5_000, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="all_passing_baseline",
    ),
    # ── CIBIL boundaries ─────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 700, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="cibil_exactly_700_pass",
    ),
    pytest.param(
        {"cibil_score": 699, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["cibil_score"],
        id="cibil_699_fail",
    ),
    pytest.param(
        {"cibil_score": 900, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="cibil_900_max_pass",
    ),
    pytest.param(
        {"cibil_score": 300, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["cibil_score"],
        id="cibil_300_min_fail",
    ),
    pytest.param(
        {"cibil_score": 701, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="cibil_701_just_above_pass",
    ),
    # ── Annual income boundaries ──────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 300_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="income_exactly_300000_pass",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 299_999, "loan_amount": 80_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["annual_income"],
        id="income_299999_fail",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 250_000, "loan_amount": 80_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["annual_income"],
        id="income_low_only_income_fails",
    ),
    # ── LTV ratio boundaries ──────────────────────────────────────────────────
    pytest.param(
        # LTV = 200_000 / 500_000 = 0.4 exactly
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 200_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="ltv_exactly_0_4_pass",
    ),
    pytest.param(
        # LTV = 200_001 / 500_000 > 0.4
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 200_001,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["ltv_ratio"],
        id="ltv_just_above_0_4_fail",
    ),
    pytest.param(
        # LTV = 195_000 / 500_000 = 0.39 — clearly pass
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 195_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="ltv_0_39_pass",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 300_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        False, ["ltv_ratio"],
        id="ltv_0_6_fail",
    ),
    # ── FOIR boundaries ───────────────────────────────────────────────────────
    pytest.param(
        # monthly_income = 600_000/12 = 50_000; FOIR = 25_000/50_000 = 0.5 exactly
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 25_000, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="foir_exactly_0_5_pass",
    ),
    pytest.param(
        # monthly_income = 600_000/12 = 50_000; FOIR = 25_001/50_000 > 0.5
        {"cibil_score": 750, "annual_income": 600_000, "loan_amount": 100_000,
         "existing_emis": 25_001, "age": 30, "employment_type": "SALARIED"},
        False, ["foir"],
        id="foir_just_above_0_5_fail",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 300_000, "loan_amount": 50_000,
         "existing_emis": 20_000, "age": 30, "employment_type": "SALARIED"},
        False, ["foir"],
        id="foir_high_emis_fail",
    ),
    # ── Age boundaries ────────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 21, "employment_type": "SALARIED"},
        True, [],
        id="age_exactly_21_pass",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 20, "employment_type": "SALARIED"},
        False, ["age"],
        id="age_20_fail",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 60, "employment_type": "SALARIED"},
        True, [],
        id="age_exactly_60_pass",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 61, "employment_type": "SALARIED"},
        False, ["age"],
        id="age_61_fail",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 59, "employment_type": "SALARIED"},
        True, [],
        id="age_59_pass",
    ),
    # ── Employment type ───────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SELF_EMPLOYED"},
        True, [],
        id="self_employed_pass",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "UNEMPLOYED"},
        False, ["employment_type"],
        id="unemployed_fail",
    ),
    # ── Combined failures ─────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 600, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 65, "employment_type": "SALARIED"},
        False, ["cibil_score", "age"],
        id="combined_cibil_and_age_fail",
    ),
    pytest.param(
        {"cibil_score": 750, "annual_income": 200_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 30, "employment_type": "UNEMPLOYED"},
        False, ["annual_income", "ltv_ratio", "employment_type"],
        id="combined_income_ltv_employment_fail",
    ),
    pytest.param(
        # All 6 criteria fail
        {"cibil_score": 500, "annual_income": 200_000, "loan_amount": 200_000,
         "existing_emis": 20_000, "age": 65, "employment_type": "UNEMPLOYED"},
        False, ["cibil_score", "annual_income", "ltv_ratio", "foir", "age", "employment_type"],
        id="all_six_criteria_fail",
    ),
    # ── Borderline — all thresholds at exact boundary → eligible ─────────────
    pytest.param(
        # income=300_000, LTV=120_000/300_000=0.4, FOIR=12_500/(300_000/12)=0.5
        {"cibil_score": 700, "annual_income": 300_000, "loan_amount": 120_000,
         "existing_emis": 12_500, "age": 21, "employment_type": "SALARIED"},
        True, [],
        id="all_exactly_on_boundary_eligible",
    ),
    # ── Zero EMIs ─────────────────────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 30, "employment_type": "SALARIED"},
        True, [],
        id="zero_emis_foir_zero_pass",
    ),
    # ── High income → easy pass ───────────────────────────────────────────────
    pytest.param(
        {"cibil_score": 850, "annual_income": 5_000_000, "loan_amount": 100_000,
         "existing_emis": 0, "age": 35, "employment_type": "SELF_EMPLOYED"},
        True, [],
        id="high_income_easy_pass",
    ),
    # ── Age = 22 (just above minimum) ─────────────────────────────────────────
    pytest.param(
        {"cibil_score": 750, "annual_income": 500_000, "loan_amount": 150_000,
         "existing_emis": 0, "age": 22, "employment_type": "SALARIED"},
        True, [],
        id="age_22_pass",
    ),
]


@pytest.mark.parametrize("params, expected_eligible, expected_reasons", CASES)
def test_eligibility_logic(params, expected_eligible, expected_reasons):
    eligible, failed_reasons = evaluate(**params)

    assert eligible == expected_eligible, (
        f"Expected eligible={expected_eligible} but got eligible={eligible}. "
        f"failed_reasons={failed_reasons}"
    )

    for reason in expected_reasons:
        assert reason in failed_reasons, (
            f"Expected '{reason}' in failed_reasons but got: {failed_reasons}"
        )

    if expected_eligible:
        assert failed_reasons == [], f"Expected no failures but got: {failed_reasons}"


def test_eligible_returns_empty_failed_reasons():
    eligible, reasons = evaluate(
        cibil_score=750, annual_income=500_000, loan_amount=100_000,
        existing_emis=0, age=30, employment_type="SALARIED",
    )
    assert eligible is True
    assert reasons == []


def test_ineligible_returns_non_empty_failed_reasons():
    eligible, reasons = evaluate(
        cibil_score=500, annual_income=100_000, loan_amount=200_000,
        existing_emis=50_000, age=70, employment_type="UNEMPLOYED",
    )
    assert eligible is False
    assert len(reasons) > 0


def test_failed_reasons_are_strings():
    _, reasons = evaluate(
        cibil_score=500, annual_income=100_000, loan_amount=200_000,
        existing_emis=0, age=70, employment_type="UNEMPLOYED",
    )
    assert all(isinstance(r, str) for r in reasons)


def test_evaluate_returns_tuple_of_bool_and_list():
    result = evaluate(
        cibil_score=750, annual_income=500_000, loan_amount=100_000,
        existing_emis=0, age=30, employment_type="SALARIED",
    )
    eligible, reasons = result
    assert isinstance(eligible, bool)
    assert isinstance(reasons, list)
