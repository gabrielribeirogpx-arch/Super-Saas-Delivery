from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, Field, model_validator

CategoryIcon = Literal["burger", "meal", "drink", "pizza", "dessert", "generic"]


class StorefrontBanner(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    image_url: AnyHttpUrl
    desktop_image_url: AnyHttpUrl | None = None
    image_only: bool = False
    title: str = Field(default="", max_length=100)
    subtitle: str = Field(default="", max_length=200)
    button_label: str = Field(default="", max_length=40)
    text_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    button_color: str = Field(default="#c2410c", pattern=r"^#[0-9a-fA-F]{6}$")
    position: Literal["left", "center", "right"] = "left"
    overlay: int = Field(default=65, ge=0, le=100)
    active: bool = True
    starts_on: date | None = None
    ends_on: date | None = None
    action: Literal["none", "product", "category", "coupon", "menu", "external"] = "none"
    target_id: int | None = None
    external_url: AnyHttpUrl | None = None

    @model_validator(mode="after")
    def validate_destination(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("A data final deve ser igual ou posterior à inicial.")
        if self.action in {"product", "category", "coupon"} and not self.target_id:
            raise ValueError("Selecione um destino para o banner.")
        if self.action == "external" and not self.external_url:
            raise ValueError("Informe um link HTTP ou HTTPS.")
        return self


class StorefrontDesign(BaseModel):
    action_icon_tone: Literal["auto", "dark", "light"] = "auto"
    banners: list[StorefrontBanner] = Field(default_factory=list, max_length=20)
    category_icons: dict[int, CategoryIcon] = Field(default_factory=dict)
