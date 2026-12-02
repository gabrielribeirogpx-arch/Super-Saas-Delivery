from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.routers.platform_operations import PAGE_SIZE
from app.routers.platform_support_cases import Case, CaseCreate, Event, PublicCaseReply, record_case_event

router = APIRouter(prefix="/api/admin/support", tags=["merchant-support"])
store_user = require_role(["owner", "admin"])


def support_user(response: Response, user=Depends(store_user)):
    response.headers["Cache-Control"] = "private, no-store"
    return user


@router.get("/cases")
def list_cases(before: int | None = Query(None, ge=1), user=Depends(support_user), db: Session = Depends(get_db)):
    query = select(Case.id, Case.subject, Case.order_reference, Case.status, Case.created_at).where(
        Case.tenant_id == user.tenant_id, Case.merchant_visible.is_(True),
    )
    if before is not None:
        query = query.where(Case.id < before)
    rows = db.execute(query.order_by(Case.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {"cases": rows[:PAGE_SIZE], "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}


def find_case(db, user, case_id, *, lock=False):
    query = select(Case).where(Case.id == case_id, Case.tenant_id == user.tenant_id, Case.merchant_visible.is_(True))
    case = db.scalar(query.with_for_update() if lock else query)
    if case is None:
        raise HTTPException(404, "Chamado não encontrado")
    return case


@router.get("/cases/{case_id}")
def get_case(
    case_id: int, before: int | None = Query(None, ge=1),
    user=Depends(support_user), db: Session = Depends(get_db),
):
    case = find_case(db, user, case_id)
    query = select(Event.id, Event.note, Event.created_at, Event.visibility).where(
        Event.case_id == case.id, Event.visibility.in_(("merchant", "support")),
    )
    if before is not None:
        query = query.where(Event.id < before)
    rows = db.execute(query.order_by(Event.id.desc()).limit(PAGE_SIZE + 1)).mappings().all()
    return {
        "id": case.id, "subject": case.subject, "status": case.status, "order_reference": case.order_reference,
        "messages": rows[:PAGE_SIZE], "next_before": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None,
    }


@router.post("/cases", status_code=201)
def create_case(
    payload: CaseCreate, x_platform_support: Literal["1"] = Header(),
    user=Depends(support_user), db: Session = Depends(get_db),
):
    case = Case(
        tenant_id=user.tenant_id, subject=payload.subject, order_reference=payload.order_reference or None,
        status="open", merchant_visible=True,
    )
    db.add(case)
    db.flush()
    case_id = case.id
    record_case_event(db, case, user, payload.note, visibility="merchant")
    db.commit()
    return {"id": case_id}


@router.post("/cases/{case_id}/replies", status_code=201)
def reply(
    case_id: int, payload: PublicCaseReply, x_platform_support: Literal["1"] = Header(),
    user=Depends(support_user), db: Session = Depends(get_db),
):
    case = find_case(db, user, case_id, lock=True)
    if case.status == "resolved":
        raise HTTPException(409, "Este chamado foi resolvido. Abra um novo chamado se precisar de ajuda.")
    if case.status == "waiting_customer":
        case.status = "in_progress"
    record_case_event(db, case, user, payload.note, visibility="merchant")
    db.commit()
    return {"id": case_id}
