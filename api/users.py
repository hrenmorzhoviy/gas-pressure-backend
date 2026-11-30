from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from api.dependencies import session_cookie, get_current_user_id
from api.session import create_session, delete_session
from core.config import settings
from fastapi import APIRouter, Depends, HTTPException, Response, Security, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas import UserCreate

router = APIRouter(prefix="/api/users", tags=["users"])
password_hasher = PasswordHasher()


@router.post("/register", status_code=status.HTTP_201_CREATED, summary="Регистрация пользователя",
             description="Сохраняет Argon2-хеш пароля. Для входа выполните login.",
             responses={409: {"description": "Имя занято"}})
async def register(payload: UserCreate, db: Annotated[AsyncSession, Depends(get_db)]):
    existing = await db.scalar(select(User).where(User.username == payload.username))
    if existing:
        raise HTTPException(status_code=409, detail="Пользователь с таким именем уже существует")
    user = User(username=payload.username, password_hash=await run_in_threadpool(password_hasher.hash, payload.password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "Имя пользователя уже занято") from exc
    await db.refresh(user)
    return {"id": user.id, "username": user.username}


@router.post("/login", summary="Вход: создать сессию в Redis",
             description="Проверяет Argon2-хеш, устанавливает HttpOnly cookie gas_session на один час.",
             responses={401: {"description": "Неверное имя или пароль"},
                        503: {"description": "Redis недоступен"}})
async def login(payload: UserCreate, response: Response,
                db: Annotated[AsyncSession, Depends(get_db)],
                old_session: Annotated[str | None, Security(session_cookie)] = None):
    user = await db.scalar(select(User).where(User.username == payload.username))
    valid = False
    if user is not None:
        try:
            valid = await run_in_threadpool(password_hasher.verify, user.password_hash, payload.password)
        except (VerificationError, InvalidHashError):
            pass
    if not valid:
        raise HTTPException(401, "Неверное имя пользователя или пароль")
    if old_session:
        await delete_session(old_session)
    session_id = await create_session(user.id, user.username)
    response.set_cookie(settings.SESSION_COOKIE_NAME, session_id,
                        max_age=settings.SESSION_TTL_SECONDS, httponly=True,
                        secure=settings.SESSION_COOKIE_SECURE, samesite="lax", path="/")
    return {"id": user.id, "username": user.username, "expires_in": settings.SESSION_TTL_SECONDS}


@router.post("/logout", summary="Выход: удалить сессию и cookie",
             dependencies=[Depends(get_current_user_id)],
             responses={401: {"description": "Требуется вход"}})
async def logout(response: Response,
                 session_id: Annotated[str | None, Security(session_cookie)] = None):
    await delete_session(session_id)
    response.delete_cookie(settings.SESSION_COOKIE_NAME, path="/",
                           secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite="lax")
    return {"detail": "Сессия завершена"}
