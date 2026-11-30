from fastapi import HTTPException, Security
from fastapi.security import APIKeyCookie

from api.session import get_session_user_id
from core.config import settings

session_cookie = APIKeyCookie(
    name=settings.SESSION_COOKIE_NAME, scheme_name="CookieSession", auto_error=False,
    description="Сессия устанавливается POST /api/users/login. В Swagger сначала выполните login.",
)


async def get_optional_user_id(session_id: str | None = Security(session_cookie)) -> int | None:
    if not session_id:
        return None
    return await get_session_user_id(session_id)


async def get_current_user_id(session_id: str | None = Security(session_cookie)) -> int:
    user_id = await get_optional_user_id(session_id)
    if user_id is None:
        raise HTTPException(401, "Требуется аутентификация: сессия отсутствует или истекла")
    return user_id
