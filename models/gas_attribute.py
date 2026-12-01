from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint

from db.base import Base


class GasAttribute(Base):
    __tablename__ = "gas_attributes"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)


class GasAttributeValue(Base):
    __tablename__ = "gas_attribute_values"
    __table_args__ = (
        UniqueConstraint("gas_id", "attribute_id", name="uq_gas_attribute_values_pair"),
    )

    id = Column(Integer, primary_key=True)
    gas_id = Column(Integer, ForeignKey("gases.id"), nullable=False)
    attribute_id = Column(Integer, ForeignKey("gas_attributes.id"), nullable=False, index=True)
    value = Column(String(255), nullable=False)
