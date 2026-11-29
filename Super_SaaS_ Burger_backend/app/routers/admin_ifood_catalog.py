from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.routers.admin_ifood_merchant import Access
from app.services.ifood_events import IFOOD_API

router = APIRouter(prefix="/integrations/ifood/catalog")
CatalogName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
CatalogPrice = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
CatalogStatus = Literal["AVAILABLE", "UNAVAILABLE"]
CatalogChannel = Literal["DEFAULT", "WHITELABEL", "INDOOR"]


class IFoodCatalogCategory(BaseModel):
    id: UUID | None = None
    name: CatalogName
    status: CatalogStatus = "AVAILABLE"


class IFoodCatalogChannelOverride(BaseModel):
    catalogContext: CatalogChannel
    price: CatalogPrice
    status: CatalogStatus


class IFoodCatalogOption(BaseModel):
    id: UUID
    product_id: UUID
    name: CatalogName
    price: CatalogPrice


class IFoodCatalogGroup(BaseModel):
    id: UUID
    name: CatalogName
    minimum: int = Field(ge=0)
    maximum: int = Field(ge=1)
    options: list[IFoodCatalogOption] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_limits(self):
        if not self.minimum <= self.maximum <= len(self.options):
            raise ValueError("Confira o mínimo e o máximo de opções do grupo.")
        return self


class IFoodCatalogItem(BaseModel):
    id: UUID
    product_id: UUID
    category_id: UUID
    name: CatalogName
    description: str = Field(default="", max_length=1000)
    price: CatalogPrice
    status: CatalogStatus
    groups: list[IFoodCatalogGroup] = Field(default_factory=list, max_length=20)
    channels: list[IFoodCatalogChannelOverride] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def unique_references(self):
        ids = [self.id, self.product_id]
        for group in self.groups:
            ids.append(group.id)
            for option in group.options:
                ids.extend((option.id, option.product_id))
        if len(set(ids)) != len(ids) or len({channel.catalogContext for channel in self.channels}) != len(self.channels):
            raise ValueError("Identificadores e canais devem ser únicos no item.")
        return self


class IFoodCatalogPriceChange(BaseModel):
    price: CatalogPrice
    channel: CatalogChannel | None = None


class IFoodCatalogStatusChange(BaseModel):
    status: CatalogStatus
    channel: CatalogChannel | None = None


def catalog_request(access: tuple[str, str], method: str, path: str, body: dict | None = None):
    token, merchant = access
    try:
        result = httpx.request(
            method, f"{IFOOD_API}/catalog/v2.0/merchants/{merchant}{path}",
            headers={"Authorization": f"Bearer {token}"}, json=body, timeout=10,
        )
        result.raise_for_status()
        return result.json() if result.content else None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        messages = {
            400: "O iFood recusou os dados do cardápio. Confira os campos preenchidos.",
            401: "A autorização do iFood expirou. Verifique a conexão da loja.",
            403: "O iFood recusou o acesso ao cardápio. Confira se o módulo Catalog está habilitado.",
            404: "O iFood não encontrou o recurso solicitado nesta loja.",
            409: "O iFood identificou um conflito no cardápio. Atualize a consulta antes de tentar novamente.",
            422: "O iFood recusou os dados do cardápio. Confira os campos preenchidos.",
            429: "O iFood limitou as consultas. Aguarde e tente novamente.",
        }
        raise HTTPException(
            409 if status == 401 else status if status in messages else 502,
            messages.get(status, "O iFood não conseguiu processar a operação no cardápio."),
        ) from None
    except (httpx.RequestError, ValueError):
        raise HTTPException(502, "Não foi possível confirmar a operação no cardápio do iFood.") from None


@router.get("/catalogs")
def list_catalogs(access: Access):
    return catalog_request(access, "GET", "/catalogs")


@router.get("/catalogs/{catalog_id}/categories")
def list_categories(catalog_id: UUID, access: Access):
    return catalog_request(access, "GET", f"/catalogs/{catalog_id}/categories")


@router.post("/catalogs/{catalog_id}/categories")
def save_category(catalog_id: UUID, payload: IFoodCatalogCategory, access: Access):
    return catalog_request(
        access, "POST", f"/catalogs/{catalog_id}/categories",
        {**payload.model_dump(mode="json", exclude_none=True), "template": "DEFAULT"},
    )


@router.get("/categories/{category_id}/items")
def list_items(category_id: UUID, access: Access):
    return catalog_request(access, "GET", f"/categories/{category_id}/items")


@router.get("/items/{item_id}")
def item_details(item_id: UUID, access: Access):
    return catalog_request(access, "GET", f"/items/{item_id}/flat")


@router.put("/items")
def save_item(payload: IFoodCatalogItem, access: Access):
    products = [{
        "id": str(payload.product_id), "name": payload.name, "description": payload.description,
        "optionGroups": [
            {"id": str(group.id), "min": group.minimum, "max": group.maximum}
            for group in payload.groups
        ],
    }]
    groups = []
    options = []
    for group in payload.groups:
        groups.append({
            "id": str(group.id), "name": group.name, "optionGroupType": "OFFER_UNIT",
            "status": "AVAILABLE", "optionIds": [str(option.id) for option in group.options],
        })
        for option in group.options:
            products.append({"id": str(option.product_id), "name": option.name})
            options.append({
                "id": str(option.id), "productId": str(option.product_id),
                "price": {"value": float(option.price)}, "status": "AVAILABLE",
            })
    item = {
        "id": str(payload.id), "categoryId": str(payload.category_id), "type": "DEFAULT",
        "status": payload.status, "price": {"value": float(payload.price)},
        "contextModifiers": [
            {"catalogContext": channel.catalogContext, "price": {"value": float(channel.price)}, "status": channel.status}
            for channel in payload.channels
        ],
    }
    return catalog_request(access, "PUT", "/items", {
        "item": item, "products": products, "optionGroups": groups, "options": options,
    })


@router.patch("/items/{item_id}/price")
def change_price(item_id: UUID, payload: IFoodCatalogPriceChange, access: Access):
    value = float(payload.price)
    price = {"priceByCatalog": [{"catalogContext": payload.channel, "value": value}]} if payload.channel else {"price": {"value": value}}
    return catalog_request(access, "PATCH", "/items/price", {"itemId": str(item_id), **price})


@router.patch("/items/{item_id}/status")
def change_status(item_id: UUID, payload: IFoodCatalogStatusChange, access: Access):
    status = {"statusByCatalog": [{"catalogContext": payload.channel, "status": payload.status}]} if payload.channel else {"status": payload.status}
    return catalog_request(access, "PATCH", "/items/status", {"itemId": str(item_id), **status})
