import logging

from test_hotmart_billing import sessions
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.core import config
from app.core.rate_limiter import InMemoryRateLimiterService
from app.routers import delivery_ws
from app.routers.delivery_ws import _extract_connection_claims, _extract_ws_token


def test_extract_connection_claims_requires_delivery_role(monkeypatch):
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_access_token",
        lambda _token: {"role": "OWNER", "tenant_id": 1, "delivery_user_id": 2},
    )

    try:
        _extract_connection_claims("token")
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "DELIVERY" in str(exc)


def test_extract_connection_claims_reads_tenant_and_delivery_user(monkeypatch):
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_access_token",
        lambda _token: {"role": "DELIVERY", "tenant_id": "7", "delivery_user_id": "12"},
    )

    tenant_id, delivery_user_id = _extract_connection_claims("token")

    assert tenant_id == 7
    assert delivery_user_id == 12


def test_delivery_ws_publishes_online_and_offline_events(monkeypatch):
    # DB-backed session revocation is covered in test_driver_password_recovery.
    monkeypatch.setattr(config, "DRIVER_WS_ALLOW_QUERY_TOKEN", False)
    monkeypatch.setattr("app.routers.delivery_ws._driver_session_valid", lambda _: True)
    from app import main

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_access_token",
        lambda _token: {"role": "DELIVERY", "tenant_id": 8, "delivery_user_id": 13},
    )

    published_calls = []
    monkeypatch.setattr(
        "app.routers.delivery_ws.publish_delivery_status_event",
        lambda tenant_id, delivery_user_id, status: published_calls.append((tenant_id, delivery_user_id, status)),
    )

    with TestClient(main.app) as client:
        for _ in range(2):
            with client.websocket_connect("/ws/delivery", headers={"authorization": "Bearer delivery-token"}):
                pass

    assert published_calls == [(8, 13, "online"), (8, 13, "offline")] * 2


def test_delivery_ws_rejects_missing_token(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)

    with TestClient(main.app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws/delivery"):
                pass
    assert exc.value.code == 1008


def test_delivery_ws_rejects_tenant_mismatch(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_access_token",
        lambda _token: {"role": "DELIVERY", "tenant_id": 8, "delivery_user_id": 13},
    )

    with TestClient(main.app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                "/ws/delivery?tenant_id=7",
                headers={"authorization": "Bearer delivery-token"},
            ):
                pass
    assert exc.value.code == 1008


def test_admin_delivery_ws_requires_tenant_query_param(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_admin_session",
        lambda _token: {"tenant_id": 3, "role": "admin"},
    )

    with TestClient(main.app) as client:
        client.cookies.set("admin_session", "session-token")
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws/admin/delivery-status"):
                pass
    assert exc.value.code == 1008


def test_admin_delivery_ws_rejects_tenant_mismatch(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_admin_session",
        lambda _token: {"tenant_id": 3, "role": "admin"},
    )

    with TestClient(main.app) as client:
        client.cookies.set("admin_session", "session-token")
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws/admin/delivery-status?tenant_id=4"):
                pass
    assert exc.value.code == 1008


def test_admin_delivery_ws_accepts_matching_tenant_and_fails_if_redis_unavailable(monkeypatch, sessions):
    from app import main
    from app.models.admin_user import AdminUser
    with sessions() as db, db.begin(): db.get(AdminUser,1).role="admin"
    monkeypatch.setattr("app.routers.delivery_ws.SessionLocal", sessions)

    monkeypatch.setattr(main, "_startup_tasks", lambda: None)
    monkeypatch.setattr(
        "app.routers.delivery_ws.decode_admin_session",
        lambda _token: {"user_id":1,"tenant_id":1,"role":"admin"},
    )
    monkeypatch.setattr("app.routers.delivery_ws.get_async_redis_client", lambda: None)

    with TestClient(main.app) as client:
        client.cookies.set("admin_session", "session-token")
        with client.websocket_connect("/ws/admin/delivery-status?tenant_id=1") as websocket:
            try:
                websocket.receive_text()
                assert False, "expected websocket disconnect"
            except WebSocketDisconnect as exc:
                assert exc.code == 1011


@pytest.mark.parametrize("enabled", [True, False])
def test_driver_ws_transport_compatibility(enabled, monkeypatch, caplog):
    monkeypatch.setattr(config, "DRIVER_WS_ALLOW_QUERY_TOKEN", enabled)
    monkeypatch.setattr(delivery_ws, "_legacy_transport_log_limit", InMemoryRateLimiterService(limit=1, window_seconds=60))
    caplog.set_level(logging.INFO, logger="app.routers.delivery_ws")

    def websocket(headers=(), query=b""):
        return WebSocket(
            {"type": "websocket", "headers": headers, "query_string": query},
            None,
            None,
        )

    query = b"token=synthetic-query-credential"
    header = [(b"authorization", b"Bearer synthetic-header-credential")]
    cookie = [(b"cookie", b"access_token=synthetic-cookie-credential")]
    assert _extract_ws_token(websocket(header, query)) == "synthetic-header-credential"
    assert _extract_ws_token(websocket(cookie, query)) == "synthetic-cookie-credential"
    assert not caplog.records
    for _ in range(100):
        assert _extract_ws_token(websocket(query=query)) == ("synthetic-query-credential" if enabled else None)
    assert [record.getMessage() for record in caplog.records] == (
        ["event=driver_ws_legacy_query_token_selected"] if enabled else []
    )
