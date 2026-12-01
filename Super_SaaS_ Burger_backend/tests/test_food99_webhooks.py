import hashlib
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.models.food99_callback import Food99Callback
from app.routers.food99_webhooks import router


def test_signed_callbacks_are_recorded_once_with_exact_app_id(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Food99Callback.__table__.create(engine)

    def database():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = database
    app_id = 5764607801871631353
    secret = "test-only"
    monkeypatch.setenv("FOOD99_TEST_APP_ID", str(app_id))
    monkeypatch.setenv("FOOD99_TEST_APP_SECRET", secret)
    event = {"app_id": app_id, "app_shop_id": "42", "type": "orderNew", "timestamp": 1700000000, "data": {"order_id": app_id + 1}}
    body = json.dumps(event, indent=2).encode()
    signature = hashlib.md5(body + secret.encode()).hexdigest()
    url = "/api/webhooks/99food/test"
    headers = {"didi-header-sign": signature}
    with TestClient(app) as client:
        assert client.post(url, content=body).status_code == 401
        assert client.post(url, content=body + b" ", headers=headers).status_code == 401
        for _ in range(2):
            response = client.post(url, content=body, headers=headers)
            assert response.status_code == 200
            assert response.json() == {"errno": 0, "errmsg": "ok"}
        monkeypatch.setenv("FOOD99_TEST_APP_ID", str(app_id + 1))
        assert client.post(url, content=body, headers=headers).status_code == 403
        monkeypatch.delenv("FOOD99_TEST_APP_SECRET")
        assert client.post(url, content=body, headers=headers).status_code == 503

    with Session(engine) as db:
        receipt = db.query(Food99Callback).one()
        assert receipt.app_id == str(app_id)
        assert receipt.app_shop_id == "42"
        assert receipt.event_type == "orderNew"


def test_sandbox_order_is_imported_once_and_closed_by_provider(monkeypatch):
    from sqlalchemy import select

    from app.models.food99_test_order import Food99TestOrder
    from app.models.tenant import Tenant
    from app.routers import food99_webhooks

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for model in (Tenant, Food99Callback, Food99TestOrder):
        model.__table__.create(engine)

    with Session(engine) as db:
        db.add(Tenant(id=17, slug="tempero"))
        db.commit()

    for key, value in {
        "APP_ID": "5764607671653632106",
        "APP_SECRET": "test",
        "APP_SHOP_ID": "tempero-teste",
        "SHOP_ID": "5764619794814339755",
        "TENANT_SLUG": "tempero",
    }.items():
        monkeypatch.setenv(f"FOOD99_TEST_{key}", value)

    order_id = 5764704118019001066
    fetched = []

    def fetch_order(client, app_id, secret, app_shop_id, shop_id, external_id):
        fetched.append((app_shop_id, shop_id, external_id))
        return {
            "order_index": 1,
            "price": {"real_pay_price": 2790},
            "order_items": [{"name": "Burger", "amount": 1, "sub_item_list": [{"name": "Queijo", "amount": 2}]}],
        }

    monkeypatch.setattr(food99_webhooks, "fetch_order", fetch_order)

    def database():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = database

    def send(client, event_type, timestamp, shop):
        raw = json.dumps({
            "app_id": 5764607671653632106,
            "app_shop_id": shop,
            "type": event_type,
            "timestamp": timestamp,
            "data": json.dumps({"order_id": order_id}),
        }).encode()
        signature = hashlib.md5(raw + b"test").hexdigest()
        response = client.post("/api/webhooks/99food/test", content=raw, headers={"didi-header-sign": signature})
        assert response.json() == {"errno": 0, "errmsg": "ok"}

    with TestClient(app) as client:
        send(client, "orderNew", 1, "outra-loja")
        send(client, "orderNew", 2, "tempero-teste")
        send(client, "orderNew", 3, "tempero-teste")
        with Session(engine) as db:
            order = db.scalars(select(Food99TestOrder)).one()
            assert order.tenant_id == 17
            assert order.card["food99_order_id"] == str(order_id)
            assert order.card["total"] == 27.90
            assert order.card["itens"][0]["modifiers"] == [{"name": "2x Queijo"}]

        send(client, "orderCancel", 4, "tempero-teste")
        send(client, "orderNew", 5, "tempero-teste")
        with Session(engine) as db:
            assert db.get(Food99TestOrder, (17, str(order_id))).card is None

    assert fetched == [("tempero-teste", "5764619794814339755", str(order_id))]
