from fastapi import APIRouter

from app.control_room import service
from app.control_room.schemas import Situation
from app.core.db import SessionDep
from app.core.schemas import DbId
from app.core.security import RequireApiKey
from app.visits import service as visits
from app.visits.schemas import OperatorClearance, VisitOut

router = APIRouter(prefix="/api/control-room", tags=["control room"], dependencies=[RequireApiKey])


@router.get("")
def list_situations(session: SessionDep) -> list[Situation]:
    return service.situations(session)


@router.post("/visits/{visit_id}/clear")
def clear_visit(visit_id: DbId, data: OperatorClearance, session: SessionDep) -> VisitOut:
    return VisitOut.model_validate(visits.clear_for_someone(session, visit_id, data))
