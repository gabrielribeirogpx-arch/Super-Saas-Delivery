import base64
import binascii
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.services.menu_import import import_menu_items, ifood_import_item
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
    status: CatalogStatus = "AVAILABLE"
    image_path: str | None = Field(default=None, max_length=512)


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
    image_path: str | None = Field(default=None, max_length=512)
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


def catalog_request(access: tuple[str, str], method: str, path: str, body: dict | list[dict] | None = None):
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
    if payload.id is not None:
        return catalog_request(
            access, "PATCH", f"/catalogs/{catalog_id}/categories/{payload.id}",
            payload.model_dump(mode="json", exclude={"id"}),
        )
    return catalog_request(
        access, "POST", f"/catalogs/{catalog_id}/categories",
        {**payload.model_dump(mode="json", exclude_none=True), "template": "DEFAULT"},
    )


@router.get("/categories/{category_id}/items")
def list_items(category_id: UUID, access: Access):
    payload = catalog_request(access, "GET", f"/categories/{category_id}/items")
    if payload is None:
        return []
    items = payload.get("items", payload.get("data")) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise HTTPException(502, "O iFood retornou um formato inesperado ao consultar esta categoria.")
    for entry in items:
        item = entry.get("item", entry) if isinstance(entry, dict) else None
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise HTTPException(502, "O iFood retornou um item inválido nesta categoria.")
    return items


@router.post("/catalogs/{catalog_id}/import")
def import_ifood_catalog(
    catalog_id: UUID,
    access: Access,
    category_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_role(["owner"])),
):
    categories = list_categories(catalog_id, access)
    if not isinstance(categories, list) or any(
        not isinstance(entry, dict) or not isinstance(entry.get("name"), str) for entry in categories
    ):
        raise HTTPException(502, "O iFood retornou categorias em formato inesperado.")
    if category_id is not None:
        categories = [entry for entry in categories if entry.get("id") == str(category_id)]
        if not categories:
            raise HTTPException(404, "A categoria não pertence ao catálogo selecionado.")
    if len(categories) > 30:
        raise HTTPException(422, "Importe uma categoria por vez para catálogos com mais de 30 categorias.")

    imported = []
    for category in categories:
        try:
            category_uuid = UUID(category["id"])
            imported.extend(ifood_import_item(category["name"], entry) for entry in list_items(category_uuid, access))
        except (ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(502, f"Confira os dados dos itens da categoria {category['name']} no iFood.") from None
        if len(imported) > 1000:
            raise HTTPException(422, "Importe uma categoria por vez para catálogos com mais de 1.000 itens.")
    if not imported:
        return {"created": 0, "skipped": 0}
    return import_menu_items(db, user.tenant_id, imported)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: UUID, access: Access):
    if list_items(category_id, access):
        raise HTTPException(409, "Exclua ou mova os itens no Portal do Parceiro antes de excluir a categoria.")
    catalog_request(access, "DELETE", f"/categories/{category_id}")


@router.get("/items/{item_id}")
def item_details(item_id: UUID, access: Access):
    return catalog_request(access, "GET", f"/items/{item_id}/flat")


def _group_parts(incoming: list[IFoodCatalogGroup]):
    products = []
    groups = []
    options = []
    for group in incoming:
        groups.append({
            "id": str(group.id), "name": group.name, "optionGroupType": "OFFER_UNIT",
            "status": "AVAILABLE", "optionIds": [str(option.id) for option in group.options],
        })
        for option in group.options:
            product = {"id": str(option.product_id), "name": option.name}
            if option.image_path:
                product["imagePath"] = option.image_path
            products.append(product)
            options.append({
                "id": str(option.id), "productId": str(option.product_id),
                "price": {"value": float(option.price)}, "status": option.status,
            })
    return products, groups, options


@router.put("/items")
def save_item(payload: IFoodCatalogItem, access: Access):
    products = [{
        "id": str(payload.product_id), "name": payload.name, "description": payload.description,
        "optionGroups": [
            {"id": str(group.id), "min": group.minimum, "max": group.maximum}
            for group in payload.groups
        ],
    }]
    if payload.image_path:
        products[0]["imagePath"] = payload.image_path
    extra_products, groups, options = _group_parts(payload.groups)
    products.extend(extra_products)
    item = {
        "id": str(payload.id), "productId": str(payload.product_id), "categoryId": str(payload.category_id), "type": "DEFAULT",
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

class IFoodCatalogImage(BaseModel):
    image: str = Field(max_length=7_000_000)


class IFoodCatalogProductEdit(BaseModel):
    name: CatalogName
    image_path: str | None = Field(default=None, max_length=512)


class IFoodCatalogBatchPrice(BaseModel):
    product_id: UUID
    price: CatalogPrice


class IFoodCatalogBatchStatus(BaseModel):
    product_id: UUID
    status: CatalogStatus


@router.post("/image")
def upload_image(payload: IFoodCatalogImage, access: Access):
    prefix, _, content = payload.image.partition(",")
    try:
        image = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "Envie uma foto JPG ou PNG de até 5 MB.") from None
    signature = {
        "data:image/png;base64": b"\x89PNG\r\n\x1a\n",
        "data:image/jpeg;base64": b"\xff\xd8\xff",
    }.get(prefix)
    if not signature or not image.startswith(signature) or len(image) > 5 * 1024 * 1024:
        raise HTTPException(422, "Envie uma foto JPG ou PNG de até 5 MB.")
    result = catalog_request(access, "POST", "/image/upload", {"image": payload.image})
    if not isinstance(result, dict) or not isinstance(result.get("imagePath"), str) or not result["imagePath"]:
        raise HTTPException(502, "O iFood não retornou o caminho da foto.")
    return {"image_path": result["imagePath"]}


def _complete_item(item_id: UUID, access: Access):
    flat = item_details(item_id, access)
    parts = ("item", "products", "optionGroups", "options")
    if (
        not isinstance(flat, dict) or not isinstance(flat.get("item"), dict)
        or flat["item"].get("id") != str(item_id)
        or any(
            not isinstance(flat.get(key), list)
            or any(not isinstance(row, dict) or not row.get("id") for row in flat[key])
            for key in parts[1:]
        )
    ):
        raise HTTPException(502, "O iFood não retornou o item completo para edição.")
    return {key: flat[key] for key in parts}


@router.put("/items/{item_id}/groups")
def add_groups(item_id: UUID, payload: Annotated[list[IFoodCatalogGroup], Field(min_length=1, max_length=20)], access: Access):
    flat = _complete_item(item_id, access)
    option_products = {option.get("productId") for option in flat["options"]}
    primary_id = flat["item"].get("productId")
    candidates = [row for row in flat["products"] if row["id"] == primary_id] if primary_id else [
        row for row in flat["products"] if row["id"] not in option_products
    ]
    primary = candidates[0] if len(candidates) == 1 else None
    if primary is None:
        raise HTTPException(502, "O iFood não identificou o produto principal do item.")
    products, groups, options = _group_parts(payload)
    incoming = {
        "products": {row["id"]: row for row in products},
        "optionGroups": {row["id"]: row for row in groups},
        "options": {row["id"]: row for row in options},
    }
    references = {row["id"]: row for row in primary.get("optionGroups") or []}
    references.update({str(group.id): {"id": str(group.id), "min": group.minimum, "max": group.maximum} for group in payload})
    primary["optionGroups"] = list(references.values())
    for key, new_rows in incoming.items():
        existing = {row["id"]: row for row in flat[key]}
        existing.update(new_rows)
        flat[key] = list(existing.values())
    return catalog_request(access, "PUT", "/items", flat)


@router.put("/items/{item_id}/products/{product_id}")
def edit_product(item_id: UUID, product_id: UUID, payload: IFoodCatalogProductEdit, access: Access):
    flat = _complete_item(item_id, access)
    product = next((entry for entry in flat["products"] if entry.get("id") == str(product_id)), None)
    if product is None:
        raise HTTPException(404, "Produto ou complemento não encontrado neste item.")
    product["name"] = payload.name
    if payload.image_path:
        product["imagePath"] = payload.image_path
    return catalog_request(access, "PUT", "/items", flat)


@router.patch("/options/{option_id}/price")
def edit_option_price(option_id: UUID, payload: IFoodCatalogPriceChange, access: Access):
    return catalog_request(access, "PATCH", "/options/price", {
        "optionId": str(option_id), "price": {"value": float(payload.price)},
    })


@router.patch("/options/{option_id}/status")
def edit_option_status(option_id: UUID, payload: IFoodCatalogStatusChange, access: Access):
    return catalog_request(access, "PATCH", "/options/status", {"optionId": str(option_id), "status": payload.status})


@router.patch("/batches/price")
def batch_price(payload: Annotated[list[IFoodCatalogBatchPrice], Field(min_length=2, max_length=100)], access: Access):
    return catalog_request(access, "PATCH", "/products/price", [
        {"productId": str(row.product_id), "price": {"value": float(row.price)}, "resources": ["ITEM"]}
        for row in payload
    ])


@router.patch("/batches/status")
def batch_status(payload: Annotated[list[IFoodCatalogBatchStatus], Field(min_length=2, max_length=100)], access: Access):
    return catalog_request(access, "PATCH", "/products/status", [
        {"productId": str(row.product_id), "status": row.status, "resources": ["ITEM"]}
        for row in payload
    ])


@router.get("/batches/{batch_id}")
def batch_result(batch_id: UUID, access: Access):
    return catalog_request(access, "GET", f"/batch/{batch_id}")
