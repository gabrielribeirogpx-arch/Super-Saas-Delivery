"""Check whether a 99Food test order can be fetched for a given store."""

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.food99_orders import API_ROOT, MAX_ID, Food99Error, fetch_order


def inspect_order(client, app_id, secret, app_shop_id, shop_id, order_id):
    order = fetch_order(client, app_id, secret, app_shop_id, shop_id, order_id)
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
