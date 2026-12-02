from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models.platform_support_case import PlatformSupportCase as Case
from app.models.platform_support_case import PlatformSupportCaseEvent as Event


def timing_columns():
    events = select(Event.created_at).where(Event.case_id == Case.id).order_by(Event.id).correlate(Case)
    first_public_reply = events.where(Event.visibility == "support").limit(1).scalar_subquery()
    first_internal_update = events.offset(1).limit(1).scalar_subquery()
    first_resolution = events.where(Event.status == "resolved").limit(1).scalar_subquery()
    return (
        case((Case.merchant_visible.is_(True), first_public_reply), else_=first_internal_update)
        .label("first_response_at"),
        first_resolution.label("first_resolution_at"),
    )


def case_timing(db: Session, case: Case):
    timing = db.execute(select(*timing_columns()).select_from(Case).where(Case.id == case.id)).mappings().one()
    return {"created_at": case.created_at, **timing}
