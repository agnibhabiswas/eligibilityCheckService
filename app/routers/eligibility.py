from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import EligibilityRequest, EligibilityResult
from app.db import get_db
from app.redis_client import get_redis
from app.auth import verify_api_key
from app.services.loan_service import get_latest_application
from app.services.eligibility import evaluate
from app.config import settings
from datetime import datetime, timezone
import json
import logging

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/eligibility", response_model=EligibilityResult)
async def check_eligibility(
    payload: EligibilityRequest,
    session: AsyncSession = Depends(get_db),
    _: str = Depends(verify_api_key),
):
    application = await get_latest_application(session, payload.username)
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No application found for username: {payload.username}",
        )

    eligible, failed_reasons = evaluate(
        cibil_score=application["cibil_score"],
        annual_income=application["annual_income"],
        loan_amount=application["loan_amount"],
        existing_emis=application["existing_emis"],
        age=application["age"],
        employment_type=application["employment_type"],
    )

    result = {
        "username": payload.username,
        "eligible": eligible,
        "failed_reasons": failed_reasons,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }

    redis = get_redis()
    try:
        await redis.setex(
            f"eligibility:{payload.username}",
            settings.redis_ttl,
            json.dumps(result),
        )
    except Exception as e:
        logger.warning(f"Redis cache write failed (POST /eligibility): {e}")
    finally:
        await redis.aclose()

    return EligibilityResult(**result)


@router.get("/eligibility/{username}", response_model=EligibilityResult)
async def get_eligibility(
    username: str,
    session: AsyncSession = Depends(get_db),
    _: str = Depends(verify_api_key),
):
    redis = get_redis()

    try:
        # --- cache lookup ---
        try:
            cached = await redis.get(f"eligibility:{username}")
            if cached:
                data = json.loads(cached)
                data["source"] = "cache"
                return EligibilityResult(**data)
        except Exception as e:
            logger.warning(f"Redis cache read failed (GET /eligibility): {e}")

        # --- cache miss: compute from DB ---
        application = await get_latest_application(session, username)
        if application is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No application found for username: {username}",
            )

        eligible, failed_reasons = evaluate(
            cibil_score=application["cibil_score"],
            annual_income=application["annual_income"],
            loan_amount=application["loan_amount"],
            existing_emis=application["existing_emis"],
            age=application["age"],
            employment_type=application["employment_type"],
        )

        result = {
            "username": username,
            "eligible": eligible,
            "failed_reasons": failed_reasons,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        }

        # --- write to cache (best-effort) ---
        try:
            await redis.setex(
                f"eligibility:{username}",
                settings.redis_ttl,
                json.dumps(result),
            )
        except Exception as e:
            logger.warning(f"Redis cache write failed (GET /eligibility): {e}")

        return EligibilityResult(**result, source="computed")

    finally:
        await redis.aclose()
