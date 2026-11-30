"""Задать пароль существующему пользователю: python scripts/set_password.py test_user."""
import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from argon2 import PasswordHasher
from sqlalchemy import select
from db.session import async_session_maker, engine
from models.user import User


async def main():
    if len(sys.argv) != 2:
        raise SystemExit('Использование: python scripts/set_password.py USERNAME')
    password = getpass.getpass('Новый пароль (8–128 символов): ')
    if not 8 <= len(password) <= 128:
        raise SystemExit('Недопустимая длина пароля')
    if password != getpass.getpass('Повторите пароль: '):
        raise SystemExit('Пароли не совпадают')
    try:
        async with async_session_maker() as db:
            user = await db.scalar(select(User).where(User.username == sys.argv[1]))
            if user is None:
                raise SystemExit('Пользователь не найден')
            user.password_hash = PasswordHasher().hash(password)
            await db.commit()
        print('Пароль обновлён. Войдите через POST /api/users/login.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
