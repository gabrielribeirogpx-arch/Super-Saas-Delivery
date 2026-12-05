from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

from alembic import command
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.main import app
from app.models.food99_production import Food99ProductionBinding, Food99ProductionOrderReceipt
from app.models.tenant import Tenant

APP_ID = 5764607000000000101
ORDER_ID = 5764705000000000101
SECRET = "synthetic-production-signature-key"
URL = "/api/webhooks/99food/production"


@pytest.fixture
def client(monkeypatch, history_pg):
    engine, config = history_pg
    command.upgrade(config, "head")
    monkeypatch.setenv("FOOD99_PRODUCTION_INGRESS_ENABLED", "1")
    monkeypatch.setenv("FOOD99_PRODUCTION_APP_ID", str(APP_ID))
    monkeypatch.setenv("FOOD99_PRODUCTION_APP_SECRET", SECRET)
    monkeypatch.setenv("FOOD99_TEST_APP_SECRET", "synthetic-sandbox-signature-key")
    with Session(engine) as db:
        db.add_all([Tenant(id=81001, slug="fixture-81001"), Tenant(id=81002, slug="fixture-81002")])
        db.flush()
        db.add_all([
            Food99ProductionBinding(app_id=str(APP_ID), app_shop_id="alpha", shop_id="101", tenant_id=81001),
            Food99ProductionBinding(app_id=str(APP_ID), app_shop_id="beta", shop_id="102", tenant_id=81002),
        ])
        db.commit()
    def database():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    yield TestClient(app), engine


def send(client, shop="alpha", app_id=APP_ID, kind="orderNew", data=None, secret=SECRET):
    body = json.dumps({
        "app_id": app_id, "app_shop_id": shop, "type": kind, "timestamp": 1760000000,
        "data": {"order_id": ORDER_ID, "name": "unused synthetic name"} if data is None else data,
    }).encode()
    sign = hashlib.md5(body + secret.encode()).hexdigest()
    return client.post(URL, content=body, headers={"didi-header-sign": sign})


def receipts(engine):
    with Session(engine) as db:
        return [(row.order_id, row.tenant_id) for row in db.scalars(
            select(Food99ProductionOrderReceipt).order_by(Food99ProductionOrderReceipt.tenant_id)
        )]


def test_disabled_and_scope(client, monkeypatch):
    client, engine = client
    monkeypatch.delenv("FOOD99_PRODUCTION_INGRESS_ENABLED")
    assert send(client).status_code == 404
    monkeypatch.setenv("FOOD99_PRODUCTION_INGRESS_ENABLED", "1")
    assert send(client, secret="synthetic-sandbox-signature-key").status_code == 401
    assert send(client, app_id=APP_ID + 1).status_code == 403
    assert send(client, shop="unmapped").status_code == 403
    assert send(client, shop="beta", data={"order_id": ORDER_ID, "shop_id": 101}).status_code == 403
    assert send(client, kind="orderCancel").json()["errno"] != 0
    assert receipts(engine) == []


def test_concurrent_replay_retains_once_per_mapped_shop(client):
    client, engine = client
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: send(client), range(2)))
    assert [response.json() for response in responses] == [{"errno": 0, "errmsg": "ok"}] * 2
    assert send(client, shop="beta", data=json.dumps({"order_id": str(ORDER_ID)})).status_code == 200
    assert receipts(engine) == [(str(ORDER_ID), 81001), (str(ORDER_ID), 81002)]


def test_signed_binding_change_suspends_and_never_grants(client):
    client, engine = client
    assert send(client).status_code == 200
    assert send(client, kind="shopBindStatus", data={"appShopIDList": ["alpha"], "bindStatus": "unbind"}).status_code == 200
    assert send(client).status_code == 403
    assert send(client, kind="shopBindStatus", data={"appShopIDList": ["alpha"], "bindStatus": "bind"}).status_code == 200
    assert send(client).status_code == 403
    assert send(client, shop="beta").status_code == 200
    assert receipts(engine) == [(str(ORDER_ID), 81001), (str(ORDER_ID), 81002)]


def test_failed_commit_is_not_acknowledged(client):
    client, engine = client
    class FailingSession(Session):
        def commit(self):
            raise OperationalError(None, None, RuntimeError("synthetic internal failure"))

    def database():
        with FailingSession(engine) as db:
            yield db

    app.dependency_overrides[get_db] = database
    try:
        response = send(client)
    finally:
        app.dependency_overrides.pop(get_db)
    assert response.status_code == 503
    assert response.json() == {"errno": 1, "errmsg": "event not retained"}
    assert receipts(engine) == []
