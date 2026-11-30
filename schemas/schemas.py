from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class GasAttributeEntry(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class GasPublication(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)] | None = None
    molar_mass: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    density: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    attributes: list[GasAttributeEntry] | None = Field(
        default=None,
        description="Характеристики газа при публикации. Пустой список очищает значения.",
    )

    @model_validator(mode="after")
    def check_unique_attribute_names(self):
        if self.attributes is not None:
            names = {attribute.name for attribute in self.attributes}
            if len(names) != len(self.attributes):
                raise ValueError("Наименования характеристик одного газа должны различаться")
        return self


class GasCard(BaseModel):
    id: int
    name: str
    molar_mass: float | None
    density: float | None
    description: str | None
    image_key: str
    video_key: str
    image_url: str
    video_url: str
    status: str
    creator_id: int
    created_at: datetime
    published_at: datetime | None


class GasCatalogCard(GasCard):
    is_creator: Literal[0, 1]
    likes_count: int


class GasFeedCard(GasCard):
    attributes: list[GasAttributeEntry]
    likes: int
    is_liked: Literal[0, 1]
