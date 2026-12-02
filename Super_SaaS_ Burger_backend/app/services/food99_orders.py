import hashlib
import logging
import threading
import time

import httpx

API_ROOT = "https://openapi.didi-food.com"
MAX_ID = 2**63 - 1
_tokens = {}
_token_lock = threading.Lock()


class _RedactFood99Query(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) > 1:
            url = str(record.args[1])
            if url.startswith(f"{API_ROOT}/v1/"):
                record.args = (record.args[0], url.partition("?")[0], *record.args[2:])
        return True


logging.getLogger("httpx").addFilter(_RedactFood99Query())


class Food99Error(Exception):
    def __init__(self, message, errno=None):
        super().__init__(message)
        self.errno = errno


def _signed_request(client, method, path, secret, *, object_data=True, **params):
    params["timestamp"] = int(time.time())
    canonical = "&".join(
        f"{key}={'Array' if isinstance(value, (dict, list)) else value}"
        for key, value in sorted(params.items())
    )
    params["sign"] = hashlib.md5((canonical + secret).encode()).hexdigest()
    try:
        if method == "POST":
            response = client.post(path, json=params)
        else:
            response = client.get(path, params=params)
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise Food99Error(f"{path}: HTTP {exc.response.status_code}") from None
    except (httpx.RequestError, ValueError):
        raise Food99Error(f"{path}: falha de comunicação ou resposta inválida") from None

    if not isinstance(payload, dict) or type(payload.get("errno")) is not int:
        raise Food99Error(f"{path}: resposta sem código errno válido")
    if payload["errno"] != 0:
        raise Food99Error(f"{path}: errno {payload['errno']}", payload["errno"])
    if object_data and not isinstance(payload.get("data"), dict):
        raise Food99Error(f"{path}: resposta sem objeto data")
    return payload.get("data")


def api_get(client, path, secret, **params):
    return _signed_request(client, "GET", path, secret, **params)


def _shop_token(client, secret, auth_params, expired_token=None):
    key = (auth_params["app_id"], auth_params["app_shop_id"], hashlib.sha256(secret.encode()).digest())
    if not _token_lock.acquire(timeout=0.2):
        raise Food99Error("Consulta do token da loja em andamento")
    try:
        cached = _tokens.get(key)
        if cached and cached[1] > time.time() and cached[0] != expired_token:
            return cached[0]

        token_data = None
        if expired_token is None:
            try:
                token_data = api_get(client, "/v1/auth/authtoken/get", secret, **auth_params)
            except Food99Error as exc:
                if exc.errno != 10102:
                    raise
        if token_data is None:
            api_get(client, "/v1/auth/authtoken/refresh", secret, object_data=False, **auth_params)
            token_data = api_get(client, "/v1/auth/authtoken/get", secret, **auth_params)

        token = token_data.get("auth_token")
        if not isinstance(token, str) or not token:
            raise Food99Error("O token da loja veio vazio")
        expiration = token_data.get("token_expiration_time")
        if type(expiration) is int and expiration > time.time():
            _tokens[key] = (token, expiration)
        return token
    finally:
        _token_lock.release()


def request_entrega(client, token_client, app_id, secret, app_shop_id, operation, **params):
    auth_params = dict(app_id=app_id, app_secret=secret, app_shop_id=app_shop_id)
    token = _shop_token(token_client, secret, auth_params)
    try:
        return _signed_request(client, "POST", operation, secret, auth_token=token, **params)
    except Food99Error as exc:
        if exc.errno not in {10100, 10102}:
            raise
        token = _shop_token(token_client, secret, auth_params, expired_token=token)
        return _signed_request(client, "POST", operation, secret, auth_token=token, **params)


def fetch_order(client, app_id, secret, app_shop_id, shop_id, order_id):
    auth_params = dict(app_id=app_id, app_secret=secret, app_shop_id=app_shop_id)
    token = _shop_token(client, secret, auth_params)
    path = "/v1/order/order/detail"
    try:
        order = api_get(client, path, secret, auth_token=token, order_id=order_id)
    except Food99Error as exc:
        if exc.errno != 10102:
            raise
        token = _shop_token(client, secret, auth_params, expired_token=token)
        order = api_get(client, path, secret, auth_token=token, order_id=order_id)
    shop = order.get("shop")
    if (
        str(order.get("order_id")) != order_id
        or not isinstance(shop, dict)
        or str(shop.get("shop_id")) != shop_id
        or shop.get("app_shop_id") != app_shop_id
    ):
        raise Food99Error("O pedido retornado não corresponde ao pedido e à loja informados")
    return order


def _send_order_action(client, app_id, secret, app_shop_id, order_id, method, action, **params):
    auth_params = dict(app_id=app_id, app_secret=secret, app_shop_id=app_shop_id)
    token = _shop_token(client, secret, auth_params)
    path = f"/v1/order/order/{action}"
    try:
        return _signed_request(
            client, method, path, secret, object_data=False, auth_token=token, order_id=int(order_id), **params,
        )
    except Food99Error as exc:
        if exc.errno != 10102:
            raise
        token = _shop_token(client, secret, auth_params, expired_token=token)
        return _signed_request(
            client, method, path, secret, object_data=False, auth_token=token, order_id=int(order_id), **params,
        )


def confirm_order(client, app_id, secret, app_shop_id, order_id):
    accepted = _send_order_action(client, app_id, secret, app_shop_id, order_id, "POST", "confirm")
    if accepted is not True:
        raise Food99Error("A 99Food não confirmou o aceite")


def cancel_order(client, app_id, secret, app_shop_id, order_id, reason_id):
    cancelled = _send_order_action(
        client, app_id, secret, app_shop_id, order_id, "POST", "cancel", reason_id=reason_id,
    )
    if cancelled is not True:
        raise Food99Error("A 99Food não confirmou o cancelamento")


def ready_order(client, app_id, secret, app_shop_id, order_id):
    ready = _send_order_action(client, app_id, secret, app_shop_id, order_id, "GET", "ready")
    if ready is False:
        raise Food99Error("A 99Food não confirmou o fim do preparo")


def deliver_order(client, app_id, secret, app_shop_id, order_id):
    delivered = _send_order_action(client, app_id, secret, app_shop_id, order_id, "GET", "delivered")
    if delivered is False:
        raise Food99Error("A 99Food não confirmou a entrega")


def delivery_details(order):
    result = {"delivery_type": order.get("delivery_type"), "delivery_address": None, "destination_lat": None, "destination_lng": None}
    if result["delivery_type"] == 2:
        address = order.get("receive_address")
        if isinstance(address, dict):
            parts = (address.get(key) for key in ("poi_address", "house_number", "city"))
            result["delivery_address"] = ", ".join(part for part in parts if isinstance(part, str) and part)
            try:
                lat, lng = float(address["poi_lat"]), float(address["poi_lng"])
            except (KeyError, TypeError, ValueError):
                return result
            if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat, lng) != (0, 0):
                result.update(destination_lat=lat, destination_lng=lng)
    return result


def platform_delivery_status(order):
    if order.get("delivery_type") != 1 or order.get("cancel_time") or order.get("complete_time"):
        return None
    status = order.get("status")
    if type(status) is int and status in {400, 500}:
        return status
    return None


def kitchen_card(order, order_id, received_at):
    if order.get("cancel_time") or order.get("complete_time"):
        return None

    price = order.get("price")
    total = price.get("real_pay_price") if isinstance(price, dict) else None
    items = order.get("order_items")
    if type(total) is not int or total < 0 or not isinstance(items, list) or not items:
        raise Food99Error("Detalhes do pedido sem valor ou itens válidos")

    def line(item, index):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not item["name"].strip()
            or type(item.get("amount")) is not int
            or item["amount"] < 1
        ):
            raise Food99Error("Item do pedido inválido")
        options = item.get("sub_item_list") or []
        if not isinstance(options, list):
            raise Food99Error("Complementos do pedido inválidos")
        return {
            "id": index,
            "name": item["name"],
            "quantity": item["amount"],
            "note": item.get("remark"),
            "modifiers": [
                {"name": f"{option['quantity']}x {option['name']}"}
                for option in (line(child, i) for i, child in enumerate(options))
            ],
        }

    order_index = order.get("order_index")
    platform_status = platform_delivery_status(order)
    return {
        "id": f"99food-{order_id}",
        "food99_order_id": order_id,
        "daily_order_number": order_index if type(order_index) is int else None,
        "status": "out_for_delivery" if platform_status else "preparing" if order.get("shop_confirm_time") else "pending",
        "delivery_type": order.get("delivery_type"),
        "platform_delivery_status": platform_status,
        "created_at": received_at.isoformat(),
        "total_cents": total,
        "total": total / 100,
        "cliente_nome": "Pedido de teste",
        "order_type": "delivery",
        "observacao": order.get("remark"),
        "itens": [line(item, index) for index, item in enumerate(items)],
    }
