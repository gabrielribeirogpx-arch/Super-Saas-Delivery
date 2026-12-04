"""WebAuthn challenges for the operator password and invite flows."""

from datetime import datetime, timedelta, timezone
import json
import os
import secrets
from urllib.parse import urlsplit

from fastapi import HTTPException
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

CHALLENGE_TTL = timedelta(minutes=3)


def configured_origin() -> str:
    return os.getenv("FOMIZERO_PLATFORM_PASSKEY_ORIGIN", "").strip().rstrip("/")


def relying_party(origin_header: str | None, expected_origin: str | None = None) -> tuple[str, str]:
    origin = configured_origin() if expected_origin is None else expected_origin
    try:
        url = urlsplit(origin)
        if (origin == origin_header and url.scheme == "https" and url.hostname
                and origin == f"https://{url.hostname}" and "." in url.hostname):
            return origin, url.hostname
    except ValueError:
        pass
    raise HTTPException(403, "Use o endereço oficial da Central para continuar com a passkey.")


def begin(member, origin_header: str | None, *, register: bool,
          expected_origin: str | None = None, identity: str = "operator") -> dict:
    origin, rp_id = relying_party(origin_header, expected_origin)
    if register:
        options = generate_registration_options(
            rp_id=rp_id,
            rp_name="Fomizero · Central de Operações",
            user_id=f"fomizero-{identity}:{member.id}".encode(),
            user_name=member.email,
            user_display_name=member.name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
        )
    else:
        options = generate_authentication_options(
            rp_id=rp_id,
            allow_credentials=[PublicKeyCredentialDescriptor(id=member.passkey_id)],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
    browser_options = json.loads(options_to_json(options))
    pending = {
        "id": secrets.token_urlsafe(32),
        "challenge": browser_options["challenge"],
        "register": register,
        "origin": origin,
        "expires": int((datetime.now(timezone.utc) + CHALLENGE_TTL).timestamp()),
    }
    member.passkey_pending = pending
    member.passkey_attempt = pending["id"]
    return {"authenticated": False, "ceremony": "register" if register else "authenticate",
            "attempt": pending["id"], "options": browser_options}


def verify(member, attempt: str, credential: dict, origin_header: str | None,
           *, expected_origin: str | None = None):
    origin, rp_id = relying_party(origin_header, expected_origin)
    pending = member.passkey_pending
    invalid = HTTPException(401, "Passkey inválida ou solicitação expirada. Inicie o acesso novamente.")
    if (not pending or not secrets.compare_digest(pending["id"], attempt) or pending["origin"] != origin
            or pending["expires"] <= int(datetime.now(timezone.utc).timestamp())):
        raise invalid
    challenge = base64url_to_bytes(pending["challenge"])
    try:
        if pending["register"] and member.passkey_id is None:
            result = verify_registration_response(
                credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
                expected_origin=origin, require_user_verification=True,
            )
            if not 0 < len(result.credential_id) <= 1023:
                raise invalid
            member.passkey_id = result.credential_id
            member.passkey_public_key = result.credential_public_key
            member.passkey_sign_count = result.sign_count
        elif not pending["register"] and member.passkey_id is not None:
            result = verify_authentication_response(
                credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
                expected_origin=origin, credential_public_key=member.passkey_public_key,
                credential_current_sign_count=member.passkey_sign_count, require_user_verification=True,
            )
            if not secrets.compare_digest(result.credential_id, member.passkey_id):
                raise invalid
            member.passkey_sign_count = result.new_sign_count
        else:
            raise invalid
    except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise invalid from exc
    member.passkey_pending = None
