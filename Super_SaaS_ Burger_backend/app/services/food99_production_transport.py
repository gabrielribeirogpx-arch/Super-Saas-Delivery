"""Production-only transport. Credentials are never cached or logged."""

import hashlib
import http.client
import json
import time
from urllib.parse import urlencode

from app.services.food99_production import Food99Unavailable

HOST = "openapi.99food.com"
MAX_RESPONSE = 1024 * 1024


def _exchange(method, path, params):
    connection = http.client.HTTPSConnection(HOST, timeout=3)
    try:
        if method == "GET":
            connection.request(method, f"{path}?{urlencode(params)}")
        else:
            connection.request(method, path, json.dumps(params), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise Food99Unavailable()
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise Food99Unavailable()
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise Food99Unavailable()
        return result
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise Food99Unavailable() from None
    finally:
        connection.close()


class ProductionTransport:
    def __init__(self, secret):
        self.secret = secret

    def _request(self, method, path, **params):
        params["timestamp"] = int(time.time())
        canonical = "&".join(f"{key}={value}" for key, value in sorted(params.items()))
        params["sign"] = hashlib.md5((canonical + self.secret).encode()).hexdigest()
        return _exchange(method, path, params)

    def shop_page(self, path, app_id, page, size):
        return self._request("POST", path, app_id=int(app_id), page_no=page, page_size=size)

    def _token(self, app_id, app_shop_id, *, refresh=False):
        auth = {"app_id": int(app_id), "app_shop_id": app_shop_id, "app_secret": self.secret}
        if refresh:
            refreshed = self._request("GET", "/v1/auth/authtoken/refresh", **auth)
            if type(refreshed.get("errno")) is not int or refreshed["errno"] != 0:
                raise Food99Unavailable()
        reply = self._request("GET", "/v1/auth/authtoken/get", **auth)
        if reply.get("errno") == 10102 and not refresh:
            return self._token(app_id, app_shop_id, refresh=True)
        data = reply.get("data")
        if type(reply.get("errno")) is not int or reply["errno"] != 0 or not isinstance(data, dict):
            raise Food99Unavailable()
        token = data.get("auth_token")
        if not isinstance(token, str) or not token:
            raise Food99Unavailable()
        return token

    def order_detail(self, app_id, app_shop_id, order_id):
        path = "/v1/order/order/detail"
        token = self._token(app_id, app_shop_id)
        reply = self._request("GET", path, auth_token=token, order_id=int(order_id))
        if reply.get("errno") == 10102:
            token = self._token(app_id, app_shop_id, refresh=True)
            reply = self._request("GET", path, auth_token=token, order_id=int(order_id))
        return reply

    def confirm_order(self, app_id, app_shop_id, order_id):
        token = self._token(app_id, app_shop_id)
        return self._request("POST", "/v1/order/order/confirm", auth_token=token, order_id=int(order_id))
