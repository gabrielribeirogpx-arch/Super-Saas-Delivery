from datetime import timedelta, time
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.routers.admin_ifood_orders import _order_access
from app.services.ifood_events import IFOOD_API

router = APIRouter(prefix="/integrations/ifood/merchants")
DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


class Interruption(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def validate_duration(self):
        if not timedelta(minutes=1) <= self.end - self.start <= timedelta(days=7):
            raise ValueError("A pausa deve durar entre 1 minuto e 7 dias.")
        return self


class Shift(BaseModel):
    dayOfWeek: Literal["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
    start: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]$")]
    duration: int = Field(gt=0, le=1440)


class OpeningHours(BaseModel):
    shifts: list[Shift] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_overlaps(self):
        week = 7 * 24 * 3600
        intervals = []
        for shift in self.shifts:
            start = time.fromisoformat(shift.start)
            offset = DAYS.index(shift.dayOfWeek) * 86400 + start.hour * 3600 + start.minute * 60 + start.second
            end = offset + shift.duration * 60
            intervals.append((offset, min(end, week)))
            if end > week:
                intervals.append((0, end - week))
        intervals.sort()
        if any(end > next_start for (_, end), (next_start, _) in zip(intervals, intervals[1:])):
            raise ValueError("Os horários de funcionamento não podem se sobrepor.")
        return self


def merchant_access(
    response: Response,
    user: AdminUser = Depends(require_role(["owner"])),
    db: Session = Depends(get_db),
) -> tuple[str, str]:
    response.headers["Cache-Control"] = "no-store"
    access = _order_access(db, user.tenant_id)
    if not access or not access[0] or not access[1]:
        raise HTTPException(409, "Conecte a loja ao iFood para continuar.")
    return access[0], access[1]


Access = Annotated[tuple[str, str], Depends(merchant_access)]


def merchant_request(access: tuple[str, str], method: str, path: str = "", *, body: dict | None = None):
    token, _ = access
    try:
        result = httpx.request(
            method, f"{IFOOD_API}/merchant/v1.0/merchants{path}",
            headers={"Authorization": f"Bearer {token}"},
            json=body, timeout=8,
        )
        result.raise_for_status()
        return None if result.status_code == 204 else result.json()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        messages = {
            400: "O iFood recusou os dados. Confira os intervalos informados.",
            401: "A autorização do iFood expirou. Verifique a conexão da loja.",
            403: "O iFood não autorizou esta operação. Verifique a permissão do módulo Merchant.",
            404: "O iFood não encontrou o recurso para esta loja.",
            409: "O iFood recusou a operação por conflito. Confira as pausas ou horários já cadastrados.",
            429: "O iFood limitou as consultas. Aguarde e tente novamente.",
        }
        if code in messages:
            raise HTTPException(409 if code == 401 else code, messages[code]) from None
        raise HTTPException(502, "O iFood não conseguiu processar a solicitação.") from None
    except (httpx.RequestError, ValueError):
        raise HTTPException(502, "Não foi possível consultar o módulo Merchant do iFood.") from None


def store_path(merchant_id: UUID, access: tuple[str, str]) -> str:
    if str(merchant_id) != access[1]:
        raise HTTPException(404, "Loja iFood não vinculada a este restaurante.")
    return f"/{merchant_id}"


@router.get("")
def list_merchants(access: Access):
    stores = merchant_request(access, "GET")
    if not isinstance(stores, list):
        raise HTTPException(502, "O iFood retornou uma lista de lojas inválida.")
    return [store for store in stores if isinstance(store, dict) and store.get("id") == access[1]]


@router.get("/{merchant_id}")
def merchant_details(merchant_id: UUID, access: Access):
    return merchant_request(access, "GET", store_path(merchant_id, access))


@router.get("/{merchant_id}/status")
def merchant_status(merchant_id: UUID, access: Access):
    return merchant_request(access, "GET", f"{store_path(merchant_id, access)}/status")


@router.get("/{merchant_id}/interruptions")
def list_interruptions(merchant_id: UUID, access: Access):
    return merchant_request(access, "GET", f"{store_path(merchant_id, access)}/interruptions")


@router.post("/{merchant_id}/interruptions", status_code=201)
def create_interruption(merchant_id: UUID, interruption: Interruption, access: Access):
    return merchant_request(
        access, "POST", f"{store_path(merchant_id, access)}/interruptions",
        body=interruption.model_dump(mode="json"),
    )


@router.delete("/{merchant_id}/interruptions/{interruption_id}", status_code=204)
def delete_interruption(merchant_id: UUID, interruption_id: str, access: Access):
    if interruption_id in {".", ".."} or "/" in interruption_id or "\\" in interruption_id:
        raise HTTPException(422, "Identificador de pausa inválido.")
    merchant_request(access, "DELETE", f"{store_path(merchant_id, access)}/interruptions/{quote(interruption_id, safe='')}")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/{merchant_id}/opening-hours")
def opening_hours(merchant_id: UUID, access: Access):
    return merchant_request(access, "GET", f"{store_path(merchant_id, access)}/opening-hours")


@router.put("/{merchant_id}/opening-hours", status_code=201)
def save_opening_hours(merchant_id: UUID, hours: OpeningHours, access: Access):
    return merchant_request(
        access, "PUT", f"{store_path(merchant_id, access)}/opening-hours",
        body={"storeId": str(merchant_id), **hours.model_dump()},
    )
