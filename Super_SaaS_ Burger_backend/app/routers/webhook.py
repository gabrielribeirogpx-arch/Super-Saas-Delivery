from app.services.plan_access import feature_allowed
import hashlib
import hmac
import json
import logging
import os

from fastapi import APIRouter, Request, HTTPException, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import IS_DEV, META_WA_VERIFY_TOKEN
from app.core.database import get_db
from app.ai.service import run_assistant
from app.models.ai_config import AIConfig
from app.models.conversation import Conversation
from app.models.processed_message import ProcessedMessage
from app.models.whatsapp_config import WhatsAppConfig
from app.fsm.engine import iniciar_conversa, processar_mensagem
from app.services.orders import create_order_from_conversation
from app.models.tenant import Tenant
from app.services.printing import auto_print_if_possible, get_print_settings
from app.whatsapp.cloud_provider import parse_cloud_webhook
from app.whatsapp.service import WhatsAppService

router = APIRouter()
logger = logging.getLogger(__name__)
META_WEBHOOK_MAX_BYTES = 3 * 1024 * 1024


def _coerce_to_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0

    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "t", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "f", "no", "n", "off", ""}:
        return False

    return default


def _verify_subscription_token(expected: str, received: str | None) -> bool:
    return bool(expected and received and hmac.compare_digest(expected.encode(), received.encode()))


@router.get("/webhook")
async def verify_webhook(request: Request):
    qp = request.query_params
    mode = qp.get("hub.mode")
    token = qp.get("hub.verify_token")
    challenge = qp.get("hub.challenge")

    if mode == "subscribe" and _verify_subscription_token(META_WA_VERIFY_TOKEN, token):
        return PlainTextResponse(challenge or "")

    raise HTTPException(status_code=403, detail="Verify token inválido")


def _resolve_whatsapp_config(
    db: Session,
    *,
    tenant_id: int | None,
    phone_number_id: str | None,
    waba_id: str | None,
) -> tuple[WhatsAppConfig | None, str]:
    """
    Resolve o tenant para o handshake do webhook:
    - prioridade: tenant_id (query param)
    - fallback: phone_number_id ou waba_id (query params)
    - em DEV, se nada foi enviado, tenta o tenant 1 por padrão
    """
    if tenant_id is not None:
        config = db.query(WhatsAppConfig).filter(WhatsAppConfig.tenant_id == tenant_id).first()
        return config, f"tenant_id={tenant_id}"

    if phone_number_id:
        config = (
            db.query(WhatsAppConfig)
            .filter(WhatsAppConfig.phone_number_id == phone_number_id)
            .first()
        )
        return config, f"phone_number_id={phone_number_id}"

    if waba_id:
        config = db.query(WhatsAppConfig).filter(WhatsAppConfig.waba_id == waba_id).first()
        return config, f"waba_id={waba_id}"

    if IS_DEV:
        config = db.query(WhatsAppConfig).filter(WhatsAppConfig.tenant_id == 1).first()
        return config, "dev_default_tenant=1"

    return None, "unresolved"


@router.get("/webhook/whatsapp")
async def verify_whatsapp_webhook(
    request: Request,
    mode: str | None = Query(None, alias="hub.mode"),
    verify_token: str | None = Query(None, alias="hub.verify_token"),
    challenge: str | None = Query(None, alias="hub.challenge"),
    tenant_id: int | None = Query(None),
    phone_number_id: str | None = Query(None),
    waba_id: str | None = Query(None),
    db: Session = Depends(get_db),
):
    config, _ = _resolve_whatsapp_config(
        db,
        tenant_id=tenant_id,
        phone_number_id=phone_number_id,
        waba_id=waba_id,
    )
    expected_token = (config.verify_token or "").strip() if config else ""
    if not expected_token:
        expected_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()

    if mode != "subscribe":
        raise HTTPException(status_code=400, detail="hub.mode inválido (esperado subscribe).")

    if not _verify_subscription_token(expected_token, verify_token):
        logger.warning("WhatsApp webhook subscription verification rejected")
        raise HTTPException(status_code=403, detail="Verify token inválido para o webhook do WhatsApp.")

    return PlainTextResponse(challenge or "")


def _get_print_settings(tenant_id: int, db: Session) -> tuple[bool, str]:
    """
    1) Tenta pegar do BANCO (Tenant.auto_print / Tenant.printer_name)
    2) Fallback para .env (AUTO_PRINT / PRINTER_NAME)
    """
    auto_print_db = None
    printer_db = None

    try:
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        if tenant:
            auto_print_db = getattr(tenant, "auto_print", None)
            printer_db = getattr(tenant, "printer_name", None)
    except Exception:
        pass

    auto_print_env = _coerce_to_bool(os.getenv("AUTO_PRINT", "0"), default=False)
    printer_env = (os.getenv("PRINTER_NAME", "").strip() or "")

    auto_print = auto_print_env if auto_print_db is None else _coerce_to_bool(auto_print_db)
    printer = printer_env if not printer_db else str(printer_db).strip()

    return auto_print, printer


def _verify_tenant_token(db: Session, tenant_id: int, token: str | None) -> bool:
    if not token:
        return False
    config = db.query(WhatsAppConfig).filter(WhatsAppConfig.tenant_id == tenant_id).first()
    if config and config.verify_token:
        return _verify_subscription_token(config.verify_token, token)
    if tenant_id == 1 and META_WA_VERIFY_TOKEN:
        return _verify_subscription_token(META_WA_VERIFY_TOKEN, token)
    return False


async def _handle_inbound_message(
    db: Session,
    *,
    tenant_id: int,
    message_id: str,
    from_number: str,
    text: str,
    message_type: str = "text",
    contact_name: str | None = None,
    phone_number_id: str | None = None,
):
    if not feature_allowed(db, tenant_id, "whatsapp"):
        return {"status": "subscription_required"}
    # Reserve the provider's unique message ID before sending any external effect.
    db.add(ProcessedMessage(message_id=message_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(ProcessedMessage, message_id) is not None:
            return {"status": "duplicate"}
        raise

    service = WhatsAppService()
    service.log_inbound(
        db,
        tenant_id=tenant_id,
        from_phone=from_number,
        to_phone=phone_number_id,
        message_type=message_type,
        payload={"text": text, "contact_name": contact_name},
        provider_message_id=message_id,
    )

    ai_config = db.query(AIConfig).filter(AIConfig.tenant_id == tenant_id).first()
    if ai_config and ai_config.enabled:
        assistant_json, final_text = run_assistant(tenant_id, from_number, text, db)
        try:
            service.send_text(db, tenant_id=tenant_id, to_phone=from_number, text=final_text)
        except Exception:
            logger.warning("Falha ao responder pelo WhatsApp: fluxo=ai tenant=%s", tenant_id)
        return {"status": "ok", "flow": "ai", "intent": assistant_json.get("intent")}

    conversa = (
        db.query(Conversation)
        .filter_by(tenant_id=tenant_id, telefone=from_number)
        .first()
    )

    if not conversa:
        conversa = Conversation(tenant_id=tenant_id, telefone=from_number)
        resposta = iniciar_conversa(conversa, db, tenant_id)
        db.add(conversa)
        db.commit()

        try:
            service.send_text(db, tenant_id=tenant_id, to_phone=from_number, text=resposta)
        except Exception:
            logger.warning("Falha ao responder pelo WhatsApp: fluxo=start tenant=%s", tenant_id)

        return {"status": "ok", "flow": "started"}

    resposta = processar_mensagem(conversa, text, db, tenant_id)
    db.commit()

    try:
        estado = getattr(conversa, "estado", "")
        last_order_id = getattr(conversa, "last_order_id", None)

        if estado == "PEDIDO_CRIADO" and not last_order_id:
            order = await create_order_from_conversation(
                db,
                tenant_id,
                conversa,
                contact_name=contact_name,
            )

            try:
                conversa.last_order_id = order.id
                db.commit()
            except Exception:
                pass

            auto_print, printer_name = _get_print_settings(tenant_id, db)
            os.environ["AUTO_PRINT"] = "1" if auto_print else "0"
            if printer_name:
                os.environ["PRINTER_NAME"] = printer_name

            settings_path = os.path.join("data", f"print_settings_tenant_{tenant_id}.json")
            if os.path.exists(settings_path):
                print_settings = get_print_settings(tenant_id)
            else:
                print_settings = {
                    "auto_print": auto_print,
                    "mode": "pdf",
                    "printer_name": printer_name,
                }

            tenant = db.get(Tenant, tenant_id)
            auto_print_if_possible(
                order, tenant_id, config=print_settings,
                paper_width_mm=tenant.ticket_paper_width_mm if tenant else 80,
            )
    except Exception:
        logger.warning("Falha ao processar pedido ou etiqueta do WhatsApp: tenant=%s", tenant_id)

    try:
        service.send_text(db, tenant_id=tenant_id, to_phone=from_number, text=resposta)
    except Exception:
        logger.warning("Falha ao responder pelo WhatsApp: fluxo=continued tenant=%s", tenant_id)

    return {"status": "ok", "flow": "continued"}


@router.get("/api/whatsapp/{tenant_id}/webhook")
async def verify_webhook_tenant(tenant_id: int, request: Request, db: Session = Depends(get_db)):
    qp = request.query_params
    mode = qp.get("hub.mode")
    token = qp.get("hub.verify_token")
    challenge = qp.get("hub.challenge")

    if mode == "subscribe" and _verify_tenant_token(db, tenant_id, token):
        return PlainTextResponse(challenge or "")

    raise HTTPException(status_code=403, detail="Verify token inválido")


async def _verified_meta_payload(request: Request) -> dict:
    secret = os.getenv("META_WA_APP_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook indisponível.")

    signature = request.headers.get("X-Hub-Signature-256", "")
    if not signature.isascii() or len(signature) != 71:
        raise HTTPException(status_code=403, detail="Assinatura inválida.")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > META_WEBHOOK_MAX_BYTES:
            raise HTTPException(status_code=413, detail="Evento excede o tamanho permitido.")
        body.extend(chunk)
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=403, detail="Assinatura inválida.")
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(status_code=400, detail="Evento inválido.") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Evento inválido.")
    return payload


def _resolve_message_tenant(db: Session, message: dict, path_tenant: int | None) -> int | None:
    phone = message.get("phone_number_id")
    waba_id = message.get("waba_id")
    if not isinstance(phone, str) or not phone or not isinstance(waba_id, str) or not waba_id:
        return None
    configs = (
        db.query(WhatsAppConfig)
        .filter_by(phone_number_id=phone, provider="cloud", is_enabled=True)
        .limit(2)
        .all()
    )
    if len(configs) != 1:
        return None
    config = configs[0]
    if config.waba_id and config.waba_id != waba_id:
        return None
    if path_tenant is not None and config.tenant_id != path_tenant:
        return None
    return config.tenant_id


async def _receive_meta_messages(
    request: Request, db: Session, *, path_tenant: int | None = None, text_only: bool = False,
):
    payload = await _verified_meta_payload(request)
    try:
        messages = parse_cloud_webhook(payload)
    except (AttributeError, TypeError):
        raise HTTPException(status_code=400, detail="Evento inválido.") from None

    deliveries = []
    for message in messages:
        if text_only and message["message_type"] != "text":
            continue
        tenant_id = _resolve_message_tenant(db, message, path_tenant)
        if tenant_id is None:
            raise HTTPException(status_code=403, detail="Conta do WhatsApp não autorizada.")
        deliveries.append((tenant_id, message))

    response = {"status": "ignored"}
    for tenant_id, message in deliveries:
        response = await _handle_inbound_message(
            db,
            tenant_id=tenant_id,
            message_id=message["message_id"],
            from_number=message["from_number"],
            text=message["text"],
            message_type=message["message_type"],
            contact_name=message["contact_name"],
            phone_number_id=message["phone_number_id"],
        )
    return response


@router.post("/api/whatsapp/{tenant_id}/webhook")
async def whatsapp_webhook_tenant(tenant_id: int, request: Request, db: Session = Depends(get_db)):
    return await _receive_meta_messages(request, db, path_tenant=tenant_id)


@router.post("/webhook")
async def whatsapp_webhook(request: Request, db: Session = Depends(get_db)):
    return await _receive_meta_messages(request, db, text_only=True)


@router.post("/webhook/whatsapp")
async def whatsapp_webhook_public(request: Request):
    await _verified_meta_payload(request)
    return {"ok": True}
