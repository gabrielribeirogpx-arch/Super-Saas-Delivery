from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.routers import platform_operations as operations
from app.routers import platform_support_cases as cases


def test_open_assign_and_resolve_a_support_case(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'cases.db'}")
    for model in (cases.PlatformTeamMember, cases.Tenant, cases.AdminUser, cases.Case, cases.Event):
        model.__table__.create(engine)
    with Session(engine) as db, db.begin():
        db.add(cases.Tenant(id=21, slug="tempero"))
        db.add_all([
            cases.AdminUser(id=22, tenant_id=21, name="Suporte", email="a@example.com", password_hash="unused"),
            cases.AdminUser(id=23, tenant_id=21, name="Equipe", email="b@example.com", password_hash="unused"),
        ])

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(cases.router)
    app.dependency_overrides[cases.get_db] = session
    app.dependency_overrides[operations.authenticate_platform_operator] = lambda: cases.AdminUser(id=22, name="Suporte")
    client = TestClient(app)
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22,23")
    monkeypatch.setenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "23")
    headers = {"X-Platform-Support": "1"}
    queue = "/api/platform/operations/support-cases"
    create = "/api/platform/operations/stores/21/support-cases"
    body = {"subject": "Pedido ausente", "note": "Verificar pedido", "order_reference": "123"}

    assert client.post(create, json=body, headers=headers).status_code == 403
    monkeypatch.setenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "22,23")
    assert client.post(create, json=body).status_code == 422
    response = client.post(create, json=body, headers=headers)
    assert response.status_code == 201
    case = f"{queue}/{response.json()['id']}"
    assert client.get(f"{queue}?store_id=29").json()["cases"] == []
    assert client.get(f"{queue}?status=open").json()["cases"][0]["order_reference"] == "123"
    detail = client.get(case).json()
    assert detail["assignee_id"] == 22
    update = {"status": "resolved", "assignee_id": 99, "note": "Pedido localizado", "version": detail["version"]}
    assert client.patch(case, json=update, headers=headers).status_code == 422
    update["assignee_id"] = 23
    assert client.patch(case, json=update, headers=headers).status_code == 200
    assert client.patch(case, json=update, headers=headers).status_code == 409
    assert client.get(f"{queue}?status=resolved").json()["cases"][0]["assignee_name"] == "Equipe"
    detail = client.get(case).json()
    assert [event["note"] for event in detail["events"]] == ["Pedido localizado", "Verificar pedido"]
    assert client.get(f"{case}?before={detail['events'][0]['id']}").json()["events"][0]["note"] == "Verificar pedido"
