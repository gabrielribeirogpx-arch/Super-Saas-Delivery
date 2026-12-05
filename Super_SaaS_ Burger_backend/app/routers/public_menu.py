from __future__ import annotations

from starlette.concurrency import run_in_threadpool

from app.services.plan_access import require_feature, feature_allowed
from app.services.appearance_service import appearance_service

import json
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
import logging
import re
import uuid
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, Header
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.models.customer import Customer
from app.models.customer_address import CustomerAddress
from app.models.customer_email_account import CustomerEmailAccount
from app.models.customer_points import CustomerPoints
from app.models.coupon import Coupon, CouponRedemption
from app.models.menu_category import MenuCategory
from app.models.menu_item import MenuItem
from app.models.modifier_option import ModifierOption
from app.models.modifier_group import ModifierGroup
from app.models.order import Order
from app.models.marketing import CustomerPointTransaction
from app.models.tenant import Tenant
from app.models.tenant_public_settings import TenantPublicSettings
from app.schemas.storefront_design import StorefrontDesign
from app.services.finance import maybe_create_payment_for_order, create_order_payment
from app.services.checkout_policy import enforce_checkout_payment, resolve_checkout_policy, payment_method, METHODS
from app.services.order_outbox import enqueue_order_created
from app.services.order_idempotency import make_attempt, replay, reserve, complete
from app.services.orders import _build_items_text, create_order_items, get_next_daily_order_number
from app.services.geocoding_service import geocode_address
from app.services.product_configuration import list_modifier_groups_for_products
from app.services.public_tracking import ensure_order_tracking_token, tracking_token_fingerprint
from app.services.loyalty import calculate_order_points, resolve_reais_por_ponto
from app.services.tenant_resolver import TenantResolver
from app.routers.customer_auth import (
    get_verified_customer, get_verified_email_account, is_customer_email_session, phone_variants,
)
from utils.slug import normalize_slug

logger = logging.getLogger(__name__)
PUBLIC_TENANT_PREFIX = "[PUBLIC_TENANT]"
PUBLIC_MENU_PREFIX = "[PUBLIC_MENU]"

router = APIRouter(prefix="/public", tags=["public-menu"])


def build_full_address(order: PublicOrderPayload) -> str:
    parts: list[str] = []
    delivery_address = order.delivery_address or {}

    if order.street:
        parts.append(order.street.strip())

    if order.number:
        parts.append(str(order.number).strip())

    if order.complement:
        parts.append(order.complement.strip())

    if order.neighborhood:
        parts.append(order.neighborhood.strip())

    if order.city:
        parts.append(order.city.strip())

    state = (
        (getattr(order, "state", "") or "").strip()
        or str(delivery_address.get("state") or "").strip()
    )
    if state:
        parts.append(state)

    zip_code = str(delivery_address.get("zip") or "").strip()
    if zip_code:
        parts.append(zip_code)

    parts.append("Brasil")

    return ", ".join(parts)


class PublicStoreResponse(BaseModel):
    id: int
    slug: str
    name: str
    custom_domain: Optional[str]
    manual_open_status: bool = True
    estimated_prep_time: Optional[str]
    delivery_fee: float = 0.0


class PublicMenuItem(BaseModel):
    id: int
    category_id: Optional[int]
    name: str
    description: Optional[str]
    price_cents: int
    image_url: Optional[str]
    modifier_groups: list["PublicModifierGroupSchema"] = Field(default_factory=list)


class PublicModifierOptionSchema(BaseModel):
    id: int
    name: str
    price_delta: float


class PublicModifierGroupSchema(BaseModel):
    id: int
    name: str
    required: bool
    min_selection: int
    max_selection: int
    options: list[PublicModifierOptionSchema] = Field(default_factory=list)


class PublicMenuCategory(BaseModel):
    id: int
    name: str
    sort_order: int
    items: list[PublicMenuItem]


class PublicSettingsResponse(BaseModel):
    storefront_design: StorefrontDesign | None = None
    banner_coupon_codes: dict[int, str] = Field(default_factory=dict)
    cover_image_url: Optional[str]
    cover_video_url: Optional[str]
    logo_url: Optional[str]
    theme: Optional[str]
    primary_color: Optional[str]
    secondary_color: Optional[str] = None
    button_radius: Optional[int] = None
    font_family: Optional[str] = None
    layout_variant: Optional[str] = None


class PublicMenuResponse(BaseModel):
    tenant: PublicStoreResponse
    public_settings: Optional[PublicSettingsResponse]
    tenant_id: int
    slug: str
    categories: list[PublicMenuCategory]
    items_without_category: list[PublicMenuItem]

class PublicOrderItem(BaseModel):
    item_id: int
    quantity: int = Field(..., gt=0)
    selected_modifiers: Optional[list["PublicSelectedModifier"]] = []
    note: str = Field("", max_length=255)


class PublicSelectedModifier(BaseModel):
    group_id: int
    option_id: int
    quantity: int = Field(default=1, gt=0)


class PublicOrderProductItem(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)
    selected_modifiers: list[PublicSelectedModifier] = Field(default_factory=list)
    note: str = Field("", max_length=255)


class PublicOrderPayload(BaseModel):
    store_id: int | None = None
    customer_name: str = ""
    customer_phone: str = ""
    customer_email: str = ""
    address: str = ""
    notes: str = ""
    delivery_type: str = ""
    payment_method: str = ""
    payment_change_for: str = ""
    change_for: str = ""
    order_note: str = ""
    delivery_address: dict = Field(default_factory=dict)
    order_type: str = ""
    street: str = ""
    number: str = ""
    complement: str = ""
    neighborhood: str = ""
    city: str = ""
    state: str = ""
    reference: str = ""
    table_number: str = ""
    command_number: str = ""
    channel: str = ""
    coupon_code: str = ""
    redeem_points: int = 0
    items: list[PublicOrderItem] = Field(default_factory=list)
    products: list[PublicOrderProductItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_delivery_address_zip(self):
        normalized_order_type = (self.order_type or "").strip().lower()
        if normalized_order_type != "delivery":
            return self

        delivery_address = self.delivery_address or {}
        resolved_zip = str(delivery_address.get("zip") or delivery_address.get("cep") or "").strip()
        if not resolved_zip:
            raise ValueError("ZIP code is required for delivery orders")
        return self

class PublicResolvedModifier(BaseModel):
    group_name: str
    option_name: str


class PublicOrderResponseItem(BaseModel):
    item_name: str
    quantity: int
    modifiers: list[PublicResolvedModifier] = Field(default_factory=list)


class PublicOrderCreateResponse(BaseModel):
    order_number: int
    daily_order_number: int | None = None
    points_earned: int = 0
    customer_id: int | None = None
    tracking_token: str
    status: str
    estimated_time: int
    subtotal: float = 0
    delivery_fee: float = 0
    total: float
    order_type: str
    payment_method: str | None = None
    street: str | None = None
    number: str | None = None
    complement: str | None = None
    neighborhood: str | None = None
    city: str | None = None
    reference: str | None = None
    items: list[PublicOrderResponseItem] = Field(default_factory=list)


def _resolve_public_order_number(order: Order) -> int:
    return int(order.daily_order_number or order.id)


def _resolve_estimated_time_minutes(tenant: Tenant) -> int:
    raw_value = getattr(tenant, "estimated_prep_time", None)
    if raw_value is None:
        return 30

    if isinstance(raw_value, int):
        return raw_value

    match = re.search(r"\d+", str(raw_value))
    if not match:
        return 30

    return int(match.group(0))


def _resolve_order_type(order_type: str, delivery_type: str) -> str:
    normalized = (order_type or "").strip().lower()
    if normalized in {"delivery", "pickup", "table"}:
        return normalized

    delivery = (delivery_type or "").strip().lower()
    if delivery in {"retirada", "pickup"}:
        return "pickup"
    if delivery in {"mesa", "table"}:
        return "table"
    return "delivery"


def _resolve_delivery_state(payload: PublicOrderPayload, delivery_address: dict) -> str:
    raw_state = (
        str(payload.state or "").strip()
        or str(delivery_address.get("state") or "").strip()
        or str(delivery_address.get("uf") or "").strip()
        or "SP"
    )
    return raw_state[:2].upper()


def _validate_delivery_payload(payload: PublicOrderPayload, delivery_address: dict) -> str:
    if _resolve_order_type(payload.order_type, payload.delivery_type) != "delivery":
        return ""

    state_value = _resolve_delivery_state(payload, delivery_address)
    if not state_value:
        raise HTTPException(status_code=422, detail="Estado é obrigatório")
    return state_value


def _resolve_delivery_zip(delivery_address: dict) -> str:
    return str(delivery_address.get("zip") or delivery_address.get("cep") or "").strip()


def _validate_delivery_zip(payload: PublicOrderPayload, delivery_address: dict) -> str:
    if _resolve_order_type(payload.order_type, payload.delivery_type) != "delivery":
        return ""

    zip_code = _resolve_delivery_zip(delivery_address)
    if not zip_code:
        raise HTTPException(
            status_code=400,
            detail="ZIP code is required for delivery orders",
        )
    return zip_code



def resolve_tenant_from_host(db: Session, host: str) -> Tenant:
    return TenantResolver.resolve_from_host(db, host)


def resolve_tenant_from_slug(db: Session, slug: str) -> Tenant:
    requested_slug = (slug or "").strip().lower()
    if not normalize_slug(requested_slug):
        raise HTTPException(status_code=400, detail="Slug inválido")

    tenant = TenantResolver.find_active_tenant_by_slug(db, requested_slug)
    if not tenant:
        raise HTTPException(status_code=404, detail="Loja não encontrada")
    return tenant


def _resolve_host_from_request(request: Request) -> str:
    return request.headers.get("x-forwarded-host") or request.headers.get("host") or ""


def _resolve_base_url(request: Request) -> str:
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host")

    if forwarded_host:
        scheme = forwarded_proto or request.url.scheme
        return f"{scheme}://{forwarded_host}"

    return str(request.base_url).rstrip("/")


def _resolve_image_url(base_url: str, image_url: Optional[str]) -> Optional[str]:
    if not image_url:
        return None
    if image_url.startswith("http://") or image_url.startswith("https://"):
        return image_url
    base = base_url.rstrip("/")
    if image_url.startswith("/"):
        return f"{base}{image_url}"
    return f"{base}/{image_url}"


def _build_menu_payload(
    db: Session,
    tenant: Tenant,
    base_url: str,
) -> PublicMenuResponse:
    settings = (
        db.query(TenantPublicSettings)
        .filter(TenantPublicSettings.tenant_id == tenant.id)
        .first()
    )
    categories = (
        db.query(MenuCategory)
        .filter(MenuCategory.tenant_id == tenant.id, MenuCategory.active.is_(True))
        .order_by(MenuCategory.sort_order.asc(), MenuCategory.name.asc())
        .all()
    )
    items = (
        db.query(MenuItem)
        .filter(MenuItem.tenant_id == tenant.id, MenuItem.active.is_(True))
        .order_by(MenuItem.name.asc())
        .all()
    )

    modifiers_by_product = list_modifier_groups_for_products(
        db, tenant_id=tenant.id, product_ids=[item.id for item in items],
        only_active_options=True,
    )
    items_by_category: dict[int | None, list[PublicMenuItem]] = {}
    for item in items:
        entry = PublicMenuItem(
            id=item.id,
            category_id=item.category_id,
            name=item.name,
            description=item.description,
            price_cents=item.price_cents,
            image_url=_resolve_image_url(base_url, item.image_url),
            modifier_groups=modifiers_by_product.get(item.id, []),
        )
        items_by_category.setdefault(item.category_id, []).append(entry)

    category_payload = [
        PublicMenuCategory(
            id=category.id,
            name=category.name,
            sort_order=category.sort_order,
            items=items_by_category.get(category.id, []),
        )
        for category in categories
    ]
    uncategorized = items_by_category.get(None, [])

    logger.info(
        "%s tenant_id=%s slug=%s categories=%s items=%s",
        PUBLIC_MENU_PREFIX,
        tenant.id,
        tenant.slug,
        len(category_payload),
        len(items),
    )

    public_settings = None
    if settings:
        appearance = appearance_service.from_public_settings(settings)
        design = StorefrontDesign.model_validate(settings.storefront_design) if settings.storefront_design else None
        today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
        coupon_ids = {
            banner.target_id
            for banner in (design.banners if design else [])
            if banner.action == "coupon" and banner.active
            and (banner.starts_on is None or banner.starts_on <= today)
            and (banner.ends_on is None or banner.ends_on >= today)
        }
        coupon_codes = {}
        if coupon_ids and feature_allowed(db, tenant.id, "coupons"):
            coupon_codes = dict(db.query(Coupon.id, Coupon.code).filter(
                Coupon.tenant_id == tenant.id,
                Coupon.id.in_(coupon_ids),
                Coupon.active.is_(True),
                Coupon.vip_only.is_(False),
                or_(Coupon.valid_until.is_(None), Coupon.valid_until >= func.now()),
                or_(Coupon.max_uses.is_(None), Coupon.uses_count < Coupon.max_uses),
            ).all())
        public_settings = PublicSettingsResponse(
            storefront_design=design,
            banner_coupon_codes=coupon_codes,
            cover_image_url=_resolve_image_url(base_url, settings.cover_image_url),
            cover_video_url=_resolve_image_url(base_url, settings.cover_video_url),
            logo_url=_resolve_image_url(base_url, settings.logo_url),
            theme=appearance_service.theme_mode(settings.theme),
            primary_color="#dc2626" if appearance_service.is_legacy_default(settings.theme, settings.primary_color) else settings.primary_color or appearance.primary_color,
            secondary_color=appearance.secondary_color,
            button_radius=appearance.button_radius,
            font_family=appearance.font_family,
            layout_variant=appearance.layout_variant,
        )

    return PublicMenuResponse(
        tenant=PublicStoreResponse(
            id=tenant.id,
            slug=tenant.slug,
            name=tenant.business_name,
            custom_domain=tenant.custom_domain,
            manual_open_status=(getattr(tenant, "manual_open_status", True) if getattr(tenant, "manual_open_status", None) is not None else True),
            estimated_prep_time=getattr(tenant, "estimated_prep_time", None),
            delivery_fee=float(getattr(tenant, "delivery_fee", 0) or 0),
        ),
        public_settings=public_settings,
        tenant_id=tenant.id,
        slug=tenant.slug,
        categories=category_payload,
        items_without_category=uncategorized,
    )


def _normalize_phone(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def _get_or_create_customer(db: Session, tenant_id: int, customer_name: str, customer_phone: str, customer_email: str = "") -> Customer | None:
    normalized_phone = _normalize_phone(customer_phone)
    if not normalized_phone:
        return None

    try:
        aliases = phone_variants(customer_phone)
    except HTTPException:
        aliases = {normalized_phone}
    customer = (
        db.query(Customer)
        .filter(Customer.tenant_id == tenant_id, or_(Customer.phone_normalized.in_(aliases), Customer.phone.in_(aliases)))
        .order_by(Customer.id.desc())
        .first()
    )
    if customer:
        normalized_name = (customer_name or "").strip()
        normalized_email = (customer_email or "").strip()
        if customer.phone_verified_at is None and normalized_name and customer.name != normalized_name:
            customer.name = normalized_name
        if customer.phone_verified_at is None and normalized_email:
            customer.email = normalized_email
        db.flush()
        return customer

    customer = Customer(
        tenant_id=tenant_id,
        phone=normalized_phone,
        phone_normalized=normalized_phone,
        name=(customer_name or "").strip() or "Cliente",
        email=(customer_email or "").strip() or None,
    )
    db.add(customer)
    db.flush()
    return customer

async def _create_order_for_tenant(
    db: Session,
    tenant: Tenant,
    payload: PublicOrderPayload,
    item_modifiers_by_index: Optional[dict[int, list[PublicSelectedModifier]]] = None,
    authenticated_customer_id: int | None = None,
    idempotency_key: str | None = None,
    verified_email_account: CustomerEmailAccount | None = None,
) -> PublicOrderCreateResponse:
    # Network must finish before the persistence path takes the tenant quota lock.
    # The synchronous Session is used sequentially in a worker thread, never on
    # the ASGI event loop while another request may be holding the same row lock.
    attempt = make_attempt(int(tenant.id), idempotency_key, payload,
        customer_id=authenticated_customer_id, modifiers=item_modifiers_by_index)
    if attempt is not None:
        cached = await run_in_threadpool(replay, db, attempt)
        if cached is not None:
            return PublicOrderCreateResponse.model_validate(cached)
    _validate_delivery_payload(payload, payload.delivery_address or {})
    _validate_delivery_zip(payload, payload.delivery_address or {})
    if not payload.items and not payload.products:
        raise HTTPException(status_code=400, detail="Carrinho vazio")
    address = build_full_address(payload)
    needs_geocoding = address.strip() != "Brasil"
    # Reject inactive/exhausted stores before using a paid external geocoder.
    # This is read-only: the authoritative quota check/lock is still repeated
    # inside persistence, because capacity may change during the network call.
    # Without external work, persistence immediately performs the quota check
    # under the tenant lock; a preliminary evaluation would duplicate its reads.
    if needs_geocoding and isinstance(db, Session):
        try:
            await run_in_threadpool(require_feature, db, tenant.id, "orders_monthly")
        except HTTPException:
            # A competing identical attempt may have committed between the
            # initial replay read and this capacity check, using the last slot.
            cached = await run_in_threadpool(replay, db, attempt)
            if cached is not None:
                return PublicOrderCreateResponse.model_validate(cached)
            raise
    coordinates = (None, None)
    if needs_geocoding:
        try:
            coordinates = await geocode_address(address)
        except Exception:
            logger.warning("geocoding_failed_before_order")
    return await run_in_threadpool(
        _persist_order_for_tenant, db, tenant, payload,
        item_modifiers_by_index, authenticated_customer_id, attempt, coordinates,
        **({"verified_email_account": verified_email_account} if verified_email_account is not None else {}),
    )


def _persist_order_for_tenant(
    db: Session,
    tenant: Tenant,
    payload: PublicOrderPayload,
    item_modifiers_by_index=None,
    authenticated_customer_id=None,
    attempt=None,
    coordinates=(None, None),
    verified_email_account: CustomerEmailAccount | None = None,
):
    try:
        return _persist_order_transaction(db, tenant, payload, item_modifiers_by_index,
            authenticated_customer_id, attempt, coordinates, verified_email_account)
    except Exception:
        # Includes failures before the insert/commit try block below: no caller
        # can accidentally commit an unfinished reservation after catching one.
        db.rollback()
        raise


def _persist_order_transaction(
    db: Session,
    tenant: Tenant,
    payload: PublicOrderPayload,
    item_modifiers_by_index: Optional[dict[int, list[PublicSelectedModifier]]] = None,
    authenticated_customer_id: int | None = None,
    attempt=None,
    coordinates: tuple[float | None, float | None] = (None, None),
    verified_email_account: CustomerEmailAccount | None = None,
    *,
    wazza_quote_check: Callable[[list[dict], int, int, int], None] | None = None,
) -> PublicOrderCreateResponse:
    # The MCP caller owns the commit so its draft and audit can commit with the order.
    is_wazza = wazza_quote_check is not None
    # Serialize a store before reserving a key or inserting FK-dependent rows.
    # NO KEY UPDATE keeps quota/numbering exclusive while allowing the KEY SHARE
    # locks taken by concurrent status/notification foreign-key checks.
    db.query(Tenant.id).filter(Tenant.id == tenant.id).with_for_update(key_share=True).one()
    receipt, cached = reserve(db, attempt)
    if cached is not None:
        db.rollback()  # Release the store lock before serializing a replay.
        return PublicOrderCreateResponse.model_validate(cached)
    # Acquire the quota lock BEFORE inserting customers/addresses. Their foreign
    # keys can otherwise take tenant KEY SHARE locks in competing transactions,
    # and upgrading both to FOR UPDATE deadlocks under concurrent checkouts.
    from app.services.hotmart_access import require_hotmart_order_capacity
    require_hotmart_order_capacity(db, tenant.id)
    checkout_policy = enforce_checkout_payment(db, tenant.id, payload.payment_method)
    current_store = tenant
    if is_wazza and (not tenant.is_active or not tenant.manual_open_status):
        raise HTTPException(status_code=409, detail="Restaurante indisponível.")
    if not payload.items:
        payload.items = [
            PublicOrderItem(
                item_id=entry.product_id,
                quantity=entry.quantity,
                selected_modifiers=entry.selected_modifiers,
                note=entry.note,
            )
            for entry in payload.products
        ]

    if not payload.items and not payload.products:
        raise HTTPException(status_code=400, detail="Carrinho vazio")

    item_ids = [entry.item_id for entry in payload.items]
    items_query = db.query(MenuItem).filter(
        MenuItem.tenant_id == tenant.id, MenuItem.active.is_(True), MenuItem.id.in_(item_ids),
    )
    if is_wazza:
        items_query = items_query.populate_existing().with_for_update(read=True)
    menu_items = items_query.all()
    menu_item_map = {item.id: item for item in menu_items}

    items_structured: list[dict] = []
    total_cents = 0
    product_entries = payload.products or [
        PublicOrderProductItem(
            product_id=entry.item_id,
            quantity=entry.quantity,
            note=entry.note,
            selected_modifiers=entry.selected_modifiers or (item_modifiers_by_index or {}).get(index, []),
        )
        for index, entry in enumerate(payload.items)
    ]

    for entry in product_entries:
        logger.info(f"Selected modifiers received: {entry.selected_modifiers}")
        menu_item = menu_item_map.get(entry.product_id)
        if not menu_item:
            raise HTTPException(status_code=400, detail=f"Item inválido: {entry.product_id}")

        selected_modifiers = entry.selected_modifiers or []
        groups_query = db.query(ModifierGroup).filter(
            ModifierGroup.tenant_id == tenant.id,
            ModifierGroup.product_id == menu_item.id,
            ModifierGroup.active.is_(True),
        )
        if is_wazza:
            groups_query = groups_query.populate_existing().with_for_update(read=True)
        modifier_groups = groups_query.all()
        groups_by_id = {group.id: group for group in modifier_groups}
        options = []
        if groups_by_id:
            options_query = db.query(ModifierOption).join(
                ModifierGroup, ModifierGroup.id == ModifierOption.group_id,
            ).filter(
                ModifierOption.group_id.in_(list(groups_by_id)),
                ModifierGroup.tenant_id == tenant.id,
                ModifierOption.is_active.is_(True),
            )
            if is_wazza:
                options_query = options_query.populate_existing().with_for_update(read=True, of=ModifierOption)
            options = options_query.all()
        option_by_id = {option.id: option for option in options}
        selected_by_group: dict[int, list[ModifierOption]] = {}
        for selected in selected_modifiers:
            group = groups_by_id.get(selected.group_id)
            option = option_by_id.get(selected.option_id)
            if not group or not option or int(option.group_id) != int(group.id) or not option.is_active:
                raise HTTPException(status_code=400, detail="Configuração de modificador inválida")
            selected_by_group.setdefault(group.id, []).append(option)

        for group in modifier_groups:
            chosen = selected_by_group.get(group.id, [])
            chosen_len = len(chosen)
            if group.required and chosen_len == 0:
                raise HTTPException(status_code=400, detail=f"Grupo obrigatório sem seleção: {group.name}")
            if chosen_len < int(group.min_selection or 0):
                raise HTTPException(status_code=400, detail=f"Mínimo não atendido para grupo: {group.name}")
            if chosen_len > int(group.max_selection or 1):
                raise HTTPException(status_code=400, detail=f"Máximo excedido para grupo: {group.name}")

        qty = int(entry.quantity)
        modifiers_payload = []
        modifiers_total_cents = 0
        for selected in selected_modifiers:
            group = groups_by_id[selected.group_id]
            option = option_by_id[selected.option_id]
            price_delta_cents = int(round(float(option.price_delta or 0) * 100))
            modifiers_payload.append(
                {
                    "group_id": selected.group_id,
                    "option_id": selected.option_id,
                    "group_name": group.name,
                    "option_name": option.name,
                    "name": option.name,
                    "price_cents": price_delta_cents,
                }
            )
            modifiers_total_cents += price_delta_cents

        subtotal = (menu_item.price_cents + modifiers_total_cents) * qty
        total_cents += subtotal
        items_structured.append(
            {
                "menu_item_id": menu_item.id,
                "name": menu_item.name,
                "quantity": qty,
                "unit_price_cents": menu_item.price_cents,
                "modifiers": modifiers_payload,
                **({"note": entry.note.strip()} if entry.note.strip() else {}),
                "selected_modifiers": [
                    {"group_id": selected.group_id, "option_id": selected.option_id}
                    for selected in selected_modifiers
                ],
                "modifiers_total_cents": modifiers_total_cents,
                "subtotal_cents": subtotal,
            }
        )

    for entry in payload.items:
        menu_item = menu_item_map.get(entry.item_id)
        if menu_item and not any(item["menu_item_id"] == menu_item.id for item in items_structured):
            qty = int(entry.quantity)
            subtotal = menu_item.price_cents * qty
            total_cents += subtotal
            items_structured.append(
                {
                    "menu_item_id": menu_item.id,
                    "name": menu_item.name,
                    "quantity": qty,
                    "unit_price_cents": menu_item.price_cents,
                    "subtotal_cents": subtotal,
                    **({"note": entry.note.strip()} if entry.note.strip() else {}),
                }
            )

    customer = None
    if authenticated_customer_id is not None:
        customer = db.query(Customer).filter(Customer.id == authenticated_customer_id, Customer.tenant_id == tenant.id, Customer.is_active.is_(True)).first()
        if customer and not (customer.name or "").strip():
            customer.name = payload.customer_name.strip()[:120] or None
    if customer is None:
        customer = _get_or_create_customer(
            db=db,
            tenant_id=tenant.id,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            customer_email=payload.customer_email,
        )
    elif authenticated_customer_id is not None:
        if not customer.name and payload.customer_name:
            customer.name = payload.customer_name.strip()
        if not customer.email and payload.customer_email:
            customer.email = payload.customer_email.strip()

    calculated_subtotal_cents = total_cents
    delivery_address = payload.delivery_address or {}
    validated_state = _validate_delivery_payload(payload, delivery_address)

    full_address = build_full_address(payload)
    lat, lng = coordinates

    fallback_endereco = (payload.address or "").strip() or full_address

    resolved_order_type = _resolve_order_type(payload.order_type, payload.delivery_type)
    resolved_zip = _validate_delivery_zip(payload, delivery_address)

    if resolved_order_type == "delivery":
        delivery_fee_decimal = getattr(tenant, "delivery_fee", 0) or 0
    else:
        delivery_fee_decimal = 0

    delivery_fee_cents = int(round(float(delivery_fee_decimal) * 100))
    calculated_total_cents = calculated_subtotal_cents + delivery_fee_cents

    applied_coupon = None
    discount_amount_cents = 0
    coupon_code = (payload.coupon_code or "").strip().upper()
    if coupon_code:
        require_feature(db, tenant.id, "coupons")
        coupon = (
            db.query(Coupon)
            .filter(
                Coupon.tenant_id == tenant.id, func.upper(Coupon.code) == coupon_code, Coupon.active.is_(True),
                or_(Coupon.valid_until.is_(None), Coupon.valid_until >= func.now()),
                or_(Coupon.max_uses.is_(None), Coupon.uses_count < Coupon.max_uses),
            )
            .with_for_update()
            .first()
        )
        if coupon and (coupon.min_order_value is None or Decimal(str(calculated_total_cents / 100)) >= Decimal(str(coupon.min_order_value))):
            if coupon.discount_type == "percentage":
                discount_amount_cents += int(round(calculated_total_cents * (float(coupon.discount_value or 0) / 100)))
            elif coupon.discount_type == "fixed":
                discount_amount_cents += int(round(float(coupon.discount_value or 0) * 100))
            applied_coupon = coupon

    redeem_points = max(0, int(payload.redeem_points or 0))
    if customer and redeem_points > 0:
        require_feature(db, tenant.id, "loyalty")
        points_row = (
            db.query(CustomerPoints)
            .filter(CustomerPoints.tenant_id == tenant.id, CustomerPoints.customer_id == customer.id)
            .first()
        )
        if points_row is not None and int(points_row.available_points or 0) > 0:
            used_points = min(redeem_points, int(points_row.available_points or 0))
            discount_amount_cents += used_points
            points_row.available_points = int(points_row.available_points or 0) - used_points
            db.add(
                CustomerPointTransaction(
                    tenant_id=tenant.id,
                    customer_id=customer.id,
                    points_delta=-used_points,
                    reason="redeem_checkout",
                )
            )

    if discount_amount_cents > calculated_total_cents:
        discount_amount_cents = calculated_total_cents
    calculated_total_cents -= discount_amount_cents
    if wazza_quote_check is not None:
        wazza_quote_check(items_structured, delivery_fee_cents, discount_amount_cents, calculated_total_cents)

    normalized_delivery_address: dict | None = None
    if resolved_order_type == "delivery":
        normalized_delivery_address = {
            "zip": resolved_zip,
            "cep": resolved_zip,
            "street": (payload.street or delivery_address.get("street") or "").strip(),
            "number": (payload.number or delivery_address.get("number") or "").strip(),
            "complement": (payload.complement or delivery_address.get("complement") or "").strip(),
            "neighborhood": (
                payload.neighborhood
                or delivery_address.get("neighborhood")
                or delivery_address.get("district")
                or ""
            ).strip(),
            "city": (payload.city or delivery_address.get("city") or "").strip(),
            "state": validated_state,
            "reference": (payload.reference or delivery_address.get("reference") or "").strip(),
        }

    normalized_customer_phone = _normalize_phone(payload.customer_phone or "")

    order_customer_name = (payload.customer_name or "").strip()
    if is_wazza and customer:
        order_customer_name = (customer.name or "").strip() or "Cliente"
    order = Order(
        tenant_id=current_store.id,
        daily_order_number=get_next_daily_order_number(db, current_store.id, capacity_checked=True),
        cliente_nome=order_customer_name,
        cliente_telefone=normalized_customer_phone,
        itens=_build_items_text(items_structured) or "(não informado)",
        items_json=json.dumps(items_structured, ensure_ascii=False),
        endereco=fallback_endereco,
        customer_lat=None,
        customer_lng=None,
        observacao=(payload.notes or payload.order_note or "").strip(),
        tipo_entrega=(payload.delivery_type or "").upper(),
        forma_pagamento=(payload.payment_method or "").upper(),
        customer_id=(customer.id if customer else None),
        customer_name=order_customer_name or (customer.name if customer else None),
        customer_phone=normalized_customer_phone or (customer.phone if customer else None),
        customer_email=(verified_email_account.email_normalized if verified_email_account is not None
                        else (payload.customer_email or "").strip().lower()[:254] or None),
        delivery_address_json=normalized_delivery_address,
        payment_method=(payload.payment_method or "").strip().lower() or None,
        payment_change_for=(payload.payment_change_for or payload.change_for or None),
        order_type=resolved_order_type,
        street=(payload.street or delivery_address.get("street") or "").strip() or None,
        number=(payload.number or delivery_address.get("number") or "").strip() or None,
        complement=(payload.complement or delivery_address.get("complement") or "").strip() or None,
        neighborhood=(payload.neighborhood or delivery_address.get("neighborhood") or delivery_address.get("district") or "").strip() or None,
        city=(payload.city or delivery_address.get("city") or "").strip() or None,
        reference=(payload.reference or delivery_address.get("reference") or "").strip() or None,
        table_number=(payload.table_number or "").strip() or None,
        command_number=(payload.command_number or "").strip() or None,
        change_for=(payload.payment_change_for or payload.change_for or None),
        channel="wazza_mcp" if is_wazza else (
            "own_store" if checkout_policy.enforced else (payload.channel or "public_menu").strip() or None
        ),
        order_note=(payload.order_note or payload.notes or "").strip() or None,
        status="pending",
        subtotal=float(calculated_subtotal_cents) / 100,
        delivery_fee=float(delivery_fee_decimal or 0),
        valor_total=calculated_total_cents,
        total_cents=calculated_total_cents,
        coupon_id=applied_coupon.id if applied_coupon else None,
        discount_amount=Decimal(str(discount_amount_cents / 100)) if discount_amount_cents > 0 else None,
    )

    if not order.tracking_token:
        order.tracking_token = str(uuid.uuid4())
    ensure_order_tracking_token(db, order)
    logger.info("order_tracking_created token_fingerprint=%s", tracking_token_fingerprint(order.tracking_token))
    db.add(order)
    try:
        if validated_state:
            delivery_payload = dict(order.delivery_address_json or {})
            delivery_payload["state"] = validated_state
            if resolved_zip:
                delivery_payload["zip"] = resolved_zip
                delivery_payload["cep"] = resolved_zip
            order.delivery_address_json = delivery_payload

        db.flush()
        if applied_coupon is not None:
            applied_coupon.uses_count = int(applied_coupon.uses_count or 0) + 1
            db.add(CouponRedemption(coupon_id=applied_coupon.id, customer_id=customer.id if customer else None, order_id=order.id))
        order.customer_lat = lat
        order.customer_lng = lng
        order.delivery_lat = lat
        order.delivery_lng = lng
        if lat is not None and lng is not None:
            delivery_payload = dict(order.delivery_address_json or {})
            delivery_payload["coordinates"] = {"lat": lat, "lng": lng}
            if resolved_zip:
                delivery_payload["zip"] = resolved_zip
                delivery_payload["cep"] = resolved_zip
            order.delivery_address_json = delivery_payload

        if order.order_type == "delivery" and order.street and order.number and order.neighborhood and order.city:
            saved_address = {
                "zip": _resolve_delivery_zip(order.delivery_address_json or {}),
                "street": order.street,
                "number": order.number,
                "complement": order.complement,
                "neighborhood": order.neighborhood,
                "city": order.city,
                "state": validated_state,
            }
            if verified_email_account is not None:
                db.refresh(verified_email_account, ["checkout_address"])
                verified_email_account.checkout_address = saved_address

            if customer and (authenticated_customer_id is not None or customer.phone_verified_at is None):
                customer_addresses = db.query(CustomerAddress).filter(CustomerAddress.customer_id == customer.id)
                same_address = customer_addresses.filter_by(**saved_address).first()
                if same_address is None:
                    db.add(CustomerAddress(
                        customer_id=customer.id,
                        cep=saved_address["zip"],
                        district=order.neighborhood,
                        is_default=customer_addresses.first() is None,
                        **saved_address,
                    ))

        reais_por_ponto = resolve_reais_por_ponto(tenant)
        points_earned = 0
        if customer and bool(getattr(tenant, "points_enabled", True)) and feature_allowed(db, tenant.id, "loyalty"):
            points_earned = calculate_order_points(order.total_cents or order.valor_total, reais_por_ponto)
            if points_earned > 0:
                points_row = (
                    db.query(CustomerPoints)
                    .filter(CustomerPoints.tenant_id == tenant.id, CustomerPoints.customer_id == customer.id)
                    .first()
                )
                if points_row is None:
                    points_row = CustomerPoints(
                        tenant_id=tenant.id,
                        customer_id=customer.id,
                        available_points=0,
                        lifetime_points=0,
                    )
                    db.add(points_row)
                    db.flush()
                points_row.available_points = int(points_row.available_points or 0) + points_earned
                points_row.lifetime_points = int(points_row.lifetime_points or 0) + points_earned
                db.add(
                    CustomerPointTransaction(
                        tenant_id=tenant.id,
                        customer_id=customer.id,
                        order_id=order.id,
                        points_delta=points_earned,
                        reason="order_created",
                    )
                )

        create_order_items(db, tenant_id=tenant.id, order_id=order.id, items_structured=items_structured)
        if checkout_policy.enforced or is_wazza:
            # Manual collection is not proof of payment. A finance failure rolls
            # back the order rather than accepting an untracked sale.
            method = payment_method(payload.payment_method)
            method_id = METHODS[method][0]
            create_order_payment(db, order, "cash" if method_id == "money" else method_id,
                                 int(order.total_cents), status="pending")
        else:
            try:
                with db.begin_nested():
                    maybe_create_payment_for_order(db, order, payload.payment_method)
            except Exception:
                logger.exception("order_payment_creation_failed", extra={"order_id": order.id, "tenant_id": tenant.id})
        enqueue_order_created(db, order)
        response = _build_order_response(order, tenant, items_structured, points_earned)
        complete(receipt, order, response)
        if not is_wazza:
            db.commit()
    except IntegrityError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return response


def _build_order_response(order, tenant, items_structured, points_earned):
    response_items = [
        PublicOrderResponseItem(
            item_name=str(entry.get("name", "") or ""),
            quantity=int(entry.get("quantity", 0) or 0),
            modifiers=[
                PublicResolvedModifier(
                    group_name=str(modifier.get("group_name", "") or "").strip(),
                    option_name=str(modifier.get("option_name", modifier.get("name", "")) or "").strip(),
                )
                for modifier in (entry.get("modifiers") or [])
                if str(modifier.get("option_name", modifier.get("name", "")) or "").strip()
            ],
        )
        for entry in items_structured
    ]

    return PublicOrderCreateResponse(
        order_number=_resolve_public_order_number(order),
        daily_order_number=order.daily_order_number,
        points_earned=points_earned,
        customer_id=order.customer_id,
        tracking_token=order.tracking_token,
        status=order.status,
        estimated_time=_resolve_estimated_time_minutes(tenant),
        subtotal=float(order.subtotal or 0),
        delivery_fee=float(order.delivery_fee or 0),
        total=float(order.total_cents or order.valor_total or 0),
        order_type=order.order_type,
        payment_method=order.payment_method,
        street=order.street,
        number=order.number,
        complement=order.complement,
        neighborhood=order.neighborhood,
        city=order.city,
        reference=order.reference,
        items=response_items,
    )


def _get_public_tenant_by_host_payload(request: Request, db: Session) -> PublicStoreResponse:
    host = _resolve_host_from_request(request)
    tenant = getattr(request.state, "tenant", None) or resolve_tenant_from_host(db, host)
    logger.info(
        "%s resolved host=%s tenant_id=%s slug=%s",
        PUBLIC_TENANT_PREFIX,
        host,
        tenant.id,
        tenant.slug,
    )
    return PublicStoreResponse(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.business_name,
        custom_domain=tenant.custom_domain,
        manual_open_status=(getattr(tenant, "manual_open_status", True) if getattr(tenant, "manual_open_status", None) is not None else True),
        estimated_prep_time=getattr(tenant, "estimated_prep_time", None),
        delivery_fee=float(getattr(tenant, "delivery_fee", 0) or 0),
    )


def _get_public_menu_payload(
    request: Request,
    db: Session,
    slug: Optional[str] = None,
) -> PublicMenuResponse:
    if slug:
        tenant = resolve_tenant_from_slug(db, slug)
        logger.info(
            "%s mode=slug slug=%s tenant_id=%s",
            PUBLIC_MENU_PREFIX,
            tenant.slug,
            tenant.id,
        )
    else:
        host = _resolve_host_from_request(request)
        tenant = getattr(request.state, "tenant", None) or resolve_tenant_from_host(db, host)
        logger.info(
            "%s mode=host host=%s tenant_id=%s slug=%s",
            PUBLIC_MENU_PREFIX,
            host,
            tenant.id,
            tenant.slug,
        )

    request.state.service_health = ("menu", tenant.id)
    return _build_menu_payload(db, tenant, _resolve_base_url(request))


async def _create_public_order_payload(
    request: Request,
    payload: PublicOrderPayload,
    db: Session,
    raw_payload: Optional[dict] = None,
) -> dict:
    host = _resolve_host_from_request(request)
    tenant = getattr(request.state, "tenant", None) or await run_in_threadpool(resolve_tenant_from_host, db, host)
    logger.info(
        "%s resolved host=%s tenant_id=%s slug=%s",
        PUBLIC_TENANT_PREFIX,
        host,
        tenant.id,
        tenant.slug,
    )
    request.state.service_health = ("checkout", tenant.id)
    if payload.store_id is not None and payload.store_id != int(tenant.id):
        raise HTTPException(status_code=403, detail="Loja inválida")
    if payload.channel.strip().lower() == "wazza_mcp":
        payload.channel = ""
    item_modifiers_by_index: dict[int, list[PublicSelectedModifier]] = {}
    raw_items = (raw_payload or {}).get("items") if isinstance(raw_payload, dict) else None
    if isinstance(raw_items, list):
        for index, raw_item in enumerate(raw_items):
            if not isinstance(raw_item, dict):
                continue
            raw_modifiers = raw_item.get("selected_modifiers")
            if not isinstance(raw_modifiers, list):
                continue
            normalized_modifiers: list[PublicSelectedModifier] = []
            for raw_modifier in raw_modifiers:
                if not isinstance(raw_modifier, dict):
                    continue
                group_id = raw_modifier.get("group_id")
                option_id = raw_modifier.get("option_id")
                if isinstance(group_id, int) and isinstance(option_id, int):
                    normalized_modifiers.append(PublicSelectedModifier(group_id=group_id, option_id=option_id))
            if normalized_modifiers:
                item_modifiers_by_index[index] = normalized_modifiers

    authenticated_customer_id = None
    verified_email_account = None
    try:
        if is_customer_email_session(request):
            account = await run_in_threadpool(get_verified_email_account, request, db, int(tenant.id))
            if (payload.customer_email.strip().lower() in {"", account.email_normalized}
                and _normalize_phone(payload.customer_phone) in phone_variants(account.phone_normalized)):
                verified_email_account = account
        else:
            verified_customer = await run_in_threadpool(get_verified_customer, request, db, int(tenant.id))
            authenticated_customer_id = int(verified_customer.id)
    except HTTPException:
        pass

    return await _create_order_for_tenant(
        db,
        tenant,
        payload,
        item_modifiers_by_index=item_modifiers_by_index,
        authenticated_customer_id=authenticated_customer_id,
        **({"verified_email_account": verified_email_account} if verified_email_account is not None else {}),
        **({"idempotency_key": request.headers["Idempotency-Key"]} if "Idempotency-Key" in request.headers else {}),
    )


@router.get("/tenant/by-host", response_model=PublicStoreResponse)
def get_public_tenant_by_host(request: Request, db: Session = Depends(get_db)):
    return _get_public_tenant_by_host_payload(request, db)


@router.get("/checkout-policy")
def get_public_checkout_policy(request: Request, response: Response, db: Session = Depends(get_db)):
    tenant = getattr(request.state, "tenant", None) or resolve_tenant_from_host(db, _resolve_host_from_request(request))
    response.headers["Cache-Control"] = "no-store"
    return resolve_checkout_policy(db, int(tenant.id)).public_payload()


@router.get("/menu", response_model=PublicMenuResponse)
def get_public_menu(
    request: Request,
    slug: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    return _get_public_menu_payload(request, db, slug=slug)


@router.post("/orders", response_model=PublicOrderCreateResponse, summary="Create Public Order", operation_id="create_public_order_public_orders_post")
async def create_public_order(
    request: Request,
    payload: PublicOrderPayload,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key", min_length=32, max_length=128),
    db: Session = Depends(get_db),
):
    raw_payload = await request.json()
    return await _create_public_order_payload(request, payload, db, raw_payload=raw_payload)
