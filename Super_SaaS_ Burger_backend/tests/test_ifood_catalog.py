import json
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.routers import admin_ifood_catalog, admin_store
from app.routers.admin_ifood_merchant import merchant_access


def test_catalog_management_uses_the_connected_merchant_and_preserves_targeted_updates(monkeypatch):
    merchant, category, item, product, group, option, option_product = [str(uuid4()) for _ in range(7)]
    catalog = str(uuid4())
    categories_path = f"/catalogs/{catalog}/categories"
    requests = []

    def upstream(request):
        assert request.headers["Authorization"] == "Bearer test-token"
        prefix = f"/catalog/v2.0/merchants/{merchant}"
        assert request.url.path.startswith(prefix)
        path = request.url.path.removeprefix(prefix)
        requests.append((request.method, path, json.loads(request.content) if request.content else None))
        if request.method == "GET":
            return httpx.Response(200, json={} if path.endswith("/flat") else [])
        return httpx.Response(204)

    monkeypatch.setenv("IFOOD_PILOT_ENABLED", "true")
    monkeypatch.setenv("IFOOD_PILOT_TENANT_ID", "1")
    monkeypatch.setenv("IFOOD_PILOT_MERCHANT_ID", merchant)
    monkeypatch.setenv("IFOOD_PILOT_ACCESS_TOKEN", "test-token")
    app = FastAPI()
    app.include_router(admin_store.router)
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[require_admin_user] = lambda: AdminUser(id=1, tenant_id=1, role="owner")
    base = "/api/admin/store/integrations/ifood/catalog"
    with httpx.Client(transport=httpx.MockTransport(upstream)) as remote, TestClient(app) as client:
        monkeypatch.setattr(admin_ifood_catalog.httpx, "request", remote.request)
        for path in ("/catalogs", categories_path, f"/categories/{category}/items", f"/items/{item}"):
            assert client.get(base + path).status_code == 200
        assert requests[1] == ("GET", categories_path, None)
        assert client.post(base + categories_path, json={"name": "Lanches"}).status_code == 200
        assert requests[-1] == ("POST", categories_path, {"name": "Lanches", "status": "AVAILABLE", "template": "DEFAULT"})
        assert client.post(base + categories_path, json={"id": category, "name": "Hambúrgueres"}).status_code == 200
        assert requests[-1] == ("PATCH", f"{categories_path}/{category}", {"name": "Hambúrgueres", "status": "AVAILABLE"})
        assert client.post(base + categories_path, json={
            "id": category, "name": "Hambúrgueres", "status": "UNAVAILABLE",
        }).status_code == 200
        assert requests[-1] == ("PATCH", f"{categories_path}/{category}", {"name": "Hambúrgueres", "status": "UNAVAILABLE"})

        payload = {
            "id": item, "product_id": product, "category_id": category, "name": "X-Burger",
            "description": "Pão e queijo", "price": "25.50", "status": "AVAILABLE",
            "groups": [{
                "id": group, "name": "Bebidas", "minimum": 0, "maximum": 1,
                "options": [{"id": option, "product_id": option_product, "name": "Suco", "price": "3.50"}],
            }],
            "channels": [{"catalogContext": "INDOOR", "price": "22.00", "status": "AVAILABLE"}],
        }
        assert client.put(base + "/items", json=payload).status_code == 200
        method, path, body = requests[-1]
        assert (method, path) == ("PUT", "/items")
        assert body["item"]["price"] == {"value": 25.5}
        assert body["item"]["contextModifiers"][0]["catalogContext"] == "INDOOR"
        assert body["products"][0]["optionGroups"] == [{"id": group, "min": 0, "max": 1}]
        assert body["optionGroups"][0]["optionIds"] == [option]
        assert body["options"][0]["productId"] == option_product
        request_count = len(requests)
        payload["groups"][0]["maximum"] = 2
        assert client.put(base + "/items", json=payload).status_code == 422
        assert len(requests) == request_count
        assert client.patch(base + f"/items/{item}/price", json={"price": "30.00", "channel": "WHITELABEL"}).status_code == 200
        assert requests[-1] == ("PATCH", "/items/price", {
            "itemId": item, "priceByCatalog": [{"catalogContext": "WHITELABEL", "value": 30}],
        })
        assert client.patch(base + f"/items/{item}/status", json={"status": "UNAVAILABLE"}).status_code == 200
        assert requests[-1] == ("PATCH", "/items/status", {"itemId": item, "status": "UNAVAILABLE"})
        app.dependency_overrides[require_admin_user] = lambda: AdminUser(id=2, tenant_id=1, role="operator")
        assert client.get(base + "/catalogs").status_code == 403


def test_catalog_homologation_keeps_item_configuration_and_uses_catalog_patch_routes(monkeypatch):
    item, product, option, option_product, group, batch = (str(uuid4()) for _ in range(6))
    calls = []
    flat = {
        "item": {"id": item, "productId": product, "price": {"value": 12}, "status": "AVAILABLE"},
        "products": [{"id": product, "name": "Item", "imagePath": "previous.jpg"}],
        "optionGroups": [],
        "options": [],
    }

    def request(access, method, path, body=None):
        calls.append((method, path, body))
        if method == "GET" and path.endswith("/flat"):
            return json.loads(json.dumps(flat))
        if path == "/image/upload":
            return {"imagePath": "merchant/foto.png"}
        if method == "PATCH" and path in {"/products/price", "/products/status"}:
            return {"batchId": batch}
        if path == f"/batch/{batch}":
            return {"batchStatus": "COMPLETED"}
        return None

    monkeypatch.setattr(admin_ifood_catalog, "catalog_request", request)
    app = FastAPI()
    app.include_router(admin_ifood_catalog.router)
    app.dependency_overrides[merchant_access] = lambda: ("test-token", str(uuid4()))
    root = "/integrations/ifood/catalog"
    with TestClient(app) as client:
        assert client.post(root + "/image", json={"image": "data:image/png;base64,invalid"}).status_code == 422
        assert client.post(root + "/image", json={"image": "data:image/png;base64,iVBORw0KGgo="}).json() == {
            "image_path": "merchant/foto.png",
        }
        assert client.put(root + f"/items/{item}/products/{product}", json={"name": "Novo nome"}).status_code == 200
        body = calls[-1][2]
        assert body["item"] == flat["item"]
        assert body["products"] == [{"id": product, "name": "Novo nome", "imagePath": "previous.jpg"}]
        assert client.put(root + f"/items/{item}/groups", json=[{
            "id": group, "name": "Bebida", "minimum": 0, "maximum": 1,
            "options": [{
                "id": option, "product_id": option_product, "name": "Suco", "price": "2.50",
                "image_path": "merchant/foto.png", "status": "AVAILABLE",
            }],
        }]).status_code == 200
        body = calls[-1][2]
        assert body["item"] == flat["item"]
        assert body["products"][0]["optionGroups"][0]["id"] == group
        assert body["products"][1]["imagePath"] == "merchant/foto.png"
        assert body["options"][0]["productId"] == option_product

        assert client.patch(root + f"/options/{option}/price", json={"price": "3.20"}).status_code == 200
        assert calls[-1] == ("PATCH", "/options/price", {"optionId": option, "price": {"value": 3.2}})
        assert client.patch(root + f"/options/{option}/status", json={"status": "UNAVAILABLE"}).status_code == 200
        assert calls[-1] == ("PATCH", "/options/status", {"optionId": option, "status": "UNAVAILABLE"})
        assert client.patch(root + "/batches/price", json=[
            {"product_id": product, "price": "5.00"}, {"product_id": option_product, "price": "6.00"},
        ]).json() == {"batchId": batch}
        assert calls[-1] == ("PATCH", "/products/price", [
            {"productId": product, "price": {"value": 5}, "resources": ["ITEM"]},
            {"productId": option_product, "price": {"value": 6}, "resources": ["ITEM"]},
        ])
        rows = [{"product_id": product, "status": "UNAVAILABLE"}, {"product_id": option_product, "status": "AVAILABLE"}]
        assert client.patch(root + "/batches/status", json=rows).json() == {"batchId": batch}
        assert calls[-1] == ("PATCH", "/products/status", [
            {"productId": product, "status": "UNAVAILABLE", "resources": ["ITEM"]},
            {"productId": option_product, "status": "AVAILABLE", "resources": ["ITEM"]},
        ])
        assert client.get(root + "/batches/" + batch).json() == {"batchStatus": "COMPLETED"}


def test_catalog_category_handles_wrapped_items_empty_and_invalid_responses(monkeypatch):
    category_id = uuid4()
    item = {"id": str(uuid4()), "status": "AVAILABLE"}
    app = FastAPI()
    app.include_router(admin_ifood_catalog.router)
    app.dependency_overrides[merchant_access] = lambda: ("token", str(uuid4()))
    payloads = iter([{"items": []}, {"items": [item]}, {"data": [item]}, [item], None, {"items": [None]}])
    monkeypatch.setattr(admin_ifood_catalog, "catalog_request", lambda *args: next(payloads))
    path = f"/integrations/ifood/catalog/categories/{category_id}/items"
    with TestClient(app) as client:
        for expected in ([], [item], [item], [item], []):
            response = client.get(path)
            assert response.status_code == 200
            assert response.json() == expected
        assert client.get(path).status_code == 502


def test_catalog_deletes_only_empty_categories(monkeypatch):
    category, item = str(uuid4()), str(uuid4())
    calls = []
    items = [{"id": item}]

    def upstream(access, method, path):
        calls.append((method, path))
        if method == "GET":
            return {"items": items}
        return None

    monkeypatch.setattr(admin_ifood_catalog, "catalog_request", upstream)
    app = FastAPI()
    app.include_router(admin_ifood_catalog.router)
    app.dependency_overrides[merchant_access] = lambda: ("token", str(uuid4()))
    path = f"/integrations/ifood/catalog/categories/{category}"
    with TestClient(app) as client:
        assert client.delete(path).status_code == 409
        assert calls == [("GET", f"/categories/{category}/items")]
        items.clear()
        assert client.delete(path).status_code == 204
        assert calls[-1] == ("DELETE", f"/categories/{category}")
