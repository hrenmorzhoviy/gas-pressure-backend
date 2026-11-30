from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from miniopy_async.api import Minio
from sqlalchemy import case, func, select, literal
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from db.gas_attributes import get_gas_attributes, replace_gas_attributes
from db.minio import get_minio
from db.session import get_db
from models.gas import Gas
from models.like import Like
from models.user import User
from schemas.schemas import GasCard, GasCatalogCard, GasFeedCard, GasPublication

router = APIRouter(prefix="/api/gases", tags=["gases"])
from api.dependencies import get_current_user_id, get_optional_user_id


def gas_data(gas: Gas) -> dict:
    return {column.name: getattr(gas, column.name) for column in Gas.__table__.columns}


@router.get("", operation_id="listGases", response_model=list[GasCatalogCard], summary="Список опубликованных газов с фильтром")
async def list_gases(
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user_id)],
    molar_mass_min: float | None = None,
    molar_mass_max: float | None = None,
):
    likes_count = select(func.count(Like.id)).where(Like.gas_id == Gas.id).scalar_subquery()
    stmt = select(Gas, likes_count).where(Gas.status == "published")
    if molar_mass_min is not None:
        stmt = stmt.where(Gas.molar_mass >= molar_mass_min)
    if molar_mass_max is not None:
        stmt = stmt.where(Gas.molar_mass <= molar_mass_max)
    rows = (await db.execute(stmt.order_by(Gas.id))).all()
    return [
        {**gas_data(gas), "is_creator": int(gas.creator_id == user_id), "likes_count": count}
        for gas, count in rows
    ]


@router.get("/feed", operation_id="getGasFeed", summary="Лента опубликованных газов", response_model=GasFeedCard)
async def get_feed(
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int | None, Depends(get_optional_user_id)],
    gas_id: int | None = None,
    next_item: Annotated[bool, Query(alias="next")] = False,
):
    liked = func.max(case((Like.user_id == user_id, 1), else_=0)) if user_id is not None else literal(0)
    stmt = (
        select(Gas, func.count(Like.id), liked)
        .outerjoin(Like, Like.gas_id == Gas.id)
        .where(Gas.status == "published")
        .group_by(Gas.id)
    )
    if next_item and gas_id is not None:
        stmt = stmt.order_by(case((Gas.id > gas_id, 0), else_=1), Gas.id)
    else:
        stmt = stmt.order_by(Gas.id)
        if gas_id is not None:
            stmt = stmt.where(Gas.id == gas_id)
    row = (await db.execute(stmt.limit(1))).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Опубликованный газ не найден")
    gas, likes, is_liked = row
    return {
        **gas_data(gas),
        "attributes": await get_gas_attributes(db, gas.id),
        "likes": likes,
        "is_liked": int(bool(is_liked)),
    }


@router.get("/draft", operation_id="getGasDraft", response_model=GasCard, summary="Получить свой черновик", responses={401: {"description": "Требуется вход"}})
async def get_draft(
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int, Depends(get_current_user_id)],
):
    gas = await db.scalar(select(Gas).where(Gas.creator_id == user_id, Gas.status == "draft").limit(1))
    if gas is None:
        raise HTTPException(status_code=404, detail="Черновик не найден")
    return gas_data(gas)


async def upload_gas_media(storage: Minio, gas_id: int, upload: UploadFile) -> tuple[str, str]:
    suffix = Path(upload.filename or "").suffix.lower()
    key = f"gas-{gas_id}-{uuid4().hex}{suffix}"
    data = await upload.read()
    if not data:
        raise HTTPException(422, "Выбран пустой медиафайл")
    await storage.put_object(
        settings.MINIO_BUCKET, key, BytesIO(data), len(data), content_type=upload.content_type
    )
    return key, f"http://{settings.MINIO_HOST}/{settings.MINIO_BUCKET}/{key}"


@router.post("/draft", operation_id="saveGasDraft", response_model=GasCard, status_code=status.HTTP_201_CREATED, summary="Добавить газ с изображением и видео", responses={401: {"description": "Требуется вход"}})
async def save_draft(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage: Annotated[Minio, Depends(get_minio)],
    user_id: Annotated[int, Depends(get_current_user_id)],
    name: Annotated[str, Form(min_length=1, max_length=100)],
    image: Annotated[UploadFile | None, File()] = None,
    video: Annotated[UploadFile | None, File()] = None,
    description: Annotated[str | None, Form(max_length=1000)] = None,
    molar_mass: Annotated[float | None, Form(gt=0)] = None,
    density: Annotated[float | None, Form(gt=0)] = None,
):
    name = name.strip()
    if not name:
        raise HTTPException(422, "Введите название газа")
    if image is not None and not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=406, detail="Поле image должно содержать изображение")
    if video is not None and not (video.content_type or "").startswith("video/"):
        raise HTTPException(status_code=406, detail="Поле video должно содержать видео")
    await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    gas = await db.scalar(select(Gas).where(Gas.creator_id == user_id, Gas.status == "draft").limit(1).with_for_update())
    if gas is None:
        gas = Gas(name=name, creator_id=user_id, status="draft")
        db.add(gas)
        await db.flush()
    gas.name, gas.description = name, description
    gas.molar_mass, gas.density = molar_mass, density
    if image is not None:
        gas.image_key, gas.image_url = await upload_gas_media(storage, gas.id, image)
    if video is not None:
        gas.video_key, gas.video_url = await upload_gas_media(storage, gas.id, video)
    await db.commit()
    await db.refresh(gas)
    return gas_data(gas)


@router.put("/{gas_id}/publish", operation_id="publishGas", response_model=GasCard, summary="Опубликовать свой черновик", responses={401: {"description": "Требуется вход"}, 404: {"description": "Свой черновик не найден"}})
async def publish_gas(
    gas_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int, Depends(get_current_user_id)],
    publication: GasPublication | None = None,
):
    gas = await db.scalar(
        select(Gas)
        .where(Gas.id == gas_id, Gas.creator_id == user_id, Gas.status == "draft")
        .with_for_update()
    )
    if gas is None:
        raise HTTPException(status_code=404, detail="Черновик пользователя не найден")
    if publication is not None and publication.attributes is not None:
        await replace_gas_attributes(db, gas.id, publication.attributes)
    if publication is not None:
        for field in ("description", "molar_mass", "density"):
            value = getattr(publication, field)
            if value is not None:
                setattr(gas, field, value)
    gas.status = "published"
    gas.published_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(gas)
    return gas_data(gas)


@router.delete("/{gas_id}", operation_id="deleteGas", status_code=status.HTTP_204_NO_CONTENT, summary="Мягко удалить свой газ")
async def delete_gas(
    gas_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int, Depends(get_current_user_id)],
):
    gas = await db.scalar(select(Gas).where(Gas.id == gas_id, Gas.creator_id == user_id, Gas.status == "published"))
    if gas is None:
        raise HTTPException(status_code=404, detail="Опубликованный газ пользователя не найден")
    gas.status = "deleted"
    await db.commit()


@router.post("/{gas_id}/like", operation_id="setGasLike", status_code=status.HTTP_204_NO_CONTENT, summary="Поставить (1) или отменить (0) лайк")
async def set_like(
    gas_id: int,
    liked: Annotated[int, Query(ge=0, le=1, description="1 — поставить, 0 — снять лайк")],
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[int, Depends(get_current_user_id)],
):
    gas = await db.scalar(select(Gas).where(Gas.id == gas_id, Gas.status == "published"))
    if gas is None:
        raise HTTPException(status_code=404, detail="Опубликованный газ не найден")
    existing = await db.scalar(select(Like).where(Like.gas_id == gas_id, Like.user_id == user_id))
    if liked and existing:
        raise HTTPException(status_code=409, detail="Лайк уже поставлен")
    if not liked and existing is None:
        raise HTTPException(status_code=409, detail="Нельзя отменить отсутствующий лайк")
    if liked:
        db.add(Like(gas_id=gas_id, user_id=user_id))
    else:
        await db.delete(existing)
    await db.commit()
