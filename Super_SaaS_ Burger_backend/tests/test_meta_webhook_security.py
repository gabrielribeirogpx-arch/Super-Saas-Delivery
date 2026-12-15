import asyncio
import hashlib
import hmac
import json

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.whatsapp_config import WhatsAppConfig
from app.routers import webhook


def test_meta_signature_accepts_official_digest_of_original_bytes(monkeypatch):
    secret = "fixture-secret"
    monkeypatch.setenv("META_WA_APP_SECRET", secret)
    payload = {"object": "whatsapp_business_account", "entry": []}
    body = json.dumps(payload, indent=2).encode()
    signature = b"sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest().encode()

    async def receive():
        return {"type": "http.request", "body": body}

    request = Request({"type": "http", "headers": [(b"x-hub-signature-256", signature)]}, receive)
    assert asyncio.run(webhook._verified_meta_payload(request)) == payload


def test_meta_delivery_resolves_each_fictitious_store_by_its_account():
    engine = create_engine("sqlite://")
    WhatsAppConfig.__table__.create(engine)
    with Session(engine) as db:
        db.add_all([
            WhatsAppConfig(tenant_id=21, phone_number_id="a", waba_id="one", provider="cloud", is_enabled=True),
            WhatsAppConfig(tenant_id=29, phone_number_id="b", waba_id="two", provider="cloud", is_enabled=True),
        ])
        db.commit()
        first = {"phone_number_id": "a", "waba_id": "one"}
        second = {"phone_number_id": "b", "waba_id": "two"}
        assert webhook._resolve_message_tenant(db, first, None) == 21
        assert webhook._resolve_message_tenant(db, second, 29) == 29
        assert webhook._resolve_message_tenant(db, first, 29) is None
        assert webhook._resolve_message_tenant(db, {"phone_number_id": "b", "waba_id": "unassigned"}, None) is None


def test_recorded_provider_delivery_is_not_processed_twice(monkeypatch):
    from app.models.processed_message import ProcessedMessage

    engine = create_engine("sqlite://")
    ProcessedMessage.__table__.create(engine)
    monkeypatch.setattr(webhook, "feature_allowed", lambda *args: True)

    def unexpected_dispatch():
        raise AssertionError("A recorded delivery must not reach the provider")

    monkeypatch.setattr(webhook, "WhatsAppService", unexpected_dispatch)
    with Session(engine) as db:
        db.add(ProcessedMessage(message_id="fixture-unique-message"))
        db.commit()
        result = asyncio.run(webhook._handle_inbound_message(
            db, tenant_id=21, message_id="fixture-unique-message", from_number="fixture", text="fixture",
        ))
        assert result == {"status": "duplicate"}
