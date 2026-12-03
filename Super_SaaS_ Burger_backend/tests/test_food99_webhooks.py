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
    remote_status = 200

    def fetch_order(client, app_id, secret, app_shop_id, shop_id, external_id):
        fetched.append((app_shop_id, shop_id, external_id))
        return {
            "order_index": 1,
            "delivery_type": 1,
            "status": remote_status,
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

        for event_timestamp, remote_status, expected_status in ((4, 400, 400), (5, 500, 500), (6, 400, 500)):
            send(client, "deliveryStatus", event_timestamp, "tempero-teste")
            with Session(engine) as db:
                card = db.get(Food99TestOrder, (17, str(order_id))).card
                assert card["status"] == "out_for_delivery"
                assert card["platform_delivery_status"] == expected_status

        send(client, "orderFinish", 7, "tempero-teste")
        send(client, "deliveryStatus", 8, "tempero-teste")
        with Session(engine) as db:
            assert db.get(Food99TestOrder, (17, str(order_id))).card["status"] == "delivered"

        send(client, "orderCancel", 9, "tempero-teste")
        send(client, "orderNew", 10, "tempero-teste")
        with Session(engine) as db:
            assert db.get(Food99TestOrder, (17, str(order_id))).card is None

    assert fetched == [("tempero-teste", "5764619794814339755", str(order_id))] * 4


def test_kds_accepts_food99_only_after_provider_confirmation(monkeypatch):
    from fastapi import HTTPException, Request
    import pytest

    from app.models.admin_user import AdminUser
    from app.models.food99_driver_delivery import Food99DriverDelivery
    from app.services.food99_driver_delivery import DRIVER_ID_OFFSET, driver_food99_state
    from app.routers import driver_api
    from app.models.food99_test_order import Food99TestOrder
    from app.models.tenant import Tenant
    from app.routers import kds
    from app.services.food99_orders import Food99Error

    engine = create_engine("sqlite://")
    Tenant.__table__.create(engine)
    Food99TestOrder.__table__.create(engine)
    AdminUser.__table__.create(engine)
    Food99DriverDelivery.__table__.create(engine)
    order_id = "5764704118019001066"
    for key, value in {
        "TENANT_SLUG": "tempero",
        "APP_SHOP_ID": "tempero-teste",
        "SHOP_ID": "5764619794814339755",
        "APP_ID": "5764607671653632106",
        "APP_SECRET": "test-only",
    }.items():
        monkeypatch.setenv(f"FOOD99_TEST_{key}", value)

    monkeypatch.setattr(kds, "require_admin_tenant_access", lambda **kwargs: None)
    monkeypatch.setattr(kds, "fetch_order", lambda *args: {})
    attempts = []

    def confirm(_client, _app_id, _secret, _app_shop_id, received_order_id):
        attempts.append(received_order_id)
        if len(attempts) == 1:
            raise Food99Error("errno 12007")

    monkeypatch.setattr(kds, "confirm_order", confirm)
    ready_attempts = []

    def ready(_client, _app_id, _secret, _app_shop_id, received_order_id):
        ready_attempts.append(received_order_id)
        if len(ready_attempts) == 1:
            raise Food99Error("Falha ao marcar como pronto")

    monkeypatch.setattr(kds, "ready_order", ready)
    request = Request({"type": "http", "method": "POST", "path": "/"})
    with Session(engine) as db:
        db.add_all([
            Tenant(id=17, slug="tempero"),
            Tenant(id=18, slug="outra-loja"),
            Food99TestOrder(tenant_id=17, order_id=order_id, card={"status": "pending"}),
        ])
        db.commit()
        with pytest.raises(HTTPException) as wrong_tenant:
            kds.accept_food99_kds_order(request, order_id, 18, db, None)
        assert wrong_tenant.value.status_code == 404

        with pytest.raises(HTTPException) as not_accepted:
            kds.ready_food99_kds_order(request, order_id, 17, db, None)
        assert not_accepted.value.status_code == 409

        with pytest.raises(HTTPException) as rejected:
            kds.accept_food99_kds_order(request, order_id, 17, db, None)
        assert rejected.value.status_code == 502
        db.rollback()
        assert db.get(Food99TestOrder, (17, order_id)).card["status"] == "pending"

        for _ in range(2):
            assert kds.accept_food99_kds_order(request, order_id, 17, db, None) == {"status": "preparing"}
        assert db.get(Food99TestOrder, (17, order_id)).card["status"] == "preparing"
        with pytest.raises(HTTPException) as rejected_ready:
            kds.ready_food99_kds_order(request, order_id, 17, db, None)
        assert rejected_ready.value.status_code == 502
        db.rollback()
        assert db.get(Food99TestOrder, (17, order_id)).card["status"] == "preparing"

        for _ in range(2):
            assert kds.ready_food99_kds_order(request, order_id, 17, db, None) == {"status": "ready"}
        assert kds.accept_food99_kds_order(request, order_id, 17, db, None) == {"status": "ready"}
        assert db.get(Food99TestOrder, (17, order_id)).card["status"] == "ready"
        delivered = []
        monkeypatch.setattr(kds, "deliver_order", lambda *args: delivered.append(args[-1]))
        monkeypatch.setattr(kds, "fetch_order", lambda *args: {"delivery_type": 1})
        assert kds.update_food99_delivery_order(request, order_id, "check", 17, db, None) == {"status": "ready"}
        assert kds.list_food99_delivery_orders(request, 17, db, None)[0]["delivery_type"] == 1
        with pytest.raises(HTTPException) as wrong_mode:
            kds.update_food99_delivery_order(request, order_id, "dispatch", 17, db, None)
        assert wrong_mode.value.status_code == 409

        monkeypatch.setattr(kds, "fetch_order", lambda *args: {
            "delivery_type": 2,
            "receive_address": {"poi_address": "Rua de teste", "house_number": "10"},
        })
        # Reconcile the order's modality before assigning a driver.
        kds.update_food99_delivery_order(request, order_id, "check", 17, db, None)
        driver = AdminUser(id=70, tenant_id=17, role="DELIVERY", name="Entregador", email="driver@example.test", password_hash="")
        other = AdminUser(id=71, tenant_id=17, role="DELIVERY", name="Outro", email="other@example.test", password_hash="")
        db.add_all([driver, other])
        db.commit()
        available, assigned, completed = driver_food99_state(db, driver)
        assert completed == 0 and assigned == [] and available[0]["status"] == "READY_FOR_DELIVERY"
        driver_order_id = available[0]["id"]
        assert driver_order_id < -DRIVER_ID_OFFSET
        assert driver_api.accept_order(driver_order_id, db, driver)["status"] == "DRIVER_ASSIGNED"
        assert driver_food99_state(db, driver)[1][0]["status"] == "DRIVER_ASSIGNED"
        assert driver_food99_state(db, other) == ([], [], 0)
        with pytest.raises(HTTPException) as wrong_driver:
            driver_api.accept_order(driver_order_id, db, other)
        assert wrong_driver.value.status_code == 404
        from app.services.food99_driver_delivery import act_on_food99_delivery
        assert act_on_food99_delivery(
            db, driver, driver_order_id, "out_for_delivery", transition=kds.transition_food99_order,
        )["status"] == "OUT_FOR_DELIVERY"
        assert kds.list_food99_delivery_orders(request, 17, db, None)[0]["delivery_address"] == "Rua de teste, 10"
        assert driver_api.complete_order(driver_order_id, db, driver)["status"] == "DELIVERED"
        assert driver_food99_state(db, driver) == ([], [], 1)
        assert delivered == [order_id]
        history = kds.list_food99_delivery_orders(request, 17, db, None)
        assert len(history) == 1
        assert history[0]["status"] == "delivered"
        assert history[0]["delivery_address"] is None

        cancellations = []

        def cancel(*args):
            cancellations.append(args[-2:])
            if len(cancellations) == 1:
                raise Food99Error("Cancelamento recusado")

        monkeypatch.setattr(kds, "cancel_order", cancel)
        pending_id = "5764704118019001067"
        db.add(Food99TestOrder(tenant_id=17, order_id=pending_id, card={"status": "pending"}))
        db.commit()
        reason = kds.Food99Cancellation(reason_id=1010)
        with pytest.raises(HTTPException) as rejected_cancel:
            kds.cancel_food99_kds_order(request, pending_id, reason, 17, db, None)
        assert rejected_cancel.value.status_code == 502
        db.rollback()
        assert db.get(Food99TestOrder, (17, pending_id)).card["status"] == "pending"
        for _ in range(2):
            assert kds.cancel_food99_kds_order(request, pending_id, reason, 17, db, None) == {"status": "cancelled"}
        assert cancellations == [(pending_id, 1010), (pending_id, 1010)]

    assert attempts == [order_id, order_id]
    assert ready_attempts == [order_id, order_id]


def test_processing_failure_is_deduplicated_without_acknowledging_callback(monkeypatch):
    from app.models.food99_callback_failure import Food99CallbackFailure
    from app.models.food99_test_order import Food99TestOrder
    from app.models.tenant import Tenant
    from app.models.admin_user import AdminUser
    from app.models.platform_support_note import PlatformSupportNote
    from app.routers import food99_webhooks, platform_operations

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for model in (Tenant, Food99Callback, Food99TestOrder, Food99CallbackFailure, PlatformSupportNote):
        model.__table__.create(engine)
    with Session(engine) as db, db.begin():
        db.add(Tenant(id=17, slug="tempero"))

    def database():
        with Session(engine) as db:
            yield db

    for key, value in {
        "APP_ID": "123",
        "APP_SECRET": "test",
        "APP_SHOP_ID": "tempero-teste",
        "SHOP_ID": "456",
        "TENANT_SLUG": "tempero",
    }.items():
        monkeypatch.setenv(f"FOOD99_TEST_{key}", value)

    def unavailable(*args):
        raise food99_webhooks.Food99Error("synthetic provider error")

    monkeypatch.setattr(food99_webhooks, "fetch_order", unavailable)
    app = FastAPI()
    app.include_router(router)
    app.include_router(platform_operations.router)
    app.dependency_overrides[platform_operations.authenticate_platform_operator] = lambda: AdminUser(id=22, name="Suporte")
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
    monkeypatch.delenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", raising=False)
    app.dependency_overrides[get_db] = database
    body = json.dumps({
        "app_id": 123, "app_shop_id": "tempero-teste", "type": "orderNew",
        "timestamp": 1700000000, "data": {"order_id": "5764704118019001066", "extra": "private"},
    }).encode()
    path = "/api/webhooks/99food/test"
    headers = {"didi-header-sign": hashlib.md5(body + b"test").hexdigest()}
    with TestClient(app) as client:
        assert client.post(path, content=body).status_code == 401
        for _ in range(2):
            assert client.post(path, content=body, headers=headers).status_code == 503
        with Session(engine) as db:
            assert db.query(Food99Callback).count() == 0
            failure = db.query(Food99CallbackFailure).one()
            assert (failure.tenant_id, failure.order_id, failure.reason) == (
                17, "5764704118019001066", "order_lookup_failed",
            )

        digest = hashlib.sha256(body).hexdigest()
        retry_path = f"/api/platform/operations/stores/17/food99-failures/{digest}/retry"
        support_headers = {"X-Platform-Support": "1"}
        assert client.post(retry_path, headers=support_headers).status_code == 403
        monkeypatch.setenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", "22")
        assert client.post(retry_path).status_code == 422
        assert client.post(retry_path.replace("/17/", "/18/"), headers=support_headers).status_code == 404
        assert client.post(retry_path, headers=support_headers).json() == {"outcome": "failed"}
        with Session(engine) as db:
            assert db.query(Food99Callback).count() == 0

        monkeypatch.setattr(food99_webhooks, "fetch_order", lambda *args: {})
        monkeypatch.setattr(food99_webhooks, "kitchen_card", lambda *args: {"status": "pending"})
        assert client.post(retry_path, headers=support_headers).json() == {"outcome": "recovered"}
        assert client.post(retry_path, headers=support_headers).json() == {"outcome": "already_processed"}
        assert client.post(path, content=body, headers=headers).status_code == 200
        with Session(engine) as db:
            assert db.query(Food99Callback).count() == 1
            assert db.query(Food99TestOrder).count() == 1
            assert db.query(Food99CallbackFailure).count() == 1
            notes = db.query(PlatformSupportNote).order_by(PlatformSupportNote.id).all()
            assert len(notes) == 3
            assert all(note.operator_id == 22 and note.tenant_id == 17 for note in notes)
            assert "pedido recuperado" in notes[1].note


def test_pending_queue_filters_and_pages_unprocessed_failures(monkeypatch):
    from datetime import datetime, timezone

    from app.models.admin_user import AdminUser
    from app.routers import platform_operations as operations, platform_support_cases as cases

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for model in (operations.Tenant, operations.Food99Callback, operations.Food99TestOrder, operations.Food99CallbackFailure, operations.PlatformSupportCase, cases.Event, cases.PlatformTeamMember, AdminUser):
        model.__table__.create(engine)

    now = datetime.now(timezone.utc)
    with Session(engine) as db, db.begin():
        db.add_all([operations.Tenant(id=17, slug="tempero"), operations.Tenant(id=18, slug="other")])
        for index in range(29):
            db.add(operations.Food99CallbackFailure(
                body_digest=f"{index:064x}", tenant_id=18 if index == 28 else 17,
                app_id="123", app_shop_id="shop", event_type="orderNew",
                event_timestamp=1, order_id=str(index + 1), reason="order_lookup_failed", failed_at=now,
            ))
        db.add(operations.Food99Callback(
            body_digest=f"{0:064x}", app_id="123", app_shop_id="shop", event_type="orderNew", event_timestamp=1,
        ))
        # A terminal marker also prevents re-importing a cancelled order.
        db.add(operations.Food99TestOrder(tenant_id=17, order_id="2", card=None))

    def database():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(operations.router)
    app.include_router(cases.router)
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[operations.authenticate_platform_operator] = lambda: AdminUser(id=22, name="Suporte")
    monkeypatch.setenv("FOOD99_TEST_TENANT_SLUG", "tempero")
    monkeypatch.setenv("FOOD99_TEST_APP_ID", "123")
    monkeypatch.setenv("FOOD99_TEST_APP_SHOP_ID", "shop")
    monkeypatch.setenv("FOOD99_TEST_APP_SECRET", "test")
    monkeypatch.setenv("FOOD99_TEST_SHOP_ID", "456")
    monkeypatch.delenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", raising=False)
    path = "/api/platform/operations/food99-pending"
    with TestClient(app) as client:
        monkeypatch.delenv("FOMIZERO_PLATFORM_OPERATOR_IDS", raising=False)
        assert client.get(path).status_code == 403
        monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
        assert client.get(path, params={"store_id": 18}).json()["failures"] == []
        first = client.get(path, params={"store_id": 17}).json()
        assert len(first["failures"]) == 25
        assert all("retry_id" not in row for row in first["failures"])
        monkeypatch.setenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", "22")
        first = client.get(path, params={"store_id": 17}).json()
        assert first["failures"][0]["retry_id"] == f"{27:064x}"
        assert [row["order_id"] for row in first["failures"]] == [str(i) for i in range(28, 3, -1)]
        cursor = first["next_cursor"]
        second = client.get(path, params={"before_at": cursor["at"], "before_id": cursor["id"]}).json()
        assert [row["order_id"] for row in second["failures"]] == ["3"]
        assert second["next_cursor"] is None
        diagnostic = client.get("/api/platform/operations/stores/17/order-diagnostic", params={
            "source": "99food", "reference": "3",
        }).json()
        assert diagnostic["food99_failure_reason"] == "order_lookup_failed"
        endpoint = f"/api/platform/operations/stores/17/food99-failures/{2:064x}/support-case"
        headers = {"X-Platform-Support": "1"}
        monkeypatch.delenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", raising=False)
        assert client.post(endpoint, headers=headers).status_code == 403
        monkeypatch.setenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "22")
        assert client.post(endpoint.replace("/17/", "/18/"), headers=headers).status_code == 404
        assert client.post(endpoint.replace(f"{2:064x}", f"{1:064x}"), headers=headers).status_code == 409
        created = client.post(endpoint, headers=headers)
        assert created.status_code == 200
        case_id = created.json()["id"]
        case_url = f"/api/platform/operations/support-cases/{case_id}"
        assert client.get(case_url).json()["food99"]["state"] == "pending"
        assert client.post(endpoint, headers=headers).json() == {"id": case_id}
        row = client.get(path, params={"before_at": cursor["at"], "before_id": cursor["id"]}).json()["failures"][0]
        assert row["case_id"] == case_id and "escalation_id" not in row
        with Session(engine) as db, db.begin():
            db.add(operations.Food99TestOrder(tenant_id=17, order_id="3", card={"status": "pending"}))
        assert client.get(path, params={"before_at": cursor["at"], "before_id": cursor["id"]}).json()["failures"] == []
        detail = client.get(f"/api/platform/operations/support-cases/{case_id}").json()
        assert detail["order_reference"] == "3"
        assert detail["food99"]["state"] == "order_recorded"
        assert detail["status"] == "open"
        with Session(engine) as db, db.begin():
            db.add(operations.Food99Callback(
                body_digest=f"{2:064x}", app_id="123", app_shop_id="shop",
                event_type="orderNew", event_timestamp=1,
            ))
        processed = client.get(case_url).json()
        assert processed["food99"]["state"] == "processed"
        assert processed["food99"]["processed_at"]
        assert processed["status"] == "open"
        assert len(detail["events"]) == 1
        assert "Falha ao consultar ou importar o pedido" in detail["events"][0]["note"]
