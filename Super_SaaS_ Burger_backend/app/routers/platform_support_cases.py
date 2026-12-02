import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import get_db
from app.models.admin_user import AdminUser
from app.models.platform_support_case import PlatformSupportCase, PlatformSupportCaseEvent
from app.models.tenant import Tenant
from app.routers.platform_operations import PAGE_SIZE, require_platform_operator, require_support_writer

router = APIRouter(prefix="/api/platform/operations", dependencies=[Depends(require_platform_operator)])
Case = PlatformSupportCase
Event = PlatformSupportCaseEvent
Status = Literal["open", "in_progress", "waiting_customer", "waiting_partner", "resolved"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class CaseCreate(BaseModel):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    note: Note
    order_reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None


class CaseUpdate(BaseModel):
    status: Status
    assignee_id: int | None = Field(ge=1)
    version: int = Field(ge=1)
    note: Note


def case_writer(
    x_platform_support: Literal["1"] = Header(),
    user: AdminUser = Depends(require_platform_operator),
):
    require_support_writer(user)
    return user


@router.get("/support-cases")
def list_cases(
    store_id: int | None = Query(None, ge=1),
    status: Status | None = None,
    before: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    query = select(
        Case.id, Case.subject, Case.status, Case.order_reference, Case.tenant_id,
        Tenant.business_name.label("store_name"), AdminUser.name.label("assignee_name"),
    ).join(Tenant, Tenant.id == Case.tenant_id).outerjoin(AdminUser, AdminUser.id == Case.assignee_id)
    if store_id is not None:
        query = query.where(Case.tenant_id == store_id)
    if status is not None:
        query = query.where(Case.status == status)
    if before is not None:
        query = query.where(Case.id < before)
    rows = db.execute(query.order_by(Case.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {"cases": rows[:PAGE_SIZE], "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}


@router.get("/support-cases/{case_id}")
def case_detail(case_id: int, before: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Chamado não encontrado")
    query = select(Event.id, Event.note, Event.status, Event.created_at, Event.operator_name,
                   Event.assignee_id, AdminUser.name.label("assignee_name")).outerjoin(
                       AdminUser, AdminUser.id == Event.assignee_id,
                   ).where(Event.case_id == case_id)
    if before is not None:
        query = query.where(Event.id < before)
    rows = db.execute(query.order_by(Event.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {
        "id": case.id, "subject": case.subject, "status": case.status, "version": case.version,
        "assignee_id": case.assignee_id, "events": rows[:PAGE_SIZE],
        "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None,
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


def record_case_event(db, case, operator, note):
    db.add(Event(
        case_id=case.id, operator_id=operator.id, operator_name=operator.name,
        note=note, status=case.status, assignee_id=case.assignee_id,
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
