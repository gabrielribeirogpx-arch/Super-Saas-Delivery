import csv
import io
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.models.menu_category import MenuCategory
from app.models.menu_item import MenuItem
from app.models.tenant import Tenant


class ImportedItem(BaseModel):
    category: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    price_cents: int = Field(ge=0, le=99_999_999)
    image_url: str | None = Field(default=None, max_length=2048)


def parse_price(value) -> int:
    try:
        normalized = str(value).strip()
        if "," in normalized:
            normalized = normalized.replace(".", "").replace(",", ".")
        cents = Decimal(normalized) * 100
        if not cents.is_finite() or cents != cents.to_integral_value() or not 0 <= cents <= 99_999_999:
            raise ValueError
        return int(cents)
    except (InvalidOperation, ValueError):
        raise ValueError("Preço inválido. Use um valor em reais com até duas casas decimais.") from None


def image_url(value: str) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("A URL da foto deve começar com https://.")
    return value


def parse_catalog_csv(content: bytes) -> list[ImportedItem]:
    try:
        data = content.decode("utf-8-sig")
        first_line = data.splitlines()[0] if data else ""
        reader = csv.DictReader(io.StringIO(data), delimiter=";" if ";" in first_line else ",", strict=True)
        if not {"categoria", "nome", "preco"}.issubset(reader.fieldnames or []):
            raise HTTPException(422, "O CSV precisa conter as colunas categoria, nome e preco.")
        items = []
        for row in reader:
            try:
                if None in row or any(row[field] is None for field in ("categoria", "nome", "preco")):
                    raise ValueError
                items.append(ImportedItem(
                    category=row["categoria"].strip(), name=row["nome"].strip(),
                    description=(row.get("descricao") or "").strip(),
                    price_cents=parse_price(row["preco"]),
                    image_url=image_url((row.get("foto_url") or "").strip()),
                ))
            except ValueError:
                raise HTTPException(422, f"Linha {reader.line_num} inválida. Confira categoria, nome, preço e URL HTTPS da foto.") from None
            if len(items) > 1000:
                raise HTTPException(422, "Divida o CSV em arquivos de até 1.000 produtos.")
        if not items:
            raise HTTPException(422, "O CSV não contém produtos.")
        return items
    except (UnicodeError, csv.Error):
        raise HTTPException(422, "Use um arquivo CSV salvo em UTF-8.") from None


def ifood_import_item(category: str, entry: dict) -> ImportedItem:
    item = entry.get("item", entry)
    products = entry.get("products") or []
    product = next((p for p in products if p.get("id") == item.get("productId")), None) or item.get("product") or {}
    photo = product.get("imageUrl") or item.get("imageUrl")
    path = product.get("imagePath") or item.get("imagePath")
    if not photo and isinstance(path, str) and path:
        photo = path if path.startswith("https://") else (
            "https://static-images.ifood.com.br/image/upload/t_high/pratos/" + quote(path.lstrip("/"), safe="/")
        )
    return ImportedItem(
        category=category.strip(), name=(product.get("name") or item.get("name") or "").strip(),
        description=product.get("description") or item.get("description") or "",
        price_cents=parse_price((item.get("price") or {}).get("value")),
        image_url=image_url(photo or ""),
    )


def import_menu_items(db, tenant_id: int, items: list[ImportedItem]) -> dict[str, int]:
    # Serialize imports for the same store, including retries after a lost response.
    db.query(Tenant.id).filter(Tenant.id == tenant_id).with_for_update().one()
    categories = db.query(MenuCategory).filter_by(tenant_id=tenant_id).order_by(MenuCategory.id).all()
    category_ids = {}
    for category in categories:
        category_ids.setdefault(category.name.strip().casefold(), category.id)
    existing = {
        (category_id, name.strip().casefold())
        for category_id, name in db.query(MenuItem.category_id, MenuItem.name).filter_by(tenant_id=tenant_id)
    }
    created = skipped = 0
    for item in items:
        category_key = item.category.casefold()
        if category_key not in category_ids:
            category = MenuCategory(tenant_id=tenant_id, name=item.category, active=True)
            db.add(category)
            db.flush()
            category_ids[category_key] = category.id
        category_id = category_ids[category_key]
        key = category_id, item.name.casefold()
        if key in existing:
            skipped += 1
            continue
        db.add(MenuItem(
            tenant_id=tenant_id, category_id=category_id, name=item.name,
            description=item.description, price_cents=item.price_cents,
            image_url=item.image_url, active=False,
        ))
        existing.add(key)
        created += 1
    db.commit()
    return {"created": created, "skipped": skipped}
