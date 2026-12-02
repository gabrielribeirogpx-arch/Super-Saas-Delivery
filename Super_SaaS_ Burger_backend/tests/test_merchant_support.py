from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.routers import merchant_support as merchant
from app.routers import platform_operations as platform
from app.routers import platform_support_cases as cases


def test_merchant_support_only_exposes_store_conversation(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'merchant-support.db'}")
    for model in (cases.Tenant, cases.AdminUser, cases.Case, cases.Event, merchant.MerchantSupportRead):
        model.__table__.create(engine)
    with Session(engine) as db, db.begin():
        db.add_all([cases.Tenant(id=21, slug="tempero"), cases.Tenant(id=29, slug="other")])

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(merchant.router)
    app.include_router(cases.router)
    app.dependency_overrides[cases.get_db] = session
    app.dependency_overrides[platform.require_admin_user] = lambda: cases.AdminUser(id=22, name="Atendente")
    store = 21
    merchant_id = 31
    app.dependency_overrides[merchant.store_user] = lambda: cases.AdminUser(id=merchant_id, tenant_id=store, name="Lojista")
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
    monkeypatch.setenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "22")
    client = TestClient(app)
    headers = {"X-Platform-Support": "1"}
    public = "/api/admin/support/cases"
    internal = "/api/platform/operations"
    body = {"subject": "Pedido ausente", "note": "Relato do restaurante"}
    assert client.post(public, json=body).status_code == 422
    opened = client.post(public, json=body, headers=headers)
    assert opened.status_code == 201
    case_id = opened.json()["id"]
    public_detail = f"{public}/{case_id}"
    internal_detail = f"{internal}/support-cases/{case_id}"
    private_case = client.post(f"{internal}/stores/21/support-cases", json=body, headers=headers).json()["id"]
    assert client.get(f"{public}/{private_case}").status_code == 404
    assert client.post(f"{internal}/support-cases/{private_case}/public-replies", json={"note": "Privado"}, headers=headers).status_code == 404
    detail = client.get(internal_detail).json()
    assert detail["merchant_visible"] is True
    update = {"status": "waiting_customer", "assignee_id": None, "version": detail["version"], "note": "Dado interno"}
    assert client.patch(internal_detail, json=update, headers=headers).status_code == 200
    assert client.get(public_detail).json()["first_response_at"] is None
    assert client.get(internal_detail).json()["first_response_at"] is None
    assert client.post(f"{internal_detail}/public-replies", json={"note": "Qual o ID do pedido?"}, headers=headers).status_code == 201

    store = 29
    assert client.get(public).json()["cases"] == []
    assert client.get(public_detail).status_code == 404
    assert client.post(f"{public_detail}/replies", json={"note": "Outro restaurante"}, headers=headers).status_code == 404
    store = 21
    assert [item["id"] for item in client.get(public).json()["cases"]] == [case_id]
    response = client.get(public_detail)
    assert response.headers["Cache-Control"] == "private, no-store"
    assert [message["note"] for message in response.json()["messages"]] == ["Qual o ID do pedido?", body["note"]]
    assert "Dado interno" not in response.text
    assert "Atendente" not in response.text
    assert client.post(f"{public_detail}/replies", json={"note": "Pedido 123"}, headers=headers).status_code == 201
    assert client.get(public_detail).json()["status"] == "in_progress"

    notification_path = "/api/admin/support/notifications"
    reply_event = next(message for message in response.json()["messages"] if message["visibility"] == "support")
    assert response.json()["first_response_at"] == reply_event["created_at"]
    assert client.get(public).json()["cases"][0]["first_response_at"] == reply_event["created_at"]
    assert client.get(internal_detail).json()["first_response_at"] == reply_event["created_at"]
    assert client.get(f"{public_detail}?before={reply_event['id']}").json()["first_response_at"] == reply_event["created_at"]
    assert response.json()["created_at"]
    read_path = f"{public_detail}/read/{reply_event['id']}"
    assert [item["case_id"] for item in client.get(notification_path).json()["notifications"]] == [case_id]
    store = 29
    assert client.get(notification_path).json()["notifications"] == []
    assert client.post(read_path, headers=headers).status_code == 404
    store = 21
    assert client.post(read_path).status_code == 422
    assert client.post(read_path, headers=headers).status_code == 204
    assert client.get(notification_path).json()["notifications"] == []
    merchant_id = 32
    assert len(client.get(notification_path).json()["notifications"]) == 1
    merchant_id = 31
    assert client.post(f"{internal_detail}/public-replies", json={"note": "Nova resposta"}, headers=headers).status_code == 201
    assert len(client.get(notification_path).json()["notifications"]) == 1
    assert client.post(read_path, headers=headers).status_code == 204
    assert len(client.get(notification_path).json()["notifications"]) == 1
