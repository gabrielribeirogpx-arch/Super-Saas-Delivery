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
