import hashlib
import os
import secrets
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limiter import InMemoryRateLimiterService
from app.models.platform_team import PlatformTeamAudit, PlatformTeamMember as Member
from app.models.tenant import Tenant
from app.routers import platform_support_cases as cases
from app.routers.platform_operations import require_platform_operator
from app.services import platform_owner_session, platform_passkeys
from app.services import transactional_emails as mail
from app.services.passwords import hash_password, verify_password
from app.services.platform_team_email import platform_team_message

router = APIRouter(prefix="/api/platform/team", tags=["platform-team"])
COOKIE = "fomizero_platform_team"
_login_limit = InMemoryRateLimiterService(limit=60, window_seconds=60)
Action = Annotated[Literal["1"], Header(alias="X-Platform-Support")]
Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_time():
    return datetime.now(timezone.utc)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def owner(operator=Depends(require_platform_operator)):
    if str(operator.id) not in {entry.strip() for entry in os.getenv("FOMIZERO_PLATFORM_OWNER_IDS", "").split(",")}:
        raise HTTPException(403, "A gestão de equipe é exclusiva do dono da plataforma.")
    return operator


def confirmed_owner(request: Request, operator=Depends(owner)):
    platform_owner_session.require_recent_confirmation(request, operator)
    return operator


def require_enrolled_passkey(member: Member):
    if member.passkey_id is None and (member.passkey_required or platform_passkeys.configured_origin()):
        raise HTTPException(401, "Sessão encerrada. Cadastre sua passkey para entrar novamente.")


def member_session(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE, "")
    if len(token) != 43:
        raise HTTPException(401, "Entre na Central de Operações.")
    member = db.scalar(select(Member).where(
        Member.state == "active", Member.session_digest == digest(token), Member.session_expires_at > current_time(),
    ))
    if member is None:
        raise HTTPException(401, "Sessão encerrada. Entre novamente.")
    require_enrolled_passkey(member)
    response.headers["Cache-Control"] = "private, no-store"
    return member


def writer(request: Request, action: Action, member: Member = Depends(member_session), db: Session = Depends(get_db)):
    member = db.scalar(select(Member).where(Member.id == member.id).with_for_update().execution_options(populate_existing=True))
    if (member is None or member.state != "active"
            or member.session_digest != digest(request.cookies.get(COOKIE, ""))
            or utc(member.session_expires_at) <= current_time()):
        raise HTTPException(401, "Sessão encerrada.")
    require_enrolled_passkey(member)
    if member.role != "support":
        raise HTTPException(403, "Seu perfil permite apenas consulta.")
    return member


def public_member(member: Member):
    return {
        "id": member.id, "name": member.name, "email": member.email,
        "role": member.role, "stores": member.stores,
        "state": "expired" if member.state == "invited" and utc(member.token_expires_at) <= current_time() else member.state,
    }


class Access(BaseModel):
    role: Literal["support", "viewer"]
    stores: list[Annotated[int, Field(gt=0)]] = Field(max_length=100)


class Invite(Access):
    stores: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=100)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    email: EmailStr


class Login(BaseModel):
    email: EmailStr


class PlatformPasswordLogin(Login):
    password: SecretStr


class Exchange(BaseModel):
    token: Token
    password: SecretStr


class PasskeyResponse(BaseModel):
    attempt: Token
    credential: dict


@lru_cache(maxsize=1)
def dummy_password_hash():
    return hash_password(secrets.token_urlsafe(32))


def limit_attempt(endpoint):
    if not _login_limit.check(tenant_id="platform-team", endpoint=endpoint).allowed:
        raise HTTPException(429, "Muitas tentativas. Aguarde um minuto e tente novamente.")


def validated_stores(db, store_ids):
    values = sorted(set(store_ids))
    existing = set(db.scalars(select(Tenant.id).where(Tenant.id.in_(values))))
    if set(values) != existing:
        raise HTTPException(422, "Informe apenas IDs de lojas cadastradas.")
    return values


def audit(db, member, actor_id, action):
    db.add(PlatformTeamAudit(member_id=member.id, actor_id=actor_id, action=action))


def release_assignments(db, member, operator, store_ids):
    query = update(cases.Case).where(
        cases.Case.assignee_id == -member.id, cases.Case.status != "resolved",
    )
    if store_ids:
        query = query.where(cases.Case.tenant_id.not_in(store_ids))
    rows = db.execute(query.values(
        assignee_id=None, version=cases.Case.version + 1,
    ).returning(cases.Case.id, cases.Case.status)).all()
    db.add_all(cases.Event(
        case_id=row.id, operator_id=operator.id, operator_name=operator.name,
        note="Responsável removido por alteração no acesso à Central.",
        status=row.status, visibility="internal",
    ) for row in rows)


def send_link(member, token, *, invite):
    origin = os.getenv("FOMIZERO_PLATFORM_WEB_ORIGIN", "").strip().rstrip("/")
    url = urlsplit(origin)
    if url.scheme != "https" or not url.hostname or url.username or url.path or url.query or url.fragment:
        raise HTTPException(503, "Configure o endereço HTTPS da Central de Operações.")
    access_path = "/acesso" if url.hostname == "operacoes.fomizero.com.br" else "/operacoes/acesso"
    message = platform_team_message(
        name=member.name, role=member.role, url=f"{origin}{access_path}#{token}", invite=invite,
    )
    if mail.send_email(member.email, message) != "accepted":
        raise HTTPException(503, "O e-mail não pôde ser enviado. Tente novamente.")


def issue_link(member, *, invite):
    token = secrets.token_urlsafe(32)
    now = current_time()
    member.token_digest = digest(token)
    member.token_expires_at = now + (timedelta(days=3) if invite else timedelta(minutes=15))
    member.sent_at = now
    return token


@router.get("/members")
def members(after: int = Query(0, ge=0), operator=Depends(owner), db: Session = Depends(get_db)):
    rows = db.scalars(select(Member).where(Member.id > after).order_by(Member.id).limit(26)).all()
    return {"members": [public_member(member) for member in rows[:25]], "next_after": rows[24].id if len(rows) > 25 else None}


@router.post("/members", status_code=201)
def invite_member(payload: Invite, action: Action, operator=Depends(confirmed_owner), db: Session = Depends(get_db)):
    stores = validated_stores(db, payload.stores)
    email = str(payload.email).lower()
    member = db.scalar(select(Member).where(Member.email == email).with_for_update())
    if member is not None and member.state == "active":
        raise HTTPException(409, "Este operador já tem acesso. Edite as permissões na lista.")
    if member is None:
        member = Member(email=email)
        db.add(member)
    elif member.state == "invited" and member.sent_at and utc(member.sent_at) > current_time() - timedelta(minutes=1):
        raise HTTPException(429, "Aguarde um minuto antes de reenviar o convite.")
    member.name = payload.name
    member.role = payload.role
    member.stores = stores
    member.state = "invited"
    member.password_hash = None
    member.passkey_attempt = member.passkey_pending = None
    token = issue_link(member, invite=True)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Já existe um convite para este endereço.") from None
    send_link(member, token, invite=True)
    audit(db, member, operator.id, "invited")
    db.commit()
    return public_member(member)


@router.put("/members/{member_id}")
def change_access(member_id: int, payload: Access, action: Action, operator=Depends(confirmed_owner), db: Session = Depends(get_db)):
    member = db.scalar(select(Member).where(Member.id == member_id).with_for_update())
    if member is None or member.state == "revoked":
        raise HTTPException(404, "Operador não encontrado.")
    member.stores = validated_stores(db, payload.stores)
    member.role = payload.role
    release_assignments(db, member, operator, member.stores if member.role == "support" else [])
    audit(db, member, operator.id, "access_changed")
    db.commit()
    return public_member(member)


@router.post("/members/{member_id}/revoke", status_code=204)
def revoke(member_id: int, action: Action, operator=Depends(confirmed_owner), db: Session = Depends(get_db)):
    member = db.scalar(select(Member).where(Member.id == member_id).with_for_update())
    if member is None:
        raise HTTPException(404, "Operador não encontrado.")
    if member.state != "revoked":
        member.state = "revoked"
        member.token_digest = member.session_digest = None
        member.passkey_attempt = member.passkey_pending = None
        release_assignments(db, member, operator, [])
        audit(db, member, operator.id, "revoked")
        db.commit()


@router.get("/audit")
def audit_log(before: int | None = Query(None, ge=1), operator=Depends(owner), db: Session = Depends(get_db)):
    query = select(PlatformTeamAudit.id, Member.name, PlatformTeamAudit.action, PlatformTeamAudit.actor_id,
                   PlatformTeamAudit.created_at).join(Member, Member.id == PlatformTeamAudit.member_id)
    if before:
        query = query.where(PlatformTeamAudit.id < before)
    rows = db.execute(query.order_by(PlatformTeamAudit.id.desc()).limit(26)).mappings().all()
    return {"events": rows[:25], "next_before": rows[24]["id"] if len(rows) > 25 else None}


def send_login_link(bind, email):
    with Session(bind) as db:
        member = db.scalar(select(Member).where(Member.email == email, Member.state == "active").with_for_update())
        if member is None or (member.sent_at and utc(member.sent_at) > current_time() - timedelta(minutes=2)):
            return
        previous_token = member.token_digest, member.token_expires_at
        token = issue_link(member, invite=False)
        try:
            send_link(member, token, invite=False)
        except HTTPException:
            member.token_digest, member.token_expires_at = previous_token
        db.commit()


@router.post("/session/link", status_code=204)
def login_link(payload: Login, action: Action, background: BackgroundTasks, db: Session = Depends(get_db)):
    if _login_limit.check(tenant_id="platform-team", endpoint="login-link").allowed:
        background.add_task(send_login_link, db.get_bind(), str(payload.email).lower())


def signed_in(db, response, member_id, token):
    audit(db, db.get(Member, member_id), -member_id, "signed_in")
    db.commit()
    response.set_cookie(COOKIE, token, max_age=8 * 3600, secure=True, httponly=True, samesite="strict", path="/api/platform/team")
    response.headers["Cache-Control"] = "private, no-store"
    return {"authenticated": True}


def session_challenge(db, response, member, request, *, register=False):
    result = platform_passkeys.begin(member, request.headers.get("origin"), register=register)
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post("/session/login")
def login(payload: PlatformPasswordLogin, action: Action, request: Request, response: Response, db: Session = Depends(get_db)):
    limit_attempt("password-login")
    password = payload.password.get_secret_value()
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        raise HTTPException(401, "E-mail ou senha inválidos.")
    member = db.scalar(select(Member).where(
        Member.email == str(payload.email).lower(), Member.state == "active",
    ).with_for_update())
    saved_hash = member.password_hash if member else None
    valid = verify_password(password, saved_hash or dummy_password_hash())
    if not valid or not saved_hash:
        raise HTTPException(401, "E-mail ou senha inválidos.")
    if member.passkey_id is not None:
        return session_challenge(db, response, member, request)
    if member.passkey_required or platform_passkeys.configured_origin():
        response.headers["Cache-Control"] = "private, no-store"
        return {"authenticated": False, "enrollment_required": True}
    token = secrets.token_urlsafe(32)
    member.session_digest = digest(token)
    member.session_expires_at = current_time() + timedelta(hours=8)
    return signed_in(db, response, member.id, token)


@router.post("/session/exchange")
def exchange(payload: Exchange, action: Action, request: Request, response: Response, db: Session = Depends(get_db)):
    limit_attempt("password-setup")
    password = payload.password.get_secret_value()
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        raise HTTPException(422, "Use pelo menos 8 caracteres e até 72 bytes na senha.")
    now = current_time()
    criteria = (
        Member.token_digest == digest(payload.token), Member.token_expires_at > now,
        Member.state.in_(("invited", "active")),
    )
    # Claim the one-use link with a conditional write before creating any session.
    member_id = db.scalar(update(Member).where(*criteria).values(
        token_digest=None, token_expires_at=None, state="active", password_hash=hash_password(password),
        session_digest=None, session_expires_at=None, passkey_attempt=None, passkey_pending=None,
    ).returning(Member.id))
    if member_id is None:
        raise HTTPException(401, "Link inválido ou expirado.")
    member = db.get(Member, member_id)
    if member.passkey_id is not None or member.passkey_required or platform_passkeys.configured_origin():
        member.passkey_required = True
        return session_challenge(db, response, member, request, register=member.passkey_id is None)
    token = secrets.token_urlsafe(32)
    member.session_digest = digest(token)
    member.session_expires_at = now + timedelta(hours=8)
    return signed_in(db, response, member_id, token)


@router.post("/session/passkey")
def complete_passkey(payload: PasskeyResponse, action: Action, request: Request, response: Response, db: Session = Depends(get_db)):
    limit_attempt("passkey")
    member_id = db.scalar(update(Member).where(
        Member.state == "active", Member.passkey_attempt == payload.attempt,
    ).values(passkey_attempt=None).returning(Member.id))
    if member_id is None:
        raise HTTPException(401, "Passkey inválida ou solicitação expirada. Inicie o acesso novamente.")
    member = db.get(Member, member_id)
    had_passkey = member.passkey_id is not None
    platform_passkeys.verify(member, payload.attempt, payload.credential, request.headers.get("origin"))
    if not had_passkey:
        audit(db, member, -member.id, "passkey_registered")
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Não foi possível cadastrar esta passkey.") from None
    token = secrets.token_urlsafe(32)
    member.passkey_required = True
    member.session_digest = digest(token)
    member.session_expires_at = current_time() + timedelta(hours=8)
    return signed_in(db, response, member_id, token)


@router.get("/session")
def whoami(member=Depends(member_session)):
    return {"name": member.name, "role": member.role, "has_stores": bool(member.stores)}


@router.post("/session/logout", status_code=204)
def logout(response: Response, action: Action, member=Depends(member_session), db: Session = Depends(get_db)):
    member.session_digest = None
    db.commit()
    response.delete_cookie(COOKIE, path="/api/platform/team", secure=True, httponly=True, samesite="strict")


def require_case(db, member, case_id):
    ticket = db.get(cases.Case, case_id)
    if ticket is None or ticket.tenant_id not in member.stores:
        raise HTTPException(404, "Chamado não encontrado.")
    return ticket


@router.get("/support-cases")
def scoped_cases(
    store_id: int | None = Query(None, ge=1), status: cases.Status | None = None,
    before: int | None = Query(None, ge=1), before_at: datetime | None = None,
    attention: bool = False, member=Depends(member_session), db: Session = Depends(get_db),
):
    return cases.query_cases(db, store_id, status, before, before_at, attention, member.role == "support", member.stores)


@router.get("/support-cases/{case_id}")
def scoped_detail(case_id: int, before: int | None = Query(None, ge=1), member=Depends(member_session), db: Session = Depends(get_db)):
    require_case(db, member, case_id)
    detail = cases.case_detail(case_id=case_id, before=before, db=db)
    detail["can_write"] = member.role == "support"
    return detail


@router.post("/support-cases/{case_id}/claim")
def scoped_claim(case_id: int, member=Depends(writer), db: Session = Depends(get_db)):
    require_case(db, member, case_id)
    return cases.claim_case(case_id, member_actor(member), db)


@router.patch("/support-cases/{case_id}")
def scoped_update(case_id: int, payload: cases.CaseUpdate, member=Depends(writer), db: Session = Depends(get_db)):
    ticket = require_case(db, member, case_id)
    if payload.assignee_id != ticket.assignee_id:
        raise HTTPException(403, "Use a ação Assumir para atribuir um chamado sem responsável.")
    return cases.update_case(case_id, payload, member_actor(member), db)


@router.post("/support-cases/{case_id}/public-replies", status_code=201)
def scoped_reply(case_id: int, payload: cases.PublicCaseReply, member=Depends(writer), db: Session = Depends(get_db)):
    require_case(db, member, case_id)
    return cases.reply_to_merchant(case_id, payload, member_actor(member), db)


def member_actor(member):
    return cases.SupportActor(id=-member.id, name=member.name)
