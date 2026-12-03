import hashlib
import json

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from webauthn.helpers import bytes_to_base64url

from app.routers import platform_team as team

ORIGIN = "https://central.example.test"
RP_ID = "central.example.test"
HEADERS = {"Origin": ORIGIN, "X-Platform-Support": "1"}
PATH = "/api/platform/team/session"


class FixtureAuthenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = bytes(range(32))
        self.sign_count = 0

    def respond(self, challenge):
        register = challenge["ceremony"] == "register"
        client_data = json.dumps({
            "type": "webauthn.create" if register else "webauthn.get",
            "origin": ORIGIN,
            "challenge": challenge["options"]["challenge"],
        }).encode()
        response = {"clientDataJSON": bytes_to_base64url(client_data)}
        self.sign_count += 1
        auth_data = (
            hashlib.sha256(RP_ID.encode()).digest()
            + bytes([0x45 if register else 0x05])
            + self.sign_count.to_bytes(4, "big")
        )
        if register:
            public = self.key.public_key().public_numbers()
            cose_key = cbor2.dumps({
                1: 2, 3: -7, -1: 1,
                -2: public.x.to_bytes(32, "big"), -3: public.y.to_bytes(32, "big"),
            })
            auth_data += bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cose_key
            response["attestationObject"] = bytes_to_base64url(cbor2.dumps({
                "fmt": "none", "attStmt": {}, "authData": auth_data,
            }))
        else:
            response["authenticatorData"] = bytes_to_base64url(auth_data)
            signed = auth_data + hashlib.sha256(client_data).digest()
            response["signature"] = bytes_to_base64url(self.key.sign(signed, ec.ECDSA(hashes.SHA256())))
        encoded_id = bytes_to_base64url(self.id)
        return {
            "attempt": challenge["attempt"],
            "credential": {"id": encoded_id, "rawId": encoded_id, "type": "public-key", "response": response},
        }


def test_invited_operator_enrolls_and_must_verify_after_password_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("FOMIZERO_PLATFORM_PASSKEY_ORIGIN", ORIGIN)
    monkeypatch.setattr(team, "limit_attempt", lambda _: None)
    engine = create_engine(f"sqlite:///{tmp_path / 'operator.sqlite'}")
    for model in (team.Member, team.PlatformTeamAudit):
        model.__table__.create(engine)

    def session():
        with Session(engine) as db:
            yield db

    member_email = "operator@example.com"
    with Session(engine) as db, db.begin():
        member = team.Member(name="Operador", email=member_email, role="support", stores=[], state="invited")
        invite = team.issue_link(member, invite=True)
        db.add(member)
    app = FastAPI()
    app.include_router(team.router)
    app.dependency_overrides[team.get_db] = session
    client = TestClient(app, base_url=ORIGIN)
    authenticator = FixtureAuthenticator()

    def exchange(link, password):
        return client.post(PATH + "/exchange", headers=HEADERS, json={"token": link, "password": password})

    def complete(body, headers=HEADERS):
        return client.post(PATH + "/passkey", headers=headers, json=body)

    password = "fixture-password"
    registration = exchange(invite, password)
    assert registration.status_code == 200, registration.text
    assert "set-cookie" not in registration.headers
    assert client.get(PATH).status_code == 401
    assert registration.json()["ceremony"] == "register"
    response_body = authenticator.respond(registration.json())
    assert complete(response_body, {**HEADERS, "Origin": "https://another.example.test"}).status_code == 403
    accepted = complete(response_body)
    assert accepted.status_code == 200, accepted.text
    assert "HttpOnly" in accepted.headers["set-cookie"]
    assert complete(response_body).status_code == 401
    assert client.get(PATH).status_code == 200
    assert client.post(PATH + "/logout", headers=HEADERS).status_code == 204

    login = client.post(PATH + "/login", headers=HEADERS, json={"email": member_email, "password": password})
    assert login.json()["ceremony"] == "authenticate"
    assert "set-cookie" not in login.headers
    confirmed = complete(authenticator.respond(login.json()))
    assert confirmed.status_code == 200, confirmed.text

    with Session(engine) as db, db.begin():
        member = db.query(team.Member).filter_by(email=member_email).one()
        recovery = team.issue_link(member, invite=False)
        assert member.passkey_public_key
        assert member.passkey_required

    reset = exchange(recovery, "another-fixture-password")
    assert reset.status_code == 200, reset.text
    assert "set-cookie" not in reset.headers
    assert client.get(PATH).status_code == 401
    assert reset.json()["ceremony"] == "authenticate"
    assert complete(authenticator.respond(reset.json())).status_code == 200

    assert client.post(PATH + "/logout", headers=HEADERS).status_code == 204
    monkeypatch.delenv("FOMIZERO_PLATFORM_PASSKEY_ORIGIN")
    disabled = client.post(PATH + "/login", headers=HEADERS, json={
        "email": member_email, "password": "another-fixture-password",
    })
    assert disabled.status_code == 403
    assert "set-cookie" not in disabled.headers


def test_enabling_passkeys_rejects_existing_password_only_session(tmp_path, monkeypatch):
    monkeypatch.delenv("FOMIZERO_PLATFORM_PASSKEY_ORIGIN", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.sqlite'}")
    team.Member.__table__.create(engine)
    token = "a" * 43
    with Session(engine) as db, db.begin():
        db.add(team.Member(
            name="Operador", email="legacy@example.com", role="support", stores=[], state="active",
            session_digest=team.digest(token), session_expires_at=team.current_time() + team.timedelta(hours=1),
        ))

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(team.router)
    app.dependency_overrides[team.get_db] = session
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set(team.COOKIE, token)
    assert client.get(PATH).status_code == 200

    monkeypatch.setenv("FOMIZERO_PLATFORM_PASSKEY_ORIGIN", ORIGIN)
    assert client.get(PATH).status_code == 401
    denied = client.post("/api/platform/team/support-cases/1/claim", headers=HEADERS)
    assert denied.status_code == 401
