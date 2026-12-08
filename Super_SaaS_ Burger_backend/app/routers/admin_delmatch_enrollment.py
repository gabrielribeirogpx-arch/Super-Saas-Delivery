"""Write-only Del Match code enrollment. No dispatch or verification dependency."""
import json
import os
from uuid import uuid4

from cryptography.fernet import Fernet
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Request, Response
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.services.authorization_service import AuthorizationService

router = APIRouter(prefix="/api/admin/delmatch/enrollment", tags=["admin-delmatch"])
owner_access = require_role(["owner"])
codes = sa.table(
    "delmatch_enrollment_codes",
    sa.column("tenant_id", sa.Integer),
    sa.column("encrypted_code", sa.Text),
    sa.column("revision", sa.String(32)),
)
INITIAL = "0" * 32


def owner(user=Depends(owner_access)):
    pilot_tenants = {
        entry.strip() for entry in os.getenv("DEL_MATCH_CODE_ENROLLMENT_TENANTS", "").split(",")
    }
    if (
        os.getenv("DEL_MATCH_CODE_ENROLLMENT_ENABLED") != "1"
        or str(user.tenant_id) not in pilot_tenants
    ):
        raise HTTPException(404, "Cadastro indisponível.")
    if AuthorizationService.normalize_role(user.role) != "owner":
        raise HTTPException(403, "Somente o proprietário pode administrar o código.")
    return user


def state(db, tenant_id):
    row = db.execute(sa.select(
        codes.c.encrypted_code.is_not(None), codes.c.revision,
    ).where(codes.c.tenant_id == tenant_id)).one_or_none()
    return {"saved": bool(row and row[0]), "revision": row[1] if row else INITIAL}


def mutation_origin(request):
    origin = request.headers.get("origin")
    allowed = {item.strip() for item in os.getenv("DEL_MATCH_CODE_ENROLLMENT_ORIGINS", "").split(",")
               if item.strip().startswith("https://")}
    if origin not in allowed:
        raise HTTPException(403, "Origem não autorizada.")


def persist(db, tenant_id, expected, encrypted):
    revision = uuid4().hex
    values = {"encrypted_code": encrypted, "revision": revision}
    try:
        if expected == INITIAL:
            db.execute(codes.insert().values(tenant_id=tenant_id, **values))
        else:
            result = db.execute(codes.update().where(
                codes.c.tenant_id == tenant_id, codes.c.revision == expected,
            ).values(**values))
            if result.rowcount != 1:
                raise HTTPException(409, "Atualize a página antes de tentar novamente.")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Atualize a página antes de tentar novamente.") from None
    return {"saved": encrypted is not None, "revision": revision}


def revision_header(request):
    value = request.headers.get("if-match", "")
    if len(value) == 34 and value[0] == value[-1] == chr(34):
        value = value[1:-1]
    if len(value) != 32 or any(ch not in "0123456789abcdef" for ch in value):
        raise HTTPException(428, "Atualize a página antes de tentar novamente.")
    return value


@router.get("")
def status(response: Response, user=Depends(owner), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return state(db, user.tenant_id)


@router.put("")
async def save(request: Request, response: Response, user=Depends(owner), db: Session = Depends(get_db)):
    mutation_origin(request)
    expected = revision_header(request)
    try:
        # Bound the body before parsing and keep validation errors free of input values.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 8192:
                raise ValueError
            raw.extend(chunk)
        data = json.loads(raw)
        code = data["code"]
        if set(data) != {"code"} or not isinstance(code, str) or not code.strip() or len(code) > 2048:
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise HTTPException(422, "Informe um código válido.") from None
    try:
        cipher = Fernet(os.environ["DEL_MATCH_CODE_ENROLLMENT_KEY"].encode())
        encrypted = cipher.encrypt(json.dumps({
            "tenant_id": user.tenant_id, "environment": "production", "code": code.strip(),
        }).encode()).decode()
    except (KeyError, ValueError):
        raise HTTPException(503, "Cadastro temporariamente indisponível.") from None
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(persist, db, user.tenant_id, expected, encrypted)


@router.delete("")
def remove(request: Request, response: Response, user=Depends(owner), db: Session = Depends(get_db)):
    mutation_origin(request)
    expected = revision_header(request)
    response.headers["Cache-Control"] = "no-store"
    return persist(db, user.tenant_id, expected, None)
