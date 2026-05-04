from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from app.models import LoanApplicationRequest, LoanApplicationResponse
from app.db import get_db
from app.auth import verify_api_key
from app.services.loan_service import save_application
import logging

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/process", response_model=LoanApplicationResponse, status_code=201)
async def process_loan_application(
    payload: LoanApplicationRequest,
    session: AsyncSession = Depends(get_db),
    _: str = Depends(verify_api_key),
):
    try:
        await save_application(
            session,
            {
                "loan_id": str(payload.loan_id),
                "username": payload.username,
                "cibil_score": payload.cibil_score,
                "annual_income": payload.annual_income,
                "loan_amount": payload.loan_amount,
                "loan_tenure_months": payload.loan_tenure_months,
                "employment_type": payload.employment_type.value,
                "existing_emis": payload.existing_emis,
                "age": payload.age,
            },
        )
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Loan ID {payload.loan_id} already exists",
        )
    except Exception as e:
        logger.error(f"Failed to save application: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save loan application",
        )

    return LoanApplicationResponse(
        loan_id=str(payload.loan_id),
        username=payload.username,
        status="received",
    )
