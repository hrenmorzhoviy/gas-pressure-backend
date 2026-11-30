"""Сессии ЛР4: случайный идентификатор в cookie, пользователь в Redis."""
import json
import secrets
from functools import lru_cache

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError

from core.config import settings


@lru_cache(maxsize=1)
def get_redis() -> Redis:
    return Redis.from_url(settings.REDIS_URL, decode_responses=True,
                          socket_connect_timeout=3, socket_timeout=3)


async def create_session(user_id: int, username: str) -> str:
    session_id = secrets.token_urlsafe(32)
    try:
        await get_redis().setex(
            f"session:{session_id}", settings.SESSION_TTL_SECONDS,
            json.dumps({"user_id": user_id, "username": username}, ensure_ascii=False),
        )
    except RedisError as exc:
        raise HTTPException(503, "Хранилище сессий временно недоступно") from exc
    return session_id


async def get_session_user_id(session_id: str) -> int | None:
    try:
        value = await get_redis().get(f"session:{session_id}")
    except RedisError as exc:
        raise HTTPException(503, "Хранилище сессий временно недоступно") from exc
    if value is None:
        return None
    try:
        return int(json.loads(value)["user_id"])
    except (KeyError, TypeError, ValueError):
        return None


async def delete_session(session_id: str) -> None:
    try:
        await get_redis().delete(f"session:{session_id}")
    except RedisError as exc:
        raise HTTPException(503, "Хранилище сессий временно недоступно") from exc
