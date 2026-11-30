from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.gas_attribute import GasAttribute, GasAttributeValue
from schemas.schemas import GasAttributeEntry


async def get_gas_attributes(db: AsyncSession, gas_id: int) -> list[GasAttributeEntry]:
    rows = await db.execute(
        select(GasAttribute.name, GasAttributeValue.value)
        .join(GasAttributeValue, GasAttributeValue.attribute_id == GasAttribute.id)
        .where(GasAttributeValue.gas_id == gas_id)
        .order_by(GasAttribute.name)
    )
    return [GasAttributeEntry(name=name, value=value) for name, value in rows]


async def replace_gas_attributes(
    db: AsyncSession, gas_id: int, attributes: list[GasAttributeEntry]
) -> None:
    await db.execute(delete(GasAttributeValue).where(GasAttributeValue.gas_id == gas_id))
    # Use the same lock order across publications sharing attribute names.
    for entry in sorted(attributes, key=lambda item: item.name):
        stmt = select(GasAttribute.id).where(GasAttribute.name == entry.name)
        attribute_id = await db.scalar(stmt)
        if attribute_id is None:
            attribute = GasAttribute(name=entry.name)
            try:
                async with db.begin_nested():
                    db.add(attribute)
                    await db.flush()
            except IntegrityError:
                attribute_id = await db.scalar(stmt)
                if attribute_id is None:
                    raise
            else:
                attribute_id = attribute.id
        db.add(GasAttributeValue(gas_id=gas_id, attribute_id=attribute_id, value=entry.value))
