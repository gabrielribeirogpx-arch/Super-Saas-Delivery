"""Read-only Super Admin aggregates; no provider calls or restaurant sales."""

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.service_health import service_health
from app.services.menu_health_probe import probe_snapshot
from app.models.admin_user import AdminUser
from app.models.admin_audit_log import AdminAuditLog
from app.models.billing_event import BillingEvent, BillingEventStatus, BillingVerificationStatus
from app.models.food99_callback_failure import Food99CallbackFailure
from app.models.plan import Plan
from app.models.platform_support_case import PlatformSupportCase
from app.models.subscription import Subscription, SubscriptionStatus as Status
from app.models.tenant import Tenant
from app.routers.platform_operations import PAGE_SIZE, food99_pending_conditions, require_platform_operator

router = APIRouter(prefix="/api/platform/operations", dependencies=[Depends(require_platform_operator)])
SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def month_offset(date, offset):
    year, month = divmod(date.year * 12 + date.month - 1 + offset, 12)
    return datetime(year, month + 1, 1, tzinfo=SAO_PAULO).astimezone(timezone.utc)


def commercial_conditions(now):
    active = and_(
        Subscription.status == Status.ACTIVE,
        or_(Subscription.current_period_start.is_(None), Subscription.current_period_start <= now),
        or_(Subscription.current_period_end.is_(None), Subscription.current_period_end > now),
        Plan.active.is_(True),
    )
    trial = and_(
        Subscription.status == Status.TRIALING,
        Plan.active.is_(True),
        or_(Subscription.current_period_start.is_(None), Subscription.current_period_start <= now),
        or_(Subscription.trial_end.is_(None), Subscription.trial_end > now),
        or_(Subscription.current_period_end.is_(None), Subscription.current_period_end > now),
    )
    return active, trial


SUBSCRIPTION_ACTIVITY_ACTIONS = (
    "subscription.activated", "subscription.renewed", "subscription.plan_changed", "subscription.canceled",
)


def _recent_subscription_activity(db: Session):
    audit = AdminAuditLog
    # Audits also record internal and sandbox transitions. Require a matching
    # verified production receipt before presenting one as customer activity.
    rows = db.execute(select(
        audit.action, audit.created_at, audit.tenant_id, audit.entity_id, audit.meta_json, Tenant.business_name,
    ).join(Tenant, Tenant.id == audit.tenant_id).where(
        audit.entity_type == "subscription", audit.entity_id.is_not(None), audit.created_at.is_not(None),
        audit.action.in_(SUBSCRIPTION_ACTIVITY_ACTIONS),
    ).order_by(audit.created_at.desc(), audit.id.desc()).limit(100)).all()

    candidates = []
    numeric_keys = set()
    stripe_keys = set()
    for row in rows:
        try:
            meta = json.loads(row.meta_json or "{}")
        except (ValueError, RecursionError):
            continue
        if not isinstance(meta, dict):
            continue
        origin, correlation = meta.get("origin"), meta.get("correlation_id")
        if not isinstance(correlation, str) or not correlation or len(correlation) > 255:
            continue
        if origin == "stripe":
            key = ("stripe", correlation, row.tenant_id, row.entity_id)
            stripe_keys.add(key[1:])
        elif origin in ("hotmart", "kiwify_manual_review", "kiwify_secondary_verification"):
            if not (correlation.isascii() and correlation.isdecimal() and len(correlation) <= 10):
                continue
            event_id = int(correlation)
            if not 0 < event_id <= 2147483647:
                continue
            provider = "hotmart" if origin == "hotmart" else "kiwify"
            key = (provider, event_id, row.tenant_id, row.entity_id)
            numeric_keys.add(key)
        else:
            continue
        candidates.append((row, key))

    if not candidates:
        return []
    event = BillingEvent
    conditions = []
    if numeric_keys:
        conditions.append(tuple_(event.provider, event.id, event.tenant_id, event.subscription_id).in_(numeric_keys))
    if stripe_keys:
        conditions.append(and_(
            event.provider == "stripe",
            tuple_(event.provider_event_id, event.tenant_id, event.subscription_id).in_(stripe_keys),
        ))
    receipts = db.execute(select(
        event.provider, event.id, event.provider_event_id, event.tenant_id, event.subscription_id,
    ).where(
        event.environment == "production", event.processing_status == BillingEventStatus.PROCESSED,
        event.verification_status == BillingVerificationStatus.VERIFIED, or_(*conditions),
    ))
    verified = {
        (row.provider, row.provider_event_id if row.provider == "stripe" else row.id, row.tenant_id, row.subscription_id)
        for row in receipts
    }
    return [
        {"kind": row.action, "title": row.business_name, "at": row.created_at, "store_id": row.tenant_id}
        for row, key in candidates if key in verified
    ][:5]


@router.get("/overview")
def overview(operator: AdminUser = Depends(require_platform_operator), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    month = month_offset(now.astimezone(SAO_PAULO), 0)
    active, trial = commercial_conditions(now)
    past_due = Subscription.status == Status.PAST_DUE
    stores = db.execute(select(
        func.count(Tenant.id).label("total"),
        func.count(Tenant.id).filter(Tenant.is_active.is_(True)).label("active"),
        func.count(Tenant.id).filter(Tenant.is_active.is_(False)).label("inactive"),
        func.count(Tenant.id).filter(Tenant.created_at >= month).label("new_this_month"),
    )).mappings().one()
    subscriptions = db.execute(select(
        func.count(Subscription.id).filter(active).label("active"),
        func.count(Subscription.id).filter(trial, Tenant.is_active.is_(True)).label("trial"),
        func.count(Subscription.id).filter(past_due).label("past_due"),
        func.count(Subscription.id).filter(
            trial, Tenant.is_active.is_(True),
            or_(Subscription.trial_end <= now + timedelta(days=7),
                Subscription.current_period_end <= now + timedelta(days=7)),
        ).label("trial_ending"),
    ).select_from(Subscription).join(Plan, Plan.id == Subscription.plan_id)
     .join(Tenant, Tenant.id == Subscription.tenant_id)).mappings().one()
    cancel_query = select(func.count(AdminAuditLog.id)).where(
        AdminAuditLog.entity_type == "subscription",
        AdminAuditLog.action == "subscription.canceled",
        AdminAuditLog.created_at >= month.replace(tzinfo=None),
        AdminAuditLog.created_at <= now.replace(tzinfo=None),
    )
    cancellations = db.scalar(cancel_query)
    support = dict(db.execute(select(PlatformSupportCase.status, func.count(PlatformSupportCase.id))
                              .where(PlatformSupportCase.created_at >= month)
                              .group_by(PlatformSupportCase.status)).all())
    open_cases = db.scalar(select(func.count(PlatformSupportCase.id)).where(PlatformSupportCase.status != "resolved"))

    starts = [month_offset(now.astimezone(SAO_PAULO), offset) for offset in range(-11, 2)]
    bucket = case(*[(Tenant.created_at < end, index) for index, end in enumerate(starts[1:])])
    counts = dict(db.execute(select(bucket, func.count(Tenant.id))
                             .where(Tenant.created_at >= starts[0], Tenant.created_at <= now)
                             .group_by(bucket)).all())
    registrations = [
        {"month": start.astimezone(SAO_PAULO).strftime("%Y-%m"), "count": counts.get(index, 0)}
        for index, start in enumerate(starts[:-1])
    ]

    pending = 0
    slug, app_id, shop_id = (os.getenv(f"FOOD99_TEST_{field}") for field in ("TENANT_SLUG", "APP_ID", "APP_SHOP_ID"))
    if slug and app_id and shop_id:
        failure = Food99CallbackFailure
        pending = db.scalar(select(func.count()).select_from(failure).join(
            Tenant, Tenant.id == failure.tenant_id,
        ).where(*food99_pending_conditions(slug, app_id, shop_id)))

    activities = []
    for row in db.execute(select(Tenant.id, Tenant.business_name, Tenant.created_at)
                          .where(Tenant.created_at.is_not(None)).order_by(Tenant.created_at.desc(), Tenant.id.desc()).limit(5)):
        activities.append({"kind": "store", "title": row.business_name, "at": row.created_at, "store_id": row.id})
    for row in db.execute(select(PlatformSupportCase.id,
                                 PlatformSupportCase.created_at, PlatformSupportCase.tenant_id)
                          .order_by(PlatformSupportCase.created_at.desc(), PlatformSupportCase.id.desc()).limit(5)):
        activities.append({"kind": "case", "title": f"Chamado #{row.id}", "at": row.created_at, "store_id": row.tenant_id})
    activities.extend(_recent_subscription_activity(db))
    activities.sort(key=lambda item: item["at"].replace(tzinfo=timezone.utc)
                    if item["at"].tzinfo is None else item["at"], reverse=True)
    denominator = subscriptions["active"] + subscriptions["past_due"]
    return {
        "operator": {"name": operator.name, "role": "Operador da plataforma"},
        "service_health": service_health.snapshot(),
        "menu_probe": probe_snapshot(),
        "checked_at": now, "stores": stores, "subscriptions": subscriptions,
        "delinquency_rate": subscriptions["past_due"] / denominator if denominator else None,
        "cancellations": cancellations, "support": support, "open_cases": open_cases,
        "pending_food99": pending, "registrations": registrations, "activities": activities[:5],
    }


@router.get("/commercial")
def commercial(
    before: int | None = Query(None, ge=1, le=2147483647),
    status: Literal["active", "trialing", "past_due", "canceled", "inactive", "expired", "trial_ending"] | None = None,
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    query = select(
        Subscription.id, Subscription.tenant_id, Tenant.business_name.label("store_name"),
        Subscription.status, Plan.name.label("plan_name"), Subscription.provider,
        Subscription.current_period_end, Subscription.trial_end,
    ).join(Tenant, Tenant.id == Subscription.tenant_id).join(Plan, Plan.id == Subscription.plan_id)
    if status == "active":
        query = query.where(commercial_conditions(now)[0])
    elif status in {"trialing", "trial_ending"}:
        query = query.where(commercial_conditions(now)[1], Tenant.is_active.is_(True))
        if status == "trial_ending":
            query = query.where(or_(
                Subscription.trial_end <= now + timedelta(days=7),
                Subscription.current_period_end <= now + timedelta(days=7),
            ))
    elif status:
        query = query.where(Subscription.status == Status(status))
    if before is not None:
        query = query.where(Subscription.id < before)
    rows = db.execute(query.order_by(Subscription.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    plans = db.execute(select(Plan.name, Plan.code, Plan.active).order_by(Plan.name, Plan.id)).mappings().all()
    return {"subscriptions": rows[:PAGE_SIZE], "plans": plans,
            "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}


@router.get("/billing-events")
def billing_events(before: int | None = Query(None, ge=1, le=2147483647), db: Session = Depends(get_db)):
    query = select(
        BillingEvent.id, BillingEvent.tenant_id, Tenant.business_name.label("store_name"),
        BillingEvent.provider, BillingEvent.event_type, BillingEvent.received_at,
        BillingEvent.processing_status, BillingEvent.verification_status,
    ).outerjoin(Tenant, Tenant.id == BillingEvent.tenant_id).where(BillingEvent.environment == "production")
    if before is not None:
        query = query.where(BillingEvent.id < before)
    rows = db.execute(query.order_by(BillingEvent.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {"events": rows[:PAGE_SIZE], "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}


@router.get("/team")
def team(db: Session = Depends(get_db)):
    permissions = {
        "support": os.getenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", ""),
        "recovery": os.getenv("FOMIZERO_PLATFORM_RECOVERY_OPERATOR_IDS", ""),
        "food99_retry": os.getenv("FOMIZERO_PLATFORM_FOOD99_RETRY_OPERATOR_IDS", ""),
    }
    configured = {key: {entry.strip() for entry in value.split(",")} for key, value in permissions.items()}
    operators = os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")
    ids = {int(value) for raw in operators if (value := raw.strip()).isascii()
           and value.isdecimal() and len(value) <= 10 and 0 < int(value) <= 2147483647 and str(int(value)) == value}
    users = db.execute(select(AdminUser.id, AdminUser.name, AdminUser.active)
                       .where(AdminUser.id.in_(ids)).order_by(AdminUser.name, AdminUser.id)).mappings().all()
    return {"operators": [{**user, "permissions": [name for name, configured_ids in configured.items()
                                                     if str(user["id"]) in configured_ids]} for user in users]}
