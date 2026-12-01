"""Check whether a 99Food test order can be fetched for a given store."""

import argparse
import hashlib
import json
import os
import time

import httpx

API_ROOT = "https://openapi.didi-food.com"
MAX_ID = 2**63 - 1


class Food99Error(Exception):
    pass


def api_get(client, path, secret, **params):
    params["timestamp"] = int(time.time())
    canonical = "&".join(f"{key}={value}" for key, value in sorted(params.items()))
    params["sign"] = hashlib.md5((canonical + secret).encode()).hexdigest()
    try:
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
        raise Food99Error(f"{path}: errno {payload['errno']}")
    if not isinstance(payload.get("data"), dict):
        raise Food99Error(f"{path}: resposta sem objeto data")
    return payload["data"]


def inspect_order(client, app_id, secret, app_shop_id, shop_id, order_id):
    token_data = api_get(
        client, "/v1/auth/authtoken/get", secret,
        app_id=app_id, app_secret=secret, app_shop_id=app_shop_id,
    )
    token = token_data.get("auth_token")
    if not isinstance(token, str) or not token:
        raise Food99Error("O token da loja veio vazio")

    order = api_get(
        client, "/v1/order/order/detail", secret,
        auth_token=token, order_id=order_id,
    )
    shop = order.get("shop")
    if (
        str(order.get("order_id")) != order_id
        or not isinstance(shop, dict)
        or str(shop.get("shop_id")) != shop_id
        or shop.get("app_shop_id") != app_shop_id
    ):
        raise Food99Error("O pedido retornado não corresponde ao pedido e à loja informados")
    items = order.get("order_items")
    if not isinstance(items, list) or not items:
        raise Food99Error("O pedido veio sem itens")
    return {
        "order_id": order_id,
        "order_index": order.get("order_index"),
        "app_shop_id": app_shop_id,
        "shop_id": shop_id,
        "status": order.get("status"),
        "item_count": len(items),
    }


def identifier(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 19 or not 0 < int(value) <= MAX_ID:
        raise argparse.ArgumentTypeError("Informe um ID inteiro positivo de 64 bits")
    return str(int(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-shop-id", required=True)
    parser.add_argument("--shop-id", required=True, type=identifier)
    parser.add_argument("--order-id", required=True, type=identifier)
    args = parser.parse_args()
    app_id = os.getenv("FOOD99_TEST_APP_ID")
    secret = os.getenv("FOOD99_TEST_APP_SECRET")
    if not app_id or not secret:
        parser.error("Configure FOOD99_TEST_APP_ID e FOOD99_TEST_APP_SECRET")
    try:
        with httpx.Client(base_url=API_ROOT, timeout=10) as client:
            result = inspect_order(
                client, identifier(app_id), secret, args.app_shop_id, args.shop_id, args.order_id,
            )
    except (Food99Error, argparse.ArgumentTypeError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
