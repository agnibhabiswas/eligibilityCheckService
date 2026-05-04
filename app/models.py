from pydantic import BaseModel, Field, field_validator
from pydantic import UUID4
from enum import Enum
from typing import Optional, List
import uuid


class EmploymentType(str, Enum):
    SALARIED = "SALARIED"
    SELF_EMPLOYED = "SELF_EMPLOYED"
    UNEMPLOYED = "UNEMPLOYED"


class LoanApplicationRequest(BaseModel):
    model_config = {"extra": "ignore"}

    username: str = Field(..., min_length=1, max_length=255)
    loan_id: UUID4
    cibil_score: int = Field(..., ge=300, le=900)
    annual_income: float = Field(..., gt=0)
    loan_amount: float = Field(..., gt=0)
    loan_tenure_months: int = Field(..., gt=0)
    employment_type: EmploymentType
    existing_emis: float = Field(default=0.0, ge=0)
    age: int = Field(..., ge=1)


class LoanApplicationResponse(BaseModel):
    loan_id: str
    username: str
    status: str


class EligibilityRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=255)


class EligibilityResult(BaseModel):
    username: str
    eligible: bool
    failed_reasons: List[str]
    evaluated_at: str
    source: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    postgres: str
    redis: str
