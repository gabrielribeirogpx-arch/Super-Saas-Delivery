"""Read-only operations for explicitly authorized platform operators."""

import os

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.models.ifood_connection import IFoodConnection
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.models.tenant import Tenant
from app.services.ifood_orders import pilot_connection_status


def require_platform_operator(response: Response, user: AdminUser = Depends(require_admin_user)):
    operator_ids = os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")
    if not any(str(user.id) == operator_id.strip() for operator_id in operator_ids):
        raise HTTPException(status_code=403, detail="Acesso restrito à equipe do Fomizero")
    response.headers["Cache-Control"] = "private, no-store"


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
    db: Session = Depends(get_db),
):
    query = select(*STORE_FIELDS).where(Tenant.id > after)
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
        "users": users[:PAGE_SIZE],
        "next_users_after": users[PAGE_SIZE - 1]["id"] if len(users) > PAGE_SIZE else None,
        "subscription": subscription,
        "ifood": ifood,
    }
