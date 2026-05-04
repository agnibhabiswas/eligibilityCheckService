from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from typing import Optional, Dict, Any
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)


async def save_application(session: AsyncSession, data: Dict[str, Any]) -> None:
    query = text("""
        INSERT INTO loan_applications
            (loan_id, username, cibil_score, annual_income, loan_amount,
             loan_tenure_months, employment_type, existing_emis, age, created_at)
        VALUES
            (:loan_id, :username, :cibil_score, :annual_income, :loan_amount,
             :loan_tenure_months, :employment_type, :existing_emis, :age, :created_at)
    """)
    await session.execute(query, {**data, "created_at": datetime.now(timezone.utc)})
    await session.commit()


async def get_latest_application(
    session: AsyncSession, username: str
) -> Optional[Dict[str, Any]]:
    query = text("""
        SELECT loan_id, username, cibil_score, annual_income, loan_amount,
               loan_tenure_months, employment_type, existing_emis, age, created_at
        FROM loan_applications
        WHERE username = :username
        ORDER BY created_at DESC
        LIMIT 1
    """)
    result = await session.execute(query, {"username": username})
    row = result.fetchone()
    if row is None:
        return None
    return dict(row._mapping)
