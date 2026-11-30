from datetime import date, datetime, time, timezone
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, StringConstraints

from app.routers.admin_ifood_merchant import Access
from app.services.ifood_events import IFOOD_API

router = APIRouter(prefix="/integrations/ifood/review")
BRAZIL_TIME = ZoneInfo("America/Sao_Paulo")
REVIEW_ERRORS = {
    400: "O iFood recusou os dados da avaliação. Confira os campos informados.",
    401: "A autorização do iFood expirou. Reconecte a loja.",
    403: "Confira se o módulo Review está habilitado e autorizado para esta loja.",
    404: "Avaliação ou loja não encontrada no iFood.",
    409: "A avaliação não aceita mais respostas. Atualize os detalhes.",
    422: "O iFood recusou a resposta. Confira o texto e o status da avaliação.",
    429: "O iFood limitou as consultas. Aguarde e tente novamente.",
}


class IFoodReviewAnswer(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=300)]


def review_request(access, method, path, **kwargs):
    token, merchant = access
    try:
        result = httpx.request(
            method, f"{IFOOD_API}/review/v2.0/merchants/{merchant}{path}",
            headers={"Authorization": f"Bearer {token}"}, timeout=8, **kwargs,
        )
        result.raise_for_status()
        return result
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in REVIEW_ERRORS:
            raise HTTPException(code, REVIEW_ERRORS[code]) from None
        raise HTTPException(502, "O serviço de avaliações do iFood está indisponível.") from None
    except httpx.RequestError:
        raise HTTPException(502, "Não foi possível consultar o serviço de avaliações do iFood.") from None


def review_json(result):
    try:
        data = result.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise HTTPException(502, "O iFood retornou um formato inesperado para as avaliações.")
    return data


@router.get("/reviews")
def list_reviews(
    access: Access,
    page: Annotated[int, Query(ge=1)] = 1,
    date_from: date | None = None,
    date_to: date | None = None,
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "A data inicial deve ser anterior ou igual à data final.")
    params = {"page": page, "pageSize": 10, "addCount": "true"}
    for key, value, boundary in (
        ("dateFrom", date_from, time.min), ("dateTo", date_to, time(23, 59, 59)),
    ):
        if value:
            params[key] = datetime.combine(value, boundary, tzinfo=BRAZIL_TIME).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    result = review_request(access, "GET", "/reviews", params=params)
    if result.status_code == 204:
        return {"reviews": [], "total": 0, "pageCount": 0}
    data = review_json(result)
    if not isinstance(data.get("reviews"), list):
        raise HTTPException(502, "O iFood retornou uma lista de avaliações inválida.")
    return data


@router.get("/summary")
def summary(access: Access):
    return review_json(review_request(access, "GET", "/summary"))


@router.get("/reviews/{review_id}")
def detail(review_id: UUID, access: Access):
    return review_json(review_request(access, "GET", f"/reviews/{review_id}"))


@router.post("/reviews/{review_id}/answers", status_code=201)
def answer(review_id: UUID, payload: IFoodReviewAnswer, access: Access):
    review = detail(review_id, access)
    if review.get("status") != "NOT_REPLIED":
        raise HTTPException(422, "Esta avaliação não está disponível para resposta.")
    review_request(access, "POST", f"/reviews/{review_id}/answers", json={"text": payload.text})
    return Response(status_code=201, headers={"Cache-Control": "no-store"})
