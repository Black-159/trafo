import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.faults import repository as faults
from app.faults.schemas import FaultOut
from app.maintenance import repository as maintenance
from app.maintenance.schemas import MaintenanceOut
from app.outages import repository as outages
from app.outages.schemas import OutageOut
from app.transformers import repository
from app.transformers.models import Transformer
from app.transformers.schemas import HistoryEvent


def get(session: Session, transformer_id: int) -> Transformer:
    transformer = repository.get(session, transformer_id)
    if transformer is None:
        raise NotFound(f"Transformer {transformer_id} not found")
    return transformer


def get_active(session: Session, transformer_id: int) -> Transformer:
    transformer = get(session, transformer_id)
    if not transformer.is_active:
        raise Conflict("Transformer {code} is out of service", {"code": transformer.code})
    return transformer


def get_by_token(session: Session, token: uuid.UUID) -> Transformer:
    transformer = repository.get_by_token(session, token)
    if transformer is None:
        raise NotFound("Unknown QR code")
    return transformer


def get_by_code(session: Session, code: str) -> Transformer:
    transformer = repository.get_by_code(session, code) if "\x00" not in code else None
    if transformer is None:
        raise NotFound("There is no transformer with this code.")
    return transformer


def _event(kind: str, at: datetime, record: BaseModel) -> HistoryEvent:
    return HistoryEvent(type=kind, at=at, record=record.model_dump())


def history(session: Session, transformer_id: int, limit: int) -> list[HistoryEvent]:
    """Newest first. Each source gives at most `limit` rows, so the merge is bounded."""
    get(session, transformer_id)
    fault_rows, _ = faults.list_page(session, None, transformer_id, limit, 0)
    events = [_event("fault", f.opened_at, FaultOut.model_validate(f)) for f in fault_rows]
    events += [
        _event("outage", o.started_at, OutageOut.model_validate(o))
        for o in outages.latest(session, transformer_id, limit)
    ]
    events += [
        _event("maintenance", m.performed_at, MaintenanceOut.model_validate(m))
        for m in maintenance.latest(session, transformer_id, limit)
    ]
    events.sort(key=lambda event: event.at, reverse=True)
    return events[:limit]
