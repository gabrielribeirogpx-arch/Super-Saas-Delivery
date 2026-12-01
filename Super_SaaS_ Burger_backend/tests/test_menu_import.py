from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.menu_category import MenuCategory
from app.models.menu_item import MenuItem
from app.models.tenant import Tenant
from app.services.menu_import import ifood_import_item, import_menu_items, parse_catalog_csv


def test_import_csv_is_retry_safe_and_keeps_stores_separate():
    engine = create_engine("sqlite://")
    for model in (Tenant, MenuCategory, MenuItem):
        model.__table__.create(engine)
    catalog = parse_catalog_csv("categoria;nome;preco;foto_url\nLanches;Hambúrguer;25,90;https://example.com/foto.png".encode())
    with Session(engine) as db:
        db.add_all([Tenant(id=11, slug="first"), Tenant(id=12, slug="second")])
        db.commit()
        assert import_menu_items(db, 11, catalog) == {"created": 1, "skipped": 0}
        assert import_menu_items(db, 11, catalog) == {"created": 0, "skipped": 1}
        assert import_menu_items(db, 12, catalog) == {"created": 1, "skipped": 0}
        first, second = db.query(MenuItem).order_by(MenuItem.tenant_id).all()
        assert first.category_id != second.category_id
        assert first.price_cents == second.price_cents == 2590
        assert first.image_url == "https://example.com/foto.png"
        assert not first.active and not second.active


def test_ifood_import_uses_primary_product_and_catalog_price():
    item = ifood_import_item("Lanches", {
        "item": {"productId": "primary", "price": {"value": 23.5}},
        "products": [
            {"id": "option", "name": "Complemento"},
            {"id": "primary", "name": "Sanduíche", "description": "Da casa", "imagePath": "merchant/sanduiche.jpg"},
        ],
    })
    assert item.name == "Sanduíche"
    assert item.description == "Da casa"
    assert item.price_cents == 2350
    assert item.image_url == "https://static-images.ifood.com.br/image/upload/t_high/pratos/merchant/sanduiche.jpg"
