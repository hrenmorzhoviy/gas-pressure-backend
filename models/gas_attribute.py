from sqlalchemy import Column, ForeignKey, Integer, String

from db.base import Base


class GasAttribute(Base):
    __tablename__ = "gas_attributes"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)


class GasAttributeValue(Base):
    __tablename__ = "gas_attribute_values"

    gas_id = Column(Integer, ForeignKey("gases.id"), primary_key=True)
    attribute_id = Column(Integer, ForeignKey("gas_attributes.id"), primary_key=True, index=True)
    value = Column(String(255), nullable=False)
