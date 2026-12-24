from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, violated_constraint
from app.faults import repository
from app.faults.models import Fault
from app.faults.schemas import FaultClose, FaultCreate
from app.transformers import service as transformers


def open_fault(session: Session, data: FaultCreate) -> Fault:
    transformers.get_active(session, data.transformer_id)
    # exclude_none lets the database fill opened_at.
    fault = Fault(**data.model_dump(exclude_none=True))
    session.add(fault)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if violated_constraint(error) == "uq_faults_one_open_per_type":
            raise Conflict(
                f"An open '{data.fault_type}' fault already exists on this transformer"
            ) from error
        raise
    return fault


def close_fault(session: Session, fault_id: int, data: FaultClose) -> Fault:
    fault = repository.close_if_open(session, fault_id, data.closed_by, data.resolution)
    if fault is None:
        if repository.get(session, fault_id) is None:
            raise NotFound(f"Fault {fault_id} not found")
        raise Conflict(f"Fault {fault_id} is already closed")
    session.commit()
    return fault
