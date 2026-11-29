import json
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.routers import admin_ifood_merchant, admin_store


def test_merchant_homologation_flows_are_scoped_to_linked_store(monkeypatch):
    merchant_id, other_id = str(uuid4()), str(uuid4())
    stores = [{"id": merchant_id, "name": "Loja de teste"}, {"id": other_id, "name": "Outra loja"}]
    pause = {"id": "pause-1", "description": "Teste", "start": "2026-11-29T15:00:00Z", "end": "2026-11-29T15:30:00Z"}
    pauses = []
    shifts = [
        {"dayOfWeek": "SATURDAY", "start": "10:00:00", "duration": 540},
        {"dayOfWeek": "SUNDAY", "start": "09:00:00", "duration": 180},
        {"dayOfWeek": "SUNDAY", "start": "13:00:00", "duration": 180},
        {"dayOfWeek": "SUNDAY", "start": "17:00:00", "duration": 360},
    ]
    saved = []

    def upstream(request):
        assert request.headers["authorization"] == "Bearer test-token"
        method = request.method
        path = request.url.path.removeprefix("/merchant/v1.0/merchants")
        if path == "":
            return httpx.Response(200, json=stores)
        assert path.startswith(f"/{merchant_id}")
        suffix = path.removeprefix(f"/{merchant_id}")
        if suffix == "":
            return httpx.Response(200, json={**stores[0], "address": {"city": "São Paulo"}})
        if suffix == "/status":
            return httpx.Response(200, json=[{"available": True, "state": "OK"}])
        if suffix == "/interruptions" and method == "POST":
            assert json.loads(request.content) == {key: pause[key] for key in ("description", "start", "end")}
            if pauses:
                return httpx.Response(409)
            pauses.append(pause)
            return httpx.Response(201, json=pause)
        if suffix == "/interruptions" and method == "GET":
            return httpx.Response(200, json=pauses)
        if suffix == "/interruptions/pause-1" and method == "DELETE":
            pauses.clear()
            return httpx.Response(204)
        assert suffix == "/opening-hours"
        if method == "PUT":
            assert json.loads(request.content) == {"storeId": merchant_id, "shifts": shifts}
            saved[:] = shifts
            return httpx.Response(201, json={"shifts": saved})
        return httpx.Response(200, json=[{"shifts": saved}])

    monkeypatch.setenv("IFOOD_PILOT_ENABLED", "true")
    monkeypatch.setenv("IFOOD_PILOT_TENANT_ID", "1")
    monkeypatch.setenv("IFOOD_PILOT_MERCHANT_ID", merchant_id)
    monkeypatch.setenv("IFOOD_PILOT_ACCESS_TOKEN", "test-token")
    app = FastAPI()
    app.include_router(admin_store.router)
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[require_admin_user] = lambda: AdminUser(id=1, tenant_id=1, role="owner")
    base = "/api/admin/store/integrations/ifood/merchants"
    store = f"{base}/{merchant_id}"
    with httpx.Client(transport=httpx.MockTransport(upstream)) as remote, TestClient(app) as client:
        monkeypatch.setattr(admin_ifood_merchant.httpx, "request", remote.request)
        assert client.get(base).json() == [stores[0]]
        assert client.get(f"{base}/{other_id}").status_code == 404
        assert client.get(store).json()["address"]["city"] == "São Paulo"
        assert client.get(f"{store}/status").json()[0]["available"] is True

        pause_url = f"{store}/interruptions"
        payload = {key: pause[key] for key in ("description", "start", "end")}
        assert client.post(pause_url, json=payload).status_code == 201
        assert client.post(pause_url, json=payload).status_code == 409
        assert client.get(pause_url).json() == [pause]
        assert client.delete(f"{pause_url}/pause-1").status_code == 204
        assert client.get(pause_url).json() == []

        hours_url = f"{store}/opening-hours"
        assert client.put(hours_url, json={"shifts": [shifts[1], shifts[1]]}).status_code == 422
        assert client.put(hours_url, json={"shifts": shifts}).status_code == 201
        assert client.get(hours_url).json() == [{"shifts": shifts}]
        app.dependency_overrides[require_admin_user] = lambda: AdminUser(id=2, tenant_id=1, role="operator")
        assert client.get(base).status_code == 403
