"""Internal production service. The provider and authorized tenant come from trusted callers."""

import os
from datetime import datetime, timezone
from typing import Protocol

import json

from sqlalchemy.dialects.postgresql import insert

from app.models.admin_audit_log import AdminAuditLog
from app.models.food99_production import Food99ProductionBinding, Food99ProductionOrderReceipt
from app.models.tenant import Tenant
from app.routers.food99_production import _id, _shop_key

AUTHORIZED = "/v3/auth/authorization/getAuthorizedShops"
BOUND = "/v1/shop/shop/list"
PAGE_SIZE = 10
MAX_PAGES = 100


class Food99Unavailable(Exception):
    """Expected provider failure or unverified data, with no sensitive details."""


class ProductionProvider(Protocol):
    def shop_page(self, path: str, app_id: str, page: int, size: int) -> dict: ...
    def order_detail(self, app_id: str, app_shop_id: str, order_id: str) -> dict: ...
    def confirm_order(self, app_id: str, app_shop_id: str, order_id: str) -> dict: ...


def _success(response):
    if not isinstance(response, dict) or type(response.get("errno")) is not int or response["errno"] != 0:
        raise Food99Unavailable()
    return response.get("data")


def _verified_shop(provider, path, app_id, app_shop_id, shop_id):
    matches = []
    expected = None
    seen = 0
    for page in range(1, MAX_PAGES + 1):
        data = _success(provider.shop_page(path, app_id, page, PAGE_SIZE))
        fields = ("page_no", "page_size", "total_cnt", "total_page")
        if not isinstance(data, dict) or any(type(data.get(field)) is not int for field in fields):
            raise Food99Unavailable()
        if "app_id" in data and _id(data["app_id"]) != app_id:
            raise Food99Unavailable()
        total, pages = data["total_cnt"], data["total_page"]
        shops = data.get("shops")
        if (
            total <= 0 or pages != (total + PAGE_SIZE - 1) // PAGE_SIZE
            or not 1 <= pages <= MAX_PAGES or data["page_no"] != page
            or data["page_size"] != PAGE_SIZE or not isinstance(shops, list)
            or len(shops) != min(PAGE_SIZE, total - seen)
            or (expected is not None and expected != (total, pages))
        ):
            raise Food99Unavailable()
        expected = total, pages
        seen += len(shops)
        for shop in shops:
            if not isinstance(shop, dict) or _id(shop.get("shop_id")) is None:
                raise Food99Unavailable()
            if _id(shop["shop_id"]) == shop_id or shop.get("app_shop_id") == app_shop_id:
                matches.append((_id(shop["shop_id"]), shop.get("app_shop_id"), shop.get("bound_flag")))
        if page == pages:
            break
    if len(matches) != 1 or matches[0][:2] != (shop_id, app_shop_id):
        raise Food99Unavailable()
    flag = matches[0][2]
    if type(flag) is not int or flag != 1:
        raise Food99Unavailable()


class ProductionFood99:
    """No HTTP surface or automatic caller. Provider methods must use app/shop-scoped credentials."""

    def __init__(self, sessions, provider: ProductionProvider, app_id, tenant_id, clock=None):
        self.sessions = sessions
        self.provider = provider
        self.app_id = _id(app_id)
        self.tenant_id = tenant_id
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _enabled(self):
        if (
            os.getenv("FOOD99_PRODUCTION_INGRESS_ENABLED") != "1"
            or not self.app_id or self.app_id != _id(os.getenv("FOOD99_PRODUCTION_APP_ID"))
        ):
            raise Food99Unavailable()

    def _binding(self, db, app_shop_id, *, require_verified=True):
        self._enabled()
        binding = db.get(Food99ProductionBinding, (self.app_id, app_shop_id), with_for_update=True)
        tenant = db.get(Tenant, self.tenant_id)
        if (
            not binding or binding.tenant_id != self.tenant_id or binding.suspended_at is not None
            or (require_verified and binding.verified_at is None) or not tenant or not tenant.is_active
        ):
            raise Food99Unavailable()
        return binding

    def verify_binding(self, app_shop_id, shop_id):
        self._enabled()
        shop_id = _id(shop_id)
        if not shop_id or not _shop_key(app_shop_id):
            raise Food99Unavailable()
        # Reserve the exact mapping before fetching pages so the webhook can
        # suspend even a pending verification while provider responses are in flight.
        with self.sessions.begin() as db:
            db.execute(insert(Food99ProductionBinding).values(
                app_id=self.app_id, app_shop_id=app_shop_id, shop_id=shop_id, tenant_id=self.tenant_id,
            ).on_conflict_do_nothing())
            if self._binding(db, app_shop_id, require_verified=False).shop_id != shop_id:
                raise Food99Unavailable()
        for path in (AUTHORIZED, BOUND):
            _verified_shop(self.provider, path, self.app_id, app_shop_id, shop_id)
        with self.sessions.begin() as db:
            binding = self._binding(db, app_shop_id, require_verified=False)
            if binding.shop_id != shop_id:
                raise Food99Unavailable()
            if binding.verified_at is None:
                binding.verified_at = self.clock()

    def _receipt(self, db, app_shop_id, order_id):
        binding = self._binding(db, app_shop_id)
        receipt = db.get(Food99ProductionOrderReceipt, (self.app_id, app_shop_id, order_id), with_for_update=True)
        if not receipt or (receipt.shop_id, receipt.tenant_id) != (binding.shop_id, binding.tenant_id):
            raise Food99Unavailable()
        return receipt

    def _detail(self, receipt):
        data = _success(self.provider.order_detail(self.app_id, receipt.app_shop_id, receipt.order_id))
        shop = data.get("shop") if isinstance(data, dict) else None
        if (
            not isinstance(shop, dict) or _id(data.get("order_id")) != receipt.order_id
            or _id(shop.get("shop_id")) != receipt.shop_id or shop.get("app_shop_id") != receipt.app_shop_id
            or any(type(data.get(key)) is not int for key in ("status", "create_time", "shop_confirm_time"))
        ):
            raise Food99Unavailable()
        created, confirmed = data["create_time"], data["shop_confirm_time"]
        if not 0 < created <= self.clock().timestamp() or (
            confirmed != 0 and not created <= confirmed <= self.clock().timestamp()
        ):
            raise Food99Unavailable()
        return data

    def _open(self, receipt, data):
        now = self.clock().timestamp()
        created = data["create_time"]
        return (
            data["status"] == 100 and data["shop_confirm_time"] == 0 and 0 < created <= now
            and now < min(created, receipt.received_at.timestamp()) + 300
        )

    def inspect(self, app_shop_id, order_id):
        return self.review(app_shop_id, order_id)[0]

    def review(self, app_shop_id, order_id):
        with self.sessions.begin() as db:
            receipt = self._receipt(db, app_shop_id, order_id)
            detail = self._detail(receipt)
            if receipt.confirmation_state == "accepted":
                return "accepted", detail
            if detail["shop_confirm_time"] > 0:
                if receipt.confirmation_state == "pending":
                    receipt.confirmation_state = "accepted"
                return "accepted", detail
            return (receipt.confirmation_state or ("ready" if self._open(receipt, detail) else "unavailable")), detail

    def manual_accept(self, app_shop_id, order_id, *, actor_id=None):
        """Called only after operator authorization and explicit action by a trusted caller."""
        with self.sessions.begin() as db:
            receipt = self._receipt(db, app_shop_id, order_id)
            if receipt.confirmation_state or not self._open(receipt, self._detail(receipt)):
                raise Food99Unavailable()
            receipt.confirmation_state = "pending"
            if actor_id is not None:
                db.add(AdminAuditLog(
                    tenant_id=self.tenant_id, user_id=actor_id, action="food99.manual_accept_requested",
                    entity_type="food99_production_order",
                    meta_json=json.dumps({"order_id": receipt.order_id}),
                ))

        # Commit intent before attempting the POST. Serialize dispatch with
        # revocation. A crash or rollback after this point leaves pending.
        with self.sessions.begin() as db:
            receipt = self._receipt(db, app_shop_id, order_id)
            if receipt.confirmation_state == "accepted":
                return "accepted"
            try:
                detail = self._detail(receipt)
                if detail["shop_confirm_time"] > 0:
                    receipt.confirmation_state = "accepted"
                    return "accepted"
                if not self._open(receipt, detail):
                    return "pending"
                if _success(self.provider.confirm_order(self.app_id, app_shop_id, order_id)) is True:
                    receipt.confirmation_state = "accepted"
                    return "accepted"
            except (Food99Unavailable, TimeoutError):
                pass

        # Read-only reconciliation. A negative or unavailable detail is
        # inconclusive and does not clear the single-attempt reservation.
        try:
            return self.inspect(app_shop_id, order_id)
        except (Food99Unavailable, TimeoutError):
            return "pending"
