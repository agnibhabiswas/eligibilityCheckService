from fastapi import FastAPI
from app.routers import process, eligibility
from app.db import check_postgres_health
from app.redis_client import check_redis_health
from app.config import settings

app = FastAPI(title=settings.app_name, version="1.0.0")

app.include_router(process.router)
app.include_router(eligibility.router)


@app.get("/health")
async def health():
    try:
        postgres_ok = await check_postgres_health()
    except Exception:
        postgres_ok = False
    try:
        redis_ok = await check_redis_health()
    except Exception:
        redis_ok = False
    return {
        "status": "ok",
        "postgres": "ok" if postgres_ok else "error",
        "redis": "ok" if redis_ok else "error",
    }
