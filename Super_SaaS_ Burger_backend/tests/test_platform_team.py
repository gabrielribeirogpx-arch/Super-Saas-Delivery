import re

import pytest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.admin_user import AdminUser
from app.routers import platform_support_cases as cases, platform_team as team
from app.routers.platform_operations import require_platform_operator


@pytest.mark.parametrize(("origin", "access_path"), [
    ("https://central.example.com", "/operacoes/acesso"),
    ("https://operacoes.fomizero.com.br", "/acesso"),
])
def test_platform_team_invite_scopes_support_and_revokes_sessions(tmp_path, monkeypatch, origin, access_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'team.db'}")
    for model in (team.Tenant, AdminUser, team.Member, team.PlatformTeamAudit, cases.Case, cases.Event):
        model.__table__.create(engine)
    with Session(engine) as db, db.begin():
        db.add_all([team.Tenant(id=21, slug="store"), team.Tenant(id=29, slug="other")])
        db.add_all([
            cases.Case(id=1, tenant_id=21, subject="Loja autorizada", status="open"),
            cases.Case(id=2, tenant_id=29, subject="Outra loja", status="open"),
        ])

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(team.router)
    app.include_router(cases.router)
    app.dependency_overrides[team.get_db] = session
    admin_id = 23

    def legacy_operator():
        if admin_id is None:
            raise HTTPException(401)
        return AdminUser(id=admin_id, name="Operador legado")

    app.dependency_overrides[require_platform_operator] = legacy_operator
    monkeypatch.setenv("FOMIZERO_PLATFORM_OWNER_IDS", "22")
    monkeypatch.setenv("FOMIZERO_PLATFORM_WEB_ORIGIN", origin)
    messages = []
    monkeypatch.setattr(team.mail, "send_email", lambda address, message: messages.append((address, message)) or "accepted")
    head = {"X-Platform-Support": "1"}
    payload = {"name": "Atendente", "email": "atendente@example.com", "role": "support", "stores": [21]}
    root = "/api/platform/team"
    owner = TestClient(app, base_url="https://central.example.com")
    operator = TestClient(app, base_url="https://central.example.com")

    assert owner.post(root + "/members", headers=head, json=payload).status_code == 403
    admin_id = 22
    assert owner.post(root + "/members", headers=head, json={**payload, "stores": [999]}).status_code == 422
    invite = owner.post(root + "/members", headers=head, json={key: value for key, value in payload.items() if key != "stores"})
    assert invite.status_code == 201, invite.text
    member = invite.json()
    assert member["stores"] == []
    token = re.search(rf"{re.escape(access_path)}#([\w-]+)", messages[0][1].text)[1]
    invitation = messages[0][1]
    assert "Aceitar convite" in invitation.html and "Atendimento" in invitation.text
    assert "3 dias" in invitation.html and "SUA LOJA" not in invitation.html
    assert f"{origin}{access_path}#{token}" in invitation.html
    assert token not in invite.text
    with Session(engine) as db:
        assert db.get(team.Member, member["id"]).token_digest == team.digest(token)

    password = "senha-inicial-2026"
    assert operator.post(root + "/session/exchange", headers=head, json={"token": token, "password": "curta"}).status_code == 422
    exchange = operator.post(root + "/session/exchange", headers=head, json={"token": token, "password": password})
    assert exchange.status_code == 200, exchange.text
    assert "HttpOnly" in exchange.headers["set-cookie"]
    assert "Secure" in exchange.headers["set-cookie"]
    assert operator.post(root + "/session/exchange", headers=head, json={"token": token, "password": password}).status_code == 401
    with Session(engine) as db:
        stored = db.get(team.Member, member["id"]).password_hash
        assert stored != password and team.verify_password(password, stored)
    assert operator.post(root + "/session/logout", headers=head).status_code == 204
    credentials = {"email": payload["email"], "password": password}
    assert operator.post(root + "/session/login", headers=head, json={**credentials, "password": "senha-incorreta"}).status_code == 401
    assert operator.post(root + "/session/login", headers=head, json=credentials).status_code == 200
    assert len(messages) == 1
    previous_session = TestClient(app, base_url="https://central.example.com", cookies=operator.cookies)
    assert operator.post(root + "/session/link", headers=head, json={"email": payload["email"]}).status_code == 204
    assert len(messages) == 1
    with Session(engine) as db, db.begin():
        db.get(team.Member, member["id"]).sent_at = team.current_time() - team.timedelta(minutes=3)
    assert operator.post(root + "/session/link", headers=head, json={"email": payload["email"]}).status_code == 204
    next_token = re.search(rf"{re.escape(access_path)}#([\w-]+)", messages[-1][1].text)[1]
    assert next_token != token
    assert "Definir senha" in messages[-1][1].html and "15 minutos" in messages[-1][1].text
    assert operator.post(root + "/session/exchange", headers=head, json={"token": next_token, "password": "nova-senha-2026"}).status_code == 200
    assert previous_session.get(root + "/session").status_code == 401
    assert operator.post(root + "/session/login", headers=head, json=credentials).status_code == 401
    assert operator.post(root + "/session/login", headers=head, json={**credentials, "password": "nova-senha-2026"}).status_code == 200
    assert len(messages) == 2
    assert operator.get(root + "/session").json()["has_stores"] is False
    assert operator.get(root + "/support-cases").json()["cases"] == []
    assert operator.get(root + "/support-cases?store_id=21").json()["cases"] == []
    assert operator.get(root + "/support-cases/1").status_code == 404
    assert operator.post(root + "/support-cases/1/claim", headers=head).status_code == 404
    assert owner.put(f"{root}/members/{member['id']}", headers=head, json={"role": "support", "stores": [21]}).status_code == 200
    assert operator.get(root + "/session").json()["has_stores"] is True
    assert [item["id"] for item in operator.get(root + "/support-cases").json()["cases"]] == [1]
    assert operator.get(root + "/support-cases?store_id=29").json()["cases"] == []
    assert operator.get(root + "/support-cases/2").status_code == 404
    assert operator.post(root + "/support-cases/2/claim", headers=head).status_code == 404
    assert operator.post(root + "/support-cases/1/claim").status_code == 422
    assert operator.post(root + "/support-cases/1/claim", headers=head).status_code == 200
    assert operator.get(root + "/support-cases").json()["cases"][0]["assignee_name"] == "Atendente"
    detail = operator.get(root + "/support-cases/1").json()
    assert detail["assignee_id"] == -member["id"]
    update = {"status": "in_progress", "assignee_id": detail["assignee_id"], "version": detail["version"], "note": "Em análise."}
    assert operator.patch(root + "/support-cases/1", headers=head, json=update).status_code == 200

    assert owner.put(f"{root}/members/{member['id']}", headers=head, json={"role": "viewer", "stores": [29]}).status_code == 200
    assert operator.get(root + "/support-cases/1").status_code == 404
    assert owner.get("/api/platform/operations/support-cases/1").json()["assignee_id"] is None
    assert operator.get(root + "/support-cases/2").json()["can_write"] is False
    assert operator.post(root + "/support-cases/2/claim", headers=head).status_code == 403
    assert owner.post(f"{root}/members/{member['id']}/revoke", headers=head).status_code == 204
    assert operator.get(root + "/session").status_code == 401
    assert operator.get(root + "/support-cases").status_code == 401
    assert {event["action"] for event in owner.get(root + "/audit").json()["events"]} == {
        "invited", "signed_in", "access_changed", "revoked",
    }
    admin_id = None
    assert operator.get("/api/platform/operations/support-cases").status_code == 401
