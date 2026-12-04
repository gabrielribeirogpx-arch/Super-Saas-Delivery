"""Operations and support for explicitly authorized platform operators."""

import json
import os
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.service_health import service_health
from app.deps import require_admin_user
from app.models.admin_audit_log import AdminAuditLog
from app.models.admin_user import AdminUser
from app.models.billing_event import BillingEvent
from app.models.billing_manual_review import BillingManualReview
from app.models.food99_callback import Food99Callback
from app.models.food99_callback_failure import Food99CallbackFailure
from app.models.food99_test_order import Food99TestOrder
from app.models.ifood_connection import IFoodConnection
from app.models.ifood_event import IFoodEvent
from app.models.ifood_order import IFoodOrder
from app.models.order import Order
from app.models.platform_support_case import PlatformSupportCase
from app.models.platform_support_note import PlatformSupportNote
from app.models.plan import Plan
from app.models.subscription import Subscription, SubscriptionStatus
from app.models.tenant import Tenant
from app.routers.food99_webhooks import process_test_callback
from app.services.food99_orders import Food99Error
from app.services.entitlements import EntitlementService
from app.services.ifood_orders import pilot_connection_status, utc
from app.services import password_recovery as recovery, platform_owner_session


def authenticate_platform_operator(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    token = request.cookies.get(platform_owner_session.COOKIE)
    if token:
        return platform_owner_session.authenticate(request, db, token)
    user = require_admin_user(request, db)
    if platform_owner_session.dedicated_session_required(user):
        raise HTTPException(401, "Entre pelo acesso de super admin da Central de Operações.")
    return user


def require_platform_operator(response: Response, user: AdminUser = Depends(authenticate_platform_operator)):
    operator_ids = os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")
    if not any(str(user.id) == operator_id.strip() for operator_id in operator_ids):
        raise HTTPException(status_code=403, detail="Acesso restrito à equipe do Fomizero")
    response.headers["Cache-Control"] = "private, no-store"
    return user


router = APIRouter(
    prefix="/api/platform/operations",
    tags=["platform-operations"],
    dependencies=[Depends(require_platform_operator)],
)

PAGE_SIZE = 25
STORE_FIELDS = (Tenant.id, Tenant.business_name, Tenant.slug, Tenant.custom_domain, Tenant.is_active)


@router.get("/stores")
def list_stores(
    q: str = Query("", max_length=120),
    after: int = Query(0, ge=0),
    active: bool | None = None,
    plan: str | None = Query(None, max_length=50),
    db: Session = Depends(get_db),
):
    query = select(
        *STORE_FIELDS, Tenant.created_at, Subscription.status.label("subscription_status"),
        Plan.name.label("plan_name"),
    ).outerjoin(Subscription, Subscription.tenant_id == Tenant.id).outerjoin(
        Plan, Plan.id == Subscription.plan_id,
    ).where(Tenant.id > after)
    if active is not None:
        query = query.where(Tenant.is_active.is_(active))
    if plan:
        query = query.where(Plan.code == plan)
    term = q.strip()
    if term:
        owner_matches = (
            select(AdminUser.id)
            .where(
                AdminUser.tenant_id == Tenant.id,
                AdminUser.role == "owner",
                AdminUser.email.icontains(term, autoescape=True),
            )
            .exists()
        )
        query = query.where(or_(
            Tenant.business_name.icontains(term, autoescape=True),
            Tenant.name.icontains(term, autoescape=True),
            Tenant.slug.icontains(term, autoescape=True),
            Tenant.custom_domain.icontains(term, autoescape=True),
            owner_matches,
        ))
    rows = db.execute(query.order_by(Tenant.id).limit(PAGE_SIZE + 1)).mappings().all()
    return {
        "stores": rows[:PAGE_SIZE],
        "next_after": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None,
    }


@router.get("/stores/{store_id}")
def store_detail(
    store_id: int,
    operator: AdminUser = Depends(require_platform_operator),
    users_after: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    store = db.execute(select(*STORE_FIELDS).where(Tenant.id == store_id)).mappings().one_or_none()
    if store is None:
        raise HTTPException(status_code=404, detail="Loja não encontrada")

    users = db.execute(
        select(AdminUser.id, AdminUser.name, AdminUser.email, AdminUser.role, AdminUser.active)
        .where(AdminUser.tenant_id == store_id, AdminUser.id > users_after)
        .order_by(AdminUser.id)
        .limit(PAGE_SIZE + 1)
    ).mappings().all()
    subscription = db.execute(
        select(Plan.name.label("plan_name"), Subscription.status, Subscription.current_period_end, Subscription.trial_end)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == store_id)
    ).mappings().one_or_none()
    pilot = pilot_connection_status(store_id)
    if pilot is not None:
        ifood = {"environment": "test", "connection_status": pilot[0], "merchant_name": None}
    else:
        merchant_name = db.scalar(
            select(IFoodConnection.merchant_name).where(IFoodConnection.tenant_id == store_id)
        )
        ifood = None
        if merchant_name is not None:
            ifood = {
                "environment": "production",
                "connection_status": "registered",
                "merchant_name": merchant_name,
            }
    return {
        "store": store,
        "service_health": service_health.snapshot(store_id),
        "can_request_recovery": can_request_recovery(operator.id),
        "users": users[:PAGE_SIZE],
        "next_users_after": users[PAGE_SIZE - 1]["id"] if len(users) > PAGE_SIZE else None,
        "subscription": subscription,
        "ifood": ifood,
    }


@router.get("/stores/{store_id}/order-diagnostic")
def diagnose_order(
    store_id: int,
    source: Literal["fomizero", "ifood", "99food"],
    reference: str = Query(min_length=1, max_length=64),
    db: Session = Depends(get_db),
):
    reference = reference.strip().removeprefix("#")
    if source == "fomizero":
        if not reference.isascii() or not reference.isdecimal() or len(reference) > 10 or int(reference) > 2147483647:
            raise HTTPException(status_code=422, detail="Informe o ID numérico do pedido")
        order = db.execute(
            select(Order.status, Order.created_at, Order.ready_at, Order.start_delivery_at)
            .where(Order.tenant_id == store_id, Order.id == int(reference))
        ).one_or_none()
        if order is not None:
            return {"status": order.status, "events": order_milestones(
                ("Pedido registrado", order.created_at),
                ("Marcado como pronto", order.ready_at),
                ("Entrega iniciada", order.start_delivery_at),
            )}
    elif source == "ifood":
        try:
            order_id = str(UUID(reference))
        except ValueError:
            raise HTTPException(status_code=422, detail="Informe o ID completo do pedido iFood") from None
        order = db.execute(
            select(IFoodOrder.created_at, IFoodOrder.imported_at)
            .where(IFoodOrder.tenant_id == store_id, IFoodOrder.order_id == order_id)
        ).one_or_none()
        rows = db.execute(
            select(IFoodEvent.code, IFoodEvent.received_at)
            .where(IFoodEvent.tenant_id == store_id, IFoodEvent.order_id == order_id)
            .order_by(IFoodEvent.received_at.desc(), IFoodEvent.event_id.desc())
            .limit(PAGE_SIZE + 1)
        ).all()
        if order is not None or rows:
            milestones = order_milestones(
                ("Pedido importado pelo Fomizero", order.imported_at),
            ) if order is not None else []
            return {
                "status": None,
                "events": order_milestones(*((f"Evento iFood: {row.code}", row.received_at) for row in rows[:PAGE_SIZE])) + milestones,
                "truncated": len(rows) > PAGE_SIZE,
            }
    else:
        if not reference.isascii() or not reference.isdecimal() or len(reference) > 19:
            raise HTTPException(status_code=422, detail="Informe o ID numérico do pedido 99Food")
        card = db.scalar(
            select(Food99TestOrder.card)
            .where(Food99TestOrder.tenant_id == store_id, Food99TestOrder.order_id == reference)
        )
        if card is not None:
            return {
                "status": card.get("status"),
                "events": order_milestones(("Pedido de teste registrado", card.get("created_at"))),
            }
        failure = db.execute(
            select(Food99CallbackFailure.event_type, Food99CallbackFailure.reason, Food99CallbackFailure.failed_at)
            .where(Food99CallbackFailure.tenant_id == store_id, Food99CallbackFailure.order_id == reference)
            .order_by(Food99CallbackFailure.failed_at.desc(), Food99CallbackFailure.body_digest.desc())
            .limit(1)
        ).one_or_none()
        if failure is not None:
            return {
                "status": None,
                "events": order_milestones((f"Falha no processamento de {failure.event_type}", failure.failed_at)),
                "food99_failure_reason": failure.reason,
            }
    raise HTTPException(status_code=404, detail="Pedido ou evento não encontrado nesta loja")


def order_milestones(*entries):
    return [{"label": label, "at": timestamp} for label, timestamp in entries if timestamp is not None]


class SupportNoteCreate(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


@router.get("/stores/{store_id}/support-notes")
def list_support_notes(
    store_id: int,
    before: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    query = select(
        PlatformSupportNote.id,
        PlatformSupportNote.operator_name,
        PlatformSupportNote.note,
        PlatformSupportNote.created_at,
    ).where(PlatformSupportNote.tenant_id == store_id)
    if before is not None:
        query = query.where(PlatformSupportNote.id < before)
    rows = db.execute(query.order_by(PlatformSupportNote.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {"notes": rows[:PAGE_SIZE], "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}


def can_write_support(user: AdminUser) -> bool:
    writers = os.getenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "").split(",")
    return any(str(user.id) == writer.strip() for writer in writers)


def require_support_writer(user: AdminUser):
    if not can_write_support(user):
        raise HTTPException(status_code=403, detail="Sua conta pode consultar o histórico. A permissão de registro ainda precisa ser liberada.")


@router.post("/stores/{store_id}/support-notes", status_code=201)
def create_support_note(
    store_id: int,
    payload: SupportNoteCreate,
    x_platform_support: Literal["1"] = Header(),
    user: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    require_support_writer(user)
    note = payload.note.strip()
    if not note:
        raise HTTPException(status_code=422, detail="Escreva uma nota de atendimento")
    if db.scalar(select(Tenant.id).where(Tenant.id == store_id)) is None:
        raise HTTPException(status_code=404, detail="Loja não encontrada")

    record = PlatformSupportNote(tenant_id=store_id, operator_id=user.id, operator_name=user.name, note=note)
    db.add(record)
    db.flush()
    note_id = record.id
    db.commit()
    return {"id": note_id}


def can_request_recovery(operator_id: int) -> bool:
    permitted = os.getenv("FOMIZERO_PLATFORM_RECOVERY_OPERATOR_IDS", "").split(",")
    return any(str(operator_id) == entry.strip() for entry in permitted)


@router.post("/stores/{store_id}/users/{user_id}/recovery")
def request_support_recovery(
    request: Request,
    store_id: int,
    user_id: int,
    x_platform_support: Literal["1"] = Header(),
    operator: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    if not can_request_recovery(operator.id):
        raise HTTPException(status_code=403, detail="Sua conta não pode solicitar recuperação de acesso.")
    platform_owner_session.require_recent_confirmation(request, operator)

    target = db.execute(
        select(Tenant, AdminUser)
        .join(AdminUser, AdminUser.tenant_id == Tenant.id)
        .where(Tenant.id == store_id, Tenant.is_active.is_(True), AdminUser.id == user_id, AdminUser.active.is_(True))
    ).one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Usuário ativo não encontrado nesta loja.")

    tenant, user = target
    operator_id, operator_name = operator.id, operator.name
    audience = "driver" if user.role.lower() in {"driver", "delivery"} else "admin"
    try:
        recovery.ready()
        delivery = recovery.send_recovery_for_user(db, tenant, user, audience)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        delivery = "unavailable"
    messages = {
        "accepted": "provedor aceitou o e-mail",
        "cooldown": "solicitação recente; aguarde um minuto",
        "unavailable": "serviço indisponível",
    }
    outcome = messages.get(delivery, "falha no envio")
    db.add(PlatformSupportNote(
        tenant_id=store_id,
        operator_id=operator_id,
        operator_name=operator_name,
        note=f"Recuperação de acesso para o usuário #{user_id}: {outcome}.",
    ))
    db.commit()
    return {"delivery": delivery}


@router.get("/stores/{store_id}/integration-health")
def integration_health(
    store_id: int,
    operator: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    slug = db.scalar(select(Tenant.slug).where(Tenant.id == store_id))
    if slug is None:
        raise HTTPException(status_code=404, detail="Loja não encontrada")

    pilot = pilot_connection_status(store_id)
    if pilot is not None:
        ifood_status, merchant_id = pilot
        ifood_environment = "test"
    else:
        connection = db.execute(
            select(IFoodConnection.merchant_id, IFoodConnection.expires_at)
            .where(IFoodConnection.tenant_id == store_id)
        ).one_or_none()
        merchant_id = connection.merchant_id if connection else None
        ifood_environment = "production" if connection else None
        ifood_status = "unlinked"
        if connection:
            ifood_status = (
                "production_token_expired" if utc(connection.expires_at) <= datetime.now(timezone.utc)
                else "registered"
            )

    ifood_events = select(IFoodEvent.code.label("code"), IFoodEvent.received_at).where(
        IFoodEvent.tenant_id == store_id
    )
    if merchant_id:
        ifood_events = ifood_events.where(IFoodEvent.merchant_id == merchant_id)
    ifood_events = ifood_events.order_by(IFoodEvent.received_at.desc(), IFoodEvent.event_id.desc())
    ifood_event = db.execute(ifood_events.limit(1)).mappings().first()
    ifood_failure = db.execute(ifood_events.where(IFoodEvent.code.in_(
        ("REQUEST_DRIVER_FAILED", "CANCELLATION_REQUEST_FAILED")
    )).limit(1)).mappings().first()

    food99_status = "unlinked"
    food99_event = None
    food99_failure = None
    food99_mapped = slug == os.getenv("FOOD99_TEST_TENANT_SLUG")
    if food99_mapped:
        app_id = os.getenv("FOOD99_TEST_APP_ID")
        app_shop_id = os.getenv("FOOD99_TEST_APP_SHOP_ID")
        food99_status = "configuration_required"
        if app_id and app_shop_id and os.getenv("FOOD99_TEST_SHOP_ID") and os.getenv("FOOD99_TEST_APP_SECRET"):
            food99_status = "configured"
        if app_id and app_shop_id:
            food99_event = db.execute(
                select(Food99Callback.event_type.label("code"), Food99Callback.received_at)
                .where(Food99Callback.app_id == app_id, Food99Callback.app_shop_id == app_shop_id)
                .order_by(Food99Callback.received_at.desc(), Food99Callback.body_digest.desc())
                .limit(1)
            ).mappings().first()

            failure = Food99CallbackFailure
            food99_failure = db.execute(
                select(failure.body_digest, failure.event_type, failure.order_id, failure.reason, failure.failed_at)
                .where(failure.tenant_id == store_id, failure.app_id == app_id, failure.app_shop_id == app_shop_id)
                .order_by(failure.failed_at.desc(), failure.body_digest.desc())
                .limit(1)
            ).mappings().first()

    if food99_failure is not None:
        food99_failure = dict(food99_failure)
        digest = food99_failure.pop("body_digest")
        if food99_status == "configured" and can_retry_food99(operator.id) and eligible_food99_failure(food99_failure):
            if db.get(Food99Callback, digest) is None and db.get(Food99TestOrder, (store_id, food99_failure["order_id"])) is None:
                food99_failure["retry_id"] = digest

    return {
        "ifood": {
            "status": ifood_status,
            "environment": ifood_environment,
            "last_event": ifood_event,
            "last_failure": ifood_failure,
        },
        "food99": {
            "status": food99_status,
            "environment": "test" if food99_mapped else None,
            "last_event": food99_event,
            "last_failure": food99_failure,
        },
    }


@router.get("/stores/{store_id}/billing-support")
def billing_support(
    store_id: int,
    events_before: int | None = Query(None, ge=1, le=2147483647),
    history_before: int | None = Query(None, ge=1, le=2147483647),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, store_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Loja não encontrada")

    subscription = db.execute(select(
        Subscription.status, Subscription.provider, Plan.name.label("plan_name"),
        Subscription.current_period_start, Subscription.current_period_end,
        Subscription.trial_end, Subscription.grace_until,
    ).join(Plan, Plan.id == Subscription.plan_id).where(Subscription.tenant_id == store_id)).mappings().one_or_none()

    managed = bool(subscription and subscription["provider"] in {"hotmart", "stripe"})
    access_reason = "not_managed"
    if not tenant.is_active:
        access_reason = "store_inactive"
    elif managed:
        # Use the same feature evaluation as the operational access summary.
        access_reason = EntitlementService(db).evaluate(store_id, "orders_monthly").reason

    event_query = select(
        BillingEvent.id, BillingEvent.provider, BillingEvent.environment, BillingEvent.event_type,
        BillingEvent.received_at, BillingEvent.processed_at, BillingEvent.processing_status,
        BillingEvent.verification_status, BillingEvent.error_code, BillingEvent.verification_error_code,
        BillingManualReview.decision,
    ).outerjoin(
        BillingManualReview, BillingManualReview.billing_event_id == BillingEvent.id,
    ).where(BillingEvent.tenant_id == store_id)
    if events_before is not None:
        event_query = event_query.where(BillingEvent.id < events_before)
    events = db.execute(event_query.order_by(BillingEvent.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()

    history_query = select(
        AdminAuditLog.id, AdminAuditLog.action, AdminAuditLog.created_at,
        AdminAuditLog.actor_type, AdminAuditLog.meta_json,
    ).where(
        AdminAuditLog.tenant_id == store_id,
        AdminAuditLog.entity_type == "subscription",
        AdminAuditLog.action.startswith("subscription.", autoescape=True),
    )
    if history_before is not None:
        history_query = history_query.where(AdminAuditLog.id < history_before)
    history = db.execute(history_query.order_by(AdminAuditLog.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()

    return {
        "subscription": subscription,
        "access_reason": access_reason,
        "events": events[:PAGE_SIZE],
        "history": [billing_support_transition(row) for row in history[:PAGE_SIZE]],
        "next_events_before": events[PAGE_SIZE - 1]["id"] if len(events) > PAGE_SIZE else None,
        "next_history_before": history[PAGE_SIZE - 1]["id"] if len(history) > PAGE_SIZE else None,
    }


def billing_support_transition(row):
    try:
        meta = json.loads(row["meta_json"] or "{}")
    except (ValueError, RecursionError):
        meta = {}
    if not isinstance(meta, dict):
        meta = {}

    result = {key: row[key] for key in ("id", "action", "created_at", "actor_type")}
    for field in ("before", "after"):
        snapshot = meta.get(field)
        status = snapshot.get("status") if isinstance(snapshot, dict) else None
        result[f"{field}_status"] = status if isinstance(status, str) and status in SubscriptionStatus._value2member_map_ else None
    correlation = meta.get("correlation_id")
    if (
        meta.get("origin") in ("hotmart", "kiwify_manual_review", "kiwify_secondary_verification")
        and isinstance(correlation, str) and correlation.isascii() and correlation.isdecimal()
        and len(correlation) <= 10 and 0 < int(correlation) <= 2147483647
    ):
        result["billing_event_id"] = int(correlation)
    return result


def can_retry_food99(operator_id: int) -> bool:
    return str(operator_id) in {
        entry.strip() for entry in os.getenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", "").split(",")
    }


def eligible_food99_failure(failure) -> bool:
    return (
        failure["event_type"] == "orderNew"
        and failure["reason"] == "order_lookup_failed"
        and bool(failure["order_id"])
    )


@router.post("/stores/{store_id}/food99-failures/{digest}/retry")
def retry_food99_failure(
    store_id: int,
    digest: str,
    x_platform_support: Literal["1"] = Header(),
    operator: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    if not can_retry_food99(operator.id):
        raise HTTPException(403, "Sua conta não pode reprocessar eventos da 99Food.")

    tenant = db.get(Tenant, store_id)
    if tenant is None or not tenant.is_active or tenant.slug != os.getenv("FOOD99_TEST_TENANT_SLUG"):
        raise HTTPException(404, "Loja de teste da 99Food não encontrada.")
    failure = db.execute(select(Food99CallbackFailure).where(
        Food99CallbackFailure.body_digest == digest,
        Food99CallbackFailure.tenant_id == store_id,
        Food99CallbackFailure.app_id == os.getenv("FOOD99_TEST_APP_ID"),
        Food99CallbackFailure.app_shop_id == os.getenv("FOOD99_TEST_APP_SHOP_ID"),
    ).with_for_update()).scalar_one_or_none()
    if failure is None:
        raise HTTPException(404, "Falha não encontrada nesta loja.")
    order_id = failure.order_id
    if not eligible_food99_failure({
        "event_type": failure.event_type, "reason": failure.reason, "order_id": order_id,
    }):
        raise HTTPException(409, "Esta falha não pode ser reprocessada.")

    secret = os.getenv("FOOD99_TEST_APP_SECRET")
    if not secret or not os.getenv("FOOD99_TEST_SHOP_ID"):
        raise HTTPException(409, "Configuração da 99Food incompleta.")
    operator_id, operator_name = operator.id, operator.name
    receipt = Food99Callback(
        body_digest=failure.body_digest, app_id=failure.app_id, app_shop_id=failure.app_shop_id,
        event_type=failure.event_type, event_timestamp=failure.event_timestamp,
    )
    try:
        outcome = process_test_callback(db, receipt, {"order_id": order_id}, secret)
    except Food99Error:
        db.rollback()
        outcome = "failed"

    labels = {
        "recovered": "pedido recuperado",
        "already_processed": "pedido ou evento já processado",
        "order_closed": "pedido encerrado na 99Food",
        "failed": "a consulta ou importação ainda falhou",
    }
    db.add(PlatformSupportNote(
        tenant_id=store_id,
        operator_id=operator_id,
        operator_name=operator_name,
        note=f"Reprocessamento 99Food do pedido {order_id}: {labels[outcome]}.",
    ))
    db.commit()
    return {"outcome": outcome}

def food99_pending_conditions(slug: str, app_id: str, shop_id: str):
    failure = Food99CallbackFailure
    acknowledged = select(Food99Callback.body_digest).where(
        Food99Callback.body_digest == failure.body_digest,
    ).exists()
    imported = select(Food99TestOrder.order_id).where(
        Food99TestOrder.tenant_id == failure.tenant_id,
        Food99TestOrder.order_id == failure.order_id,
    ).exists()
    return (
        Tenant.slug == slug, failure.app_id == app_id, failure.app_shop_id == shop_id,
        ~acknowledged, or_(failure.event_type != "orderNew", ~imported),
    )


@router.get("/food99-pending")
def list_food99_pending(
    store_id: int | None = Query(None, ge=1, le=2147483647),
    before_at: datetime | None = None,
    before_id: str | None = Query(None, pattern=r"^[0-9a-f]{64}$"),
    operator: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    if (before_at is None) != (before_id is None):
        raise HTTPException(422, "Cursor incompleto")
    slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    app_id = os.getenv("FOOD99_TEST_APP_ID")
    shop_id = os.getenv("FOOD99_TEST_APP_SHOP_ID")
    if not slug or not app_id or not shop_id:
        return {"failures": [], "next_cursor": None}

    failure = Food99CallbackFailure
    query = select(
        failure.body_digest, failure.tenant_id, Tenant.business_name.label("store_name"),
        Tenant.is_active.label("store_active"), PlatformSupportCase.id.label("case_id"),
        failure.event_type, failure.order_id, failure.reason, failure.failed_at,
    ).join(Tenant, Tenant.id == failure.tenant_id).outerjoin(
        PlatformSupportCase, and_(
            PlatformSupportCase.food99_failure_digest == failure.body_digest,
            PlatformSupportCase.tenant_id == failure.tenant_id,
        ),
    ).where(
        *food99_pending_conditions(slug, app_id, shop_id),
    )
    if store_id is not None:
        query = query.where(failure.tenant_id == store_id)
    if before_at is not None:
        query = query.where(or_(
            failure.failed_at < before_at,
            and_(failure.failed_at == before_at, failure.body_digest < before_id),
        ))
    rows = db.execute(
        query.order_by(failure.failed_at.desc(), failure.body_digest.desc()).limit(PAGE_SIZE + 1)
    ).mappings().all()
    page = rows[:PAGE_SIZE]
    retry_available = (
        can_retry_food99(operator.id)
        and bool(os.getenv("FOOD99_TEST_APP_SECRET"))
        and bool(os.getenv("FOOD99_TEST_SHOP_ID"))
    )
    can_open_case = can_write_support(operator)
    failures = []
    for row in page:
        item = dict(row)
        digest = item.pop("body_digest")
        active = item.pop("store_active")
        if retry_available and active and eligible_food99_failure(item):
            item["retry_id"] = digest
        if can_open_case and item["case_id"] is None:
            item["escalation_id"] = digest
        failures.append(item)
    return {
        "failures": failures,
        "next_cursor": (
            {"at": page[-1]["failed_at"], "id": page[-1]["body_digest"]}
            if len(rows) > PAGE_SIZE else None
        ),
    }
