import redis.asyncio as aioredis
from app.config import settings
import logging

logger = logging.getLogger(__name__)

redis_pool = aioredis.ConnectionPool.from_url(
    settings.redis_url,
    max_connections=20,
    decode_responses=True,
)


def get_redis() -> aioredis.Redis:
    return aioredis.Redis(connection_pool=redis_pool)


async def check_redis_health() -> bool:
    try:
        r = get_redis()
        await r.ping()
        await r.aclose()
        return True
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return False
