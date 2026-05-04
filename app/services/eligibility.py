from typing import List, Tuple

ELIGIBLE_EMPLOYMENT_TYPES = {"SALARIED", "SELF_EMPLOYED"}

MIN_CIBIL_SCORE = 700
MIN_ANNUAL_INCOME = 300_000.0
MAX_LTV_RATIO = 0.4
MAX_FOIR = 0.5
MIN_AGE = 21
MAX_AGE = 60


def evaluate(
    cibil_score: int,
    annual_income: float,
    loan_amount: float,
    existing_emis: float,
    age: int,
    employment_type: str,
) -> Tuple[bool, List[str]]:
    """Pure eligibility evaluation — no I/O."""
    failed_reasons: List[str] = []

    if cibil_score < MIN_CIBIL_SCORE:
        failed_reasons.append("cibil_score")

    if annual_income < MIN_ANNUAL_INCOME:
        failed_reasons.append("annual_income")

    ltv_ratio = loan_amount / annual_income if annual_income > 0 else float("inf")
    if ltv_ratio > MAX_LTV_RATIO:
        failed_reasons.append("ltv_ratio")

    monthly_income = annual_income / 12 if annual_income > 0 else 0.0
    foir = existing_emis / monthly_income if monthly_income > 0 else float("inf")
    if foir > MAX_FOIR:
        failed_reasons.append("foir")

    if age < MIN_AGE or age > MAX_AGE:
        failed_reasons.append("age")

    if employment_type not in ELIGIBLE_EMPLOYMENT_TYPES:
        failed_reasons.append("employment_type")

    return len(failed_reasons) == 0, failed_reasons
