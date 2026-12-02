import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, case as sql_case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import get_db
from app.services.support_timing import case_timing, timing_columns
from app.models.admin_user import AdminUser
from app.models.platform_team import PlatformTeamMember
from app.models.platform_support_case import PlatformSupportCase, PlatformSupportCaseEvent
from app.models.food99_callback import Food99Callback
from app.models.food99_callback_failure import Food99CallbackFailure
from app.models.food99_test_order import Food99TestOrder
from app.models.tenant import Tenant
from app.routers.platform_operations import PAGE_SIZE, can_write_support, require_platform_operator, require_support_writer

router = APIRouter(prefix="/api/platform/operations", dependencies=[Depends(require_platform_operator)])
Case = PlatformSupportCase
Event = PlatformSupportCaseEvent
Status = Literal["open", "in_progress", "waiting_customer", "waiting_partner", "resolved"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


@dataclass(frozen=True)
class SupportActor:
    id: int
    name: str


class CaseCreate(BaseModel):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    note: Note
    order_reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None


class CaseUpdate(BaseModel):
    status: Status
    assignee_id: int | None
    version: int = Field(ge=1)
    note: Note


def case_writer(
    x_platform_support: Literal["1"] = Header(),
    user: AdminUser = Depends(require_platform_operator),
):
    require_support_writer(user)
    return user


def support_waiting_since():
    last_reply = select(func.max(Event.id)).where(
        Event.case_id == Case.id, Event.visibility == "support",
    ).correlate(Case).scalar_subquery()
    first_pending = select(Event.created_at).where(
        Event.case_id == Case.id, Event.visibility == "merchant",
        Event.id > func.coalesce(last_reply, 0),
    ).order_by(Event.id).limit(1).correlate(Case).scalar_subquery()
    return sql_case(
        (and_(Case.merchant_visible.is_(True), Case.status.in_(("open", "in_progress"))), first_pending),
        (and_(Case.merchant_visible.is_(False), Case.status == "open"), Case.created_at),
    )


@router.get("/support-cases")
def list_cases(
    store_id: int | None = Query(None, ge=1),
    status: Status | None = None,
    before: int | None = Query(None, ge=1),
    before_at: datetime | None = None,
    attention: bool = False,
    operator: AdminUser = Depends(require_platform_operator),
    db: Session = Depends(get_db),
):
    return query_cases(db, store_id, status, before, before_at, attention, can_write_support(operator))


def query_cases(db, store_id, status, before, before_at, attention, can_claim, store_scope=None):
    if (before_at is not None) != (attention and before is not None):
        raise HTTPException(422, "Cursor incompleto")
    waiting_since = support_waiting_since() if attention else None
    query = select(
        Case.id, Case.subject, Case.status, Case.order_reference, Case.tenant_id, Case.created_at, Case.assignee_id, *timing_columns(),
        Tenant.business_name.label("store_name"), func.coalesce(AdminUser.name, PlatformTeamMember.name).label("assignee_name"),
    ).join(Tenant, Tenant.id == Case.tenant_id).outerjoin(AdminUser, AdminUser.id == Case.assignee_id).outerjoin(
        PlatformTeamMember, -PlatformTeamMember.id == Case.assignee_id,
    )
    if store_scope is not None:
        query = query.where(Case.tenant_id.in_(store_scope))
    if store_id is not None:
        query = query.where(Case.tenant_id == store_id)
    if status is not None:
        query = query.where(Case.status == status)
    if waiting_since is not None:
        query = query.add_columns(waiting_since.label("waiting_since")).where(waiting_since.is_not(None))
        sqlite = db.get_bind().dialect.name == "sqlite"
        sort_time = func.julianday(waiting_since) if sqlite else waiting_since
        if before_at is not None:
            cursor_time = before_at.astimezone(timezone.utc) if before_at.tzinfo else before_at.replace(tzinfo=timezone.utc)
            comparable = func.julianday(cursor_time.isoformat()) if sqlite else cursor_time
            query = query.where(or_(sort_time > comparable, and_(sort_time == comparable, Case.id > before)))
        query = query.order_by(sort_time, Case.id)
    else:
        if before is not None:
            query = query.where(Case.id < before)
        query = query.order_by(Case.id.desc())

    rows = db.execute(query.limit(PAGE_SIZE + 1)).mappings().all()
    last = rows[PAGE_SIZE - 1] if len(rows) > PAGE_SIZE else None
    return {
        "cases": rows[:PAGE_SIZE],
        "next_before": last["id"] if last else None,
        "next_before_at": last["waiting_since"] if last and attention else None,
        "can_claim": can_claim,
    }

@router.get("/support-cases/{case_id}")
def case_detail(case_id: int, before: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Chamado não encontrado")
    query = select(Event.id, Event.note, Event.status, Event.created_at, Event.operator_name, Event.visibility,
                   Event.assignee_id, func.coalesce(AdminUser.name, PlatformTeamMember.name).label("assignee_name")).outerjoin(
                       AdminUser, AdminUser.id == Event.assignee_id,
                   ).outerjoin(PlatformTeamMember, -PlatformTeamMember.id == Event.assignee_id).where(Event.case_id == case_id)
    if before is not None:
        query = query.where(Event.id < before)
    rows = db.execute(query.order_by(Event.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {
        "id": case.id, "subject": case.subject, "order_reference": case.order_reference, "status": case.status, "version": case.version,
        **case_timing(db, case),
        "assignee_id": case.assignee_id, "merchant_visible": case.merchant_visible, "events": rows[:PAGE_SIZE],
        "food99": linked_food99_status(db, case) if case.food99_failure_digest else None,
        "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None,
    }


def linked_food99_status(db: Session, case: Case):
    failure = db.execute(select(
        Food99CallbackFailure.event_type, Food99CallbackFailure.order_id, Food99CallbackFailure.failed_at,
        Food99Callback.received_at.label("processed_at"),
    ).outerjoin(
        Food99Callback, Food99Callback.body_digest == Food99CallbackFailure.body_digest,
    ).where(
        Food99CallbackFailure.body_digest == case.food99_failure_digest,
        Food99CallbackFailure.tenant_id == case.tenant_id,
    )).mappings().one_or_none()
    if failure is None:
        return {"state": "record_unavailable"}

    order = None
    if failure["order_id"]:
        order = db.execute(select(Food99TestOrder.card["status"].as_string()).where(
            Food99TestOrder.tenant_id == case.tenant_id,
            Food99TestOrder.order_id == failure["order_id"],
        )).one_or_none()

    if failure["processed_at"] is not None:
        state = "processed"
    elif order is not None and failure["event_type"] == "orderNew":
        state = "order_recorded" if order[0] else "order_without_card"
    else:
        state = "pending"
    return {
        "state": state,
        "event_type": failure["event_type"],
        "failed_at": failure["failed_at"],
        "processed_at": failure["processed_at"],
    }


def eligible_assignees():
    operators = os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")
    writers = os.getenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "").split(",")
    ids = {value.strip() for value in operators} & {value.strip() for value in writers}
    return [int(value) for value in ids if value.isascii() and value.isdecimal() and len(value) <= 9]


@router.get("/support-assignees")
def support_assignees(db: Session = Depends(get_db)):
    return db.execute(select(AdminUser.id, AdminUser.name).where(
        AdminUser.active.is_(True), AdminUser.id.in_(eligible_assignees()),
    ).order_by(AdminUser.name, AdminUser.id)).mappings().all()


def record_case_event(db, case, operator, note, *, visibility="internal"):
    db.add(Event(
        case_id=case.id, operator_id=operator.id, operator_name=operator.name,
        note=note, status=case.status, assignee_id=case.assignee_id, visibility=visibility,
    ))


@router.post("/stores/{store_id}/support-cases", status_code=201)
def create_case(store_id: int, payload: CaseCreate, operator=Depends(case_writer), db: Session = Depends(get_db)):
    if db.get(Tenant, store_id) is None:
        raise HTTPException(404, "Loja não encontrada")
    case = Case(tenant_id=store_id, subject=payload.subject, order_reference=payload.order_reference or None,
                status="open", assignee_id=operator.id)
    db.add(case)
    db.flush()
    case_id = case.id
    record_case_event(db, case, operator, payload.note)
    db.commit()
    return {"id": case_id}


@router.post("/support-cases/{case_id}/claim")
def claim_case(case_id: int, operator=Depends(case_writer), db: Session = Depends(get_db)):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Chamado não encontrado")
    if case.status == "resolved":
        raise HTTPException(409, "Este chamado já foi resolvido.")
    if case.assignee_id == operator.id:
        return {"id": case.id}
    if case.assignee_id is not None:
        raise HTTPException(409, "Este chamado já tem um responsável.")
    case.assignee_id = operator.id
    if case.status == "open":
        case.status = "in_progress"
    record_case_event(db, case, operator, "Chamado assumido pelo atendimento.")
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(409, "O chamado foi alterado. Atualize a fila.") from None
    return {"id": case_id}


@router.patch("/support-cases/{case_id}")
def update_case(case_id: int, payload: CaseUpdate, operator=Depends(case_writer), db: Session = Depends(get_db)):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Chamado não encontrado")
    if case.version != payload.version:
        raise HTTPException(409, "O chamado foi alterado. Recarregue antes de salvar.")
    if payload.assignee_id is not None and payload.assignee_id != case.assignee_id:
        assignee = db.get(AdminUser, payload.assignee_id) if payload.assignee_id in eligible_assignees() else None
        if assignee is None or not assignee.active:
            raise HTTPException(422, "Escolha um responsável autorizado")
    case.status = payload.status
    case.assignee_id = payload.assignee_id
    case.version += 1
    record_case_event(db, case, operator, payload.note)
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(409, "O chamado foi alterado. Recarregue antes de salvar.") from None
    return {"id": case_id}

@router.post("/stores/{store_id}/food99-failures/{digest}/support-case")
def escalate_food99_failure(store_id: int, digest: str, operator=Depends(case_writer), db: Session = Depends(get_db)):
    failure = db.scalar(select(Food99CallbackFailure).join(Tenant, Tenant.id == Food99CallbackFailure.tenant_id).where(
        Food99CallbackFailure.body_digest == digest,
        Food99CallbackFailure.tenant_id == store_id,
        Tenant.slug == os.getenv("FOOD99_TEST_TENANT_SLUG"),
        Food99CallbackFailure.app_id == os.getenv("FOOD99_TEST_APP_ID"),
        Food99CallbackFailure.app_shop_id == os.getenv("FOOD99_TEST_APP_SHOP_ID"),
    ).with_for_update(of=Food99CallbackFailure))
    if failure is None:
        raise HTTPException(404, "Pendência não encontrada nesta loja.")

    linked_case = select(Case.id).where(Case.tenant_id == store_id, Case.food99_failure_digest == digest)
    case_id = db.scalar(linked_case)
    if case_id is not None:
        return {"id": case_id}
    if db.get(Food99Callback, digest) is not None or (
        failure.event_type == "orderNew" and failure.order_id
        and db.get(Food99TestOrder, (store_id, failure.order_id)) is not None
    ):
        raise HTTPException(409, "Esta pendência já foi processada.")

    reasons = {
        "configuration_incomplete": "Configuração da loja de teste incompleta",
        "invalid_order_id": "ID do pedido ausente ou inválido",
        "order_lookup_failed": "Falha ao consultar ou importar o pedido",
        "processing_failed": "Falha interna no processamento",
    }
    timestamp = failure.failed_at.isoformat()
    case = Case(
        tenant_id=store_id, food99_failure_digest=digest, order_reference=failure.order_id,
        subject="Pendência da 99Food em teste", status="open", assignee_id=operator.id,
    )
    try:
        db.add(case)
        db.flush()
        case_id = case.id
        record_case_event(
            db, case, operator,
            f"Evento {failure.event_type} registrado em {timestamp}. "
            f"Motivo: {reasons.get(failure.reason, 'Falha de processamento')}.",
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        case_id = db.scalar(linked_case)
        if case_id is None:
            raise
    return {"id": case_id}

class PublicCaseReply(BaseModel):
    note: Note


@router.post("/support-cases/{case_id}/public-replies", status_code=201)
def reply_to_merchant(case_id: int, payload: PublicCaseReply, operator=Depends(case_writer), db: Session = Depends(get_db)):
    case = db.scalar(select(Case).where(Case.id == case_id, Case.merchant_visible.is_(True)).with_for_update())
    if case is None:
        raise HTTPException(404, "Chamado do restaurante não encontrado")
    record_case_event(db, case, operator, payload.note, visibility="support")
    db.commit()
    return {"id": case_id}
