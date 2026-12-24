from fastapi import APIRouter, Response

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.schemas import DbId, Limit, Offset, Page
from app.core.security import RequireApiKey
from app.transformers import qr, repository, service
from app.transformers.schemas import DistrictOut, HistoryEvent, TransformerOut

router = APIRouter(prefix="/api/transformers", tags=["transformers"])
districts_router = APIRouter(prefix="/api/districts", tags=["districts"])


@districts_router.get("")
def list_districts(session: SessionDep) -> list[DistrictOut]:
    return [DistrictOut.model_validate(d) for d in repository.list_districts(session)]


@router.get("")
def list_transformers(
    session: SessionDep, district_id: DbId | None = None, limit: Limit = 50, offset: Offset = 0
) -> Page[TransformerOut]:
    items, total = repository.list_page(session, district_id, limit, offset)
    return Page(
        items=[TransformerOut.model_validate(t) for t in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{transformer_id}")
def get_transformer(transformer_id: DbId, session: SessionDep) -> TransformerOut:
    return TransformerOut.model_validate(service.get(session, transformer_id))


@router.get("/{transformer_id}/qr.svg", dependencies=[RequireApiKey])
def get_qr(transformer_id: DbId, session: SessionDep) -> Response:
    transformer = service.get(session, transformer_id)
    url = qr.field_url(get_settings().base_url, transformer.qr_token)
    return Response(qr.svg(url), media_type="image/svg+xml")


@router.get("/{transformer_id}/history")
def get_history(transformer_id: DbId, session: SessionDep, limit: Limit = 50) -> list[HistoryEvent]:
    return service.history(session, transformer_id, limit)
