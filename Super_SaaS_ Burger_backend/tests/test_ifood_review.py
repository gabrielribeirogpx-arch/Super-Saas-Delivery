from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import admin_ifood_review
from app.routers.admin_ifood_merchant import merchant_access


def test_review_panel_lists_details_and_only_answers_pending_reviews(monkeypatch):
    merchant, review = uuid4(), uuid4()
    app = FastAPI()
    app.include_router(admin_ifood_review.router)
    app.dependency_overrides[merchant_access] = lambda: ("token", str(merchant))
    status = "NOT_REPLIED"
    posts = []

    def upstream(method, url, **kwargs):
        assert url.startswith(f"https://merchant-api.ifood.com.br/review/v2.0/merchants/{merchant}/")
        assert kwargs["headers"]["Authorization"] == "Bearer token"
        request = httpx.Request(method, url)
        if url.endswith("/reviews"):
            assert kwargs["params"] == {
                "page": 2, "pageSize": 10, "addCount": "true",
                "dateFrom": "2026-11-01T03:00:00Z", "dateTo": "2026-12-01T02:59:59Z",
            }
            return httpx.Response(200, json={"reviews": [], "total": 0, "pageCount": 0}, request=request)
        if url.endswith(str(review)):
            return httpx.Response(200, json={"id": str(review), "status": status}, request=request)
        assert url.endswith(f"/{review}/answers") and method == "POST"
        posts.append(kwargs["json"])
        return httpx.Response(201, request=request)

    monkeypatch.setattr(admin_ifood_review.httpx, "request", upstream)
    root = "/integrations/ifood/review/reviews"
    answer = f"{root}/{review}/answers"
    with TestClient(app) as client:
        assert client.get(root, params={"page": 2, "date_from": "2026-11-01", "date_to": "2026-11-30"}).json()["reviews"] == []
        assert client.get(f"{root}/{review}").json()["status"] == "NOT_REPLIED"
        assert client.post(answer, json={"text": "Curto"}).status_code == 422
        assert client.post(answer, json={"text": "  Obrigado pela avaliação!  "}).status_code == 201
        status = "PUBLISHED"
        assert client.post(answer, json={"text": "Obrigado pela avaliação!"}).status_code == 422
    assert posts == [{"text": "Obrigado pela avaliação!"}]
