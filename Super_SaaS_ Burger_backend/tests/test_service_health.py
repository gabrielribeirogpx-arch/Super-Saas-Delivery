import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from app.core import service_health
from app.middleware import observability
from app.services import menu_health_probe


def test_health_reports_only_confirmed_activity_and_expires_window(monkeypatch):
    now = [1_800_000_000]
    monkeypatch.setattr(service_health.time, "time", lambda: now[0])
    metrics = service_health.ServiceHealth(max_stores=2)
    reference = "ef478325-5929-4f8e-ba73-010ad6b22485"
    metrics.observe("menu", 21, 200, 25, reference)
    metrics.observe("checkout", 21, 422, 2, reference)
    metrics.observe("pdv", 29, 201, 4, reference)
    for _ in range(3):
        metrics.observe("menu", 21, 503, 100, reference)
    menu = metrics.snapshot(21)["menu"]
    assert menu["status"] == "unstable"
    assert menu["successes"] == 1
    assert menu["errors"] == 3
    assert menu["last_failure"]["reference"] == reference
    assert metrics.snapshot(21)["checkout"]["status"] == "idle"
    assert metrics.snapshot(21)["pdv"]["successes"] == 0
    assert metrics.snapshot(29)["pdv"]["successes"] == 1
    metrics.observe("menu", 30, 200, 30, reference)
    assert metrics.snapshot(29)["pdv"]["successes"] == 0
    assert metrics.snapshot()["menu"]["successes"] == 2
    now[0] += 16 * 60
    assert metrics.snapshot()["menu"]["status"] == "idle"


def test_middleware_observes_only_the_marked_flow_and_excludes_synthetic_requests(monkeypatch):
    metrics = service_health.ServiceHealth()
    monkeypatch.setattr(observability, "service_health", metrics)
    backend = FastAPI()
    backend.add_middleware(observability.ObservabilityMiddleware)

    @backend.get("/normal")
    def normal():
        return {"ok": True}

    @backend.get("/menu")
    def menu(request: Request):
        request.state.service_health = ("menu", 21)
        return Response(status_code=200)

    with TestClient(backend) as client:
        assert client.get("/normal").status_code == 200
        assert client.get("/menu").status_code == 200
        assert client.get("/menu", headers={
            menu_health_probe.PROBE_HEADER: menu_health_probe.PROBE_TOKEN,
        }).status_code == 200

    assert metrics.snapshot(21)["menu"]["successes"] == 1
    assert metrics.snapshot()["menu"]["successes"] == 1


def test_probe_requires_an_explicit_fictitious_store(monkeypatch):
    monkeypatch.setenv("FOMIZERO_HEALTH_TEST_MENU_SLUG", "real-store")
    assert menu_health_probe.probe_snapshot() is None
    monkeypatch.setenv("FOMIZERO_HEALTH_TEST_MENU_SLUG", "synthetic-menu")
    assert menu_health_probe.menu_probe_slug() == "synthetic-menu"
    assert menu_health_probe.probe_snapshot() == {"status": "waiting", "checked_at": None}



def test_probe_uses_one_read_only_call_per_cycle(monkeypatch):
    monkeypatch.setenv("FOMIZERO_HEALTH_TEST_MENU_SLUG", "synthetic-menu")
    monkeypatch.setattr(menu_health_probe, "_last_check", None)
    requests = []
    states = []
    sleeps = []

    def check(request):
        requests.append(request)
        return httpx.Response(status_code=503)

    Client = httpx.AsyncClient
    monkeypatch.setattr(menu_health_probe.httpx, "AsyncClient",
                        lambda **options: Client(transport=httpx.MockTransport(check), **options))

    async def wait(interval):
        sleeps.append(interval)
        states.append(menu_health_probe.probe_snapshot()["status"])
        if len(sleeps) == 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(menu_health_probe.asyncio, "sleep", wait)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(menu_health_probe.run_menu_probe("synthetic-menu", 8000))
    assert sleeps == [10, 300, 300]
    assert states == ["waiting", "unstable", "failure"]
    assert [(item.method, item.url.path, item.url.params["slug"]) for item in requests] == [
        ("GET", "/public/menu", "synthetic-menu"),
        ("GET", "/public/menu", "synthetic-menu"),
    ]
