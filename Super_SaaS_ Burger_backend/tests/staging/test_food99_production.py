from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from datetime import datetime, timezone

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
            Food99ProductionBinding(app_id=str(APP_ID), app_shop_id="alpha", shop_id="101", tenant_id=81001, verified_at=datetime.now(timezone.utc)),
            Food99ProductionBinding(app_id=str(APP_ID), app_shop_id="beta", shop_id="102", tenant_id=81002, verified_at=datetime.now(timezone.utc)),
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


class SimulatedProvider:
    def __init__(self):
        self.pages = {}
        self.on_page = lambda path: None
        self.on_confirm = lambda: {"errno": 0, "data": True}
        self.details = lambda: {
            "errno": 0,
            "data": {
                "order_id": ORDER_ID,
                "shop": {"shop_id": 101, "app_shop_id": "alpha"},
                "status": 100,
                "create_time": int(datetime.now(timezone.utc).timestamp()) - 10,
                "shop_confirm_time": 0,
            },
        }
        self.posts = 0
        self.reads = 0

    def shop_page(self, path, app_id, page, size):
        assert app_id == str(APP_ID)
        self.on_page(path)
        shops = self.pages.get(path, [{"shop_id": 103, "app_shop_id": "gamma", "bound_flag": 1}])
        return {"errno": 0, "data": {
            "page_no": page, "page_size": size, "total_page": (len(shops) + size - 1) // size,
            "total_cnt": len(shops), "shops": shops[(page - 1) * size:page * size],
        }}

    def order_detail(self, app_id, app_shop_id, order_id):
        assert (app_id, app_shop_id, order_id) == (str(APP_ID), "alpha", str(ORDER_ID))
        self.reads += 1
        return self.details()

    def confirm_order(self, app_id, app_shop_id, order_id):
        assert (app_id, app_shop_id, order_id) == (str(APP_ID), "alpha", str(ORDER_ID))
        self.posts += 1
        return self.on_confirm()


def test_provisioning_requires_two_complete_exact_lists(client, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.services.food99_production import AUTHORIZED, BOUND, Food99Unavailable, ProductionFood99

    http, engine = client
    sessions = sessionmaker(engine)
    provider = SimulatedProvider()
    service = ProductionFood99(sessions, provider, APP_ID, 81001)
    other = ProductionFood99(sessions, provider, APP_ID, 81002)
    assert send(http, shop="gamma").status_code == 403
    exact = {"shop_id": 103, "app_shop_id": "gamma", "bound_flag": 1}
    for invalid in ([], [{**exact, "bound_flag": True}], [{**exact, "bound_flag": 0}],
                    [{**exact, "shop_id": 104}], [exact, {**exact, "app_shop_id": "wrong"}]):
        provider.pages[BOUND] = invalid
        with pytest.raises(Food99Unavailable):
            service.verify_binding("gamma", 103)
        assert send(http, shop="gamma").status_code == 403
    provider.pages[BOUND] = [exact]
    monkeypatch.delenv("FOOD99_PRODUCTION_INGRESS_ENABLED")
    with pytest.raises(Food99Unavailable):
        service.verify_binding("gamma", 103)
    monkeypatch.setenv("FOOD99_PRODUCTION_INGRESS_ENABLED", "1")
    with pytest.raises(Food99Unavailable):
        other.verify_binding("gamma", 103)
    provider.pages[AUTHORIZED] = [
        {"shop_id": shop, "bound_flag": 0} for shop in range(201, 211)
    ] + [exact]
    service.verify_binding("gamma", 103)
    service.verify_binding("gamma", 103)
    assert send(http, shop="gamma").status_code == 200
    assert receipts(engine) == [(str(ORDER_ID), 81001)]


def test_late_verified_response_cannot_override_webhook(client):
    from threading import Event
    from sqlalchemy.orm import sessionmaker
    from app.services.food99_production import BOUND, Food99Unavailable, ProductionFood99

    http, engine = client
    provider = SimulatedProvider()
    service = ProductionFood99(sessionmaker(engine), provider, APP_ID, 81001)
    entered, finish = Event(), Event()

    def pause(path):
        if path == BOUND:
            entered.set()
            assert finish.wait(5)

    provider.on_page = pause
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(service.verify_binding, "gamma", 103)
        try:
            assert entered.wait(5)
            response = send(http, kind="shopBindStatus", data={
                "appShopIDList": ["gamma"], "bindStatus": "unbind",
            })
            assert response.status_code == 200
        finally:
            finish.set()
        with pytest.raises(Food99Unavailable):
            pending.result(timeout=5)
    assert send(http, shop="gamma").status_code == 403
    assert send(http, shop="alpha").status_code == 200


def test_acceptance_timeout_reconciles_without_second_post(client):
    from sqlalchemy.orm import sessionmaker
    from app.services.food99_production import Food99Unavailable, ProductionFood99

    http, engine = client
    provider = SimulatedProvider()
    sessions = sessionmaker(engine)
    service = ProductionFood99(sessions, provider, APP_ID, 81001)
    other = ProductionFood99(sessions, provider, APP_ID, 81002)
    order = str(ORDER_ID)
    assert send(http).status_code == 200
    with pytest.raises(Food99Unavailable):
        other.manual_accept("alpha", order)
    valid_detail = provider.details
    provider.details = lambda: {"errno": 10102}
    with pytest.raises(Food99Unavailable):
        service.manual_accept("alpha", order)
    assert provider.posts == 0
    provider.details = valid_detail
    assert service.inspect("alpha", order) == "ready"

    def timeout():
        raise TimeoutError()

    provider.on_confirm = timeout
    assert service.manual_accept("alpha", order) == "pending"
    assert provider.reads == 5
    resumed = ProductionFood99(sessions, provider, APP_ID, 81001)
    with pytest.raises(Food99Unavailable):
        resumed.manual_accept("alpha", order)

    def confirmed():
        result = valid_detail()
        result["data"]["shop_confirm_time"] = int(datetime.now(timezone.utc).timestamp())
        result["data"]["status"] = 200
        return result

    provider.details = confirmed
    assert resumed.inspect("alpha", order) == "accepted"
    assert provider.posts == 1


def test_manual_confirmation_concurrent_and_window(client):
    from datetime import timedelta
    from sqlalchemy.orm import sessionmaker
    from app.services.food99_production import Food99Unavailable, ProductionFood99

    http, engine = client
    provider = SimulatedProvider()
    sessions = sessionmaker(engine)
    assert send(http).status_code == 200
    expired = ProductionFood99(sessions, provider, APP_ID, 81001,
                               clock=lambda: datetime.now(timezone.utc) + timedelta(minutes=6))
    with pytest.raises(Food99Unavailable):
        expired.manual_accept("alpha", str(ORDER_ID))
    service = ProductionFood99(sessions, provider, APP_ID, 81001)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(service.manual_accept, "alpha", str(ORDER_ID)) for _ in range(2)]
    accepted = 0
    for attempt in attempts:
        try:
            assert attempt.result() == "accepted"
            accepted += 1
        except Food99Unavailable:
            pass
    assert (accepted, provider.posts) == (1, 1)
    assert service.inspect("alpha", str(ORDER_ID)) == "accepted"
    assert send(http, kind="shopBindStatus", data={"appShopIDList": ["alpha"], "bindStatus": "unbind"}).status_code == 200
    with pytest.raises(Food99Unavailable):
        service.inspect("alpha", str(ORDER_ID))


def test_wrong_detail_and_expired_post_token_stay_fail_closed(client):
    from sqlalchemy.orm import sessionmaker
    from app.services.food99_production import Food99Unavailable, ProductionFood99

    http, engine = client
    provider = SimulatedProvider()
    service = ProductionFood99(sessionmaker(engine), provider, APP_ID, 81001)
    assert send(http).status_code == 200
    valid_detail = provider.details

    def wrong_store():
        result = valid_detail()
        result["data"]["shop"]["app_shop_id"] = "beta"
        return result

    provider.details = wrong_store
    with pytest.raises(Food99Unavailable):
        service.manual_accept("alpha", str(ORDER_ID))
    assert provider.posts == 0
    provider.details = valid_detail
    provider.on_confirm = lambda: {"errno": 10102}
    assert service.manual_accept("alpha", str(ORDER_ID)) == "pending"
    with pytest.raises(Food99Unavailable):
        service.manual_accept("alpha", str(ORDER_ID))
    assert provider.posts == 1


@pytest.mark.parametrize("cash", [False, True])
def test_production_kds_receipt_and_manual_accept(client, monkeypatch, cash):
    from sqlalchemy.orm import sessionmaker

    from app.middleware import tenant_context
    from app.models.admin_audit_log import AdminAuditLog
    from app.models.admin_user import AdminUser
    from app.routers.food99_kds import production_sessions
    from app.services import admin_auth, food99_production_transport

    http, engine = client
    sessions = sessionmaker(engine)
    monkeypatch.setattr(tenant_context, "SessionLocal", sessions)
    monkeypatch.setitem(app.dependency_overrides, production_sessions, lambda: sessions)
    monkeypatch.setattr(admin_auth, "ADMIN_SESSION_SECRET", "synthetic-local-signing-key")
    with sessions.begin() as db:
        for user_id, tenant_id, role in [(91, 81001, "operator"), (92, 81002, "operator"), (93, 81001, "viewer")]:
            db.add(AdminUser(id=user_id, tenant_id=tenant_id, email=f"fixture-{user_id}@example.invalid",
                             name="Fixture", role=role, password_hash="not-used"))

    def operator(user_id, tenant_id):
        http.cookies.set("admin_session", admin_auth.create_admin_session({"user_id": user_id, "tenant_id": tenant_id}))
        return {"x-tenant-id": str(tenant_id)}

    root = "/api/kds/99food-production/orders"
    path = f"{root}/{ORDER_ID}"
    assert send(http).status_code == send(http).status_code == 200
    assert http.get(root, headers=operator(91, 81001)).status_code == 404
    monkeypatch.setenv("FOOD99_PRODUCTION_KDS_ENABLED", "1")
    assert http.get(root, headers=operator(93, 81001)).status_code == 403
    assert http.get(path, headers=operator(92, 81002)).status_code == 404
    assert http.get(root, headers={"x-tenant-id": "81001"}).status_code == 403
    headers = operator(91, 81001)

    attempt = 0
    refreshes = 0
    detail_calls = 0
    provider_confirmed = False
    price = {"real_pay_price": 2675, "order_price": 3000, "items_discount": 300,
             "delivery_price": 400, "delivery_discount": 125, "coupon_discount": 0,
             **({"shop_paid_money": 1400} if cash else {})}

    def exchange(method, route, params):
        nonlocal attempt, refreshes, detail_calls, provider_confirmed
        if route.startswith("/v1/auth/"):
            assert (params["app_id"], params["app_shop_id"]) == (APP_ID, "alpha")
            if route.endswith("/refresh"):
                refreshes += 1
            return {"errno": 0, "data": {"auth_token": "synthetic-token"}}
        assert params["auth_token"] == "synthetic-token"
        assert params["order_id"] == ORDER_ID
        if route.endswith("/confirm"):
            assert method == "POST"
            attempt += 1
            if cash:
                raise TimeoutError()
            provider_confirmed = True
            return {"errno": 0, "data": True}
        assert route.endswith("/detail") and method == "GET"
        detail_calls += 1
        if detail_calls == 1:
            return {"errno": 10102}
        now = int(datetime.now(timezone.utc).timestamp())
        return {"errno": 0, "data": {
            "order_id": ORDER_ID, "shop": {"shop_id": 101, "app_shop_id": "alpha"},
            "status": 200 if provider_confirmed else 100,
            "create_time": now - 10, "shop_confirm_time": now if provider_confirmed else 0,
            "order_index": 42, "delivery_type": 1 if cash else 2, "pay_method": 2 if cash else 1,
            "pay_channel": 153 if cash else 150,
            "price": price,
            "order_items": [{"name": "Fixture <item>", "amount": 1}],
        }}

    monkeypatch.setattr(food99_production_transport, "_exchange", exchange)
    assert http.get(root, headers=headers).json() == {"orders": [str(ORDER_ID)]}
    result = http.get(path, headers=headers).json()
    assert result["state"] == "ready" and result["order_id"] == str(ORDER_ID)
    assert (result["order_index"], result["amounts"]["real_pay_price"], refreshes) == (42, "2675", 1)
    assert http.get(path + "/receipt", headers=headers).status_code == 409
    assert http.post(path + "/accept", headers=headers, json={"confirm": False}).status_code == 400
    result = http.post(path + "/accept", headers=headers, json={"confirm": True})
    assert result.json() == {"state": "pending" if cash else "accepted"}
    assert http.post(path + "/accept", headers=headers, json={"confirm": True}).status_code == 409
    assert attempt == 1
    provider_confirmed = True
    html = http.get(path + "/receipt", headers=headers)
    assert html.status_code == 200
    assert all(text in html.text for text in (str(ORDER_ID), "42", "26,75", "3,00", "1,25", "&lt;item&gt;"))
    assert ("14,00" in html.text) == cash
    assert ("Entrega pela 99Food" if cash else "Entrega pela loja") in html.text
    assert http.get(path + "/receipt", headers=headers).text == html.text
    from os import environ
    from pathlib import Path
    if output := environ.get("FOMIZERO_SYNTHETIC_RECEIPT_DIR"):
        test_dir = Path(output)
        scenario = "cash" if cash else "online"
        (test_dir / f"{scenario}.json").write_text(http.get(path, headers=headers).text)
        for mm in (58, 80):
            printed = http.get(path + f"/receipt?paper_mm={mm}", headers=headers)
            assert printed.status_code == 200
            (test_dir / f"{scenario}-{mm}.html").write_text(printed.text)
    price["real_pay_price"] = 9007199254740993
    assert http.get(path, headers=headers).json()["amounts"]["real_pay_price"] == "9007199254740993"
    assert http.get(path, headers=operator(92, 81002)).status_code == 404
    headers = operator(91, 81001)
    price.clear()
    absent = http.get(path, headers=headers).json()
    assert absent["amounts"] == {}
    assert "Total do cliente não informado" in http.get(path + "/receipt", headers=headers).text
    price["real_pay_price"] = 0
    assert http.get(path, headers=headers).json()["amounts"]["real_pay_price"] == "0"
    assert attempt == 1
    with sessions() as db:
        audit = db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "food99.manual_accept_requested")).one()
        assert (audit.tenant_id, audit.user_id, json.loads(audit.meta_json)) == (81001, 91, {"order_id": str(ORDER_ID)})
    assert send(http, kind="shopBindStatus", data={"appShopIDList": ["alpha"], "bindStatus": "unbind"}).status_code == 200
    assert http.get(path + "/receipt", headers=headers).status_code == 404


def test_candidate_cli_and_disabled_callback_preserve_receipts(client, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app.services import food99_production_transport
    from app.services.food99_production import AUTHORIZED, BOUND
    from scripts.manage_food99_production_binding import main

    http, engine = client
    sessions = sessionmaker(engine)
    calls = []

    def exchange(method, path, params):
        assert method == "POST" and params["app_id"] == APP_ID and params["sign"]
        calls.append(path)
        return {"errno": 0, "data": {
            "page_no": 1, "page_size": 10, "total_page": 1, "total_cnt": 1,
            "shops": [{"app_shop_id": "candidate", "shop_id": 103, "bound_flag": 1}],
        }}

    monkeypatch.setattr(food99_production_transport, "_exchange", exchange)
    arguments = ["--tenant-id", "81001", "--app-shop-id", "candidate", "--shop-id", "103"]
    monkeypatch.delenv("FOOD99_PRODUCTION_INGRESS_ENABLED")
    assert send(http, shop="candidate").status_code == 404
    assert receipts(engine) == []
    assert main(["verify", *arguments], sessions=sessions) == 1
    assert calls == []
    monkeypatch.setenv("FOOD99_PRODUCTION_INGRESS_ENABLED", "1")
    assert send(http, shop="candidate", secret="wrong-synthetic-key").status_code == 401
    assert send(http, shop="candidate").status_code == 403
    assert main(["verify", *arguments], sessions=sessions) == 0
    assert calls == [AUTHORIZED, BOUND]
    assert send(http, shop="candidate").status_code == 200
    monkeypatch.delenv("FOOD99_PRODUCTION_INGRESS_ENABLED")
    assert send(http, shop="candidate", data={"order_id": ORDER_ID + 1}).status_code == 404
    assert main(["suspend", *arguments], sessions=sessions) == 0
    monkeypatch.setenv("FOOD99_PRODUCTION_INGRESS_ENABLED", "1")
    assert send(http, shop="candidate", data={"order_id": ORDER_ID + 1}).status_code == 403
    assert receipts(engine) == [(str(ORDER_ID), 81001)]
