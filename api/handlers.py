"""
api/handlers.py — Все маршруты приложения (Лаба 2).

Изменения относительно Лабы 1:
  - Данные берутся из PostgreSQL через SQLAlchemy ORM
  - Лайки хранятся в таблице likes (м-м users↔gases)
  - Мягкое удаление газа через сырой SQL (UPDATE … SET status='deleted')
  - Добавление нового газа через POST /add/ + ORM
  - Публикация черновика через POST /publish/{gas_id}
"""

from pathlib import Path
from typing import Optional
from uuid import uuid4

import aiofiles
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, HTTPException
from api.dependencies import get_current_user_id, get_optional_user_id
from datetime import datetime, timezone
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from db.gas_attributes import get_gas_attributes
from db.session import get_db
from models.gas import Gas
from models.like import Like
from models.user import User

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="templates")

DEFAULT_IMAGE_URL = "/static/img/default.png"
DEFAULT_VIDEO_URL = "/static/video/default.mp4"
UPLOADS_DIR = Path("static/uploads")


# ---------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------

async def _likes_count(db: AsyncSession, gas_id: int) -> int:
    """Количество лайков у газа — через ORM."""
    result = await db.execute(
        select(func.count()).select_from(Like).where(Like.gas_id == gas_id)
    )
    return result.scalar() or 0


async def _liked_ids(db: AsyncSession, user_id: int) -> set:
    """Множество gas_id, лайкнутых данным пользователем."""
    result = await db.execute(
        select(Like.gas_id).where(Like.user_id == user_id)
    )
    return {row[0] for row in result.all()}


# ---------------------------------------------------------------
# GET / — редирект на /gases/
# ---------------------------------------------------------------

@router.get("/")
async def root_redirect():
    return RedirectResponse(url="/gases/")


# ---------------------------------------------------------------
# GET /gases/ — плитка карточек с фильтрацией по молярной массе
# ---------------------------------------------------------------

@router.get("/gases/")
async def get_gases_list(
    request: Request,
    mass_min: Optional[float] = Query(None),
    mass_max: Optional[float] = Query(None),
    db: AsyncSession = Depends(get_db),
    user_id: int | None = Depends(get_optional_user_id),
):
    # Только опубликованные и не удалённые
    stmt = select(Gas).where(Gas.status == "published")
    result = await db.execute(stmt)
    published = result.scalars().all()

    # Глобальный диапазон молярных масс для слайдера
    all_masses = [g.molar_mass for g in published if g.molar_mass is not None]
    global_min = min(all_masses) if all_masses else 0.0
    global_max = max(all_masses) if all_masses else 100.0

    cur_min = mass_min if mass_min is not None else global_min
    cur_max = mass_max if mass_max is not None else global_max

    # Фильтрация
    filtered = [g for g in published
                if (mass_min is None or (g.molar_mass is not None and g.molar_mass >= mass_min))
                and (mass_max is None or (g.molar_mass is not None and g.molar_mass <= mass_max))]

    # Количество лайков для каждого газа в filtered
    liked_ids = await _liked_ids(db, user_id)

    gas_data = []
    for g in filtered:
        cnt = await _likes_count(db, g.id)
        gas_data.append({
            "id": g.id,
            "name": g.name,
            "molar_mass": g.molar_mass,
            "density": g.density,
            "image_url": g.image_url,
            "video_url": g.video_url,
            "likes_count": cnt,
            "liked": g.id in liked_ids,
        })

    return templates.TemplateResponse(
        request=request,
        name="gases.html",
        context={
            "gases": gas_data,
            "global_min": global_min,
            "global_max": global_max,
            "mass_min": cur_min,
            "mass_max": cur_max,
        },
    )


# ---------------------------------------------------------------
# GET /feed/ — лента (первый опубликованный газ)
# ---------------------------------------------------------------

@router.get("/feed/")
async def get_feed_default(request: Request, db: AsyncSession = Depends(get_db),
    user_id: int | None = Depends(get_optional_user_id),
):
    stmt = select(Gas).where(Gas.status == "published").order_by(Gas.id)
    result = await db.execute(stmt)
    published = result.scalars().all()

    if not published:
        return templates.TemplateResponse(
            request=request,
            name="feed.html",
            context={"gas": None, "likes_count": 0, "liked": False},
        )

    gas = published[0]
    cnt = await _likes_count(db, gas.id)
    liked_ids = await _liked_ids(db, user_id)

    return templates.TemplateResponse(
        request=request,
        name="feed.html",
        context={
            "gas": gas,
            "likes_count": cnt,
            "liked": gas.id in liked_ids,
            "attributes": await get_gas_attributes(db, gas.id),
        },
    )


# ---------------------------------------------------------------
# GET /feed/{gas_id} — лента по ID; ?next=true — следующий
# ---------------------------------------------------------------

@router.get("/feed/{gas_id}")
async def get_feed(
    request: Request,
    gas_id: int,
    next: bool = Query(False, alias="next"),
    db: AsyncSession = Depends(get_db),
    user_id: int | None = Depends(get_optional_user_id),
):
    stmt = select(Gas).where(Gas.status == "published").order_by(Gas.id)
    result = await db.execute(stmt)
    published = result.scalars().all()

    # Ищем текущий газ
    current = None
    for g in published:
        if g.id == gas_id:
            current = g
            break
    if current is None:
        return templates.TemplateResponse(
            request=request,
            name="feed.html",
            context={"gas": None, "likes_count": 0, "liked": False},
            status_code=404,
        )

    if next:
        idx = 0
        for i, g in enumerate(published):
            if g.id == current.id:
                idx = i
                break
        gas_to_show = published[(idx + 1) % len(published)]
    else:
        gas_to_show = current

    cnt = await _likes_count(db, gas_to_show.id)
    liked_ids = await _liked_ids(db, user_id)

    return templates.TemplateResponse(
        request=request,
        name="feed.html",
        context={
            "gas": gas_to_show,
            "likes_count": cnt,
            "liked": gas_to_show.id in liked_ids,
            "attributes": await get_gas_attributes(db, gas_to_show.id),
        },
    )


# ---------------------------------------------------------------
# GET /add/ — страница черновика / добавления
# ---------------------------------------------------------------

@router.get("/add/")
async def get_add(request: Request, db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    stmt = select(Gas).where(Gas.status == "draft", Gas.creator_id == user_id)
    result = await db.execute(stmt)
    draft = result.scalars().first()

    return templates.TemplateResponse(
        request=request,
        name="add.html",
        context={"gas": draft},
    )


# ---------------------------------------------------------------
# POST /add/ — сохранение нового газа в БД (через ORM)
# ---------------------------------------------------------------

@router.post("/add/")
async def post_add(
    name: str = Form(..., min_length=1, max_length=100),
    image: UploadFile | None = File(None),
    video: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    name = name.strip()
    if not name:
        raise HTTPException(422, "Введите название газа")
    await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    draft = await db.scalar(select(Gas.id).where(Gas.creator_id == user_id, Gas.status == "draft").limit(1))
    if draft is not None:
        return RedirectResponse(url="/add/", status_code=303)
    async def save_media(upload: UploadFile | None, expected_type: str) -> tuple[str, str]:
        if upload is None or not upload.filename:
            return "", DEFAULT_IMAGE_URL if expected_type == "image" else DEFAULT_VIDEO_URL
        if not upload.content_type or not upload.content_type.startswith(f"{expected_type}/"):
            return "", DEFAULT_IMAGE_URL if expected_type == "image" else DEFAULT_VIDEO_URL
        suffix = Path(upload.filename).suffix.lower()
        filename = f"{expected_type}-{uuid4().hex}{suffix}"
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(UPLOADS_DIR / filename, "wb") as output:
            await output.write(await upload.read())
        return filename, f"/static/uploads/{filename}"

    image_key, image_url = await save_media(image, "image")
    video_key, video_url = await save_media(video, "video")

    new_gas = Gas(
        name=name,
        image_key=image_key,
        video_key=video_key,
        image_url=image_url,
        video_url=video_url,
        status="draft",
        creator_id=user_id,
    )
    db.add(new_gas)
    await db.commit()
    await db.refresh(new_gas)
    return RedirectResponse(url="/add/", status_code=303)


# ---------------------------------------------------------------
# POST /publish/{gas_id} — публикация черновика (через ORM)
# ---------------------------------------------------------------

@router.post("/publish/{gas_id}")
async def publish_gas(gas_id: int,
    description: str | None = Form(None, max_length=1000),
    molar_mass: float | None = Form(None, gt=0, allow_inf_nan=False),
    density: float | None = Form(None, gt=0, allow_inf_nan=False),
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    stmt = select(Gas).where(Gas.id == gas_id, Gas.creator_id == user_id, Gas.status == "draft").with_for_update()
    result = await db.execute(stmt)
    gas = result.scalar_one_or_none()

    if gas is None:
        raise HTTPException(404, "Черновик пользователя не найден")
    description = (description or "").strip()
    if not description or molar_mass is None or density is None:
        raise HTTPException(422, "Введите описание, молярную массу и плотность газа")
    gas.description = description
    gas.molar_mass = molar_mass
    gas.density = density
    gas.published_at = datetime.now(timezone.utc)
    gas.status = "published"
    await db.commit()

    return RedirectResponse(url="/gases/", status_code=303)


# ---------------------------------------------------------------
# POST /delete/{gas_id} — мягкое удаление через курсор (raw SQL)
# ---------------------------------------------------------------

@router.post("/delete/{gas_id}")
async def delete_gas(gas_id: int, db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """
    Мягкое удаление (soft delete) через сырой SQL-запрос (курсор).
    Требование Лабы 2: удаление реализовать именно через raw SQL / text().
    """
    update_query = text("""
        UPDATE gases
        SET status = 'deleted'
        WHERE id = :id AND creator_id = :user_id AND status = 'published'
    """)
    result = await db.execute(update_query, {"id": gas_id, "user_id": user_id})
    if not result.rowcount:
        raise HTTPException(404, "Опубликованный газ пользователя не найден")
    await db.commit()

    return RedirectResponse(url="/gases/", status_code=303)


# ---------------------------------------------------------------
# POST /like/{gas_id} — лайк / снятие лайка (через ORM)
# ---------------------------------------------------------------

@router.post("/like/{gas_id}")
async def toggle_like(
    gas_id: int,
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    gas = await db.scalar(select(Gas).where(Gas.id == gas_id, Gas.status == "published"))
    if gas is None:
        raise HTTPException(404, "Опубликованный газ не найден")
    stmt = select(Like).where(Like.user_id == user_id, Like.gas_id == gas_id)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()

    if existing:
        await db.delete(existing)
    else:
        new_like = Like(user_id=user_id, gas_id=gas_id)
        db.add(new_like)

    await db.commit()
    return RedirectResponse(url="/gases/", status_code=303)
